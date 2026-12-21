"""B8: hops between accounts: plan and perform one, read the records, walk a session's ancestry."""

from __future__ import annotations

import json
import re
from typing import Any

from . import errors as E
from .context import Context
from .errors import MultiAccountError
from .fs import FsError
from .handover import fast_forward_state, handover_session, survey
from .identity import identity
from .inputs import Inputs
from .ioerr import io_errors
from .jsonio import parse_json
from .locate import locate_in
from .models import Ancestor, MovePlan, MoveResult, Resume, SessionLocation
from .osdirs import os_dirs
from .sessions import live_sessions_in
from .sessionref import SESSION_ID_RE, parse_session_ref
from .timeutil import format_time

HOP_FILE_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z-[1-9][0-9]*\.json")
MAX_STEPS = 1000


def _representative(ctx: Context, name: str) -> str:
    e = ctx.entry(name)
    return e.representative.name if e is not None and e.representative is not None else name


def _plan(ctx: Context, inp: Inputs, ref: str, to: str) -> tuple[MovePlan, SessionLocation, str, Any]:
    """The checks shared by `plan_move` and `move_session`: (plan, source entry, representative of `to`, identity of `to`)."""
    r = parse_session_ref(ref)
    ctx.gate(r.account)
    ctx.gate(to)
    if ctx.same_account(r.account, to):
        raise MultiAccountError(E.SAME_ACCOUNT, f"{r.account!r} and {to!r} are the same account")
    entries = locate_in(ctx, r.session_id, only=_representative(ctx, r.account))
    if not entries:
        raise MultiAccountError(E.SESSION_NOT_FOUND, f"no session {r.session_id!r} in {r.account!r}")
    source = entries[0][0]
    src, dst = ctx.config_home(r.account), ctx.config_home(to)
    sv = survey(ctx, r.session_id, src, dst)
    holds, _ = fast_forward_state(ctx, r.session_id, src, dst, sv.src_slugs, sv.existing)
    ident = identity(inp, to)
    from_uuid = source.owner.account_uuid if source.owner is not None else None
    to_uuid = ident.account_uuid if ident is not None else None
    differ: bool | str = "unknown" if from_uuid is None or to_uuid is None else from_uuid != to_uuid
    orgs = list(source.orgs_seen)
    if source.owner is not None and source.owner.organization_uuid is not None:
        orgs.append(source.owner.organization_uuid)
    to_org = ident.org_uuid if ident is not None else None
    crosses: bool | str = "unknown" if to_org is None or not orgs else any(o != to_org for o in orgs)
    args = ["--resume", r.session_id]
    if differ is not False:
        args.append("--allow-account-switch")
    to_states = {x.status for x in live_sessions_in(ctx, to) if x.session_id == r.session_id}
    target_status = next((x for x in ("live", "unknown", "dead") if x in to_states), "none")
    plan = MovePlan(source.status, target_status, holds, differ, crosses, Resume(source.cwd, args))
    return plan, source, _representative(ctx, to), ident


def _mkdirs(ctx: Context, path: str, state: str, hops: str) -> None:
    """Create `path` with mode 0700, and missing parents that are inside home (or the state
    and hops directories themselves). Any other missing parent makes `mkdir` fail."""
    try:
        ctx.fs.lstat(path)
        return
    except FsError:
        pass
    parent = ctx.P.parent(path)
    if parent is not None and (parent in (state, hops) or _inside_home(ctx, parent)):
        _mkdirs(ctx, parent, state, hops)
    try:
        ctx.fs.mkdir(path, 0o700)
    except FsError as e:
        if e.code != "EEXIST":
            raise


def _inside_home(ctx: Context, path: str) -> bool:
    home = ctx.P.join(ctx.home)
    return path.startswith(home.rstrip(ctx.P.sep) + ctx.P.sep)


def _write_hop(ctx: Context, inp: Inputs, hop: dict[str, Any], at: str) -> None:
    state = os_dirs(inp).state
    hops = ctx.P.join(state, "hops")
    _mkdirs(ctx, hops, state, hops)
    data = (json.dumps(hop, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
    stamp = at.replace("-", "").replace(":", "")
    n = 1
    while True:
        try:
            ctx.fs.write_new(ctx.P.join(hops, f"{stamp}-{n}.json"), data, 0o600)
            return
        except FsError as e:
            if e.code != "EEXIST":
                raise
            n += 1


@io_errors
def plan_move(inp: Inputs, ref: str, to: str) -> MovePlan:
    """Describe a hop of `ref` to account `to` without changing anything (B8).

    Errors in order: `INVALID_SESSION_REF`, the account gate for the ref's account then `to`,
    `SAME_ACCOUNT`, `SESSION_NOT_FOUND` (the source account holds no `<id>.jsonl`). Liveness is
    reported in `source_status`, never refused.
    """
    return _plan(Context(inp), inp, ref, to)[0]


@io_errors
def move_session(inp: Inputs, ref: str, to: str, force: bool = False) -> MoveResult:
    """Hop `ref` to account `to` (B8): the checks of `plan_move`, then `handover_session` with
    `fast_forward` and `force` (so `SESSION_LIVE` and `SESSION_DIVERGED` apply), then a hop record in
    `<state>/hops/`. Returns `{hop, copied, skipped, resume}`; `hop` is the record as written."""
    ctx = Context(inp)
    plan, source, to_rep, ident = _plan(ctx, inp, ref, to)
    parsed = parse_session_ref(ref)
    session_id = parsed.session_id
    at = format_time(ctx.now())  # before the copy: no clock must not leave a copy without a record
    result = handover_session(inp, session_id, parsed.account, to, force=force, fast_forward=True)
    owner = source.owner
    hop: dict[str, Any] = {
        "version": 1,
        "via": "switch",
        "at": at,
        "from": {
            "account": source.account,
            "sessionId": session_id,
            "accountUuid": owner.account_uuid if owner is not None else None,
            "organizationUuid": owner.organization_uuid if owner is not None else None,
        },
        "to": {
            "account": to_rep,
            "sessionId": session_id,
            "accountUuid": ident.account_uuid if ident is not None else None,
            "organizationUuid": ident.org_uuid if ident is not None else None,
        },
    }
    _write_hop(ctx, inp, hop, at)
    return MoveResult(hop, result.copied, result.skipped, plan.resume)


def _is_end(x: object) -> bool:
    return isinstance(x, dict) and isinstance(x.get("account"), str) and isinstance(x.get("sessionId"), str)


def _all_hops(ctx: Context, inp: Inputs) -> list[dict[str, Any]]:
    """Every valid hop record, each with `file`, sorted by file name bytewise."""
    directory = ctx.P.join(os_dirs(inp).state, "hops")
    try:
        names = ctx.fs.readdir(directory)
    except FsError as e:
        if e.code in ("ENOENT", "ENOTDIR"):
            return []
        raise
    out: list[dict[str, Any]] = []
    for name in sorted(n for n in names if HOP_FILE_RE.fullmatch(n)):
        try:
            data = ctx.fs.read_file(ctx.P.join(directory, name))
        except FsError as e:
            if e.code == "ENOENT":
                continue
            raise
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


@io_errors
def hops_of(inp: Inputs, ref: str) -> list[dict[str, Any]]:
    """The hop records that start or end at `ref`, sorted by file name, each with `file` added (B8)."""
    r = parse_session_ref(ref)
    ctx = Context(inp)
    return [
        h
        for h in _all_hops(ctx, inp)
        if any(h[k]["account"] == r.account and h[k]["sessionId"] == r.session_id for k in ("from", "to"))
    ]


@io_errors
def ancestors(inp: Inputs, ref: str) -> list[Ancestor]:
    """Walk back from `ref`, oldest first (B8). The parent of a session is the `from` of the last
    hop record that ends at it and sorts before the hop the walk arrived through (`via: "switch"`; a
    round trip is walked back through both hops), else the first other session id in the first
    `derived-from` line of its account's newest transcript. The last entry is `ref`."""
    r = parse_session_ref(ref)
    ctx = Context(inp)
    # per session, (hop file name, from) of every hop that ends at it, in file name order
    hops_into: dict[tuple[str, str], list[tuple[str, tuple[str, str]]]] = {}
    for h in _all_hops(ctx, inp):
        hops_into.setdefault((h["to"]["account"], h["to"]["sessionId"]), []).append(
            (h["file"], (h["from"]["account"], h["from"]["sessionId"]))
        )
    cache: dict[tuple[str, str], list[tuple[SessionLocation, list[object] | None]]] = {}

    def lookup(key: tuple[str, str]) -> list[tuple[SessionLocation, list[object] | None]]:
        if key not in cache:
            ok = SESSION_ID_RE.fullmatch(key[1]) is not None
            cache[key] = locate_in(ctx, key[1], only=key[0]) if ok else []
        return cache[key]

    def derived_parent(key: tuple[str, str]) -> tuple[str, str | None] | None:
        entries = lookup(key)
        for item in (entries[0][1] if entries else None) or []:
            sid = item.get("id") if isinstance(item, dict) else None
            if isinstance(sid, str) and sid != key[1] and SESSION_ID_RE.fullmatch(sid) is not None:
                via = item.get("via")
                return sid, via if isinstance(via, str) else None
        return None

    # a step is bounded by the hop it arrived through ("" for the start and for derived-from steps)
    cur = (r.account, r.session_id)
    bound = ""
    chain: list[tuple[str, str]] = [cur]
    vias: list[str | None] = [None]  # vias[i]: how chain[i] continued from chain[i + 1]
    seen = {(cur, bound)}
    for _ in range(MAX_STEPS):
        hop = next(((f, frm) for f, frm in reversed(hops_into.get(cur, [])) if bound == "" or f < bound), None)
        if hop is not None:
            parent, via, pbound = hop[1], "switch", hop[0]
        else:
            d = derived_parent(cur)
            if d is None:
                break
            parent, via, pbound = (cur[0], d[0]), d[1], ""
        if (parent, pbound) in seen:
            break
        seen.add((parent, pbound))
        vias[-1] = via
        chain.append(parent)
        vias.append(None)
        cur, bound = parent, pbound
        if not lookup(cur):
            break
    out = [Ancestor(a, s, v, True) for (a, s), v in zip(chain, vias)]
    out[-1] = Ancestor(chain[-1][0], chain[-1][1], None, bool(lookup(chain[-1])))
    out.reverse()
    return out
