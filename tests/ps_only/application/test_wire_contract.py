"""Independent M9 v1 fixture oracle. This does not exercise a service."""

import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[3]
SCHEMA = ROOT / "docs/spec/schemas/application_v1/wire.schema.json"
PROFILE = ROOT / "configs/application/host_mock_v1.json"
FIXTURES = Path(__file__).with_name("fixtures") / "wire_cases.json"


def strict_json(raw):
    def unique_object(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"duplicate JSON key: {key}")
            obj[key] = value
        return obj

    def reject_constant(value):
        raise ValueError(f"non-JSON constant: {value}")

    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                       parse_constant=reject_constant)
    # Python's decoder accepts escaped unpaired surrogates. The M9 wire
    # contract requires strings that can actually be encoded as UTF-8.
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return value


def serialize(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


class WireContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = strict_json(SCHEMA.read_bytes())
        Draft202012Validator.check_schema(cls.schema)
        cases = strict_json(FIXTURES.read_bytes())
        cls.fixture_version = cases["spec_version"]
        cls.cases = cases["cases"]

    def check_definition(self, name, value, valid=True):
        schema = {"$schema": self.schema["$schema"], "$defs": self.schema["$defs"],
                  "$ref": f"#/$defs/{name}"}
        error = next(Draft202012Validator(schema).iter_errors(value), None)
        if valid:
            if error is not None:
                self.fail(f"{name} rejected value: {error.message[:300]}")
        else:
            self.assertIsNotNone(error, f"{name} wrongly accepted {repr(value)[:300]}")

    def fixture(self, name):
        return copy.deepcopy(next(case["value"] for case in self.cases
                                  if case["name"] == name))

    def test_schema_fixtures(self):
        self.assertEqual("0.1", self.fixture_version)
        for case in self.cases:
            if "value" not in case:
                continue
            with self.subTest(case=case["name"]):
                value = strict_json(serialize(case["value"]))
                self.check_definition(case["definition"], value, case["valid"])

    def test_raw_json_fixtures_reject_before_schema(self):
        for case in self.cases:
            if "value" in case:
                continue
            with self.subTest(case=case["name"]):
                raw = (bytes.fromhex(case["raw_hex"]) if "raw_hex" in case
                       else case["raw"].encode("utf-8"))
                self.assertFalse(case["valid"])
                with self.assertRaises(ValueError):
                    strict_json(raw)

    def test_closed_control_body_and_duration_type(self):
        start = self.fixture("start fixture")
        for name, value in (("max_input_ms", 0), ("max_input_ms", 2**32),
                            ("max_input_ms", "1000"), ("max_input_ms", True),
                            ("request_id", "not-a-uuid"), ("path", "fixture.wav")):
            with self.subTest(field=name, value=value):
                self.check_definition("start", {**start, name: value}, False)
        for name in start:
            with self.subTest(missing=name):
                self.check_definition("start", {key: value for key, value in start.items()
                                                if key != name}, False)
        self.check_definition("stop", self.fixture("abort request"), False)

    def test_event_reliability_major_and_extension(self):
        final = self.fixture("final Chinese and escaped control characters")
        for invalid in ({"schema_version": 2}, {"type": "new.reliable.event"},
                        {"seq": None}, {"seq": 2}, {"seq": "0"},
                        {"session_id": None}):
            with self.subTest(change=invalid):
                self.check_definition("event", {**final, **invalid}, False)
        final["payload"].update(text="", last_sample_index=None, end_reason="eof")
        final["future_optional_field"] = {"some": "metadata"}
        self.check_definition("event", final)

        partial = {**final, "type": "transcript.partial", "seq": None}
        del partial["payload"]["end_reason"]
        self.check_definition("event", partial)
        self.check_definition("event", {**partial, "seq": "2"}, False)

    def test_completed_event_requires_a_final_and_cleanup_evidence(self):
        ended = self.fixture("final Chinese and escaped control characters")
        ended.update(type="session.ended", seq="3", payload={
            "status": "completed", "reason_code": "USER_STOP", "final_seq": "2",
            "last_sample_index": "15999", "input_contiguous": True,
            "resource_cleanup": "confirmed", "config_sha256": "00" * 32,
        })
        self.check_definition("event", ended)
        for invalid in ({"final_seq": None}, {"input_contiguous": False},
                        {"resource_cleanup": "unknown"}, {"status": "interrupted"}):
            with self.subTest(change=invalid):
                self.check_definition("event", {**ended, "payload": {**ended["payload"],
                                                                      **invalid}}, False)
        ended["payload"].update(status="interrupted", final_seq=None,
                                reason_code="SERVICE_RESTART", resource_cleanup="unknown")
        self.check_definition("event", ended)

    def test_ws_message_roles_cursor_and_version(self):
        primary = self.fixture("primary subscribe")
        observer = self.fixture("observer subscribe has no replay cursor")
        ack = self.fixture("primary acknowledgement")
        for value in ({**primary, "after_seq": None}, {**observer, "after_seq": "0"},
                      {**primary, "type": "start"}, {**primary, "schema_version": 2},
                      {**ack, "through_seq": 7}, {**ack, "through_seq": "9223372036854775808"}):
            with self.subTest(value=value):
                self.check_definition("client_message", value, False)
        del ack["subscription_id"]
        self.check_definition("client_message", ack, False)

    def test_http_response_requires_exactly_one_result_branch(self):
        error = self.fixture("structured HTTP error")
        success = {key: value for key, value in error.items() if key != "error"}
        self.check_definition("response", {**success, "data": {"state": "STARTING"}})
        self.check_definition("response", success, False)
        self.check_definition("response", {**error, "data": {}}, False)
        self.assertFalse(Draft202012Validator(self.schema).is_valid({**success, "data": {}}))

    def test_status_declares_dependency_versions_and_test_sources(self):
        fixture = self.fixture("start fixture")
        uuid = fixture["request_id"]
        data = {
            "version": "1", "build": "mock", "config_sha256": "00" * 32,
            "availability": "READY", "command_epoch": uuid, "journal_id": uuid,
            "active_session": None, "active_session_id": None,
            "low_seq": "1", "high_seq": "0", "acked_seq": "0",
            "queues": {}, "storage": {}, "errors": [], "storage_outcome_unknown": False,
            "network_library_version": "4.3.5", "sqlite_version": "3.46.1",
            "runtime_bridge_version": "1",
            "capabilities": {"sources": [{"source_id": fixture["source_id"],
                                          "source_kind": "mock", "test": True}]},
        }
        envelope = {"schema_version": 1, "request_id": uuid, "data": data}
        self.check_definition("status_response", envelope)
        for field in ("network_library_version", "sqlite_version", "runtime_bridge_version"):
            with self.subTest(missing=field):
                self.check_definition("status_response", {**envelope, "data": {
                    key: value for key, value in data.items() if key != field
                }}, False)
        del data["capabilities"]["sources"][0]["test"]
        self.check_definition("status_response", envelope, False)

    def test_start_response_declares_the_selected_capture_window(self):
        start = self.fixture("start fixture")
        identity = self.fixture("final Chinese and escaped control characters")
        data = {
            "request_id": start["request_id"],
            "session_id": identity["session_id"],
            "state": "STARTING",
            "status_url": f"/api/v1/sessions/{identity['session_id']}",
            "selected_window_samples": "16000",
            "sample_rate": 16000,
            "stop_policy": "finish_finite_window",
            "stop_observed_sample": None,
            "stop_pending": False,
        }
        response = {"schema_version": 1, "request_id": start["request_id"], "data": data}
        self.check_definition("start_response", response)
        self.check_definition("status_response", {**response, "data": {}}, False)
        for field in data:
            with self.subTest(missing=field):
                self.check_definition("start_response", {**response, "data": {
                    key: value for key, value in data.items() if key != field
                }}, False)
        for change in ({"state": "RUNNING"}, {"selected_window_samples": 16000},
                       {"sample_rate": 0}, {"stop_pending": True, "stop_observed_sample": "8000"}):
            with self.subTest(change=change):
                self.check_definition("start_response", {**response, "data": {**data, **change}}, False)
        self.check_definition("start_response", {**response, "data": {**data, "stop_pending": True}})

    def test_status_and_progress_snapshot_shapes(self):
        identity = self.fixture("final Chinese and escaped control characters")
        device = {**identity, "type": "device.status", "session_id": None, "seq": None,
                  "payload": {"availability": "READY", "active_session_id": None,
                              "low_seq": "1", "high_seq": "0", "acked_seq": "0",
                              "queues": {}, "storage": {}, "errors": []}}
        self.check_definition("event", device)
        for field in ("queues", "storage", "errors"):
            with self.subTest(missing=field):
                self.check_definition("event", {**device, "payload": {
                    key: value for key, value in device["payload"].items() if key != field
                }}, False)

        session = {**identity, "type": "session.state", "seq": None,
                   "payload": {"state": "RUNNING", "pending_request_id": None,
                               "capture_stopped": False, "asr_progress": None}}
        for value, valid in ((None, True), ({}, True), ([], False), ("RUNNING", False), (3, False)):
            with self.subTest(asr_progress=value):
                session["payload"]["asr_progress"] = value
                self.check_definition("event", session, valid)

    def test_wire_errors_have_bounded_retry_hint_and_required_diagnostics(self):
        response = self.fixture("structured HTTP error")
        response["error"]["code"] = "RATE_LIMITED"
        self.check_definition("response", response, False)
        for value, valid in ((0, True), (2**32 - 1, True), (2**32, False),
                             (-1, False), ("10", False), (True, False)):
            with self.subTest(retry_after_ms=value):
                response["error"]["details"]["retry_after_ms"] = value
                self.check_definition("response", response, valid)

        error = {"schema_version": 1, "type": "error", "code": "INVALID_REQUEST",
                 "message": "Unsupported message format"}
        self.check_definition("server_message", error)
        for field in ("code", "message"):
            with self.subTest(missing=field):
                self.check_definition("server_message", {
                    key: value for key, value in error.items() if key != field
                }, False)

    def test_host_limits_measure_bytes_before_and_after_serialization(self):
        profile = strict_json(PROFILE.read_bytes())
        self.assertFalse(profile["deployable"])
        limits = profile["limits"]
        self.assertEqual(16 * 1024, limits["max_request_bytes"])
        self.assertEqual(16 * 1024, limits["max_text_utf8_bytes"])
        self.assertEqual(128 * 1024, limits["max_event_bytes"])

        start_fixture = self.fixture("start fixture")
        source = profile["source"]
        for field in ("source_id", "bundle_id", "runtime_mode", "max_input_ms"):
            self.assertEqual(start_fixture[field], source[field])
        self.check_definition("uint64", source["selected_window_samples"])
        self.assertLessEqual(int(source["selected_window_samples"]) * 1000,
                             source["sample_rate"] * source["max_input_ms"])

        start = serialize(start_fixture)
        request = start.ljust(limits["max_request_bytes"])
        final = self.fixture("final Chinese and escaped control characters")
        final["payload"]["text"] = "中" * 5461 + "x"
        text = final["payload"]["text"]
        final["payload"]["text"] = "\x00" * limits["max_text_utf8_bytes"]
        escaped_final = serialize(final)
        self.assertLess(len(escaped_final), limits["max_event_bytes"])
        final["future_optional_field"] = ""
        padding = limits["max_event_bytes"] - len(serialize(final))
        final["future_optional_field"] = "x" * padding
        event = serialize(final)
        final["future_optional_field"] += "x"

        for field, data, excess in (
            ("max_request_bytes", request, request + b" "),
            ("max_text_utf8_bytes", text.encode("utf-8"), (text + "x").encode("utf-8")),
            ("max_event_bytes", event, serialize(final)),
        ):
            with self.subTest(field=field):
                # Verify the fixture at both edges. Runtime and reassembled WS
                # message enforcement are separate acceptance tests.
                self.assertEqual(limits[field], len(data))
                self.assertEqual(limits[field] + 1, len(excess))
        self.check_definition("start", strict_json(request))
        self.check_definition("event", strict_json(event))


if __name__ == "__main__":
    unittest.main()
