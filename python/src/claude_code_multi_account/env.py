"""B1: launch environment delta and credential locations."""

from __future__ import annotations

import hashlib
import re

from .authvars import (
    AUTH_VARS,
    MOVES_CREDENTIALS,
    applies,
    settings_env,
    settings_move_credentials,
    settings_text,
)
from .fs import FsError
from .context import Context
from .homes import name_for
from .inputs import Inputs
from .ioerr import io_errors
from .models import CredentialLocation, EnvDelta, Keychain, LaunchEnv
from .paths import nfc
from .place import AccountArg, require_place

_ACCOUNT_RE = re.compile(r"[a-zA-Z0-9._-]+")
_FALLBACK_USER = "claude-code-user"


# a surrogate that does not stand for a byte of a file name
_LONE_RE = re.compile("[\ud800-\udc7f\udd00-\udfff]")


def _hashed(path: str) -> bytes:
    """The bytes of a path as Claude Code hashes them: a lone surrogate is U+FFFD there."""
    return _LONE_RE.sub("\ufffd", path).encode("utf-8", "surrogateescape")


def started_as(ctx: Context, name: str) -> str:
    """The name of the account Claude Code is started on for `name`. One that only plain `claude` has used is started
    as plain `claude`, since it is signed out by its path (A2)."""
    e = ctx.entry(name)
    return "default" if e is not None and ctx.uses_default_config(e) else name


def name_delta(ctx: Context, name: str, clear_auth_overrides: bool = False) -> LaunchEnv:
    """The env delta for a name (sorted `unset`, no duplicates)."""
    name = started_as(ctx, name)
    if name == "default":
        unset = ["CLAUDE_CONFIG_DIR", "CLAUDE_CODE_MULTI_ACCOUNT_SOURCE", "CLAUDE_SECURESTORAGE_CONFIG_DIR"]
        delta = LaunchEnv({"CLAUDE_CODE_MULTI_ACCOUNT": name}, unset)
    else:
        delta = dir_delta(ctx, name, ctx.config_home(name))
    cleared = AUTH_VARS if clear_auth_overrides else ()
    return LaunchEnv(delta.set, sorted({*delta.unset, *cleared}))


def dir_delta(ctx: Context, name: str | None, directory: str) -> LaunchEnv:
    """Start Claude Code on a directory by its path. The path of a managed home already says which home it is, and an
    alias would be wrong after a rename, so its name is left out, and a custom directory has none."""
    set_ = {"CLAUDE_CONFIG_DIR": directory}
    unset = ["CLAUDE_CODE_MULTI_ACCOUNT_SOURCE", "CLAUDE_SECURESTORAGE_CONFIG_DIR"]
    if not name or ctx.managed_home(directory) is not None:
        unset.append("CLAUDE_CODE_MULTI_ACCOUNT")
    else:
        set_["CLAUDE_CODE_MULTI_ACCOUNT"] = name
    return LaunchEnv(set_, sorted(unset))


def kept_delta(ctx: Context, mapped: str, value: str) -> LaunchEnv:
    """Start Claude Code with the `CLAUDE_CONFIG_DIR` value given, which means the account `mapped`."""
    e = ctx.entry(mapped)
    assert e is not None
    if mapped == "default":
        e = e.rep
    return dir_delta(ctx, None if e.home else e.name, value)


def config_after(ctx: Context, delta: LaunchEnv) -> str:
    """The global config that Claude Code reads once a change from `name_delta` is made."""
    directory = delta.set.get("CLAUDE_CONFIG_DIR")
    return ctx.own_global_config_path("default") if directory is None else ctx.global_config_in(directory)


def overridden_by(ctx: Context, config_home: str | None, cleared: bool = False) -> list[str]:
    """Things that replace the login, in the fixed order of A4: auth variables, storage and OAuth overrides, then
    `apiKeyHelper`. A variable that is set in `settings.json` `env` has that value; another one that of `env`, unless
    cleared."""
    from_settings, helper = settings_env(ctx, config_home)
    out: list[str] = []
    for key in AUTH_VARS:
        if key in from_settings:
            value: str | None = settings_text(from_settings[key])
        else:
            value = None if cleared else ctx.env.get(key)
        if applies(key, value):
            out.append(key)
    moved, said = settings_move_credentials(ctx, config_home)
    if moved if said else MOVES_CREDENTIALS in ctx.env:
        out.append(MOVES_CREDENTIALS)
    if ctx.env_set("CLAUDE_CODE_CUSTOM_OAUTH_URL"):
        out.append("CLAUDE_CODE_CUSTOM_OAUTH_URL")
    if helper:
        out.append("apiKeyHelper")
    return out


def still_overridden_by(ctx: Context, config_dir: str | None) -> list[str]:
    """What replaces the login of an account that is started with its `launch_env`. That unsets
    `CLAUDE_SECURESTORAGE_CONFIG_DIR`, but not where the settings have it."""
    moved = settings_move_credentials(ctx, config_dir)[0]
    return [k for k in overridden_by(ctx, config_dir) if k != MOVES_CREDENTIALS or moved]


def login_may_be_replaced(ctx: Context, config_dir: str) -> bool:
    """Whether an account that is started with its `launch_env` may use something else than the login in
    `config_dir`: something overrides it, or `settings.json` is there and cannot be read, so that nobody can tell."""
    return bool(still_overridden_by(ctx, config_dir)) or settings_closed(ctx, config_dir)


def settings_closed(ctx: Context, config_dir: str) -> bool:
    """Whether the `settings.json` of a config home is there, or may be, and cannot be read."""
    path = ctx.P.join(config_dir, "settings.json")
    if ctx.read_regular(path) is not None:
        return False
    try:
        ctx.fs.stat(path)
    except FsError as e:
        return e.code not in ("ENOENT", "ENOTDIR")
    return True


def process_overridden_by(ctx: Context, config_dir: str) -> list[str]:
    """What replaces the login in `config_dir` for a process that runs there with the environment of `ctx` as it is.
    Other than after a start with `launch_env`, the credentials can be those that `CLAUDE_SECURESTORAGE_CONFIG_DIR`
    names."""
    moved, said = settings_move_credentials(ctx, config_dir)
    if not said and MOVES_CREDENTIALS in ctx.env:
        to = ctx.env[MOVES_CREDENTIALS] or ctx.config_home("default")
        moved = not ctx.P.is_abs(to) or ctx.key(to) != ctx.key(config_dir)
    return [k for k in overridden_by(ctx, config_dir) if k != MOVES_CREDENTIALS or moved]


@io_errors
def env(inp: Inputs, name: str, clear_auth_overrides: bool = False) -> EnvDelta:
    """Delta to launch `name`: what to set, what to unset, and what still overrides the login.

    It does not check that the account exists: with a mistyped name Claude Code starts signed out in a new directory.
    To start an account that exists, take the `launch_env` of the object that `select_accounts` gives."""
    ctx = Context(inp)
    name = name_for(ctx, name)
    delta = name_delta(ctx, name, clear_auth_overrides)
    return EnvDelta(delta.set, delta.unset, overridden_by(ctx, ctx.config_home(name), clear_auth_overrides))


def credential_manager_in_use(ctx: Context, global_config: str) -> bool:
    """Windows Credential Manager: forced by env, or cached in the global config."""
    if ctx.env.get("CLAUDE_CODE_FORCE_WINDOWS_CREDMAN") == "1":
        return True
    data = ctx.read_json(global_config)
    if isinstance(data, dict):
        features = data.get("cachedGrowthBookFeatures")
        if isinstance(features, dict) and features.get("tengu_windows_credman") is True:
            return True
    return False


@io_errors
def credential_locations(inp: Inputs, account: AccountArg) -> list[CredentialLocation]:
    """Ordered places Claude Code looks for the login of an account on `inp.platform`.

    For an account from `detect` or a resolution it is where Claude Code looks when started with the `launch_env` of
    the account. On macOS that is another keychain item for every spelling of the directory.
    """
    ctx = Context(inp)
    if isinstance(account, str):
        name = started_as(ctx, name_for(ctx, account))
        directory = "" if name == "default" else ctx.config_home(name)
        return _locations(ctx, directory, ctx.global_config_path(name))
    place = require_place(account)
    directory = place.config_dir if place.launch_env is None else place.launch_env.set.get("CLAUDE_CONFIG_DIR", "")
    return _locations(ctx, nfc(directory), place.global_config)


def _locations(ctx: Context, config_dir: str, global_config: str) -> list[CredentialLocation]:
    """Where Claude Code looks when `CLAUDE_CONFIG_DIR` is set to `config_dir`, "" for unset."""
    inp = ctx.inp
    home = config_dir or ctx.config_home("default")
    file_loc = CredentialLocation(file=ctx.P.join(home, ".credentials.json"))
    if inp.platform == "darwin":
        service = "Claude Code" + ctx.oauth_suffix + "-credentials"
        if config_dir:
            service += "-" + hashlib.sha256(_hashed(config_dir)).hexdigest()[:8]
        user = ctx.env.get("USER") or inp.user_name or _FALLBACK_USER
        if not _ACCOUNT_RE.fullmatch(user):
            user = _FALLBACK_USER
        return [CredentialLocation(keychain=Keychain(service, user)), file_loc]
    if inp.platform == "win32" and credential_manager_in_use(ctx, global_config):
        return [CredentialLocation(credential_manager={}), file_loc]
    return [file_loc]
