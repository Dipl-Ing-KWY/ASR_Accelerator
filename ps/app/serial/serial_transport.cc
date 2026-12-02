#include "serial_transport.h"

#include <fcntl.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <cerrno>
#include <filesystem>
#include <fstream>
#include <utility>

namespace asr::serial {
namespace {
constexpr std::size_t kQueueFrames = 8;
constexpr std::size_t kReplySlots = kQueueFrames - 2;
}

std::vector<Frame> LineFramer::Feed(std::string_view input) {
  std::vector<Frame> frames;
  while (!input.empty()) {
    const auto end = input.find('\n');
    const auto piece = input.substr(0, end);
    const auto wire_piece_size = piece.size() + (end == std::string_view::npos ? 0 : 1);
    if (!discarding_) {
      if (wire_piece_size > request_bytes_ - pending_wire_bytes_) {
        discarding_ = true;
        pending_.clear();
      } else {
        pending_.append(piece);
        pending_wire_bytes_ += wire_piece_size;
      }
    }
    if (end == std::string_view::npos) break;
    if (!pending_.empty() && pending_.back() == '\r') pending_.pop_back();
    frames.push_back({std::move(pending_), discarding_,
                      discarding_ ? request_bytes_ + 1 : pending_wire_bytes_});
    pending_.clear();
    pending_wire_bytes_ = 0;
    discarding_ = false;
    input.remove_prefix(end + 1);
  }
  return frames;
}

std::unique_ptr<SerialPort> SerialPort::OpenMockPty(const std::string& path) {
  std::error_code error;
  const auto resolved = std::filesystem::canonical(path, error).string();
  constexpr std::string_view prefix = "/dev/pts/";
  if (error || resolved.compare(0, prefix.size(), prefix) != 0 ||
      resolved.size() == prefix.size() ||
      resolved.find_first_not_of("0123456789", prefix.size()) != std::string::npos) return {};
  return OpenTty(resolved);
}

std::unique_ptr<SerialPort> SerialPort::OpenNavigatorLabUart() {
  std::string console, usb_state;
  if (!std::getline(std::ifstream("/sys/class/tty/ttyPS0/console"), console) || console != "N" ||
      !std::getline(std::ifstream("/sys/class/udc/ci_hdrc.0/state"), usb_state) ||
      usb_state != "configured") return {};
  return OpenTty("/dev/ttyPS0");
}

std::unique_ptr<SerialPort> SerialPort::OpenTty(const std::string& path) {
  const int fd = open(path.c_str(), O_RDWR | O_NOCTTY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
  if (fd < 0) return {};
  termios saved{};
  if (tcgetattr(fd, &saved) != 0 || ioctl(fd, TIOCEXCL) != 0) {
    close(fd);
    return {};
  }
  auto port = std::unique_ptr<SerialPort>(new SerialPort(fd, saved));
  auto raw = saved;
  cfmakeraw(&raw);
  raw.c_iflag &= ~(IXON | IXOFF | IXANY);
  raw.c_cflag &= ~(CSTOPB | PARENB | CRTSCTS | CSIZE);
  raw.c_cflag |= CLOCAL | CREAD | CS8;
  raw.c_cc[VMIN] = 1;
  raw.c_cc[VTIME] = 0;
  if (cfsetispeed(&raw, B115200) || cfsetospeed(&raw, B115200) ||
      tcsetattr(fd, TCSANOW, &raw)) return {};
  return port;
}

SerialPort::~SerialPort() {
  tcflush(fd_, TCIFLUSH);
  tcsetattr(fd_, TCSANOW, &previous_);
  ioctl(fd_, TIOCNXCL);
  close(fd_);
}

std::size_t OutputQueue::Count() const {
  return urgent_.size() + active_.has_value() + hello_.has_value() + partial_.has_value() +
         telemetry_.has_value();
}

bool OutputQueue::CanReply() const {
  return urgent_.size() + active_.has_value() < kReplySlots;
}

bool OutputQueue::Reply(std::string frame) {
  if (frame.size() > kFrameBytes || !CanReply()) return false;
  if (Count() >= kReplySlots) telemetry_.reset();
  if (Count() >= kReplySlots) partial_.reset();
  if (Count() >= kReplySlots) hello_.reset();
  urgent_.push_back(std::move(frame));
  return true;
}

void OutputQueue::Hello(std::string frame) {
  if (frame.size() <= kFrameBytes && (hello_ || Count() < kReplySlots)) {
    hello_ = std::move(frame);
  }
}

void OutputQueue::Partial(std::string frame) {
  if (frame.size() <= 1024 && (partial_ || Count() < kReplySlots)) {
    partial_ = std::move(frame);
  }
}

void OutputQueue::Telemetry(std::string frame) {
  if (frame.size() <= 1024 && (telemetry_ || Count() < kReplySlots))
    telemetry_ = std::move(frame);
}

bool OutputQueue::Terminal(std::vector<std::string> frames) {
  partial_.reset();
  hello_.reset();
  telemetry_.reset();
  if (frames.size() > kQueueFrames - Count()) return false;
  for (const auto& frame : frames) {
    if (frame.size() > kFrameBytes) return false;
  }
  for (auto& frame : frames) urgent_.push_back(std::move(frame));
  return true;
}

bool OutputQueue::Pump(int fd, Clock::time_point now) {
  if (!active_) {
    if (!urgent_.empty()) {
      active_ = std::move(urgent_.front());
      urgent_.pop_front();
    } else if (hello_) {
      active_ = std::move(hello_);
      hello_.reset();
    } else if (partial_ && (!last_partial_ || now - *last_partial_ >= std::chrono::milliseconds(500))) {
      active_ = std::move(partial_);
      partial_.reset();
      last_partial_ = now;
    } else if (telemetry_ &&
               (!last_telemetry_ || now - *last_telemetry_ >= std::chrono::milliseconds(150))) {
      active_ = std::move(telemetry_);
      telemetry_.reset();
      last_telemetry_ = now;
    }
    if (!active_) return true;
    offset_ = 0;
    deadline_ = now + std::chrono::seconds(5);
  }
  if (now >= deadline_) return false;
  const auto written = write(fd, active_->data() + offset_, active_->size() - offset_);
  if (written < 0) return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR;
  offset_ += static_cast<std::size_t>(written);
  if (offset_ == active_->size()) active_.reset();
  return true;
}

}  // namespace asr::serial
