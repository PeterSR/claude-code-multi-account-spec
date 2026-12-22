package multiaccount

import (
	"encoding/json"
	"slices"
	"sort"
	"strings"
)

// LaunchResult is the result of [LaunchEnv]. A struct that embeds it takes over its MarshalJSON, and loses its own
// fields in JSON.
type LaunchResult struct {
	// EnvDelta is the change to the environment. Give it to [ApplyEnv].
	EnvDelta
	// Account is the name of the account, empty when CLAUDE_CONFIG_DIR names a directory without one. When what
	// applies is default and ~/.claude leads to a named account, this is that name, and the login that runs can be
	// another: take it from Current of [Detect].
	Account string `json:"account"`
	// Source says what decided: env, config-dir, marker-file, claim or default.
	Source string `json:"source"`
	// Candidates are the accounts there were to choose from, in order, when a marker names several or a pool.
	Candidates []string  `json:"candidates"`
	Warnings   []Warning `json:"warnings"`
	// OverriddenBy lists what replaces the login of the account and is still there after the change.
	OverriddenBy []string `json:"overriddenBy"`
}

// MarshalJSON writes an empty account as null.
func (r LaunchResult) MarshalJSON() ([]byte, error) {
	type plain LaunchResult
	return json.Marshal(struct {
		Account any `json:"account"`
		plain
	}{nullable(r.Account), plain(r)})
}

// LaunchEnv says how to start Claude Code in the working directory (A4), on the account that applies there. With one
// account that is no change to speak of. Never start Claude Code when it gives an error: it would run on the
// wrong account.
func LaunchEnv(in Inputs, opts ResolveOptions) (res *LaunchResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	w.needNames = true
	r, err := w.resolve(opts)
	if err != nil {
		return nil, err
	}
	res = &LaunchResult{Account: deref(r.Account), Source: r.Source, Candidates: r.Candidates, OverriddenBy: r.OverriddenBy}
	for _, x := range r.Warnings {
		if x.Code != WarnEnvNotApplied { // the change applies it
			res.Warnings = append(res.Warnings, x)
		}
	}
	unchanged := EnvDelta{Set: map[string]string{}, Unset: []string{EnvSecureStorageConfigDir}}
	use := func(d DetectedAccount) { res.Account, res.EnvDelta = d.Name, d.LaunchEnv }
	isDefault := res.Account == DefaultName
	switch {
	case r.Source == SourceConfigDir:
		if isDefault {
			res.Account = w.plainClaude().Name
		}
		res.EnvDelta = unchanged
	case r.Pool != nil:
		if err := w.launchFromPool(*r.Pool, *r.MatchedPath, res); err != nil {
			return nil, err
		}
	case isDefault:
		use(w.plainClaude())
		if r.Source == SourceDefault && !w.slotManaged() {
			res.EnvDelta = unchanged
			named := slices.ContainsFunc(w.counted(), func(a *acct) bool { return a.name != DefaultName })
			if named && !w.counts(w.account(DefaultName)) {
				res.Warnings = append(res.Warnings, warn(WarnDefaultUnused, ""))
			}
		}
	default:
		use(w.detected(w.account(res.Account)))
	}
	if r.Source == SourceDefault {
		for _, a := range w.listAccounts() {
			if a.state != StateOK {
				res.Warnings = append(res.Warnings, warn(WarnAccountUnavailable, w.entryOf(a.name)))
			}
		}
	}
	if w.hookDropped {
		for _, k := range []string{EnvConfigDir, EnvMultiAccount, EnvSource} {
			if _, set := res.Set[k]; !set && !slices.Contains(res.Unset, k) {
				res.Unset = append(res.Unset, k)
			}
		}
		sort.Strings(res.Unset)
	}
	res.OverriddenBy = slices.DeleteFunc(res.OverriddenBy, func(k string) bool { return k == EnvSecureStorageConfigDir })
	res.Warnings = nonNil(res.Warnings)
	sortWarnings(res.Warnings)
	return res, nil
}

// launchFromPool picks a member as Pick does. When all have run out it is the first one that is not signed in to
// another login than it is meant for.
func (w *world) launchFromPool(pool, marker string, res *LaunchResult) error {
	if err := w.claimsKnown(); err != nil {
		return err
	}
	members, err := w.members(pool)
	if err != nil {
		return err
	}
	if err := w.needClock(); err != nil {
		return err
	}
	res.Candidates = members
	picked := w.firstAvailable(members, w.now, "").Account
	if picked == nil {
		i := slices.IndexFunc(members, func(n string) bool { return !w.isOtherLogin(w.account(n)) })
		if i < 0 {
			return newError(CodeAccountNotFound, marker, "no account of the pool %q can be used", pool)
		}
		picked = &members[i]
	}
	d := w.plainClaude()
	if *picked != DefaultName {
		d = w.detected(w.account(*picked))
	}
	res.Account, res.EnvDelta = d.Name, d.LaunchEnv
	res.OverriddenBy = w.overriddenBy(d.ConfigDir, false)
	res.Warnings = append(res.Warnings, w.memberWarnings(*picked)...)
	res.Warnings = append(res.Warnings, w.redirectWarnings(d.ConfigDir)...)
	return nil
}

// memberWarnings are those that [Resolve] gives an account it is told to use.
func (w *world) memberWarnings(name string) []Warning {
	var out []Warning
	if name != DefaultName && w.isReserved(name) {
		out = append(out, warn(WarnReservedName, ""))
	}
	return append(out, loginWarnings(w.checkLogin(w.account(name), w.globalConfigPath(name)), "")...)
}

// ApplyEnv makes a change to an environment in the form of [os.Environ] and gives it in that of [os/exec.Cmd.Env].
// The change comes from [LaunchEnv] or from an account of [Detect]. platform is that of [Inputs]: on Windows names
// compare without case. Every other entry stays as it is and in its order, also one that is not a variable.
func ApplyEnv(platform string, env []string, change EnvDelta) []string {
	norm := func(name string) string {
		if platform == PlatformWin32 {
			return fold(name)
		}
		return name
	}
	changed := map[string]bool{}
	set := make([]string, 0, len(change.Set))
	for _, k := range change.Unset {
		changed[norm(k)] = true
	}
	for k, v := range change.Set {
		changed[norm(k)] = true
		set = append(set, k+"="+v)
	}
	sort.Strings(set)
	out := make([]string, 0, len(env)+len(set))
	for _, kv := range env {
		// the names of Windows' own entries, such as =C:=C:\x, start with =
		if name, _, ok := strings.Cut(kv, "="); ok && changed[norm(name)] {
			continue
		}
		out = append(out, kv)
	}
	return append(out, set...)
}
