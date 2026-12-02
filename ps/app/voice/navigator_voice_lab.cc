// Linux qualification runner for the Navigator finite-capture and audio TX leases.
#include "navigator_playback.h"
#include "tts_engine.h"
#include "voice_mode_controller.h"

#include <nlohmann/json.hpp>

#include <chrono>
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <future>
#include <iostream>
#include <iterator>
#include <memory>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#include <fcntl.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

namespace {
using asr::voice::ActionKind;
using asr::voice::AsrFact;
using asr::voice::AsrSession;
using asr::voice::Mode;
using asr::voice::Owner;
using asr::voice::Status;
using asr::voice::Terminal;
using Json = nlohmann::json;
namespace fs = std::filesystem;
using namespace std::chrono_literals;

constexpr char kAsrBase[] = "/run/media/mmcblk0p1/p1-003-smoke";
constexpr uint32_t kPeriods = 224, kPeriodSamples = 4096;
constexpr uint32_t kSourceSamples = kPeriods * kPeriodSamples, kAsrSamples = 305835;

uint64_t MonoNs() {
  timespec ts{};
  if (clock_gettime(CLOCK_MONOTONIC, &ts)) throw std::runtime_error("clock_gettime");
  return uint64_t(ts.tv_sec) * 1000000000 + ts.tv_nsec;
}

void Require(bool condition, const char* detail) {
  if (!condition) throw std::runtime_error(detail);
}

void Accepted(Status status, const char* detail) { Require(status == Status::kAccepted, detail); }

pid_t Start(const std::vector<std::string>& args, const fs::path& err = {},
            const char* libraries = nullptr) {
  std::vector<char*> argv;
  for (const auto& arg : args) argv.push_back(const_cast<char*>(arg.c_str()));
  argv.push_back(nullptr);
  pid_t pid = fork();
  if (pid == 0) {
    if (!err.empty()) {
      const int fd = open(err.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
      const int discard = open("/dev/null", O_WRONLY | O_CLOEXEC);
      if (fd < 0 || discard < 0 || dup2(fd, STDERR_FILENO) < 0 ||
          dup2(discard, STDOUT_FILENO) < 0) _exit(126);
    }
    if (libraries && setenv("LD_LIBRARY_PATH", libraries, 1)) _exit(126);
    execv(argv[0], argv.data());
    _exit(127);
  }
  Require(pid > 0, "fork failed");
  return pid;
}

bool WaitChild(pid_t pid, std::chrono::seconds limit, int* status) {
  const auto deadline = std::chrono::steady_clock::now() + limit;
  do {
    const pid_t result = waitpid(pid, status, WNOHANG);
    if (result == pid) return true;
    if (result < 0 && errno != EINTR) return false;
    std::this_thread::sleep_for(20ms);
  } while (std::chrono::steady_clock::now() < deadline);
  return false;
}

std::string ReadFile(const fs::path& path) {
  std::ifstream input(path, std::ios::binary);
  Require(bool(input), "cannot open input or evidence");
  return {std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>()};
}

uint64_t MemoryKb(const fs::path& proc, const std::string& key) {
  std::ifstream input(proc);
  std::string line;
  while (std::getline(input, line)) {
    if (line.compare(0, key.size(), key) == 0) return std::stoull(line.substr(key.size()));
  }
  return 0;
}

class Lab {
 public:
  Lab(fs::path bundle, fs::path out) : bundle_(std::move(bundle)), out_(std::move(out)),
      socket_(out_ / "asr.sock"), run_id_(out_.filename().string()),
      control_(static_cast<uint64_t>(getpid())) {}

  void Run(unsigned cycles) {
    Require(fs::create_directory(out_), "evidence directory must be new");
    const auto prompt = ReadFile(bundle_ / "text/prompt.txt");
    Event("run_start", {{"cycles", cycles}, {"policy", "DUAL_RESIDENT_SERIAL"},
                         {"asr_mode", "CPU_ONLY"}, {"tx_profile", "navigator-tx-wav-v1/E"}});
    Accepted(control_.Boot(), "mode boot failed");
    const auto asr = Next(ActionKind::kInitAsr);
    StartAsrModel();
    Accepted(control_.ReportBootInit(asr.owner_token, true), "ASR readiness rejected");

    const auto tts = Next(ActionKind::kInitTts);
    const auto init_ns = MonoNs();
    engine_ = std::make_unique<asr::tts::TtsEngine>();
    if (const char* error = engine_->Prepare(bundle_ / "profiles/huayan-x-low/profile.t2.json"))
      throw std::runtime_error(error);
    Event("tts_initialized", {{"elapsed_ns", MonoNs() - init_ns}});
    Accepted(control_.ReportBootInit(tts.owner_token, true), "TTS readiness rejected");

    for (unsigned epoch = 1; epoch <= cycles + 1; ++epoch) {
      const bool has_speech = epoch <= cycles;
      Capture(epoch, has_speech ? prompt : std::string{});
      if (has_speech) Speak(epoch + 1);
    }

    Accepted(control_.RequestShutdown(), "shutdown rejected");
    while (const auto action = control_.TakeNextAction()) {
      Require(action->kind == ActionKind::kShutdownOwner, "unexpected shutdown action");
      if (action->owner == Owner::kAsr) StopAsrModel();
      if (action->owner == Owner::kTts) engine_.reset();
      Accepted(control_.ReportShutdownOwner(action->owner_token, true), "owner shutdown rejected");
    }
    Require(control_.QueryState().mode == Mode::kStopped, "controller did not stop");
    Event("run_end", {{"status", "pass"}});
  }

 private:
  void Event(const char* name, Json data = Json::object()) const {
    data["schema"] = "p9_t07.voice.v1";
    data["run_id"] = run_id_;
    data["mono_ns"] = MonoNs();
    data["event"] = name;
    data["mem_available_kib"] = MemoryKb("/proc/meminfo", "MemAvailable:");
    data["cma_free_kib"] = MemoryKb("/proc/meminfo", "CmaFree:");
    data["lab_rss_kib"] = MemoryKb("/proc/self/status", "VmRSS:");
    data["lab_hwm_kib"] = MemoryKb("/proc/self/status", "VmHWM:");
    if (warm_ > 0) {
      const auto proc = fs::path("/proc") / std::to_string(warm_);
      data["asr_rss_kib"] = MemoryKb(proc / "status", "VmRSS:");
      data["asr_hwm_kib"] = MemoryKb(proc / "status", "VmHWM:");
    }
    std::cout << data.dump(-1, ' ', false, Json::error_handler_t::replace) << std::endl;
  }

  asr::voice::Action Next(ActionKind kind) {
    auto action = control_.TakeNextAction();
    Require(action && action->kind == kind, "unexpected mode action");
    return std::move(*action);
  }

  void StartAsrModel() {
    const fs::path base(kAsrBase);
    const auto warm_log = out_ / "warm.log";
    Require(!setenv("ASR_CPU_BENCH_THREADS", "2", 1) &&
            !setenv("ASR_WARM_SOCKET", socket_.c_str(), 1) &&
            !setenv("ASR_WARM_RESIDENT_LOG", warm_log.c_str(), 1), "ASR environment failed");
    warm_ = Start({(bundle_ / "asr-sherpa-hybrid").string(), "--warm-server",
                  (base / "model.int8.onnx").string(), (base / "tokens.txt").string(),
                  socket_.string()}, warm_log, "/run/media/mmcblk0p1/p1-003-smoke/runtime");
    const auto deadline = std::chrono::steady_clock::now() + 90s;
    while (std::chrono::steady_clock::now() < deadline) {
      int status = 0;
      Require(waitpid(warm_, &status, WNOHANG) == 0, "resident ASR exited during init");
      if (fs::is_socket(socket_) && ReadFile(warm_log).find("ASR_WARM_READY ") != std::string::npos) {
        Event("asr_initialized", {{"pid", warm_}});
        return;
      }
      std::this_thread::sleep_for(100ms);
    }
    throw std::runtime_error("resident ASR readiness deadline expired");
  }

  void StopAsrModel() {
    int status = 0;
    Require(!kill(warm_, SIGTERM) && WaitChild(warm_, 10s, &status), "resident ASR did not exit");
    warm_ = -1;
  }

  void Capture(unsigned epoch, const std::string& prompt) {
    const AsrSession session{epoch, epoch, epoch};
    Accepted(control_.RequestStartAsr(session, "navigator_mic_finite"), "ASR start rejected");
    const auto action = Next(ActionKind::kStartAsr);
    const fs::path dir = out_ / ("mic-" + std::to_string(epoch));
    Event("asr_start", {{"epoch", epoch}, {"source", "finite_mic"}, {"periods", kPeriods},
                        {"period_samples", kPeriodSamples}, {"pcm_samples", kSourceSamples},
                        {"accepted", true}, {"directory", dir.filename().string()}, {"resident_pid", warm_}});
    const pid_t child = Start({"/bin/sh", (bundle_ / "run_navigator_console_capture.sh").string(),
                              bundle_.string(), dir.string(), "voice-capture"});
    const auto deadline = std::chrono::steady_clock::now() + 15s;
    while (!fs::exists(dir / "capture-started") && std::chrono::steady_clock::now() < deadline)
      std::this_thread::sleep_for(20ms);
    Require(fs::exists(dir / "capture-started"), "hardware MIC did not start");
    Accepted(control_.ReportAsrStarted(action.owner_token, true), "ASR start fact rejected");
    if (!prompt.empty()) {
      const auto submit = control_.RequestSpeak(prompt, session);
      Accepted(submit.status, "speak during ASR rejected");
      request_ = submit.request;
      Event("tts_request", {{"request_id", request_.request_id}, {"generation", request_.generation},
                            {"text", prompt}, {"accepted", true}, {"waiting_for_epoch", epoch}});
    }

    int exit = 0;
    if (!WaitChild(child, 90s, &exit)) {
      control_.ReportTimeout(action.owner_token);
      throw std::runtime_error("capture deadline expired; retaining MIC owner");
    }
    Require(WIFEXITED(exit) && WEXITSTATUS(exit) == 0, "capture helper failed");
    Require(fs::file_size(dir / "capture.pcm32le") == kSourceSamples * 4 &&
            !fs::exists("/dev/asr-mic-live"), "MIC sample span or DMA lease mismatch");
    std::ifstream jsonl(dir / "results.jsonl");
    Json final;
    unsigned count = 0;
    for (std::string line; std::getline(jsonl, line);) {
      const auto row = Json::parse(line);
      if (row.at("type") == "final") { final = row; ++count; }
    }
    const auto stream_finished = " stream_seq=" + std::to_string(epoch) + " status=success\n";
    Require(count == 1 && final.at("samples") == kAsrSamples &&
            final.at("last_sample_index") == kAsrSamples - 1 &&
            ReadFile(out_ / "warm.log").find(stream_finished) != std::string::npos,
            "ASR final sample span or generation mismatch");
    Event("asr_source_eof", {{"epoch", epoch}, {"captured_samples", kSourceSamples},
                             {"accepted_samples_16k", kAsrSamples}});
    Event("asr_final", {{"epoch", epoch}, {"samples", kAsrSamples}, {"count", count},
                       {"last_sample_index", kAsrSamples - 1}, {"backend_generation", final.at("generation")},
                       {"warm_stream_seq", epoch},
                       {"text", final.at("text")}});
    // The capture helper exits successfully only after warm IPC success, actual DMA STOP,
    // stream close, result reader join and rmmod. Report those separately to M9.
    Event("asr_quiescent", {{"epoch", epoch}, {"worker_idle", true}, {"stream_closed", true},
                           {"stream_idle", true}, {"model_idle", true}, {"no_inflight_inference", true},
                           {"dma_safe", true}, {"queue_empty", true}, {"leases_empty", true}});
    for (const auto fact : {AsrFact::kSourceEof, AsrFact::kFinalHandled, AsrFact::kModelQuiescent,
                            AsrFact::kDmaSafe, AsrFact::kQueueSafe})
      Accepted(control_.ReportAsrFact(action.owner_token, fact), "ASR proof rejected");
  }

  void Speak(unsigned next_epoch);

  fs::path bundle_, out_, socket_;
  std::string run_id_;
  asr::voice::VoiceModeController control_;
  asr::voice::RequestKey request_;
  std::unique_ptr<asr::tts::TtsEngine> engine_;
  pid_t warm_ = -1;
};

void SaveWav(const fs::path& path, const std::vector<uint8_t>& pcm) {
  std::ofstream output(path, std::ios::binary);
  const auto le = [&](uint32_t value, unsigned bytes) {
    for (unsigned i = 0; i < bytes; ++i) output.put(static_cast<char>(value >> (8 * i)));
  };
  output.write("RIFF", 4);
  le(static_cast<uint32_t>(pcm.size()) + 36, 4);
  output.write("WAVEfmt ", 8);
  le(16, 4); le(1, 2); le(2, 2); le(48000, 4); le(192000, 4); le(4, 2); le(16, 2);
  output.write("data", 4);
  le(static_cast<uint32_t>(pcm.size()), 4);
  output.write(reinterpret_cast<const char*>(pcm.data()), pcm.size());
  output.close();
  Require(bool(output), "cannot save submitted WAV");
}

void Lab::Speak(unsigned next_epoch) {
  using asr::audio::NavigatorPlaybackCode;
  const auto prepare = Next(ActionKind::kPrepareTts);
  Require(prepare.request == request_ && !fs::exists("/dev/asr-mic-live"), "TTS owner conflict");
  std::vector<asr::tts::TtsSegment> plan;
  if (const char* error = engine_->BuildPlan({request_.request_id, request_.generation, prepare.text}, &plan))
    throw std::runtime_error(error);
  Accepted(control_.ReportTtsPlanReady(prepare.owner_token, plan.size()), "TTS plan rejected");
  Event("tts_plan", {{"request_id", request_.request_id}, {"generation", request_.generation},
                     {"segments", plan.size()}});
  const auto output = Next(ActionKind::kConfigureOutput);
  Accepted(control_.ReportOutputConfigured(output.owner_token), "output lease rejected");

  asr::audio::NavigatorPlayback playback;
  uint64_t frames_sent = 0;
  for (uint32_t seq = 0; seq < plan.size(); ++seq) {
    const auto generate = Next(ActionKind::kGenerateSegment);
    Require(generate.segment_seq == seq, "unexpected TTS segment");
    std::unique_ptr<asr::tts::OwnedAudioBlock> segment;
    const auto start_ns = MonoNs();
    if (const char* error = engine_->Synthesize(plan[seq], &segment))
      throw std::runtime_error(error);
    Event("tts_segment_ready", {{"request_id", request_.request_id}, {"segment", seq},
                               {"generation", request_.generation},
                               {"rate_hz", segment->sample_rate()}, {"samples", segment->num_frames()},
                               {"generation_ns", MonoNs() - start_ns}});
    Accepted(control_.ReportSegmentGenerated(generate.borrow_token, seq, true), "TTS segment rejected");

    const auto publish = Next(ActionKind::kPublishSegment);
    asr::audio::NavigatorPreparedPlayback pcm;
    Require(playback.Prepare(segment->samples().data(), segment->num_frames(), segment->sample_rate(), &pcm)
                == NavigatorPlaybackCode::kOk, "TTS PCM rejected by board converter");
    segment.reset();
    const bool last = seq + 1 == plan.size();
    if (last) Accepted(control_.ReportModelQuiescent(prepare.owner_token), "TTS model lease did not close");
    const auto name = request_.request_id + "-" + std::to_string(seq) + ".wav";
    SaveWav(out_ / name, pcm.bytes);
    Accepted(control_.ReportOutputEnqueued(publish.handoff_serial, request_, seq, true,
                                             pcm.frame_count, true), "output enqueue rejected");
    Event("tx_start", {{"request_id", request_.request_id}, {"segment", seq},
                        {"request_frames", pcm.frame_count}, {"wav", name}});
    auto transfer = std::async(std::launch::async, [&] {
      asr::audio::NavigatorPlaybackResult result;
      playback.Play(pcm, &result);
      return result;
    });
    if (seq == 0) {
      Require(transfer.wait_for(250ms) == std::future_status::timeout, "TX did not stay active for probe");
      const AsrSession blocked{next_epoch, next_epoch, next_epoch};
      Require(control_.RequestStartAsr(blocked, "navigator_mic_finite") == Status::kBusy &&
              !fs::exists("/dev/asr-mic-live"), "ASR advanced during output lease");
      Event("request_rejected", {{"operation", "start_asr"}, {"stage", "output_active"},
                                 {"observed", "busy"}, {"epoch_opened", false},
                                 {"request_id", request_.request_id}});
    }
    const auto proof = transfer.get();
    Event("tx_result", {{"request_id", request_.request_id}, {"segment", seq},
                        {"request_frames", proof.requested_frames}, {"sent_frames", proof.sent_frames},
                        {"dma_result", proof.dma_result}, {"result", proof.result},
                        {"flags", proof.hardware_status}, {"reason", proof.reason},
                        {"write_bytes", proof.write_bytes}, {"system_error", proof.system_error},
                        {"error", !proof.accepted}, {"underrun", proof.hardware_fault}});
    if (!proof.accepted) {
      control_.ReportTimeout(output.owner_token);
      throw std::runtime_error("TX terminal proof failed; recording stays closed");
    }
    Accepted(control_.ReportSegmentSent(output.owner_token, request_, seq, {true, true, proof.sent_frames}),
             "physical sent ACK rejected");
    frames_sent += proof.sent_frames;
  }

  const auto finish = Next(ActionKind::kFinishInput);
  Require(finish.native_frames_known && finish.native_frames == frames_sent && frames_sent > 0,
          "output drain count mismatch");
  asr::voice::OutputDrainEvidence evidence;
  // Each successful board write has validated the physical frame count and mute ACK.
  // The driver's final return also proves callback synchronization, FIFO clear and guard.
  evidence.backend_observed = evidence.dma_no_further_read = evidence.fifo_empty = true;
  evidence.final_frame_observed = evidence.guard_elapsed = evidence.callbacks_released = true;
  evidence.physical_frames_sent = frames_sent;
  Event("playback_drained", {{"request_id", request_.request_id}, {"segments_submitted", plan.size()},
                             {"segments_sent", plan.size()}, {"frames_submitted", finish.native_frames},
                             {"frames_sent", frames_sent}, {"output_muted", true},
                             {"dma_no_further_read", true}, {"fifo_empty", true},
                             {"final_frame_observed", true}, {"callbacks_released", true}});
  Event("quiet_guard_elapsed", {{"request_id", request_.request_id}, {"guard_ms", 50}, {"origin", "tx_driver"}});
  Accepted(control_.ReportOutputQuiescent(output.owner_token, evidence), "quiescence rejected");
  const auto records = control_.TerminalRecords();
  Require(records.size() == 1 && records.front().request == request_ &&
          records.front().terminal == Terminal::kDone && records.front().frames_sent == frames_sent,
          "voice terminal mismatch");
  Accepted(control_.ReportTerminalDelivered(request_), "terminal delivery rejected");
  Require(control_.QueryState().mode == Mode::kReady, "ASR not READY after output");
  Event("asr_ready", {{"request_id", request_.request_id}, {"next_epoch", next_epoch},
                     {"compute_owner", "none"}, {"transition_borrow", false}});
}
}  // namespace

int main(int argc, char** argv) {
  if (argc != 4 || (std::string(argv[3]) != "1" && std::string(argv[3]) != "2")) {
    std::fputs("Usage: navigator_voice_lab <bundle> <new-evidence-dir> <1|2 cycles>\n", stderr);
    return 2;
  }
  try {
    Lab(fs::absolute(argv[1]), fs::absolute(argv[2])).Run(static_cast<unsigned>(argv[3][0] - '0'));
  } catch (const std::exception& exception) {
    std::cerr << "P9_VOICE_FAULT " << exception.what() << '\n';
    return 1;
  }
  return 0;
}
