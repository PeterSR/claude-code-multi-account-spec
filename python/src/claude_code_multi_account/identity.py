"""B2: identity, cached usage and read-only credentials. No network, no token refresh."""

from __future__ import annotations

from typing import Any

from .context import Context
from .fs import LINK_TYPES, FsError
from .inputs import Inputs
from .ioerr import io_errors
from .jsonio import parse_json
from .models import Credentials, Identity, Usage
from .place import AccountArg, AccountPlace, place_of
from .timeutil import format_millis
from .usage import usage_from, usage_of


def _global_config_data(ctx: Context, target: AccountArg) -> Any:
    """Parsed global config for a reference (account gate applies) or an account (its `global_config`)."""
    if isinstance(target, str):
        return ctx.read_json(ctx.global_config_path(ctx.gate(target).name))
    place = place_of(target)
    return None if place is None else ctx.read_json(place.global_config)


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


def identity_at(ctx: Context, global_config: str) -> Identity | None:
    """`oauthAccount` of the global config at a path."""
    return _identity_of(ctx.read_json(global_config))


@io_errors
def identity(inp: Inputs, name: AccountArg) -> Identity | None:
    """`oauthAccount` from the global config of the account `name`, a reference (account gate applies) or an
    account."""
    return _identity_of(_global_config_data(Context(inp), name))


@io_errors
def identity_for(inp: Inputs, resolution: AccountPlace | None) -> Identity | None:
    """Like `identity` for a `resolve()` result or an account, reading its `global_config`.

    A status line should use this or `detect(...).current`: for `CLAUDE_CONFIG_DIR=$HOME/.claude` Claude Code uses
    `~/.claude/.claude.json`, which the name `default` would not read.
    """
    place = place_of(resolution)
    return None if place is None else _identity_of(Context(inp).read_json(place.global_config))


@io_errors
def usage(inp: Inputs, name: AccountArg) -> Usage | None:
    """How much of its limits the account `name` has used, from the best source there is (B2):
    `inp.usage_source`, a report published with `publish_usage`, or the usage Claude Code cached."""
    if not isinstance(name, str):
        return _usage_at(inp, name)
    ctx = Context(inp)
    homes = ctx.lookup(name)
    if len(homes) > 1:
        return usage_of(ctx, inp, homes)
    return usage_from(ctx, inp, ctx.read_json(ctx.global_config_path(homes[0].name)), homes[0].name)


def _usage_at(inp: Inputs, account: object) -> Usage | None:
    place = place_of(account)
    if place is None:
        return None
    ctx = Context(inp)
    return usage_from(ctx, inp, ctx.read_json(place.global_config), place.name)


@io_errors
def usage_for(inp: Inputs, resolution: AccountPlace | None) -> Usage | None:
    """Like `usage` for a `resolve()` result or an account, reading its `global_config`."""
    return _usage_at(inp, resolution)


@io_errors
def credentials(inp: Inputs, name: AccountArg) -> Credentials | None:
    """The stored OAuth token from `<config home>/.credentials.json`, read-only; None when absent.

    A link there counts as unreadable (Claude Code opens it with O_NOFOLLOW). An expired token is
    reported with `expired=True`. The refresh token is never returned: tools must not refresh
    (it rotates and a refresh outside Claude Code logs Claude Code out). Keychain items are not
    read.
    """
    ctx = Context(inp)
    if isinstance(name, str):
        config_dir = ctx.config_home(ctx.gate(name).name)
    elif (place := place_of(name)) is not None:
        config_dir = place.config_dir
    else:
        return None
    path = ctx.P.join(config_dir, ".credentials.json")
    try:
        if ctx.fs.lstat(path).type in LINK_TYPES:
            return None
        data = ctx.read_capped(path, nofollow=True)
        if data is None:
            return None
        raw = parse_json(data)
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
