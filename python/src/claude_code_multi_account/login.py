"""B2: who is signed in, by Claude Code's own ids. An account name is only a local alias."""

from __future__ import annotations

from .context import Context
from .inputs import Inputs
from .ioerr import io_errors
from .loginid import config_login
from .models import Login
from .place import AccountArg, AccountPlace, place_of


def account_login(ctx: Context, name: str) -> Login | None:
    """The login of an account that has passed the gate."""
    return config_login(ctx.read_json(ctx.global_config_path(name)))


@io_errors
def login(inp: Inputs, name: AccountArg) -> Login | None:
    """Who is signed in to the account `name`, a reference or an account; None when nobody is or it uses an API key.

    Compare logins, not names: a name is only a local alias.
    """
    ctx = Context(inp)
    if isinstance(name, str):
        return account_login(ctx, ctx.gate(name).name)
    place = place_of(name)
    return None if place is None else config_login(ctx.read_json(place.global_config))


@io_errors
def login_for(inp: Inputs, resolution: AccountPlace | None) -> Login | None:
    """Like `login` for a `resolve()` result or an account, reading its `global_config`."""
    place = place_of(resolution)
    return None if place is None else config_login(Context(inp).read_json(place.global_config))
