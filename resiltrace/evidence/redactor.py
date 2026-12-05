"""Regex-based redaction for logs and structured metadata."""

from __future__ import annotations

import re
from typing import Any


class ArtifactRedactor:
    """Scrubs configured secrets/tokens before writing artifacts to disk."""

    def __init__(self, patterns: list[str] | None = None) -> None:
        self._compiled: list[re.Pattern[str]] = []
        for pat in patterns or []:
            self._compiled.append(re.compile(pat))

    def redact_text(self, text: str) -> str:
        """Replace every pattern match with `[REDACTED]`."""
        out = text
        for regex in self._compiled:
            out = regex.sub("[REDACTED]", out)
        return out

    def redact_value(self, value: Any) -> Any:
        """Recursively redact strings inside dicts and lists."""
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, list):
            return [self.redact_value(item) for item in value]
        if isinstance(value, dict):
            return {k: self.redact_value(v) for k, v in value.items()}
        return value
