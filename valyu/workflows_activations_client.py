"""
Monitor triggers for graph workflows: turn the triggers of a saved workflow on
and off, read the matches, and run a test.

    client.workflows.activations   list / create / get / update / delete / on / off /
                                   pause / resume / diff / events / test /
                                   preview_triggers

A workflow with `triggers` blocks (kind "monitor") starts one run for each match
of its monitors. The activation is the switch: it pins one version, says whether
the trigger is on, and can set a daily cap. A workflow has one activation, and it
cannot also have a schedule. An activation has an `id` (`wfa_...`); every call
after `create()` takes that id.

Every method returns a `WorkflowApiResponse` (never raises for an API error).
"""

from typing import Any, Dict, Optional, Union

from valyu.types.workflows import WorkflowApiResponse, WorkflowDefinition
from valyu.workflows_graph_client import _GraphBase, _idem, _segment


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

    def _by_id(
        self,
        method: str,
        activation_id: str,
        tail: str = "",
        *,
        params: Optional[Dict[str, Any]] = None,
        json: Optional[Dict[str, Any]] = None,
    ) -> WorkflowApiResponse:
        try:
            path = f"/activations/{_segment(activation_id)}{tail}"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call(method, path, params=params, json=json)

    def list(
        self,
        workflow: Optional[str] = None,
        status: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List the activations of your organisation, with `monitors_used` and `monitors_limit`.
        `status` is active, paused (you paused it, or turned it off) or one of the `paused_*` states.
        `status="off"` still works as an alias of `paused`.
        `limit` is 1 to 100 (default 25). Follow `data["next_cursor"]` (`response.next_cursor`)."""
        return self._call(
            "GET", "/activations",
            params={"workflow": workflow, "status": status, "limit": limit, "cursor": cursor},
        )

    def create(
        self,
        workflow: str,
        version: Optional[int] = None,
        owner_org: Optional[str] = None,
        enabled: Optional[bool] = None,
        daily_cap: Optional[int] = None,
        modules: Optional[Dict[str, bool]] = None,
        run_name: Optional[str] = None,
        allow_publish: Optional[bool] = None,
        allow_ultrasearch: Optional[bool] = None,
        webhook_url: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Create the activation of a saved workflow (the `workflow` name) and turn it on
        (`enabled=False` saves it off). A workflow has one activation.

        Needs a subscription plan and an API key with no budget cap. The answer (201) has the
        activation `id` and the run `estimate`. With `webhook_url`, it also has `webhook_secret`:
        save it, because the API shows it once. `run_name` can use {date}, {time} and {title} (UTC).
        `daily_cap` is 1 to 10000. With `idempotency_key` (8 to 128 characters), a repeat call with
        the same request returns the same activation (200, `idempotent_replayed` is True)."""
        return self._call(
            "POST",
            "/activations",
            json=_body(
                workflow=workflow,
                version=version,
                owner_org=owner_org,
                enabled=enabled,
                daily_cap=daily_cap,
                modules=modules,
                run_name=run_name,
                allow_publish=allow_publish,
                allow_ultrasearch=allow_ultrasearch,
                webhook_url=webhook_url,
            ),
            headers=_idem(idempotency_key),
        )

    def get(self, activation_id: str) -> WorkflowApiResponse:
        """Read an activation: status, daily cap, counts of today (UTC), last runs and warnings."""
        return self._by_id("GET", activation_id)

    def update(
        self,
        activation_id: str,
        version: Optional[int] = None,
        daily_cap: Any = UNSET,
        modules: Optional[Dict[str, bool]] = None,
        run_name: Optional[str] = None,
        allow_publish: Optional[bool] = None,
        allow_ultrasearch: Optional[bool] = None,
        webhook_url: Any = UNSET,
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
        return self._by_id("PATCH", activation_id, json=body)

    def delete(self, activation_id: str) -> WorkflowApiResponse:
        """Delete the activation and its monitors. Past runs stay. The answer has `id`, `deleted`
        and `deleted_at`."""
        return self._by_id("DELETE", activation_id)

    def on(self, activation_id: str) -> WorkflowApiResponse:
        """Turn the trigger on. After an automatic pause, this starts the counts again."""
        return self._by_id("POST", activation_id, "/on")

    def off(self, activation_id: str) -> WorkflowApiResponse:
        """Turn the trigger off. The same as `pause()`: the status is `paused` and `pause_reason` is
        "paused by the owner"."""
        return self._by_id("POST", activation_id, "/off")

    def pause(self, activation_id: str) -> WorkflowApiResponse:
        """Pause the activation. Matching stops; the status is `paused` and
        `pause_reason` says that the owner paused it. `resume()` or `on()` turns it on again."""
        return self._by_id("POST", activation_id, "/pause")

    def resume(self, activation_id: str) -> WorkflowApiResponse:
        """Resume a paused activation. The same as `on()`: the same checks (plan, consents)."""
        return self._by_id("POST", activation_id, "/resume")

    def diff(self, activation_id: str, version: int) -> WorkflowApiResponse:
        """Compare the trigger blocks of the pinned version with another `version`."""
        return self._by_id("GET", activation_id, "/diff", params={"version": version})

    def events(
        self,
        activation_id: str,
        status: Optional[str] = None,
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """List the matches of the last 14 days, newest first. `status` filters (for example
        "started", "capped" or "failed_missing_input"). `limit` is 1 to 100 (default 25).
        Follow `data["next_cursor"]`."""
        return self._by_id(
            "GET", activation_id, "/events",
            params={"status": status, "limit": limit, "cursor": cursor},
        )

    def test(
        self,
        activation_id: str,
        sample: Dict[str, Any],
        *,
        confirm: bool,
        block: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> WorkflowApiResponse:
        """Start ONE REAL, PAID run from a sample (one value per workflow input: what the monitor
        would have read from a match). `confirm=True` is required: the API refuses the call
        without it (`workflow_activation.confirm_required`), and nothing starts. `block` is the
        trigger block to test (default: the first). A test run does not count toward the daily cap.

        The answer is `{run_id, activation}`. With `idempotency_key` (8 to 128 characters), the first
        call answers 202; a repeat with the same key answers 200 with the same run. A repeat has NO
        `Idempotent-Replayed` header here, so `idempotent_replayed` stays None: read `status_code`."""
        try:
            path = f"/activations/{_segment(activation_id)}/test"
        except ValueError as e:
            return WorkflowApiResponse(success=False, error=str(e))
        return self._call(
            "POST", path, json=_body(sample=sample, confirm=confirm, block=block),
            headers=_idem(idempotency_key),
        )

    def preview_triggers(
        self,
        definition: Optional[Union[WorkflowDefinition, Dict[str, Any]]] = None,
        name: Optional[str] = None,
        version: Optional[int] = None,
    ) -> WorkflowApiResponse:
        """Free. Check the trigger blocks of a definition (or of a saved `name` and `version`).
        An answer with `data["ok"] == False` lists the errors. Creates nothing.
        The same as `definitions.canonical.validate_triggers()`."""
        return self._call(
            "POST",
            "/definitions/validate/triggers",
            json=_body(definition=definition, name=name, version=version),
        )
