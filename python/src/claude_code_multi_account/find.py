"""B4: where a session is, which account goes on with it, and in which directory."""

from __future__ import annotations

import os
from dataclasses import replace
from types import EllipsisType

from . import errors as E
from .authvars import redirect_warnings
from .context import Context
from .detect import _checked_dir, _login, _still_overridden_by, account_in, detect_quick, detected, stated
from .discover import chosen
from .errors import MultiAccountError
from .inputs import Inputs
from .ioerr import io_errors
from .locate import Located, locate_unread, transcript_cwd
from .models import Detected, DetectedAccount, FoundSession, SessionCopy, SpecWarning, UnreadPath
from .place import AccountArg, require_place
from .sessionref import SESSION_ID_RE, parse_session_ref


# in the order in which one goes before another for the same path
_UNREAD_CODES = (E.ACCOUNT_UNAVAILABLE, E.CONFIG_DIR_MISSING, E.LISTING_FAILED, E.IO_ERROR, E.CONFIG_DIR_REDIRECTED)


def _bytes_of(path: str) -> bytes:
    return path.encode("utf-8", "surrogatepass")


def _each_once(unread: list[UnreadPath]) -> list[UnreadPath]:
    """Sorted by path, each path once, with the first code that fits."""
    out: dict[str, UnreadPath] = {}
    for u in sorted(unread, key=lambda u: (_bytes_of(u.path), _UNREAD_CODES.index(u.code))):
        out.setdefault(u.path, u)
    return list(out.values())


def _unseen(ctx: Context, found: Detected) -> list[UnreadPath]:
    """The paths at which there may be an account that `detect` could not look into. What is gone holds nothing."""
    out: list[UnreadPath] = []
    for w in found.warnings:
        if w.path and (
            w.code == E.LISTING_FAILED
            or w.code == E.CONFIG_DIR_MISSING and (not ctx.P.is_abs(w.path) or ctx.presence(w.path) != "gone")
        ):
            out.append(UnreadPath(w.path, w.code))
    return out + [UnreadPath(a.config_dir, E.ACCOUNT_UNAVAILABLE) for a in found.unavailable if a.state != "gone"]


def _not_seen(session_id: str, path: str) -> MultiAccountError:
    return MultiAccountError(E.IO_ERROR, f"session {session_id!r} was not found, and this cannot be read: {path}", path)


def _sent_away(ctx: Context, account: DetectedAccount) -> SpecWarning | None:
    """The warning of an account whose settings send its sessions elsewhere."""
    return next(iter(redirect_warnings(ctx, account.config_dir)), None)


def _stays_here(ctx: Context, account: DetectedAccount) -> None:
    """An error for an account whose settings send its sessions elsewhere: `claude --resume` does not look in it."""
    if (away := _sent_away(ctx, account)) is not None:
        where = "another directory" if away.target is None else away.target
        message = f"{account.label}: {away.path} sends the sessions of this account to {where}"
        raise MultiAccountError(E.CONFIG_DIR_REDIRECTED, message, away.path, away.target)


@io_errors
def find_session(
    inp: Inputs,
    id: str,
    last_on: str | os.PathLike[str] | None = None,
    on: AccountArg | EllipsisType = ...,
    logins: bool = True,
) -> FoundSession | None:
    """Where a session is and which account goes on with it (B4). `id` is a session id, or `<account>:<id>`, and `on`
    a reference or an account object: either of the two binds to that account, and without the session there it is
    `SESSION_NOT_FOUND`. Leave `on` out, or give it as `""`, when the user chose no account: `None` is no account,
    such as a `current` of `detect` that is None, and is `ACCOUNT_NOT_FOUND`. For an id alone it is the account of
    `last_on`, the `config_dir` that the session last ran on when you stored it, then the one with the newest copy, and
    of equally new ones the account of this process and then `default`.

    An account whose settings send its sessions elsewhere is never the answer, since `claude --resume` does not look
    there. For a binding account, or that of `last_on`, it is `CONFIG_DIR_REDIRECTED`, and so it is when the session
    is not found and nothing else was left out. The sessions are in `target` of the error: call this again with that
    as `last_on`, and then start the account with the settings in the `cwd` that it gives, not the account that it
    gives.

    None when no account that `detect` lists has the session. When `last_on` cannot be read it is
    `ACCOUNT_UNAVAILABLE`, since the copies that can be may be older. A `last_on` that is gone, or does not have the
    session any more, is passed over. When the session is not found and something could not be read, it is `IO_ERROR`.

    When `status` is live or unknown, the session runs or may run: ask the user before anything else. Then
    `organizations_of` says whether to ask before the account goes on with it, and how it is resumed. Only the
    transcript of the answer is opened, and read until the first line that names its directory. With `logins=False`,
    `login` and `overridden_by` of the accounts are None.
    """
    front: str | None = None
    if isinstance(id, str) and ":" in id:
        ref = parse_session_ref(id)
        front, session_id = ref.account, ref.session_id
    elif isinstance(id, str) and SESSION_ID_RE.fullmatch(id) is not None:
        session_id = id
    else:
        raise MultiAccountError(E.INVALID_SESSION_ID, f"invalid session id {id!r}")
    given = not (on is ... or isinstance(on, str) and not on)
    if given and front is not None:
        raise MultiAccountError(E.INVALID_ENTRY, f"the account of session {session_id!r} is given twice")
    if given and isinstance(on, str):
        front = on
    ctx = Context(inp)
    stored = "" if last_on is None else os.fspath(last_on)
    if stored:
        _checked_dir(ctx, stored)
    ctx.no_logins = True
    found = detect_quick(ctx)
    accounts = list(found.accounts)

    def index(account: DetectedAccount) -> int:
        """That of its entry, which is made when there is none."""
        for i, a in enumerate(accounts):
            if a.key == account.key or ctx.same_dir(a.config_dir, account.config_dir):
                return i
        accounts.append(account)
        return len(accounts) - 1

    bound: list[int] = []
    last: int | None = None
    if front is not None:
        bound = [index(detected(ctx, e)) for e in chosen(ctx, [front])]
    elif given and not isinstance(on, (str, EllipsisType)):
        place = require_place(on)
        account = stated(ctx, account_in(ctx, _checked_dir(ctx, place.config_dir), found))
        front = account.label
        if account.state == "unreadable":
            message = f"{account.label} cannot be read now: {account.config_dir}"
            raise MultiAccountError(E.ACCOUNT_UNAVAILABLE, message, account.config_dir)
        if account.state == "gone":
            raise MultiAccountError(E.SESSION_NOT_FOUND, f"session {session_id!r} is not in the account {front}")
        bound = [index(replace(account, state=None))]  # as in the accounts of detect
    elif stored:
        account = stated(ctx, account_in(ctx, stored, found))
        if account.state == "unreadable":
            message = f"the session last ran on {account.label}, which cannot be read now: {account.config_dir}"
            raise MultiAccountError(E.ACCOUNT_UNAVAILABLE, message, account.config_dir)
        # a path over ~/.claude that is a link says nothing about an account that has a path of its own
        moved = ctx.can_move(stored) and (account.home is not None or not ctx.can_move(account.config_dir))
        if account.state == "ok" and not moved:
            _stays_here(ctx, account)
            last = index(replace(account, state=None))

    def looked_in(directory: str | None) -> bool:
        """Whether a directory, as settings name it, is that of an account that is searched."""
        if directory is None or not ctx.P.is_abs(directory):
            return False
        key = ctx.key(directory)
        return any(
            _sent_away(ctx, a) is None and (key == a.key or ctx.same_dir(directory, a.config_dir)) for a in accounts
        )

    hits: list[tuple[int, Located]] = []
    unread: list[list[str]] = []
    everything = _unseen(ctx, found)
    for i, a in enumerate(accounts):
        if (away := _sent_away(ctx, a)) is not None:  # a copy in it is from before the setting
            unread.append([])
            if away.path is not None and not looked_in(away.target):
                everything.append(UnreadPath(away.path, E.CONFIG_DIR_REDIRECTED))
            continue
        entries, closed = locate_unread(ctx, session_id, [(a.name, a.home, a.config_dir)], scan=False, links=True)
        unread.append(closed)
        everything += [UnreadPath(p, E.IO_ERROR) for p in closed]
        if entries:
            hits.append((i, entries[0]))

    current = found.current.key if found.current is not None else None
    default = found.default.key if found.default is not None else None

    def taken(i: int) -> bool:
        return i == last or i in bound

    def order(hit: tuple[int, Located]) -> tuple[bool, int, bool, bool, bool, str, str]:
        i, x = hit
        a = accounts[i]
        return not taken(i), -x.ms, a.key != current, a.key != default, a.name is None, a.name or "", a.config_dir

    hits.sort(key=order)
    has = bool(hits) and taken(hits[0][0])
    if front is not None:
        if not has:
            homes = sorted(set(bound))  # the order of `accounts` of detect, and then of those that are not in it
            for i in homes:
                _stays_here(ctx, accounts[i])
            for i in homes:
                if unread[i]:
                    raise _not_seen(session_id, min(unread[i], key=_bytes_of))
            raise MultiAccountError(E.SESSION_NOT_FOUND, f"session {session_id!r} is not in the account {front}")
        if len(hits) > 1 and taken(hits[1][0]):
            raise MultiAccountError(E.REFERENCE_AMBIGUOUS, f"session {session_id!r} is in several homes of {front}")
    elif last is not None and not has and unread[last]:
        path = min(unread[last], key=_bytes_of)
        message = f"the session last ran on {accounts[last].label}, where this cannot be read now: {path}"
        raise MultiAccountError(E.ACCOUNT_UNAVAILABLE, message, path)
    everything = _each_once(everything)
    if not hits:
        for u in everything:
            if u.code != E.CONFIG_DIR_REDIRECTED:
                raise _not_seen(session_id, u.path)
        for a in accounts if everything else []:
            if (away := _sent_away(ctx, a)) is not None and away.path == everything[0].path:
                _stays_here(ctx, a)
        return None

    ctx.no_logins = not logins
    copies = [
        SessionCopy(
            replace(accounts[i], login=_login(ctx, accounts[i].global_config), overridden_by=_still_overridden_by(ctx, accounts[i].config_dir)),
            x.loc,
        )
        for i, x in hits
    ]
    first = copies[0]
    cwd = transcript_cwd(ctx, first.session.transcript_path, first.session.slug)
    states = {x.loc.status for _, x in hits}
    if any(x.records_unread for _, x in hits):
        states.add("unknown")
    status = next((s for s in ("live", "unknown", "dead") if s in states), "none")
    return FoundSession(session_id, first.account, replace(first.session, cwd=cwd), status, copies[1:], everything)
