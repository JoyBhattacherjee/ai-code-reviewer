"""Tokenisation helpers tuned for source code identifiers."""

from __future__ import annotations

import re

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def tokenize(text: str) -> list[str]:
    """Split text into lowercase tokens; snake_case and camelCase identifiers
    are emitted both whole and split into parts (``getUserName`` ->
    ``getusername``, ``get``, ``user``, ``name``)."""
    out: list[str] = []
    for match in _IDENT.finditer(text):
        word = match.group(0)
        parts = [p for p in re.split(r"_+", _CAMEL.sub("_", word)) if p]
        out.append(word.lower())
        if len(parts) > 1:
            out.extend(p.lower() for p in parts)
    return [t for t in out if len(t) > 1]
