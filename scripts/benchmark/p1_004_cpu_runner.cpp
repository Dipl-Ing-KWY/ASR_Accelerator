#include <sherpa-onnx/c-api/c-api.h>
#include <sys/resource.h>
#include <time.h>
#include <cerrno>
#include <climits>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

struct Wave {
  std::string id;
  const SherpaOnnxMultiChannelWave *data;
};
struct Chunk {
  unsigned long long begin, end;
  bool flush;
};
static unsigned long long now_ns() {
  timespec t;
  if (clock_gettime(CLOCK_MONOTONIC, &t))
    throw std::runtime_error("clock_gettime failed");
  return static_cast<unsigned long long>(t.tv_sec) * 1000000000ULL + t.tv_nsec;
}
static int integer(const char *s, bool positive) {
  errno = 0;
  char *end = nullptr;
  long v = strtol(s, &end, 10);
  if (errno || !*s || *end || v < (positive ? 1 : 0) || v > INT_MAX)
    throw std::runtime_error("invalid numeric argument");
  return static_cast<int>(v);
}
static std::string json(const std::string &s) {
  static const char *hex = "0123456789abcdef";
  std::string out = "\"";
  for (unsigned char c : s) {
    if (c == '"' || c == '\\') {
      out += '\\';
      out += static_cast<char>(c);
    } else if (c < 32) {
      out += "\\u00";
      out += hex[c >> 4];
      out += hex[c & 15];
    } else
      out += static_cast<char>(c);
  }
  return out + '"';
}
static int threads() {
  std::ifstream in("/proc/self/status");
  std::string line;
  while (std::getline(in, line))
    if (line.compare(0, 8, "Threads:") == 0)
      return integer(line.c_str() + 8, true);
  throw std::runtime_error("cannot read /proc/self/status Threads");
}
static void decode(const SherpaOnnxOnlineRecognizer *r, const SherpaOnnxOnlineStream *s,
                   bool flush, std::vector<Chunk> *chunks) {
  while (SherpaOnnxIsOnlineStreamReady(r, s)) {
    unsigned long long begin = now_ns();
    SherpaOnnxDecodeOnlineStream(r, s);
    unsigned long long end = now_ns();
    if (chunks)
      chunks->push_back({begin, end, flush});
  }
}
static void run(const SherpaOnnxOnlineRecognizer *r, const Wave &w, int repeat) {
  const SherpaOnnxOnlineStream *s = SherpaOnnxCreateOnlineStream(r);
  if (!s)
    throw std::runtime_error("stream creation failed");
  std::vector<Chunk> chunks;
  unsigned long long begin = now_ns();
  for (int pos = 0; pos < w.data->num_samples;) {
    int n = w.data->num_samples - pos;
    if (n > 1600)
      n = 1600;
    SherpaOnnxOnlineStreamAcceptWaveform(s, w.data->sample_rate, w.data->samples[0] + pos,
                                         n);
    pos += n;
    decode(r, s, false, repeat ? &chunks : nullptr);
  }
  float pad[10560] = {};
  SherpaOnnxOnlineStreamAcceptWaveform(s, 16000, pad, 10560);
  SherpaOnnxOnlineStreamInputFinished(s);
  decode(r, s, true, repeat ? &chunks : nullptr);
  const SherpaOnnxOnlineRecognizerResult *result = SherpaOnnxGetOnlineStreamResult(r, s);
  unsigned long long end = now_ns();
  if (!result || !result->text || (repeat && chunks.empty())) {
    if (result)
      SherpaOnnxDestroyOnlineRecognizerResult(result);
    SherpaOnnxDestroyOnlineStream(s);
    throw std::runtime_error("missing final result or decode calls");
  }
  if (repeat) {
    std::cout << "{\"type\":\"utterance\",\"repeat\":" << repeat
              << ",\"id\":" << json(w.id) << ",\"samples\":" << w.data->num_samples
              << ",\"sample_rate_hz\":" << w.data->sample_rate
              << ",\"service_ns\":" << end - begin
              << ",\"decode_calls\":" << chunks.size()
              << ",\"transcript\":" << json(result->text) << "}\n";
    for (size_t i = 0; i < chunks.size(); ++i)
      std::cout << "{\"type\":\"chunk\",\"repeat\":" << repeat << ",\"id\":" << json(w.id)
                << ",\"ordinal\":" << i + 1 << ",\"begin_ns\":" << chunks[i].begin
                << ",\"end_ns\":" << chunks[i].end << ",\"phase\":\""
                << (chunks[i].flush ? "flush" : "input") << "\"}\n";
  }
  SherpaOnnxDestroyOnlineRecognizerResult(result);
  SherpaOnnxDestroyOnlineStream(s);
}
int main(int argc, char **argv) {
  if (argc != 7) {
    std::cerr
        << "usage: p1_004_cpu_runner MODEL TOKENS CORPUS_TSV THREADS REPEATS WARMUPS\n";
    return 2;
  }
  std::vector<Wave> waves;
  const SherpaOnnxOnlineRecognizer *r = nullptr;
  try {
    int nthreads = integer(argv[4], true), repeats = integer(argv[5], true),
        warmups = integer(argv[6], false);
    std::ifstream tsv(argv[3]);
    if (!tsv)
      throw std::runtime_error("cannot open corpus TSV");
    std::set<std::string> ids;
    std::string line;
    int lineno = 0;
    while (std::getline(tsv, line)) {
      ++lineno;
      if (!line.empty() && line.back() == '\r')
        line.pop_back();
      size_t tab = line.find('\t');
      if (tab == std::string::npos || !tab || tab + 1 == line.size() ||
          line.find('\t', tab + 1) != std::string::npos)
        throw std::runtime_error("malformed TSV line " + std::to_string(lineno));
      std::string id = line.substr(0, tab), path = line.substr(tab + 1);
      if (!ids.insert(id).second)
        throw std::runtime_error("duplicate corpus ID: " + id);
      const SherpaOnnxMultiChannelWave *w = SherpaOnnxReadWaveMultiChannel(path.c_str());
      if (!w || w->num_channels != 1 || w->sample_rate != 16000 || w->num_samples <= 0 ||
          !w->samples || !w->samples[0]) {
        if (w)
          SherpaOnnxFreeMultiChannelWave(w);
        throw std::runtime_error("need nonempty 16 kHz mono WAV: " + path);
      }
      waves.push_back({id, w});
    }
    if (tsv.bad() || waves.empty())
      throw std::runtime_error("corpus is empty or unreadable");
    SherpaOnnxOnlineRecognizerConfig config = {};
    config.feat_config.sample_rate = 16000;
    config.feat_config.feature_dim = 80;
    config.model_config.zipformer2_ctc.model = argv[1];
    config.model_config.tokens = argv[2];
    config.model_config.num_threads = nthreads;
    config.model_config.provider = "cpu";
    config.decoding_method = "greedy_search";
    config.enable_endpoint = 0;
    unsigned long long start = now_ns();
    r = SherpaOnnxCreateOnlineRecognizer(&config);
    unsigned long long init = now_ns() - start;
    if (!r)
      throw std::runtime_error("recognizer creation failed");
    for (int i = 0; i < warmups; ++i)
      for (const auto &w : waves)
        run(r, w, 0);
    for (int i = 1; i <= repeats; ++i)
      for (const auto &w : waves)
        run(r, w, i);
    struct rusage usage;
    if (getrusage(RUSAGE_SELF, &usage))
      throw std::runtime_error("getrusage failed");
    std::cout << "{\"type\":\"meta\",\"intra_op\":" << nthreads
              << ",\"inter_op\":1,\"sample_rate_hz\":16000,\"repeats\":" << repeats
              << ",\"warmups\":" << warmups << ",\"init_ns\":" << init
              << ",\"peak_rss_kib\":" << usage.ru_maxrss
              << ",\"os_threads\":" << threads() << "}\n";
    std::cout.flush();
    if (!std::cout)
      throw std::runtime_error("stdout write failed");
    SherpaOnnxDestroyOnlineRecognizer(r);
    for (auto &w : waves)
      SherpaOnnxFreeMultiChannelWave(w.data);
    return 0;
  } catch (const std::exception &e) {
    std::cerr << "p1_004_cpu_runner: " << e.what() << "\n";
    if (r)
      SherpaOnnxDestroyOnlineRecognizer(r);
    for (auto &w : waves)
      SherpaOnnxFreeMultiChannelWave(w.data);
    return 1;
  }
}
