"""
Tests for the graph workflows API (definitions and runs): paths, methods,
bodies and error shape. The session is stubbed, so no network is used.
"""

import unittest
import unittest.mock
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

    def test_save_passes_client_data_through(self):
        c, s = _client()
        d = {"name": "a", "client_data": {"ui": {"color": "blue"}}}
        c.definitions.save(d)
        self.assertEqual(_last(s)[2]["json"], {"definition": d})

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


    def test_invalid_definition_error_names_code_step_and_path(self):
        issue = {
            "severity": "error",
            "code": "ref_old_form",
            "step": "F1",
            "path": ["steps", "F1", "inputs", "0"],
            "message": 'use "C1.R1.report"',
        }
        body = {
            "error": "The workflow definition does not compile; see `errors`",
            "code": "workflow_definition.invalid",
            "details": {"errors": [issue], "warnings": []},
        }
        c, _ = _client(ok=False, status=422, body=body)
        r = c.definitions.save({"name": "a"})
        self.assertEqual(r.code, "workflow_definition.invalid")
        self.assertEqual(r.details["errors"][0], issue)
        self.assertIn("[workflow_definition.invalid]", r.error)
        self.assertIn("ref_old_form (step F1, path steps.F1.inputs.0)", r.error)
        self.assertIn('use "C1.R1.report"', r.error)

    def test_error_text_lists_fields_and_version_conflict(self):
        body = {
            "error": "bad",
            "code": "request.invalid",
            "fields": [{"field": "tier", "message": "must be fast, standard or heavy"}],
            "details": {"latest_version": 4},
        }
        c, _ = _client(ok=False, status=400, body=body)
        r = c.runs.start("w")
        self.assertIn("field tier: must be fast, standard or heavy", r.error)
        self.assertIn("latest_version 4", r.error)

    def test_error_text_is_capped(self):
        issues = [{"code": f"c{i}", "message": "m"} for i in range(25)]
        c, _ = _client(ok=False, status=422, body={"error": "x", "code": "y", "details": {"errors": issues}})
        r = c.definitions.save({"name": "a"})
        self.assertIn("and 15 more (see `details`)", r.error)
        self.assertEqual(len(r.details["errors"]), 25)


class RunsTests(unittest.TestCase):
    def test_wait_stops_at_checkpoint_and_at_the_end(self):
        c, s = _client()
        s.request.return_value.json.side_effect = [
            {"status": "running"},
            {"status": "awaiting_input", "pending_checkpoints": [{"id": "C1", "revision": 0}]},
        ]
        with unittest.mock.patch("valyu.workflows_graph_client.time.sleep") as sleep:
            r = c.runs.wait("r1", interval=0.01)
        self.assertEqual(r.data["status"], "awaiting_input")
        sleep.assert_called_once()
        s.request.return_value.json.side_effect = [{"status": "awaiting_input"}, {"status": "completed"}]
        r = c.runs.wait("r1", stop_at_checkpoint=False, interval=0.01)
        self.assertEqual(r.data["status"], "completed")

    def test_wait_returns_a_failed_call_and_honours_the_timeout(self):
        c, _ = _client(ok=False, status=404, body={"error": "no", "code": "workflow_run.not_found"})
        self.assertFalse(c.runs.wait("r1").success)
        c, s = _client(body={"status": "running"})
        r = c.runs.wait("r1", timeout=0.0, interval=1.0)
        self.assertEqual(r.data["status"], "running")
        self.assertEqual(s.request.call_count, 1)

    def test_get_checkpoint(self):
        c, s = _client()
        c.runs.get_checkpoint("r1", "C1")
        self.assertTrue(_last(s)[1].endswith("/runs/r1/checkpoints/C1"))

    def test_start_body_and_idempotency_header(self):
        c, s = _client(status=202, body={"run_id": "wfr_1"})
        r = c.runs.start(
            "deal-screen",
            inputs={"brand": "Acme"},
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
                "allow_ultrasearch": True,
                "mcp_credentials": {"crm": {"type": "bearer", "token": "t"}},
            },
        )
        self.assertEqual(kw["headers"], {"Idempotency-Key": "key-12345678"})
        self.assertEqual(r.data["run_id"], "wfr_1")

    def test_run_tier_is_deprecated_warned_and_not_sent(self):
        import warnings
        c, s = _client()
        for call in (c.runs.start, c.runs.estimate):
            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always")
                call("w", tier="fast")
            self.assertEqual(len(w), 1)
            self.assertTrue(issubclass(w[0].category, DeprecationWarning))
            self.assertIn("set on each verify step", str(w[0].message))
            self.assertNotIn("tier", _last(s)[2]["json"])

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
            (lambda: c.runs.get_checkpoint("r1", "C"), "GET", f"{base}/r1/checkpoints/C", None),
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


class AuditFixTests(unittest.TestCase):
    def test_approve_checkpoint_sends_items(self):
        c, s = _client()
        items = {"approve_all": True, "decisions": [{"step": "R", "key": "a", "decision": "drop"}]}
        c.runs.approve_checkpoint("r1", "C1", revision=2, items=items, note="n")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", "https://api.example.com/v1/workflows/runs/r1/checkpoints/C1/confirm"))
        self.assertEqual(kw["json"], {"revision": 2, "items": items, "note": "n"})
        c.runs.approve_checkpoint("r1", "C1", revision=0)
        self.assertEqual(_last(s)[2]["json"], {"revision": 0})

    def test_set_layout_sends_dismissed(self):
        c, s = _client()
        c.definitions.set_layout("w", {"A": {"x": 1, "y": 2}}, dismissed={"A:verify_suggested": "sha256:x"})
        self.assertEqual(_last(s)[2]["json"], {"layout": {"A": {"x": 1, "y": 2}}, "dismissed": {"A:verify_suggested": "sha256:x"}})
        c.definitions.set_layout("w", {}, dismissed={})
        self.assertEqual(_last(s)[2]["json"], {"layout": {}, "dismissed": {}})
        c.definitions.set_layout("w", {})
        self.assertNotIn("dismissed", _last(s)[2]["json"])

    def test_new_types_are_exported(self):
        import valyu
        for n in ("WorkflowPreviousRun", "WorkflowInputDef", "WorkflowListItem", "WorkflowSuggestion", "WorkflowRunTrigger", "WorkflowRunWebhookPayload", "WorkflowSchedule"):
            self.assertTrue(hasattr(valyu, n), n)

    def test_deepresearch_list_can_exclude_workflow_tasks(self):
        from valyu.deepresearch_client import DeepResearchClient
        parent = MagicMock()
        parent.base_url = "https://api.example.com/v1"
        parent.headers = {}
        resp = MagicMock(); resp.ok = True; resp.json.return_value = {"success": True, "data": []}
        parent._session.get.return_value = resp
        dr = DeepResearchClient(parent)
        dr.list(limit=5, exclude_workflow_tasks=True)
        self.assertEqual(parent._session.get.call_args.kwargs["params"], {"limit": 5, "exclude_workflow_tasks": "true"})
        dr.list()
        self.assertEqual(parent._session.get.call_args.kwargs["params"], {})


class SchedulesTests(unittest.TestCase):
    BASE = "https://api.example.com/v1/workflows/schedules"
    TRIGGER = {"kind": "schedule", "cadence": {"every": "day", "at": "09:00"}, "timezone": "Europe/London"}

    def test_create_body_and_path(self):
        c, s = _client(status=201, body={"id": "wfs_1", "next_fires": []})
        r = c.schedules.create(
            "deal-screen", self.TRIGGER, inputs={"brand": "Acme"}, version=2, name="Daily",
            modules={"pricing": True}, run_name="Acme {date}", allow_ultrasearch=True,
            missed_policy="run_once", enabled=False,
        )
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", self.BASE))
        self.assertEqual(
            kw["json"],
            {
                "workflow": "deal-screen", "version": 2, "name": "Daily", "inputs": {"brand": "Acme"},
                "trigger": self.TRIGGER, "enabled": False, "modules": {"pricing": True},
                "run_name": "Acme {date}", "allow_ultrasearch": True, "missed_policy": "run_once",
            },
        )
        self.assertNotIn("tier", kw["json"])
        self.assertNotIn("webhook_url", kw["json"])
        self.assertEqual(r.data["id"], "wfs_1")

    def test_list_get_update_delete(self):
        c, s = _client()
        c.schedules.list(status="active", workflow="w", limit=5, cursor="c1")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("GET", self.BASE))
        self.assertEqual(kw["params"], {"status": "active", "workflow": "w", "limit": 5, "cursor": "c1"})
        c.schedules.get("wfs_1")
        self.assertEqual(_last(s)[:2], ("GET", f"{self.BASE}/wfs_1"))
        c.schedules.update("wfs_1", version=3, trigger=self.TRIGGER, allow_publish=True)
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("PATCH", f"{self.BASE}/wfs_1"))
        self.assertEqual(kw["json"], {"version": 3, "trigger": self.TRIGGER, "allow_publish": True})
        c.schedules.delete("wfs_1")
        self.assertEqual(_last(s)[:2], ("DELETE", f"{self.BASE}/wfs_1"))

    def test_webhook_url_on_create_and_update(self):
        c, s = _client(status=201, body={"id": "wfs_1", "webhook_secret": "whsec_x"})
        r = c.schedules.create("w", self.TRIGGER, webhook_url="https://example.com/hook")
        self.assertEqual(_last(s)[2]["json"]["webhook_url"], "https://example.com/hook")
        self.assertEqual(r.data["webhook_secret"], "whsec_x")
        c.schedules.create("w", self.TRIGGER)
        self.assertNotIn("webhook_url", _last(s)[2]["json"])
        c.schedules.update("wfs_1", webhook_url="https://example.com/new")
        self.assertEqual(_last(s)[2]["json"], {"webhook_url": "https://example.com/new"})
        c.schedules.update("wfs_1", webhook_url=None)
        self.assertEqual(_last(s)[2]["json"], {"webhook_url": None})
        c.schedules.update("wfs_1", name="n")
        self.assertEqual(_last(s)[2]["json"], {"name": "n"})

    def test_webhook_url_refusal_maps_to_fields(self):
        body = {"error": "x", "code": "workflow_schedule.invalid", "fields": [{"field": "webhook_url", "message": "must be at most 2000 characters"}]}
        c, _ = _client(ok=False, status=400, body=body)
        r = c.schedules.create("w", self.TRIGGER, webhook_url="https://example.com/" + "a" * 2000)
        self.assertEqual(r.code, "workflow_schedule.invalid")
        self.assertIn("field webhook_url: must be at most 2000 characters", r.error)

    def test_pause_resume_run_now_and_preview(self):
        c, s = _client()
        c.schedules.pause("wfs_1")
        self.assertEqual(_last(s)[:2], ("POST", f"{self.BASE}/wfs_1/pause"))
        c.schedules.resume("wfs_1")
        self.assertEqual(_last(s)[:2], ("POST", f"{self.BASE}/wfs_1/resume"))
        c.schedules.run_now("wfs_1", idempotency_key="key-12345678")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{self.BASE}/wfs_1/run-now"))
        self.assertEqual(kw["headers"], {"Idempotency-Key": "key-12345678"})
        c.schedules.run_now("wfs_1")
        self.assertIsNone(_last(s)[2]["headers"])
        c.schedules.preview(cadence={"cron": "0 9 * * 1-5"}, timezone="UTC")
        m, url, kw = _last(s)
        self.assertEqual((m, url), ("POST", f"{self.BASE}/preview"))
        self.assertEqual(kw["json"], {"cadence": {"cron": "0 9 * * 1-5"}, "timezone": "UTC"})

    def test_a_bad_id_is_refused_without_a_request(self):
        c, s = _client()
        for call in (c.schedules.get, c.schedules.pause, c.schedules.delete):
            r = call("a/b")
            self.assertFalse(r.success)
            self.assertIn("invalid path segment", r.error)
        s.request.assert_not_called()

    def test_errors_map_to_code_and_fields(self):
        body = {
            "error": "Invalid request: allow_ultrasearch", "code": "workflow_schedule.invalid",
            "fields": [{"field": "allow_ultrasearch", "message": "needs consent"}],
        }
        c, _ = _client(ok=False, status=400, body=body)
        r = c.schedules.create("w", self.TRIGGER)
        self.assertEqual(r.code, "workflow_schedule.invalid")
        self.assertEqual(r.status_code, 400)
        self.assertIn("field allow_ultrasearch: needs consent", r.error)
        c, _ = _client(ok=False, status=409, body={"error": "x", "code": "workflow_schedule.monitor_conflict"})
        self.assertEqual(c.schedules.create("w", self.TRIGGER).code, "workflow_schedule.monitor_conflict")
        c, _ = _client(ok=False, status=429, body={"error": "x", "code": "workflow_schedule.limit_reached", "details": {"limit": 20}})
        r = c.schedules.create("w", self.TRIGGER)
        self.assertEqual((r.code, r.details), ("workflow_schedule.limit_reached", {"limit": 20}))


class LoopTypesTests(unittest.TestCase):
    DEF = {
        "name": "suppliers",
        "steps": {"search": {"kind": "research", "query": "x", "output_schema": {"type": "object"}}},
        "loops": {
            "find": {
                "steps": ["search"],
                "max_rounds": 4,
                "until": {"ref": "search.output_data", "path": "suppliers", "count_gte": 10},
                "carry": {"search": {"previous": "search.output_data"}},
                "on_max_rounds": "fail",
            }
        },
        "outputs": ["find.search.output_data"],
    }

    def test_definition_with_loop_is_sent_as_written(self):
        from valyu import WorkflowDefinition, WorkflowLoop  # noqa: F401

        c, s = _client(body={"ok": True})
        c.definitions.validate(self.DEF)
        self.assertEqual(_last(s)[2]["json"]["definition"]["loops"], self.DEF["loops"])

    def test_verify_loop_with_list_carry_and_pdf_output_is_sent_as_written(self):
        definition = {
            "name": "market",
            "steps": {
                "market": {"kind": "research", "query": "x"},
                "note": {"kind": "output", "type": "pdf", "program": "agent", "inputs": ["loop1.market.report"]},
            },
            "loops": {
                "loop1": {
                    "steps": ["market"],
                    "max_rounds": 4,
                    "until": {"verify": {"ref": "market.report", "tier": "standard"}},
                    "carry": {"market": {"previous": ["market.report", "loop1_until.findings"]}},
                }
            },
            "outputs": ["note.file"],
        }
        c, s = _client(body={"ok": True})
        c.definitions.validate(definition)
        sent = _last(s)[2]["json"]["definition"]
        self.assertEqual(sent["loops"]["loop1"]["carry"]["market"]["previous"], ["market.report", "loop1_until.findings"])
        self.assertEqual(sent["steps"]["note"]["type"], "pdf")
        self.assertNotIn("instructions", sent["steps"]["note"])

    def test_types_accept_list_carry_and_pdf(self):
        from typing import get_args

        from valyu.types.workflows import WorkflowLoopCarry, WorkflowOutputType

        self.assertIn("pdf", get_args(WorkflowOutputType))
        self.assertEqual(WorkflowLoopCarry.__annotations__["previous"].__args__[1].__origin__, list)

    def test_run_payload_with_loops_parses(self):
        from valyu import WorkflowRunLoopView, WorkflowStepLoopMark  # noqa: F401

        body = {
            "id": "wfr_1",
            "steps": [
                {"id": "search__r1", "status": "done", "loop": {"id": "find", "step": "search", "round": 1, "of": 4}},
                {"id": "search__r2", "status": "skipped", "skip_reason": "loop_condition_met",
                 "loop": {"id": "find", "step": "search", "round": 2, "of": 4}},
            ],
            "loops": [{"id": "find", "steps": ["search"], "max_rounds": 4, "rounds_run": 1, "stop": "condition_met",
                       "value": 12, "until": {"step": "search__r1", "path": "suppliers", "count_gte": 10}}],
        }
        c, _ = _client(body=body)
        r = c.runs.get("wfr_1")
        self.assertEqual(r.data["loops"][0]["stop"], "condition_met")
        self.assertEqual(r.data["steps"][1]["skip_reason"], "loop_condition_met")
