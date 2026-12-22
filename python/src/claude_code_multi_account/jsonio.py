"""Strict JSON: valid UTF-8 only, no NaN or Infinity, optional depth limit. What is written is read again."""

from __future__ import annotations

import json
import math
import secrets
from collections.abc import Callable
from typing import Any

MAX_DEPTH = 100
# The longest file that is read as JSON; a longer one is not valid JSON (A3). Read it through this module, since
# the tests of the rule lower it.
MAX_JSON_BYTES = 64 << 20


def _reject_constant(name: str) -> Any:
    raise ValueError(f"invalid JSON constant {name}")


class KeptNumber(float):
    """A number of a file that no float holds, such as `1e999`. It is written back with its text."""

    text: str


def _number(text: str) -> float:
    value = float(text)
    if math.isfinite(value):
        return value
    kept = KeptNumber(value)
    kept.text = text
    return kept


def dumps(value: Any, indent: int | None = None) -> str:
    """The JSON text of what is to be written. `ValueError` for what no reader would take back: NaN, infinity, a
    value that is no JSON, or nesting deeper than `MAX_DEPTH`, which a value that holds itself is too."""
    mark = secrets.token_hex(8)  # stands for a kept number until the text is made
    kept: list[str] = []

    def swap(v: Any, level: int) -> Any:
        if isinstance(v, KeptNumber):
            kept.append(v.text)
            return f"{mark}{len(kept) - 1}"
        if not isinstance(v, (dict, list, tuple)):
            return v
        if level > MAX_DEPTH:
            raise ValueError("JSON nested too deeply")
        if isinstance(v, dict):
            return {k: swap(x, level + 1) for k, x in v.items()}
        return [swap(x, level + 1) for x in v]

    try:
        text = json.dumps(swap(value, 1), indent=indent, allow_nan=False)
    except (TypeError, OverflowError, RecursionError) as e:
        raise ValueError("not a JSON value") from e
    for i, number in enumerate(kept):
        text = text.replace(f'"{mark}{i}"', number, 1)
    return text


def depth(value: Any) -> int:
    """Nesting level of `value`: 1 for a flat object or array, 0 for a scalar."""
    best = 0
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        v, level = stack.pop()
        if isinstance(v, dict):
            best = max(best, level)
            stack.extend((c, level + 1) for c in v.values())
        elif isinstance(v, list):
            best = max(best, level)
            stack.extend((c, level + 1) for c in v)
    return best


def parse_json(data: bytes, max_depth: int | None = None, parse_int: Callable[[str], Any] | None = None) -> Any:
    """Parse strictly. Raises `ValueError` for invalid UTF-8, bad JSON or excessive nesting."""
    try:
        value = json.loads(data.decode("utf-8"), parse_constant=_reject_constant, parse_float=_number, parse_int=parse_int)
    except (RecursionError, OverflowError) as e:
        raise ValueError("JSON too deeply nested or out of range") from e
    if max_depth is not None and depth(value) > max_depth:
        raise ValueError("JSON nested too deeply")
    return value
