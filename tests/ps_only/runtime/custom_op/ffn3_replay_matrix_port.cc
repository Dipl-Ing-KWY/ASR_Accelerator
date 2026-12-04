#include "ffn3_replay_matrix_port.h"
#include "asr_matrix_w0_review.h"
#include "asr_w0_clock.h"
#include "fixed_projection_sha256.h"

#include <algorithm>
#include <cctype>
#include <fstream>
#include <iterator>
#include <limits>
#include <map>
#include <sstream>
#include <stdexcept>

namespace asr { namespace test {
namespace {
const char* kBHash = "3666fad16d5093df478272dabbde67d0745824bea90d5e17b090327bc1c8b8e3";
const char* kPanelHash = "3d1f25e2af9b596f2fffe3b0272086eeaff7c3cd30457852204a64754dbf6f36";
const char* kFlow = "HOST_ORTRUNTIME_CUSTOM_OP_XSIM_RESPONSE_REPLAY_ONLY";

void require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}
std::string trim(std::string s) {
    while (!s.empty() && std::isspace(static_cast<unsigned char>(s.back()))) s.pop_back();
    std::size_t first = 0;
    while (first < s.size() && std::isspace(static_cast<unsigned char>(s[first]))) ++first;
    return s.substr(first);
}
std::vector<std::uint8_t> read_file(const std::filesystem::path& path) {
    std::ifstream in(path, std::ios::binary);
    require(bool(in), "replay: cannot open fixture");
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}
std::string read_text(const std::filesystem::path& path) {
    auto bytes = read_file(path);
    return std::string(bytes.begin(), bytes.end());
}
std::map<std::string,std::string> read_kv(const std::filesystem::path& path) {
    std::istringstream input(read_text(path));
    std::map<std::string,std::string> values;
    std::string line;
    while (std::getline(input, line)) {
        line = trim(line);
        if (line.empty() || line[0] == '#') continue;
        const auto eq = line.find('=');
        require(eq != std::string::npos && eq != 0, "replay: malformed key=value record");
        const auto key = trim(line.substr(0, eq));
        const auto value = trim(line.substr(eq + 1));
        require(!value.empty() && values.emplace(key, value).second,
                "replay: empty or duplicate key");
    }
    return values;
}
std::uint64_t number(const std::string& value) {
    require(!value.empty() && value[0] != '-', "replay: negative integer rejected");
    std::size_t used = 0;
    const auto parsed = std::stoull(value, &used, 0);
    require(used == value.size(), "replay: malformed integer");
    return parsed;
}
std::string required(const std::map<std::string,std::string>& values, const std::string& key) {
    const auto it = values.find(key);
    require(it != values.end(), "replay: missing manifest key");
    return it->second;
}
std::filesystem::path safe_child(const std::filesystem::path& root, const std::string& name) {
    const std::filesystem::path rel(name);
    require(!rel.empty() && rel.is_relative(), "replay: fixture path must be relative");
    for (const auto& part : rel)
        require(part != ".." && part != ".", "replay: fixture path traversal rejected");
    return root / rel;
}
std::vector<std::uint8_t> checked_file(const std::filesystem::path& root,
        const std::map<std::string,std::string>& values, const std::string& stem) {
    const auto path = safe_child(root, required(values, stem + "_file"));
    auto bytes = read_file(path);
    const auto got = fixed::Sha256Hex(bytes.data(), bytes.size());
    require(got == required(values, stem + "_sha256"), "replay: fixture hash mismatch");
    return bytes;
}
std::uint32_t le32(const std::uint8_t* p) {
    return std::uint32_t(p[0]) | (std::uint32_t(p[1]) << 8) |
           (std::uint32_t(p[2]) << 16) | (std::uint32_t(p[3]) << 24);
}
std::vector<std::int32_t> decode_i32le(const std::vector<std::uint8_t>& bytes) {
    require(bytes.size() == 24576, "replay: C fixture must hold 6144 INT32 values");
    std::vector<std::int32_t> out(6144);
    for (std::size_t i=0; i<out.size(); ++i) out[i] = static_cast<std::int32_t>(le32(bytes.data()+4*i));
    return out;
}
} // namespace

ReplayManifest load_replay_manifest(const std::filesystem::path& fixture_dir) {
    ReplayManifest m;
    m.root = std::filesystem::absolute(fixture_dir);
    m.fields = read_kv(m.root / "replay.manifest");
    require(required(m.fields,"schema") == "1", "replay: unsupported manifest schema");
    require(required(m.fields,"flow") == kFlow, "replay: wrong flow label");
    require(required(m.fields,"node") == "2", "replay: FFN3 node required");
    require(required(m.fields,"physical_dma") == "false", "replay: physical DMA must remain disabled");
    require(required(m.fields,"model_file")=="ffn3.onnx", "replay: expected pinned FFN3 graph name");
    (void)checked_file(m.root,m.fields,"model");
    m.a[0] = checked_file(m.root,m.fields,"a0");
    m.a[1] = checked_file(m.root,m.fields,"a1");
    m.b = checked_file(m.root,m.fields,"b");
    m.rtl_c[0] = checked_file(m.root,m.fields,"rtl_c0");
    m.rtl_c[1] = checked_file(m.root,m.fields,"rtl_c1");
    m.golden_c[0] = checked_file(m.root,m.fields,"gold0");
    m.golden_c[1] = checked_file(m.root,m.fields,"gold1");
    require(m.a[0].size()==20480 && m.a[1].size()==20480 && m.b.size()==122880,
            "replay: FFN3 A/B extent mismatch");
    require(fixed::Sha256Hex(m.b.data(),m.b.size())==kBHash,
            "replay: B does not match pinned FFN3 constant");
    require(fixed::Sha256Hex(m.a[0].data(),m.a[0].size()) !=
            fixed::Sha256Hex(m.a[1].data(),m.a[1].size()), "replay: A inputs did not change");
    (void)decode_i32le(m.rtl_c[0]); (void)decode_i32le(m.rtl_c[1]);
    (void)decode_i32le(m.golden_c[0]); (void)decode_i32le(m.golden_c[1]);
    const auto z0=number(required(m.fields,"za0")), z1=number(required(m.fields,"za1"));
    require(z0<=255 && z1<=255, "replay: Za outside uint8 range");
    m.za[0]=static_cast<std::uint8_t>(z0); m.za[1]=static_cast<std::uint8_t>(z1);

    const auto id = checked_file(m.root,m.fields,"identity");
    std::istringstream ids(std::string(id.begin(),id.end()));
    std::uint32_t id_word=0, build=0, config=0, abi=0;
    require(bool(ids >> std::hex >> id_word >> build >> config >> abi), "replay: malformed XSim identity");
    std::string extra; require(!(ids >> extra), "replay: extra XSim identity fields");
    // This offline-only transport still supports archived pre-witness receipts.
    require(asr_w0_identity_ok(id_word,build,config,abi) ||
            asr_w0_irq_source_identity_ok(id_word,build,config,abi),
            "replay: XSim identity/ABI guard failed");

    const auto clock = read_kv(safe_child(m.root,required(m.fields,"clock_file")));
    const auto clock_bytes=read_file(safe_child(m.root,required(m.fields,"clock_file")));
    require(fixed::Sha256Hex(clock_bytes.data(),clock_bytes.size())==required(m.fields,"clock_sha256"),
            "replay: clock witness hash mismatch");
    asr_w0_clock_snapshot snapshot{};
    const auto u32_field=[&](const std::string& key) {
        const auto v=number(required(clock,key));
        require(v<=std::numeric_limits<asr_w0_u32>::max(), "replay: clock field exceeds uint32");
        return static_cast<asr_w0_u32>(v);
    };
    snapshot.fclk0_ctrl=u32_field("ctrl");
    snapshot.iopll_ctrl=u32_field("pll");
    snapshot.pll_status=u32_field("lock");
    snapshot.fclk0_gate=u32_field("gate");
    snapshot.boot_mode=u32_field("mode");
    snapshot.ps_hz=u32_field("ps_hz");
    snapshot.ccf_hz=number(required(clock,"ccf_hz"));
    snapshot.ccf_enabled=number(required(clock,"ccf_enabled"))==1;
    require(asr_w0_clock_nominal_hz(&snapshot)==99999999u,
            "replay: inherited nominal 100 MHz clock guard failed");

    for (unsigned i=0;i<2;++i) {
        const auto terminal=checked_file(m.root,m.fields,"terminal"+std::to_string(i));
        const auto ack=checked_file(m.root,m.fields,"ack"+std::to_string(i));
        std::istringstream t(std::string(terminal.begin(),terminal.end()));
        std::uint64_t gen=0; unsigned status=0,error=0,node=0,rd=0,wr=0,rdp=0,wrp=0;
        require(bool(t >> gen >> status >> error >> node >> rd >> wr >> rdp >> wrp),
                "replay: malformed XSim terminal tuple");
        require(!(t >> extra), "replay: extra XSim terminal fields");
        require(gen==i+1 && status==2 && error==0 && node==2 && rd==143360 && wr==24576 &&
                rdp==0 && wrp==0, "replay: XSim terminal tuple rejected");
        m.terminal[i]=asr_w0_terminal{gen,status,error,node,rd,wr,rdp,wrp};
        std::istringstream acks(std::string(ack.begin(),ack.end()));
        unsigned ack_marker=0,irq_low=0,ready=0;
        require(bool(acks >> ack_marker >> irq_low >> ready) && !(acks >> extra),
                "replay: malformed XSim ACK tuple");
        require(ack_marker==1 && irq_low==0 && ready==0, "replay: XSim ACK/IRQ-clear tuple rejected");
        m.ack_valid[i]=true;
    }
    return m;
}
const std::vector<std::uint8_t>& replay_a(const ReplayManifest& m,unsigned i) {
    require(i<2,"replay: A index"); return m.a[i];
}
const std::vector<std::uint8_t>& replay_golden_c(const ReplayManifest& m,unsigned i) {
    require(i<2,"replay: golden C index"); return m.golden_c[i];
}
std::uint8_t replay_za(const ReplayManifest& m,unsigned i) {
    require(i<2,"replay: Za index"); return m.za[i];
}

struct Ffn3ReplayMatrixPort::Impl {
    explicit Impl(const std::filesystem::path& dir,bool late)
        : manifest(load_replay_manifest(dir)), inject_late(late) {}
    ReplayManifest manifest;
    bool inject_late=false, staged=false, completion_ready=false, published=false, quarantined=false;
    unsigned next=0;
    std::uint32_t staged_handle=0;
    std::vector<std::int32_t> c[2];
    asr_matrix_owner owner{ASR_MATRIX_IDLE,0};
    ReplayCounts counts{};
    struct Barrier { Impl* self; unsigned index; bool ack=false, acquired=false; };
    static int ack_and_quiesce(void* raw) {
        auto* b=static_cast<Barrier*>(raw);
        b->ack=(b->index<2 && b->self->manifest.ack_valid[b->index]); return b->ack;
    }
    static int acquire_c(void* raw) {
        auto* b=static_cast<Barrier*>(raw);
        b->acquired=b->self->completion_ready && b->index<2;
        return b->acquired;
    }
    static void publish(void* raw) {
        auto* b=static_cast<Barrier*>(raw);
        if (b->ack && b->acquired) {
            b->self->published=true;
        }
    }
};

Ffn3ReplayMatrixPort::Ffn3ReplayMatrixPort(const std::filesystem::path& d,bool late)
    : impl_(new Impl(d,late)) {}
Ffn3ReplayMatrixPort::~Ffn3ReplayMatrixPort() = default;
hal::MatrixHandles Ffn3ReplayMatrixPort::install(unsigned node,const std::vector<std::uint8_t>& panel) {
    require(node==2 && impl_->counts.installs==0 && !impl_->quarantined,
            "replay: expected one FFN3 B install");
    require(fixed::Sha256Hex(panel.data(),panel.size())==kPanelHash,
            "replay: packed FFN3 B panel mismatch");
    ++impl_->counts.installs;
    return {0x101,0x102,0x103};
}
void Ffn3ReplayMatrixPort::stage_a(std::uint32_t h,const std::uint8_t* data,std::size_t size) {
    require(!impl_->quarantined && !impl_->staged && !impl_->completion_ready &&
            h==0x101 && impl_->next<2 && data && size==20480,
            "replay: A stage precondition failed");
    const auto& expected=impl_->manifest.a[impl_->next];
    require(std::equal(expected.begin(),expected.end(),data), "replay: A order/content differs from capture");
    impl_->staged=true; impl_->staged_handle=h;
    ++impl_->counts.stages;
}
void Ffn3ReplayMatrixPort::discard_staged_a(std::uint32_t h) noexcept {
    if (impl_->staged && h==impl_->staged_handle) {
        impl_->staged=false; impl_->staged_handle=0;
    }
}
hal::MatrixCompletion Ffn3ReplayMatrixPort::submit(const asr_matrix_job_v1& d,
                                                    const fixed::RunContext& run) {
    require(!impl_->quarantined && impl_->staged && impl_->next<2 && !run.cancelled(),
            "replay: submit precondition failed");
    const unsigned i=impl_->next;
    require(d.abi==1 && d.node==2 && d.za==impl_->manifest.za[i] &&
            d.generation_lo==i+1 && d.generation_hi==0 && d.a_handle==0x101 &&
            d.b_handle==0x102 && d.c_handle==0x103,
            "replay: descriptor/Za/order mismatch");
    // These are simulated sentinels only, used to exercise the exact driver lease predicate.
    // Values below 1 MiB are deliberately out-of-DDR software sentinels. They
    // only exercise asr_matrix_begin range rules and are never exported/mapped.
    const asr_matrix_span spans[]={{0x101,0x00001000,20480},
        {0x102,0x00008000,122880},{0x103,0x00026000,24576}};
    asr_matrix_dma_job job{};
    if (!asr_matrix_begin(&impl_->owner,&d,spans,&job))
        return {fixed::BackendStatus::error,0,0,false};
    require(job.a==0x00001000 && job.b==0x00008000 && job.c==0x00026000,
            "replay: lease predicate translation mismatch");
    impl_->staged=false; impl_->staged_handle=0;
    impl_->c[i]=decode_i32le(impl_->manifest.rtl_c[i]);
    impl_->completion_ready=true; impl_->published=false;
    auto terminal=impl_->manifest.terminal[i];
    if (impl_->inject_late && i==0) terminal.generation+=1;
    Impl::Barrier barrier{impl_.get(),i,false,false};
    const asr_w0_retire_ops ops={&Impl::ack_and_quiesce,&Impl::acquire_c,&Impl::publish};
    const int retired=asr_w0_finish(&impl_->owner,&job,&terminal,&ops,&barrier);
    ++impl_->counts.submits; ++impl_->next;
    if (!retired) return {fixed::BackendStatus::error,std::uint64_t(i+1),0,false};
    ++impl_->counts.rtl_terminals; ++impl_->counts.rtl_acks;
    return {fixed::BackendStatus::success,std::uint64_t(i+1),24576,true};
}
void Ffn3ReplayMatrixPort::read_c(std::uint32_t h,std::int32_t* dst,std::size_t n) {
    require(!impl_->quarantined && impl_->published && impl_->completion_ready &&
            h==0x103 && dst && impl_->next>0 && n==6144,
            "replay: C requested before retirement or wrong extent");
    const auto i=impl_->next-1;
    std::copy(impl_->c[i].begin(),impl_->c[i].end(),dst);
    impl_->published=false; impl_->completion_ready=false;
    ++impl_->counts.c_reads; impl_->counts.c_bytes+=24576;
}
void Ffn3ReplayMatrixPort::quarantine() noexcept {
    impl_->quarantined=true; ++impl_->counts.quarantines;
}
ReplayCounts Ffn3ReplayMatrixPort::counts() const noexcept { return impl_->counts; }
enum asr_matrix_owner_state Ffn3ReplayMatrixPort::owner_state() const noexcept { return impl_->owner.state; }
bool Ffn3ReplayMatrixPort::has_unpublished_c() const noexcept { return impl_->completion_ready && !impl_->published; }

}} // namespace asr::test
