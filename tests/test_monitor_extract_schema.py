"""MonitorExtract exposes the API's ``schema`` key as ``.schema``, without import warnings."""

import os
import subprocess
import sys

from valyu import Monitor, MonitorExtract

SCHEMA = {"type": "object", "properties": {"sponsor": {"type": "string"}}}


def test_extract_schema_is_named_schema_round_trips_and_imports_without_warnings():
    """Fails if the field is renamed (e.g. back to ``schema_``), stops round-tripping
    the API's ``{"schema": ...}``, or its shadowing warning leaks to users on import."""
    pkg_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    subprocess.run(
        [sys.executable, "-W", "error", "-c", "import valyu.types.monitor"],
        cwd=pkg_root,
        check=True,
    )

    monitor = Monitor.model_validate(
        {
            "id": "m",
            "query": "q",
            "active": True,
            "deep_research": {"enabled": False},
            "extract": {"schema": SCHEMA},
            "created_at": "2026-12-01T00:00:00Z",
            "updated_at": "2026-12-01T00:00:00Z",
        }
    )
    assert monitor.extract.schema == SCHEMA
    assert f"schema={SCHEMA!r}" in repr(monitor.extract)
    assert monitor.model_dump()["extract"] == {"schema": SCHEMA}
    assert MonitorExtract(schema=SCHEMA).schema == SCHEMA
