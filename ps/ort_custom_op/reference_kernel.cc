// Host-only CPU reference. RegisterCustomOps and all registered objects live
// until the DLL is unloaded; the host must keep it loaded through session teardown.
#define ORT_API_MANUAL_INIT
#include <onnxruntime_cxx_api.h>
#include <cstdint>
#include <iterator>
#include "fixed_projection_shapes.h"
#include <exception>
#include <limits>
#include <mutex>
#include <memory>
#include <stdexcept>
#include <vector>

namespace {
struct Kernel {
  explicit Kernel(const OrtApi& api) : api_(api) {}
  OrtStatusPtr ComputeV2(OrtKernelContext* raw) noexcept {
    try {
      Ort::KernelContext ctx(raw);
      auto a = ctx.GetInput(0);
      auto b = ctx.GetInput(1);
      auto za = ctx.GetInput(2);
      auto zb = ctx.GetInput(3);
      const auto ashape = a.GetTensorTypeAndShapeInfo().GetShape();
      const auto bshape = b.GetTensorTypeAndShapeInfo().GetShape();
      const ProjectionShape* shape = nullptr;
      for (const auto& candidate : kProjectionShapes) {
        if (ashape == std::vector<int64_t>(std::begin(candidate.a), std::end(candidate.a)) &&
            bshape == std::vector<int64_t>(std::begin(candidate.b), std::end(candidate.b))) {
          shape = &candidate;
          break;
        }
      }
      if (!shape || !za.GetTensorTypeAndShapeInfo().GetShape().empty() ||
          !zb.GetTensorTypeAndShapeInfo().GetShape().empty())
        throw std::invalid_argument("FixedMatMulInteger: unsupported tensor shape");
      const int64_t m_count = shape->a[0] * shape->a[1];
      const int64_t k_count = shape->b[0];
      const int64_t n_count = shape->b[1];
      const auto* pa = a.GetTensorData<uint8_t>();
      const auto* pb = b.GetTensorData<int8_t>();
      const int32_t az = *za.GetTensorData<uint8_t>();
      if (*zb.GetTensorData<int8_t>() != 0)
        throw std::invalid_argument("FixedMatMulInteger: B zero point must be zero");
      auto out = ctx.GetOutput(0, std::vector<int64_t>(std::begin(shape->y), std::end(shape->y)));
      auto* py = out.GetTensorMutableData<int32_t>();
      for (int64_t m = 0; m < m_count; ++m) {
        for (int64_t n = 0; n < n_count; ++n) {
          int64_t sum = 0;
          for (int64_t k = 0; k < k_count; ++k)
            sum += (static_cast<int32_t>(pa[m * k_count + k]) - az) *
                   static_cast<int32_t>(pb[k * n_count + n]);
          if (sum < std::numeric_limits<int32_t>::min() ||
              sum > std::numeric_limits<int32_t>::max())
            throw std::overflow_error("FixedMatMulInteger: int32 overflow");
          py[m * n_count + n] = static_cast<int32_t>(sum);
        }
      }
      return nullptr;
    } catch (const std::exception& e) {
      return api_.CreateStatus(ORT_INVALID_ARGUMENT, e.what());
    } catch (...) {
      return api_.CreateStatus(ORT_FAIL, "FixedMatMulInteger failed");
    }
  }
  const OrtApi& api_;
};
struct Op : Ort::CustomOpBase<Op, Kernel, true> {
  Op() { end_ver_ = 1; }
  const char* GetName() const { return "FixedMatMulInteger"; }
  size_t GetInputTypeCount() const { return 4; }
  size_t GetOutputTypeCount() const { return 1; }
  ONNXTensorElementDataType GetInputType(size_t i) const {
    return i == 0 || i == 2 ? ONNX_TENSOR_ELEMENT_DATA_TYPE_UINT8 : ONNX_TENSOR_ELEMENT_DATA_TYPE_INT8;
  }
  ONNXTensorElementDataType GetOutputType(size_t) const { return ONNX_TENSOR_ELEMENT_DATA_TYPE_INT32; }
  OrtStatusPtr CreateKernelV2(const OrtApi& api, const OrtKernelInfo*, void** out) const noexcept {
    try {
      *out = new Kernel(api);
      return nullptr;
    } catch (const std::exception& e) {
      return api.CreateStatus(ORT_FAIL, e.what());
    } catch (...) {
      return api.CreateStatus(ORT_FAIL, "kernel creation failed");
    }
  }
};
}
extern "C" __declspec(dllexport) OrtStatus* ORT_API_CALL RegisterCustomOps(
    OrtSessionOptions* options, const OrtApiBase* base) noexcept {
  const OrtApi* api = base->GetApi(ORT_API_VERSION);
  if (!api) return base->GetApi(1)->CreateStatus(ORT_FAIL, "ORT API 24 required");
  try {
    // Static op and domain are intentionally retained for all sessions.
    static std::once_flag once;
    static Op op;
    static Ort::CustomOpDomain* domain = nullptr;
    std::call_once(once, [&] {
      Ort::InitApi(api);
      auto d = std::make_unique<Ort::CustomOpDomain>("asr.ref");
      d->Add(&op);
      domain = d.release();  // Retained until DLL unload after all sessions end.
    });
    Ort::UnownedSessionOptions opts(options);
    opts.Add(*domain);
    return nullptr;
  } catch (const std::exception& e) {
    return api->CreateStatus(ORT_FAIL, e.what());
  } catch (...) {
    return api->CreateStatus(ORT_FAIL, "registration failed");
  }
}
