#!/usr/bin/env python3
"""Real Linux VFS test for synthetic archive fixture. Never touches DMA/board."""
import argparse
import ctypes
from collections import Counter
import errno
import hashlib
import mmap
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import zlib

MOD = "asr_mic_archive_fixture"
PARAM = Path("/sys/module") / MOD / "parameters"
DEVICE = Path("/dev/asr_mic_archive_test")


def expect_errno(fn, want, label):
    try:
        fn()
    except OSError as e:
        if e.errno == want:
            return
        raise AssertionError(f"{label}: errno {e.errno}, expected {want}") from e
    raise AssertionError(label + ": unexpectedly succeeded")


def command(text):
    (PARAM / "command").write_text(str(text) + "\n", encoding="ascii")


def read_all(fd):
    result = bytearray()
    sizes = (1, 31, 4095, 7, 8192, 117)
    i = 0
    while True:
        part = os.read(fd, sizes[i % len(sizes)])
        i += 1
        if not part:
            return bytes(result)
        result.extend(part)


def expected(count, epoch=42):
    raw = bytearray(count * 4)
    first = (0xFF800000, 0xFFFFFFFF, 0, 1, 0x007FFFFF)
    for i in range(count):
        if i < 5:
            word = first[i]
        else:
            word = (i * 65537 + (epoch & 0xFFFFFF) * 257 + 0x123456) & 0xFFFFFF
            if word & 0x800000:
                word |= 0xFF000000
        raw[4 * i : 4 * i + 4] = word.to_bytes(4, "little")
    return bytes(raw)


def status():
    raw = (PARAM / "status").read_text(encoding="ascii").strip()
    values = dict(part.split("=", 1) for part in raw.split())
    wanted = {
        "version",
        "synthetic",
        "result",
        "registered",
        "closing",
        "published",
        "registry_refs",
        "reader_refs",
        "live_records",
        "record_gets",
        "record_puts",
        "records_freed",
        "archive_bytes",
    }
    if set(values) != wanted:
        raise AssertionError("status fields " + raw)
    parsed = {k: int(v) for k, v in values.items()}
    print("STATUS", raw)
    if parsed["version"] != 1 or parsed["synthetic"] != 1:
        raise AssertionError("fixture identity")
    return parsed


def insert(module, mode):
    subprocess.run(
        ["insmod", str(module), "allow_synthetic_archive=1", "mode=" + mode, "epoch=42"], check=True
    )
    for _ in range(100):
        if DEVICE.exists() and (PARAM / "command").exists():
            return
        time.sleep(0.01)
    subprocess.run(["rmmod", MOD], check=False)
    raise AssertionError("fixture node or controls absent")


def failures(module):
    for state, err in [
        ("error", errno.EIO),
        ("cancel", errno.ECANCELED),
        ("timeout", errno.ETIMEDOUT),
        ("offline", errno.ENODEV),
    ]:
        loaded = False
        try:
            insert(module, "short")
            loaded = True
            expect_errno(lambda: open_dev(), errno.EAGAIN, "pending open")
            command(state)
            expect_errno(lambda: open_dev(), err, state)
            expect_errno(lambda: command("publish"), errno.EALREADY, "terminal replacement")
            stat = status()
            if (
                stat["result"] != -err
                or stat["published"]
                or stat["live_records"]
                or stat["reader_refs"]
            ):
                raise AssertionError("failed result/ledger mismatch")
            subprocess.run(["rmmod", MOD], check=True)
            loaded = False
            print("PASS archive failed", state, "errno", err)
        finally:
            if loaded:
                subprocess.run(["rmmod", MOD], check=False)


def open_dev(flags=os.O_RDONLY):
    return os.open(DEVICE, flags)


def copy_fault(fd, data):
    libc = ctypes.CDLL(None, use_errno=True)
    page = os.sysconf("SC_PAGE_SIZE")
    libc.mmap.argtypes = [
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_long,
    ]
    libc.mmap.restype = ctypes.c_void_p
    libc.mprotect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    libc.read.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t]
    libc.read.restype = ctypes.c_ssize_t
    libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    addr = libc.mmap(None, 2 * page, 3, 0x22, -1, 0)
    if addr == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_errno(), "mmap")
    try:
        if libc.mprotect(addr + page, page, 0) != 0:
            raise OSError(ctypes.get_errno(), "mprotect")
        os.lseek(fd, 0, os.SEEK_SET)
        ctypes.set_errno(0)
        result = libc.read(fd, addr + page, 16)
        if result != -1 or ctypes.get_errno() != errno.EFAULT or os.lseek(fd, 0, os.SEEK_CUR) != 0:
            raise AssertionError("full copy_to_user failure did not preserve offset")
        ctypes.set_errno(0)
        result = libc.read(fd, addr + page - 16, 32)
        if not (0 < result <= 16):
            raise AssertionError(
                f"partial copy_to_user did not short-read: {result}, errno={ctypes.get_errno()}"
            )
        if (
            ctypes.string_at(addr + page - 16, result) != data[:result]
            or os.lseek(fd, 0, os.SEEK_CUR) != result
        ):
            raise AssertionError("partial copy_to_user bytes/offset mismatch")
    finally:
        libc.munmap(addr, 2 * page)


def run_module(module, mode):
    if (Path("/sys/module") / MOD).exists():
        raise AssertionError("fixture module already loaded; refusing to replace")
    count = 4096 * (2 if mode == "short" else 64)
    data = expected(count)
    fds = []
    loaded = False
    try:
        insert(module, mode)
        loaded = True
        expect_errno(lambda: open_dev(), errno.EAGAIN, "pending open")
        initial = status()
        command("publish")
        published = status()
        if (
            not published["published"]
            or published["live_records"] != 1
            or published["archive_bytes"] != len(data)
        ):
            raise AssertionError("publish ledger")
        expect_errno(lambda: open_dev(os.O_WRONLY), errno.EACCES, "write open")
        expect_errno(lambda: open_dev(os.O_RDONLY | os.O_TRUNC), errno.EACCES, "truncating open")
        a = open_dev()
        b = open_dev()
        fds.extend([a, b])
        dupfd = os.dup(a)
        fds.append(dupfd)
        if status()["reader_refs"] != 2:
            raise AssertionError("dup changed open-file reader refs")
        os.close(dupfd)
        fds.remove(dupfd)
        if (
            os.read(a, 5) != data[:5]
            or os.read(b, 9) != data[:9]
            or os.lseek(a, 0, os.SEEK_CUR) != 5
        ):
            raise AssertionError("independent per-fd positions")
        for offset, whence in [
            (-1, os.SEEK_SET),
            (len(data) + 1, os.SEEK_SET),
            (1, os.SEEK_END),
            (-len(data) - 1, os.SEEK_END),
            (0, 12345),
        ]:
            pos = os.lseek(a, 0, os.SEEK_CUR)
            expect_errno(lambda: os.lseek(a, offset, whence), errno.EINVAL, "invalid seek")
            if os.lseek(a, 0, os.SEEK_CUR) != pos:
                raise AssertionError("invalid seek moved offset")
        os.lseek(a, 0, os.SEEK_SET)
        if read_all(a) != data or os.read(a, 1) != b"" or os.read(a, 0) != b"":
            raise AssertionError("segmented read/EOF mismatch")
        expect_errno(lambda: os.write(a, b"x"), errno.EBADF, "write read-only fd")
        import fcntl

        expect_errno(lambda: fcntl.ioctl(a, 0x12345678, 0), errno.ENOTTY, "ioctl")
        expect_errno(
            lambda: mmap.mmap(a, 4096, flags=mmap.MAP_SHARED, prot=mmap.PROT_READ),
            errno.ENODEV,
            "mmap",
        )
        copy_fault(b, data)
        # A dup shares one file position; concurrent reads must consume each word once.
        shared = open_dev()
        alias = os.dup(shared)
        fds.extend([shared, alias])
        chunks = []
        errors = []

        def shared_reader(fd):
            try:
                while True:
                    part = os.read(fd, 256)
                    if not part:
                        break
                    if len(part) % 4:
                        errors.append("unaligned shared read")
                    chunks.append(part)
            except OSError as e:
                errors.append(str(e))

        ts = [
            threading.Thread(target=shared_reader, args=(fd,))
            for fd in (shared, alias, shared, alias)
        ]
        for thread in ts:
            thread.start()
        for thread in ts:
            thread.join(timeout=20)
        if any(thread.is_alive() for thread in ts) or errors:
            raise AssertionError("shared f_pos concurrency " + str(errors))
        actual = Counter(
            word for chunk in chunks for word in (chunk[i : i + 4] for i in range(0, len(chunk), 4))
        )
        wanted = Counter(data[i : i + 4] for i in range(0, len(data), 4))
        if actual != wanted or os.lseek(shared, 0, os.SEEK_CUR) != len(data):
            raise AssertionError("shared f_pos skipped or duplicated data")
        os.close(alias)
        fds.remove(alias)
        os.close(shared)
        fds.remove(shared)
        expect_errno(lambda: command("publish"), errno.EALREADY, "duplicate publish")
        os.lseek(b, 0, os.SEEK_SET)
        if os.read(b, 128) != data[:128]:
            raise AssertionError("duplicate publish replaced archive")
        # VFS module owner must prevent actual unload while descriptors are open.
        result = subprocess.run(
            ["rmmod", MOD], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        print("UNLOAD_WHILE_OPEN", result.returncode, result.stderr.strip())
        if (
            result.returncode == 0
            or int((Path("/sys/module") / MOD / "refcnt").read_text()) < 2
            or not (Path("/sys/module") / MOD).exists()
        ):
            raise AssertionError("rmmod succeeded with live open descriptors")
        failures = []
        running = threading.Event()
        running.set()

        def reader():
            while running.is_set():
                try:
                    fd = open_dev()
                except OSError as e:
                    if e.errno not in (errno.ENODEV, errno.ENOENT):
                        failures.append("open errno " + str(e.errno))
                    continue
                try:
                    if os.read(fd, 32) != data[:32]:
                        failures.append("racing fd bytes")
                except OSError as e:
                    failures.append("read errno " + str(e.errno))
                finally:
                    os.close(fd)

        workers = [threading.Thread(target=reader) for _ in range(4)]
        for t in workers:
            t.start()
        try:
            time.sleep(0.05)
            command("detach")
            time.sleep(0.05)
        finally:
            running.clear()
            for t in workers:
                t.join(timeout=3)
        if any(t.is_alive() for t in workers) or failures:
            raise AssertionError("open/unregister race " + str(failures))
        expect_errno(lambda: open_dev(), errno.ENOENT, "open after unregister")
        detached_status = status()
        if (
            detached_status["registered"] != 0
            or detached_status["closing"] != 1
            or detached_status["published"] != 1
            or detached_status["registry_refs"] != 0
            or detached_status["reader_refs"] != 2
            or detached_status["live_records"] != 1
            or detached_status["archive_bytes"] != len(data)
        ):
            raise AssertionError("detached published history or retained reader ledger")
        os.lseek(a, 0, os.SEEK_SET)
        if read_all(a) != data:
            raise AssertionError("existing fd lost after unregister")
        for fd in fds:
            os.close(fd)
        fds.clear()
        final = status()
        if (
            final["live_records"]
            or final["reader_refs"]
            or final["archive_bytes"]
            or final["record_gets"] != final["record_puts"]
            or final["records_freed"] != published["records_freed"] + 1
        ):
            raise AssertionError("final archive ref/free ledger")
        subprocess.run(["rmmod", MOD], check=True)
        loaded = False
        if (Path("/sys/module") / MOD).exists():
            raise AssertionError("module did not unload")
        print(
            f"PASS archive {mode} bytes={len(data)} sha256={hashlib.sha256(data).hexdigest()} crc32={zlib.crc32(data):08x}"
        )
    finally:
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass
        if loaded:
            proc = subprocess.run(
                ["rmmod", MOD], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            )
            if proc.returncode:
                print("FAIL safe fixture unload:", proc.stderr.strip(), file=sys.stderr)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--module", type=Path, required=True)
    args = p.parse_args()
    module = args.module.resolve()
    if os.geteuid() != 0:
        p.error("run under sudo in the authorized Ubuntu VM")
    if module.name != "asr_mic_archive_fixture.ko" or not module.is_file():
        p.error("expected existing asr_mic_archive_fixture.ko")
    try:
        failures(module)
        run_module(module, "short")
        run_module(module, "long")
        print("PASS archive VFS ALL")
        return 0
    except (OSError, AssertionError, subprocess.CalledProcessError) as e:
        print("FAIL archive VFS:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
