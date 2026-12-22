"""An account given to an operation in place of a name (B1): one from `detect`, `select_accounts` or `account_at`, or
a `resolve()` result."""

from __future__ import annotations

from dataclasses import dataclass

from . import errors as E
from .errors import MultiAccountError
from .models import DetectedAccount, LaunchEnv, Resolution

AccountPlace = DetectedAccount | Resolution
# what the operations on the data of one account take: a reference or an account. None is "no account", as `current`
# of `detect` can be.
AccountArg = str | DetectedAccount | Resolution | None


@dataclass(frozen=True)
class Place:
    name: str | None
    home: str | None
    config_dir: str
    global_config: str
    launch_env: LaunchEnv | None  # None for a resolution to a directory without a name


def place_of(account: object) -> Place | None:
    """Where an account is; None for no account, and for a resolution without a directory (a pool) or a global config
    (a relative `CLAUDE_CONFIG_DIR`)."""
    if isinstance(account, DetectedAccount):
        return Place(account.name, account.home, account.config_dir, account.global_config, account.launch_env)
    if isinstance(account, Resolution):
        if account.config_dir is None or account.global_config is None:
            return None
        return Place(account.account, account.home, account.config_dir, account.global_config, account.launch_env)
    if account is None:
        return None
    raise TypeError(f"expected an account name, a DetectedAccount or a Resolution, not {type(account).__name__}")


def require_place(account: object) -> Place:
    place = place_of(account)
    if place is None:
        raise MultiAccountError(E.ACCOUNT_NOT_FOUND, "there is no account directory: none was found, or it is a pool")
    return place
