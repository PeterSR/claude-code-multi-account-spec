"""A3: read and edit an account's spec file (`.claude-code-multi-account.json`), including claims."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

from . import errors as E
from . import jsonio
from .atomic import Planned, locked, write_file_atomic
from .context import SPEC_FILE, Context, Entry
from .errors import MultiAccountError
from .inputs import Inputs
from .ioerr import io_errors
from .models import Claims
from .paths import fold


def _invalid(path: str) -> MultiAccountError:
    return MultiAccountError(E.SPEC_FILE_INVALID, "invalid spec file", path)


@io_errors
def spec_file(inp: Inputs, name: str) -> dict[str, Any] | None:
    """The validated spec file object of `name`, or None when absent (`SPEC_FILE_INVALID` if bad)."""
    ctx = Context(inp)
    sf = ctx.spec_file(ctx.gate(name))
    if sf.kind == "invalid":
        raise _invalid(sf.path)
    return sf.data


def spec_lock(ctx: Context, entry: Entry) -> str:
    return ctx.P.join(entry.dir, SPEC_FILE) + ".lock"


def merge_spec(
    ctx: Context, entry: Entry, change: Callable[[dict[str, Any], bool], dict[str, Any] | None]
) -> dict[str, Any]:
    """With the lock held, read the file (absent: `{"version": 1}`) and apply `change(data, existed)`.

    `change` returns the new object to write, or None to write nothing. The result is the object
    written, or the unchanged one.
    """
    path = ctx.P.join(entry.dir, SPEC_FILE)
    sf = ctx.read_spec_fresh(entry)
    if sf.kind == "invalid":
        raise _invalid(path)
    existed = sf.kind == "ok"
    data: dict[str, Any] = dict(sf.data) if sf.data is not None else {"version": 1}
    new = change(copy.deepcopy(data), existed)
    if new is None:
        return data
    if not ctx.valid_spec_data(new):
        raise MultiAccountError(E.INVALID_ENTRY, "result is not a valid spec file")
    encoded = jsonio.dumps(new, indent=2).encode("utf-8")
    if len(encoded) > jsonio.MAX_JSON_BYTES:  # it would not be read again
        raise MultiAccountError(E.INVALID_ENTRY, "the result is not a valid spec file")
    write_file_atomic(ctx.fs, ctx.P, path, encoded)
    return new


@io_errors
def update_spec_file(inp: Inputs, name: str, patch: dict[str, Any]) -> dict[str, Any]:
    """Merge `patch` into the spec file: a None value deletes the key. Unknown keys are kept."""

    def plan(ctx: Context) -> Planned[dict[str, Any]]:
        entry = ctx.gate(name)
        if not isinstance(patch, dict):
            raise MultiAccountError(E.INVALID_ENTRY, "patch must be an object")
        try:  # a copy that holds only what JSON holds
            values = jsonio.parse_json(jsonio.dumps(patch).encode("utf-8"))
        except ValueError as e:
            raise MultiAccountError(E.INVALID_ENTRY, "the patch holds what is not JSON") from e

        def change(data: dict[str, Any], existed: bool) -> dict[str, Any] | None:
            for k, v in values.items():
                if v is None:
                    data.pop(k, None)
                else:
                    data[k] = v
            return data

        return Planned(spec_lock(ctx, entry), lambda: merge_spec(ctx, entry, change))

    return locked(inp, plan)


def _expand(ctx: Context, directory: str) -> str:
    ok = ctx.P.is_abs(directory) or directory.startswith("~/") or (ctx.P.win and directory.startswith("~\\"))
    expanded = ctx.expand_claim(directory) if ok else None
    if expanded is None:
        raise MultiAccountError(E.INVALID_ENTRY, f"claim must be absolute or start with ~/: {directory!r}")
    return expanded


def _stored_form(ctx: Context, expanded: str) -> str:
    home = ctx.P.normalize(ctx.home)
    cmp_e, cmp_h = (fold(expanded), fold(home)) if ctx.case_insensitive else (expanded, home)
    if cmp_e == cmp_h:
        return "~/"
    prefix = home.rstrip(ctx.P.sep) + ctx.P.sep
    cmp_p = fold(prefix) if ctx.case_insensitive else prefix
    if cmp_e.startswith(cmp_p):
        return "~/" + expanded[len(prefix):].replace(ctx.P.sep, "/")
    return expanded


def _directories(data: dict[str, Any]) -> list[str]:
    d = data.get("directories", [])
    return list(d) if isinstance(d, list) else []


def _unclaimed_by_others(ctx: Context, entry: Entry, expanded: str) -> None:
    """Fails when another account claims the directory, or when that cannot be found out."""
    ctx.require_listed(ctx.name_dirs())
    for other in ctx.primaries():
        if other is entry or other is entry.representative:
            continue
        sf = ctx.spec_file(other)
        if sf.kind == "invalid":
            raise _invalid(sf.path)
        for c in ctx.claims(other):
            if ctx.same_dir(c, expanded):
                raise MultiAccountError(E.CLAIM_CONFLICT, f"{other.name!r} already claims {expanded}", expanded)


@io_errors
def claim(inp: Inputs, name: str, directory: str) -> Claims:
    """Add `directory` to the account's claims (stored as `~/...` below home).

    `CLAIM_CONFLICT` when another account already claims the same directory.
    """

    def plan(ctx: Context) -> Planned[Claims]:
        entry = ctx.gate(name)
        expanded = _expand(ctx, directory)
        _unclaimed_by_others(ctx, entry, expanded)

        def change(data: dict[str, Any], existed: bool) -> dict[str, Any] | None:
            for d in _directories(data):
                e = ctx.expand_claim(d)
                if e is not None and ctx.same_dir(e, expanded):
                    return None
            data["directories"] = _directories(data) + [_stored_form(ctx, expanded)]
            return data

        return Planned(spec_lock(ctx, entry), lambda: Claims(_directories(merge_spec(ctx, entry, change))))

    return locked(inp, plan)


@io_errors
def unclaim(inp: Inputs, name: str, directory: str) -> Claims:
    """Remove every claim of the account that is the same directory as `directory`."""

    def plan(ctx: Context) -> Planned[Claims]:
        entry = ctx.gate(name)
        expanded = _expand(ctx, directory)

        def change(data: dict[str, Any], existed: bool) -> dict[str, Any] | None:
            kept = [d for d in _directories(data) if not _same_claim(ctx, d, expanded)]
            if len(kept) == len(_directories(data)):
                return None
            data["directories"] = kept
            return data

        return Planned(spec_lock(ctx, entry), lambda: Claims(_directories(merge_spec(ctx, entry, change))))

    return locked(inp, plan)


def _same_claim(ctx: Context, stored: str, expanded: str) -> bool:
    e = ctx.expand_claim(stored)
    return e is not None and ctx.same_dir(e, expanded)
