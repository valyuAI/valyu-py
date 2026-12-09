"""
Pure helpers that build request payloads and validate inputs.

Shared between the sync `Valyu` client (``api.py``) and the async
``AsyncValyu`` client (``async_api.py``) so validation logic lives in
one place.
"""
from typing import Any, Dict, List, Optional, Tuple, Union

from valyu.types.answer import SUPPORTED_COUNTRY_CODES
from valyu.types.contents import ContentsResponseLength, ExtractEffort
from valyu.types.response import (
    HighlightsConfig,
    HistoricalCacheStrict,
    ResultsBySource,
    SearchResponse,
    SearchType,
)
from valyu.validation import format_validation_error, validate_sources


HIGHLIGHTS_MIN_CHARACTERS = 500
HIGHLIGHTS_MAX_CHARACTERS = 25000
HIGHLIGHTS_MAX_QUERY_LENGTH = 1000
_HIGHLIGHTS_KEYS = ("max_characters", "query")


def normalize_highlights(
    highlights: Union[bool, Dict[str, Any], HighlightsConfig, None],
    fast_mode: bool = False,
    url_only: bool = False,
) -> Tuple[Union[bool, Dict[str, Any], None], Optional[str]]:
    """Return ``(value_to_send, error)``.

    ``value_to_send`` is ``None`` when the field must not be sent (highlights
    is ``None`` or ``False``). Otherwise it is ``True`` or a dict that holds
    only the keys the caller set.
    """
    if highlights is None or highlights is False:
        return None, None

    if isinstance(highlights, HighlightsConfig):
        options: Dict[str, Any] = highlights.model_dump(exclude_none=True)
    elif highlights is True:
        options = {}
    elif isinstance(highlights, dict):
        unknown = sorted(k for k in highlights if k not in _HIGHLIGHTS_KEYS)
        if unknown:
            return None, (
                "Invalid highlights option(s): "
                + ", ".join(str(k) for k in unknown)
                + ". Allowed keys: max_characters, query."
            )
        options = {k: v for k, v in highlights.items() if v is not None}
    else:
        return None, "highlights must be a bool or an object with max_characters and query."

    if fast_mode or url_only:
        flag = "fast_mode" if fast_mode else "url_only"
        return None, f"highlights cannot be used with {flag}."

    max_characters = options.get("max_characters")
    if max_characters is not None and (
        isinstance(max_characters, bool)
        or not isinstance(max_characters, int)
        or not HIGHLIGHTS_MIN_CHARACTERS <= max_characters <= HIGHLIGHTS_MAX_CHARACTERS
    ):
        return None, (
            "highlights.max_characters must be an integer from "
            f"{HIGHLIGHTS_MIN_CHARACTERS} to {HIGHLIGHTS_MAX_CHARACTERS}."
        )

    hl_query = options.get("query")
    if hl_query is not None and (
        not isinstance(hl_query, str) or len(hl_query) > HIGHLIGHTS_MAX_QUERY_LENGTH
    ):
        return None, (
            f"highlights.query must be a string of at most {HIGHLIGHTS_MAX_QUERY_LENGTH} characters."
        )

    return (options if options else True), None


def validate_search_inputs(
    query: str,
    included_sources: Optional[List[str]],
    excluded_sources: Optional[List[str]],
    country_code: Optional[str],
    highlights: Union[bool, Dict[str, Any], HighlightsConfig, None] = None,
    fast_mode: bool = False,
    url_only: bool = False,
) -> Optional[SearchResponse]:
    """Return a populated SearchResponse if validation fails, otherwise None."""
    if included_sources is not None:
        ok, invalid = validate_sources(included_sources)
        if not ok:
            return _search_error(
                query,
                tx_id="validation-error-included",
                error=format_validation_error(invalid),
            )

    if excluded_sources is not None:
        ok, invalid = validate_sources(excluded_sources)
        if not ok:
            return _search_error(
                query,
                tx_id="validation-error-excluded",
                error=format_validation_error(invalid),
            )

    if country_code is not None and country_code.upper() not in SUPPORTED_COUNTRY_CODES:
        return _search_error(
            query,
            tx_id="validation-error-country",
            error=(
                "Invalid country_code. Must be one of: "
                + ", ".join(sorted(SUPPORTED_COUNTRY_CODES))
            ),
        )

    _, highlights_error = normalize_highlights(highlights, fast_mode, url_only)
    if highlights_error is not None:
        return _search_error(
            query,
            tx_id="validation-error-highlights",
            error=highlights_error,
        )

    return None


def build_search_payload(
    query: str,
    search_type: SearchType,
    max_num_results: int,
    is_tool_call: Optional[bool],
    relevance_threshold: Optional[float],
    max_price: Optional[int],
    included_sources: Optional[List[str]],
    excluded_sources: Optional[List[str]],
    country_code: Optional[str],
    response_length: Optional[ContentsResponseLength],
    category: Optional[str],
    start_date: Optional[str],
    end_date: Optional[str],
    fast_mode: bool,
    url_only: bool,
    source_biases: Optional[Dict[str, int]],
    instructions: Optional[str],
    historical_cache: Optional[bool] = None,
    historical_cache_strict: Optional[HistoricalCacheStrict] = None,
    include_abstracts: bool = False,
    include_image_links: bool = True,
    highlights: Union[bool, Dict[str, Any], HighlightsConfig, None] = None,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "query": query,
        "search_type": search_type,
        "max_num_results": max_num_results,
        "is_tool_call": is_tool_call,
        "relevance_threshold": relevance_threshold,
        "fast_mode": fast_mode,
        "url_only": url_only,
        "include_abstracts": include_abstracts,
    }
    if include_image_links is False:
        payload["include_image_links"] = False
    if max_price is not None:
        payload["max_price"] = max_price
    if included_sources is not None:
        payload["included_sources"] = included_sources
    if excluded_sources is not None:
        payload["excluded_sources"] = excluded_sources
    if country_code is not None:
        payload["country_code"] = country_code.upper()
    if response_length is not None:
        payload["response_length"] = response_length
    if category is not None:
        payload["category"] = category
    if start_date is not None:
        payload["start_date"] = start_date
    if end_date is not None:
        payload["end_date"] = end_date
    if historical_cache is not None:
        payload["historical_cache"] = historical_cache
    if historical_cache_strict is not None:
        payload["historical_cache_strict"] = historical_cache_strict
    if source_biases is not None:
        payload["source_biases"] = source_biases
    if instructions is not None:
        payload["instructions"] = instructions
    highlights_value, _ = normalize_highlights(highlights, fast_mode, url_only)
    if highlights_value is not None:
        payload["highlights"] = highlights_value
    return payload


def validate_contents_inputs(urls: List[str], async_mode: bool) -> Tuple[bool, Optional[str]]:
    if len(urls) > 50:
        return False, "Maximum 50 URLs allowed per request"
    if len(urls) > 10 and not async_mode:
        return False, "Requests with more than 10 URLs require async_mode=True"
    return True, None


def build_contents_payload(
    urls: List[str],
    summary: Optional[Union[bool, str, Dict[str, Any]]],
    extract_effort: Optional[ExtractEffort],
    response_length: Optional[ContentsResponseLength],
    max_price_dollars: Optional[float],
    screenshot: bool,
    async_mode: bool,
    webhook_url: Optional[str],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    historical_cache: Optional[bool] = None,
    historical_cache_strict: Optional[HistoricalCacheStrict] = None,
    include_image_links: bool = True,
    max_age: Optional[int] = None,
) -> Dict[str, Any]:
    use_async = len(urls) > 10 or async_mode
    payload: Dict[str, Any] = {"urls": urls}
    if use_async:
        payload["async"] = True
    if summary is not None:
        payload["summary"] = summary
    if extract_effort is not None:
        payload["extract_effort"] = extract_effort
    if response_length is not None:
        payload["response_length"] = response_length
    if max_price_dollars is not None:
        payload["max_price_dollars"] = max_price_dollars
    if screenshot:
        payload["screenshot"] = screenshot
    if webhook_url:
        payload["webhook_url"] = webhook_url
    if start_date is not None:
        payload["start_date"] = start_date
    if end_date is not None:
        payload["end_date"] = end_date
    if historical_cache is not None:
        payload["historical_cache"] = historical_cache
    if historical_cache_strict is not None:
        payload["historical_cache_strict"] = historical_cache_strict
    if include_image_links is False:
        payload["include_image_links"] = False
    if max_age is not None:
        payload["max_age"] = max_age
    return payload


def _search_error(query: str, *, tx_id: str, error: str) -> SearchResponse:
    return SearchResponse(
        success=False,
        error=error,
        tx_id=tx_id,
        query=query,
        results=[],
        results_by_source=ResultsBySource(web=0, proprietary=0),
        total_deduction_dollars=0.0,
        total_characters=0,
    )
