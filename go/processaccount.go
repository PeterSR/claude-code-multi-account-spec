package multiaccount

import (
	"encoding/json"
	"reflect"
	"strconv"
)

// ProcessEnvironment is an optional extension of [ProcessTable], for [AccountOfProcess].
type ProcessEnvironment interface {
	// Environ is the environment that a process was started with. ok is false when it cannot be read, and also when the
	// process sees other files than the caller, as in a container: its paths mean something else then.
	Environ(pid int) (env map[string]string, ok bool)
}

// Why Account of [ProcessAccount] is nil, in the order in which they are looked at.
const (
	// ReasonNoProcess: there is no such process.
	ReasonNoProcess = "no_process"
	// ReasonUnreadable: something that is needed cannot be read: the process, its directory, or the settings in it.
	ReasonUnreadable = "unreadable"
	// ReasonOtherEnvironment: it has another home directory, or its records are of another machine or container.
	ReasonOtherEnvironment = "other_environment"
	// ReasonNoAccount: its environment, or this one for [AccountOfHook], leads to no directory that is there.
	ReasonNoAccount = "no_account"
	// ReasonRedirected: the settings of the account send its sessions elsewhere.
	ReasonRedirected = "redirected"
	// ReasonSeveralRecords: it has a record in several accounts, and nothing decides.
	ReasonSeveralRecords = "several_records"
	// ReasonSwitched: it was recorded in another account than the one that it leads to now, as after a switch of ~/.claude. For
	// [AccountOfHook] the change of any link counts.
	ReasonSwitched = "switched"
	// ReasonNotCertain: its environment cannot be read, and it was recorded in another account than the one that ~/.claude
	// leads to. It may have been started there, or ~/.claude was switched since.
	ReasonNotCertain = "not_certain"
	// ReasonNoRecord: it has no record. Try again for a second or two, and then stop: some processes never write one.
	ReasonNoRecord = "no_record"
)

// ProcessAccount is the result of [AccountOfProcess].
type ProcessAccount struct {
	// Account is nil when it cannot be told, and Reason says why.
	Account *DetectedAccount `json:"account"`
	// SessionID is that of Record, nil when it has none that is valid.
	SessionID *string `json:"sessionId"`
	// Record is what the process last recorded, as Claude Code wrote it, nil when it has no record that is live, or several and
	// nothing decides. Only with a record is it certain that the process is a Claude Code. Its fields are Claude Code's and may change
	// or be missing. Numbers are [json.Number].
	Record map[string]any `json:"record"`
	// RecordedIn is the account with Record when Account is nil.
	RecordedIn *DetectedAccount `json:"recordedIn"`
	// Reason is empty when Account is given, else one of the constants above.
	Reason string `json:"reason"`
}

// MarshalJSON writes an empty reason as null.
func (p ProcessAccount) MarshalJSON() ([]byte, error) {
	type plain ProcessAccount
	return json.Marshal(struct {
		plain
		Reason any `json:"reason"`
	}{plain(p), nullable(p.Reason)})
}

// AccountOfProcess says which account a running Claude Code uses (B3), from the record that it keeps and, on Linux, from its
// environment. The result is never nil without an error. Its Account is nil when that cannot be told, and Reason says why.
//
// Without the environment, so on macOS and Windows, it is the account in which the process was recorded, unless ~/.claude is a link that
// leads elsewhere now. That can be wrong when a link was changed since the process started: B3 has the list.
//
// OverriddenBy is what replaces the login for this process, also CLAUDE_SECURESTORAGE_CONFIG_DIR when only the process has it.
// For a process that is no Claude Code it is the account that one started with the same environment would use.
//
// Test it with a child process: a record needs the start time of a process that runs.
func AccountOfProcess(in Inputs, pid int, opts DetectOptions) (res *ProcessAccount, err error) {
	defer func() { err = ioErr(err) }()
	none := func(reason string) (*ProcessAccount, error) { return &ProcessAccount{Reason: reason}, nil }
	if pid < 1 {
		return none(ReasonNoProcess)
	}
	if in.Processes == nil {
		return none(ReasonUnreadable)
	}
	before, st := in.Processes.Lookup(pid)
	if st != ProcFound {
		return none(notFound(st))
	}
	var env map[string]string
	if t, ok := in.Processes.(ProcessEnvironment); ok {
		if env, ok = t.Environ(pid); !ok {
			env = nil
		}
	}
	if home, set := env["HOME"]; !set {
		env = nil
	} else {
		if !flavorFor(in.Platform).isAbs(home) || !newWorld(in).sameDir(home, in.Home) {
			return none(ReasonOtherEnvironment) // it has another ~/.claude
		}
		in.Env = env
	}
	w := newWorld(in)
	w.noLogins = opts.NoLogins
	d, _ := w.detect()
	res = w.processAccount(pid, d, env != nil)
	if res.Account != nil && env != nil {
		res.Account.OverriddenBy = w.processOverriddenBy(res.Account.ConfigDir)
	}
	// another process can have got the number meanwhile
	if after, st := in.Processes.Lookup(pid); st != ProcFound {
		return none(notFound(st))
	} else if !reflect.DeepEqual(before, after) {
		return none(ReasonNoProcess)
	}
	return res, nil
}

func notFound(st LookupState) string {
	if st == ProcNone {
		return ReasonNoProcess
	}
	return ReasonUnreadable
}

// processRecord is a live record of a process.
type processRecord struct {
	account *DetectedAccount
	record  map[string]any
}

// recordsOf are the live records of a process in accounts, each directory once, and whether there are some of another
// pid domain.
func (w *world) recordsOf(pid int, accounts []DetectedAccount) (live []processRecord, foreign bool) {
	domain := ""
	if w.in.Processes != nil {
		domain = w.in.Processes.PidDomain()
	}
	for i, a := range accounts {
		r, ok := w.readJSONObject(w.p.join(a.ConfigDir, "sessions", strconv.Itoa(pid)+".json"))
		if !ok {
			continue
		}
		if w.sessionStatus(pid, r) == SessionLive {
			live = append(live, processRecord{&accounts[i], r})
		} else if dom := r["pidDomain"]; dom != nil && dom != domain {
			foreign = true
		}
	}
	return live, foreign
}

// processAccount decides between the records and the environment, whose account is the current one of d when it is known.
func (w *world) processAccount(pid int, d *Detected, envKnown bool) *ProcessAccount {
	live, foreign := w.recordsOf(pid, d.Accounts)
	def := w.configHome(DefaultName)
	path := w.env[EnvConfigDir]
	if path == "" {
		path = def
	}
	// an account that ~/.claude leads to can be another one tomorrow, so it takes the only record to know that it was not switched
	moves := w.canMove(path)
	own := -1 // the record in the account of the environment
	var state string
	if envKnown && d.Current != nil {
		state = w.stated(*d.Current).State
		for i, r := range live {
			if r.account.Key == d.Current.Key {
				own = i
			}
		}
	}
	res := &ProcessAccount{}
	take := func(r processRecord) {
		res.Record = r.record
		if id, ok := r.record["sessionId"].(string); ok && sessionIDPattern.MatchString(id) {
			res.SessionID = &id
		}
	}
	var looked []string // the directories whose settings matter
	if envKnown && d.Current != nil {
		looked = append(looked, d.Current.ConfigDir)
	}
	if len(live) == 1 {
		take(live[0])
		res.RecordedIn = live[0].account
		looked = append(looked, live[0].account.ConfigDir)
	}
	anyOf := func(is func(dir string) bool) bool {
		for _, dir := range looked {
			if is(dir) {
				return true
			}
		}
		return false
	}
	switch {
	case state == StateUnreadable || anyOf(w.settingsClosed):
		res.Reason = ReasonUnreadable
	case !envKnown && len(live) == 0 && foreign:
		res.Reason = ReasonOtherEnvironment
	case envKnown && state != StateOK:
		res.Reason = ReasonNoAccount
	case anyOf(func(dir string) bool { return w.redirectWarnings(dir) != nil }):
		res.Reason = ReasonRedirected
	case len(live) > 1 && (own < 0 || moves):
		res.Reason = ReasonSeveralRecords
	case envKnown && len(live) == 1 && own < 0:
		res.Reason = ReasonSwitched
	case !envKnown && len(live) == 1 && w.canMove(def) && w.key(def) != live[0].account.Key:
		res.Reason = ReasonNotCertain
	case len(live) == 0 && (!envKnown || moves):
		res.Reason = ReasonNoRecord
	default:
		res.RecordedIn = nil
		if !envKnown {
			res.Account = live[0].account
			break
		}
		res.Account = d.Current
		if own >= 0 {
			take(live[own])
		}
	}
	return res
}
