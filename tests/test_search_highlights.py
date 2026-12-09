import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock

from valyu import AsyncValyu, HighlightsConfig, SearchResponse, Valyu
from valyu._request_builders import build_search_payload


def _search_response(results=None):
    response = MagicMock()
    response.ok = True
    response.status_code = 200
    response.json.return_value = {
        "success": True,
        "error": None,
        "tx_id": "tx_test",
        "query": "crispr",
        "results": results or [],
        "results_by_source": {"web": 0, "proprietary": 0},
        "total_deduction_dollars": 0.0,
        "total_characters": 0,
    }
    return response


def _sync_payload(**kwargs):
    client = Valyu(api_key="val_test")
    client._session.post = MagicMock(return_value=_search_response())
    result = client.search("crispr", **kwargs)
    called = client._session.post.called
    payload = client._session.post.call_args.kwargs["json"] if called else None
    return result, payload


def _builder(**kwargs):
    return build_search_payload(
        query="crispr",
        search_type="all",
        max_num_results=10,
        is_tool_call=True,
        relevance_threshold=0.5,
        max_price=None,
        included_sources=None,
        excluded_sources=None,
        country_code=None,
        response_length=None,
        category=None,
        start_date=None,
        end_date=None,
        fast_mode=kwargs.pop("fast_mode", False),
        url_only=kwargs.pop("url_only", False),
        source_biases=None,
        instructions=None,
        **kwargs,
    )


class HighlightsPayloadTest(unittest.TestCase):
    def test_field_not_sent_when_unset_false_or_none(self):
        for kwargs in ({}, {"highlights": None}, {"highlights": False}):
            _, payload = _sync_payload(**kwargs)
            self.assertNotIn("highlights", payload)
            self.assertNotIn("highlights", _builder(**kwargs))

    def test_bool_form(self):
        _, payload = _sync_payload(highlights=True)
        self.assertIs(payload["highlights"], True)
        self.assertIs(_builder(highlights=True)["highlights"], True)

    def test_object_form_sends_only_set_keys(self):
        _, payload = _sync_payload(highlights={"max_characters": 6000})
        self.assertEqual(payload["highlights"], {"max_characters": 6000})
        _, payload = _sync_payload(
            highlights={"max_characters": 500, "query": "off-target risks"}
        )
        self.assertEqual(
            payload["highlights"], {"max_characters": 500, "query": "off-target risks"}
        )

    def test_typed_config_form(self):
        _, payload = _sync_payload(highlights=HighlightsConfig(query="risks"))
        self.assertEqual(payload["highlights"], {"query": "risks"})
        built = _builder(highlights=HighlightsConfig(max_characters=2000))
        self.assertEqual(built["highlights"], {"max_characters": 2000})

    def test_async_search_forwards_highlights(self):
        client = AsyncValyu(api_key="val_test")
        client._post = AsyncMock(return_value=_search_response())
        asyncio.run(client.search("crispr", highlights={"query": "risks"}))
        self.assertEqual(
            client._post.call_args.args[1]["highlights"], {"query": "risks"}
        )
        client._post.reset_mock()
        asyncio.run(client.search("crispr"))
        self.assertNotIn("highlights", client._post.call_args.args[1])


class HighlightsValidationTest(unittest.TestCase):
    def _assert_rejected(self, message_part, **kwargs):
        result, payload = _sync_payload(**kwargs)
        self.assertIsNone(payload, "request must not be sent")
        self.assertFalse(result.success)
        self.assertIn(message_part, result.error)

    def test_max_characters_range(self):
        for bad in (499, 25001, 0, "3000", 3000.5, True):
            self._assert_rejected("max_characters", highlights={"max_characters": bad})
        for good in (500, 25000):
            result, payload = _sync_payload(highlights={"max_characters": good})
            self.assertTrue(result.success)
            self.assertEqual(payload["highlights"]["max_characters"], good)

    def test_query_length(self):
        self._assert_rejected("highlights.query", highlights={"query": "x" * 1001})
        _, payload = _sync_payload(highlights={"query": "x" * 1000})
        self.assertEqual(len(payload["highlights"]["query"]), 1000)

    def test_unknown_key_rejected(self):
        self._assert_rejected("Invalid highlights option", highlights={"limit": 5})

    def test_conflicts_with_fast_mode_and_url_only(self):
        self._assert_rejected("fast_mode", highlights=True, fast_mode=True)
        self._assert_rejected("url_only", highlights=True, url_only=True)

    def test_false_highlights_does_not_conflict(self):
        result, payload = _sync_payload(highlights=False, fast_mode=True)
        self.assertTrue(result.success)
        self.assertNotIn("highlights", payload)

    def test_async_validation_rejects_before_sending(self):
        client = AsyncValyu(api_key="val_test")
        client._post = AsyncMock(return_value=_search_response())
        result = asyncio.run(client.search("crispr", highlights=True, fast_mode=True))
        self.assertFalse(result.success)
        client._post.assert_not_called()


class HighlightsResponseTest(unittest.TestCase):
    def test_response_without_content_parses(self):
        results = [
            {
                "title": "CRISPR paper",
                "url": "https://example.com/crispr",
                "source": "web",
                "price": 0.001,
                "length": 23,
                "highlights": ["First passage.", "Second one."],
                "highlight_scores": [0.91, 0.64],
            }
        ]
        client = Valyu(api_key="val_test")
        client._session.post = MagicMock(return_value=_search_response(results))
        response = client.search("crispr", highlights=True)

        self.assertIsInstance(response, SearchResponse)
        self.assertTrue(response.success)
        item = response.results[0]
        self.assertIsNone(item.content)
        self.assertEqual(item.highlights, ["First passage.", "Second one."])
        self.assertEqual(item.highlight_scores, [0.91, 0.64])
        self.assertEqual(item.length, 23)

    def test_response_with_content_still_parses(self):
        results = [
            {
                "title": "t",
                "url": "https://example.com",
                "content": "body",
                "source": "web",
                "price": 0.0,
                "length": 4,
            }
        ]
        client = Valyu(api_key="val_test")
        client._session.post = MagicMock(return_value=_search_response(results))
        item = client.search("crispr").results[0]
        self.assertEqual(item.content, "body")
        self.assertIsNone(item.highlights)
        self.assertIsNone(item.highlight_scores)


if __name__ == "__main__":
    unittest.main()
