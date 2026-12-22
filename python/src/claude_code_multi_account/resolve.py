"""A4: decide which account applies."""

from __future__ import annotations

from dataclasses import replace

from . import errors as E
from .authvars import redirect_warnings
from .context import SPEC_FILE, Context
from .env import config_after, kept_delta, name_delta, overridden_by
from .errors import MultiAccountError
from .fs import FsError
from .homes import OTHER, SPEC_INVALID, check_login, login_warnings, means
from .inputs import Inputs, ResolveOptions
from .ioerr import io_errors
from .mapping import map_config_dir_in
from .marker import parse_marker
from .models import Resolution, SpecWarning, sort_warnings
from .paths import is_valid_name, nfc

_EMPTY_CHECKED = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MULTI_ACCOUNT", "CLAUDE_CODE_MULTI_ACCOUNT_SOURCE")


@io_errors
def resolve(inp: Inputs, options: ResolveOptions | None = None) -> Resolution:
    """Resolve the account for `inp`: env, then directory binding, then `default`.

    It is the detailed answer. To start Claude Code, use `launch_env`."""
    return resolve_in(Context(inp), options or ResolveOptions())


def resolve_in(ctx: Context, opts: ResolveOptions) -> Resolution:
    """`resolve` on a context, which is left with the environment after step 0."""
    res = _decide(ctx, opts)
    return replace(res, warnings=sort_warnings(res.warnings))


def _decide(ctx: Context, opts: ResolveOptions) -> Resolution:
    warnings: list[SpecWarning] = []
    env = dict(ctx.env)
    for key in _EMPTY_CHECKED:
        if env.get(key) == "":
            del env[key]
            warnings.append(SpecWarning(E.EMPTY_ENV))
    if opts.ignore_hook_env and env.get("CLAUDE_CODE_MULTI_ACCOUNT_SOURCE") == "hook":
        env.pop("CLAUDE_CODE_MULTI_ACCOUNT", None)
        env.pop("CLAUDE_CONFIG_DIR", None)
        ctx.hook_dropped = True
    ctx.env = env

    selected = env.get("CLAUDE_CODE_MULTI_ACCOUNT")
    config_dir = env.get("CLAUDE_CONFIG_DIR")
    if selected is not None:
        ctx.check_reference(selected)
    if config_dir is not None:
        return _from_config_dir(ctx, config_dir, selected, warnings)
    if selected is not None:
        return _from_selection(ctx, selected, warnings)
    return _walk(ctx, opts, warnings)


def _global_config_for(ctx: Context, value: str) -> str | None:
    """A1 global config for an explicit `CLAUDE_CONFIG_DIR` value (None when relative)."""
    return ctx.global_config_in(value) if ctx.P.is_abs(value) else None


def _from_config_dir(ctx: Context, value: str, selected: str | None, warnings: list[SpecWarning]) -> Resolution:
    account, canonical, reason = map_config_dir_in(ctx, value)
    if selected is not None and not means(ctx, selected, account):
        if selected != "default" and ctx.P.is_abs(value) and nfc(ctx.P.normalize(value)) == ctx.config_home(selected):
            ctx.gate(selected)  # the variables agree, so the account is the problem
        raise MultiAccountError(E.ENV_CONFLICT, f"CLAUDE_CODE_MULTI_ACCOUNT={selected} disagrees with CLAUDE_CONFIG_DIR")
    warns = list(warnings)
    if not canonical:
        warns.append(SpecWarning(E.NON_CANONICAL_CONFIG_DIR))
    try:
        exists = ctx.P.is_abs(value) and ctx.fs.stat(value).type == "dir"
    except FsError:
        exists = False
    global_config = _global_config_for(ctx, value)
    if account is None:
        return Resolution(
            None, None, None, value, False, "foreign", "config-dir", None, exists, None, [], True, global_config, None,
            overridden_by(ctx, value), [], warns + redirect_warnings(ctx, value),
        )
    base = _account_result(ctx, account, "config-dir", None, [], [])
    warns += base.warnings
    delta = base.launch_env
    assert delta is not None
    if global_config is not None:  # the value has its own global config
        if ctx.key(config_after(ctx, delta)) != ctx.key(global_config):
            delta = kept_delta(ctx, account, value)
        entry = ctx.entry(account)
        assert entry is not None
        warns += login_warnings(ctx, entry, global_config)
    return replace(
        base, config_dir=value, canonical=canonical, reason=reason, exists=exists, global_config=global_config,
        launch_env=delta, overridden_by=overridden_by(ctx, value), warnings=warns,
    )


def _from_selection(ctx: Context, name: str, warnings: list[SpecWarning]) -> Resolution:
    """Only `CLAUDE_CODE_MULTI_ACCOUNT` set: `claude` itself ignores it, so it may not be applied."""
    res = _account_result(ctx, name, "env", None, warnings, [])
    if ctx.same_account(res.account or name, "default"):
        return res
    if ctx.env.get("CLAUDECODE") == "1":
        raise MultiAccountError(E.ENV_CONFLICT, f"CLAUDE_CODE_MULTI_ACCOUNT={name} was never applied to this claude")
    return replace(res, applied=False, warnings=res.warnings + [SpecWarning(E.ENV_NOT_APPLIED)])


def _account_result(
    ctx: Context,
    ref: str,
    source: str,
    matched: str | None,
    warnings: list[SpecWarning],
    ignored: list[str],
    bind_path: str | None = None,
    candidates: list[str] | None = None,
) -> Resolution:
    entry = ctx.gate(ref, bind_path)
    name, config = entry.name, entry.dir
    warns = list(warnings)
    if name != "default" and name in ctx.reserved:
        warns.append(SpecWarning(E.RESERVED_NAME))
    global_config = ctx.global_config_path(name)
    if source != "config-dir":  # which has its own global config
        if source in ("marker-file", "claim"):
            login_check = check_login(ctx, entry, global_config)
            if login_check == OTHER:
                raise MultiAccountError(
                    E.LOGIN_MISMATCH, f"another account is signed in to {name!r} than the one it is meant for",
                    ctx.P.join(config, SPEC_FILE),
                )
            if login_check == SPEC_INVALID:
                raise MultiAccountError(
                    E.SPEC_FILE_INVALID,
                    f"invalid spec file, so whether the right account is signed in to {name!r} cannot be checked",
                    ctx.spec_file(entry).path,
                )
        warns += login_warnings(ctx, entry, global_config)
    warns += redirect_warnings(ctx, config)
    return Resolution(
        name, entry.home, None, config, True, None, source, matched, True, entry.alias_of, candidates or [name], True,
        global_config, name_delta(ctx, name), overridden_by(ctx, config), list(ignored), warns,
    )


def _levels(ctx: Context, opts: ResolveOptions, cwd: str) -> list[str]:
    ceilings = [ctx.P.normalize(c) for c in opts.ceiling_dirs]
    levels: list[str] = []
    cur: str | None = ctx.P.normalize(cwd)
    while cur is not None:
        levels.append(cur)
        if any(ctx.fold_eq(cur, c) for c in ceilings):
            break
        cur = ctx.P.parent(cur)
    return levels


def _marker_entry(ctx: Context, path: str) -> bool | None:
    """Whether the entry at the path of a marker is one to read; None when it cannot be told what is there."""
    try:
        ctx.fs.lstat(path)
    except FsError as e:
        return False if e.code in ("ENOENT", "ENOTDIR") else None
    try:
        return ctx.fs.stat(path).type != "dir"
    except FsError as e:
        return e.code not in ("ENOENT", "ENOTDIR", "ELOOP")


def _one_account(ctx: Context) -> None:
    """Fails when more than one account could apply in a working directory that cannot be looked at."""
    ctx.claims_known()
    if len(ctx.counted()) > 1:
        raise MultiAccountError(
            E.CWD_UNAVAILABLE, "the working directory is gone or cannot be looked into, so which account it belongs to is not known"
        )


def _has_git(ctx: Context, level: str) -> bool:
    try:
        ctx.fs.lstat(ctx.P.join(level, ".git"))
        return True
    except FsError:
        return False


def _walk(ctx: Context, opts: ResolveOptions, warnings: list[SpecWarning]) -> Resolution:
    if not ctx.inp.cwd:  # deleted: markers and claims cannot be looked up
        _one_account(ctx)
        return _account_result(ctx, "default", "default", None, [*warnings, SpecWarning(E.CWD_UNAVAILABLE)], [])
    levels = _levels(ctx, opts, ctx.inp.cwd)
    git = [_has_git(ctx, d) for d in levels]
    ignored: list[str] = []
    warns = list(warnings)
    claimants_loaded = unknown = False
    for i, level in enumerate(levels):
        marker_path = ctx.P.join(level, ".claude-code-multi-account")
        candidate = _marker_entry(ctx, marker_path)
        if candidate is None:
            if i == 0:
                _one_account(ctx)
                warns.append(SpecWarning(E.CWD_UNAVAILABLE))
            elif not unknown and len(ctx.counted()) > 1:
                unknown = True
                warns.append(SpecWarning(E.MARKER_UNKNOWN, marker_path))
        if candidate and not opts.trust_repo_markers and any(git[i:]):
            ignored.append(marker_path)
            warns.append(SpecWarning(E.MARKER_IGNORED_IN_REPO, marker_path))
        else:
            marker = parse_marker(ctx.fs, marker_path)
            if marker.kind in ("account", "default", "list"):
                return _bind(ctx, marker.candidates, marker_path, warns, ignored)
            if marker.kind == "pool":
                return Resolution(
                    None, None, marker.pool, None, False, None, "marker-file", marker_path, False, None, [], True, None,
                    None, overridden_by(ctx, None), ignored, warns,
                )
        if not claimants_loaded:
            ctx.claims_known()
            for e in ctx.entries():
                if e.state == "ok":
                    sf = ctx.spec_file(e)
                    if sf.kind == "invalid":
                        raise MultiAccountError(E.SPEC_FILE_INVALID, "invalid spec file", sf.path)
            claimants_loaded = True
        claimants = _claimants(ctx, level)
        if len(claimants) > 1:
            raise MultiAccountError(E.CLAIM_CONFLICT, f"{', '.join(claimants)} claim the same directory", level)
        if claimants:
            return _account_result(ctx, claimants[0], "claim", level, warns, ignored, level)
    return _account_result(ctx, "default", "default", None, warns, ignored)


def _bind(ctx: Context, refs: list[str], marker_path: str, warnings: list[SpecWarning], ignored: list[str]) -> Resolution:
    """Bind to the first reference of a marker. A later one that does not lead to a usable home is a warning."""
    ctx.gate(refs[0], marker_path)  # the first entry comes first
    warns = list(warnings)
    for later in refs[1:]:
        try:
            entry = ctx.gate(later)
        except (MultiAccountError, FsError):  # also one that cannot be followed
            warns.append(SpecWarning(E.CANDIDATE_UNAVAILABLE, ctx.entry_path(later) if is_valid_name(later) else None))
        else:
            warns += login_warnings(ctx, entry, ctx.global_config_path(entry.name))
    return _account_result(ctx, refs[0], "marker-file", marker_path, warns, ignored, marker_path, list(refs))


def _claimants(ctx: Context, level: str) -> list[str]:
    try:
        here = ctx.fs.stat(level)
    except FsError:
        return []
    out: list[str] = []
    for e in ctx.primaries():
        for claim in ctx.claims(e):
            try:
                st = ctx.fs.stat(claim)
            except FsError:
                continue
            if (st.dev, st.ino) == (here.dev, here.ino):
                out.append(e.name)
                break
    return out


__all__ = ["resolve"]
