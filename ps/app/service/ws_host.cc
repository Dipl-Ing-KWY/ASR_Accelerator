// Loopback host entry point for the M9 primary event stream.
#include "ws_hub.h"

#include <libwebsockets.h>

#include <algorithm>
#include <array>
#include <charconv>
#include <chrono>
#include <condition_variable>
#include <csignal>
#include <cstring>
#include <fcntl.h>
#include <future>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <sys/file.h>
#include <sys/stat.h>
#include <thread>
#include <unordered_map>
#include <unistd.h>
#include <utility>

namespace {
using namespace asr::service;
using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;

constexpr char kPath[] = "/api/v1/events";
constexpr char kProtocol[] = "asr.events.v1";
constexpr std::size_t kMessageBytes = 16 * 1024;
constexpr std::size_t kPeers = 4;
constexpr std::size_t kWorkLimit = 32;
volatile std::sig_atomic_t stop = 0;
void Signal(int) { stop = 1; }

struct Result {
  std::string wire;
  int close = 0;
  std::uint64_t ticket = 0;
  std::uint64_t retired = 0;
};

// The worker is the only caller of WsHub/SQLite. Network callbacks schedule
// bounded work and never wait for a result.
class JournalWorker {
 public:
  JournalWorker(EventJournal& journal, std::string consumer)
      : consumer_(std::move(consumer)),
        hub_(journal, journal.identity().journal_id, consumer_, kMessageBytes, 16, 256 * 1024),
        worker_([this] { Run(); }) {}

  ~JournalWorker() {
    {
      std::lock_guard lock(mutex_);
      stopping_ = true;
    }
    wake_.notify_one();
    worker_.join();
  }

  template<class F>
  std::future<Result> Submit(F action, bool disconnect = false) {
    std::packaged_task<Result()> task(std::move(action));
    std::lock_guard lock(mutex_);
    if (work_.size() >= kWorkLimit - (disconnect ? 0 : kPeers)) return {};
    auto result = task.get_future();
    work_.push_back(std::move(task));
    wake_.notify_one();
    return result;
  }

  Result Subscribe(std::uint64_t peer, std::string uuid, std::string_view wire) {
    auto reply = hub_.Subscribe(peer, WsRole::kPrimary, consumer_, std::move(uuid), wire);
    const auto retired = reply.close_code ? 0 : std::exchange(primary_, peer);
    return {std::move(reply.json), reply.close_code, 0, retired};
  }

  Result Ack(std::uint64_t peer, std::string_view wire) {
    auto reply = hub_.Acknowledge(peer, wire);
    return {std::move(reply.json), reply.close_code};
  }

  Result Next(std::uint64_t peer) {
    auto delivery = hub_.PrepareNext(peer);
    switch (delivery.status) {
      case SendResult::kReady: return {std::move(delivery.json), 0, delivery.ticket};
      case SendResult::kIdle: return {};
      case SendResult::kExpired: return {std::move(delivery.json), 4009};
      case SendResult::kStale: return {{}, 1008};
      case SendResult::kBlocked:
      case SendResult::kStorageUnavailable:
      case SendResult::kLimit: return {{}, 1011};
    }
    return {{}, 1011};
  }

  Result Sent(std::uint64_t peer, std::uint64_t ticket) {
    hub_.CompleteSend(peer, ticket, true);
    return {};
  }

  Result Disconnect(std::uint64_t peer) {
    hub_.Disconnect(peer);
    if (primary_ == peer) primary_ = 0;
    return {};
  }

 private:
  void Run() {
    for (;;) {
      std::packaged_task<Result()> task;
      {
        std::unique_lock lock(mutex_);
        wake_.wait(lock, [this] { return stopping_ || !work_.empty(); });
        if (work_.empty()) return;
        task = std::move(work_.front());
        work_.pop_front();
      }
      task();
    }
  }

  const std::string consumer_;
  WsHub hub_;
  std::uint64_t primary_ = 0;
  std::mutex mutex_;
  std::condition_variable wake_;
  std::deque<std::packaged_task<Result()>> work_;
  bool stopping_ = false;
  std::thread worker_;
};

std::string Header(lws* wsi, lws_token_indexes key, std::size_t limit) {
  const int len = lws_hdr_total_length(wsi, key);
  if (len <= 0 || static_cast<std::size_t>(len) > limit) return {};
  std::string value(static_cast<std::size_t>(len) + 1, '\0');
  if (lws_hdr_copy(wsi, value.data(), len + 1, key) != len) return {};
  value.resize(static_cast<std::size_t>(len));
  return value;
}

bool ProtocolOffered(std::string_view list) {
  while (!list.empty()) {
    const auto comma = list.find(',');
    const auto item = list.substr(0, comma);
    const auto begin = item.find_first_not_of(" \t");
    const auto end = item.find_last_not_of(" \t");
    if (begin != item.npos && item.substr(begin, end - begin + 1) == kProtocol) return true;
    if (comma == list.npos) break;
    list.remove_prefix(comma + 1);
  }
  return false;
}

bool EqualToken(std::string_view value, std::string_view expected) {
  if (value.size() != expected.size()) return false;
  unsigned diff = 0;
  for (std::size_t i = 0; i < value.size(); ++i) {
    diff |= static_cast<unsigned char>(value[i] ^ expected[i]);
  }
  return diff == 0;
}

std::string ReadToken(const char* path) {
  const int fd = open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
  if (fd < 0) throw std::runtime_error("cannot open token file");
  struct stat info{};
  std::array<char, 259> bytes{};
  std::string token;
  if (fstat(fd, &info) == 0 && S_ISREG(info.st_mode) && (info.st_mode & 077) == 0) {
    while (token.size() < bytes.size()) {
      const auto count = read(fd, bytes.data(), bytes.size() - token.size());
      if (count <= 0) break;
      token.append(bytes.data(), static_cast<std::size_t>(count));
    }
  }
  close(fd);
  if (!token.empty() && token.back() == '\n') token.pop_back();
  if (!token.empty() && token.back() == '\r') token.pop_back();
  if (token.empty() || token.size() > 256 || token.find_first_not_of(
          "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~+/=") != token.npos) {
    throw std::runtime_error("invalid token or token file permissions");
  }
  return token;
}

class JournalLock {
 public:
  explicit JournalLock(const char* path) {
    fd_ = open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
    struct stat info{};
    if (fd_ < 0 || fstat(fd_, &info) != 0 || !S_ISREG(info.st_mode) ||
        flock(fd_, LOCK_EX | LOCK_NB) != 0) {
      if (fd_ >= 0) close(fd_);
      throw std::runtime_error("journal file unavailable or already locked");
    }
  }
  ~JournalLock() { close(fd_); }
  JournalLock(const JournalLock&) = delete;
  JournalLock& operator=(const JournalLock&) = delete;

 private:
  int fd_ = -1;
};

class Host {
 public:
  Host(EventJournal& journal, std::string consumer, std::string token, int port)
      : worker_(journal, std::move(consumer)), authorization_("Bearer " + token) {
    protocols_[0].name = "http";
    protocols_[0].callback = Callback;
    protocols_[1].name = kProtocol;
    protocols_[1].callback = Callback;
    protocols_[1].rx_buffer_size = 4096;
    lws_context_creation_info info{};
    info.port = port;
    info.iface = "127.0.0.1";
    info.vhost_name = "asr-loopback";
    info.protocols = protocols_.data();
    info.user = this;
    info.options = LWS_SERVER_OPTION_DISABLE_IPV6 | LWS_SERVER_OPTION_VALIDATE_UTF8;
    info.max_http_header_data = 2048;
    info.max_http_header_pool = 8;
    info.fd_limit_per_thread = 20;
    info.timeout_secs = 10;
    idle_.secs_since_valid_ping = 10;
    idle_.secs_since_valid_hangup = 40;
    info.retry_and_idle_policy = &idle_;
    context_ = lws_create_context(&info);
    if (!context_) throw std::runtime_error("cannot bind loopback listener");
  }

  ~Host() {
    lws_sul_cancel(&timer_.sul);
    lws_context_destroy(context_);
  }

  int Run() {
    auto* vhost = lws_get_vhost_by_name(context_, "asr-loopback");
    if (!vhost) return 1;
    std::cout << "LISTEN " << lws_get_vhost_listen_port(vhost) << std::endl;
    lws_sul_schedule(context_, 0, &timer_.sul, Tick, 10'000);
    while (!stop && !failed_) {
      if (lws_service(context_, 0) < 0) return 1;
    }
    return failed_ ? 1 : 0;
  }

 private:
  struct Peer {
    std::uint64_t id;
    Clock::time_point deadline;
    std::string input;
    bool receive_held = false;
    bool subscribed = false;
    bool close_pending = false;
    bool write_buffered = false;
    std::future<Result> control;
    std::future<Result> next;
    Result outgoing;
  };
  struct Timer {
    lws_sorted_usec_list_t sul{};
    Host* host;
  };

  static void Tick(lws_sorted_usec_list_t* sul) noexcept {
    auto& host = *reinterpret_cast<Timer*>(sul)->host;
    try {
      auto& closed = host.disconnects_;
      closed.erase(std::remove_if(closed.begin(), closed.end(), [](auto& future) {
        return future.wait_for(0ms) == std::future_status::ready;
      }), closed.end());
      for (auto& entry : host.peers_) host.Poll(entry.first, entry.second);
    } catch (const std::exception&) {
      host.failed_ = true;
    }
    lws_sul_schedule(host.context_, 0, sul, Tick, 10'000);
  }

  static int Callback(lws* wsi, lws_callback_reasons reason, void*, void* input,
                      std::size_t size) noexcept {
    if (!wsi) return 0;
    auto* host = static_cast<Host*>(lws_context_user(lws_get_context(wsi)));
    if (!host) return 0;
    try {
      return host->OnEvent(wsi, reason, input, size);
    } catch (const std::exception&) {
      return -1;
    }
  }

  int ConfirmUpgrade(lws* wsi) const {
    if (Header(wsi, WSI_TOKEN_GET_URI, 128) != kPath ||
        lws_hdr_total_length(wsi, WSI_TOKEN_HTTP_URI_ARGS) != 0) {
      return Reject(wsi, "404 Not Found");
    }
    if (lws_hdr_fragment_length(wsi, WSI_TOKEN_HTTP_AUTHORIZATION, 1) > 0 ||
        !EqualToken(Header(wsi, WSI_TOKEN_HTTP_AUTHORIZATION, 264), authorization_)) {
      return Reject(wsi, "401 Unauthorized", "WWW-Authenticate: Bearer\r\n");
    }
    if (!ProtocolOffered(Header(wsi, WSI_TOKEN_PROTOCOL, 256))) {
      return Reject(wsi, "400 Bad Request");
    }
    return AtCapacity() ? Reject(wsi, "503 Service Unavailable") : 0;
  }

  static int Reject(lws* wsi, std::string_view status, std::string_view authenticate = {}) {
    std::string headers = "HTTP/1.1 ";
    headers.append(status).append("\r\n").append(authenticate).append(
        "Content-Length: 0\r\nConnection: close\r\n\r\n");
    std::vector<unsigned char> buffer(LWS_PRE + headers.size());
    std::memcpy(buffer.data() + LWS_PRE, headers.data(), headers.size());
    return lws_write(wsi, buffer.data() + LWS_PRE, headers.size(), LWS_WRITE_HTTP_HEADERS) ==
        static_cast<int>(headers.size()) ? 1 : -1;
  }

  bool AtCapacity() const {
    return peers_.size() + disconnects_.size() >= kPeers;
  }

  int OnEvent(lws* wsi, lws_callback_reasons reason, void* input, std::size_t size) {
    switch (reason) {
      case LWS_CALLBACK_HTTP_CONFIRM_UPGRADE: return ConfirmUpgrade(wsi);
      case LWS_CALLBACK_HTTP:
        lws_return_http_status(wsi, HTTP_STATUS_NOT_FOUND, nullptr);
        return -1;
      case LWS_CALLBACK_FILTER_PROTOCOL_CONNECTION:
        return std::string_view(lws_get_protocol(wsi)->name) == kProtocol ? 0 : 1;
      case LWS_CALLBACK_ESTABLISHED: {
        if (AtCapacity() || !next_peer_) return -1;
        Peer peer{};
        peer.id = next_peer_++;
        peer.deadline = Clock::now() + 5s;
        peers_.emplace(wsi, std::move(peer));
        return 0;
      }
      case LWS_CALLBACK_CLOSED: {
        const auto peer = peers_.find(wsi);
        if (peer != peers_.end()) {
          const auto id = peer->second.id;
          peers_.erase(peer);
          auto cleanup = worker_.Submit([this, id] { return worker_.Disconnect(id); }, true);
          if (cleanup.valid()) disconnects_.push_back(std::move(cleanup));
          else failed_ = true;
        }
        return 0;
      }
      case LWS_CALLBACK_RECEIVE: return Receive(wsi, peers_.at(wsi), input, size);
      case LWS_CALLBACK_SERVER_WRITEABLE: return Write(wsi, peers_.at(wsi));
      default: return 0;
    }
  }

  static int Close(lws* wsi, int code) {
    lws_close_reason(wsi, static_cast<lws_close_status>(code), nullptr, 0);
    return -1;
  }

  int Receive(lws* wsi, Peer& peer, const void* input, std::size_t size) {
    if (peer.write_buffered && !lws_partial_buffered(wsi) && Write(wsi, peer) < 0) return -1;
    if (peer.close_pending || peer.receive_held) return Close(wsi, 1008);
    if (lws_frame_is_binary(wsi)) return Close(wsi, 1008);
    if (size > kMessageBytes - peer.input.size()) return Close(wsi, 1009);
    if (size) peer.input.append(static_cast<const char*>(input), size);
    if (lws_is_final_fragment(wsi) && !lws_remaining_packet_payload(wsi)) {
      peer.receive_held = true;
      lws_rx_flow_control(wsi, 0);
      const auto id = peer.id;
      auto wire = std::exchange(peer.input, {});
      // Queue an ACK at receipt, even while a data message is waiting to be
      // written. Later write completions cannot authorize an earlier ACK.
      if (peer.subscribed) {
        peer.control = worker_.Submit([this, id, wire = std::move(wire)] {
          return worker_.Ack(id, wire);
        });
      } else {
        peer.control = worker_.Submit([this, id, uuid = Uuid(), wire = std::move(wire)]() mutable {
          return worker_.Subscribe(id, std::move(uuid), wire);
        });
      }
      if (!peer.control.valid()) return Close(wsi, 1011);
    }
    return 0;
  }

  std::string Uuid() const {
    std::array<unsigned char, 16> bytes{};
    if (lws_get_random(context_, bytes.data(), bytes.size()) != bytes.size()) return {};
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    constexpr char hex[] = "0123456789abcdef";
    std::string id;
    for (std::size_t i = 0; i < bytes.size(); ++i) {
      if (i == 4 || i == 6 || i == 8 || i == 10) id.push_back('-');
      id.push_back(hex[bytes[i] >> 4]);
      id.push_back(hex[bytes[i] & 0xf]);
    }
    return id;
  }

  static void SetClose(lws* wsi, Peer& peer, int code) {
    peer.close_pending = true;
    peer.outgoing = {{}, code};
    lws_set_timeout(wsi, PENDING_TIMEOUT_CLOSE_SEND, 2);
    lws_callback_on_writable(wsi);
  }

  void Poll(lws* wsi, Peer& peer) {
    if (peer.close_pending) return;
    if (peer.write_buffered || !peer.outgoing.wire.empty()) {
      if (Clock::now() >= peer.deadline) {
        lws_set_timeout(wsi, PENDING_TIMEOUT_CLOSE_SEND, LWS_TO_KILL_ASYNC);
      }
      return;
    }
    if (!peer.subscribed && Clock::now() >= peer.deadline) {
      SetClose(wsi, peer, 1008);
      return;
    }
    auto& task = peer.control.valid() ? peer.control : peer.next;
    if (task.valid()) {
      if (task.wait_for(0ms) != std::future_status::ready) return;
      auto result = task.get();
      if (!peer.subscribed && !result.close) peer.subscribed = true;
      if (result.retired) {
        for (auto& entry : peers_) {
          if (entry.second.id == result.retired) SetClose(entry.first, entry.second, 1008);
        }
      }
      if (result.close || !result.wire.empty()) {
        peer.close_pending = result.close != 0;
        peer.outgoing = std::move(result);
        peer.deadline = Clock::now() + 5s;
        if (peer.close_pending) lws_set_timeout(wsi, PENDING_TIMEOUT_CLOSE_SEND, 2);
        lws_callback_on_writable(wsi);
        return;
      }
    }
    if (peer.subscribed) {
      const auto id = peer.id;
      peer.next = worker_.Submit([this, id] { return worker_.Next(id); });
      if (!peer.next.valid()) SetClose(wsi, peer, 1011);
    }
  }

  int Write(lws* wsi, Peer& peer) {
    auto& output = peer.outgoing;
    if (!peer.write_buffered && !output.wire.empty()) {
      std::vector<unsigned char> buffer(LWS_PRE + output.wire.size());
      std::memcpy(buffer.data() + LWS_PRE, output.wire.data(), output.wire.size());
      if (lws_write(wsi, buffer.data() + LWS_PRE, output.wire.size(), LWS_WRITE_TEXT) !=
          static_cast<int>(output.wire.size())) return -1;
      if (lws_partial_buffered(wsi)) {
        peer.write_buffered = true;
        lws_callback_on_writable(wsi);
        return 0;
      }
    }
    peer.write_buffered = false;
    if (output.close) return Close(wsi, output.close);
    if (output.ticket) {
      const auto id = peer.id;
      const auto ticket = output.ticket;
      if (!worker_.Submit([this, id, ticket] { return worker_.Sent(id, ticket); }).valid()) {
        return Close(wsi, 1011);
      }
    }
    output = {};
    if (peer.receive_held && !peer.control.valid()) {
      peer.receive_held = false;
      lws_rx_flow_control(wsi, 1);
    }
    return 0;
  }

  JournalWorker worker_;
  const std::string authorization_;
  std::array<lws_protocols, 3> protocols_{};
  lws_retry_bo_t idle_{};
  lws_context* context_ = nullptr;
  Timer timer_{{}, this};
  std::unordered_map<lws*, Peer> peers_;
  std::vector<std::future<Result>> disconnects_;
  std::uint64_t next_peer_ = 1;
  bool failed_ = false;
};
}  // namespace

int main(int argc, char** argv) {
  if (argc != 7) {
    std::cerr << "Usage: asr_ws_host JOURNAL_PATH DEVICE_ID JOURNAL_ID PRIMARY_CONSUMER TOKEN_FILE PORT\n";
    return 2;
  }
  try {
    int port = -1;
    const auto* end = argv[6] + std::strlen(argv[6]);
    const auto parsed = std::from_chars(argv[6], end, port);
    if (parsed.ec != std::errc{} || parsed.ptr != end || port < 0 || port > 65535) {
      throw std::runtime_error("invalid TCP port");
    }
    auto token = ReadToken(argv[5]);
    const JournalLock lock(argv[1]);
    auto journal = EventJournal::Open(argv[1], {argv[2], argv[3]});
    if (!journal) throw std::runtime_error("cannot open matching journal");
    std::signal(SIGINT, Signal);
    std::signal(SIGTERM, Signal);
    lws_set_log_level(LLL_ERR | LLL_WARN, nullptr);
    Host host(*journal, argv[4], std::move(token), port);
    return host.Run();
  } catch (const std::exception& error) {
    std::cerr << "asr_ws_host: " << error.what() << '\n';
    return 1;
  }
}
