"""A6: session references `<account>:<session-id>`. Pure: no filesystem, no reservation check."""

from __future__ import annotations

import re

from . import errors as E
from .errors import MultiAccountError
from .models import SessionRef
from .paths import is_valid_name

SESSION_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")


def _check(account: object, session_id: object) -> None:
    if not is_valid_name(account) or not isinstance(session_id, str) or SESSION_ID_RE.fullmatch(session_id) is None:
        raise MultiAccountError(E.INVALID_SESSION_REF, "invalid session reference")


def parse_session_ref(text: str) -> SessionRef:
    """Split `<account>:<session-id>` at its first colon. `INVALID_SESSION_REF` for a string without
    a colon or whose parts fail the name grammar (account, `default` included) or the session id
    grammar. Nothing is trimmed or case folded."""
    if not isinstance(text, str) or ":" not in text:
        raise MultiAccountError(E.INVALID_SESSION_REF, "a session reference is <account>:<session-id>")
    account, session_id = text.split(":", 1)
    _check(account, session_id)
    return SessionRef(account, session_id)


def format_session_ref(account: str, session_id: str) -> str:
    """The reference string for a pair, with the same checks as `parse_session_ref`."""
    _check(account, session_id)
    return f"{account}:{session_id}"
