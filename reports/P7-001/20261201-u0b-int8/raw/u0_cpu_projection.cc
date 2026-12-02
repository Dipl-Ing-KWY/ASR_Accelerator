#include <onnxruntime_cxx_api.h>

#include <array>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

static std::vector<std::uint8_t> read(const std::string &path) {
    std::ifstream input(path, std::ios::binary);
    if (!input) throw std::runtime_error("cannot open " + path);
    return {std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>()};
}

int main(int argc, char **argv) {
    try {
        if (argc != 2) throw std::runtime_error("usage: u0_cpu_projection <probe prefix>");
        const std::string prefix = argv[1];
        auto activation = read(prefix + ".a");
        auto zero_point = read(prefix + ".za");
        const auto expected = read(prefix + ".y");
        if (zero_point.size() != 1 || expected.size() != 32 * 192 * sizeof(std::int32_t))
            throw std::runtime_error("invalid reference tensor size");
        Ort::Env env(ORT_LOGGING_LEVEL_WARNING, "u0-cpu-projection");
        Ort::SessionOptions options;
        options.SetIntraOpNumThreads(2);
        options.SetInterOpNumThreads(1);
        options.SetGraphOptimizationLevel(ORT_ENABLE_ALL);
        options.SetOptimizedModelFilePath((prefix + ".arm-optimized.onnx").c_str());
        Ort::Session session(env, (prefix + ".onnx").c_str(), options);
        Ort::AllocatorWithDefaultOptions allocator;
        auto name_a = session.GetInputNameAllocated(0, allocator);
        auto name_za = session.GetInputNameAllocated(1, allocator);
        auto name_y = session.GetOutputNameAllocated(0, allocator);
        const auto shape_a = session.GetInputTypeInfo(0).GetTensorTypeAndShapeInfo().GetShape();
        const auto shape_za = session.GetInputTypeInfo(1).GetTensorTypeAndShapeInfo().GetShape();
        const auto memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
        std::array<Ort::Value, 2> inputs{
            Ort::Value::CreateTensor<std::uint8_t>(memory, activation.data(), activation.size(),
                                                    shape_a.data(), shape_a.size()),
            Ort::Value::CreateTensor<std::uint8_t>(memory, zero_point.data(), zero_point.size(),
                                                    shape_za.data(), shape_za.size()),
        };
        const std::array<const char *, 2> input_names{name_a.get(), name_za.get()};
        const std::array<const char *, 1> output_names{name_y.get()};
        for (int i = 0; i < 110; ++i) {
            const auto start = std::chrono::steady_clock::now();
            auto output = session.Run(Ort::RunOptions{nullptr}, input_names.data(),
                                      inputs.data(), inputs.size(), output_names.data(), output_names.size());
            const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(
                std::chrono::steady_clock::now() - start).count();
            const auto shape = output.at(0).GetTensorTypeAndShapeInfo();
            if (shape.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_INT32 ||
                shape.GetElementCount() * sizeof(std::int32_t) != expected.size() ||
                std::memcmp(output.at(0).GetTensorData<std::int32_t>(), expected.data(), expected.size()) != 0)
                throw std::runtime_error("output differs from independent INT64 reference");
            if (i >= 10) std::cout << ns << '\n';
        }
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
