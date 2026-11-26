/* P5-001a real ORT CPU session + independent packet oracle; no DMA. */
#include "fixed_projection_op.h"
#include "host_projection_backend.h"
#include "job_planner.h"
#include "inference_worker.h"
#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <functional>
#include <iterator>
#include <limits>
#include <memory>
#include <mutex>
#include <onnxruntime_cxx_api.h>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#define CHECK(x)                                                                                   \
    do {                                                                                           \
        if (!(x))                                                                                  \
            throw std::runtime_error(std::string("check failed: ") + #x +                          \
                                     " line=" + std::to_string(__LINE__));                         \
    } while (0)
namespace {
using namespace asr;
static std::vector<uint8_t> read_file(const std::string &path) {
    std::ifstream f(path.c_str(), std::ios::binary);
    CHECK(f.good());
    return std::vector<uint8_t>(std::istreambuf_iterator<char>(f),
                                std::istreambuf_iterator<char>());
}
struct Data {
    std::vector<uint8_t> a, b, za, y, tx, tiles;
    std::vector<int64_t> ashape, bshape, yshape;
    size_t k;
    Data(const std::string &dir, const std::string &name)
        : a(read_file(dir + "/" + name + "_a.bin")), b(read_file(dir + "/" + name + "_b.bin")),
          za(read_file(dir + "/" + name + "_za.bin")), y(read_file(dir + "/" + name + "_y.bin")),
          tx(read_file(dir + "/" + name + "_tx.bin")),
          tiles(read_file(dir + "/" + name + "_tiles.bin")) {
        k = name == "out" ? 2432 : 640;
        ashape =
            name == "out" ? std::vector<int64_t>{1, 32, 2432} : std::vector<int64_t>{32, 1, 640};
        bshape = {static_cast<int64_t>(k), 192};
        yshape = {ashape[0], ashape[1], 192};
        CHECK(a.size() == 32 * k && b.size() == k * 192 && za.size() == 1 && y.size() == 24576 &&
              tiles.size() == 96 * 256);
    }
};
static void put32(std::vector<uint8_t> &v, size_t at, int32_t x) {
    const uint32_t u = static_cast<uint32_t>(x);
    for (unsigned i = 0; i < 4; i++)
        v[at + i] = static_cast<uint8_t>(u >> (8 * i));
}
static int32_t get32(const std::vector<uint8_t> &v, size_t at) {
    uint32_t u = 0;
    for (unsigned i = 0; i < 4; i++)
        u |= static_cast<uint32_t>(v[at + i]) << (8 * i);
    int32_t x;
    std::memcpy(&x, &u, sizeof(x));
    return x;
}
enum class Mode {
    good,
    wrong_id,
    wrong_schedule,
    wrong_count,
    wrong_length,
    raw_nonzero,
    bad_status,
    error,
    cancelled,
    timeout,
    offline,
    exception,
    block_good,
    block_error,
    block_protocol,
    block_exception
};
class Probe : public fixed::Backend {
  public:
    explicit Probe(const Data &data) : d(data) {}
    const Data &d;
    Mode mode = Mode::good;
    bool strict = true;
    bool validate_default_identity = true;
    unsigned calls = 0;
    std::vector<fixed::CallIdentity> identities;
    std::mutex lock;
    std::condition_variable cv;
    bool entered = false, released = false;
    fixed::BackendResult execute(const hal::PreparedJob &job, const fixed::CallIdentity &id,
                                 const fixed::RunContext &) override {
        ++calls;
        identities.push_back(id);
        CHECK(id.invocation_sequence > 0);
        if (validate_default_identity)
            CHECK(id.run.capture_epoch == 7 && id.run.stream_generation == 11);
        if (identities.size() > 1)
            CHECK(identities[identities.size() - 2].invocation_sequence < id.invocation_sequence);
        CHECK(job.work_count() == 96 && job.rx_bytes() == 256 && job.aggregate_bytes() == 24576);
        if (strict)
            CHECK(job.tx() == d.tx);
        fixed::BackendResult r{};
        r.identity = id;
        r.status = fixed::BackendStatus::success;
        r.schedule_sha256 = job.schedule_sha256();
        r.completed_works = 96;
        r.output_le.assign(24576, 0);
        for (size_t wi = 0; wi < 96; wi++) {
            const hal::Work &w = job.work(wi);
            size_t m0 = (wi / 24) * 8, n0 = (wi % 24) * 8;
            CHECK(w.m0 == m0 && w.n0 == n0 && w.m_valid == 8 && w.n_valid == 8 &&
                  w.rx_bytes == 256);
            CHECK(w.tx_bytes == 8 + 1024 * (d.k / 64));
            CHECK(static_cast<size_t>(w.tx_offset) + w.tx_bytes <= job.tx().size());
            const auto *packet = &job.tx()[w.tx_offset];
            int za = packet[0];
            for (unsigned z = 1; z < 8; z++)
                CHECK(packet[z] == 0);
            for (size_t row = 0; row < 8; row++) {
                auto copy = job.copy_row(wi, row);
                CHECK(copy.src_offset == row * 32 &&
                      copy.dst_offset == ((m0 + row) * 192 + n0) * 4 && copy.length == 32);
                for (size_t col = 0; col < 8; col++) {
                    int64_t sum = 0;
                    for (size_t slice = 0; slice < d.k / 64; slice++) {
                        size_t base = 8 + slice * 1024;
                        for (size_t k = 0; k < 64; k++) {
                            int av = packet[base + row * 64 + k];
                            uint8_t bv = packet[base + 512 + k * 8 + col];
                            int signed_b = bv < 128 ? bv : static_cast<int>(bv) - 256;
                            sum += static_cast<int64_t>(av - za) * signed_b;
                        }
                    }
                    CHECK(sum >= std::numeric_limits<int32_t>::min() &&
                          sum <= std::numeric_limits<int32_t>::max());
                    const int32_t value = static_cast<int32_t>(sum);
                    if (strict)
                        CHECK(value == get32(d.tiles, wi * 256 + (row * 8 + col) * 4));
                    put32(r.output_le, copy.dst_offset + col * 4, value);
                }
            }
        }
        if (mode == Mode::block_good || mode == Mode::block_error || mode == Mode::block_protocol ||
            mode == Mode::block_exception) {
            std::unique_lock<std::mutex> guard(lock);
            entered = true;
            cv.notify_all();
            cv.wait(guard, [this] { return released; });
        }
        switch (mode) {
        case Mode::wrong_id:
        case Mode::block_protocol:
            r.identity.invocation_sequence++;
            break;
        case Mode::wrong_schedule:
            r.schedule_sha256.assign(64, '0');
            break;
        case Mode::wrong_count:
            r.completed_works--;
            break;
        case Mode::wrong_length:
            r.output_le.pop_back();
            break;
        case Mode::raw_nonzero:
            r.raw_status = 77;
            break;
        case Mode::bad_status:
            r.status = static_cast<fixed::BackendStatus>(99);
            break;
        case Mode::error:
        case Mode::block_error:
            r.status = fixed::BackendStatus::error;
            r.raw_status = 77;
            break;
        case Mode::cancelled:
            r.status = fixed::BackendStatus::cancelled;
            r.raw_status = 78;
            break;
        case Mode::timeout:
            r.status = fixed::BackendStatus::timeout;
            r.raw_status = 79;
            break;
        case Mode::offline:
            r.status = fixed::BackendStatus::offline;
            r.raw_status = 80;
            break;
        case Mode::exception:
        case Mode::block_exception:
            throw std::runtime_error("injected backend exception");
        default:
            break;
        }
        return r;
    }
    bool wait_entered() {
        std::unique_lock<std::mutex> g(lock);
        return cv.wait_for(g, std::chrono::seconds(20), [this] { return entered; });
    }
    void unblock() {
        std::lock_guard<std::mutex> g(lock);
        released = true;
        cv.notify_all();
    }
    void reset_gate() {
        std::lock_guard<std::mutex> g(lock);
        entered = false;
        released = false;
    }
};
struct RunResult {
    bool ok;
    OrtErrorCode code;
    std::string message;
    std::vector<int32_t> output;
};
static RunResult run(Ort::Session &session, const Data &d, const std::vector<int64_t> &ashape,
                     const std::vector<int64_t> &bshape, uint8_t za, int8_t zb,
                     bool non_scalar_za = false, bool bad_output_shape = false) {
    auto memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
    std::vector<uint8_t> a = d.a, b = d.b;
    std::vector<Ort::Value> values;
    values.reserve(4);
    values.push_back(Ort::Value::CreateTensor<uint8_t>(memory, a.data(), a.size(), ashape.data(),
                                                       ashape.size()));
    values.push_back(Ort::Value::CreateTensor<int8_t>(memory, reinterpret_cast<int8_t *>(b.data()),
                                                      b.size(), bshape.data(), bshape.size()));
    int64_t scalar_shape = 1;
    values.push_back(Ort::Value::CreateTensor<uint8_t>(
        memory, &za, 1, non_scalar_za ? &scalar_shape : nullptr, non_scalar_za ? 1 : 0));
    values.push_back(Ort::Value::CreateTensor<int8_t>(memory, &zb, 1, nullptr, 0));
    const char *names[] = {"A", "B", "Za", "Zb"};
    const char *out_names[] = {"Y"};
    RunResult result{};
    result.output.assign(6144, static_cast<int32_t>(0x43434343));
    auto output_shape = d.yshape;
    if (bad_output_shape)
        output_shape[2]--;
    auto output =
        Ort::Value::CreateTensor<int32_t>(memory, result.output.data(), result.output.size(),
                                          output_shape.data(), output_shape.size());
    try {
        Ort::RunOptions options;
        session.Run(options, names, values.data(), 4, out_names, &output, 1);
        result.ok = true;
        result.code = ORT_OK;
    } catch (const Ort::Exception &e) {
        result.ok = false;
        result.code = e.GetOrtErrorCode();
        result.message = e.what();
    }
    return result;
}
static void same_y(const RunResult &r, const Data &d) {
    CHECK(r.ok && r.output.size() == 6144);
    for (size_t i = 0; i < r.output.size(); i++)
        CHECK(r.output[i] == get32(d.y, i * 4));
}
static void untouched(const RunResult &r) {
    CHECK(std::all_of(r.output.begin(), r.output.end(),
                      [](int32_t x) { return x == static_cast<int32_t>(0x43434343); }));
}
static std::unique_ptr<Ort::Session> make_session(Ort::Env &env, const std::string &path,
                                                  Ort::SessionOptions &opts) {
#ifdef _WIN32
    std::wstring wide(path.begin(), path.end());
    return std::unique_ptr<Ort::Session>(new Ort::Session(env, wide.c_str(), opts));
#else
    return std::unique_ptr<Ort::Session>(new Ort::Session(env, path.c_str(), opts));
#endif
}
static std::shared_ptr<fixed::RunContext> context(uint64_t chunk = 0) {
    return std::make_shared<fixed::RunContext>(fixed::RunIdentity{7, 11, chunk});
}
static void test_inputs(Ort::Session &s, fixed::Registration &reg, Probe &probe, const Data &d) {
    auto c = context();
    reg.begin_run(c);
    unsigned n = probe.calls;
    auto wrong_a = d.ashape;
    wrong_a[2]--;
    auto r = run(s, d, wrong_a, d.bshape, d.za[0], 0);
    CHECK(!r.ok && r.code == ORT_INVALID_ARGUMENT && probe.calls == n);
    untouched(r);
    auto wrong_b = d.bshape;
    wrong_b[1]--;
    r = run(s, d, d.ashape, wrong_b, d.za[0], 0);
    CHECK(!r.ok && r.code == ORT_INVALID_ARGUMENT && probe.calls == n);
    untouched(r);
    r = run(s, d, d.ashape, d.bshape, d.za[0], 1);
    CHECK(!r.ok && r.code == ORT_INVALID_ARGUMENT && probe.calls == n);
    untouched(r);
    r = run(s, d, d.ashape, d.bshape, d.za[0], 0, true);
    CHECK(!r.ok && r.code == ORT_INVALID_ARGUMENT && probe.calls == n);
    untouched(r);
    auto wrong_rank = std::vector<int64_t>{32, static_cast<int64_t>(d.k)};
    r = run(s, d, wrong_rank, d.bshape, d.za[0], 0);
    CHECK(!r.ok && r.code == ORT_INVALID_ARGUMENT && probe.calls == n);
    untouched(r);
    reg.end_run();
    std::puts("PASS fixed projection invalid inputs");
}
static void test_errors(Ort::Session &s, fixed::Registration &reg, Probe &probe, const Data &d) {
    struct Case {
        Mode mode;
        const char *category;
    };
    const Case cases[] = {{Mode::wrong_id, "protocol"},          {Mode::wrong_schedule, "protocol"},
                          {Mode::wrong_count, "protocol"},       {Mode::wrong_length, "protocol"},
                          {Mode::raw_nonzero, "protocol"},       {Mode::bad_status, "protocol"},
                          {Mode::error, "backend_error"},        {Mode::cancelled, "cancelled"},
                          {Mode::timeout, "backend_timeout"},    {Mode::offline, "backend_offline"},
                          {Mode::exception, "backend_exception"}};
    for (const auto &test : cases) {
        auto c = context();
        reg.begin_run(c);
        probe.mode = test.mode;
        unsigned n = probe.calls;
        auto r = run(s, d, d.ashape, d.bshape, d.za[0], 0);
        CHECK(!r.ok && r.code == ORT_FAIL && probe.calls == n + 1);
        CHECK(r.message.find(std::string("asr.fixed/") + test.category) != std::string::npos);
        if (test.mode == Mode::error)
            CHECK(r.message.find("raw=0x0000004d") != std::string::npos);
        if (test.mode == Mode::cancelled)
            CHECK(r.message.find("raw=0x0000004e") != std::string::npos);
        if (test.mode == Mode::timeout)
            CHECK(r.message.find("raw=0x0000004f") != std::string::npos);
        if (test.mode == Mode::offline)
            CHECK(r.message.find("raw=0x00000050") != std::string::npos);
        untouched(r);
        reg.end_run();
    }
    probe.mode = Mode::good;
    std::printf("PASS fixed projection backend errors cases=%zu\n",
                sizeof(cases) / sizeof(cases[0]));
}
static void test_cancellation(Ort::Session &s, fixed::Registration &reg, Probe &probe,
                              const Data &d) {
    auto c = context();
    c->cancel();
    reg.begin_run(c);
    unsigned n = probe.calls;
    auto r = run(s, d, d.ashape, d.bshape, d.za[0], 0);
    CHECK(!r.ok && r.code == ORT_FAIL && probe.calls == n);
    untouched(r);
    reg.end_run();
    c = context();
    c->cancel();
    reg.begin_run(c);
    auto wrong = d.ashape;
    wrong[2]--;
    r = run(s, d, wrong, d.bshape, d.za[0], 0);
    CHECK(!r.ok && r.code == ORT_INVALID_ARGUMENT && probe.calls == n);
    untouched(r);
    reg.end_run();
    for (unsigned k = 0; k < 4; k++) {
        c = context();
        reg.begin_run(c);
        probe.mode = k == 0   ? Mode::block_good
                     : k == 1 ? Mode::block_error
                     : k == 2 ? Mode::block_protocol
                              : Mode::block_exception;
        probe.reset_gate();
        RunResult worker_result{};
        std::thread worker([&] { worker_result = run(s, d, d.ashape, d.bshape, d.za[0], 0); });
        bool entered = probe.wait_entered();
        bool blocked_end = false, blocked_begin = false;
        if (entered) {
            try {
                reg.end_run();
            } catch (const std::logic_error &) {
                blocked_end = true;
            }
            try {
                reg.begin_run(context(2));
            } catch (const std::logic_error &) {
                blocked_begin = true;
            }
        }
        c->cancel();
        probe.unblock();
        worker.join();
        CHECK(entered && blocked_end && blocked_begin);
        CHECK(!worker_result.ok && worker_result.code == ORT_FAIL);
        untouched(worker_result);
        const char *category = k == 0   ? "asr.fixed/cancelled"
                               : k == 1 ? "asr.fixed/backend_error"
                               : k == 2 ? "asr.fixed/protocol"
                                        : "asr.fixed/backend_exception";
        CHECK(worker_result.message.find(category) != std::string::npos);
        reg.end_run();
    }
    probe.mode = Mode::good;
    std::puts("PASS fixed projection cancellation and worker context");
}

static void test_extremes(Ort::Session &s, fixed::Registration &reg, Probe &probe, Data d) {
    probe.strict = false;
    d.a[0] = 0;
    d.a[1] = 255;
    d.b[0] = 128;
    d.b[1] = 127;
    for (unsigned za : {0u, 255u}) {
        auto c = context();
        reg.begin_run(c);
        probe.mode = Mode::good;
        auto r = run(s, d, d.ashape, d.bshape, static_cast<uint8_t>(za), 0);
        CHECK(r.ok);
        for (size_t row = 0; row < 32; row++)
            for (size_t col = 0; col < 192; col++) {
                int64_t sum = 0;
                for (size_t k = 0; k < d.k; k++) {
                    unsigned a = d.a[row * d.k + k], raw = d.b[k * 192 + col];
                    int b = raw < 128 ? raw : static_cast<int>(raw) - 256;
                    sum += static_cast<int64_t>(static_cast<int>(a) - static_cast<int>(za)) * b;
                }
                CHECK(r.output[row * 192 + col] == sum);
            }
        reg.end_run();
    }
    probe.strict = true;
    std::puts("PASS fixed projection Za 0/255 and INT64 boundaries");
}
static void test_probe(Ort::Env &env, const std::string &dir, const Data &d) {
    auto opts = std::unique_ptr<Ort::SessionOptions>(new Ort::SessionOptions);
    opts->SetGraphOptimizationLevel(GraphOptimizationLevel::ORT_DISABLE_ALL);
    auto probe = std::make_shared<Probe>(d);
    auto reg = std::unique_ptr<fixed::Registration>(new fixed::Registration(*opts, probe));
    auto session = make_session(env, dir + "/single.onnx", *opts);
    {
        bool dtype_rejected = false;
        try {
            auto bad = make_session(env, dir + "/bad_dtype.onnx", *opts);
            auto bad_result = run(*bad, d, d.ashape, d.bshape, d.za[0], 0);
            dtype_rejected = !bad_result.ok;
        } catch (const Ort::Exception &) {
            dtype_rejected = true;
        }
        CHECK(dtype_rejected && probe->calls == 0);
    }
    auto r = run(*session, d, d.ashape, d.bshape, d.za[0], 0);
    CHECK(!r.ok && r.code == ORT_FAIL && probe->calls == 0);
    untouched(r);
    bool rejected = false;
    try {
        reg->end_run();
    } catch (const std::logic_error &) {
        rejected = true;
    }
    CHECK(rejected);
    rejected = false;
    try {
        reg->begin_run(std::shared_ptr<fixed::RunContext>());
    } catch (const std::invalid_argument &) {
        rejected = true;
    }
    CHECK(rejected);
    reg->begin_run(context());
    r = run(*session, d, d.ashape, d.bshape, d.za[0], 0);
    same_y(r, d);
    reg->end_run();
    reg->begin_run(context());
    r = run(*session, d, d.ashape, d.bshape, d.za[0], 0, false, true);
    CHECK(!r.ok);
    untouched(r);
    reg->end_run();
    std::puts("PASS fixed projection malformed output span");

    auto pre_cancelled = context(41);
    pre_cancelled->cancel();
    bool callback_called = false;
    bool rejected_cancel = false;
    const unsigned before_cancel = probe->calls;
    try {
        reg->run_with_context(pre_cancelled, [&] { callback_called = true; });
    } catch (const std::runtime_error &e) {
        rejected_cancel = std::string(e.what()).find("asr.fixed/cancelled") != std::string::npos;
    }
    CHECK(rejected_cancel && !callback_called && probe->calls == before_cancel);
    bool empty_callback_rejected = false;
    try {
        reg->run_with_context(context(411), std::function<void()>());
    } catch (const std::invalid_argument &) {
        empty_callback_rejected = true;
    }
    CHECK(empty_callback_rejected);

    bool callback_threw = false;
    try {
        reg->run_with_context(context(42), [] { throw std::runtime_error("injected ORT callback"); });
    } catch (const std::runtime_error &e) {
        callback_threw = std::string(e.what()) == "injected ORT callback";
    }
    CHECK(callback_threw);
    r = RunResult{};
    reg->run_with_context(context(43), [&] {
        r = run(*session, d, d.ashape, d.bshape, d.za[0], 0);
        CHECK(r.ok);
    });
    same_y(r, d);

    // A failed competing bind must leave the existing owner binding usable.
    auto outer = context(44);
    reg->begin_run(outer);
    callback_called = false;
    bool collision = false;
    try {
        reg->run_with_context(context(45), [&] { callback_called = true; });
    } catch (const std::logic_error &) {
        collision = true;
    }
    CHECK(collision && !callback_called);
    r = run(*session, d, d.ashape, d.bshape, d.za[0], 0);
    same_y(r, d);
    reg->end_run();
    std::puts("PASS fixed projection ORT run binding edge cases");
    test_inputs(*session, *reg, *probe, d);
    test_errors(*session, *reg, *probe, d);
    test_extremes(*session, *reg, *probe, d);
    test_cancellation(*session, *reg, *probe, d);
    session.reset();
    opts.reset();
    reg.reset();
}
static void test_host_backend(Ort::Env &env, const std::string &dir, const Data &d) {
    auto opts = std::unique_ptr<Ort::SessionOptions>(new Ort::SessionOptions);
    opts->SetGraphOptimizationLevel(GraphOptimizationLevel::ORT_DISABLE_ALL);
    auto backend = hal::make_host_projection_backend();
    hal::MatrixInputs input{32,         static_cast<uint32_t>(d.k),
                            192,        d.a.data(),
                            d.a.size(), reinterpret_cast<const int8_t *>(d.b.data()),
                            d.b.size(), d.za[0]};
    hal::PreparedJob job(d.k == 2432 ? hal::Projection::out : hal::Projection::ffn3, input);
    auto direct_context = context();
    fixed::CallIdentity cid{direct_context->identity(), 1};
    auto mismatch = cid;
    mismatch.run.capture_epoch++;
    bool rejected = false;
    try {
        backend->execute(job, mismatch, *direct_context);
    } catch (const std::invalid_argument &) {
        rejected = true;
    }
    CHECK(rejected);
    mismatch = cid;
    mismatch.invocation_sequence = 0;
    rejected = false;
    try {
        backend->execute(job, mismatch, *direct_context);
    } catch (const std::invalid_argument &) {
        rejected = true;
    }
    CHECK(rejected);
    direct_context->cancel();
    auto cancelled = backend->execute(job, cid, *direct_context);
    CHECK(cancelled.status == fixed::BackendStatus::cancelled && cancelled.raw_status == 0 &&
          cancelled.completed_works == 0 && cancelled.output_le.empty());
    auto reg = std::unique_ptr<fixed::Registration>(new fixed::Registration(*opts, backend));
    auto session = make_session(env, dir + "/single.onnx", *opts);
    reg->begin_run(context());
    auto r = run(*session, d, d.ashape, d.bshape, d.za[0], 0);
    same_y(r, d);
    reg->end_run();

    // Exercise the kernel's per-session packet-template cache through real ORT.
    // First reuse equal B bytes at another address, then mutate those same bytes
    // in place; the latter must miss by content and match independent INT64 math.
    Data copied = d;
    reg->begin_run(context());
    r = run(*session, copied, copied.ashape, copied.bshape, copied.za[0], 0);
    same_y(r, d);
    reg->end_run();
    for (size_t i = 0; i < copied.b.size(); ++i) copied.b[i] ^= 0x35;
    reg->begin_run(context());
    r = run(*session, copied, copied.ashape, copied.bshape, copied.za[0], 0);
    CHECK(r.ok);
    for (size_t row = 0; row < 32; ++row)
        for (size_t col = 0; col < 192; ++col) {
            int64_t sum = 0;
            for (size_t k = 0; k < copied.k; ++k) {
                const int av = copied.a[row * copied.k + k];
                const uint8_t raw = copied.b[k * 192 + col];
                const int bv = raw < 128 ? raw : static_cast<int>(raw) - 256;
                sum += static_cast<int64_t>(av - copied.za[0]) * bv;
            }
            CHECK(r.output[row * 192 + col] == sum);
        }
    reg->end_run();
    std::puts("PASS fixed projection ORT B cache pointer/content changes against INT64 oracle");
    session.reset();
    opts.reset();
    reg.reset();
}

class DualProbe : public fixed::Backend {
  public:
    DualProbe(const Data &out, const Data &ffn) : out_(out), ffn_(ffn) {
        out_.validate_default_identity = false;
        ffn_.validate_default_identity = false;
    }
    fixed::BackendResult execute(const hal::PreparedJob &job, const fixed::CallIdentity &id,
                                 const fixed::RunContext &ctx) override {
        bool should_block = false;
        {
            std::lock_guard<std::mutex> guard(lock_);
            calls_.push_back(id);
            contexts_.push_back(&ctx);
            projections_.push_back(job.projection());
            if (block_call_ != 0 && calls_.size() == block_call_) {
                entered_ = true;
                should_block = true;
                cv_.notify_all();
            }
        }
        if (should_block) {
            std::unique_lock<std::mutex> guard(lock_);
            guard.unlock();
            const bool cancelled = ctx.wait_cancelled_until(
                std::chrono::steady_clock::now() + std::chrono::seconds(20));
            guard.lock();
            cancel_observed_ = cancelled;
            cv_.notify_all();
            cv_.wait(guard, [this] { return released_; });
        }
        return job.projection() == hal::Projection::out ? out_.execute(job, id, ctx)
                                                        : ffn_.execute(job, id, ctx);
    }
    std::vector<fixed::CallIdentity> calls_;
    std::vector<const fixed::RunContext *> contexts_;
    std::vector<hal::Projection> projections_;
    std::mutex lock_;
    std::condition_variable cv_;
    size_t block_call_ = 0;
    bool entered_ = false, released_ = false;
    bool cancel_observed_ = false;
    bool wait_entered() {
        std::unique_lock<std::mutex> guard(lock_);
        return cv_.wait_for(guard, std::chrono::seconds(20), [this] { return entered_; });
    }
    void unblock() {
        std::lock_guard<std::mutex> guard(lock_);
        released_ = true;
        cv_.notify_all();
    }
    bool wait_cancel_observed() {
        std::unique_lock<std::mutex> guard(lock_);
        return cv_.wait_for(guard, std::chrono::seconds(20), [this] { return cancel_observed_; });
    }

  private:
    Probe out_, ffn_;
};
class TestInferenceBackend : public runtime::InferenceBackend {
  public:
    explicit TestInferenceBackend(std::function<bool(const std::shared_ptr<fixed::RunContext> &)> f)
        : decode_(std::move(f)) {}
    bool Create() override { return true; }
    bool Feed(const float *, size_t, uint32_t) override { ready_ = true; return true; }
    bool Ready(bool *ready) override { *ready = ready_; ready_ = false; return true; }
    bool Decode() override { return false; }
    bool DecodeRun(const std::shared_ptr<fixed::RunContext> &ctx) override {
        ++decode_calls;
        try {
            return decode_(ctx);
        } catch (const Ort::Exception &e) {
            last_ort_code = e.GetOrtErrorCode();
            last_ort_message = e.what();
            throw;
        }
    }
    bool Finish() override { return true; }
    bool Text(std::string *) override { return true; }
    void Destroy() noexcept override {
        ++destroy_calls;
        if (destroy_hook) {
            try { destroy_hook(); } catch (...) { destroy_hook_ok = false; }
        }
    }
    unsigned decode_calls = 0, destroy_calls = 0;
    std::function<void()> destroy_hook;
    bool destroy_hook_ok = true;
    OrtErrorCode last_ort_code = ORT_OK;
    std::string last_ort_message;
  private:
    std::function<bool(const std::shared_ptr<fixed::RunContext> &)> decode_;
    bool ready_ = false;
};
static void test_dual_run(Ort::Env &env, const std::string &dir, const Data &out, const Data &ffn) {
    std::unique_ptr<fixed::Registration> reg;
    auto opts = std::unique_ptr<Ort::SessionOptions>(new Ort::SessionOptions);
    opts->SetGraphOptimizationLevel(GraphOptimizationLevel::ORT_DISABLE_ALL);
    auto backend = std::make_shared<DualProbe>(out, ffn);
    reg.reset(new fixed::Registration(*opts, backend));
    auto session = make_session(env, dir + "/dual.onnx", *opts);
    auto memory = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
    std::vector<uint8_t> a1 = out.a, b1 = out.b, a2 = ffn.a, b2 = ffn.b;
    uint8_t za1 = out.za[0], za2 = ffn.za[0];
    int8_t zb1 = 0, zb2 = 0;
    std::vector<Ort::Value> inputs;
    inputs.reserve(8);
    inputs.push_back(Ort::Value::CreateTensor<uint8_t>(memory, a1.data(), a1.size(),
                                                       out.ashape.data(), out.ashape.size()));
    inputs.push_back(Ort::Value::CreateTensor<int8_t>(memory, reinterpret_cast<int8_t *>(b1.data()),
                                                      b1.size(), out.bshape.data(),
                                                      out.bshape.size()));
    inputs.push_back(Ort::Value::CreateTensor<uint8_t>(memory, &za1, 1, nullptr, 0));
    inputs.push_back(Ort::Value::CreateTensor<int8_t>(memory, &zb1, 1, nullptr, 0));
    inputs.push_back(Ort::Value::CreateTensor<uint8_t>(memory, a2.data(), a2.size(),
                                                       ffn.ashape.data(), ffn.ashape.size()));
    inputs.push_back(Ort::Value::CreateTensor<int8_t>(memory, reinterpret_cast<int8_t *>(b2.data()),
                                                      b2.size(), ffn.bshape.data(),
                                                      ffn.bshape.size()));
    inputs.push_back(Ort::Value::CreateTensor<uint8_t>(memory, &za2, 1, nullptr, 0));
    inputs.push_back(Ort::Value::CreateTensor<int8_t>(memory, &zb2, 1, nullptr, 0));
    const char *in_names[] = {"out_A",  "out_B",  "out_Za",  "out_Zb",
                              "ffn3_A", "ffn3_B", "ffn3_Za", "ffn3_Zb"};
    const char *out_names[] = {"out_Y", "ffn3_Y"};
    std::vector<int32_t> y1(6144), y2(6144);
    std::vector<Ort::Value> outputs;
    outputs.reserve(2);
    outputs.push_back(Ort::Value::CreateTensor<int32_t>(memory, y1.data(), y1.size(),
                                                        out.yshape.data(), out.yshape.size()));
    outputs.push_back(Ort::Value::CreateTensor<int32_t>(memory, y2.data(), y2.size(),
                                                        ffn.yshape.data(), ffn.yshape.size()));
    TestInferenceBackend adapter([&](const std::shared_ptr<fixed::RunContext> &ctx) {
        reg->run_with_context(ctx, [&] {
            Ort::RunOptions options;
            session->Run(options, in_names, inputs.data(), inputs.size(), out_names, outputs.data(),
                         outputs.size());
        });
        return true;
    });
    auto ctx = context(27);
    CHECK(adapter.DecodeRun(ctx));
    CHECK(adapter.decode_calls == 1);
    CHECK(backend->calls_.size() == 2 &&
          backend->calls_[0].invocation_sequence < backend->calls_[1].invocation_sequence);
    CHECK(backend->contexts_[0] == ctx.get() && backend->contexts_[1] == ctx.get());
    for (const auto &id : backend->calls_)
        CHECK(id.run.capture_epoch == 7 && id.run.stream_generation == 11 &&
              id.run.chunk_sequence == 27 && id.invocation_sequence);
    for (size_t i = 0; i < 6144; i++)
        CHECK(y1[i] == get32(out.y, i * 4) && y2[i] == get32(ffn.y, i * 4));

    // Run through the real worker so RESET result publication, Destroy, and ACK
    // are checked while the second ORT Compute still borrows the registration.
    backend->block_call_ = 4;
    backend->entered_ = false;
    backend->released_ = false;
    audio::WaveQueue queue(1, 8, 8);
    std::vector<std::shared_ptr<fixed::RunContext>> worker_contexts;
    TestInferenceBackend worker_backend([&](const std::shared_ptr<fixed::RunContext> &run_ctx) {
        worker_contexts.push_back(run_ctx);
        reg->run_with_context(run_ctx, [&] {
            Ort::RunOptions options;
            session->Run(options, in_names, inputs.data(), inputs.size(), out_names, outputs.data(),
                         outputs.size());
        });
        return true;
    });
    bool unbound_before_destroy = false;
    worker_backend.destroy_hook = [&] {
        reg->begin_run(context(29));
        reg->end_run();
        unbound_before_destroy = true;
    };
    runtime::InferenceWorker worker(queue, worker_backend, 4);
    CHECK(worker.Start(70, 20, 16000) == audio::AudioStatus::kOk);
    audio::WaveBlock block{70, 0, 16000, std::vector<float>{0.25f}};
    CHECK(queue.TryPushData(std::move(block)) == audio::AudioStatus::kOk);
    bool entered = false, observed_cancel = false, no_early_publication = false;
    audio::AudioStatus reset_status = audio::AudioStatus::kInvalidState;
    std::thread controller([&] {
        entered = backend->wait_entered();
        if (entered) {
            reset_status = worker.RequestReset(audio::ResetRequest{70, 700, 1, 0, false});
            observed_cancel = backend->wait_cancel_observed();
            runtime::InferenceResult none{};
            no_early_publication = observed_cancel && worker_backend.destroy_calls == 0 &&
                                   worker.TryPopResult(&none) == audio::AudioStatus::kEmpty;
        }
        backend->unblock();
    });
    const audio::AudioStatus step_status = worker.Step();
    controller.join();
    CHECK(entered && observed_cancel && no_early_publication &&
          reset_status == audio::AudioStatus::kOk && step_status == audio::AudioStatus::kOk &&
          worker_backend.destroy_calls == 1 && worker_backend.last_ort_code == ORT_FAIL &&
          worker_backend.last_ort_message.find("asr.fixed/cancelled") != std::string::npos &&
          worker_backend.destroy_hook_ok && unbound_before_destroy);
    CHECK(worker_contexts.size() == 1 && backend->calls_.size() == 4 &&
          backend->contexts_[2] == worker_contexts[0].get() &&
          backend->contexts_[3] == worker_contexts[0].get() &&
          backend->calls_[2].invocation_sequence < backend->calls_[3].invocation_sequence);
    CHECK(backend->calls_[2].run.capture_epoch == 70 &&
          backend->calls_[2].run.stream_generation == 20 &&
          backend->calls_[2].run.chunk_sequence == 1 &&
          backend->calls_[3].run.capture_epoch == 70 &&
          backend->calls_[3].run.stream_generation == 20 &&
          backend->calls_[3].run.chunk_sequence == 1);
    CHECK(backend->projections_[2] != backend->projections_[3]);
    runtime::InferenceResult interrupted{}, ack{}, none{};
    CHECK(worker.TryPopResult(&interrupted) == audio::AudioStatus::kOk &&
          interrupted.kind == runtime::InferenceResultKind::kInterrupted);
    CHECK(worker.TryPopResult(&ack) == audio::AudioStatus::kOk &&
          ack.kind == runtime::InferenceResultKind::kResetAck && ack.request_id == 700);
    CHECK(worker.TryPopResult(&none) == audio::AudioStatus::kEmpty);

    // The same worker starts a fresh generation and successfully runs both nodes.
    backend->block_call_ = 0;
    CHECK(worker.Start(71, 21, 16000) == audio::AudioStatus::kOk);
    audio::WaveBlock next_block{71, 0, 16000, std::vector<float>{0.5f}};
    CHECK(queue.TryPushData(std::move(next_block)) == audio::AudioStatus::kOk);
    CHECK(worker.Step() == audio::AudioStatus::kOk);
    runtime::InferenceResult next_result{};
    CHECK(worker.TryPopResult(&next_result) == audio::AudioStatus::kOk &&
          next_result.kind == runtime::InferenceResultKind::kPartial &&
          next_result.epoch == 71 && next_result.generation == 21 && next_result.chunk == 1);
    CHECK(worker_contexts.size() == 2 && backend->calls_.size() == 6 &&
          backend->contexts_[4] == worker_contexts[1].get() &&
          backend->contexts_[5] == worker_contexts[1].get() &&
          worker_contexts[1].get() != worker_contexts[0].get() &&
          backend->calls_[4].invocation_sequence < backend->calls_[5].invocation_sequence);
    CHECK(backend->calls_[4].run.capture_epoch == 71 &&
          backend->calls_[4].run.stream_generation == 21 &&
          backend->calls_[4].run.chunk_sequence == 1);
    CHECK(backend->projections_[4] != backend->projections_[5]);
    CHECK(worker.RequestReset(audio::ResetRequest{71, 701, 1, 0, false}) ==
          audio::AudioStatus::kOk);
    CHECK(worker.Step() == audio::AudioStatus::kOk && worker_backend.destroy_calls == 2 &&
          worker_backend.destroy_hook_ok);
    CHECK(worker.TryPopResult(&interrupted) == audio::AudioStatus::kOk &&
          interrupted.kind == runtime::InferenceResultKind::kInterrupted);
    CHECK(worker.TryPopResult(&ack) == audio::AudioStatus::kOk &&
          ack.kind == runtime::InferenceResultKind::kResetAck && ack.request_id == 701);
    std::puts("PASS fixed projection dual node one Run");
}
} // namespace
int main(int argc, char **argv) {
    try {
        CHECK(argc == 2);
        std::string dir = argv[1];
        CHECK(std::string(Ort::GetVersionString()) == "1.24.4");
        Ort::Env env(ORT_LOGGING_LEVEL_WARNING, "p5-fixed-projection");
        {
            Ort::SessionOptions options;
            bool rejected = false;
            try {
                fixed::Registration bad(options, std::shared_ptr<fixed::Backend>());
            } catch (const std::invalid_argument &) {
                rejected = true;
            }
            CHECK(rejected);
        }
        Data out(dir, "out"), ffn(dir, "ffn3");
        test_probe(env, dir, out);
        test_probe(env, dir, ffn);
        test_dual_run(env, dir, out, ffn);
        test_host_backend(env, dir, out);
        test_host_backend(env, dir, ffn);
        std::puts("PASS fixed projection host backend 2 projections");
        std::puts("PASS fixed projection backend ALL");
        return 0;
    } catch (const std::exception &e) {
        std::fprintf(stderr, "FAIL fixed projection: %s\n", e.what());
        return 1;
    }
}
