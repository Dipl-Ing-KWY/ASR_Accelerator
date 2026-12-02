#ifndef ASR_MATRIX_JOB_BACKEND_H
#define ASR_MATRIX_JOB_BACKEND_H
#include "asr_fixed_projection_backend.h"
#include "asr_matrix_job_v1.h"
#include <array>
#include <memory>

namespace asr { namespace hal {
struct MatrixHandles { std::uint32_t a, b, c; };
struct MatrixCompletion {
    fixed::BackendStatus status;
    std::uint64_t generation;
    std::size_t bytes;
    bool irq_retired;
};
// Single-owner port. install() atomically provisions whole A, sealed B and private C.
// stage_a() copies and synchronizes for device. read_c() synchronizes for CPU.
// quarantine() pins device-owned backing even after this session is destroyed.
class MatrixPort {
public:
    virtual ~MatrixPort() {}
    virtual MatrixHandles install(unsigned node, const std::vector<std::uint8_t>& panel) = 0;
    virtual void stage_a(std::uint32_t handle,const std::uint8_t* data,std::size_t size) = 0;
    virtual void discard_staged_a(std::uint32_t handle) noexcept = 0;
    virtual MatrixCompletion submit(const asr_matrix_job_v1&,const fixed::RunContext&) = 0;
    virtual void read_c(std::uint32_t handle,std::int32_t* dst,std::size_t elements) = 0;
    virtual void quarantine() noexcept = 0;
};
struct MatrixCounters {
    std::uint64_t b_loads=0,b_bytes=0,a_copies=0,a_bytes=0,submits=0,irq_retired=0;
    std::uint64_t cold_b_ns=0,stage_a_ns=0,c_bytes=0;
};
class MatrixJobBackend final : public fixed::Backend {
public:
    explicit MatrixJobBackend(std::unique_ptr<MatrixPort> port);
    void bind_constant(unsigned node,const std::int8_t* raw,std::size_t bytes);
    std::vector<std::int32_t> run(unsigned node,const std::uint8_t* a,std::size_t bytes,
                                  std::uint8_t za,const fixed::RunContext&);
    MatrixCounters counters() const;
    fixed::BackendResult execute(const PreparedJob&,const fixed::CallIdentity&,
                                 const fixed::RunContext&) override;
private:
    mutable std::mutex mutex_;
    std::unique_ptr<MatrixPort> port_;
    MatrixHandles slots_[2]{};
    MatrixCounters counts_;
    std::uint64_t generation_=0;
    bool offline_=false;
};
}}
#endif
