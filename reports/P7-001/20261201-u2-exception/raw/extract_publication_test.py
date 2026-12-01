"""Compile the actual M4 slot publication branch against a fail-once allocator."""
import argparse
from pathlib import Path


PREFIX = """
#include <memory>
#include <new>
#include <stdexcept>
#include <utility>
namespace hal {
struct ReusablePacketBuffer {
    static bool fail_once;
    ReusablePacketBuffer() {
        if (fail_once) {
            fail_once = false;
            throw std::bad_alloc();
        }
    }
};
bool ReusablePacketBuffer::fail_once = false;
}
struct Cache {};
struct State {
    std::shared_ptr<const Cache> reusable_slot_owner_;
    std::shared_ptr<hal::ReusablePacketBuffer> reusable_slot_;
    void configure(const std::shared_ptr<const Cache> &cached) {
"""
SUFFIX = """
        if (!reusable_slot_) throw std::logic_error("owner without allocation");
    }
};
static void test_fail_retry(State &state, const std::shared_ptr<const Cache> &next) {
    const auto old_owner = state.reusable_slot_owner_;
    const auto old_slot = state.reusable_slot_;
    hal::ReusablePacketBuffer::fail_once = true;
    try {
        state.configure(next);
        throw std::logic_error("expected allocation failure");
    } catch (const std::bad_alloc &) {
        if (state.reusable_slot_owner_ != old_owner || state.reusable_slot_ != old_slot)
            throw std::logic_error("partial slot publication");
    }
    state.configure(next);
    if (state.reusable_slot_owner_ != next || !state.reusable_slot_ ||
        state.reusable_slot_ == old_slot)
        throw std::logic_error("retry failed");
}
int main() {
    State state;
    test_fail_retry(state, std::make_shared<Cache>());
    test_fail_retry(state, std::make_shared<Cache>());
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    text = args.source.read_text(encoding="utf-8")
    start = text.index("if (reusable_slot_owner_ != cached) {")
    end = text.index("buffer_reused =", start)
    args.out.write_text(PREFIX + text[start:end] + SUFFIX, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
