"""B1: how to start Claude Code in the working directory, and the environment with that change made."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from . import errors as E
from .authvars import redirect_warnings
from .context import Context
from .detect import detected, plain_claude
from .env import overridden_by
from .errors import MultiAccountError
from .homes import check_login, is_other_login, login_warnings
from .inputs import Inputs, ResolveOptions, platform_name
from .ioerr import io_errors
from .models import DetectedAccount, LaunchResult, SpecWarning, sort_warnings
from .paths import fold
from .pools import first_available, members
from .resolve import resolve_in

_UNCHANGED = ["CLAUDE_SECURESTORAGE_CONFIG_DIR"]


@io_errors
def launch_env(inp: Inputs, options: ResolveOptions | None = None) -> LaunchResult:
    """How to start Claude Code in the working directory: on the account that applies there (A4). Give the result to
    `apply_env`. With one account that is no change to speak of.

    Never start Claude Code when this raises: it would run on the wrong account.
    """
    opts = options or ResolveOptions()
    ctx = Context(inp)
    ctx.need_names = True
    ctx.no_logins = True  # a change to the environment needs none
    r = resolve_in(ctx, opts)
    account = r.account
    set_: dict[str, str] = {}
    unset = list(_UNCHANGED)
    candidates = list(r.candidates)
    overridden = list(r.overridden_by)
    warnings = [w for w in r.warnings if w.code != E.ENV_NOT_APPLIED]  # the change applies it

    def use(d: DetectedAccount) -> None:
        nonlocal account, set_, unset
        account, set_, unset = d.name, dict(d.launch_env.set), list(d.launch_env.unset)

    if r.source == "config-dir":
        if account == "default":
            account = plain_claude(ctx).name
    elif r.pool is not None:
        assert r.matched_path is not None
        candidates, d, warned = _from_pool(ctx, r.pool, r.matched_path)
        use(d)
        overridden = overridden_by(ctx, d.config_dir)
        warnings += warned
    elif account == "default":
        use(plain_claude(ctx))
        if r.source == "default" and not ctx.slot_managed():
            set_, unset = {}, list(_UNCHANGED)
            default = ctx.entries()[0]
            if any(e.name != "default" for e in ctx.counted()) and not ctx.counts(default):
                warnings.append(SpecWarning(E.DEFAULT_UNUSED))
    else:
        entry = ctx.entry(account or "")
        assert entry is not None
        use(detected(ctx, entry))
    if r.source == "default":
        for e in ctx.entries():
            if e.state != "ok":
                path = ctx.config_home(e.name) if e.name == "default" else ctx.entry_path(e.name)
                warnings.append(SpecWarning(E.ACCOUNT_UNAVAILABLE, path))
    if ctx.hook_dropped:
        for key in ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MULTI_ACCOUNT", "CLAUDE_CODE_MULTI_ACCOUNT_SOURCE"):
            if key not in set_ and key not in unset:
                unset.append(key)
        unset.sort()
    overridden = [k for k in overridden if k != "CLAUDE_SECURESTORAGE_CONFIG_DIR"]
    return LaunchResult(set_, unset, account, r.source, candidates, sort_warnings(warnings), overridden)


def _from_pool(ctx: Context, pool: str, marker: str) -> tuple[list[str], DetectedAccount, list[SpecWarning]]:
    """Picks a member as `pick` does. When all have run out it is the first one that is not signed in to another
    login than it is meant for. Gives the members, the account and the warnings `resolve` gives an account it is told
    to use."""
    ctx.claims_known()
    names = members(ctx, pool)
    ctx.now()  # a clock is needed, also for a pool without members
    picked = first_available(ctx, names, None)
    if picked is None:
        picked = next((n for n in names if not is_other_login(ctx, ctx.gate(n))), None)
        if picked is None:
            raise MultiAccountError(E.ACCOUNT_NOT_FOUND, f"no account of the pool {pool!r} can be used", marker)
    entry = ctx.gate(picked)
    d = plain_claude(ctx) if picked == "default" else detected(ctx, entry)
    warnings = [SpecWarning(E.RESERVED_NAME)] if picked != "default" and picked in ctx.reserved else []
    warnings += login_warnings(check_login(ctx, entry, ctx.global_config_path(picked)))
    warnings += redirect_warnings(ctx, d.config_dir)
    return names, d, warnings


class EnvChange(Protocol):
    """What `apply_env` takes: the `launch_env` result, the `launch_env` of an account, or an `env()` result."""

    @property
    def set(self) -> Mapping[str, str]: ...

    @property
    def unset(self) -> list[str]: ...


def apply_env(env: Mapping[str, str], change: EnvChange, platform: str | None = None) -> dict[str, str]:
    """A copy of an environment with a change made, to give to `subprocess`: `apply_env(os.environ, change)`.

    Variables in `change.unset` are left out, those in `change.set` are set, and every other one stays. On Windows
    names compare without case; `platform` is that of this process when not given. It reads and changes nothing else.
    """
    windows = (platform or platform_name()) == "win32"

    def norm(name: str) -> str:
        return fold(name) if windows else name

    changed = {norm(k) for k in (*change.unset, *change.set)}
    out = {k: v for k, v in env.items() if norm(k) not in changed}
    out.update(change.set)
    return out
