"""B6: pools of accounts and ordered candidate lists."""

from __future__ import annotations

from . import errors as E
from .context import Context
from .errors import MultiAccountError
from .inputs import Inputs
from .ioerr import io_errors
from .homes import known, refused
from .limits import is_available, other_logins_first
from .paths import is_valid_name


def members(ctx: Context, pool: str) -> list[str]:
    if not is_valid_name(pool):
        raise MultiAccountError(E.INVALID_NAME, f"invalid pool name {pool!r}")
    ctx.require_listed(ctx.name_dirs())  # a list of members cannot say that one is missing
    for e in ctx.entries():
        if e.state == "ok":
            sf = ctx.spec_file(e)
            if sf.kind == "invalid":
                raise MultiAccountError(E.SPEC_FILE_INVALID, "invalid spec file", sf.path)
    found: list[tuple[int, str]] = []
    for e in ctx.primaries():
        data = ctx.spec_file(e).data
        if data is not None and data.get("pool") == pool:
            found.append((-int(data.get("priority", 0)), e.name))
    return [n for _, n in sorted(found)]


def first_available(ctx: Context, names: list[str], model: str | None) -> str | None:
    """The first member that is free of limits and is not refused (see `refused`)."""
    return next((n for n in names if not refused(ctx, ctx.gate(n)) and is_available(ctx, n, model)), None)


def _usable(ctx: Context, ref: str) -> bool:
    """Whether a reference leads to one home that can be used now: it exists, its spec file is not invalid, and the
    login it is meant for has not been replaced by another."""
    try:
        return not refused(ctx, ctx.gate(ref))
    except MultiAccountError:
        return False


def _first_usable_available(ctx: Context, refs: list[str], model: str | None) -> str | None:
    return next((r for r in refs if _usable(ctx, r) and is_available(ctx, known(ctx, r), model)), None)


def _rotation(order: list[str], current: str) -> list[str]:
    """Entries after `current`, then those up to and including it (all when not present)."""
    if current in order:
        i = order.index(current)
        return order[i + 1:] + order[: i + 1]
    return order


@io_errors
def pick(inp: Inputs, pool: str, model: str | None = None) -> str | None:
    """The available member with the highest priority (ties by name), or None."""
    ctx = Context(inp)
    return first_available(ctx, members(ctx, pool), model)


@io_errors
def next_in_pool(inp: Inputs, pool: str, current: str, model: str | None = None) -> str | None:
    """The next available member after `current` in pick order, wrapping; None if none."""
    ctx = Context(inp)
    order = members(ctx, pool)
    try:
        entry = ctx.gate(current)
    except MultiAccountError:
        pass
    else:
        if entry.representative is not None and current not in order:
            current = entry.representative.name
    return first_available(ctx, other_logins_first(ctx, _rotation(order, current), current), model)


def _check_all(ctx: Context, candidates: list[str]) -> None:
    """Every candidate must be a reference (`INVALID_NAME`). One that leads to no usable home is skipped."""
    for ref in candidates:
        ctx.check_reference(ref)


@io_errors
def pick_from(inp: Inputs, candidates: list[str], model: str | None = None) -> str | None:
    """The first available account of an ordered list (normally `Resolution.candidates`).

    Candidates that are not usable accounts are skipped, not errors, and so is a home where another account
    is signed in than the one it is meant for, or whose spec file is invalid; one that is not a reference is
    `INVALID_NAME`.
    """
    ctx = Context(inp)
    _check_all(ctx, candidates)
    return _first_usable_available(ctx, list(candidates), model)


@io_errors
def next_from(inp: Inputs, candidates: list[str], current: str, model: str | None = None) -> str | None:
    """The next available account after `current` in an ordered list, wrapping; None if none.

    An alias group counts as one account: candidates that are the same account as `current` are
    tried last, and only once. Those with the login of `current` come after all others.
    """
    ctx = Context(inp)
    _check_all(ctx, candidates)
    for ref in (current, *candidates):  # every one is compared with current, so none may be left unknown
        try:
            ctx.gate(ref)  # one that cannot be followed is IO_ERROR, any other failure is found again below
        except MultiAccountError:
            pass

    def same(c: str) -> bool:
        return c == current or ctx.same_account(known(ctx, c), known(ctx, current))

    pos = next((i for i, c in enumerate(candidates) if same(c)), None)
    if pos is None:
        order = list(candidates)
    else:
        order = [c for c in [*candidates[pos + 1:], *candidates[:pos]] if not same(c)] + [candidates[pos]]
    return _first_usable_available(ctx, other_logins_first(ctx, order, current), model)


@io_errors
def pool_members(inp: Inputs, pool: str) -> list[str]:
    """Members of `pool` in `pick` order, without looking at availability."""
    return members(Context(inp), pool)
