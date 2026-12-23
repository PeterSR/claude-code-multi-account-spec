"""B8: reading the hop records."""

from __future__ import annotations

import re
from typing import Any

from .context import Context
from .fs import FsError
from .jsonio import parse_json
from .osdirs import os_dirs

HOP_FILE_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z-[1-9][0-9]*\.json")


def _is_end(x: object) -> bool:
    return isinstance(x, dict) and isinstance(x.get("account"), str) and isinstance(x.get("sessionId"), str)


def all_hops(ctx: Context) -> list[dict[str, Any]]:
    """Every valid hop record, each with `file`, sorted by file name bytewise."""
    directory = ctx.P.join(os_dirs(ctx.inp).state, "hops")
    try:
        names = ctx.fs.readdir(directory)
    except FsError as e:
        if e.code in ("ENOENT", "ENOTDIR"):
            return []
        raise
    out: list[dict[str, Any]] = []
    for name in sorted(n for n in names if HOP_FILE_RE.fullmatch(n)):
        try:
            data = ctx.read_capped(ctx.P.join(directory, name))
        except FsError as e:
            if e.code == "ENOENT":
                continue
            raise
        if data is None:
            continue
        try:
            rec = parse_json(data)
        except ValueError:
            continue
        version = rec.get("version") if isinstance(rec, dict) else None
        if not isinstance(rec, dict) or isinstance(version, bool) or not isinstance(version, (int, float)) or version != 1:
            continue
        if not _is_end(rec.get("from")) or not _is_end(rec.get("to")):
            continue
        out.append({**rec, "file": name})
    return out
