#include "ffn3_replay_matrix_port.h"
#include "fixed_projection_op.h"

#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

using namespace asr;
namespace {
void check(bool ok,const char* why) { if (!ok) throw std::runtime_error(why); }
std::vector<std::int32_t> decode_i32le(const std::vector<std::uint8_t>& bytes) {
    check(bytes.size()==24576,"golden extent must be 6144 INT32");
    std::vector<std::int32_t> out(6144);
    for (std::size_t i=0;i<out.size();++i) {
        const auto* p=bytes.data()+i*4;
        const std::uint32_t word=std::uint32_t(p[0])|(std::uint32_t(p[1])<<8)|
            (std::uint32_t(p[2])<<16)|(std::uint32_t(p[3])<<24);
        out[i]=static_cast<std::int32_t>(word);
    }
    return out;
}
std::string json_string(const char* value) {
    std::string out="\"";
    for (const char* p=value;*p;++p) {
        if (*p=='\\' || *p=='\"') out.push_back('\\');
        if (*p=='\n' || *p=='\r') continue;
        out.push_back(*p);
    }
    out.push_back('\"'); return out;
}
Ort::Session make_session(Ort::Env& env,const std::filesystem::path& model,
                          Ort::SessionOptions& options) {
    return Ort::Session(env,model.c_str(),options);
}
void compare_output(const Ort::Value& output,const std::vector<std::uint8_t>& golden) {
    check(output.IsTensor(),"Custom Op output is not a tensor");
    auto info=output.GetTensorTypeAndShapeInfo();
    check(info.GetElementType()==ONNX_TENSOR_ELEMENT_DATA_TYPE_INT32 &&
          info.GetElementCount()==6144,"Custom Op output type/extent mismatch");
    const std::vector<std::int64_t> shape=info.GetShape();
    check(shape==std::vector<std::int64_t>({32,1,192}),"Custom Op output shape mismatch");
    const auto expected=decode_i32le(golden);
    const auto* actual=output.GetTensorData<std::int32_t>();
    check(actual && std::equal(expected.begin(),expected.end(),actual),
          "Custom Op output differs from independent fixed CPU reference");
}
void invoke(Ort::Session& session,fixed::Registration& registration,Ort::MemoryInfo& memory,
            const test::ReplayManifest& manifest,unsigned index) {
    const auto& a=test::replay_a(manifest,index);
    const auto za=test::replay_za(manifest,index);
    const std::int64_t dims[]={32,1,640};
    Ort::Value inputs[]={
        Ort::Value::CreateTensor(memory,const_cast<std::uint8_t*>(a.data()),a.size(),dims,3),
        Ort::Value::CreateTensor(memory,const_cast<std::uint8_t*>(&za),1,nullptr,0)};
    const char* input_names[]={"A","Za"};
    const char* output_names[]={"Y"};
    std::vector<Ort::Value> outputs;
    const auto run=std::make_shared<fixed::RunContext>(fixed::RunIdentity{1,1,index+1});
    registration.run_with_context(run,[&]{
        outputs=session.Run(Ort::RunOptions{nullptr},input_names,inputs,2,output_names,1);
    });
    check(outputs.size()==1,"Custom Op output count mismatch");
    compare_output(outputs[0],test::replay_golden_c(manifest,index));
}
}

int main(int argc,char** argv) {
    try {
        check(argc==3,"usage: test_matrix_w0_replay <fixture-dir> <report-json>");
        const std::filesystem::path fixture=std::filesystem::absolute(argv[1]);
        const std::filesystem::path report=std::filesystem::absolute(argv[2]);
        auto manifest=test::load_replay_manifest(fixture);
        Ort::Env env(ORT_LOGGING_LEVEL_FATAL,"asr-ffn3-xsim-replay");
        auto memory=Ort::MemoryInfo::CreateCpu(OrtArenaAllocator,OrtMemTypeDefault);

        auto success_owner=std::unique_ptr<test::Ffn3ReplayMatrixPort>(
            new test::Ffn3ReplayMatrixPort(fixture,false));
        auto* success_port=success_owner.get();
        auto backend=std::make_shared<hal::MatrixJobBackend>(
            std::unique_ptr<hal::MatrixPort>(success_owner.release()));
        Ort::SessionOptions options;
        options.SetIntraOpNumThreads(1);
        fixed::Registration registration(options,backend);
        auto session=make_session(env,fixture/"ffn3.onnx",options);
        check(backend->counters().b_loads==1,"FFN3 B was not installed exactly once at session init");
        invoke(session,registration,memory,manifest,0);
        invoke(session,registration,memory,manifest,1);
        const auto counts=backend->counters();
        const auto replay_counts=success_port->counts();
        check(counts.b_loads==1 && counts.b_bytes==122880 && counts.a_copies==2 &&
              counts.a_bytes==40960 && counts.submits==2 && counts.irq_retired==2 &&
              counts.c_bytes==49152,"MatrixJobBackend success counters mismatch");
        check(replay_counts.installs==1 && replay_counts.stages==2 && replay_counts.submits==2 &&
              replay_counts.rtl_terminals==2 && replay_counts.rtl_acks==2 &&
              replay_counts.c_reads==2 && replay_counts.c_bytes==49152 &&
              replay_counts.quarantines==0 && success_port->owner_state()==ASR_MATRIX_IDLE,
              "replay port did not retire/publish exactly two jobs");

        // A bad late-generation completion must throw through the real Custom Op path.
        auto late_owner=std::unique_ptr<test::Ffn3ReplayMatrixPort>(
            new test::Ffn3ReplayMatrixPort(fixture,true));
        auto* late_port=late_owner.get();
        auto late_backend=std::make_shared<hal::MatrixJobBackend>(
            std::unique_ptr<hal::MatrixPort>(late_owner.release()));
        Ort::SessionOptions late_options;
        late_options.SetIntraOpNumThreads(1);
        fixed::Registration late_registration(late_options,late_backend);
        auto late_session=make_session(env,fixture/"ffn3.onnx",late_options);
        check(late_backend->counters().b_loads==1,"late-case B install missing");
        bool rejected=false;
        try { invoke(late_session,late_registration,memory,manifest,0); }
        catch (const Ort::Exception&) { rejected=true; }
        check(rejected,"late completion was swallowed or fell back");
        const auto late_counts=late_backend->counters();
        const auto late_replay=late_port->counts();
        check(late_counts.submits==1 && late_counts.irq_retired==0 && late_counts.c_bytes==0 &&
              late_replay.c_reads==0 && late_replay.quarantines==1 &&
              late_port->owner_state()==ASR_MATRIX_OFFLINE && late_port->has_unpublished_c(),
              "late completion escaped OFFLINE quarantine or published C");

        std::ofstream out(report,std::ios::binary|std::ios::trunc);
        check(bool(out),"cannot create replay report");
        out << "{\n"
            << "  \"mode\":\"HOST_ORTRUNTIME_CUSTOM_OP_XSIM_RESPONSE_REPLAY_ONLY\",\n"
            << "  \"physical_dma\":false,\n"
            << "  \"dispatch\":\"FixedProjectionKernel -> MatrixJobBackend\",\n"
            << "  \"clock_guard\":\"prior HOST snapshot predicate only; not live runtime evidence\",\n"
            << "  \"lease_addresses\":\"below-DDR simulation sentinels only\",\n"
            << "  \"ffn3_b_installs\":1,\n\"a_inputs\":2,\n"
            << "  \"input0_provenance\":\"captured p2.a FFN3 tensor\",\n"
            << "  \"input1_provenance\":\"pinned 1.wav exact-model activation\",\n"
            << "  \"xsim_terminal_ack_retirements\":2,\n\"exact_int32_compared\":12288,\n"
            << "  \"c_publications\":2,\n\"cpu_fallback\":false,\n"
            << "  \"late_generation\":\"rejected; OFFLINE; quarantined; no C read/publication\",\n"
            << "  \"retired_c_bytes\":49152,\n\"late_case_c_bytes\":0,\n"
            << "  \"report_label\":" << json_string(report.string().c_str()) << "\n}\n";
        check(bool(out),"failed while writing report");
        std::cout << "PASS ORT Custom Op FFN3 HOST/XSim replay: B installs=1; two changing sample-derived A; "
                  << "2 XSim terminal/ACK retirements; exact INT32 compared=12288; C publications=2; "
                  << "late generation quarantined; CPU fallback=0; physical DMA=0\n";
        std::cout << "REPORT " << report.string() << "\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "FAIL FFN3 HOST/XSim replay: " << e.what() << "\n";
        return 1;
    }
}
