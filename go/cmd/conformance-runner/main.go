// Command conformance-runner reads one conformance case (conformance/FORMAT.md) on stdin, builds
// the fake world from it, runs the op through the public API and writes one JSON object to stdout.
package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	ma "github.com/PeterSR/claude-code-multi-account-spec/go"
)

type testCase struct {
	Platform        string                 `json:"platform"`
	CaseInsensitive bool                   `json:"caseInsensitive"`
	Home            string                 `json:"home"`
	Cwd             *string                `json:"cwd"`
	Env             map[string]string      `json:"env"`
	Options         caseOptions            `json:"options"`
	Now             time.Time              `json:"now"`
	Reserved        *[]string              `json:"reserved"`
	FS              map[string]ma.MemEntry `json:"fs"`
	Processes       map[string]procEntry   `json:"processes"`
	CallerPidDomain *string                `json:"callerPidDomain"`
	Op              struct {
		Name string          `json:"name"`
		Args json.RawMessage `json:"args"`
	} `json:"op"`
}

type caseOptions struct {
	TrustRepoMarkers  bool     `json:"trustRepoMarkers"`
	IgnoreHookEnv     bool     `json:"ignoreHookEnv"`
	CeilingDirs       []string `json:"ceilingDirs"`
	CanCreateSymlinks *bool    `json:"canCreateSymlinks"`
	UserName          string   `json:"userName"`
}

type procEntry struct {
	ProcStart   *string `json:"procStart"`
	ProcStartFt *string `json:"procStartFt"`
	PidDomain   string  `json:"pidDomain"`
	LookupError bool    `json:"lookupError"`
	// Env is the environment it was started with, nil when that cannot be read.
	Env map[string]string `json:"env"`
}

type fakeProcs struct {
	domain string
	table  map[string]procEntry
}

func (f fakeProcs) PidDomain() string { return f.domain }
func (f fakeProcs) Lookup(pid int) (ma.ProcessInfo, ma.LookupState) {
	e, ok := f.table[strconv.Itoa(pid)]
	switch {
	case !ok:
		return ma.ProcessInfo{}, ma.ProcNone
	case e.LookupError:
		return ma.ProcessInfo{}, ma.ProcError
	}
	return ma.ProcessInfo{Start: e.ProcStart, StartFt: e.ProcStartFt}, ma.ProcFound
}

func (f fakeProcs) Environ(pid int) (map[string]string, bool) {
	e := f.table[strconv.Itoa(pid)]
	return e.Env, e.Env != nil
}

var writeOps = map[string]bool{"publish_usage": true, "move_session": true, "create": true, "add_alias": true, "rename_alias": true, "remove_alias": true, "confirm_login": true, "handover_session": true, "mark_limited": true, "clear_limited": true, "adopt": true, "activate": true, "update_spec_file": true, "claim": true, "unclaim": true}

func main() {
	var c testCase
	if err := json.NewDecoder(os.Stdin).Decode(&c); err != nil {
		fmt.Fprintln(os.Stderr, "bad case:", err)
		os.Exit(2)
	}
	fsys := ma.NewMemFS(c.Platform, c.CaseInsensitive, c.Now)
	fsys.EnsureRoot(c.Home)
	cwd := "" // null: the working directory is gone
	if c.Cwd != nil {
		cwd = *c.Cwd
		fsys.EnsureRoot(cwd)
	}
	if err := fsys.Load(c.FS); err != nil {
		fmt.Fprintln(os.Stderr, "bad fs:", err)
		os.Exit(2)
	}
	domain := "host-1"
	if c.CallerPidDomain != nil {
		domain = *c.CallerPidDomain
	}
	var reserved []string
	if c.Reserved != nil {
		reserved = *c.Reserved
	} else {
		root := os.Getenv("CONFORMANCE_REPO_ROOT")
		if root == "" {
			root = "."
		}
		if b, err := os.ReadFile(filepath.Join(root, "spec", "reserved.json")); err == nil {
			reserved, _ = ma.ParseReserved(b)
		}
	}
	in := ma.Inputs{
		Env: c.Env, Cwd: cwd, Home: c.Home, Platform: c.Platform, CaseInsensitive: c.CaseInsensitive,
		FS: fsys, Clock: ma.FixedClock(c.Now), Processes: fakeProcs{domain, c.Processes},
		Reserved: reserved, UserName: c.Options.UserName,
		NoFileSymlinks: c.Options.CanCreateSymlinks != nil && !*c.Options.CanCreateSymlinks,
		HomeID:         func() string { return "h.0123456789ab" },
		TempSuffix:     func() string { return "1234.abcdef012345" },
	}
	opts := ma.ResolveOptions{TrustRepoMarkers: c.Options.TrustRepoMarkers, IgnoreHookEnv: c.Options.IgnoreHookEnv, CeilingDirs: c.Options.CeilingDirs}

	res, err := run(in, opts, c.Now, c.Op.Name, c.Op.Args)
	out := map[string]any{}
	if err != nil {
		var e *ma.Error
		if !errors.As(err, &e) {
			e = &ma.Error{Code: "INTERNAL", Message: err.Error()}
		}
		var path any
		if e.Path != "" {
			path = e.Path
		}
		fail := map[string]any{"code": e.Code, "path": path, "message": e.Message}
		if e.Target != "" {
			fail["target"] = e.Target
		}
		out["error"] = fail
	} else {
		out["result"] = res
	}
	if writeOps[c.Op.Name] {
		out["fs"] = fsys.Dump()
	}
	if err := json.NewEncoder(os.Stdout).Encode(out); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(in ma.Inputs, opts ma.ResolveOptions, now time.Time, op string, raw json.RawMessage) (any, error) {
	var a struct {
		Name               string                     `json:"name"`
		Path               string                     `json:"path"`
		Value              string                     `json:"value"`
		ClearAuthOverrides bool                       `json:"clearAuthOverrides"`
		ID                 string                     `json:"id"`
		From               string                     `json:"from"`
		To                 string                     `json:"to"`
		Overwrite          bool                       `json:"overwrite"`
		Force              bool                       `json:"force"`
		Entry              map[string]any             `json:"entry"`
		Window             string                     `json:"window"`
		Model              *string                    `json:"model"`
		Pool               string                     `json:"pool"`
		Current            string                     `json:"current"`
		Candidates         []string                   `json:"candidates"`
		Resolve            bool                       `json:"resolve"`
		Pid                any                        `json:"pid"`
		LastOn             string                     `json:"lastOn"`
		On                 json.RawMessage            `json:"on"`
		Cwd                string                     `json:"cwd"`
		Dir                string                     `json:"dir"`
		Patch              any                        `json:"patch"`
		FastForward        bool                       `json:"fastForward"`
		ExemptPids         []int                      `json:"exemptPids"`
		Ref                string                     `json:"ref"`
		Alias              string                     `json:"alias"`
		Link               bool                       `json:"link"`
		Account            string                     `json:"account"`
		SessionID          string                     `json:"sessionId"`
		Payload            any                        `json:"payload"`
		Names              []string                   `json:"names"`
		Usage              *ma.UsageInfo              `json:"usage"`
		Login              ma.Login                   `json:"login"`
		Report             ma.UsageReport             `json:"report"`
		Accounts           []json.RawMessage          `json:"accounts"`
		Scan               *bool                      `json:"scan"`
		Detected           bool                       `json:"detected"`
		Records            bool                       `json:"records"`
		Logins             *bool                      `json:"logins"`
		Env                map[string]string          `json:"env"`
		Change             ma.EnvDelta                `json:"change"`
		Detect             string                     `json:"detect"`
		At                 string                     `json:"at"`
		Source             map[string]*ma.UsageReport `json:"source"`
	}
	if len(raw) > 0 {
		if err := json.Unmarshal(raw, &a); err != nil {
			return nil, err
		}
	}
	if a.Source != nil {
		in.UsageSource = func(l ma.UsageLogin) (*ma.UsageReport, error) {
			if l.Login == nil {
				return a.Source[""], nil
			}
			return a.Source[l.Login.AccountUUID+"."+l.Login.OrganizationUUID], nil
		}
	}
	if op == "organizations_of" {
		found, err := ma.FindSession(in, a.Ref, ma.FindSessionOptions{NoLogins: true})
		if err != nil {
			return nil, err
		}
		if a.Detect == "" && a.At == "" {
			return ma.OrganizationsOf(in, found.Session, a.To)
		}
		acc, err := detected(in, a.Detect, a.At)
		if err != nil {
			return nil, err
		}
		return ma.OrganizationsFor(in, found.Session, acc)
	}
	if a.Detect != "" || a.At != "" {
		return runDetected(in, a.Detect, a.At, now, op, a.Window, a.Model, a.Cwd, a.Entry, pidOf(a.Pid), a.Records)
	}
	list := ma.DetectOptions{NoLogins: a.Logins != nil && !*a.Logins}
	model := ""
	if a.Model != nil {
		model = *a.Model
	}
	switch op {
	case "canonical_path":
		p, err := ma.CanonicalPath(in, a.Name)
		if err != nil {
			return nil, err
		}
		return map[string]string{"path": p}, nil
	case "discover":
		return ma.List(in)
	case "resolve":
		return ma.Resolve(in, opts)
	case "detect":
		return ma.Detect(in, list)
	case "account_at":
		return ma.AccountAt(in, a.Dir, list)
	case "account_of_file":
		of := ma.AccountOfFileOptions{NoLogins: list.NoLogins}
		if a.Detected {
			d, err := ma.Detect(in, ma.DetectOptions{NoLogins: true})
			if err != nil {
				return nil, err
			}
			of.Detected = d
		}
		acc, err := ma.AccountOfFile(in, a.Path, of)
		if err != nil {
			return nil, err
		}
		return map[string]any{"account": acc}, nil
	case "all_sessions":
		return ma.AllSessions(in)
	case "launch_env":
		return ma.LaunchEnv(in, opts)
	case "apply_env":
		before := []string{}
		for k, v := range a.Env {
			before = append(before, k+"="+v)
		}
		env := map[string]string{}
		for _, kv := range ma.ApplyEnv(in.Platform, before, a.Change) {
			i := 1 + strings.IndexByte(kv[1:], '=') // a name on Windows can start with =
			env[kv[:i]] = kv[i+1:]
		}
		return map[string]any{"env": env}, nil
	case "config_dir_key":
		key, err := ma.ConfigDirKey(in, a.Dir)
		if err != nil {
			return nil, err
		}
		return map[string]string{"key": key}, nil
	case "map_config_dir":
		return ma.MapConfigDir(in, a.Value)
	case "parse_marker":
		return ma.ParseMarker(in.FS, a.Path)
	case "create":
		return ma.Create(in, a.Name)
	case "env":
		return ma.Env(in, a.Name, ma.EnvOptions{ClearAuthOverrides: a.ClearAuthOverrides})
	case "credential_locations":
		return ma.CredentialLocations(in, a.Name)
	case "identity", "usage", "login":
		if a.Resolve {
			r, err := ma.Resolve(in, opts)
			if err != nil {
				return nil, err
			}
			if op == "identity" {
				return ma.IdentityFor(in, r)
			}
			if op == "login" {
				return ma.LoginFor(in, r)
			}
			return ma.UsageFor(in, r)
		}
		if op == "identity" {
			return ma.Identity(in, a.Name)
		}
		if op == "login" {
			return ma.LoginOf(in, a.Name)
		}
		return ma.Usage(in, a.Name)
	case "credentials":
		return ma.Credentials(in, a.Name)
	case "live_sessions":
		return ma.LiveSessions(in, a.Name, ma.LiveSessionsOptions{Records: a.Records})
	case "handover_session":
		return ma.HandoverSession(in, a.ID, a.From, a.To, ma.HandoverOptions{Overwrite: a.Overwrite, Force: a.Force, FastForward: a.FastForward})
	case "plan_move":
		return ma.PlanMove(in, a.Ref, a.To)
	case "move_session":
		return ma.MoveSession(in, a.Ref, a.To, ma.MoveOptions{Force: a.Force})
	case "hops_of":
		hops, err := ma.HopsOf(in, a.Ref)
		if err != nil {
			return nil, err
		}
		return map[string]any{"hops": hops}, nil
	case "ancestors":
		entries, err := ma.Ancestors(in, a.Ref)
		if err != nil {
			return nil, err
		}
		return map[string]any{"entries": entries}, nil
	case "parse_session_ref":
		return ma.ParseSessionRef(a.Ref)
	case "format_session_ref":
		ref, err := ma.FormatSessionRef(a.Account, a.SessionID)
		if err != nil {
			return nil, err
		}
		return map[string]string{"ref": ref}, nil
	case "locate_session":
		entries, err := locate(in, a.ID, a.Accounts, a.Scan != nil && !*a.Scan)
		if err != nil {
			return nil, err
		}
		return map[string]any{"entries": entries}, nil
	case "sessions_for_all":
		sessions, err := ma.SessionsForAll(in, a.Cwd)
		if err != nil {
			return nil, err
		}
		return map[string]any{"sessions": sessions}, nil
	case "select_accounts":
		accounts, err := ma.SelectAccounts(in, a.Names, list)
		if err != nil {
			return nil, err
		}
		return map[string]any{"accounts": accounts}, nil
	case "resolve_reference":
		return ma.ResolveReference(in, a.Ref)
	case "homes":
		homes, err := ma.Homes(in)
		if err != nil {
			return nil, err
		}
		return map[string]any{"homes": homes}, nil
	case "add_alias":
		return ma.AddAlias(in, a.Ref, a.Alias, ma.AliasOptions{Link: a.Link})
	case "rename_alias":
		return ma.RenameAlias(in, a.Alias, a.To)
	case "remove_alias":
		return ma.RemoveAlias(in, a.Alias, ma.AliasOptions{Link: a.Link})
	case "confirm_login":
		return ma.ConfirmLogin(in, a.Ref)
	case "publish_usage":
		path, err := ma.PublishUsage(in, a.Login, a.Report)
		if err != nil {
			return nil, err
		}
		return map[string]string{"path": path}, nil
	case "limit_from_usage":
		return map[string]any{"entries": signalEntries(ma.LimitFromUsage(a.Usage, now))}, nil
	case "limit_from_status_line":
		return map[string]any{"entries": signalEntries(ma.LimitFromStatusLine(a.Payload, now))}, nil
	case "mark_limited":
		if a.Resolve {
			r, err := ma.Resolve(in, opts)
			if err != nil {
				return nil, err
			}
			return ma.MarkLimitedFor(in, r, limitEntry(a.Entry))
		}
		return ma.MarkLimited(in, a.Name, limitEntry(a.Entry))
	case "clear_limited":
		return ma.ClearLimited(in, a.Name, a.Window, a.Model)
	case "available":
		return ma.Available(in, a.Name, now, model)
	case "pick":
		return ma.Pick(in, a.Pool, now, model)
	case "next":
		return ma.Next(in, a.Pool, a.Current, now, model)
	case "pick_from":
		return ma.PickFrom(in, a.Candidates, now, model)
	case "next_from":
		return ma.NextFrom(in, a.Candidates, a.Current, now, model)
	case "limits":
		return ma.Limits(in, a.Name)
	case "available_at":
		return ma.AvailableAt(in, a.Name, now, model)
	case "pool_members":
		return ma.PoolMembers(in, a.Pool)
	case "find_session":
		find := ma.FindSessionOptions{LastOn: a.LastOn, NoLogins: list.NoLogins}
		if len(a.On) > 0 && a.On[0] == '"' {
			if err := json.Unmarshal(a.On, &find.On); err != nil {
				return nil, err
			}
		} else if len(a.On) > 0 {
			var which struct{ Detect, At string }
			if err := json.Unmarshal(a.On, &which); err != nil {
				return nil, err
			}
			acc, err := detected(in, which.Detect, which.At)
			if err != nil {
				return nil, err
			}
			find.OnAccount = acc
		}
		return ma.FindSession(in, a.ID, find)
	case "account_of_hook":
		return ma.AccountOfHook(in, a.Payload, list)
	case "account_of_process":
		return ma.AccountOfProcess(in, pidOf(a.Pid), list)
	case "session_of_pid":
		return ma.SessionOfPid(in, a.Name, pidOf(a.Pid))
	case "os_dirs":
		return ma.OSDirs(in), nil
	case "project_slug":
		return map[string]string{"slug": ma.ProjectSlug(a.Cwd)}, nil
	case "sessions_for":
		return ma.SessionsFor(in, a.Name, a.Cwd)
	case "spec_file":
		return ma.SpecFile(in, a.Name)
	case "update_spec_file":
		return ma.UpdateSpecFileValue(in, a.Name, a.Patch)
	case "claim":
		return ma.Claim(in, a.Name, a.Dir)
	case "unclaim":
		return ma.Unclaim(in, a.Name, a.Dir)
	case "slot":
		return ma.Slot(in)
	case "adopt":
		return ma.Adopt(in, a.Name, ma.SlotOptions{Force: a.Force, ExemptPids: a.ExemptPids})
	case "activate":
		return ma.Activate(in, a.Name, ma.SlotOptions{Force: a.Force, ExemptPids: a.ExemptPids})
	}
	return nil, &ma.Error{Code: "UNSUPPORTED_OP", Message: "op not implemented: " + op}
}

func pidOf(v any) int {
	if f, ok := v.(float64); ok && f == float64(int(f)) {
		return int(f)
	}
	return 0
}

// locate runs LocateSession when there is nothing in the arguments that needs the options. An account is a reference,
// or an object that says which account object it stands for.
func locate(in ma.Inputs, id string, accounts []json.RawMessage, noScan bool) ([]ma.SessionLocation, error) {
	opts := ma.LocateOptions{NoScan: noScan}
	if accounts != nil {
		opts.References = []string{}
	}
	for _, raw := range accounts {
		var which struct{ Detect, At string }
		if raw[0] == '"' {
			var ref string
			if err := json.Unmarshal(raw, &ref); err != nil {
				return nil, err
			}
			opts.References = append(opts.References, ref)
		} else if err := json.Unmarshal(raw, &which); err != nil {
			return nil, err
		} else {
			acc, err := detected(in, which.Detect, which.At)
			if err != nil {
				return nil, err
			}
			opts.Accounts = append(opts.Accounts, acc)
		}
	}
	if opts.Accounts == nil && !noScan {
		return ma.LocateSession(in, id, opts.References...)
	}
	return ma.LocateSessionWith(in, id, opts)
}

// runDetected runs an op on an account from AccountAt when at is given, else from Detect: the current one, or the one
// with the given key.
func runDetected(in ma.Inputs, which, at string, now time.Time, op, window string, model *string, cwd string, entry map[string]any, pid int, records bool) (any, error) {
	acc, err := detected(in, which, at)
	if err != nil {
		return nil, err
	}
	m := ""
	if model != nil {
		m = *model
	}
	switch op {
	case "login":
		return ma.LoginFor(in, acc)
	case "identity":
		return ma.IdentityFor(in, acc)
	case "usage":
		return ma.UsageFor(in, acc)
	case "credentials":
		return ma.CredentialsFor(in, acc)
	case "limits":
		return ma.LimitsFor(in, acc)
	case "available":
		return ma.AvailableFor(in, acc, now, m)
	case "available_at":
		return ma.AvailableAtFor(in, acc, now, m)
	case "mark_limited":
		return ma.MarkLimitedFor(in, acc, limitEntry(entry))
	case "clear_limited":
		return ma.ClearLimitedFor(in, acc, window, model)
	case "live_sessions":
		return ma.LiveSessionsFor(in, acc, ma.LiveSessionsOptions{Records: records})
	case "session_of_pid":
		return ma.SessionOfPidFor(in, acc, pid)
	case "credential_locations":
		return ma.CredentialLocationsFor(in, acc)
	case "sessions_for":
		return ma.SessionsForAccount(in, acc, cwd)
	}
	return nil, &ma.Error{Code: "UNSUPPORTED_OP", Message: "op does not take an account: " + op}
}

func detected(in ma.Inputs, which, at string) (acc *ma.DetectedAccount, err error) {
	if at != "" {
		return ma.AccountAt(in, at, ma.DetectOptions{})
	}
	d, err := ma.Detect(in, ma.DetectOptions{})
	if err != nil {
		return nil, err
	}
	if which == "current" {
		return d.Current, nil
	}
	for i := range d.Accounts {
		if d.Accounts[i].Key == which {
			acc = &d.Accounts[i]
		}
	}
	return acc, nil
}

// signalEntries writes limit entries the way the cases spell them: window, model, until, reason.
func signalEntries(entries []ma.LimitEntry) []map[string]any {
	out := make([]map[string]any, 0, len(entries))
	for _, e := range entries {
		var model any
		if e.Model != nil {
			model = *e.Model
		}
		out = append(out, map[string]any{"window": e.Window, "model": model, "until": e.Until.UTC().Format("2006-01-02T15:04:05Z"), "reason": e.Reason})
	}
	return out
}

// limitEntry converts a case's entry to the typed LimitEntry. An entry that cannot be converted
// (wrong types, an until that is not an RFC 3339 instant) becomes an entry with an empty window,
// which the library rejects as INVALID_ENTRY after the account gate.
func limitEntry(e map[string]any) ma.LimitEntry {
	bad := ma.LimitEntry{}
	win, ok := e["window"].(string)
	if !ok {
		return bad
	}
	out := ma.LimitEntry{Window: win}
	switch mv := e["model"].(type) {
	case nil:
	case string:
		out.Model = &mv
	default:
		return bad
	}
	us, ok := e["until"].(string)
	if !ok {
		return bad
	}
	if out.Until, ok = ma.ParseInstant(us); !ok {
		return bad
	}
	for k, dst := range map[string]*string{"reason": &out.Reason, "updatedBy": &out.UpdatedBy} {
		if v, has := e[k]; has {
			s, ok := v.(string)
			if !ok {
				return bad
			}
			*dst = s
		}
	}
	return out
}
