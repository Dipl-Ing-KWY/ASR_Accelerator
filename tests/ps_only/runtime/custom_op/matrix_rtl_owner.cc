// Simulation bridge for the portable M5 ownership core. No kernel or MMIO.
#include "../../../../ps/driver/asr_matrix_submit_v1.h"
#include <cstdio>
#include <cstdlib>

namespace {
asr_matrix_owner owner{};
void require(bool ok) {
    if (!ok) std::abort();
}
}
extern "C" void admit_projection(unsigned node, unsigned gen, unsigned za,
        unsigned *a, unsigned *b, unsigned *c, unsigned *ffn3,
        unsigned long long *rtl_gen, unsigned *rtl_za) {
    const unsigned k=node==1 ? 2432 : 640;
    asr_matrix_job_v1 descriptor{1,node,gen,0,11,22,33,za};
    asr_matrix_span spans[]={{11,0x100ff8,32*k},{22,0x200fe8,192*k},{33,0x401ff8,24576}};
    asr_matrix_dma_job job{};
    require(asr_matrix_begin(&owner,&descriptor,spans,&job));
    *a=job.a; *b=job.b; *c=job.c; *ffn3=job.node==2;
    *rtl_gen=job.generation; *rtl_za=job.za;
}
extern "C" void check_retirement(unsigned long long gen, unsigned done,
        unsigned offline, unsigned bytes, unsigned success_expected) {
    // Replay this exact hardware sample with a missing IRQ-exit witness.
    auto pending=owner;
    require(!asr_matrix_retire(&pending,gen,done && !offline,0,bytes));
    require(pending.state==ASR_MATRIX_OFFLINE);
    const bool cpu_access=asr_matrix_retire(&owner,gen,done && !offline,1,bytes);
    require(cpu_access==bool(success_expected));
    require(owner.state==(cpu_access ? ASR_MATRIX_IDLE : ASR_MATRIX_OFFLINE));
    require(!asr_matrix_retire(&owner,gen,1,1,24576)); // Late/duplicate notification.
    std::printf("PS_RTL generation=%llu done=%u offline=%u private_bytes=%u cpu_access=%d\n",
                gen,done,offline,bytes,int(cpu_access));
}
