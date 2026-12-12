"""
Tests for the workflows API catch-up: canonical definition paths, run fork, delete,
findings and task lookup, Idempotency-Key, Retry-After, ETag polling and the
`id` / `next_cursor` helpers. The session is stubbed, so no network is used.
"""

import unittest
from unittest.mock import MagicMock, patch

from valyu.workflows_client import WorkflowsClient

BASE = "https://api.example.com/v1/workflows"


def _client(ok=True, status=200, body=None, headers=None):
    session = MagicMock()
    response = MagicMock()
    response.ok = ok
    response.status_code = status
    response.json.return_value = body if body is not None else {"ok": True}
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


class CanonicalDefinitionsTests(unittest.TestCase):
    def test_list_page_uses_the_definitions_path_and_pages(self):
        c, s = _client(body={"definitions": [{"id": "wfd_1"}], "next_cursor": "n1"})
        r = c.definitions.list_page(q="brief", scope="org", owner_org="acme", limit=10, cursor="c0")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("GET", f"{BASE}/definitions"))
        self.assertEqual(kw["params"], {"q": "brief", "scope": "org", "owner_org": "acme", "limit": 10, "cursor": "c0"})
        self.assertEqual(r.next_cursor, "n1")
        self.assertEqual(r.data["definitions"][0]["id"], "wfd_1")

    def test_old_list_keeps_its_path_and_params(self):
        c, s = _client(body={"workflows": []})
        c.definitions.list()
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("GET", BASE))
        self.assertEqual(kw["params"], {"kind": "graph"})

    def test_old_methods_keep_their_paths(self):
        c, s = _client()
        c.definitions.get("a")
        self.assertEqual(_last(s)[:2], ("GET", f"{BASE}/a"))
        c.definitions.versions("a")
        self.assertEqual(_last(s)[:2], ("GET", f"{BASE}/a/versions"))
        c.definitions.delete("a")
        self.assertEqual(_last(s)[:2], ("DELETE", f"{BASE}/a"))
        c.definitions.save({"name": "a"})
        self.assertEqual(_last(s)[:2], ("POST", BASE))

    def test_canonical_methods(self):
        c, s = _client()
        d = c.definitions.canonical
        d.get("a", version=2, owner_org="valyu")
        m, url, kw = _last(s)
        self.assertEqual((m, url, kw["params"]), ("GET", f"{BASE}/definitions/a", {"version": 2, "owner_org": "valyu"}))
        d.versions("a", limit=5, cursor="c")
        m, url, kw = _last(s)
        self.assertEqual((m, url, kw["params"]), ("GET", f"{BASE}/definitions/a/versions", {"limit": 5, "cursor": "c"}))
        d.save({"name": "a"}, base_version=1, layout={"S": {"x": 1, "y": 2}})
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{BASE}/definitions"))
        self.assertEqual(kw["json"], {"definition": {"name": "a"}, "base_version": 1, "layout": {"S": {"x": 1, "y": 2}}})
        d.validate({"name": "a"})
        self.assertEqual(_last(s)[:2], ("POST", f"{BASE}/definitions/validate"))
        d.validate_triggers(name="a", version=3)
        m, url, kw = _last(s)
        self.assertEqual((m, url, kw["json"]), ("POST", f"{BASE}/definitions/validate/triggers", {"name": "a", "version": 3}))
        d.set_layout("a", {"S": {"x": 1, "y": 2}}, version=2)
        m, url, kw = _last(s)
        self.assertEqual((m, url, kw["json"]), ("PUT", f"{BASE}/definitions/a/layout", {"layout": {"S": {"x": 1, "y": 2}}, "version": 2}))
        d.share("a", ["acme"], forkable=True)
        m, url, kw = _last(s)
        self.assertEqual((m, url, kw["json"]), ("PUT", f"{BASE}/definitions/a/sharing", {"orgs": ["acme"], "forkable": True}))
        d.delete("a", owner_org="acme")
        m, url, kw = _last(s)
        self.assertEqual((m, url, kw["params"]), ("DELETE", f"{BASE}/definitions/a", {"owner_org": "acme"}))

    def test_fork_from_sends_the_source_in_the_path(self):
        c, s = _client(status=201)
        c.definitions.fork_from("company-brief", owner_org="valyu", version=2, new_name="my-brief")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{BASE}/definitions/company-brief/fork"))
        self.assertEqual(kw["json"], {"owner_org": "valyu", "version": 2, "new_name": "my-brief"})
        c.definitions.fork_from("company-brief")
        self.assertEqual(_last(s)[2]["json"], {})

    def test_versions_page(self):
        c, s = _client(body={"versions": [], "next_cursor": None})
        r = c.definitions.versions_page("a", limit=2)
        self.assertEqual(_last(s)[:2], ("GET", f"{BASE}/definitions/a/versions"))
        self.assertIsNone(r.next_cursor)

    def test_a_bad_name_is_refused_before_any_request(self):
        c, s = _client()
        for call in (c.definitions.canonical.get, c.definitions.canonical.delete, c.definitions.fork_from):
            self.assertFalse(call("a/b").success)
        s.request.assert_not_called()


class RunsTests(unittest.TestCase):
    def test_fork_preview_and_fork(self):
        c, s = _client(body={"plan_digest": "d1", "create_available": True})
        c.runs.fork_preview("wfr_1", inputs={"company": "B"}, force_rerun=["S2"], review="ask")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{BASE}/runs/wfr_1/fork-preview"))
        self.assertEqual(kw["json"], {"inputs": {"company": "B"}, "force_rerun": ["S2"], "review": "ask"})
        self.assertIsNone(kw["headers"])
        c, s = _client(status=202, body={"id": "wfr_2", "run_id": "wfr_2", "forked_from": "wfr_1"})
        r = c.runs.fork(
            "wfr_1", workflow="brief", inputs={"company": "B"}, name="B brief", plan_digest="d1",
            idempotency_key="key-12345678",
        )
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{BASE}/runs/wfr_1/fork"))
        self.assertEqual(
            kw["json"], {"workflow": "brief", "inputs": {"company": "B"}, "name": "B brief", "plan_digest": "d1"}
        )
        self.assertEqual(kw["headers"], {"Idempotency-Key": "key-12345678"})
        self.assertEqual(r.id, "wfr_2")

    def test_delete_findings_task_and_share(self):
        c, s = _client(status=202, body={"id": "wfr_1", "pending": True, "retry_after": 3}, headers={"Retry-After": "3"})
        r = c.runs.delete("wfr_1")
        self.assertEqual(_last(s)[:2], ("DELETE", f"{BASE}/runs/wfr_1"))
        self.assertEqual(r.retry_after, 3.0)
        c.runs.findings("wfr_1", "V1")
        self.assertEqual(_last(s)[:2], ("GET", f"{BASE}/runs/wfr_1/steps/V1/findings"))
        c.runs.find_task("task_9")
        self.assertEqual(_last(s)[:2], ("GET", f"{BASE}/tasks/task_9"))
        c.runs.get_share("wfr_1")
        self.assertEqual(_last(s)[:2], ("GET", f"{BASE}/runs/wfr_1/share"))
        c.runs.set_share("wfr_1", False)
        m, url, kw = _last(s)
        self.assertEqual((m, url, kw["json"]), ("PUT", f"{BASE}/runs/wfr_1/share", {"public": False}))
        for call in (lambda: c.runs.delete("a/b"), lambda: c.runs.find_task("a/b"), lambda: c.runs.findings("r", "a/b")):
            self.assertFalse(call().success)

    def test_retry_idempotency_key(self):
        c, s = _client(headers={"Idempotent-Replayed": "true"})
        r = c.runs.retry("wfr_1", steps=["S1"], idempotency_key="key-12345678")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{BASE}/runs/wfr_1/retry"))
        self.assertEqual(kw["json"], {"steps": ["S1"]})
        self.assertEqual(kw["headers"], {"Idempotency-Key": "key-12345678"})
        self.assertTrue(r.idempotent_replayed)
        c.runs.retry("wfr_1")
        self.assertIsNone(_last(s)[2]["headers"])

    def test_start_and_schedule_create_idempotency_key(self):
        c, s = _client(status=202)
        c.runs.start("brief", idempotency_key="key-12345678")
        self.assertEqual(_last(s)[2]["headers"], {"Idempotency-Key": "key-12345678"})
        c.schedules.create("brief", {"kind": "manual"}, idempotency_key="key-87654321")
        self.assertEqual(_last(s)[2]["headers"], {"Idempotency-Key": "key-87654321"})
        c.schedules.create("brief", {"kind": "manual"})
        self.assertIsNone(_last(s)[2]["headers"])

    def test_list_terminal_filter(self):
        c, s = _client(body={"runs": [], "next_cursor": None})
        c.runs.list(terminal=True, limit=3)
        self.assertEqual(_last(s)[2]["params"], {"terminal": "true", "limit": 3})
        c.runs.list()
        self.assertIsNone(_last(s)[2]["params"])


class HeaderTests(unittest.TestCase):
    def test_retry_after_on_a_429(self):
        c, s = _client(ok=False, status=429, body={"error": "slow down", "code": "rate_limited"}, headers={"retry-after": "7"})
        r = c.runs.start("brief")
        self.assertFalse(r.success)
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.retry_after, 7.0)

    def test_headers_without_the_fields_leave_them_none(self):
        c, s = _client()
        r = c.runs.get("wfr_1")
        self.assertIsNone(r.retry_after)
        self.assertIsNone(r.etag)
        self.assertIsNone(r.idempotent_replayed)

    def test_run_read_has_etag_and_retry_after(self):
        c, s = _client(body={"id": "wfr_1", "status": "running"}, headers={"ETag": '"v1"', "Retry-After": "5"})
        r = c.runs.get("wfr_1")
        self.assertEqual((r.etag, r.retry_after), ('"v1"', 5.0))
        self.assertIsNone(_last(s)[2]["headers"])

    def test_if_none_match_and_304(self):
        c, s = _client(status=304, body=None)
        s.request.return_value.json.side_effect = ValueError("no body")
        r = c.runs.get("wfr_1", if_none_match='"v1"')
        self.assertEqual(_last(s)[2]["headers"], {"If-None-Match": '"v1"'})
        self.assertTrue(r.success)
        self.assertTrue(r.not_modified)
        self.assertIsNone(r.data)


class WaitTests(unittest.TestCase):
    def _responses(self, s, items):
        out = []
        for status, body, headers in items:
            r = MagicMock()
            r.ok = status < 400
            r.status_code = status
            if body is None:
                r.json.side_effect = ValueError("no body")
            else:
                r.json.return_value = body
            r.headers = headers
            out.append(r)
        s.request.side_effect = out

    def test_wait_sends_the_etag_and_keeps_the_last_read_on_a_304(self):
        c, s = _client()
        self._responses(
            s,
            [
                (200, {"id": "r", "status": "running"}, {"ETag": '"a"', "Retry-After": "0"}),
                (304, None, {"ETag": '"a"'}),
                (200, {"id": "r", "status": "completed"}, {"ETag": '"b"'}),
            ],
        )
        with patch("valyu.workflows_graph_client.time.sleep") as sleep:
            r = c.runs.wait("r", interval=0.01)
        self.assertEqual(r.data["status"], "completed")
        calls = s.request.call_args_list
        self.assertIsNone(calls[0].kwargs["headers"])
        self.assertEqual(calls[1].kwargs["headers"], {"If-None-Match": '"a"'})
        self.assertEqual(calls[2].kwargs["headers"], {"If-None-Match": '"a"'})
        self.assertEqual(sleep.call_count, 2)

    def test_wait_honours_a_longer_retry_after(self):
        c, s = _client()
        self._responses(
            s,
            [
                (200, {"id": "r", "status": "running"}, {"Retry-After": "9"}),
                (200, {"id": "r", "status": "failed"}, {}),
            ],
        )
        with patch("valyu.workflows_graph_client.time.sleep") as sleep:
            c.runs.wait("r", interval=2, timeout=100)
        sleep.assert_called_once_with(9.0)

    def test_wait_stops_on_an_error(self):
        c, s = _client()
        self._responses(s, [(404, {"error": "no", "code": "workflow_run.not_found"}, {})])
        r = c.runs.wait("r")
        self.assertFalse(r.success)


class ResponseHelperTests(unittest.TestCase):
    def test_id_and_next_cursor(self):
        c, s = _client(body={"id": "wfr_1", "next_cursor": None})
        r = c.runs.get("wfr_1")
        self.assertEqual(r.id, "wfr_1")
        self.assertIsNone(r.next_cursor)
        c, s = _client(body={"task_id": "t", "run_id": "wfr_1"})
        self.assertIsNone(c.runs.find_task("t").id)


if __name__ == "__main__":
    unittest.main()
