"""HTTP adapter for verifying logical state on a local/test backend fixture."""

from __future__ import annotations

from typing import Any

import httpx

from resiltrace.core.models import BackendFixtureConfig


class BackendAdapterError(RuntimeError):
    """Raised when the backend verification fixture cannot be reached or returns an error."""


class BackendFixtureAdapter:
    """Queries and resets test-only backend fixtures during scenario runs."""

    def __init__(
        self,
        config: BackendFixtureConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self._client = httpx.Client(
            base_url=config.base_url.rstrip("/"),
            timeout=10.0,
            transport=transport,
        )

    def reset(self) -> None:
        try:
            resp = self._client.post(self.config.reset_endpoint)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise BackendAdapterError(f"Failed to reset backend fixture: {exc}") from exc

    def verify_client_record(self, client_id: str) -> dict[str, Any]:
        try:
            resp = self._client.get(
                self.config.verify_endpoint,
                params={"client_id": client_id},
            )
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict):
                raise BackendAdapterError(f"Expected JSON object from backend, got {type(data)}")
            return data
        except (httpx.HTTPError, ValueError) as exc:
            raise BackendAdapterError(
                f"Backend verification request failed for client_id='{client_id}': {exc}"
            ) from exc

    def close(self) -> None:
        self._client.close()
