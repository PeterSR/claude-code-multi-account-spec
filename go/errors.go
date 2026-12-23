package multiaccount

import (
	"errors"
	"fmt"
	"slices"
	"strings"
)

// Error codes and warning codes, as named by the spec (A4 table).
const (
	CodeInvalidName        = "INVALID_NAME"
	CodeReservedName       = "RESERVED_NAME"
	CodeAccountNotFound    = "ACCOUNT_NOT_FOUND"
	CodeAccountUnavailable = "ACCOUNT_UNAVAILABLE"
	CodeAccountExists      = "ACCOUNT_EXISTS"
	CodeEnvConflict        = "ENV_CONFLICT"
	CodeMarkerInvalid      = "MARKER_INVALID"
	CodeClaimConflict      = "CLAIM_CONFLICT"
	CodeSpecFileInvalid    = "SPEC_FILE_INVALID"
	CodeInvalidSessionID   = "INVALID_SESSION_ID"
	CodeSameAccount        = "SAME_ACCOUNT"
	CodeSessionNotFound    = "SESSION_NOT_FOUND"
	CodeSourceBlocked      = "SOURCE_BLOCKED"
	CodeSessionLive        = "SESSION_LIVE"
	CodeSessionExists      = "SESSION_EXISTS"
	CodeStateFileInvalid   = "STATE_FILE_INVALID"
	CodeInvalidEntry       = "INVALID_ENTRY"
	CodeSlotUnsupported    = "SLOT_UNSUPPORTED"
	CodeSlotState          = "SLOT_STATE"
	CodeSlotConflict       = "SLOT_CONFLICT"
	CodeSlotTargetInvalid  = "SLOT_TARGET_INVALID"
	CodeDestinationBlocked = "DESTINATION_BLOCKED"
	CodeSessionDiverged    = "SESSION_DIVERGED"
	CodeInvalidSessionRef  = "INVALID_SESSION_REF"
	CodeLockBusy           = "LOCK_BUSY"
	CodeIOError            = "IO_ERROR"
	CodeAliasConflict      = "ALIAS_CONFLICT"
	CodeLastAlias          = "LAST_ALIAS"
	CodeAliasInUse         = "ALIAS_IN_USE"
	CodeReferenceAmbiguous = "REFERENCE_AMBIGUOUS"
	CodeHomeNotManaged     = "HOME_NOT_MANAGED"
	CodeLoginMismatch      = "LOGIN_MISMATCH"
	CodeLoginUnknown       = "LOGIN_UNKNOWN"
	CodeClaudeNotFound     = "CLAUDE_NOT_FOUND"
	CodeCwdUnavailable     = "CWD_UNAVAILABLE"
	// CodeConfigDirRedirected is only given by [FindSession]. The sessions of the account are in Target of the error.
	CodeConfigDirRedirected = "CONFIG_DIR_REDIRECTED"

	WarnEmptyEnv              = "EMPTY_ENV"
	WarnEnvNotApplied         = "ENV_NOT_APPLIED"
	WarnNonCanonicalConfigDir = "NON_CANONICAL_CONFIG_DIR"
	WarnNotADirectory         = "NOT_A_DIRECTORY"
	WarnMarkerIgnoredInRepo   = "MARKER_IGNORED_IN_REPO"
	WarnReservedName          = "RESERVED_NAME"
	WarnCandidateUnavailable  = "CANDIDATE_UNAVAILABLE"
	WarnLoginMismatch         = CodeLoginMismatch
	WarnLoginUnknown          = CodeLoginUnknown
	WarnCwdUnavailable        = CodeCwdUnavailable
	WarnAccountUnavailable    = CodeAccountUnavailable
	WarnNameNotUsable         = "NAME_NOT_USABLE"
	WarnConfigDirRedirected   = CodeConfigDirRedirected
	WarnDefaultUnused         = "DEFAULT_UNUSED"
	WarnListingFailed         = "LISTING_FAILED"
	WarnConfigDirMissing      = "CONFIG_DIR_MISSING"
	WarnMarkerUnknown         = "MARKER_UNKNOWN"
)

// Error is the one error type of the library. Path is empty when not relevant.
type Error struct {
	Code    string `json:"code"`
	Message string `json:"message"`
	Path    string `json:"path,omitempty"`
	// Target is where the sessions of the account are, for CONFIG_DIR_REDIRECTED: the value in its settings, empty when that is
	// no string.
	Target string `json:"target,omitempty"`
	cause  error
}

// Unwrap returns the underlying filesystem error of an IO_ERROR, if any.
func (e *Error) Unwrap() error { return e.cause }

func (e *Error) Error() string {
	if e.Path != "" && !strings.Contains(e.Message, e.Path) {
		return fmt.Sprintf("%s: %s (%s)", e.Code, e.Message, e.Path)
	}
	return fmt.Sprintf("%s: %s", e.Code, e.Message)
}

func newError(code, path, format string, args ...any) *Error {
	return &Error{Code: code, Path: path, Message: fmt.Sprintf(format, args...)}
}

// Warning is a non-fatal finding: {code, message, path?, target?, state?}. Path is empty when not relevant.
type Warning struct {
	Code    string `json:"code"`
	Message string `json:"message"`
	Path    string `json:"path,omitempty"`
	// Target is where the sessions of the account are, for CONFIG_DIR_REDIRECTED: the value in its settings,
	// empty when that is no string.
	Target string `json:"target,omitempty"`
	// State is that of the account, for ACCOUNT_UNAVAILABLE: gone, unreadable or conflict. For gone a program need not stop.
	State string `json:"state,omitempty"`
}

var warningMessages = map[string]string{
	WarnEmptyEnv:              "an environment variable is set to the empty string and treated as unset",
	WarnEnvNotApplied:         "CLAUDE_CODE_MULTI_ACCOUNT is set but claude ignores it without CLAUDE_CONFIG_DIR",
	WarnNonCanonicalConfigDir: "CLAUDE_CONFIG_DIR is not the canonical path of the account",
	WarnNotADirectory:         "entry is not a directory and is not an account",
	WarnMarkerIgnoredInRepo:   "marker file inside a git working tree ignored",
	WarnReservedName:          "account name is reserved",
	WarnCandidateUnavailable:  "a later marker list entry is not a usable account",
	WarnLoginMismatch:         "another account is signed in than the one this home is meant for",
	WarnLoginUnknown:          "who is signed in cannot be checked: the global config cannot be read",
	WarnMarkerUnknown:         "this directory above the working directory cannot be looked into, so whether it has a marker is not known",
	WarnCwdUnavailable:        "the working directory is gone or cannot be looked into, so which account it belongs to is not known",
	WarnAccountUnavailable:    "this account cannot be looked into, so whether it claims the working directory is not known",
	WarnNameNotUsable:         "Claude Code has run on this directory, but its name cannot be the name of an account",
	WarnListingFailed:         "this directory cannot be listed, so accounts may be missing",
	WarnConfigDirMissing:      "CLAUDE_CONFIG_DIR does not name a directory that is there",
	WarnDefaultUnused:         "no account applies and ~/.claude is not in use: Claude Code will ask for a sign-in",
}

func warn(code, path string) Warning {
	return Warning{Code: code, Message: warningMessages[code], Path: path}
}

// ioErr turns an unexpected filesystem error into IO_ERROR with the failing path, so callers only
// ever see [*Error] from the library. Spec errors and programming errors pass through.
func ioErr(err error) error {
	if err == nil {
		return nil
	}
	var se *Error
	if errors.As(err, &se) {
		return err
	}
	var fe *FSError
	if errors.As(err, &fe) {
		return &Error{Code: CodeIOError, Path: fe.Path, Message: fe.Error(), cause: err}
	}
	var en Errno
	if errors.As(err, &en) {
		return &Error{Code: CodeIOError, Message: err.Error(), cause: err}
	}
	return err
}

// sortWarnings orders warnings as every result gives them: those without a path first, as they were found, then
// by path and code.
func sortWarnings(warnings []Warning) {
	slices.SortStableFunc(warnings, func(a, b Warning) int {
		if c := strings.Compare(a.Path, b.Path); c != 0 || a.Path == "" {
			return c
		}
		return strings.Compare(a.Code, b.Code)
	})
}
