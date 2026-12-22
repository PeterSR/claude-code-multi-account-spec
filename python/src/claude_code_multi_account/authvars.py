"""The variables and settings that make Claude Code use something else than the login."""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import errors as E
from .models import SpecWarning

if TYPE_CHECKING:
    from .context import Context

PLAIN_AUTH_VARS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
USE_VARS = ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
AUTH_VARS = PLAIN_AUTH_VARS + USE_VARS + ("ANTHROPIC_PROFILE",)
TRUTHY = ("1", "true", "yes", "on")


def applies(key: str, value: object) -> bool:
    """Non-empty string, and for the `CLAUDE_CODE_USE_*` variables also truthy."""
    if not isinstance(value, str) or not value:
        return False
    return value.strip().lower() in TRUTHY if key in USE_VARS else True


def settings_env(ctx: Context, config_home: str | None) -> tuple[dict[str, str], bool]:
    """The string values of the `env` object of the `settings.json` in an absolute config home, and whether it has an
    `apiKeyHelper`. An unreadable file gives nothing."""
    if not config_home or not ctx.P.is_abs(config_home):
        return {}, False
    if config_home not in ctx.settings:  # once in an operation
        ctx.settings[config_home] = ctx.read_json(ctx.P.join(config_home, "settings.json"))
    settings = ctx.settings[config_home]
    if not isinstance(settings, dict):
        return {}, False
    block, helper = settings.get("env"), settings.get("apiKeyHelper")
    env = {k: v for k, v in block.items() if isinstance(v, str)} if isinstance(block, dict) else {}
    return env, isinstance(helper, str) and helper != ""


def settings_replace_login(ctx: Context, config_home: str) -> bool:
    """Whether the account's own `settings.json` makes Claude Code use something else than the login. Unlike
    a variable, that holds for every program that asks."""
    env, helper = settings_env(ctx, config_home)
    return helper or any(applies(k, env.get(k)) for k in AUTH_VARS)


def redirect_warnings(ctx: Context, config_dir: str) -> list[SpecWarning]:
    """`CONFIG_DIR_REDIRECTED` when the settings of an account set `CLAUDE_CONFIG_DIR`, so that its sessions are
    elsewhere (A1)."""
    target = settings_env(ctx, config_dir)[0].get("CLAUDE_CONFIG_DIR")
    if not target or (ctx.P.is_abs(target) and ctx.key(target) == ctx.key(config_dir)):
        return []
    path = ctx.P.join(config_dir, "settings.json")
    return [SpecWarning(E.CONFIG_DIR_REDIRECTED, path, target=target)]
