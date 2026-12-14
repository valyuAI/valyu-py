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
