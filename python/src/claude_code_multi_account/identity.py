"""B2: identity, cached usage and read-only credentials. No network, no token refresh."""

from __future__ import annotations

from typing import Any

from .context import Context
from .env import credential_locations
from .fs import LINK_TYPES, FsError
from .inputs import Inputs
from .ioerr import io_errors
from .jsonio import parse_json
from .models import Credentials, Identity, Resolution, Usage
from .timeutil import format_millis
from .usage import usage_from, usage_of


def _global_config_data(ctx: Context, target: str | Resolution) -> Any:
    """Parsed global config for a name (account gate applies) or a resolution (its `globalConfig`)."""
    if isinstance(target, Resolution):
        return ctx.read_json(target.global_config) if target.global_config is not None else None
    return ctx.read_json(ctx.global_config_path(ctx.gate(target).name))


def _identity_of(data: Any) -> Identity | None:
    if not isinstance(data, dict) or not isinstance(data.get("oauthAccount"), dict):
        return None
    o = data["oauthAccount"]

    def text(key: str) -> str | None:
        v = o.get(key)
        return v if isinstance(v, str) else None

    return Identity(
        email_address=text("emailAddress"),
        account_uuid=text("accountUuid"),
        organization_name=text("organizationName"),
        organization_uuid=text("organizationUuid"),
        organization_type=text("organizationType"),
        billing_type=text("billingType"),
        user_rate_limit_tier=text("userRateLimitTier"),
        organization_rate_limit_tier=text("organizationRateLimitTier"),
    )


@io_errors
def identity(inp: Inputs, name: str) -> Identity | None:
    """`oauthAccount` from the global config of the account `name` (account gate applies)."""
    return _identity_of(_global_config_data(Context(inp), name))


@io_errors
def identity_for(inp: Inputs, resolution: Resolution) -> Identity | None:
    """Like `identity` but for a `resolve()` result, reading its `global_config`.

    A status line should use this: for `CLAUDE_CONFIG_DIR=$HOME/.claude` Claude Code uses
    `~/.claude/.claude.json`, which the name `default` would not read.
    """
    return _identity_of(_global_config_data(Context(inp), resolution))


@io_errors
def usage(inp: Inputs, name: str) -> Usage | None:
    """How much of its limits the account `name` has used, from the best source there is (B2):
    `inp.usage_source`, a report published with `publish_usage`, or the usage Claude Code cached."""
    ctx = Context(inp)
    homes = ctx.lookup(name)
    if len(homes) > 1:
        return usage_of(ctx, inp, homes)
    return usage_from(ctx, inp, ctx.read_json(ctx.global_config_path(homes[0].name)), homes[0].name)


@io_errors
def usage_for(inp: Inputs, resolution: Resolution) -> Usage | None:
    """Like `usage` but for a `resolve()` result, reading its `global_config`."""
    if resolution.global_config is None:
        return None
    ctx = Context(inp)
    return usage_from(ctx, inp, _global_config_data(ctx, resolution), resolution.account)


@io_errors
def credentials(inp: Inputs, name: str) -> Credentials | None:
    """The stored OAuth token from `<config home>/.credentials.json`, read-only; None when absent.

    A link there counts as unreadable (Claude Code opens it with O_NOFOLLOW). An expired token is
    reported with `expired=True`. The refresh token is never returned: tools must not refresh
    (it rotates and a refresh outside Claude Code logs Claude Code out). Keychain items are not
    read.
    """
    ctx = Context(inp)
    name = ctx.gate(name).name
    path = next((loc.file for loc in credential_locations(inp, name) if loc.file), None)
    if path is None:
        return None
    try:
        if ctx.fs.lstat(path).type in LINK_TYPES:
            return None
        raw = parse_json(ctx.fs.read_file(path, nofollow=True))
    except (FsError, ValueError):
        return None
    oauth = raw.get("claudeAiOauth") if isinstance(raw, dict) else None
    if not isinstance(oauth, dict):
        return None
    token = oauth.get("accessToken")
    if not isinstance(token, str) or not token:
        return None
    expires = oauth.get("expiresAt")
    expires_ms = expires if isinstance(expires, (int, float)) and not isinstance(expires, bool) else None
    expires_at = format_millis(expires_ms) if expires_ms is not None else None
    expired = False
    if expires_ms is not None:
        expired = expires_ms <= ctx.now().timestamp() * 1000
    scopes = oauth.get("scopes")
    sub, tier = oauth.get("subscriptionType"), oauth.get("rateLimitTier")
    return Credentials(
        source="file",
        path=path,
        access_token=token,
        expires_at=expires_at,
        expired=expired,
        scopes=[s for s in scopes if isinstance(s, str)] if isinstance(scopes, list) else [],
        subscription_type=sub if isinstance(sub, str) else None,
        rate_limit_tier=tier if isinstance(tier, str) else None,
    )
