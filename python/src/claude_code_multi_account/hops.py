"""B8: hops between accounts: plan and perform one, read the records, walk a session's ancestry."""

from __future__ import annotations

import json
import re
from typing import Any

from . import errors as E
from .authvars import redirect_warnings
from .statedir import mkdir_state
from .context import Context, Entry
from .env import login_may_be_replaced
from .errors import MultiAccountError
from .fs import FsError
from .handover import (
    can_replace,
    fast_forward_state,
    handover_session,
    looks_at,
    session_not_found,
    source_blocked,
    survey,
    target_blocked,
    transcript_paths,
    unpaired,
)
from .homes import names_of_home
from .identity import identity
from .loginid import login_of
from .inputs import Inputs
from .ioerr import io_errors
from .jsonio import parse_json
from .locate import locate_in
from .models import Ancestor, MovePlan, MoveResult, Resume, SessionLocation, SessionRef
from .osdirs import os_dirs
from .references import valid_home_id
from .sessions import status_for
from .sessionref import SESSION_ID_RE, parse_session_ref
from .timeutil import format_time

HOP_FILE_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z-[1-9][0-9]*\.json")
MAX_STEPS = 1000


def _representative(ctx: Context, name: str) -> str:
    e = ctx.entry(name)
    return e.representative.name if e is not None and e.representative is not None else name


def _home_of_session(ctx: Context, r: SessionRef, move: bool) -> SessionRef:
    """The account of a session reference as a name. An account that is signed in at several homes means the one
    that holds the session. With `move` it must not have a newer one behind a link in another home."""
    homes = ctx.lookup(r.account)
    if len(homes) > 1:
        holding: list[Entry] = []
        have: list[str] = []
        for e in homes:
            entries = locate_in(ctx, r.session_id, only=e.name)
            if entries:
                holding.append(e)
            have += [location.transcript_path for location, _ in entries]
        if len(holding) > 1:
            names = ", ".join(e.name for e in holding)
            raise MultiAccountError(E.REFERENCE_AMBIGUOUS, f"session {r.session_id!r} is in several homes of {r.account}: {names}")
        if move:
            _any_blocked(ctx, r.session_id, homes, have)
        if not holding:
            raise session_not_found(r.session_id, r.account)
        homes = holding
    return SessionRef(homes[0].name, r.session_id)


def _any_blocked(ctx: Context, session_id: str, homes: list[Entry], have: list[str]) -> None:
    """`source_blocked` for several homes: a session behind a link before a home where that cannot be seen."""
    closed: MultiAccountError | None = None
    looks = looks_at(ctx, have)
    for e in homes:
        try:
            source_blocked(ctx, session_id, e.name, e.dir, looks)
        except MultiAccountError as error:
            if error.code == E.SOURCE_BLOCKED:
                raise
            closed = closed or error
    if closed is not None:
        raise closed


def _record_name(ctx: Context, name: str) -> str:
    """The name records of a managed home are compared by: its first one, since any of them may have been written.
    Another account goes by the name as given."""
    if ctx.is_follower(name):  # what it meant when it was written is not known
        return name
    e = ctx.entry(name)
    return _representative(ctx, name) if e is not None and e.home is not None and name != "default" else name


def _record_ref(ctx: Context, r: SessionRef) -> SessionRef:
    """`_home_of_session` for reading records, whose accounts may be gone: then it is the reference as given."""
    try:
        named = _home_of_session(ctx, r, False)
    except MultiAccountError as e:
        if e.code in (E.REFERENCE_AMBIGUOUS, E.IO_ERROR):
            raise
        return r
    return SessionRef(_record_name(ctx, named.account), r.session_id)


def _plan(ctx: Context, inp: Inputs, ref: str, to: str) -> tuple[MovePlan, SessionRef, SessionLocation, str, Any]:
    """The checks shared by `plan_move` and `move_session`: (plan, the reference with its account as a name, source
    entry, representative of `to`, identity of `to`)."""
    r = _home_of_session(ctx, parse_session_ref(ref), True)
    to = ctx.gate(to).name
    if ctx.same_account(r.account, to):
        raise MultiAccountError(E.SAME_ACCOUNT, f"{r.account!r} and {to!r} are the same account")
    sv = survey(ctx, r.session_id, ctx.config_home(r.account), ctx.config_home(to))
    entries = locate_in(ctx, r.session_id, only=_representative(ctx, r.account))
    looks = looks_at(ctx, transcript_paths(ctx, sv.src, r.session_id))
    source_blocked(ctx, r.session_id, r.account, sv.src.root, looks, to, sv.dst.root)
    if not entries:
        raise session_not_found(r.session_id, r.account)
    source = entries[0][0]
    dst = ctx.config_home(to)
    if unpaired(sv, r.session_id) is None:  # else that comes first, and `target_holds` says it
        target_blocked(ctx, r.session_id, to, sv)
    holds, _ = fast_forward_state(ctx, r.session_id, sv)
    if holds == "prefix":
        can_replace(ctx, sv)
    ident = identity(inp, to)
    from_login = login_of(source.owner.account_uuid, source.owner.organization_uuid) if source.owner is not None else None
    to_login = login_of(ident.account_uuid, ident.organization_uuid) if ident is not None else None
    differ: bool | str = "unknown" if from_login is None or to_login is None else from_login != to_login
    orgs = list(source.orgs_seen or [])
    if source.owner is not None and source.owner.organization_uuid is not None:
        orgs.append(source.owner.organization_uuid)
    to_org = ident.organization_uuid if ident is not None else None
    crosses: bool | str = "unknown" if to_org is None or not orgs else any(o != to_org for o in orgs)
    # the content goes to the organization of whatever replaces the login, which nobody knows;
    # settings that send the sessions elsewhere take the credentials from there
    if crosses is False and (login_may_be_replaced(ctx, dst) or redirect_warnings(ctx, dst)):
        crosses = "unknown"
    args = ["--resume", r.session_id]
    if differ is not False:
        args.append("--allow-account-switch")
    source_status = status_for(ctx, ctx.config_home(r.account), r.session_id)
    target_status = status_for(ctx, dst, r.session_id)
    plan = MovePlan(source_status, target_status, holds, differ, crosses, Resume(source.cwd, args))
    return plan, r, source, _representative(ctx, to), ident


def _write_hop(ctx: Context, inp: Inputs, hop: dict[str, Any], at: str) -> None:
    state = os_dirs(inp).state
    hops = ctx.P.join(state, "hops")
    mkdir_state(ctx, hops, state, hops)
    data = (json.dumps(hop, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8", "backslashreplace")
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
    `SAME_ACCOUNT`, then every error that `move_session` would give before it writes. Only what the plan can say itself
    is no error: `SESSION_LIVE` is in `source_status` and `target_status`, `SESSION_DIVERGED` and `SESSION_EXISTS` are
    in `target_holds`.
    """
    return _plan(Context(inp), inp, ref, to)[0]


@io_errors
def move_session(inp: Inputs, ref: str, to: str, force: bool = False) -> MoveResult:
    """Hop `ref` to account `to` (B8): the checks of `plan_move`, then `handover_session` with
    `fast_forward` and `force` (so `SESSION_LIVE` and `SESSION_DIVERGED` apply), then a hop record in
    `<state>/hops/`. Returns `{hop, copied, skipped, resume}`, and `kept` as `handover_session` has it; `hop` is the record
    as written."""
    ctx = Context(inp)
    plan, parsed, source, to_rep, ident = _plan(ctx, inp, ref, to)
    session_id = parsed.session_id
    at = format_time(ctx.now())  # before the copy: no clock must not leave a copy without a record
    result = handover_session(inp, session_id, parsed.account, to_rep, force=force, fast_forward=True)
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
            "organizationUuid": ident.organization_uuid if ident is not None else None,
        },
    }
    for end, home in ((hop["from"], source.home), (hop["to"], ctx.gate(to_rep).home)):
        if home is not None:
            end["home"] = home
    _write_hop(ctx, inp, hop, at)
    return MoveResult(hop, result.copied, result.skipped, plan.resume, result.kept)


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


def _end_of(ctx: Context, hop: dict[str, Any], side: str) -> tuple[str, str]:
    """The session of one side of a record. A recorded home finds the account under its present name, so that a
    rename loses nothing."""
    end = hop[side]
    home = end.get("home")
    if valid_home_id(home):
        names = names_of_home(ctx, home)
        return (names[0] if names else home), end["sessionId"]
    return _record_name(ctx, end["account"]), end["sessionId"]


@io_errors
def hops_of(inp: Inputs, ref: str) -> list[dict[str, Any]]:
    """The hop records that start or end at `ref`, sorted by file name, each with `file` added (B8)."""
    ctx = Context(inp)
    r = _record_ref(ctx, parse_session_ref(ref))
    return [h for h in _all_hops(ctx, inp) if any(_end_of(ctx, h, k) == (r.account, r.session_id) for k in ("from", "to"))]


@io_errors
def ancestors(inp: Inputs, ref: str) -> list[Ancestor]:
    """Walk back from `ref`, oldest first (B8). The parent of a session is the `from` of the last
    hop record that ends at it and sorts before the hop the walk arrived through (`via: "switch"`; a
    round trip is walked back through both hops), else the first other session id in the first
    `derived-from` line of its account's newest transcript. The last entry is `ref`."""
    ctx = Context(inp)
    r = _record_ref(ctx, parse_session_ref(ref))
    # per session, (hop file name, from) of every hop that ends at it, in file name order
    hops_into: dict[tuple[str, str], list[tuple[str, tuple[str, str]]]] = {}
    for h in _all_hops(ctx, inp):
        hops_into.setdefault(_end_of(ctx, h, "to"), []).append((h["file"], _end_of(ctx, h, "from")))
    cache: dict[tuple[str, str], list[tuple[SessionLocation, list[object] | None]]] = {}

    def lookup(key: tuple[str, str]) -> list[tuple[SessionLocation, list[object] | None]]:
        if key not in cache:
            ok = SESSION_ID_RE.fullmatch(key[1]) is not None
            cache[key] = locate_in(ctx, key[1], only=key[0]) if ok else []
        return cache[key]

    def derived_parent(key: tuple[str, str]) -> tuple[str, str | None] | None:
        entries = lookup(key)
        for item in (entries[0][1] if entries else None) or []:
            if not isinstance(item, dict):
                continue
            sid = item.get("id")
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
        via: str | None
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
