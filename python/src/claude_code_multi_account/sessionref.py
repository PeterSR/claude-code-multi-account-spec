"""A6: session references `<account>:<session-id>`. Pure: no filesystem, no reservation check."""

from __future__ import annotations

import re

from . import errors as E
from .errors import MultiAccountError
from .models import SessionRef
from .references import valid_reference

SESSION_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")


def _invalid(text: object) -> MultiAccountError:
    message = f"{text!r} is no session reference, which is <account>:<session-id>"
    return MultiAccountError(E.INVALID_SESSION_REF, message)


def _check(account: object, session_id: object) -> None:
    if not valid_reference(account) or not isinstance(session_id, str) or SESSION_ID_RE.fullmatch(session_id) is None:
        raise _invalid(f"{account}:{session_id}")


def parse_session_ref(text: str) -> SessionRef:
    """Split `<account>:<session-id>` at its first colon. `INVALID_SESSION_REF` for a string without
    a colon or whose parts are not an account reference (A2) or fail the session id grammar. Nothing is trimmed or case folded."""
    if not isinstance(text, str) or ":" not in text:
        raise _invalid(text)
    account, session_id = text.split(":", 1)
    _check(account, session_id)
    return SessionRef(account, session_id)


def format_session_ref(account: str, session_id: str) -> str:
    """The reference string for a pair, with the same checks as `parse_session_ref`."""
    _check(account, session_id)
    return f"{account}:{session_id}"
