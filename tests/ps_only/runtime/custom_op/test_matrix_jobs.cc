// Test-only coherent-pool/IRQ model. No device file or MMIO.
#include "fixed_projection_op.h"
#include "matrix_job_backend.h"
#include "asr_matrix_submit_v1.h"
#include "job_planner.h"
#include <algorithm>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>

using namespace asr;
static void check(bool ok,const char* why) { if (!ok) throw std::runtime_error(why); }
static std::vector<std::uint8_t> load(const std::string& name) {
    std::ifstream in(name,std::ios::binary);
    check(bool(in),"open fixture");
    return {std::istreambuf_iterator<char>(in),std::istreambuf_iterator<char>()};
}
struct Pool : hal::MatrixPort {
    std::vector<std::uint8_t> b[2],staged;
    std::vector<std::int32_t> result;
    unsigned staged_handle=0, completed_handle=0, quarantines=0;
    bool timeout=false, stale=false;
    asr_matrix_owner owner{};
    fixed::RunContext* cancel_after_copy=nullptr;
    std::uint64_t last=0;
    hal::MatrixHandles install(unsigned node,const std::vector<std::uint8_t>& panel) override {
        check(b[node-1].empty(),"duplicate allocation");
        b[node-1]=panel;
        return {4*node,4*node+1,4*node+2};
    }
    void stage_a(unsigned h,const std::uint8_t* p,std::size_t n) override {
        check(!quarantines && !staged_handle && !completed_handle,"slot ownership");
        staged.assign(p,p+n); staged_handle=h;
        if (cancel_after_copy) cancel_after_copy->cancel();
    }
    void discard_staged_a(unsigned h) noexcept override {
        if (staged_handle==h) staged_handle=0;
    }
    hal::MatrixCompletion submit(const asr_matrix_job_v1& d,const fixed::RunContext&) override {
        const unsigned k=d.node==1 ? 2432:640;
        const auto g=std::uint64_t(d.generation_hi)<<32 | d.generation_lo;
        check(!quarantines && d.abi==1 && d.node>=1 && d.node<=2 && d.za<256 &&
              d.a_handle==staged_handle && d.a_handle==4*d.node && d.b_handle==d.a_handle+1 &&
              d.c_handle==d.a_handle+2 && staged.size()==32*k && g==last+1,"descriptor");
        const asr_matrix_span spans[]={{4*d.node,0x100000,32u*k},
            {4*d.node+1,0x200000,192u*k},{4*d.node+2,0x300000,24576}};
        asr_matrix_dma_job job{};
        check(asr_matrix_begin(&owner,&d,spans,&job) && job.generation==g &&
              job.a==0x100000 && job.b==0x200000 && job.c==0x300000,"M5 authorization");
        last=g;
        if (timeout) {
            check(!asr_matrix_retire(&owner,g,0,0,0),"timeout accepted");
            return {fixed::BackendStatus::timeout,g,0,false};
        }
        if (stale) {
            check(!asr_matrix_retire(&owner,g-1,1,1,24576),"stale accepted");
            return {fixed::BackendStatus::success,g-1,24576,true};
        }
        result.assign(32*192,0);
        for (unsigned row=0;row<32;++row)
            for (unsigned j=0;j<12;++j)
                for (unsigned q=0;q<k;++q) {
                    const auto a=int(staged[row*k+q])-int(d.za);
                    for (unsigned c=0;c<16;++c) {
                        const int w=b[d.node-1][(j*k+q)*16+c];
                        result[row*192+j*16+c]+=a*(w<128 ? w : w-256);
                    }
                }
        check(asr_matrix_retire(&owner,g,1,1,24576),"M5 retire");
        staged_handle=0; completed_handle=d.c_handle;
        return {fixed::BackendStatus::success,g,24576,true};
    }
    void read_c(unsigned h,std::int32_t* out,std::size_t n) override {
        check(!quarantines && h==completed_handle && n==result.size(),"C ownership");
        std::copy(result.begin(),result.end(),out); completed_handle=0;
    }
    void quarantine() noexcept override { ++quarantines; }
};
// Observe that the ordinary backend still receives a full packet work list.
struct LegacyProbe : fixed::Backend {
    unsigned calls=0;
    fixed::BackendResult execute(const hal::PreparedJob& job,const fixed::CallIdentity& id,
                                 const fixed::RunContext&) override {
        check(job.projection()==hal::Projection::ffn3 && job.work_count()==24 &&
              job.aggregate_bytes()==24576,"legacy packet route");
        ++calls;
        return {id,fixed::BackendStatus::success,0,24,job.schedule_sha256(),load("p2.0.c")};
    }
};
int main() {
    Ort::Env env(ORT_LOGGING_LEVEL_FATAL,"matrix");
    Ort::MemoryInfo mem=Ort::MemoryInfo::CreateCpu(OrtArenaAllocator,OrtMemTypeDefault);
    Pool* pool=new Pool;
    auto backend=std::make_shared<hal::MatrixJobBackend>(std::unique_ptr<hal::MatrixPort>(pool));
    Ort::SessionOptions opt;
    opt.SetIntraOpNumThreads(1);
    fixed::Registration reg(opt,backend);
    std::uint64_t call_ns=0;
    for (unsigned node=1;node<=2;++node) {
        const std::string prefix="p"+std::to_string(node);
        Ort::Session session(env,(prefix+".onnx").c_str(),opt);
        check(backend->counters().b_loads==node,"B not sealed at kernel creation");
        const std::int64_t k=node==1?2432:640;
        std::vector<std::int64_t> dims=node==1 ? std::vector<std::int64_t>{1,32,k} :
                                                  std::vector<std::int64_t>{32,1,k};
        for(unsigned iteration=0;iteration<2;++iteration) {
            auto a=load(prefix+"."+std::to_string(iteration)+".a");
            std::uint8_t za=(node==1?114:1)+iteration;
            Ort::Value inputs[2]={Ort::Value::CreateTensor(mem,a.data(),a.size(),dims.data(),3),
                Ort::Value::CreateTensor(mem,&za,1,nullptr,0)};
            const char* names[]={"A","Za"}; const char* outputs[]={"Y"};
            auto run=std::make_shared<fixed::RunContext>(fixed::RunIdentity{1,node,iteration});
            reg.run_with_context(run,[&]{
                const auto begin=std::chrono::steady_clock::now();
                auto y=session.Run(Ort::RunOptions{nullptr},names,inputs,2,outputs,1);
                call_ns+=std::chrono::duration_cast<std::chrono::nanoseconds>(
                    std::chrono::steady_clock::now()-begin).count();
                auto golden=load(prefix+"."+std::to_string(iteration)+".c");
                check(golden.size()==24576 && !std::memcmp(y[0].GetTensorData<std::int32_t>(),golden.data(),24576),"ORT output");
            });
        }
    }
    const auto counts=backend->counters();
    check(counts.b_loads==2 && counts.a_copies==4 && counts.submits==4 && counts.irq_retired==4 &&
          counts.b_bytes==589824 && counts.a_bytes==196608 && counts.c_bytes==98304,"counters");
    std::cout<<"HOST ORT: 4 calls, 24576 INT32 matched; B uploads=2/"<<counts.b_bytes
             <<" B raw A copies=4/"<<counts.a_bytes<<" B descriptors=4 mock IRQ retirements=4 private C="
             <<counts.c_bytes<<" B cold_B_ns="<<counts.cold_b_ns<<" stage_A_ns="<<counts.stage_a_ns<<" four_session_runs_ns="<<call_ns<<"\n";
    auto a=load("p2.0.a");
    {
        auto legacy=std::make_shared<LegacyProbe>();
        Ort::SessionOptions options;
        options.SetIntraOpNumThreads(1);
        fixed::Registration old(options,legacy);
        Ort::Session sess(env,"p2.onnx",options);
        const std::int64_t dims[]={32,1,640};
        std::uint8_t za=1;
        Ort::Value inputs[]={Ort::Value::CreateTensor(mem,a.data(),a.size(),dims,3),
                             Ort::Value::CreateTensor(mem,&za,1,nullptr,0)};
        const char* in[]={"A","Za"}; const char* out[]={"Y"};
        old.run_with_context(std::make_shared<fixed::RunContext>(fixed::RunIdentity{1,1,1}),[&]{
            sess.Run(Ort::RunOptions{nullptr},in,inputs,2,out,1);
        });
        check(legacy->calls==1 && backend->counters().submits==4,"backend selection");
        std::cout<<"HOST legacy selection: FFN3 delivered one 24-work packet job\n";
    }
    fixed::RunContext run({1,1,3});
    try { backend->run(2,a.data(),a.size()-1,1,run); throw 0; } catch(const std::invalid_argument&) {}
    fixed::RunContext cancelled({1,1,4});
    pool->cancel_after_copy=&cancelled;
    try { backend->run(2,a.data(),a.size(),1,cancelled); throw 0; } catch(const std::runtime_error&) {}
    check(!pool->staged_handle && pool->last==4 && !pool->quarantines,"unsubmitted cancel");
    pool->cancel_after_copy=nullptr;
    pool->timeout=true;
    try { backend->run(2,a.data(),a.size(),1,run); throw 0; } catch(const std::runtime_error&) {}
    try { backend->run(2,a.data(),a.size(),1,run); throw 0; } catch(const std::runtime_error&) {}
    check(pool->quarantines==1 && pool->owner.state==ASR_MATRIX_OFFLINE && pool->last==5 && pool->staged_handle==8 &&
          backend->counters().c_bytes==counts.c_bytes,"timeout released or published");
    Pool* stale=new Pool;
    hal::MatrixJobBackend second{std::unique_ptr<hal::MatrixPort>(stale)};
    auto raw_b=load("p2.b");
    auto* signed_b=reinterpret_cast<std::int8_t*>(raw_b.data());
    raw_b[0]^=1;
    try { second.bind_constant(2,signed_b,raw_b.size()); throw 0; } catch(const std::invalid_argument&) {}
    raw_b[0]^=1; second.bind_constant(2,signed_b,raw_b.size());
    stale->stale=true;
    try { second.run(2,a.data(),a.size(),1,run); throw 0; } catch(const std::runtime_error&) {}
    check(stale->owner.state==ASR_MATRIX_OFFLINE && stale->quarantines==1 && second.counters().c_bytes==0,"stale publication");
    std::cout<<"HOST protections: short A and bad B rejected; pre-START cancellation discarded; timeout and stale generation quarantine\n";
}
