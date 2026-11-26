#include "fixed_projection_op.h"
#include "host_projection_backend.h"
#include "job_planner.h"

#include <algorithm>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <vector>

namespace fs = std::filesystem;
namespace fixed = asr::fixed;
namespace hal = asr::hal;

static void check(bool condition, const char *message) {
    if (!condition) throw std::runtime_error(message);
}

static std::vector<std::uint8_t> read_bytes(const fs::path &path) {
    std::ifstream stream(path, std::ios::binary);
    check(static_cast<bool>(stream), "cannot open fixture");
    return {std::istreambuf_iterator<char>(stream), std::istreambuf_iterator<char>()};
}

class RoutingProbe final : public fixed::Backend {
public:
    RoutingProbe(const fs::path &candidate, const fs::path &legacy)
        : calls_(3, 0), expected_{ {}, read_bytes(legacy), read_bytes(candidate) } {
        check(expected_[1] != expected_[2], "same-shape fixtures must differ");
    }

    RoutingProbe(const fs::path &batch_dir, std::size_t projection_count)
        : calls_(projection_count, 0), batch_(true) {
        for (std::size_t i = 1; i <= projection_count; ++i) {
            const std::string name = "p" + std::to_string(i);
            expected_.push_back(read_bytes(batch_dir / name / "input_packets.bin"));
            check(!expected_.back().empty(), "empty batch fixture");
        }
    }

    fixed::BackendResult execute(const hal::PreparedJob &job, const fixed::CallIdentity &call,
                                 const fixed::RunContext &run) override {
        const auto index = static_cast<std::size_t>(job.projection());
        check(index < calls_.size(), "unexpected projection identity");
        if (!batch_) check(job.work_count() == 96, "wrong work count");
        if (!expected_[index].empty())
            check(job.tx() == expected_[index], batch_ ? "batch projection payload mismatch" :
                  index == 2 ? "third-node payload mismatch" : "legacy FFN3 payload mismatch");
        ++calls_[index];
        return host_->execute(job, call, run);
    }

    std::vector<unsigned> calls_;

private:
    bool batch_ = false;
    std::vector<std::vector<std::uint8_t>> expected_;
    const std::shared_ptr<fixed::Backend> host_ = hal::make_host_projection_backend();
};

static std::size_t element_bytes(ONNXTensorElementDataType type) {
    switch (type) {
    case ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT:
    case ONNX_TENSOR_ELEMENT_DATA_TYPE_INT32: return 4;
    case ONNX_TENSOR_ELEMENT_DATA_TYPE_INT64: return 8;
    default: throw std::runtime_error("unexpected graph output type");
    }
}

int main(int argc, char **argv) {
    try {
        check(argc == 6 || argc == 7, "expected source and candidate models, feed directory and packet fixtures");
        const bool batch = std::strcmp(argv[4], "--batch") == 0;
        check(batch || argc == 6, "projection count is only valid for batch replay");
        const auto projection_count = batch && argc == 7 ? std::stoul(argv[6]) : 37;
        check(projection_count == 2 || projection_count == 37 || projection_count == 161 || projection_count == 173,
              "invalid batch projection count");
        const char *candidate_op = batch ? "FixedMatMulIntegerBatch" : "FixedMatMulIntegerFfn3Next";
        Ort::Env env(ORT_LOGGING_LEVEL_WARNING, "third-projection");
        Ort::SessionOptions options;
        options.SetGraphOptimizationLevel(ORT_DISABLE_ALL);
        options.SetIntraOpNumThreads(1);
        Ort::Session original(env, fs::path(argv[1]).c_str(), options);
        auto probe = batch ? std::make_shared<RoutingProbe>(argv[5], projection_count) :
                             std::make_shared<RoutingProbe>(argv[4], argv[5]);
        {
            auto default_options = options.Clone();
            fixed::Registration default_registration(default_options, probe);
            bool refused = false;
            try {
                Ort::Session disabled(env, fs::path(argv[2]).c_str(), default_options);
            } catch (const Ort::Exception &error) {
                refused = std::strstr(error.what(), candidate_op) != nullptr;
            }
            check(refused, "default registration must refuse the candidate graph");
        }
        Ort::SessionOptions candidate_options = options.Clone();
        fixed::Registration registration(candidate_options, probe, !batch, batch);
        Ort::Session candidate(env, fs::path(argv[2]).c_str(), candidate_options);

        const fs::path feed_dir(argv[3]);
        std::ifstream feed(feed_dir / "inputs.txt");
        check(static_cast<bool>(feed), "cannot open feed manifest");
        std::vector<std::string> names;
        std::vector<std::vector<std::uint8_t>> buffers;
        std::vector<Ort::Value> inputs;
        const auto memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
        std::string name, filename;
        unsigned type, rank;
        while (feed >> name >> filename >> type >> rank) {
            std::vector<std::int64_t> shape(rank);
            for (auto &dim : shape) check(static_cast<bool>(feed >> dim), "truncated feed dims");
            names.push_back(name);
            buffers.push_back(read_bytes(feed_dir / filename));
            auto &data = buffers.back();
            inputs.push_back(Ort::Value::CreateTensor(memory, data.data(), data.size(),
                shape.data(), shape.size(), static_cast<ONNXTensorElementDataType>(type)));
        }
        check(names.size() == original.GetInputCount() && names.size() == candidate.GetInputCount(),
              "feed input count mismatch");
        std::vector<const char *> input_names;
        for (const auto &item : names) input_names.push_back(item.c_str());
        Ort::AllocatorWithDefaultOptions allocator;
        std::vector<Ort::AllocatedStringPtr> output_storage;
        std::vector<const char *> output_names;
        for (std::size_t i = 0; i < original.GetOutputCount(); ++i)
            output_storage.push_back(original.GetOutputNameAllocated(i, allocator));
        for (const auto &item : output_storage) output_names.push_back(item.get());
        check(output_names.size() == candidate.GetOutputCount(), "graph output count mismatch");
        const auto expected = original.Run(Ort::RunOptions{nullptr}, input_names.data(), inputs.data(),
                                           inputs.size(), output_names.data(), output_names.size());
        for (std::uint64_t chunk = 0; chunk < 2; ++chunk) {
            std::vector<Ort::Value> actual;
            registration.run_with_context(std::make_shared<fixed::RunContext>(fixed::RunIdentity{1, 1, chunk}), [&] {
                actual = candidate.Run(Ort::RunOptions{nullptr}, input_names.data(), inputs.data(),
                                       inputs.size(), output_names.data(), output_names.size());
            });
            for (std::size_t i = 0; i < actual.size(); ++i) {
                const auto a = actual[i].GetTensorTypeAndShapeInfo();
                const auto e = expected[i].GetTensorTypeAndShapeInfo();
                check(a.GetShape() == e.GetShape() && a.GetElementType() == e.GetElementType(),
                      "graph output metadata differs");
                const auto bytes = a.GetElementCount() * element_bytes(a.GetElementType());
                check(std::memcmp(actual[i].GetTensorRawData(), expected[i].GetTensorRawData(), bytes) == 0,
                      "graph output differs from source");
            }
        }
        check(std::all_of(probe->calls_.begin(), probe->calls_.end(), [](unsigned n) { return n == 2; }),
              "graph did not route every identity twice");
        if (batch)
            std::cout << "PASS FFN batch graph outputs=" << output_names.size()
                      << " runs=2 projections=" << projection_count << '\n';
        else
            std::cout << "PASS triple projection graph outputs=" << output_names.size()
                      << " runs=2 backend_calls=2,2,2\n";
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
