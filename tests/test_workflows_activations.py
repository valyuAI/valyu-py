"""
Tests for the workflow monitor trigger methods (`workflows.activations`): paths,
methods, bodies and error shape. The session is stubbed, so no network is used.
"""

import unittest
from unittest.mock import MagicMock

import valyu
from valyu.workflows_client import WorkflowsClient

BASE = "https://api.example.com/v1/workflows"


def _client(ok=True, status=200, body=None):
    session = MagicMock()
    response = MagicMock()
    response.ok = ok
    response.status_code = status
    response.json.return_value = body if body is not None else {"id": "wfa_1"}
    response.headers = {}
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
    def test_create_sends_only_the_fields_that_are_set(self):
        c, s = _client(status=201)
        r = c.activations.create("paper-watch", version=3, daily_cap=20, run_name="Paper {title} {date}")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{BASE}/paper-watch/activation"))
        self.assertEqual(kw["json"], {"version": 3, "daily_cap": 20, "run_name": "Paper {title} {date}"})
        self.assertTrue(r.success)
        self.assertEqual(r.status_code, 201)

    def test_create_can_save_off(self):
        c, s = _client()
        c.activations.create("paper-watch", enabled=False)
        self.assertEqual(_last(s)[2]["json"], {"enabled": False})

    def test_get_delete_on_off(self):
        c, s = _client()
        c.activations.get("paper-watch")
        self.assertEqual(_last(s)[:2], ("GET", f"{BASE}/paper-watch/activation"))
        c.activations.on("paper-watch")
        self.assertEqual(_last(s)[:2], ("POST", f"{BASE}/paper-watch/activation/on"))
        c.activations.off("paper-watch")
        self.assertEqual(_last(s)[:2], ("POST", f"{BASE}/paper-watch/activation/off"))
        c.activations.delete("paper-watch")
        self.assertEqual(_last(s)[:2], ("DELETE", f"{BASE}/paper-watch/activation"))

    def test_update_clears_the_cap_with_none_and_leaves_unset_fields_out(self):
        c, s = _client()
        c.activations.update("paper-watch", daily_cap=None)
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("PATCH", f"{BASE}/paper-watch/activation"))
        self.assertEqual(kw["json"], {"daily_cap": None})
        c.activations.update("paper-watch", version=4, webhook_url=None)
        self.assertEqual(_last(s)[2]["json"], {"version": 4, "webhook_url": None})
        c.activations.update("paper-watch", daily_cap=5)
        self.assertEqual(_last(s)[2]["json"], {"daily_cap": 5})

    def test_diff_events_and_list_params(self):
        c, s = _client()
        c.activations.diff("paper-watch", 4)
        m, url, kw = _last(s)
        self.assertEqual(url, f"{BASE}/paper-watch/activation/diff")
        self.assertEqual(kw["params"], {"version": 4})
        c.activations.events("paper-watch", status="capped", limit=10)
        m, url, kw = _last(s)
        self.assertEqual(url, f"{BASE}/paper-watch/activation/events")
        self.assertEqual(kw["params"], {"status": "capped", "limit": 10})
        c.activations.list(limit=5, cursor="abc")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("GET", f"{BASE}/activations"))
        self.assertEqual(kw["params"], {"limit": 5, "cursor": "abc"})

    def test_owner_org_goes_in_the_query(self):
        c, s = _client()
        c.activations.get("paper-watch", owner_org="acme")
        self.assertEqual(_last(s)[2]["params"], {"owner_org": "acme"})

    def test_test_run_needs_confirm_keyword_and_sends_it(self):
        c, s = _client(status=202, body={"run_id": "wfr_1"})
        with self.assertRaises(TypeError):
            c.activations.test("paper-watch", {"company": "Acme"})  # type: ignore[call-arg]
        c.activations.test(
            "paper-watch", {"company": "Acme"}, confirm=True, block="new_paper", idempotency_key="test-key-1"
        )
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{BASE}/paper-watch/activation/test"))
        self.assertEqual(kw["json"], {"sample": {"company": "Acme"}, "confirm": True, "block": "new_paper"})
        self.assertEqual(kw["headers"], {"Idempotency-Key": "test-key-1"})

    def test_preview_triggers(self):
        c, s = _client(body={"ok": True})
        c.activations.preview_triggers(name="paper-watch", version=2)
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{BASE}/validate/triggers"))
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

    def test_a_bad_name_is_refused_before_any_request(self):
        c, s = _client()
        r = c.activations.get("a/b")
        self.assertFalse(r.success)
        s.request.assert_not_called()

    def test_types_are_exported(self):
        for n in ("WorkflowTriggerBlock", "WorkflowActivation", "WorkflowActivationEvent"):
            self.assertTrue(hasattr(valyu, n))


if __name__ == "__main__":
    unittest.main()
