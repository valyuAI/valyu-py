"""
Tests for the graph workflows API (definitions and runs): paths, methods,
bodies and error shape. The session is stubbed, so no network is used.
"""

import unittest
import warnings
from unittest.mock import MagicMock

from valyu.workflows_client import WorkflowsClient


def _client(ok=True, status=200, body=None, headers=None):
    session = MagicMock()
    response = MagicMock()
    response.ok = ok
    response.status_code = status
    response.json.return_value = body if body is not None else {"ok": True}
    response.headers = headers or {}
    session.request.return_value = response
    session.get.return_value = response
    parent = MagicMock()
    parent.base_url = "https://api.example.com/v1"
    parent.headers = {}
    parent._session = session
    return WorkflowsClient(parent), session


def _last(session):
    args, kwargs = session.request.call_args
    return args[0], args[1], kwargs


class DefinitionsTests(unittest.TestCase):
    def test_list_defaults_to_graph_and_can_be_overridden(self):
        c, s = _client(body={"workflows": []})
        c.definitions.list()
        self.assertEqual(_last(s)[2]["params"], {"kind": "graph"})
        c.definitions.list(kind="template", limit=5)
        self.assertEqual(_last(s)[2]["params"], {"kind": "template", "limit": 5})

    def test_list_sends_filters(self):
        c, s = _client(body={"workflows": []})
        r = c.definitions.list(kind="graph", q="deal", limit=5)
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("GET", "https://api.example.com/v1/workflows"))
        self.assertEqual(kw["params"], {"kind": "graph", "q": "deal", "limit": 5})
        self.assertTrue(r.success)
        self.assertEqual(r.data, {"workflows": []})

    def test_get_owner_org_and_version(self):
        c, s = _client()
        c.definitions.get("deal-screen", version=2, owner_org="valyu")
        m, url, kw = _last(s)
        self.assertEqual(url, "https://api.example.com/v1/workflows/deal-screen")
        self.assertEqual(kw["params"], {"version": 2, "owner_org": "valyu"})

    def test_validate_body(self):
        c, s = _client()
        c.definitions.validate({"name": "a", "steps": {}})
        m, url, kw = _last(s)
        self.assertEqual((m, url.rsplit("/", 1)[1]), ("POST", "validate"))
        self.assertEqual(kw["json"], {"definition": {"name": "a", "steps": {}}})

    def test_save_drops_unset(self):
        c, s = _client()
        c.definitions.save({"name": "a"}, base_version=3, layout={"R1": {"x": 1, "y": 2}})
        _, _, kw = _last(s)
        self.assertEqual(kw["json"], {"definition": {"name": "a"}, "base_version": 3, "layout": {"R1": {"x": 1, "y": 2}}})
        c.definitions.save({"name": "a"})
        self.assertEqual(_last(s)[2]["json"], {"definition": {"name": "a"}})

    def test_fork_body(self):
        c, s = _client()
        c.definitions.fork("valyu", "consumer-health-diligence", 2, new_name="mine")
        self.assertEqual(
            _last(s)[2]["json"],
            {"forked_from": {"owner_org": "valyu", "name": "consumer-health-diligence", "version": 2}, "name": "mine"},
        )

    def test_share_and_delete_and_programs_and_layout(self):
        c, s = _client()
        c.definitions.share("a", ["org-b"], forkable=True)
        m, url, kw = _last(s)
        self.assertEqual((m, url.endswith("/workflows/a/sharing")), ("PUT", True))
        self.assertEqual(kw["json"], {"orgs": ["org-b"], "forkable": True})
        c.definitions.delete("a")
        self.assertEqual(_last(s)[0], "DELETE")
        c.definitions.programs()
        self.assertTrue(_last(s)[1].endswith("/workflows/programs"))
        c.definitions.set_layout("a", {"R1": {"x": 0, "y": 0}}, version=2)
        self.assertEqual((_last(s)[0], _last(s)[2]["json"]["version"]), ("PUT", 2))
        c.definitions.versions("a")
        self.assertTrue(_last(s)[1].endswith("/workflows/a/versions"))

    def test_bad_name_is_refused_before_a_request(self):
        c, s = _client()
        r = c.definitions.get("../runs")
        self.assertFalse(r.success)
        s.request.assert_not_called()

    def test_error_shape(self):
        body = {
            "error": "Version conflict",
            "code": "workflow_definition.version_conflict",
            "fields": [{"field": "base_version", "message": "old"}],
            "details": {"latest_version": 4},
        }
        c, s = _client(ok=False, status=409, body=body)
        r = c.definitions.save({"name": "a"}, base_version=1)
        self.assertFalse(r.success)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.code, "workflow_definition.version_conflict")
        self.assertEqual(r.details, {"latest_version": 4})
        self.assertEqual(r.fields[0]["field"], "base_version")


class RunsTests(unittest.TestCase):
    def test_start_body_and_idempotency_header(self):
        c, s = _client(status=202, body={"run_id": "wfr_1"})
        r = c.runs.start(
            "deal-screen",
            inputs={"brand": "Acme"},
            tier="heavy",
            allow_ultrasearch=True,
            mcp_credentials={"crm": {"type": "bearer", "token": "t"}},
            idempotency_key="key-12345678",
        )
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", "https://api.example.com/v1/workflows/runs"))
        self.assertEqual(
            kw["json"],
            {
                "workflow": "deal-screen",
                "inputs": {"brand": "Acme"},
                "tier": "heavy",
                "allow_ultrasearch": True,
                "mcp_credentials": {"crm": {"type": "bearer", "token": "t"}},
            },
        )
        self.assertEqual(kw["headers"], {"Idempotency-Key": "key-12345678"})
        self.assertEqual(r.data["run_id"], "wfr_1")

    def test_estimate_path(self):
        c, s = _client()
        c.runs.estimate("w", owner_org="valyu", modules={"pricing": True})
        m, url, kw = _last(s)
        self.assertTrue(url.endswith("/workflows/runs/estimate"))
        self.assertEqual(kw["json"], {"workflow": "w", "owner_org": "valyu", "modules": {"pricing": True}})

    def test_run_routes(self):
        c, s = _client()
        base = "https://api.example.com/v1/workflows/runs"
        cases = [
            (lambda: c.runs.get("r1"), "GET", f"{base}/r1", None),
            (lambda: c.runs.cancel("r1"), "POST", f"{base}/r1/cancel", None),
            (lambda: c.runs.retry("r1", items={"R2": ["Acme"]}), "POST", f"{base}/r1/retry", {"items": {"R2": ["Acme"]}}),
            (lambda: c.runs.step_data("r1", "R1", item="Acme"), "GET", f"{base}/r1/steps/R1/data", None),
            (lambda: c.runs.step_report("r1", "R1", version=2), "GET", f"{base}/r1/steps/R1/report", None),
            (lambda: c.runs.step_items("r1", "R2", limit=10), "GET", f"{base}/r1/steps/R2/items", None),
            (lambda: c.runs.checkpoint("r1", "C"), "GET", f"{base}/r1/checkpoints/C", None),
        ]
        for call, method, url, body in cases:
            call()
            m, u, kw = _last(s)
            self.assertEqual((m, u), (method, url))
            self.assertEqual(kw["json"], body)

    def test_approve_checkpoint_body(self):
        c, s = _client()
        c.runs.approve_checkpoint(
            "r1", "C", revision=0,
            data=[{"base": "R1.output_data", "version_ref": "t@1", "rows": []}], note="ok",
        )
        m, u, kw = _last(s)
        self.assertEqual((m, u.endswith("/runs/r1/checkpoints/C/confirm")), ("POST", True))
        self.assertEqual(kw["json"], {"revision": 0, "data": [{"base": "R1.output_data", "version_ref": "t@1", "rows": []}], "note": "ok"})

    def test_list_params(self):
        c, s = _client()
        c.runs.list(status="completed", limit=10)
        self.assertEqual(_last(s)[2]["params"], {"status": "completed", "limit": 10})

    def test_download_output(self):
        c, s = _client()
        resp = s.get.return_value
        resp.content = b"abc"
        resp.headers = {"content-type": "text/csv", "content-disposition": 'attachment; filename="rows.csv"', "x-content-sha256": "h"}
        r = c.runs.download_output("r1", "D")
        self.assertTrue(r.success)
        self.assertEqual((r.content, r.filename, r.sha256), (b"abc", "rows.csv", "h"))
        self.assertTrue(s.get.call_args[0][0].endswith("/runs/r1/outputs/D"))

    def test_sign_upload(self):
        c, s = _client(status=201, body={"upload_id": "fup_1"})
        c.sign_upload("a.pdf", "application/pdf", 10)
        m, u, kw = _last(s)
        self.assertTrue(u.endswith("/workflows/uploads"))
        self.assertEqual(kw["json"], {"filename": "a.pdf", "media_type": "application/pdf", "size": 10})


class DeprecationTests(unittest.TestCase):
    def test_old_template_methods_warn_and_still_work(self):
        c, s = _client(body={"workflows": [], "total": 0, "verticals": []})
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            c.list()
        self.assertTrue(any(issubclass(x.category, DeprecationWarning) and "definitions.list" in str(x.message) for x in w))
        s.get.assert_called_once()


if __name__ == "__main__":
    unittest.main()
