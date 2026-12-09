"""
Monitor triggers for graph workflows: turn the triggers of a saved workflow on
and off, read the matches, and run a test.

    client.workflows.activations   create / get / update / delete / on / off /
                                   diff / events / test / list / preview_triggers

A workflow with `triggers` blocks (kind "monitor") starts one run for each match
of its monitors. The activation is the switch: it pins one version, says whether
the trigger is on, and can set a daily cap. A workflow has one activation, and it
cannot also have a schedule.

Every method returns a `WorkflowApiResponse` (never raises for an API error).
"""

from typing import Any, Dict, Optional, Union

from valyu.types.workflows import WorkflowApiResponse, WorkflowDefinition
from valyu.workflows_graph_client import _GraphBase, _segment


class _Unset:
    def __repr__(self) -> str:
        return "UNSET"


# Pass `None` to clear `daily_cap` or `webhook_url`. Leave a field at UNSET to keep it.
UNSET: Any = _Unset()


def _body(**fields: Any) -> Dict[str, Any]:
    return {k: v for k, v in fields.items() if v is not None and v is not UNSET}


def _kept(**fields: Any) -> Dict[str, Any]:
    """Like `_body`, but a field that is `None` is sent (as null). Only UNSET is left out."""
    return {k: v for k, v in fields.items() if v is not UNSET}


class WorkflowActivationsClient(_GraphBase):
    """Turn monitor triggers on and off for saved workflows."""

    def _path(self, name: str, tail: str = "") -> str:
        return f"/{_segment(name)}/activation{tail}"

    def _named(
        self,
        method: str,
        name: str,
        tail: str = "",
        *,
        owner_org: Optional[str] = None,
        params: Optional[Dict[str, Any]] = None,
        json: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> WorkflowApiResponse:
        try:
            path = self._path(name, tail)
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        merged = {"owner_org": owner_org}
        merged.update(params or {})
        return self._call(method, path, params=merged, json=json, headers=headers)

    def list(self, limit: Optional[int] = None, cursor: Optional[str] = None) -> WorkflowApiResponse:
        """List the activations of your organisation. Follow `data["next_cursor"]`."""
        return self._call("GET", "/activations", params={"limit": limit, "cursor": cursor})

    def create(
        self,
        name: str,
        version: Optional[int] = None,
        enabled: Optional[bool] = None,
        daily_cap: Optional[int] = None,
        modules: Optional[Dict[str, bool]] = None,
        run_name: Optional[str] = None,
        allow_publish: Optional[bool] = None,
        allow_ultrasearch: Optional[bool] = None,
        webhook_url: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Create the activation of a saved workflow and turn it on (`enabled=False` saves it off).

        Needs a subscription plan and an API key with no budget cap. The answer has the run
        `estimate`. With `webhook_url`, it also has `webhook_secret`: save it, because the API
        shows it once. `run_name` can use {date}, {time} and {title} (UTC)."""
        try:
            path = self._path(name)
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call(
            "POST",
            path,
            json=_body(
                version=version,
                enabled=enabled,
                daily_cap=daily_cap,
                modules=modules,
                run_name=run_name,
                allow_publish=allow_publish,
                allow_ultrasearch=allow_ultrasearch,
                webhook_url=webhook_url,
            ),
        )

    def get(self, name: str, owner_org: Optional[str] = None) -> WorkflowApiResponse:
        """Read the activation: status, daily cap, counts of today (UTC), last runs and warnings."""
        return self._named("GET", name, owner_org=owner_org)

    def update(
        self,
        name: str,
        version: Optional[int] = None,
        daily_cap: Any = UNSET,
        modules: Optional[Dict[str, bool]] = None,
        run_name: Optional[str] = None,
        allow_publish: Optional[bool] = None,
        allow_ultrasearch: Optional[bool] = None,
        webhook_url: Any = UNSET,
        owner_org: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Move to another `version`, set the daily cap, or change the run options.
        Send only what changes. `daily_cap=None` clears the cap and `webhook_url=None`
        removes the URL. A move comes back with the block `diff`."""
        body = _body(
            version=version,
            modules=modules,
            run_name=run_name,
            allow_publish=allow_publish,
            allow_ultrasearch=allow_ultrasearch,
        )
        body.update(_kept(daily_cap=daily_cap, webhook_url=webhook_url))
        return self._named("PATCH", name, owner_org=owner_org, json=body)

    def delete(self, name: str, owner_org: Optional[str] = None) -> WorkflowApiResponse:
        """Delete the activation and its monitors. Past runs stay."""
        return self._named("DELETE", name, owner_org=owner_org)

    def on(self, name: str, owner_org: Optional[str] = None) -> WorkflowApiResponse:
        """Turn the trigger on. After an automatic pause, this starts the counts again."""
        return self._named("POST", name, "/on", owner_org=owner_org)

    def off(self, name: str, owner_org: Optional[str] = None) -> WorkflowApiResponse:
        """Turn the trigger off."""
        return self._named("POST", name, "/off", owner_org=owner_org)

    def diff(self, name: str, version: int, owner_org: Optional[str] = None) -> WorkflowApiResponse:
        """Free. The trigger blocks that a move to `version` would add, change, remove or keep."""
        return self._named("GET", name, "/diff", owner_org=owner_org, params={"version": version})

    def events(
        self,
        name: str,
        status: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
        owner_org: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List the matches of the last 14 days, newest first. `status` filters (for example
        "started", "capped" or "failed_missing_input"). Follow `data["next_cursor"]`."""
        return self._named(
            "GET",
            name,
            "/events",
            owner_org=owner_org,
            params={"status": status, "limit": limit, "cursor": cursor},
        )

    def test(
        self,
        name: str,
        sample: Dict[str, Any],
        *,
        confirm: bool,
        block: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        owner_org: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Start ONE REAL, PAID run from a sample (one value per input). `confirm=True` is required:
        the API refuses the call without it, and nothing starts. A test run does not count toward
        the daily cap. `idempotency_key` makes a repeat return the same run."""
        return self._named(
            "POST",
            name,
            "/test",
            owner_org=owner_org,
            json=_body(sample=sample, confirm=confirm, block=block),
            headers={"Idempotency-Key": idempotency_key} if idempotency_key else None,
        )

    def preview_triggers(
        self,
        definition: Optional[Union[WorkflowDefinition, Dict[str, Any]]] = None,
        name: Optional[str] = None,
        version: Optional[int] = None,
    ) -> WorkflowApiResponse:
        """Free. Check the trigger blocks of a definition (or of a saved `name` and `version`).
        An answer with `data["ok"] == False` lists the errors. It also gives the extract schema."""
        return self._call(
            "POST",
            "/validate/triggers",
            json=_body(definition=definition, name=name, version=version),
        )
