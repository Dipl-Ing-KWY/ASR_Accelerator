#include "tts_profile.h"
#include "tts_source_lock.h"

#include <algorithm>
#include <array>
#include <cerrno>
#include <fstream>
#include <stdexcept>
#include <string_view>

#include <nlohmann/json.hpp>
#include <onnxruntime_c_api.h>
#include <sherpa-onnx/c-api/c-api.h>

#ifdef _WIN32
#include <windows.h>
#include <bcrypt.h>
#else
#include <sys/wait.h>
#include <unistd.h>
#endif

namespace asr::tts {
namespace {

using Json = nlohmann::json;
namespace fs = std::filesystem;

bool IsHex(std::string_view text, size_t size) {
  return text.size() == size && text.find_first_not_of("0123456789abcdef") == text.npos;
}

#ifdef _WIN32
std::string Sha256(const fs::path& file) {
  struct Hash {
    BCRYPT_ALG_HANDLE algorithm = nullptr;
    BCRYPT_HASH_HANDLE value = nullptr;
    ~Hash() {
      if (value) BCryptDestroyHash(value);
      if (algorithm) BCryptCloseAlgorithmProvider(algorithm, 0);
    }
  } hash;
  std::ifstream input(file, std::ios::binary);
  if (!input || BCryptOpenAlgorithmProvider(&hash.algorithm, BCRYPT_SHA256_ALGORITHM, nullptr, 0) ||
      BCryptCreateHash(hash.algorithm, &hash.value, nullptr, 0, nullptr, 0, 0)) return {};
  std::array<unsigned char, 32768> buffer;
  while (input.read(reinterpret_cast<char*>(buffer.data()), buffer.size()) || input.gcount()) {
    if (BCryptHashData(hash.value, buffer.data(), static_cast<ULONG>(input.gcount()), 0)) return {};
  }
  std::array<unsigned char, 32> digest{};
  if (!input.eof() || input.bad() || BCryptFinishHash(hash.value, digest.data(), digest.size(), 0))
    return {};
  constexpr char hex[] = "0123456789abcdef";
  std::string result;
  for (auto byte : digest) {
    result += hex[byte >> 4];
    result += hex[byte & 15];
  }
  return result;
}
#else
std::string Sha256(const fs::path& file) {
  // sha256sum is also used by the Navigator ASR model validation path.
  int output[2];
  if (pipe(output) != 0) return {};
  const auto child = fork();
  if (child == 0) {
    close(output[0]);
    if (dup2(output[1], STDOUT_FILENO) < 0) _exit(126);
    close(output[1]);
    execl("/usr/bin/sha256sum", "sha256sum", "--", file.c_str(), nullptr);
    execl("/bin/sha256sum", "sha256sum", "--", file.c_str(), nullptr);
    _exit(127);
  }
  close(output[1]);
  std::array<char, 4096> buffer;
  std::string prefix;
  while (child > 0) {
    const auto count = read(output[0], buffer.data(), buffer.size());
    if (count < 0 && errno == EINTR) continue;
    if (count <= 0) break;
    if (prefix.size() < 65)
      prefix.append(buffer.data(), std::min<size_t>(65 - prefix.size(), count));
  }
  close(output[0]);
  if (child < 0) return {};
  int status = 0;
  pid_t waited;
  do { waited = waitpid(child, &status, 0); } while (waited < 0 && errno == EINTR);
  if (waited != child || !WIFEXITED(status) || WEXITSTATUS(status) || prefix.size() != 65 ||
      prefix.back() != ' ') return {};
  prefix.pop_back();
  return prefix;
}
#endif

std::string Asset(const Json& profile, const Json& source_lock, const fs::path& directory,
                  const std::string& role, const std::string& source_name,
                  const std::string& source_path) {
  const auto& entry = profile.at("files").at(role);
  const auto& source = profile.at("sources").at(source_name);
  const auto& pinned = source_lock.at("model_sources").at(source_name);
  const auto name = entry.at("path").get<std::string>();
  const auto hash = entry.at("sha256").get<std::string>();
  const auto relative = fs::u8path(name);
  if (name.empty() || relative != relative.filename() || name == "." || name == ".." ||
      name.find_first_of("/\\,:") != std::string::npos || name.find('\0') != std::string::npos ||
      entry.at("source") != source_name || entry.at("source_path") != source_path ||
      hash != pinned.at("files").at(source_path) || source.at("revision") != pinned.at("revision") ||
      source.at("repository") != pinned.at("repository") ||
      source.at("license") != pinned.at("license")) throw std::invalid_argument(role);
  const auto path = directory / relative;
  if (!fs::is_regular_file(fs::symlink_status(path)) || Sha256(path) != hash)
    throw std::invalid_argument(role);
  return path.u8string();
}

}  // namespace

bool LoadProfile(const fs::path& path, TtsProfile* result) {
  try {
    if (!fs::is_regular_file(path) || fs::file_size(path) > 64 * 1024) return false;
    std::ifstream input(path, std::ios::binary);
    const Json profile = Json::parse(input);
    const Json source_lock = Json::parse(kTtsSourceLock);
    for (const char* field : {"schema", "sample_rate", "speaker", "threads"}) {
      if (!profile.at(field).is_number_integer()) return false;
    }
    TtsProfile validated;
    validated.candidate = profile.at("candidate").get<std::string>();
    if (profile.at("speaker") != 0 ||
        (profile.at("threads") != 1 && profile.at("threads") != 2) ||
        !((validated.candidate == "aishell3-low" && profile.at("sample_rate") == 8000) ||
          (validated.candidate == "huayan-x-low" && profile.at("sample_rate") == 16000)))
      return false;
    validated.sample_rate = profile.at("sample_rate").get<int>();
    validated.speaker = profile.at("speaker").get<int>();
    validated.threads = profile.at("threads").get<int>();
    const Json limits = {{"request_bytes", 1024}, {"request_scalars", 200}, {"segment_scalars", 40},
                         {"segment_token_ids", 256}, {"segment_seconds", 10},
                         {"source_pcm_bytes", 2097152}, {"live_pcm_blocks", 2}};
    const auto& frontend = profile.at("frontend");
    if (profile.at("schema") != 1 || profile.at("deployable") != false ||
        profile.at("sherpa_version") != "1.12.40" ||
        profile.at("sherpa_version") != SherpaOnnxGetVersionStr() ||
        profile.at("ort_version") != "1.24.4" ||
        profile.at("ort_version") != OrtGetApiBase()->GetVersionString() ||
        profile.at("provider") != "cpu" || profile.at("speed") != 1.0 ||
        profile.at("limits") != limits || frontend.at("kind") != "sherpa_vits_lexicon" ||
        frontend.at("rules_order") != Json::array({"rule_0", "rule_1", "rule_2"}) ||
        frontend.at("policy").get<std::string>().empty() ||
        profile.at("source_lock_sha256") != kTtsSourceLockHash) return false;
    const auto directory = fs::absolute(path).parent_path();
    const auto& roles = source_lock.at("model_sources").at(validated.candidate).at("roles");
    validated.model = Asset(profile, source_lock, directory, "model", validated.candidate,
                            roles.at("model").get<std::string>());
    validated.tokens = Asset(profile, source_lock, directory, "tokens", validated.candidate,
                             roles.at("tokens").get<std::string>());
    validated.lexicon = Asset(profile, source_lock, directory, "lexicon", validated.candidate,
                              roles.at("lexicon").get<std::string>());
    const auto& rules = source_lock.at("rules");
    const auto rule_source = rules.at("source").get<std::string>();
    size_t index = 0;
    for (const auto& role : frontend.at("rules_order")) {
      const auto rule = Asset(profile, source_lock, directory, role.get<std::string>(), rule_source,
                              rules.at("files").at(index++).get<std::string>());
      if (rule.find(',') != std::string::npos) return false;
      if (!validated.rules.empty()) validated.rules += ',';
      validated.rules += rule;
    }
    validated.identity = Sha256(fs::absolute(path));
    if (!IsHex(validated.identity, 64)) return false;
    *result = std::move(validated);
    return true;
  } catch (const std::exception&) {
    return false;
  }
}

}  // namespace asr::tts
