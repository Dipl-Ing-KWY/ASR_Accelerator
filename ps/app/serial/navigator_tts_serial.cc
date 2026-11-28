#include "serial_transport.h"

#include "navigator_playback.h"
#include "navigator_repeat_capture.h"
#include "tts_engine.h"

#include <nlohmann/json.hpp>

#include <poll.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <cerrno>
#include <condition_variable>
#include <csignal>
#include <cstdint>
#include <deque>
#include <future>
#include <iomanip>
#include <iostream>
#include <mutex>
#include <optional>
#include <random>
#include <set>
#include <sstream>
#include <thread>
#include <unordered_set>
#include <utility>

namespace asr::serial {
namespace {
using Json = nlohmann::json;
using Clock = OutputQueue::Clock;
using namespace std::chrono_literals;
constexpr std::size_t kSpeakFrameBytes = 2 * 1024;
constexpr std::size_t kStatusFrameBytes = 1024;
volatile std::sig_atomic_t exit_requested = 0;
void SignalExit(int) { exit_requested = 1; }

bool Id(const Json& value) {
  if (!value.is_string()) return false;
  const auto& text = value.get_ref<const std::string&>();
  return !text.empty() && text.size() <= 64 &&
         text.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-") == std::string::npos;
}

std::optional<Json> Parse(const Frame& frame) {
  if (frame.oversized || frame.json.find('\0') != std::string::npos ||
      frame.json.compare(0, 3, "\xef\xbb\xbf") == 0) return std::nullopt;
  struct Duplicate {};
  std::vector<std::unordered_set<std::string>> keys;
  auto callback = [&](int, Json::parse_event_t event, Json& value) {
    if (event == Json::parse_event_t::object_start) keys.emplace_back();
    if (event == Json::parse_event_t::object_end) keys.pop_back();
    if (event == Json::parse_event_t::key &&
        !keys.back().insert(value.get_ref<const std::string&>()).second) throw Duplicate{};
    return true;
  };
  try {
    auto parsed = Json::parse(frame.json, callback);
    if (parsed.is_object() && parsed.size() <= 8) return parsed;
  } catch (const Duplicate&) {
  } catch (const Json::exception&) {
  }
  return std::nullopt;
}

std::string Instance() {
  std::random_device random;
  std::ostringstream name;
  name << "run-" << std::hex << std::setfill('0');
  for (int i = 0; i < 4; ++i) name << std::setw(8) << static_cast<std::uint32_t>(random());
  return name.str();
}

std::string Wire(const Json& value) { return value.dump() + '\n'; }

struct Event {
  Json wire;
  bool terminal = false;
  bool fault = false;
};

class Worker {
 public:
  Worker(std::string manifest, const std::string& bundle) : manifest_(std::move(manifest)) {
    if (!bundle.empty()) capture_ = std::make_unique<asr::voice::NavigatorRepeatCapture>(bundle);
  }
  ~Worker() { Stop(); }

  void Start() { thread_ = std::thread(&Worker::Run, this); }
  const char* Submit(asr::tts::TtsRequest request) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!ready_ || fault_ || stopping_) return "NOT_READY";
    if (busy_ || capturing_ || capture_armed_) return "BUSY";
    if (mode_ == "asr" && (last_transcript_.empty() || request.utf8_text != last_transcript_))
      return "REPLAY_TEXT_MISMATCH";
    busy_ = true;
    phase_ = voice_state_ = "SYNTHESIZING";
    request_ = std::move(request);
    cv_.notify_one();
    return nullptr;
  }
  std::vector<Event> Drain() {
    std::lock_guard<std::mutex> lock(mutex_);
    std::vector<Event> result;
    result.reserve(events_.size());
    while (!events_.empty()) {
      result.push_back(std::move(events_.front()));
      events_.pop_front();
    }
    if (waveform_) {
      result.push_back({std::move(*waveform_)});
      waveform_.reset();
    }
    return result;
  }
  bool ready() const { std::lock_guard<std::mutex> lock(mutex_); return ready_; }
  bool fault() const { std::lock_guard<std::mutex> lock(mutex_); return fault_; }
  std::string profile() const { std::lock_guard<std::mutex> lock(mutex_); return profile_; }
  std::string phase() const { std::lock_guard<std::mutex> lock(mutex_); return phase_; }
  bool busy() const { std::lock_guard<std::mutex> lock(mutex_); return busy_; }
  bool modes_available() const { return capture_ != nullptr; }
  bool SetMode(const std::string& mode) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!capture_ || !ready_ || busy_ || stopping_ || fault_) return false;
    if (mode_ == mode) return true;
    mode_ = mode;
    capture_armed_ = false;
    finish_capture_ = false;
    ++mode_generation_;
    ClearCaptureResult();
    waveform_.reset();
    voice_state_ = capturing_ ? "TRANSCRIBING" : "IDLE";
    cv_.notify_one();
    return true;
  }
  bool ControlCapture(const std::string& operation) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!capture_ || !ready_ || mode_ == "tts" || busy_ || stopping_ || fault_ ||
        voice_state_ == "TRANSCRIBING") return false;
    if (operation == "capture_stop") {
      if (!capture_armed_) return false;
      capture_armed_ = false;
      finish_capture_ = capturing_;
      voice_state_ = capturing_ ? "TRANSCRIBING" : "IDLE";
    } else {
      if (operation == "capture_start" && capture_armed_) return false;
      if (operation == "capture_restart") {
        ++mode_generation_;
        waveform_.reset();
      }
      capture_armed_ = true;
      finish_capture_ = false;
      ClearCaptureResult();
      if (operation == "capture_restart" && capturing_) voice_state_ = "TRANSCRIBING";
    }
    cv_.notify_one();
    return true;
  }
  bool SetAudio(unsigned mic, unsigned speaker) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (!capture_ || !ready_ || stopping_ || fault_) return false;
    mic_sensitivity_ = mic;
    speaker_level_ = speaker;
    return true;
  }
  void Snapshot(Json* wire) const {
    std::lock_guard<std::mutex> lock(mutex_);
    (*wire)["mode"] = mode_;
    (*wire)["voice_state"] = fault_ ? "FAULT" : voice_state_;
    (*wire)["mic_sensitivity"] = mic_sensitivity_;
    (*wire)["speaker_level"] = speaker_level_;
    (*wire)["capture_armed"] = capture_armed_;
  }
  void Stop() {
    {
      std::lock_guard<std::mutex> lock(mutex_);
      stopping_ = true;
      cv_.notify_one();
    }
    if (thread_.joinable()) thread_.join();
  }

 private:
  void ClearCaptureResult() {
    last_transcript_.clear();
    const auto stale = [](const Event& event) {
      return event.wire.value("type", std::string()) == "asr_final";
    };
    events_.erase(std::remove_if(events_.begin(), events_.end(), stale), events_.end());
  }

  void Push(Json event, bool terminal = false, bool fault = false) {
    std::lock_guard<std::mutex> lock(mutex_);
    const auto type = event.value("type", std::string());
    if (type == "tts_state") {
      phase_ = event.value("state", std::string("SYNTHESIZING"));
      voice_state_ = phase_;
      const auto request_id = event.value("request_id", std::string());
      for (auto it = events_.begin(); it != events_.end(); ++it) {
        if (!it->terminal && it->wire.value("type", std::string()) == "tts_state" &&
            it->wire.value("request_id", std::string()) == request_id) {
          *it = {std::move(event), terminal, fault};
          return;
        }
      }
    }
    if (events_.size() >= 16) {
      const auto old = std::find_if(events_.begin(), events_.end(), [](const Event& e) { return !e.terminal; });
      if (old != events_.end()) events_.erase(old);
    }
    if (events_.size() < 16 || terminal) events_.push_back({std::move(event), terminal, fault});
    if (terminal) {
      busy_ = false;
      voice_state_ = fault ? "FAULT" : "IDLE";
    }
    if (fault) fault_ = true;
  }
  void State(const std::string& request_id, const char* state) {
    Push({{"v", 2}, {"type", "tts_state"}, {"instance", instance_},
          {"request_id", request_id}, {"state", state}});
  }
  void Wave(bool input, const std::vector<std::array<int, 2>>& bins) {
    // Keep one optional latest record, independently of events with reliable delivery.
    waveform_ = {{"type", "waveform"}, {"v", 2}, {"channel", input ? "input" : "output"},
                 {"seq", ++wave_sequence_[input ? 0 : 1]}, {"bins", bins}};
  }

  void CaptureOne(std::uint64_t generation) {
    std::string text, error;
    using Directive = asr::voice::CaptureDirective;
    const auto control = [&] {
      std::lock_guard<std::mutex> lock(mutex_);
      if (stopping_ || mode_generation_ != generation) return Directive::kCancel;
      if (finish_capture_) return Directive::kFinish;
      return Directive::kRecord;
    };
    const bool healthy = capture_->Capture(control, [&](const char* state) {
      std::lock_guard<std::mutex> lock(mutex_);
      if (mode_generation_ == generation && std::string_view(state) != "LISTENING" &&
          (!finish_capture_ || std::string_view(state) == "FAULT"))
        voice_state_ = state;
    }, [&](const auto& bins) {
      std::lock_guard<std::mutex> lock(mutex_);
      if (mode_generation_ == generation) Wave(true, bins);
    }, &text, &error);
    {
      std::lock_guard<std::mutex> lock(mutex_);
      capturing_ = false;
      if (!healthy) {
        if (!error.empty()) std::cerr << "ASR capture fault: " << error << '\n';
        capture_armed_ = false;
        finish_capture_ = false;
        ClearCaptureResult();
        fault_ = true;
      }
      if (!healthy || stopping_ || mode_generation_ != generation) {
        if (!fault_ && !capture_armed_) voice_state_ = "IDLE";
        return;
      }
      capture_armed_ = false;
      finish_capture_ = false;
      voice_state_ = "IDLE";
      if (text.empty()) {
        if (events_.size() < 16)
          events_.push_back({Json{{"type", "error"}, {"v", 2}, {"error", "NO_SPEECH"}}});
        return;
      }
      const auto epoch = ++capture_epoch_;
      // There is one ASR final per utterance. The serial loop always drains
      // this event before it starts another capture with a nonempty result.
      if (events_.size() >= 16) {
        fault_ = true;
        return;
      }
      last_transcript_ = std::move(text);
      events_.push_back({Json{{"v", 2}, {"type", "asr_final"}, {"epoch", std::to_string(epoch)},
                              {"text", last_transcript_}}});
    }
  }

  void EmitOutput(const asr::audio::NavigatorPreparedPlayback& pcm, unsigned first) {
    constexpr unsigned kFramesPerUpdate = 7200;  // 150 ms at 48 kHz.
    const unsigned frames = std::min(kFramesPerUpdate, pcm.frame_count - first);
    const unsigned count = std::min(24U, frames);
    std::vector<std::array<int, 2>> bins;
    bins.reserve(count);
    for (unsigned i = 0; i < count; ++i) {
      int low = 32767, high = -32768;
      for (unsigned f = first + i * frames / count; f < first + (i + 1) * frames / count; ++f) {
        const unsigned raw = pcm.bytes[4 * f] | (unsigned(pcm.bytes[4 * f + 1]) << 8);
        const int value = raw < 32768 ? int(raw) : int(raw) - 65536;
        low = std::min(low, value);
        high = std::max(high, value);
      }
      bins.push_back({low, high});
    }
    std::lock_guard<std::mutex> lock(mutex_);
    Wave(false, bins);
  }
  void Run() {
    asr::tts::TtsEngine engine;
    struct stat output_device{};
    const char* init_error = nullptr;
    if (::stat("/dev/asr-playback", &output_device) != 0 || !S_ISCHR(output_device.st_mode)) {
      init_error = "OUTPUT_DEVICE_UNAVAILABLE";
    } else {
      init_error = engine.Prepare(manifest_);
    }
    std::string capture_error;
    if (!init_error && capture_ && !capture_->Prepare(&capture_error))
      init_error = capture_error.empty() ? "ASR_INITIALIZATION_FAILED" : capture_error.c_str();
    {
      std::lock_guard<std::mutex> lock(mutex_);
      if (init_error == nullptr) {
        profile_ = engine.profile().identity;
        ready_ = true;
      } else {
        fault_ = true;
        std::cerr << "TTS serial initialization failed: " << init_error << '\n';
      }
    }
    asr::audio::NavigatorPlayback playback;
    for (;;) {
      std::optional<asr::tts::TtsRequest> request;
      std::uint64_t capture_generation = 0;
      {
        std::unique_lock<std::mutex> lock(mutex_);
        cv_.wait(lock, [&] {
          return stopping_ || request_ || (capture_ && ready_ && !fault_ && capture_armed_);
        });
        if (stopping_ && !request_) return;
        request = std::move(request_);
        request_.reset();
        if (!request) {
          capture_generation = mode_generation_;
          capturing_ = true;
        }
      }
      if (request) Speak(*request, engine, playback);
      else CaptureOne(capture_generation);
    }
  }

  void Speak(const asr::tts::TtsRequest& request, asr::tts::TtsEngine& engine,
             asr::audio::NavigatorPlayback& playback) {
    State(request.request_id, "SYNTHESIZING");
    std::vector<asr::tts::TtsSegment> plan;
    const char* error = engine.BuildPlan(request, &plan);
    unsigned speaker_level;
    {
      std::lock_guard<std::mutex> lock(mutex_);
      speaker_level = speaker_level_;
    }
    std::uint64_t confirmed = 0;
    bool any_confirmed = false;
    bool uncertain = false;
    if (!error) {
      for (const auto& segment : plan) {
        std::unique_ptr<asr::tts::OwnedAudioBlock> block;
        error = engine.Synthesize(segment, &block);
        if (error || !block || block->num_frames() == 0) {
          if (!error) error = "SYNTHESIS_ERROR";
          break;
        }
        asr::audio::NavigatorPreparedPlayback prepared;
        if (playback.Prepare(block->samples().data(), block->num_frames(),
                             block->sample_rate(), &prepared,
                             static_cast<float>(speaker_level) / 100.0f) !=
            asr::audio::NavigatorPlaybackCode::kOk) {
          error = "OUTPUT_CONVERSION_ERROR";
          break;
        }
        State(request.request_id, "PLAYING");
        asr::audio::NavigatorPlaybackResult played;
        asr::audio::NavigatorPlaybackCode code;
        if (capture_) {
          // The preview is the PCM submitted to TX on a nominal 48 kHz timebase.
          auto playback_job = std::async(std::launch::async, [&] {
            return playback.Play(prepared, &played);
          });
          const auto start = Clock::now();
          unsigned first = 0;
          do {
            if (first < prepared.frame_count) EmitOutput(prepared, first);
            first += 7200;
          } while (playback_job.wait_until(start + (first / 7200) * 150ms) !=
                   std::future_status::ready);
          code = playback_job.get();
        } else {
          code = playback.Play(prepared, &played);
        }
        if (code != asr::audio::NavigatorPlaybackCode::kOk || !played.accepted ||
            !played.exact_e_tag || !played.drained_and_muted) {
          uncertain = true;
          error = "IO_ERROR";
          break;
        }
        confirmed += played.sent_frames;
        any_confirmed = any_confirmed || played.sent_frames != 0;
        State(request.request_id, "DRAINING");
      }
    }
    const bool completed = error == nullptr && !uncertain;
    Json end = {{"v", 2}, {"type", "tts_end"}, {"instance", instance_},
                {"request_id", request.request_id},
                {"outcome", completed ? "COMPLETED" : "ERROR"},
                {"resources_safe", !uncertain},
                {"partial_played", completed ? Json(false) : (uncertain && !any_confirmed ? Json("unknown") : Json(any_confirmed))},
                {"confirmed_output_frames", uncertain ? Json(nullptr) : Json(std::to_string(confirmed))}};
    if (!completed) end["error"] = error ? error : "IO_ERROR";
    Push(std::move(end), true, uncertain);
  }

  std::string manifest_;
  const std::string instance_ = Instance();
  mutable std::mutex mutex_;
  std::condition_variable cv_;
  std::optional<asr::tts::TtsRequest> request_;
  std::optional<Json> waveform_;
  std::uint64_t wave_sequence_[2]{};
  std::unique_ptr<asr::voice::NavigatorRepeatCapture> capture_;
  std::uint64_t mode_generation_ = 1;
  std::uint64_t capture_epoch_ = 0;
  std::string mode_ = "tts";
  std::string last_transcript_;
  std::string voice_state_ = "IDLE";
  unsigned mic_sensitivity_ = 50;
  unsigned speaker_level_ = 100;
  std::deque<Event> events_;
  std::thread thread_;
  std::string profile_;
  std::string phase_ = "BOOT";
  bool ready_ = false;
  bool busy_ = false;
  bool capturing_ = false;
  bool capture_armed_ = false;
  bool finish_capture_ = false;
  bool fault_ = false;
  bool stopping_ = false;
};

class App {
 public:
  App(std::string manifest, const std::string& bundle)
      : worker_(std::move(manifest), bundle), instance_(Instance()) {
    worker_.Start();
  }
  void Receive(const Frame& frame) {
    if (link_failed_) return;
    if (!output_.CanReply()) { link_failed_ = true; return; }
    const auto request = Parse(frame);
    if (!request) { Error("INVALID_REQUEST"); return; }
    if (!request->contains("v") || !(*request)["v"].is_number_integer() || (*request)["v"] != 2) {
      Reject(request->value("id", Json(nullptr)), "UNSUPPORTED_VERSION"); return;
    }
    if (!request->contains("id") || !Id((*request)["id"]) ||
        !request->contains("instance") || !Id((*request)["instance"]) ||
        !request->contains("op") || !request->at("op").is_string()) {
      Error("INVALID_REQUEST"); return;
    }
    const auto id = request->at("id");
    if (request->at("instance") != instance_) { Reject(id, "INSTANCE_MISMATCH"); return; }
    const auto op = request->at("op").get<std::string>();
    if (op == "status") {
      if (request->size() != 4 || frame.wire_bytes > kStatusFrameBytes) {
        Reject(id, "INVALID_REQUEST"); return;
      }
      auto reply = Base("reply");
      reply["id"] = id; reply["ok"] = true;
      reply["state"] = StateName(); reply["session"] = nullptr;
      reply["active_request_id"] = active_request_.empty() ? Json(nullptr) : Json(active_request_);
      reply["pending_request_id"] = nullptr;
      if (!last_end_.is_null()) reply["last_tts_end"] = last_end_;
      if (worker_.modes_available()) worker_.Snapshot(&reply);
      Send(std::move(reply), kStatusFrameBytes);
      return;
    }
    if (op == "set_mode" || op == "set_audio" || op == "capture_start" ||
        op == "capture_stop" || op == "capture_restart") {
      Configure(*request, frame, id, op);
      return;
    }
    if (op != "speak") { Reject(id, "INVALID_REQUEST"); return; }
    if (request->size() != 5 || !request->contains("text") || !request->at("text").is_string() ||
        frame.wire_bytes > kSpeakFrameBytes) { Reject(id, "INVALID_REQUEST"); return; }
    if (seen_ids_.count(id.get<std::string>())) { Reject(id, "INVALID_REQUEST"); return; }
    if (fault_ || worker_.fault()) { Reject(id, "NOT_READY"); return; }
    if (active_) { Reject(id, "BUSY"); return; }
    if (!worker_.ready()) { Reject(id, "NOT_READY"); return; }
    asr::tts::TtsRequest tts_request{"tts-" + std::to_string(++tts_counter_), generation_++,
                                    request->at("text").get<std::string>()};
    if (const char* invalid = asr::tts::ValidateRequest(tts_request)) {
      Reject(id, std::string_view(invalid) == "TEXT_TOO_LARGE" ? "TEXT_LIMIT" : "INVALID_REQUEST"); return;
    }
    const auto request_id = tts_request.request_id;
    if (const char* error = worker_.Submit(std::move(tts_request))) { Reject(id, error); return; }
    Remember(id.get<std::string>());
    active_ = true;
    active_request_ = request_id;
    auto reply = Base("reply");
    reply["id"] = id; reply["ok"] = true; reply["accepted"] = true;
    reply["request_id"] = active_request_;
    Send(std::move(reply));
  }
  void Tick(Clock::time_point now) {
    for (auto& event : worker_.Drain()) {
      event.wire["instance"] = instance_;
      if (event.wire.value("type", std::string()) == "tts_end") {
        last_end_ = event.wire;
        active_ = false;
        active_request_.clear();
      }
      if (event.fault) fault_ = true;
      if (!link_failed_) {
        if (event.terminal) {
          Json final_state = Base("tts_state");
          final_state["request_id"] = event.wire.value("request_id", std::string());
          final_state["state"] = worker_.phase();
          if (!output_.Terminal({Wire(final_state), Wire(event.wire)})) link_failed_ = true;
        } else if (event.wire.value("type", std::string()) == "tts_state") {
          auto progress = Wire(event.wire);
          if (progress.size() <= 1024) output_.Partial(std::move(progress));
        } else if (event.wire.value("type", std::string()) == "waveform") {
          output_.Telemetry(Wire(event.wire));
        } else {
          Send(std::move(event.wire));
        }
      }
    }
    if (worker_.modes_available() && !link_failed_) {
      auto voice = Base("voice_state");
      worker_.Snapshot(&voice);
      voice["state"] = voice["voice_state"];
      if (voice["state"] != last_voice_state_) {
        last_voice_state_ = voice["state"];
        Send(std::move(voice));
      }
    }
    if (!hello_sent_ || now - last_hello_ >= 2s) {
      Json hello = Base("hello");
      hello["protocol"] = "voice_serial_v2";
      hello["profile"] = worker_.profile();
      hello["residency"] = worker_.modes_available() ? "DUAL_RESIDENT_SERIAL" : "SINGLE_RESIDENT_SERIAL";
      hello["state"] = StateName();
      hello["session"] = nullptr;
      hello["active_request_id"] = active_request_.empty() ? Json(nullptr) : Json(active_request_);
      hello["pending_request_id"] = nullptr;
      hello["capabilities"] = worker_.ready() && !fault_ ? Json::array({"tts_speak"}) : Json::array();
      if (worker_.modes_available()) {
        worker_.Snapshot(&hello);
        hello["voice_modes"] = Json::array();
        hello["audio_controls"] = false;
        if (worker_.ready() && !worker_.fault() && !fault_) {
          for (const auto* capability : {"voice_modes", "audio_controls", "waveform",
                                         "capture_controls", "manual_replay"})
            hello["capabilities"].push_back(capability);
          hello["voice_modes"] = {"asr", "tts"};
          hello["audio_controls"] = true;
        } else {
          hello["capabilities"] = Json::array();
        }
      }
      hello["validation_mode"] = true;
      hello["deployable"] = false;
      output_.Hello(Wire(hello));
      hello_sent_ = true; last_hello_ = now;
    }
    if (!link_failed_ && !output_.Pump(port_fd_, now)) link_failed_ = true;
  }
  void SetFd(int fd) { port_fd_ = fd; }
  bool failed() const { return link_failed_; }
  bool may_exit() const { return !active_; }
  void Shutdown() { worker_.Stop(); }
 private:
  const char* StateName() const {
    if (fault_ || worker_.fault()) return "FAULT";
    if (!worker_.ready()) return "BOOT";
    if (active_ || worker_.busy()) {
      const auto phase = worker_.phase();
      if (phase == "PLAYING") return "PLAYING";
      if (phase == "DRAINING") return "DRAINING";
      return "SYNTHESIZING";
    }
    return "READY";
  }
  Json Base(const char* type) const { return {{"v", 2}, {"type", type}, {"instance", instance_}}; }
  void Remember(const std::string& id) {
    seen_ids_.insert(id);
    id_order_.push_back(id);
    if (id_order_.size() > 128) {
      seen_ids_.erase(id_order_.front());
      id_order_.pop_front();
    }
  }
  void Configure(const Json& request, const Frame& frame, const Json& id, const std::string& op) {
    if (!worker_.modes_available() || frame.wire_bytes > kStatusFrameBytes ||
        seen_ids_.count(id.get<std::string>())) {
      Reject(id, "INVALID_REQUEST"); return;
    }
    if (!worker_.ready() || worker_.fault() || fault_) {
      Reject(id, "NOT_READY"); return;
    }
    bool success;
    if (op == "set_mode") {
      if (request.size() != 5 || !request.contains("mode") || !request["mode"].is_string()) {
        Reject(id, "INVALID_REQUEST"); return;
      }
      const auto mode = request["mode"].get<std::string>();
      if (mode != "asr" && mode != "tts") {
        Reject(id, "INVALID_REQUEST"); return;
      }
      success = worker_.SetMode(mode);
    } else if (op == "set_audio") {
      const auto level = [](const Json& object, const char* name) -> std::optional<unsigned> {
        const auto field = object.find(name);
        if (field == object.end() || !field->is_number_integer()) return std::nullopt;
        if (field->is_number_unsigned()) {
          const auto value = field->get<std::uint64_t>();
          if (value <= 100) return static_cast<unsigned>(value);
        } else {
          const auto value = field->get<std::int64_t>();
          if (value >= 0 && value <= 100) return static_cast<unsigned>(value);
        }
        return std::nullopt;
      };
      const auto mic = level(request, "mic_sensitivity");
      const auto speaker = level(request, "speaker_level");
      if (request.size() != 6 || !mic || !speaker) {
        Reject(id, "INVALID_REQUEST"); return;
      }
      success = worker_.SetAudio(*mic, *speaker);
    } else {
      if (request.size() != 4) { Reject(id, "INVALID_REQUEST"); return; }
      success = worker_.ControlCapture(op);
    }
    if (!success) { Reject(id, "BUSY"); return; }
    Remember(id.get<std::string>());
    auto reply = Base("reply");
    reply["id"] = id;
    reply["ok"] = true;
    reply["accepted"] = true;
    worker_.Snapshot(&reply);
    Send(std::move(reply));
    hello_sent_ = false;
  }
  void Send(Json value, std::size_t limit = kFrameBytes) {
    auto wire = Wire(value);
    if (wire.size() > limit || !output_.Reply(std::move(wire))) link_failed_ = true;
  }
  void Reject(Json id, const std::string& error) {
    auto reply = Base("reply"); reply["id"] = std::move(id); reply["ok"] = false;
    reply["error"] = error; Send(std::move(reply));
  }
  void Error(const char* error) { auto frame = Base("error"); frame["error"] = error; Send(std::move(frame)); }

  Worker worker_;
  const std::string instance_;
  OutputQueue output_;
  int port_fd_ = -1;
  std::set<std::string> seen_ids_;
  std::deque<std::string> id_order_;
  std::string active_request_;
  std::uint64_t generation_ = 1;
  std::uint32_t tts_counter_ = 0;
  Json last_end_ = nullptr;
  Json last_voice_state_ = nullptr;
  Clock::time_point last_hello_{};
  bool hello_sent_ = false;
  bool active_ = false;
  bool fault_ = false;
  bool link_failed_ = false;
};

int Run(SerialPort& port, const std::string& profile, const std::string& bundle) {
  App app(profile, bundle); app.SetFd(port.fd()); LineFramer framer(kSpeakFrameBytes);
  while (!exit_requested || !app.may_exit()) {
    app.Tick(Clock::now());
    if (app.failed()) {
      if (app.may_exit()) break;
      poll(nullptr, 0, 20);
      continue;
    }
    if (exit_requested) {
      poll(nullptr, 0, 20);
      continue;
    }
    pollfd incoming{port.fd(), POLLIN, 0};
    const int ready = poll(&incoming, 1, 20);
    if (ready < 0 && errno == EINTR) continue;
    if (ready < 0 || (incoming.revents & (POLLHUP | POLLERR | POLLNVAL))) break;
    if (incoming.revents & POLLIN) {
      char bytes[1024];
      const auto count = read(port.fd(), bytes, sizeof(bytes));
      if (count > 0) {
        for (const auto& frame : framer.Feed({bytes, static_cast<std::size_t>(count)})) app.Receive(frame);
      } else if (count == 0 || (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) break;
    }
  }
  app.Shutdown();
  return app.failed() ? 1 : 0;
}
}  // namespace
}  // namespace asr::serial

int main(int argc, char** argv) {
  using namespace asr::serial;
  const bool pty = argc >= 4 && std::string_view(argv[1]) == "--pty";
  const bool uart = argc >= 3 && std::string_view(argv[1]) == "--navigator-uart";
  const int base = pty ? 4 : 3;
  const bool with_bundle = argc == base + 2 && std::string_view(argv[base]) == "--voice-bundle";
  if ((!pty && !uart) || (argc != base && !with_bundle)) {
    std::cerr << "usage: navigator_tts_serial --pty /dev/pts/N PROFILE [--voice-bundle BUNDLE]\n"
                 "       navigator_tts_serial --navigator-uart PROFILE [--voice-bundle BUNDLE]\n";
    return 2;
  }
  auto port = pty ? SerialPort::OpenMockPty(argv[2]) : SerialPort::OpenNavigatorLabUart();
  if (!port) {
    std::cerr << (pty ? "could not open exclusive Linux PTY\n"
                      : "lab UART requires console release and configured USB maintenance\n");
    return 1;
  }
  std::signal(SIGINT, SignalExit); std::signal(SIGTERM, SignalExit);
  return Run(*port, pty ? argv[3] : argv[2], with_bundle ? argv[base + 1] : "");
}
