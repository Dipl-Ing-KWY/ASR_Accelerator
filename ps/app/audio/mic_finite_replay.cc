#include "audio_frontend.h"

#include <cerrno>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>
#include <fcntl.h>
#include <sys/stat.h>
#ifdef _WIN32
#include <io.h>
#include <windows.h>
#else
#include <unistd.h>
#endif

namespace {
using namespace asr::audio;
const std::size_t kPeriod = 4096;
const std::size_t kBlock = 1024;

void Require(bool ok, const char* why) {
  if (!ok) throw std::runtime_error(why);
}
std::uint64_t ParseEpoch(const char* p) {
  Require(p && *p, "empty epoch");
  std::uint64_t value = 0;
  for (; *p; ++p) {
    Require(*p >= '0' && *p <= '9', "epoch must be unsigned decimal");
    const unsigned digit = static_cast<unsigned>(*p - '0');
    Require(value <= ((std::numeric_limits<std::uint64_t>::max)() - digit) / 10,
            "epoch overflow");
    value = value * 10 + digit;
  }
  Require(value != 0, "epoch must be nonzero");
  return value;
}

// An exclusive temporary file and an atomic no-replace hard link ensure a
// failure never leaves a partial output under the requested name.
class OutputFile {
 public:
  explicit OutputFile(const std::string& name) : final_(name), file_(nullptr) {
    const auto now = std::chrono::steady_clock::now().time_since_epoch().count();
    for (unsigned i = 0; i < 100; ++i) {
      temporary_ = final_ + ".tmp." + std::to_string(now) + "." + std::to_string(i);
#ifdef _WIN32
      int fd = _open(temporary_.c_str(), _O_WRONLY | _O_CREAT | _O_EXCL | _O_BINARY,
                     _S_IREAD | _S_IWRITE);
      if (fd >= 0) { file_ = _fdopen(fd, "wb"); if (!file_) _close(fd); }
#else
      int fd = open(temporary_.c_str(), O_WRONLY | O_CREAT | O_EXCL, 0600);
      if (fd >= 0) { file_ = fdopen(fd, "wb"); if (!file_) close(fd); }
#endif
      if (fd >= 0) {
        if (!file_) std::remove(temporary_.c_str());
        break;
      }
      if (errno != EEXIST) break;
    }
    Require(file_ != nullptr, "cannot create temporary output");
  }
  ~OutputFile() {
    if (file_) std::fclose(file_);
    if (!temporary_.empty()) std::remove(temporary_.c_str());
  }
  void Write(float value) {
    std::uint32_t bits;
    std::memcpy(&bits, &value, sizeof(bits));
    const unsigned char b[4] = {static_cast<unsigned char>(bits),
        static_cast<unsigned char>(bits >> 8), static_cast<unsigned char>(bits >> 16),
        static_cast<unsigned char>(bits >> 24)};
    Require(std::fwrite(b, 1, sizeof(b), file_) == sizeof(b), "output write failed");
  }
  void Commit() {
    const int close_result = std::fclose(file_);
    file_ = nullptr;
    Require(close_result == 0, "output flush failed");
#ifdef _WIN32
    Require(CreateHardLinkA(final_.c_str(), temporary_.c_str(), nullptr) != 0,
            "cannot publish output (it may already exist)");
#else
    Require(link(temporary_.c_str(), final_.c_str()) == 0,
            "cannot publish output (it may already exist)");
#endif
    std::remove(temporary_.c_str());
    temporary_.clear();
  }
 private:
  std::string final_, temporary_;
  std::FILE* file_;
};

int Run(int argc, char** argv) {
  Require(argc == 5, "usage: mic_finite_replay <input.pcm32le> <output.f32le> <short|long> <epoch>");
  const std::string mode(argv[3]);
  Require(mode == "short" || mode == "long", "invalid capture mode");
  const std::uint64_t epoch = ParseEpoch(argv[4]);
  const std::size_t periods = mode == "short" ? 2 : 64;
  const std::size_t samples = periods * kPeriod;
  static_assert(sizeof(float) == 4 && std::numeric_limits<float>::is_iec559,
                "IEEE binary32 required");
  std::ifstream source(argv[1], std::ios::binary);
  Require(source.is_open(), "cannot open input");
  std::vector<std::uint8_t> bytes(samples * 4);
  source.read(reinterpret_cast<char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
  Require(source.gcount() == static_cast<std::streamsize>(bytes.size()) && !source.bad(),
          "input length mismatch");
  char extra;
  source.read(&extra, 1);
  Require(source.eof() && !source.bad() && source.gcount() == 0, "input length mismatch");
  for (std::size_t i = 0; i < samples; ++i) {
    const std::uint8_t sign = (bytes[4*i+2] & 0x80) ? 0xff : 0;
    Require(bytes[4*i+3] == sign, "invalid 24-bit sign extension");
  }
  OutputFile output(argv[2]);
  PeriodIngest ingest;
  StreamResampler resampler;
  WaveQueue queue(8, kBlock, 8*kBlock);
  AudioEpochCoordinator coordinator;
  const AudioFrontendConfig config{48000, 24, {48000,16000,7600.0f,6}, 16000, kBlock};
  AudioFrontend frontend(&ingest, &resampler, &queue, &coordinator, config);
  const auto bound = frontend.BindInitial(epoch, 1);
  Require(bound.status == AudioStatus::kOk && bound.actions == kCreateStream,
          "frontend bind failed");
  Require(frontend.OnStreamReady(epoch, 1, true).actions == kStartCapture,
          "frontend stream not ready");
  std::uint64_t releases=0, consumed=0, produced=0, eof_count=0;
  const auto drain = [&]() {
    AudioEvent event;
    AudioStatus status = queue.TryPop(&event);
    while (status == AudioStatus::kOk) {
      Require(eof_count == 0, "event after EOF");
      if (event.kind == EventKind::kData) {
        const auto& block = event.data;
        Require(block.epoch() == epoch && block.sample_rate_hz() == 16000 &&
                block.first_model_sample_index() == produced && block.size() > 0,
                "noncontiguous output block");
        for (std::size_t i=0; i<block.size(); ++i) {
          Require(std::isfinite(block.data()[i]), "nonfinite output");
          output.Write(block.data()[i]);
        }
        produced += block.size();
      } else {
        Require(event.kind == EventKind::kEof && event.eof.epoch == epoch &&
                event.eof.total_source_samples == consumed &&
                event.eof.total_output_samples == produced, "invalid EOF");
        ++eof_count;
      }
      status = queue.TryPop(&event);
    }
    Require(status == AudioStatus::kEmpty, "queue drain failed");
  };
  for (std::size_t i=0; i<periods; ++i) {
    const PeriodMetadata metadata{epoch, i, i*kPeriod, static_cast<std::uint32_t>(kPeriod),
                                  48000, 0, 24};
    unsigned released = 0;
    const auto update = frontend.ProcessPeriod(
        PeriodLease(metadata, bytes.data() + i*kPeriod*4, kPeriod*4,
                    [&]() { ++released; ++releases; }),
        ResetRequest{epoch, i+1, 1, 0, false});
    Require(update.status == AudioStatus::kOk && update.actions == kNoAction && released == 1,
            "frontend period or release failed");
    consumed += kPeriod;
    drain();
  }
  const auto end = frontend.FinishEof(ResetRequest{epoch, periods+1, 1, 0, false});
  Require(end.status == AudioStatus::kOk, "frontend EOF failed");
  drain();
  Require(consumed == samples && produced == (samples+2)/3 && releases == periods && eof_count == 1,
          "final counts mismatch");
  output.Commit();
  std::cout << "PASS: MIC_FINITE_REPLAY epoch=" << epoch << " input_samples=" << samples
            << " output_samples=" << produced << " releases=" << releases << " eof=1\n";
  return 0;
}
}  // namespace

int main(int argc, char** argv) {
  try { return Run(argc, argv); }
  catch (const std::exception& e) { std::cerr << "mic_finite_replay: " << e.what() << '\n'; return 1; }
}
