// HOST-only ownership prototype. The device anchor outlives both external owners.
#include "../../../ps/driver/asr_matrix_w0_review.h"
#include <array>
#include <cassert>
#include <future>
#include <memory>
#include <mutex>
#include <thread>
#include <cstdio>

struct backing {
    unsigned device_byte = 0;
    unsigned cpu_byte = 0;
};

struct lease {
    backing device;
    std::array<backing, 3> buffers;
};

struct irq_barrier {
    std::promise<void> waiting;
    std::thread &handler;
    bool cache_ok;
};

struct retirement {
    std::shared_ptr<lease> &pin;
    irq_barrier &irq;
    unsigned &public_byte;
    unsigned &publications;

    static int sync_irq(void *arg) {
        auto &r = *static_cast<retirement *>(arg);
        r.irq.waiting.set_value();
        r.irq.handler.join();
        return 1;
    }
    static int sync_cpu(void *arg) {
        auto &r = *static_cast<retirement *>(arg);
        if (!r.irq.cache_ok) return 0;
        auto &c = r.pin->buffers[2];
        c.cpu_byte = c.device_byte;
        return 1;
    }
    static void publish(void *arg) {
        auto &r = *static_cast<retirement *>(arg);
        r.public_byte = r.pin->buffers[2].cpu_byte;
        ++r.publications;
        r.pin.reset();
    }
};

struct device_anchor {
    std::mutex process_lock;
    std::shared_ptr<lease> platform = std::make_shared<lease>();
    std::shared_ptr<lease> file = platform;
    std::shared_ptr<lease> pin;
    asr_matrix_owner owner{};
    asr_matrix_dma_job job{};
    unsigned public_byte = 0, publications = 0;

    bool begin(unsigned generation) {
        std::lock_guard<std::mutex> guard(process_lock);
        asr_matrix_job_v1 desc{1, 2, generation, 0, 11, 12, 13, 128};
        const asr_matrix_span spans[] = {{11,0x100000,20480},{12,0x200000,122880},{13,0x300000,24576}};
        if (!platform || !file || !asr_matrix_begin(&owner, &desc, spans, &job)) return false;
        pin = platform;
        return true;
    }
    void detach(bool is_file) {
        std::lock_guard<std::mutex> guard(process_lock);
        if (owner.state == ASR_MATRIX_BUSY) owner.state = ASR_MATRIX_OFFLINE;
        (is_file ? file : platform).reset();
    }
    bool finish(const asr_w0_terminal *snapshot, irq_barrier &irq) {
        std::lock_guard<std::mutex> guard(process_lock);
        retirement r{pin, irq, public_byte, publications};
        asr_w0_retire_ops ops{r.sync_irq, r.sync_cpu, r.publish};
        return asr_w0_finish(&owner, &job, snapshot, &ops, &r);
    }
};

enum class outcome { normal, timeout, pending_write, detach_first, cache_failure };

static void exercise(outcome test) {
    device_anchor anchor;
    std::weak_ptr<lease> observed = anchor.platform;
    assert(anchor.begin(1));
    std::promise<void> allow_response;
    auto response = allow_response.get_future();
    std::thread handler([&]{
        response.wait();
        // A late device-side write is safe only while the lease remains live.
        auto memory = observed.lock();
        assert(memory);
        memory->buffers[2].device_byte = 0xa5;
    });
    irq_barrier irq{{}, handler, test != outcome::cache_failure};
    auto entered_sync = irq.waiting.get_future();
    asr_w0_terminal terminal{1,2,0,2,143360,24576,0,0};
    bool retired = false;
    std::thread worker;
    bool has_sync = test == outcome::normal || test == outcome::cache_failure;
    if (has_sync) {
        worker = std::thread([&]{ retired = anchor.finish(&terminal, irq); });
        entered_sync.wait();
        // The worker is blocked in sync_irq; nobody can publish or drop the pin.
        assert(!observed.expired() && anchor.publications == 0 && anchor.public_byte == 0);
        assert(anchor.pin->buffers[2].cpu_byte == 0);
    } else if (test != outcome::detach_first) {
        terminal.wr_pending = test == outcome::pending_write;
        assert(!anchor.finish(test == outcome::timeout ? nullptr : &terminal, irq));
        assert(!anchor.begin(2));
    }

    std::promise<void> go, close_started, unbind_started;
    auto start = go.get_future().share();
    std::thread close([&]{ start.wait(); close_started.set_value(); anchor.detach(true); });
    std::thread unbind([&]{ start.wait(); unbind_started.set_value(); anchor.detach(false); });
    go.set_value();
    close_started.get_future().wait();
    unbind_started.get_future().wait();
    if (has_sync) {
        allow_response.set_value();
        worker.join(); // finish joined the handler before the CPU copy
    }
    close.join();
    unbind.join();
    if (!has_sync) {
        assert(observed.use_count() == 1 && !anchor.file && !anchor.platform);
        allow_response.set_value(); // device writes after BOTH owners detached
        handler.join();
    }

    terminal.wr_pending = 0; // valid-looking late/duplicate response
    assert(!anchor.finish(&terminal, irq));
    assert(!anchor.begin(2));
    assert(!anchor.file && !anchor.platform);
    bool success = test == outcome::normal;
    assert(retired == success && observed.expired() == success);
    assert(anchor.publications == unsigned(success));
    assert(anchor.public_byte == (success ? 0xa5u : 0u));
    if (!success) {
        assert(anchor.owner.state == ASR_MATRIX_OFFLINE && observed.use_count() == 1);
        assert(anchor.pin->buffers[2].device_byte == 0xa5 && anchor.pin->buffers[2].cpu_byte == 0);
    }
    // End of isolated host fixture. No runtime quarantine recovery operation.
}

int main() {
    for (auto test : {outcome::normal, outcome::timeout, outcome::pending_write,
                      outcome::detach_first, outcome::cache_failure}) exercise(test);
    std::puts("W0 HOST lifetime: 5 schedules; concurrent close/unbind; private C published 1/5; unresolved leases pinned 4/4");
}
