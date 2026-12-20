package multiaccount

import "strings"

// SessionRef is a session reference split into its parts (A6).
type SessionRef struct {
	Account   string `json:"account"`
	SessionID string `json:"sessionId"`
}

func checkSessionRef(account, sessionID string) error {
	if !ValidName(account) || !sessionIDPattern.MatchString(sessionID) {
		return newError(CodeInvalidSessionRef, "", "invalid session reference")
	}
	return nil
}

// ParseSessionRef splits "<account>:<session-id>" at its first colon (A6). A string without a colon,
// or whose parts fail the account name grammar (default included, reservation not applied) or the
// session id grammar, is INVALID_SESSION_REF. Nothing is trimmed or case folded. It is pure.
func ParseSessionRef(s string) (SessionRef, error) {
	account, id, ok := strings.Cut(s, ":")
	if !ok {
		return SessionRef{}, newError(CodeInvalidSessionRef, "", "a session reference is <account>:<session-id>")
	}
	if err := checkSessionRef(account, id); err != nil {
		return SessionRef{}, err
	}
	return SessionRef{Account: account, SessionID: id}, nil
}

// FormatSessionRef returns "<account>:<sessionID>", with the same checks as ParseSessionRef (A6).
func FormatSessionRef(account, sessionID string) (string, error) {
	if err := checkSessionRef(account, sessionID); err != nil {
		return "", err
	}
	return account + ":" + sessionID, nil
}
