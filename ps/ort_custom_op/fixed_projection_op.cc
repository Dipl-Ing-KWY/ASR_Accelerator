#include "fixed_projection_op.h"
#include "job_planner.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <exception>
#include <iterator>
#include <limits>
#include <mutex>
#include <new>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace asr {
namespace fixed {
struct OpShape {
    hal::Projection projection;
    std::int64_t a[3], b[2], y[3];
};
#include "fixed_projection_op_shapes.inc"
struct InputError : std::runtime_error {
    explicit InputError(const char *message) : std::runtime_error(message) {}
};

struct SharedState {
    explicit SharedState(std::shared_ptr<Backend> b) : backend(std::move(b)), next(1), borrowers(0) {}
    std::mutex lock;
    std::shared_ptr<Backend> backend;
    std::shared_ptr<RunContext> run;
    std::uint64_t next;
    std::size_t borrowers;
};
static bool same_run(const RunIdentity &a, const RunIdentity &b) {
    return a.capture_epoch == b.capture_epoch && a.stream_generation == b.stream_generation &&
           a.chunk_sequence == b.chunk_sequence;
}
static bool same_call(const CallIdentity &a, const CallIdentity &b) {
    return same_run(a.run,b.run) && a.invocation_sequence == b.invocation_sequence;
}
struct Borrow {
    explicit Borrow(const std::shared_ptr<SharedState> &state) : state_(state), acquired_(false) {
        std::lock_guard<std::mutex> guard(state_->lock);
        if (!state_->run) throw std::runtime_error("asr.fixed/no_run: context missing");
        if (!state_->next) throw std::runtime_error("asr.fixed/resource: invocation sequence exhausted");
        run_ = state_->run;
        id_.run = run_->identity();
        id_.invocation_sequence = state_->next;
        if (state_->next == (std::numeric_limits<std::uint64_t>::max)()) state_->next = 0;
        else ++state_->next;
        ++state_->borrowers;
        acquired_ = true;
    }
    ~Borrow() {
        if (acquired_) {
            std::lock_guard<std::mutex> guard(state_->lock);
            --state_->borrowers;
        }
    }
    std::shared_ptr<SharedState> state_;
    std::shared_ptr<RunContext> run_;
    CallIdentity id_{};
    bool acquired_;
};

struct FixedProjectionKernel {
    FixedProjectionKernel(const OrtApi &api, std::shared_ptr<SharedState> state)
        : api_(api), state_(std::move(state)) {}
    OrtStatusPtr ComputeV2(OrtKernelContext *raw) noexcept {
        try {
            Borrow borrow(state_);
            Ort::KernelContext ctx(raw);
            auto a = ctx.GetInput(0);
            auto b = ctx.GetInput(1);
            auto za = ctx.GetInput(2);
            auto zb = ctx.GetInput(3);
            if (!a.IsTensor() || !b.IsTensor() || !za.IsTensor() || !zb.IsTensor() ||
                a.GetTensorMemoryInfo().GetDeviceType() != OrtMemoryInfoDeviceType_CPU ||
                b.GetTensorMemoryInfo().GetDeviceType() != OrtMemoryInfoDeviceType_CPU ||
                za.GetTensorMemoryInfo().GetDeviceType() != OrtMemoryInfoDeviceType_CPU ||
                zb.GetTensorMemoryInfo().GetDeviceType() != OrtMemoryInfoDeviceType_CPU)
                throw InputError("asr.fixed/invalid_input: inputs must be dense CPU tensors");
            const auto ai = a.GetTensorTypeAndShapeInfo();
            const auto bi = b.GetTensorTypeAndShapeInfo();
            const auto zai = za.GetTensorTypeAndShapeInfo();
            const auto zbi = zb.GetTensorTypeAndShapeInfo();
            if (ai.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_UINT8 ||
                bi.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_INT8 ||
                zai.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_UINT8 ||
                zbi.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_INT8 ||
                !zai.GetShape().empty() || !zbi.GetShape().empty() ||
                zai.GetElementCount() != 1 || zbi.GetElementCount() != 1)
                throw InputError("asr.fixed/invalid_input: input type or scalar shape mismatch");
            const std::vector<std::int64_t> ashape = ai.GetShape();
            const std::vector<std::int64_t> bshape = bi.GetShape();
            const OpShape *shape = nullptr;
            for (std::size_t i=0; i<sizeof(kOpShapes)/sizeof(kOpShapes[0]); ++i) {
                const OpShape &candidate = kOpShapes[i];
                if (ashape == std::vector<std::int64_t>(std::begin(candidate.a),std::end(candidate.a)) &&
                    bshape == std::vector<std::int64_t>(std::begin(candidate.b),std::end(candidate.b))) {
                    shape=&candidate; break;
                }
            }
            if (!shape)
                throw InputError("asr.fixed/invalid_input: unsupported projection shape");
            const std::size_t rows = static_cast<std::size_t>(shape->a[0]*shape->a[1]);
            const std::size_t k = static_cast<std::size_t>(shape->b[0]);
            const std::size_t cols = static_cast<std::size_t>(shape->b[1]);
            if (ai.GetElementCount()!=rows*k || bi.GetElementCount()!=k*cols ||
                *zb.GetTensorData<std::int8_t>() != 0)
                throw InputError("asr.fixed/invalid_input: input length or B zero point mismatch");
            if (borrow.run_->cancelled()) throw std::runtime_error("asr.fixed/cancelled");
            const hal::MatrixInputs input{static_cast<std::uint32_t>(rows),static_cast<std::uint32_t>(k),
                static_cast<std::uint32_t>(cols), a.GetTensorData<std::uint8_t>(), rows*k,
                b.GetTensorData<std::int8_t>(),k*cols,*za.GetTensorData<std::uint8_t>()};
            const hal::PreparedJob job(shape->projection, input);
            if (borrow.run_->cancelled()) throw std::runtime_error("asr.fixed/cancelled");
            BackendResult result;
            try {
                result=state_->backend->execute(job, borrow.id_, *borrow.run_);
            } catch (const std::exception &e) {
                throw std::runtime_error(std::string("asr.fixed/backend_exception: ") + e.what());
            } catch (...) {
                throw std::runtime_error("asr.fixed/backend_exception: unknown");
            }
            const int status=static_cast<int>(result.status);
            if (status < static_cast<int>(BackendStatus::success) ||
                status > static_cast<int>(BackendStatus::offline))
                throw std::runtime_error("asr.fixed/protocol: status");
            if (!same_call(result.identity,borrow.id_))
                throw std::runtime_error("asr.fixed/protocol: identity");
            if (result.schedule_sha256 != job.schedule_sha256())
                throw std::runtime_error("asr.fixed/protocol: schedule");
            if (result.status != BackendStatus::success) {
                static const char *const names[] = {"success", "backend_error", "cancelled", "backend_timeout", "backend_offline"};
                char raw_text[32];
                std::snprintf(raw_text, sizeof(raw_text), " raw=0x%08x", static_cast<unsigned>(result.raw_status));
                throw std::runtime_error(std::string("asr.fixed/")+names[status]+raw_text);
            }
            if (result.raw_status)
                throw std::runtime_error("asr.fixed/protocol: raw_status");
            if (result.completed_works != job.work_count())
                throw std::runtime_error("asr.fixed/protocol: work_count");
            if (result.output_le.size() != job.aggregate_bytes() || result.output_le.size() != rows*cols*4)
                throw std::runtime_error("asr.fixed/protocol: output_bytes");
            std::vector<std::int32_t> decoded(rows*cols);
            for (std::size_t i=0; i<rows*cols; ++i) {
                const std::size_t j=4*i;
                const std::uint32_t u=static_cast<std::uint32_t>(result.output_le[j]) |
                    (static_cast<std::uint32_t>(result.output_le[j+1])<<8) |
                    (static_cast<std::uint32_t>(result.output_le[j+2])<<16) |
                    (static_cast<std::uint32_t>(result.output_le[j+3])<<24);
                const std::int64_t signed_value = u <= 0x7fffffffu ? static_cast<std::int64_t>(u) :
                    static_cast<std::int64_t>(u) - (static_cast<std::int64_t>(1)<<32);
                decoded[i]=static_cast<std::int32_t>(signed_value);
            }
            auto output=ctx.GetOutput(0,std::vector<std::int64_t>(std::begin(shape->y),std::end(shape->y)));
            if (!output.IsTensor() ||
                output.GetTensorMemoryInfo().GetDeviceType() != OrtMemoryInfoDeviceType_CPU)
                throw std::runtime_error("asr.fixed/resource: output is not a CPU tensor");
            const auto output_info = output.GetTensorTypeAndShapeInfo();
            if (output_info.GetElementType() != ONNX_TENSOR_ELEMENT_DATA_TYPE_INT32 ||
                output_info.GetShape() != std::vector<std::int64_t>(std::begin(shape->y),std::end(shape->y)) ||
                output_info.GetElementCount() != decoded.size())
                throw std::runtime_error("asr.fixed/resource: output tensor shape or type mismatch");
            std::int32_t *dst=output.GetTensorMutableData<std::int32_t>();
            if (!dst)
                throw std::runtime_error("asr.fixed/resource: missing output span");
            if (!borrow.run_->commit_allowed()) throw std::runtime_error("asr.fixed/cancelled");
            std::memcpy(dst,decoded.data(),decoded.size()*sizeof(decoded[0]));
            return nullptr;
        } catch (const InputError &e) {
            return api_.CreateStatus(ORT_INVALID_ARGUMENT,e.what());
        } catch (const std::bad_alloc &) {
            return api_.CreateStatus(ORT_FAIL,"asr.fixed/resource: allocation failure");
        } catch (const std::exception &e) {
            const char *message = e.what();
            if (std::strncmp(message,"asr.fixed/",10) == 0)
                return api_.CreateStatus(ORT_FAIL,message);
            return api_.CreateStatus(ORT_FAIL,"asr.fixed/resource: adapter failure");
        } catch (...) {
            return api_.CreateStatus(ORT_FAIL,"asr.fixed/resource: unknown adapter failure");
        }
    }
    const OrtApi &api_;
    std::shared_ptr<SharedState> state_;
};
struct FixedProjectionOp : Ort::CustomOpBase<FixedProjectionOp,FixedProjectionKernel,true> {
    explicit FixedProjectionOp(std::shared_ptr<SharedState> state) : state_(std::move(state)) { end_ver_=1; }
    const char *GetName() const { return "FixedMatMulInteger"; }
    std::size_t GetInputTypeCount() const { return 4; }
    std::size_t GetOutputTypeCount() const { return 1; }
    ONNXTensorElementDataType GetInputType(std::size_t i) const {
        return i==0 || i==2 ? ONNX_TENSOR_ELEMENT_DATA_TYPE_UINT8 : ONNX_TENSOR_ELEMENT_DATA_TYPE_INT8;
    }
    ONNXTensorElementDataType GetOutputType(std::size_t) const { return ONNX_TENSOR_ELEMENT_DATA_TYPE_INT32; }
    OrtStatusPtr CreateKernelV2(const OrtApi &api,const OrtKernelInfo *,void **kernel) const noexcept {
        try { *kernel=new FixedProjectionKernel(api,state_); return nullptr; }
        catch (...) { return api.CreateStatus(ORT_FAIL,"asr.fixed/resource: kernel creation failed"); }
    }
    std::shared_ptr<SharedState> state_;
};
struct Registration::Impl {
    explicit Impl(Ort::SessionOptions &options,std::shared_ptr<Backend> backend)
        : state(new SharedState(std::move(backend))), op(state), domain("asr.test.hal") {
        domain.Add(&op); options.Add(domain);
    }
    std::shared_ptr<SharedState> state;
    FixedProjectionOp op;
    Ort::CustomOpDomain domain;
};
Registration::Registration(Ort::SessionOptions &options,std::shared_ptr<Backend> backend) {
    if (!backend) throw std::invalid_argument("backend is required");
    impl_.reset(new Impl(options,std::move(backend)));
}
Registration::~Registration() = default;
void Registration::begin_run(std::shared_ptr<RunContext> run) {
    if (!run || !run->identity().capture_epoch || !run->identity().stream_generation)
        throw std::invalid_argument("valid run context is required");
    std::lock_guard<std::mutex> guard(impl_->state->lock);
    if (impl_->state->run || impl_->state->borrowers) throw std::logic_error("run already bound");
    impl_->state->run=std::move(run);
}
void Registration::end_run() {
    std::lock_guard<std::mutex> guard(impl_->state->lock);
    if (!impl_->state->run || impl_->state->borrowers) throw std::logic_error("run missing or in use");
    impl_->state->run.reset();
}
void Registration::run_with_context(std::shared_ptr<RunContext> run,
                                   const std::function<void()> &callback) {
    if (!callback) throw std::invalid_argument("run callback is required");

    // Keep begin_run outside the cleanup region: a failed bind must leave any
    // existing binding untouched and must not trigger end_run().
    begin_run(run);
    try {
        if (run->cancelled()) throw std::runtime_error("asr.fixed/cancelled");
        callback();
    } catch (...) {
        end_run();
        throw;
    }
    // Keep normal cleanup outside the try so it is performed exactly once and
    // any end_run failure is reported directly.
    end_run();
}
} // namespace fixed
} // namespace asr
