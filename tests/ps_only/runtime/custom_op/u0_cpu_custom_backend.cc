#include "u0_cpu_custom_backend.h"

#include <chrono>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <stdexcept>

namespace asr { namespace test {
namespace {
#ifdef _WIN32
using OrtPathString = std::wstring;
OrtPathString OrtPath(const std::string& path) { return OrtPathString(path.begin(), path.end()); }
#else
using OrtPathString = std::string;
OrtPathString OrtPath(const std::string& path) { return path; }
#endif
Ort::SessionOptions MakeOptions(int threads, const std::string& optimized) {
  Ort::SessionOptions options;
  options.SetIntraOpNumThreads(threads);
  options.SetInterOpNumThreads(1);
  options.SetGraphOptimizationLevel(GraphOptimizationLevel::ORT_ENABLE_ALL);
  options.AddConfigEntry("session.intra_op.allow_spinning", "0");
  options.AddConfigEntry("session.inter_op.allow_spinning", "0");
  const OrtPathString optimized_path = OrtPath(optimized);
  options.SetOptimizedModelFilePath(optimized_path.c_str());
  return options;
}
}

struct U0CpuCustomBackend::ProjectionSession {
  ProjectionSession(Ort::Env& env, const std::string& model,
                    const std::string& optimized, int threads,
                    std::size_t expected_a_bytes, std::size_t expected_y_count)
      : session(env, OrtPath(model).c_str(), MakeOptions(threads, optimized)) {
    Ort::AllocatorWithDefaultOptions allocator;
    a_name = session.GetInputNameAllocated(0, allocator).get();
    za_name = session.GetInputNameAllocated(1, allocator).get();
    y_name = session.GetOutputNameAllocated(0, allocator).get();
    // Keep owning TypeInfo wrappers alive while using their non-owning tensor views.
    const auto a_type = session.GetInputTypeInfo(0);
    const auto za_type = session.GetInputTypeInfo(1);
    const auto y_type = session.GetOutputTypeInfo(0);
    const auto a = a_type.GetTensorTypeAndShapeInfo();
    const auto za = za_type.GetTensorTypeAndShapeInfo();
    const auto y = y_type.GetTensorTypeAndShapeInfo();
    if (session.GetInputCount() != 2 || session.GetOutputCount() != 1 ||
        a.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_UINT8 ||
        a.GetElementCount() != expected_a_bytes ||
        za.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_UINT8 ||
        za.GetElementCount() != 1 ||
        y.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_INT32 ||
        y.GetElementCount() != expected_y_count) {
      const auto a_shape = a.GetShape();
      const auto za_shape = za.GetShape();
      const auto y_shape = y.GetShape();
      std::fprintf(stderr,
          "ASR_CPU_CUSTOM_SESSION_MISMATCH inputs=%zu outputs=%zu "
          "A_type=%d A_rank=%zu A_count=%zu Za_type=%d Za_rank=%zu Za_count=%zu "
          "Y_type=%d Y_rank=%zu Y_count=%zu expected_A=%zu expected_Y=%zu\n",
          session.GetInputCount(), session.GetOutputCount(),
          static_cast<int>(a.GetElementType()), a_shape.size(), a.GetElementCount(),
          static_cast<int>(za.GetElementType()), za_shape.size(), za.GetElementCount(),
          static_cast<int>(y.GetElementType()), y_shape.size(), y.GetElementCount(),
          expected_a_bytes, expected_y_count);
      throw std::runtime_error("optimized projection session dtype/shape mismatch");
    }
  }
  Ort::Session session;
  std::string a_name, za_name, y_name;
  std::atomic<std::uint64_t> call_count{0};
  std::atomic<std::uint64_t> total_ns{0};
  std::atomic<bool> oracle_done{false};
};

U0CpuCustomBackend::U0CpuCustomBackend(const std::string& out_model,
                                       const std::string& ffn3_model,
                                       const std::string& optimized_dir,
                                       int intra_op_threads)
    : env_(ORT_LOGGING_LEVEL_WARNING, "u0-cpu-custom") {
  if (intra_op_threads != 2) throw std::invalid_argument("U0 requires exactly 2 intra-op threads");
  verify_first_ = std::getenv("ASR_CPU_CUSTOM_VERIFY_FIRST") != nullptr;
  out_.reset(new ProjectionSession(env_, out_model,
      optimized_dir + "/out.arm-optimized.onnx", intra_op_threads, 32U * 2432U, 32U * 192U));
  ffn3_.reset(new ProjectionSession(env_, ffn3_model,
      optimized_dir + "/ffn3.arm-optimized.onnx", intra_op_threads, 32U * 640U, 32U * 192U));
}

U0CpuCustomBackend::~U0CpuCustomBackend() = default;

std::vector<std::int32_t> U0CpuCustomBackend::RunRaw(
    hal::Projection projection, const hal::MatrixInputs& input) {
  ProjectionSession* selected = nullptr;
  if (projection == hal::Projection::out) selected = out_.get();
  else if (projection == hal::Projection::ffn3) selected = ffn3_.get();
  if (!selected || !input.a || !input.b)
    throw std::invalid_argument("unsupported raw projection boundary");
  const std::size_t rows = projection == hal::Projection::out ? 32U : 32U;
  const std::size_t k = projection == hal::Projection::out ? 2432U : 640U;
  const std::size_t cols = 192U;
  if (input.rows != rows || input.k != k || input.cols != cols ||
      input.a_bytes != rows * k || input.b_bytes != k * cols)
    throw std::invalid_argument("raw projection shape mismatch");

  const std::vector<std::int64_t> a_shape = projection == hal::Projection::out
      ? std::vector<std::int64_t>{1, 32, 2432}
      : std::vector<std::int64_t>{32, 1, 640};
  const std::vector<std::int64_t> za_shape;
  const auto memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
  std::uint8_t za = input.za;
  std::array<Ort::Value, 2> inputs{
      Ort::Value::CreateTensor<std::uint8_t>(memory,
          const_cast<std::uint8_t*>(input.a), input.a_bytes, a_shape.data(), a_shape.size()),
      Ort::Value::CreateTensor<std::uint8_t>(memory, &za, 1, za_shape.data(), za_shape.size())};
  const std::array<const char*, 2> input_names{selected->a_name.c_str(), selected->za_name.c_str()};
  const std::array<const char*, 1> output_names{selected->y_name.c_str()};
  const auto start = std::chrono::steady_clock::now();
  auto output = selected->session.Run(Ort::RunOptions{nullptr}, input_names.data(),
      inputs.data(), inputs.size(), output_names.data(), output_names.size());
  const auto end = std::chrono::steady_clock::now();
  selected->call_count.fetch_add(1, std::memory_order_relaxed);
  selected->total_ns.fetch_add(static_cast<std::uint64_t>(
      std::chrono::duration_cast<std::chrono::nanoseconds>(end - start).count()),
      std::memory_order_relaxed);
  const auto info = output.at(0).GetTensorTypeAndShapeInfo();
  if (info.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_INT32 ||
      info.GetShape() != std::vector<std::int64_t>(
          projection == hal::Projection::out ? std::vector<std::int64_t>{1,32,192}
                                               : std::vector<std::int64_t>{32,1,192}) ||
      info.GetElementCount() != rows * cols)
    throw std::runtime_error("optimized projection returned non-INT32 output");
  std::vector<std::int32_t> result(rows * cols);
  std::memcpy(result.data(), output.at(0).GetTensorData<std::int32_t>(), result.size() * sizeof(result[0]));
  bool expected = false;
  if (verify_first_ && selected->oracle_done.compare_exchange_strong(expected, true)) {
    for (std::size_t row = 0; row < rows; ++row) {
      for (std::size_t col = 0; col < cols; ++col) {
        std::int64_t sum = 0;
        for (std::size_t inner = 0; inner < k; ++inner) {
          sum += (static_cast<std::int32_t>(input.a[row * k + inner]) - input.za) *
                 static_cast<std::int32_t>(input.b[inner * cols + col]);
        }
        if (sum < (std::numeric_limits<std::int32_t>::min)() ||
            sum > (std::numeric_limits<std::int32_t>::max)() ||
            result[row * cols + col] != static_cast<std::int32_t>(sum))
          throw std::runtime_error("optimized ORT differs from independent INT64 raw-boundary oracle");
      }
    }
    std::fprintf(stderr, "ASR_CPU_CUSTOM_ORACLE projection=%s checked=%zu outputs status=PASS int64_dot=1\n",
                 projection == hal::Projection::out ? "out" : "ffn3", rows * cols);
  }
  return result;
}

fixed::BackendResult U0CpuCustomBackend::execute(
    const hal::PreparedJob&, const fixed::CallIdentity&,
    const fixed::RunContext&) {
  throw std::logic_error("packed PreparedJob route forbidden in CPU_CUSTOM probe");
}

std::uint64_t U0CpuCustomBackend::calls(hal::Projection projection) const {
  return projection == hal::Projection::out ? out_->call_count.load(std::memory_order_relaxed)
       : ffn3_->call_count.load(std::memory_order_relaxed);
}
std::uint64_t U0CpuCustomBackend::nanoseconds(hal::Projection projection) const {
  return projection == hal::Projection::out ? out_->total_ns.load(std::memory_order_relaxed)
       : ffn3_->total_ns.load(std::memory_order_relaxed);
}

} }  // namespace asr::test
