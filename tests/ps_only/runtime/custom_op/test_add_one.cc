// Independent host-side T-RUNTIME-01 probe, not a sherpa or ARM32 acceptance test.
#include "pl_custom_op.h"
#include <onnxruntime_cxx_api.h>
#include <array>
#include <cstdint>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

int main(int argc, char** argv) {
  if (argc != 2) { std::cerr << "usage: test_add_one MODEL.onnx\n"; return 2; }
  try {
#ifdef _WIN32
    const std::string path(argv[1]);
    const std::wstring model(path.begin(), path.end()); // ASCII test path only
#else
    const std::string model(argv[1]);
#endif
    Ort::Env env(ORT_LOGGING_LEVEL_WARNING, "independent-add-one-test");
    bool rejected = false;
    try {
      Ort::SessionOptions no_registration;
      Ort::Session bad(env, model.c_str(), no_registration);
    } catch (const Ort::Exception& e) {
      const std::string message = e.what();
      if (message.find("AddOne") == std::string::npos) throw;
      rejected = true;
      std::cout << "unregistered: expected session failure: " << message << '\n';
    }
    if (!rejected) throw std::runtime_error("unregistered graph unexpectedly loaded");
    asr_poc::ResetComputeCount();
    std::unique_ptr<asr_poc::Registration> registration;
    {
      Ort::SessionOptions options;
      options.SetGraphOptimizationLevel(GraphOptimizationLevel::ORT_DISABLE_ALL);
      registration.reset(new asr_poc::Registration(options));
      Ort::Session session(env, model.c_str(), options);
      if (asr_poc::GetComputeCount() != 0) throw std::runtime_error("compute ran during session construction");
      const std::array<std::array<float, 4>, 2> examples{{{{-4.0f, -1.0f, 0.0f, 2.5f}}, {{3.0f, 10.0f, -0.5f, 100.0f}}}};
      const std::array<int64_t, 1> shape{{4}};
      const char* names_in[] = {"x"};
      const char* names_out[] = {"y"};
      for (size_t i = 0; i < examples.size(); ++i) {
        auto input = examples[i];
        Ort::MemoryInfo memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
        auto tensor = Ort::Value::CreateTensor<float>(memory, input.data(), input.size(), shape.data(), shape.size());
        auto output = session.Run(Ort::RunOptions{nullptr}, names_in, &tensor, 1, names_out, 1);
        if (output.size() != 1 || !output[0].IsTensor()) throw std::runtime_error("invalid output");
        const auto info = output[0].GetTensorTypeAndShapeInfo();
        if (info.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT || info.GetShape() != std::vector<int64_t>{4}) throw std::runtime_error("wrong output dtype or shape");
        const float* data = output[0].GetTensorData<float>();
        for (size_t j = 0; j < input.size(); ++j) {
          if (data[j] != input[j] + 1.0f) throw std::runtime_error("wrong output value");
        }
        if (asr_poc::GetComputeCount() != i + 1) throw std::runtime_error("wrong compute count");
      }
    }
    registration.reset();
    std::cout << "registered: PASS, 2 runs and 8 values; compute count=2\n";
    return 0;
  } catch (const std::exception& e) {
    std::cerr << "FAIL: " << e.what() << '\n';
    return 1;
  }
}
