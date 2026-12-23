package multiaccount

import "strings"

// SessionRef is a session reference split into its parts (A6).
type SessionRef struct {
	Account   string `json:"account"`
	SessionID string `json:"sessionId"`
}

func checkSessionRef(account, sessionID string) error {
	if !ValidReference(account) || !sessionIDPattern.MatchString(sessionID) {
		return newError(CodeInvalidSessionRef, "", "%q is no session reference, which is <account>:<session-id>", account+":"+sessionID)
	}
	return nil
}

// ParseSessionRef splits "<account>:<session-id>" at its first colon (A6). A string without a colon,
// or whose parts are not an account reference (reservation not applied) or fail the
// session id grammar, is INVALID_SESSION_REF. Nothing is trimmed or case folded. It is pure.
func ParseSessionRef(s string) (SessionRef, error) {
	account, id, ok := strings.Cut(s, ":")
	if !ok {
		return SessionRef{}, newError(CodeInvalidSessionRef, "", "%q is no session reference, which is <account>:<session-id>", s)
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
