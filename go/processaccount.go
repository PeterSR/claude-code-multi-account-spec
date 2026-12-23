package multiaccount

import (
	"reflect"
	"strconv"
)

// ProcessEnvironment is an optional extension of [ProcessTable], for [AccountOfProcess].
type ProcessEnvironment interface {
	// Environ is the environment that a process was started with. ok is false when it cannot be read, and also when the
	// process sees other files than the caller, as in a container: its paths mean something else then.
	Environ(pid int) (env map[string]string, ok bool)
}

// ProcessAccount is the result of [AccountOfProcess].
type ProcessAccount struct {
	Account DetectedAccount `json:"account"`
	// SessionID is what the process last recorded, nil when it has no record. Only with a record is it certain that the
	// process is a Claude Code.
	SessionID *string `json:"sessionId"`
}

// AccountOfProcess says which account a running Claude Code uses (B3), from the record that it keeps and, on Linux, from its
// environment. It is nil when that cannot be told: the process is gone, the two do not agree, the settings of the account send
// its sessions elsewhere or cannot be read, or ~/.claude is a link that leads to another account than the one with the record.
//
// Without the environment, so on macOS and Windows, it is the account in which the process was recorded, unless ~/.claude is a link that
// leads elsewhere now. That can be wrong when a link was changed since the process started: B3 has the list.
//
// OverriddenBy is what replaces the login for this process, also CLAUDE_SECURESTORAGE_CONFIG_DIR when only the process has it.
// For a process that is no Claude Code it is the account that one started with the same environment would use.
func AccountOfProcess(in Inputs, pid int, opts DetectOptions) (res *ProcessAccount, err error) {
	defer func() { err = ioErr(err) }()
	if pid < 1 || in.Processes == nil {
		return nil, nil
	}
	before, st := in.Processes.Lookup(pid)
	if st != ProcFound {
		return nil, nil
	}
	var env map[string]string
	if t, ok := in.Processes.(ProcessEnvironment); ok {
		if env, ok = t.Environ(pid); !ok || env["HOME"] == "" {
			env = nil
		}
	}
	if env != nil {
		if home := env["HOME"]; !flavorFor(in.Platform).isAbs(home) || !newWorld(in).sameDir(home, in.Home) {
			return nil, nil // it has another ~/.claude
		}
		in.Env = env
	}
	w := newWorld(in)
	w.noLogins = opts.NoLogins
	d, _ := w.detect()
	account, id := w.processAccount(pid, d, env != nil)
	if account == nil || len(w.redirectWarnings(account.ConfigDir)) > 0 || w.settingsClosed(account.ConfigDir) {
		return nil, nil
	}
	if env != nil {
		account.OverriddenBy = w.processOverriddenBy(account.ConfigDir)
	}
	// another process can have got the number meanwhile
	if after, st := in.Processes.Lookup(pid); st != ProcFound || !reflect.DeepEqual(before, after) {
		return nil, nil
	}
	return &ProcessAccount{Account: *account, SessionID: id}, nil
}

// processAccount decides between the records and the environment, whose account is the current one of d when it is known.
func (w *world) processAccount(pid int, d *Detected, envKnown bool) (*DetectedAccount, *string) {
	records := map[string]*string{} // by the key of the account
	var recorded *DetectedAccount
	for i, a := range d.Accounts {
		r, ok := w.readJSONObject(w.p.join(a.ConfigDir, "sessions", strconv.Itoa(pid)+".json"))
		if !ok || w.sessionStatus(pid, r) != SessionLive {
			continue
		}
		recorded = &d.Accounts[i]
		records[a.Key] = nil
		if id, ok := r["sessionId"].(string); ok && sessionIDPattern.MatchString(id) {
			records[a.Key] = &id
		}
	}
	def := w.configHome(DefaultName)
	if !envKnown {
		// it may have been started as plain claude, which goes where ~/.claude leads now
		if len(records) != 1 || w.canMove(def) && w.key(def) != recorded.Key {
			return nil, nil
		}
		return recorded, records[recorded.Key]
	}
	if d.Current == nil || w.stated(*d.Current).State != StateOK {
		return nil, nil
	}
	path := w.env[EnvConfigDir]
	if path == "" {
		path = def
	}
	id, has := records[d.Current.Key]
	if !has && len(records) > 0 || w.canMove(path) && len(records) != 1 {
		return nil, nil
	}
	return d.Current, id
}
