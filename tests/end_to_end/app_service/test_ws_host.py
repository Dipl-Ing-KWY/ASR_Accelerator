"""Loopback socket checks for the P8-004 primary endpoint."""

import json
import os
import re
import selectors
import sqlite3
import subprocess
import time
import unittest
from contextlib import closing, contextmanager
from pathlib import Path

from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect


BINARY = os.environ.get("ASR_WS_HOST_BIN")
FIXTURE = os.environ.get("ASR_WS_HOST_SEED")
OUTPUT = os.environ.get("ASR_WS_HOST_OUTPUT")
COLLECTOR = "summary-node-01"
TOKEN = "local-only-primary-test-token"
PROTOCOL = "asr.events.v1"
WIRE_LIMIT = 16 * 1024


def readable_db(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


class JournalFixture:
    def __init__(self, path):
        self.path = path
        with readable_db(Path(FIXTURE)) as source, closing(sqlite3.connect(path)) as target:
            source.backup(target)
        with readable_db(path) as db:
            self.device, self.journal_id, low, high, ack = db.execute(
                "SELECT device_id,journal_id,low_seq,high_seq,acked_seq FROM journal_meta WHERE id=1"
            ).fetchone()
            self.history = dict(db.execute("SELECT seq,body FROM reliable_events ORDER BY seq"))
        if (low, high, ack) != (1, 7, 4) or list(self.history) != list(range(1, 8)):
            raise AssertionError("source fixture must retain all of sequences 1..7 with durable ACK 4")

    def acked(self):
        with readable_db(self.path) as db:
            return db.execute("SELECT acked_seq FROM journal_meta WHERE id=1").fetchone()[0]


def listen_port(process):
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        deadline = time.monotonic() + 8
        output = bytearray()
        while time.monotonic() < deadline and selector.select(max(0, deadline - time.monotonic())):
            block = os.read(process.stdout.fileno(), 4096)
            if not block:
                break
            output.extend(block)
            if match := re.search(rb"(?m)^LISTEN ([0-9]+)\r?\n", output):
                port = int(match[1])
                if 0 < port < 65536:
                    return port
                break
            if len(output) > 16384:
                break
    raise AssertionError("server failed to report a loopback listening port")


@unittest.skipUnless(BINARY and FIXTURE and OUTPUT, "run with run_p8_004_ws_host.py")
class HostWebSocketTests(unittest.TestCase):
    @contextmanager
    def host(self):
        directory = Path(OUTPUT) / self._testMethodName
        directory.mkdir(parents=True, exist_ok=False)
        journal = JournalFixture(directory / "journal.sqlite")
        token = directory / "test-token.txt"
        with os.fdopen(os.open(token, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            stream.write(TOKEN + "\n")
        try:
            with (directory / "server.stderr.log").open("wb") as diagnostics:
                process = subprocess.Popen(
                    self.server_command(journal, token),
                    stdout=subprocess.PIPE, stderr=diagnostics,
                )
                try:
                    yield listen_port(process), journal
                finally:
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=3)
                    process.stdout.close()
        finally:
            token.unlink()

    def server_command(self, journal, token):
        return [str(Path(BINARY).resolve()), str(journal.path), journal.device, journal.journal_id,
                COLLECTOR, str(token), "0"]

    def peer(self, port, *, route="/api/v1/events", token=TOKEN, protocol=PROTOCOL):
        headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
        return connect(f"ws://127.0.0.1:{port}{route}", additional_headers=headers,
                       subprotocols=[protocol] if protocol else None, compression=None, proxy=None,
                       max_size=128 * 1024, open_timeout=5, close_timeout=1)

    def subscribe_wire(self, journal, cursor):
        return json.dumps({"type": "subscribe", "schema_version": 1, "role": "primary",
                           "consumer_id": COLLECTOR, "journal_id": journal.journal_id,
                           "after_seq": cursor}, separators=(",", ":"))

    def subscribe(self, peer, journal, requested, effective):
        self.assertEqual(peer.subprotocol, PROTOCOL)
        peer.send(self.subscribe_wire(journal, requested))
        answer = json.loads(peer.recv(timeout=5))
        self.assertEqual(answer["type"], "subscribed")
        self.assertEqual(answer["schema_version"], 1)
        self.assertEqual(answer["journal_id"], journal.journal_id)
        self.assertEqual(answer["requested_after_seq"], requested)
        self.assertEqual(answer["effective_after_seq"], effective)
        self.assertEqual(answer["replay_high_seq"], "7")
        return answer["subscription_id"]

    def replay_tail(self, peer, journal):
        for seq in (5, 6, 7):
            self.assertEqual(peer.recv(timeout=5), journal.history[seq])
        self.assertEqual(json.loads(peer.recv(timeout=5)),
                         {"type": "replay_complete", "schema_version": 1, "through_seq": "7"})

    def ack_wire(self, journal, subscription_id, through="7"):
        return json.dumps({"type": "ack", "schema_version": 1, "consumer_id": COLLECTOR,
                           "journal_id": journal.journal_id, "subscription_id": subscription_id,
                           "through_seq": through}, separators=(",", ":"))

    def check_close(self, peer, expected, allow=()):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                payload = peer.recv(timeout=max(0, deadline - time.monotonic()))
            except ConnectionClosed as exc:
                self.assertIsNotNone(exc.rcvd, "server terminated without its advertised close frame")
                self.assertEqual(exc.rcvd.code, expected)
                return
            self.assertIn(json.loads(payload)["type"], allow)
        self.fail(f"expected WebSocket close {expected}")

    def test_lost_final_ack_reconnects_without_a_fictitious_eighth_event(self):
        with self.host() as (port, journal):
            with self.peer(port) as first:
                prior = self.subscribe(first, journal, "7", "4")
                self.replay_tail(first, journal)
                self.assertEqual(journal.acked(), 4)
            with self.peer(port) as collector:
                current = self.subscribe(collector, journal, "7", "4")
                self.assertNotEqual(prior, current)
                self.replay_tail(collector, journal)
                with self.assertRaises(TimeoutError):
                    collector.recv(timeout=0.15)
                collector.send(self.ack_wire(journal, current))
                self.assertEqual(json.loads(collector.recv(timeout=5)),
                                 {"type": "ack.accepted", "schema_version": 1, "acked_seq": "7"})
                self.assertEqual(journal.acked(), 7)
            with self.peer(port) as idle:
                self.subscribe(idle, journal, "7", "7")
                self.assertEqual(json.loads(idle.recv(timeout=5)),
                                 {"type": "replay_complete", "schema_version": 1, "through_seq": "7"})
                with self.assertRaises(TimeoutError):
                    idle.recv(timeout=0.15)

    def test_replacement_fences_the_delayed_ack(self):
        with self.host() as (port, journal), self.peer(port) as old:
            prior = self.subscribe(old, journal, "4", "4")
            self.replay_tail(old, journal)
            with self.peer(port) as replacement:
                current = self.subscribe(replacement, journal, "4", "4")
                self.assertNotEqual(prior, current)
                try:
                    old.send(self.ack_wire(journal, prior))
                except ConnectionClosed as exc:
                    self.assertIsNotNone(exc.rcvd)
                    self.assertEqual(exc.rcvd.code, 1008)
                else:
                    self.check_close(old, 1008, allow=("error",))
                self.assertEqual(journal.acked(), 4)
                self.replay_tail(replacement, journal)
                replacement.send(self.ack_wire(journal, current))
                accepted = json.loads(replacement.recv(timeout=5))
                self.assertEqual((accepted["type"], journal.acked()), ("ack.accepted", 7))

    def test_fragmented_message_uses_one_aggregate_byte_limit(self):
        with self.host() as (port, journal):
            wire = self.subscribe_wire(journal, "7")
            bounded = wire.ljust(WIRE_LIMIT)
            with self.peer(port) as fragmented:
                # The first fragment is not valid JSON independently; the
                # full reassembled message is exactly at the byte limit.
                fragmented.send([bounded[:19], bounded[19:4096], bounded[4096:]])
                answer = json.loads(fragmented.recv(timeout=5))
                self.assertEqual((answer["type"], answer["effective_after_seq"]),
                                 ("subscribed", "4"))
                self.replay_tail(fragmented, journal)
            with self.peer(port) as over_limit:
                # A complete JSON prefix in a non-final fragment must not
                # be interpreted as a subscription.
                expanded = wire.ljust(WIRE_LIMIT + 1)
                over_limit.send([expanded[:8192], expanded[8192:]])
                self.check_close(over_limit, 1009, allow=("error",))
                self.assertEqual(journal.acked(), 4)

    def test_handshake_rejects_unauthorized_wrong_route_and_wrong_subprotocol(self):
        with self.host() as (port, journal):
            for label, options, status in (
                ("missing-token", {"token": None}, 401),
                ("wrong-token", {"token": "incorrect-test-token"}, 401),
                ("wrong-route", {"route": "/invalid"}, 404),
                ("missing-protocol", {"protocol": None}, 400),
                ("wrong-protocol", {"protocol": "asr.events.v2"}, 400),
            ):
                with self.subTest(label=label):
                    with self.assertRaises(InvalidStatus) as error:
                        with self.peer(port, **options):
                            self.fail("unsafe request completed the Upgrade")
                    self.assertEqual(error.exception.response.status_code, status)
            self.assertEqual(journal.acked(), 4)

    def test_second_host_cannot_serve_the_same_journal(self):
        with self.host() as (port, journal):
            result = subprocess.run(
                self.server_command(journal, journal.path.with_name("test-token.txt")),
                capture_output=True, check=False, timeout=6,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b"LISTEN ", result.stdout)
            self.assertEqual(journal.acked(), 4)
            with self.peer(port) as sole_writer:
                self.subscribe(sole_writer, journal, "7", "4")
                self.replay_tail(sole_writer, journal)


if __name__ == "__main__":
    unittest.main()
