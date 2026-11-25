#include "pl_custom_op.h"

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <new>

namespace asr_poc {
namespace {
std::atomic<std::uint64_t> compute_count{0};

struct AddOneKernel {
  explicit AddOneKernel(const OrtApi& api) : api_(api) {}

  OrtStatusPtr ComputeV2(OrtKernelContext* raw) noexcept {
    try {
      Ort::KernelContext context(raw);
      auto input = context.GetInput(0);
      auto info = input.GetTensorTypeAndShapeInfo();
      auto shape = info.GetShape();
      auto count = info.GetElementCount();
      auto output = context.GetOutput(0, shape);
      const float* src = input.GetTensorData<float>();
      float* dst = output.GetTensorMutableData<float>();
      for (size_t i = 0; i < count; ++i) dst[i] = src[i] + 1.0f;
      const auto n = compute_count.fetch_add(1, std::memory_order_relaxed) + 1;
      const char* trace = std::getenv("ASR_POC_TRACE");
      if (trace && std::strcmp(trace, "1") == 0) {
        std::fprintf(stderr, "ASR_POC AddOne compute=%llu\n",
                     static_cast<unsigned long long>(n));
      }
      return nullptr;
    } catch (const std::exception& e) {
      return api_.CreateStatus(ORT_FAIL, e.what());
    } catch (...) {
      return api_.CreateStatus(ORT_FAIL, "AddOne failed");
    }
  }
  const OrtApi& api_;
};

struct AddOneOp : Ort::CustomOpBase<AddOneOp, AddOneKernel, true> {
  const char* GetName() const { return "AddOne"; }
  size_t GetInputTypeCount() const { return 1; }
  size_t GetOutputTypeCount() const { return 1; }
  ONNXTensorElementDataType GetInputType(size_t) const {
    return ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT;
  }
  ONNXTensorElementDataType GetOutputType(size_t) const {
    return ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT;
  }
  OrtStatusPtr CreateKernelV2(const OrtApi& api, const OrtKernelInfo*,
                              void** kernel) const noexcept {
    try {
      *kernel = new AddOneKernel(api);
      return nullptr;
    } catch (const std::exception& e) {
      return api.CreateStatus(ORT_FAIL, e.what());
    } catch (...) {
      return api.CreateStatus(ORT_FAIL, "AddOne kernel creation failed");
    }
  }
};
}  // namespace

struct Registration::Impl {
  AddOneOp op;
  Ort::CustomOpDomain domain{"asr.poc"};
  explicit Impl(Ort::SessionOptions& options) {
    domain.Add(&op);
    options.Add(domain);
  }
};

Registration::Registration(Ort::SessionOptions& options)
    : impl_(new Impl(options)) {}
Registration::~Registration() = default;
std::uint64_t GetComputeCount() {
  return compute_count.load(std::memory_order_relaxed);
}
void ResetComputeCount() { compute_count.store(0, std::memory_order_relaxed); }
}  // namespace asr_poc
