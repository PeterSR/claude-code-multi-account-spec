package multiaccount

import (
	"encoding/json"
	"slices"
)

// Why Account of [HookAccount] is nil, besides ReasonNoAccount, ReasonSwitched and ReasonRedirected.
const (
	// ReasonUnknownPath: the transcript belongs to no account that can be read here.
	ReasonUnknownPath = "unknown_path"
	// ReasonSeveralAccounts: several accounts share the directory of the transcript, and nothing says which one runs.
	ReasonSeveralAccounts = "several_accounts"
	// ReasonDisagree: the transcript is in another account than CLAUDE_CONFIG_DIR names.
	ReasonDisagree = "disagree"
)

// HookAccount is the result of [AccountOfHook].
type HookAccount struct {
	// Account is nil when it cannot be told, and Reason says why.
	Account *DetectedAccount `json:"account"`
	// Reason is empty when Account is given.
	Reason string `json:"reason"`
}

// MarshalJSON writes an empty reason as null.
func (h HookAccount) MarshalJSON() ([]byte, error) {
	return json.Marshal(struct {
		Account *DetectedAccount `json:"account"`
		Reason  any              `json:"reason"`
	}{h.Account, nullable(h.Reason)})
}

// AccountOfHook says on which account the session runs that called this program as a hook or a status line (B3). payload is
// the parsed JSON that Claude Code gives on standard input. The result is never nil without an error. Its Account is nil
// when it cannot be told, and Reason says why: then record nothing about an account.
//
// It goes by transcript_path, and by the environment only where that has none: Claude Code can take CLAUDE_CONFIG_DIR and
// API keys out of the environment of its children. OverriddenBy of the account is nil when that has happened, which means that nobody
// knows whether a key replaces the login.
func AccountOfHook(in Inputs, payload any, opts DetectOptions) (res *HookAccount, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	w.noLogins = true
	d := w.detectQuick()
	a, reason, known := w.hookAccount(payload, d)
	if reason != "" {
		return &HookAccount{Reason: reason}, nil
	}
	w.noLogins = opts.NoLogins
	a.Login, a.OverriddenBy = w.loginUnlessLeftOut(a.GlobalConfig), nil
	if known {
		a.OverriddenBy = w.processOverriddenBy(a.ConfigDir)
	}
	return &HookAccount{Account: a}, nil
}

// hookAccount is the account of a payload, or a reason. known says whether the environment is that of the session.
func (w *world) hookAccount(payload any, d *Detected) (a *DetectedAccount, reason string, known bool) {
	p, isObject := payload.(map[string]any)
	if !isObject {
		return nil, ReasonUnknownPath, false
	}
	variable := w.env[EnvConfigDir]
	def := w.configHome(DefaultName)
	path, isText := p["transcript_path"].(string)
	known = true
	switch {
	case p["transcript_path"] == nil || isText && path == "":
		if d.Current == nil {
			return nil, ReasonNoAccount, false
		}
		a = w.stated(*d.Current)
	case !w.p.isAbs(path):
		return nil, ReasonUnknownPath, false
	default:
		dir := w.homeOfFile(path, d)
		if dir == "" {
			return nil, ReasonUnknownPath, false
		}
		if a = w.stated(w.accountAt(dir, d)); a.State != StateOK {
			return nil, ReasonUnknownPath, false
		}
		isCurrent := d.Current != nil && (d.Current.Key == a.Key || w.sameDir(d.Current.ConfigDir, a.ConfigDir))
		if variable != "" {
			if d.Current == nil || !isCurrent && d.Current.ProjectsDir != a.ProjectsDir {
				return nil, ReasonDisagree, false
			}
			if a = w.stated(*d.Current); a.State != StateOK {
				return nil, ReasonDisagree, false
			}
			break
		}
		// Claude Code writes the path as its config directory is given, so one inside an account is certain
		sharing := func(b DetectedAccount) bool { return b.ProjectsDir == a.ProjectsDir && b.Key != a.Key }
		if w.accountAbove(w.p.normalize(path), d) == "" && slices.ContainsFunc(d.Accounts, sharing) {
			return nil, ReasonSeveralAccounts, false
		}
		// one that does not go over the link ~/.claude was started with the variable, which was taken out since
		if known = isCurrent && (!w.isLink(def) || w.canMove(path)); known {
			a = w.stated(*d.Current)
		}
	}
	if w.recordedElsewhere(p, a, d) {
		return nil, ReasonSwitched, false
	}
	if w.redirectWarnings(a.ConfigDir) != nil || !w.hasOwnConfig(a.ConfigDir) && slices.ContainsFunc(d.Accounts, func(b DetectedAccount) bool { return w.leadsTo(b.ConfigDir, a.ConfigDir) }) {
		return nil, ReasonRedirected, false
	}
	return a, "", known && w.env["CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"] == ""
}

// recordedElsewhere says whether the session of a payload has its live records in other accounts than a only, as after a link was
// changed. It goes by the pid of Claude Code, else by the session id.
func (w *world) recordedElsewhere(payload map[string]any, a *DetectedAccount, d *Detected) bool {
	here, elsewhere := false, false
	see := func(b DetectedAccount) {
		here = here || b.Key == a.Key
		elsewhere = elsewhere || b.Key != a.Key
	}
	accounts := d.Accounts
	if !slices.ContainsFunc(accounts, func(b DetectedAccount) bool { return b.Key == a.Key }) { // a directory without a name
		accounts = append(slices.Clone(accounts), *a)
	}
	if pid, ok := canonicalPidFile(w.env["CLAUDE_PID"] + ".json"); ok {
		live, _ := w.recordsOf(pid, accounts)
		for _, r := range live {
			see(*r.account)
		}
	} else if id, ok := payload["session_id"].(string); ok {
		for _, b := range accounts {
			if w.statusOf(w.sessions(b.ConfigDir), id) == SessionLive {
				see(b)
			}
		}
	}
	return elsewhere && !here
}
