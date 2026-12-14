from typing import List, Optional, Literal, Union, Dict, Any
from pydantic import BaseModel, ConfigDict, Field

from valyu.types.rate_limit import RateLimitDetail
from valyu.types.warning import ResponseWarnings

SearchType = Literal["web", "proprietary", "all", "news"]
# Per-request strictness for a historical_cache (point-in-time backtest) search.
#   "off"    - no point-in-time guarantee; serve whatever is freshest.
#   "prefer" - serve an in-window snapshot when one exists, else fall back to a
#              LIVE crawl so the query is never empty (the API default).
#   "only"   - serve ONLY content provably captured at or before end_date; drop a
#              result rather than fall back to live. Use for strict backtests.
HistoricalCacheStrict = Literal["off", "prefer", "only"]


class HighlightsConfig(BaseModel):
    """Options for ``highlights`` on a search request.

    Both fields are optional. Pass ``highlights=True`` to use the defaults.
    """

    model_config = ConfigDict(extra="forbid")

    max_characters: Optional[int] = Field(
        default=None,
        description="Total highlight characters per result. 500 to 25000. The API default is 3000.",
    )
    query: Optional[str] = Field(
        default=None,
        description="A different question to pick passages with. Max 1000 characters. Defaults to the search query.",
    )


class SearchResult(BaseModel):
    title: str
    url: str
    # Absent when the result carries highlights instead of content.
    content: Optional[Union[str, List[Dict[str, Any]], Dict[str, Any]]] = None
    description: Optional[str] = None
    source: str
    price: float
    length: int
    image_url: Optional[Dict[str, str]] = None
    relevance_score: Optional[float] = None
    data_type: Optional[Literal["structured", "unstructured"]] = None
    source_type: Optional[str] = None
    publication_date: Optional[str] = None
    id: Optional[str] = None
    abstract: Optional[str] = None
    doi: Optional[str] = None
    citation: Optional[str] = None
    citation_count: Optional[int] = None
    authors: Optional[List[str]] = None
    references: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    highlights: Optional[List[str]] = Field(
        default=None,
        description="Verbatim passages in page order. Present when highlights were requested.",
    )
    highlight_scores: Optional[List[float]] = Field(
        default=None,
        description="Relevance of each highlight (0-1), in the same order as `highlights`.",
    )


class ResultsBySource(BaseModel):
    web: int
    proprietary: int


class SearchResponse(BaseModel):
    success: bool
    error: Optional[str] = None
    tx_id: str
    query: str
    results: List[SearchResult]
    results_by_source: ResultsBySource
    total_deduction_dollars: float
    total_characters: int
    rate_limit: Optional[RateLimitDetail] = Field(
        default=None,
        description="Structured detail when `error` is caused by HTTP 429 (rate limited). None otherwise.",
    )
    warnings: ResponseWarnings = None

    def __str__(self) -> str:
        return self.model_dump_json(indent=2)
