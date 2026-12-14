"""Tests for runs.conflicts and the dismissed argument of set_layout. The session is stubbed."""

import unittest
from unittest.mock import MagicMock

from valyu.workflows_client import WorkflowsClient


def _client(body=None):
    session = MagicMock()
    response = MagicMock()
    response.ok = True
    response.status_code = 200
    response.json.return_value = body if body is not None else {"ok": True}
    response.headers = {}
    session.request.return_value = response
    parent = MagicMock()
    parent.base_url = "https://api.example.com/v1"
    parent.headers = {}
    parent._session = session
    return WorkflowsClient(parent), session


class ConflictsTests(unittest.TestCase):
    def test_conflicts_path_and_params(self):
        client, session = _client({"conflicts": [], "next_cursor": "c2"})
        r = client.runs.conflicts("run_1", "V1", limit=10, cursor="c1", status="open")
        args, kwargs = session.request.call_args
        self.assertEqual(args[0], "GET")
        self.assertEqual(args[1], "https://api.example.com/v1/workflows/runs/run_1/steps/V1/conflicts")
        self.assertEqual(kwargs["params"], {"limit": 10, "cursor": "c1", "status": "open"})
        self.assertEqual(r.next_cursor, "c2")

    def test_conflicts_drops_unset_params(self):
        client, session = _client()
        client.runs.conflicts("run_1", "V1")
        self.assertIsNone(session.request.call_args.kwargs["params"])

    def test_set_layout_dismissed(self):
        client, session = _client()
        client.definitions.set_layout("wf", {"A": {"x": 1, "y": 2}}, dismissed={"A:verify_suggested": "k"})
        self.assertEqual(session.request.call_args.kwargs["json"]["dismissed"], {"A:verify_suggested": "k"})
        client.definitions.canonical.set_layout("wf", {}, dismissed={})
        self.assertEqual(session.request.call_args.kwargs["json"]["dismissed"], {})

    def test_set_layout_without_dismissed_unchanged(self):
        client, session = _client()
        client.definitions.set_layout("wf", {"A": {"x": 1, "y": 2}})
        self.assertNotIn("dismissed", session.request.call_args.kwargs["json"])


if __name__ == "__main__":
    unittest.main()


class ConflictTypesTests(unittest.TestCase):
    def test_realistic_page_parses_into_types(self):
        from typing import get_args
        from valyu import WorkflowConflictsPage
        from valyu.types.workflows import WorkflowConflictStatus

        page = {
            "step": "verify1", "attempt": 1, "total": 2, "next_cursor": None,
            "conflict_summary": {"resolved": 1, "kept_both": 0, "removed": 0, "open": 1},
            "conflicts_available": True,
            "conflicts": [
                {"id": "r3", "step": "verify1", "topic": "Revenue FY2025", "status": "open", "decision": "open_question",
                 "value": None, "confidence": "low", "reason": "A reviewer must decide.", "question": "Which value is right?",
                 "sides": [{"report": "R1", "claim_id": "c1", "text": "$4.2 billion", "sources": []}],
                 "evidence": [], "second_check": None, "edits": [],
                 "unapplied": [{"report": "R1", "reason": "The edit could not be applied."}]},
                {"id": "r1", "step": "verify1", "topic": "Revenue FY2025", "status": "resolved", "decision": "adopt",
                 "value": "$4.2 billion", "confidence": "high", "reason": "Primary filing.", "question": None,
                 "sides": [{"report": "R2", "item": "acme", "unit": "u1", "claim_id": "c2", "text": "$4.2 billion", "chosen": True,
                            "sources": [{"alias": 1, "title": "10-K", "url": "https://x.example/10k", "quote": "Total revenue was $4.2 billion", "origin": "primary", "as_of": None}]}],
                 "evidence": [], "second_check": {"verdict": "approve", "note": None, "quote_verified": True},
                 "edits": [{"report": "R2", "kind": "exact", "from_version": "t@1", "to_version": "t@2", "changed": 1}],
                 "unapplied": []},
            ],
        }
        client, _ = _client(page)
        data = client.runs.conflicts("run_1", "verify1").data
        typed: WorkflowConflictsPage = data  # type: ignore[assignment]
        self.assertEqual([c["status"] for c in typed["conflicts"]], ["open", "resolved"])
        self.assertTrue(all(c["status"] in get_args(WorkflowConflictStatus) for c in typed["conflicts"]))
        self.assertEqual(sorted(typed["conflict_summary"]), ["kept_both", "open", "removed", "resolved"])
