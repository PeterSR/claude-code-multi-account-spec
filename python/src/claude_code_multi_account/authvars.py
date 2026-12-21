"""The variables and settings that make Claude Code use something else than the login."""

from __future__ import annotations

from typing import TYPE_CHECKING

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


def settings_replace_login(ctx: Context, config_home: str) -> bool:
    """Whether the account's own `settings.json` makes Claude Code use something else than the login. Unlike
    a variable, that holds for every program that asks."""
    settings = ctx.read_json(ctx.P.join(config_home, "settings.json"))
    if not isinstance(settings, dict):
        return False
    env_block, helper = settings.get("env"), settings.get("apiKeyHelper")
    if isinstance(helper, str) and helper:
        return True
    return isinstance(env_block, dict) and any(applies(k, env_block.get(k)) for k in AUTH_VARS)
