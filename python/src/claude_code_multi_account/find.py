"""B4: where a session is, which account goes on with it, and in which directory."""

from __future__ import annotations

import os
from dataclasses import replace

from . import errors as E
from .context import Context
from .detect import _checked_dir, _login, _still_overridden_by, account_in, detect_quick, detected, stated
from .discover import chosen
from .errors import MultiAccountError
from .inputs import Inputs
from .ioerr import io_errors
from .locate import Located, locate_unread, transcript_cwd
from .models import Detected, DetectedAccount, FoundSession, SessionCopy
from .sessionref import SESSION_ID_RE, parse_session_ref


def _bytewise(paths: list[str]) -> list[str]:
    return sorted(set(paths), key=lambda p: p.encode("utf-8", "surrogatepass"))


def _unseen(ctx: Context, found: Detected) -> list[str]:
    """The paths at which there may be an account that `detect` could not look into. What is gone holds nothing."""
    out: list[str] = []
    for w in found.warnings:
        if w.path and (
            w.code == E.LISTING_FAILED
            or w.code == E.CONFIG_DIR_MISSING and (not ctx.P.is_abs(w.path) or ctx.presence(w.path) != "gone")
        ):
            out.append(w.path)
    return out + [a.config_dir for a in found.unavailable if a.state != "gone"]


def _not_seen(session_id: str, path: str) -> MultiAccountError:
    return MultiAccountError(E.IO_ERROR, f"session {session_id!r} was not found, and this cannot be read: {path}", path)


@io_errors
def find_session(
    inp: Inputs, id: str, last_on: str | os.PathLike[str] | None = None, logins: bool = True
) -> FoundSession | None:
    """Where a session is and which account goes on with it (B4). `id` is a session id, or `<account>:<id>`, where the
    account is binding: without the session there it is `SESSION_NOT_FOUND`. For an id alone it is the account of
    `last_on`, the `config_dir` that the session last ran on when you stored it, then the one with the newest copy, and
    of equally new ones the account of this process and then `default`.

    None when no account that `detect` lists has the session. When `last_on` cannot be read it is
    `ACCOUNT_UNAVAILABLE`, since the copies that can be may be older. A `last_on` that is gone, or does not have the
    session any more, is passed over. When the session is not found and something could not be read, it is `IO_ERROR`.

    Run `claude --resume <id>` in `session.cwd`, with the `launch_env` of `account`. Only the transcript of the answer
    is opened, and read until the first line that names its directory. With `logins=False`, `login` and
    `overridden_by` of the accounts are None.
    """
    front: str | None = None
    if isinstance(id, str) and ":" in id:
        ref = parse_session_ref(id)
        front, session_id = ref.account, ref.session_id
    elif isinstance(id, str) and SESSION_ID_RE.fullmatch(id) is not None:
        session_id = id
    else:
        raise MultiAccountError(E.INVALID_SESSION_ID, f"invalid session id {id!r}")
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
    elif stored:
        account = stated(ctx, account_in(ctx, stored, found))
        if account.state == "unreadable":
            message = f"the session last ran on {account.label}, which cannot be read now"
            raise MultiAccountError(E.ACCOUNT_UNAVAILABLE, message, account.config_dir)
        # a path over ~/.claude that is a link says nothing about an account that has a path of its own
        moved = ctx.can_move(stored) and (account.home is not None or not ctx.can_move(account.config_dir))
        if account.state == "ok" and not moved:
            last = index(replace(account, state=None))  # as in the accounts of detect

    hits: list[tuple[int, Located]] = []
    unread: list[list[str]] = []
    for i, a in enumerate(accounts):
        entries, closed = locate_unread(ctx, session_id, [(a.name, a.home, a.config_dir)], scan=False, links=True)
        unread.append(closed)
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
            if closed := _bytewise([p for i in bound for p in unread[i]]):
                raise _not_seen(session_id, closed[0])
            raise MultiAccountError(E.SESSION_NOT_FOUND, f"session {session_id!r} is not in the account {front}")
        if len(hits) > 1 and taken(hits[1][0]):
            raise MultiAccountError(E.REFERENCE_AMBIGUOUS, f"session {session_id!r} is in several homes of {front}")
    elif last is not None and not has and unread[last]:
        message = f"the session last ran on {accounts[last].label}, where this cannot be read now"
        raise MultiAccountError(E.ACCOUNT_UNAVAILABLE, message, _bytewise(unread[last])[0])
    everything = _bytewise([p for paths in unread for p in paths] + _unseen(ctx, found))
    if not hits:
        if everything:
            raise _not_seen(session_id, everything[0])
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
    return FoundSession(first.account, replace(first.session, cwd=cwd), copies[1:], everything)
