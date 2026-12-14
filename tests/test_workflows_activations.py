"""
Tests for the workflow monitor trigger methods (`workflows.activations`): paths,
methods, bodies and error shape. The session is stubbed, so no network is used.
"""

import unittest
from unittest.mock import MagicMock

import valyu
from valyu.workflows_client import WorkflowsClient

BASE = "https://api.example.com/v1/workflows/activations"


def _client(ok=True, status=200, body=None, headers=None):
    session = MagicMock()
    response = MagicMock()
    response.ok = ok
    response.status_code = status
    response.json.return_value = body if body is not None else {"id": "wfa_1"}
    response.headers = headers or {}
    session.request.return_value = response
    parent = MagicMock()
    parent.base_url = "https://api.example.com/v1"
    parent.headers = {}
    parent._session = session
    return WorkflowsClient(parent), session


def _last(session):
    args, kwargs = session.request.call_args
    return args[0], args[1], kwargs


class ActivationsTests(unittest.TestCase):
    def test_create_sends_the_workflow_in_the_body_and_only_the_fields_that_are_set(self):
        c, s = _client(status=201)
        r = c.activations.create("paper-watch", version=3, daily_cap=20, run_name="Paper {title} {date}")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", BASE))
        self.assertEqual(
            kw["json"],
            {"workflow": "paper-watch", "version": 3, "daily_cap": 20, "run_name": "Paper {title} {date}"},
        )
        self.assertIsNone(kw["headers"])
        self.assertTrue(r.success)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.id, "wfa_1")

    def test_create_can_save_off_and_takes_owner_org(self):
        c, s = _client()
        c.activations.create("paper-watch", enabled=False, owner_org="acme")
        self.assertEqual(_last(s)[2]["json"], {"workflow": "paper-watch", "enabled": False, "owner_org": "acme"})

    def test_create_idempotency_key_and_replay_header(self):
        c, s = _client(status=200, headers={"Idempotent-Replayed": "true"})
        r = c.activations.create("paper-watch", idempotency_key="key-12345678")
        self.assertEqual(_last(s)[2]["headers"], {"Idempotency-Key": "key-12345678"})
        self.assertTrue(r.idempotent_replayed)

    def test_calls_by_id_use_the_activations_paths(self):
        c, s = _client()
        c.activations.get("wfa_1")
        self.assertEqual(_last(s)[:2], ("GET", f"{BASE}/wfa_1"))
        for name, tail in (("on", "/on"), ("off", "/off"), ("pause", "/pause"), ("resume", "/resume")):
            getattr(c.activations, name)("wfa_1")
            self.assertEqual(_last(s)[:2], ("POST", f"{BASE}/wfa_1{tail}"))
        c.activations.delete("wfa_1")
        self.assertEqual(_last(s)[:2], ("DELETE", f"{BASE}/wfa_1"))

    def test_update_clears_the_cap_with_none_and_leaves_unset_fields_out(self):
        c, s = _client()
        c.activations.update("wfa_1", daily_cap=None)
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("PATCH", f"{BASE}/wfa_1"))
        self.assertEqual(kw["json"], {"daily_cap": None})
        c.activations.update("wfa_1", version=4, webhook_url=None)
        self.assertEqual(_last(s)[2]["json"], {"version": 4, "webhook_url": None})
        c.activations.update("wfa_1", daily_cap=5)
        self.assertEqual(_last(s)[2]["json"], {"daily_cap": 5})

    def test_diff_events_and_list_params(self):
        c, s = _client()
        c.activations.diff("wfa_1", 4)
        m, url, kw = _last(s)
        self.assertEqual(url, f"{BASE}/wfa_1/diff")
        self.assertEqual(kw["params"], {"version": 4})
        c.activations.events("wfa_1", status="capped", limit=10, cursor="c1")
        m, url, kw = _last(s)
        self.assertEqual(url, f"{BASE}/wfa_1/events")
        self.assertEqual(kw["params"], {"status": "capped", "limit": 10, "cursor": "c1"})
        c.activations.list(workflow="paper-watch", status="paused", limit=5, cursor="abc")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("GET", BASE))
        self.assertEqual(kw["params"], {"workflow": "paper-watch", "status": "paused", "limit": 5, "cursor": "abc"})

    def test_list_exposes_next_cursor(self):
        c, s = _client(body={"activations": [], "next_cursor": "n1", "monitors_used": 1, "monitors_limit": 5})
        self.assertEqual(c.activations.list().next_cursor, "n1")
        c, s = _client(body={"activations": [], "next_cursor": None})
        self.assertIsNone(c.activations.list().next_cursor)

    def test_test_run_needs_confirm_keyword_and_sends_it(self):
        c, s = _client(body={"run_id": "wfr_1"})
        with self.assertRaises(TypeError):
            c.activations.test("wfa_1", {"company": "Acme"})  # type: ignore[call-arg]
        c.activations.test("wfa_1", {"company": "Acme"}, confirm=True)
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{BASE}/wfa_1/test"))
        self.assertEqual(kw["json"], {"sample": {"company": "Acme"}, "confirm": True})
        self.assertIsNone(kw["headers"])
        c.activations.test("wfa_1", {"company": "Acme"}, confirm=True, idempotency_key="key-12345678", block="new_paper")
        self.assertEqual(_last(s)[2]["headers"], {"Idempotency-Key": "key-12345678"})
        self.assertEqual(
            _last(s)[2]["json"], {"sample": {"company": "Acme"}, "confirm": True, "block": "new_paper"}
        )

    def test_test_repeat_answers_200_without_a_replay_header(self):
        c, s = _client(status=200, body={"run_id": "wfr_1", "activation": {"id": "wfa_1"}})
        r = c.activations.test("wfa_1", {}, confirm=True, idempotency_key="key-12345678")
        self.assertTrue(r.success)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.idempotent_replayed)
        self.assertEqual(r.data["run_id"], "wfr_1")

    def test_preview_triggers_uses_the_definitions_path(self):
        c, s = _client(body={"ok": True})
        c.activations.preview_triggers(name="paper-watch", version=2)
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", "https://api.example.com/v1/workflows/definitions/validate/triggers"))
        self.assertEqual(kw["json"], {"name": "paper-watch", "version": 2})

    def test_error_shape_keeps_code_and_fields(self):
        body = {
            "error": "Invalid request: tier",
            "code": "workflow_activation.invalid",
            "fields": [{"field": "foo", "message": "is not a field of this request"}],
        }
        c, s = _client(ok=False, status=400, body=body)
        r = c.activations.create("paper-watch")
        self.assertFalse(r.success)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.code, "workflow_activation.invalid")
        self.assertEqual(r.fields[0]["field"], "foo")

    def test_a_bad_id_is_refused_before_any_request(self):
        c, s = _client()
        r = c.activations.get("a/b")
        self.assertFalse(r.success)
        s.request.assert_not_called()

    def test_types_are_exported(self):
        for n in ("WorkflowTriggerBlock", "WorkflowActivation", "WorkflowActivationEvent"):
            self.assertTrue(hasattr(valyu, n))


if __name__ == "__main__":
    unittest.main()
