package multiaccount

import (
	"encoding/json"
	"slices"
	"strings"
)

// DetectedAccount is an account that [Detect] found. Give it to the operations whose names end in For, such as
// [LoginFor] and [UsageFor], to read its data, and its LaunchEnv to [ApplyEnv] to start Claude Code on it.
type DetectedAccount struct {
	// Name is empty when Kind is [KindForeign].
	Name string `json:"name"`
	// Home is the id of a managed home, nil for another.
	Home *string `json:"home"`
	// Kind is managed, plain, default or foreign. Most programs do not need it.
	Kind string `json:"kind"`
	// Aliases are all its names.
	Aliases []string `json:"aliases"`
	// ConfigDir holds its sessions and settings. Do not export it as CLAUDE_CONFIG_DIR: use LaunchEnv.
	ConfigDir string `json:"configDir"`
	// GlobalConfig is the path of its .claude.json, which may not exist.
	GlobalConfig string `json:"globalConfig"`
	// Login is who is signed in, nil when nobody is.
	Login *Login `json:"login"`
	// Key is what to store data about this account under. It survives a switch and a rename of a managed home.
	Key string `json:"key"`
	// LaunchEnv is the change that starts Claude Code on this account.
	LaunchEnv EnvDelta `json:"launchEnv"`
}

func nullable(s string) any {
	if s == "" {
		return nil
	}
	return s
}

// MarshalJSON writes an empty name as null.
func (a DetectedAccount) MarshalJSON() ([]byte, error) {
	type plain DetectedAccount
	return json.Marshal(struct {
		Name any `json:"name"`
		plain
	}{nullable(a.Name), plain(a)})
}

// UnavailableAccount is a directory or link that is there but cannot be looked into, for example because its
// drive is not mounted. A program that deletes data about accounts it no longer finds has to keep that of these.
type UnavailableAccount struct {
	// Name is empty when Kind is [KindForeign].
	Name string `json:"name"`
	// Home is the id of a managed home, nil for another.
	Home      *string `json:"home"`
	Kind      string  `json:"kind"`
	ConfigDir string  `json:"configDir"`
	Key       string  `json:"key"`
	// State is dangling, unreadable or conflict.
	State string `json:"state"`
}

// MarshalJSON writes an empty name as null.
func (a UnavailableAccount) MarshalJSON() ([]byte, error) {
	type plain UnavailableAccount
	return json.Marshal(struct {
		Name any `json:"name"`
		plain
	}{nullable(a.Name), plain(a)})
}

// Detected is the result of [Detect].
type Detected struct {
	// Accounts are the accounts to read, each directory once.
	Accounts []DetectedAccount `json:"accounts"`
	// Current is the account this process runs on, nil when it is on none. Its directory is in Accounts too, or
	// in Unavailable. Its GlobalConfig, Login and LaunchEnv are the ones in use now.
	Current     *DetectedAccount     `json:"current"`
	Unavailable []UnavailableAccount `json:"unavailable"`
	Warnings    []Warning            `json:"warnings"`
}

// DetectOptions are the options of [Detect].
type DetectOptions struct {
	// NoLogins leaves out what takes reading a file of each account: Login is nil and nothing is said about
	// settings that send sessions elsewhere. It is for programs that run on every repaint.
	NoLogins bool
}

// Detect finds the Claude Code accounts on this machine (A2), one or several. A machine where Claude Code has not
// been used gives CLAUDE_NOT_FOUND.
func Detect(in Inputs, opts DetectOptions) (res *Detected, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	w.needHome, w.noLogins = true, opts.NoLogins
	if err := w.homeReadable(); err != nil {
		return nil, err
	}
	if _, err := w.fs.ReadDir(w.homesDir()); err != nil && !isErrno(err, ENOENT, ENOTDIR) {
		return nil, err
	}
	d := w.detect()
	if len(d.Accounts) == 0 && len(d.Unavailable) == 0 {
		return nil, newError(CodeClaudeNotFound, w.configHome(DefaultName), "Claude Code has not been used here: there is no ~/.claude and no other account")
	}
	return d, nil
}

func (w *world) detect() *Detected {
	d := &Detected{Accounts: []DetectedAccount{}, Unavailable: []UnavailableAccount{}}
	unavailable := func(a *acct, kind, name string) {
		d.Unavailable = append(d.Unavailable, UnavailableAccount{Name: name, Home: optStr(a.home), Kind: kind, ConfigDir: a.dir, Key: w.key(a.dir), State: a.state})
	}
	for _, a := range w.counted() {
		d.Accounts = append(d.Accounts, w.detected(a))
	}
	for _, a := range w.listAccounts() {
		if a.state != StateOK {
			unavailable(a, a.kind(), a.name)
		}
	}
	for _, a := range w.unnamedHomes() {
		if a.state == StateOK {
			d.Accounts = append(d.Accounts, w.detected(a))
		} else {
			unavailable(a, KindManaged, a.name)
		}
	}
	d.Warnings = append([]Warning{}, w.warns...)
	foreign, unusable := w.otherEntries()
	for _, a := range foreign {
		if a.state == StateOK {
			d.Accounts = append(d.Accounts, w.foreign(a.dir))
		} else {
			unavailable(a, KindForeign, "")
		}
	}
	d.Warnings = append(d.Warnings, unusable...)
	w.addCurrent(d)
	listed := dirSet{}
	for _, a := range d.Accounts {
		listed.add(w, a.ConfigDir)
	}
	d.Warnings = slices.DeleteFunc(d.Warnings, func(x Warning) bool { return x.Code == WarnNameNotUsable && listed.has(w, x.Path) })
	if !w.noLogins {
		for _, a := range d.Accounts {
			d.Warnings = append(d.Warnings, w.redirectWarnings(a.ConfigDir)...)
		}
	}
	sortWarnings(d.Warnings)
	return d
}

// entryOf is the path of the entry in the home directory that an account goes by.
func (w *world) entryOf(name string) string {
	if name == DefaultName {
		return w.configHome(name)
	}
	return w.entryPath(name)
}

// detected describes an account by its own directory.
func (w *world) detected(a *acct) DetectedAccount {
	if a.name == DefaultName && (a.home == "" || !w.slotManaged()) || w.usesDefaultConfig(a) {
		return w.asDefault(a)
	}
	dir := w.realDir(a)
	return w.describe(a, dir, w.globalConfigForHome(dir), w.launchDelta(a.name, dir))
}

// asDefault describes an account as plain claude uses it.
func (w *world) asDefault(a *acct) DetectedAccount {
	return w.describe(a, a.dir, w.ownGlobalConfigPath(DefaultName), w.launchEnv(DefaultName, false))
}

// plainClaude is what claude runs on when CLAUDE_CONFIG_DIR is not set. The account in a managed slot is given
// by its own path, so that a later switch does not change it.
func (w *world) plainClaude() DetectedAccount {
	a := w.account(DefaultName)
	if a.rep != nil {
		a = a.rep // default is a name to use only when there is no other
	}
	if w.slotManaged() {
		return w.detected(a)
	}
	d := w.asDefault(a)
	d.ConfigDir = w.configHome(DefaultName)
	return d
}

func (w *world) describe(a *acct, dir, globalConfig string, env EnvDelta) DetectedAccount {
	return DetectedAccount{Name: a.name, Home: optStr(a.home), Kind: a.kind(), Aliases: a.aliases(), ConfigDir: dir,
		GlobalConfig: globalConfig, Login: w.loginUnlessLeftOut(globalConfig), Key: w.key(dir), LaunchEnv: env}
}

func (w *world) foreign(dir string) DetectedAccount {
	gc := w.globalConfigForHome(dir)
	return DetectedAccount{Kind: KindForeign, Aliases: []string{}, ConfigDir: dir, GlobalConfig: gc,
		Login: w.loginUnlessLeftOut(gc), Key: w.key(dir), LaunchEnv: w.launchDelta("", dir)}
}

func (w *world) loginUnlessLeftOut(gc string) *Login {
	if w.noLogins {
		return nil
	}
	return w.loginAt(gc)
}

// addCurrent fills in the account this process runs on, by CLAUDE_CONFIG_DIR alone.
func (w *world) addCurrent(d *Detected) {
	v := w.env[EnvConfigDir]
	if v == "" {
		if def := w.listAccounts()[0]; w.counts(def) && (def.state != StateDangling || w.hasHomeConfig()) {
			c := w.plainClaude()
			d.Current = &c
		}
		return
	}
	if !w.p.isAbs(v) {
		return
	}
	fi, err := w.fs.Stat(v)
	if isErrno(err, ENOENT, ENOTDIR, ELOOP) || err == nil && fi.Type != TypeDir {
		return
	}
	c := w.foreign(v)
	d.Current = &c
	mapped := w.mapConfigDir(v).account
	if mapped != "" {
		a := w.account(mapped)
		if mapped == DefaultName && a.rep != nil {
			a = a.rep
		}
		c.Name, c.Home, c.Kind, c.Aliases = a.name, optStr(a.home), a.kind(), a.aliases()
		c.LaunchEnv = w.launchDelta(a.name, v)
		if a.home != "" {
			c.LaunchEnv = w.launchDelta("", v)
		}
	}
	for i, a := range d.Accounts {
		if a.Key != c.Key && !w.sameDir(a.ConfigDir, v) {
			continue
		}
		c.Key = a.Key
		if mapped == "" {
			c.Name, c.Home, c.Kind, c.Aliases = a.Name, a.Home, a.Kind, a.Aliases
		}
		if mapped == DefaultName && !w.slotManaged() {
			d.Accounts[i].GlobalConfig, d.Accounts[i].Login, d.Accounts[i].LaunchEnv = c.GlobalConfig, c.Login, c.LaunchEnv
		}
		return
	}
	for _, a := range d.Unavailable {
		if a.Key == c.Key {
			c.Name, c.Home, c.Kind = a.Name, a.Home, a.Kind
			if a.Name != "" && a.Name != deref(a.Home) {
				c.Aliases = []string{a.Name}
			}
			return
		}
	}
	if err != nil || w.closed(v) {
		d.Unavailable = append(d.Unavailable, UnavailableAccount{Name: c.Name, Home: c.Home, Kind: c.Kind, ConfigDir: v, Key: c.Key, State: StateUnreadable})
		return
	}
	d.Accounts = append(d.Accounts, c)
}

func deref(s *string) string {
	if s == nil {
		return ""
	}
	return *s
}

// otherEntries are the directories ~/.claude-<x> whose x is not a name but that Claude Code has run on. Those that
// only have upper case letters too many can be used as they are. For the others, most often copies, there is a
// warning. A link to an account that has a name is neither.
func (w *world) otherEntries() (usable []*acct, unusable []Warning) {
	names, _ := w.fs.ReadDir(w.in.Home)
	known := append(append([]*acct{}, w.listAccounts()...), w.unnamedHomes()...)
	seen := dirSet{}
	for _, a := range known {
		if a.state == StateOK {
			seen.add(w, a.dir)
		}
	}
	for _, n := range names {
		x, ok := strings.CutPrefix(n, ".claude-")
		if !ok || ValidName(x) && x != DefaultName {
			continue
		}
		dir := w.p.join(w.in.Home, n)
		state, isDir := w.entryState(dir)
		if state == StateOK && (!isDir || !w.hasEvidence(dir) || seen.has(w, dir)) {
			continue
		}
		if _, err := w.fs.Lstat(dir); isErrno(err, ENOENT) {
			continue // it has just been removed
		}
		if !ValidName(fold(x)) {
			if state == StateOK {
				unusable = append(unusable, warn(WarnNameNotUsable, dir))
			}
			continue
		}
		if state == StateOK {
			seen.add(w, dir)
		}
		usable = append(usable, &acct{dir: dir, state: state})
	}
	return usable, unusable
}

// redirectWarnings says that the settings of an account set CLAUDE_CONFIG_DIR, so that its sessions are elsewhere.
func (w *world) redirectWarnings(configDir string) []Warning {
	env, _ := w.settingsEnv(configDir)
	to := env[EnvConfigDir]
	if to == "" || w.p.isAbs(to) && w.key(to) == w.key(configDir) {
		return nil
	}
	return []Warning{{Code: WarnConfigDirRedirected, Path: w.p.join(configDir, "settings.json"),
		Message: "the settings of this account set CLAUDE_CONFIG_DIR, so its sessions are in " + to}}
}

// AccountPlace says where an account is: an account from [Detect] or a [*Resolution].
type AccountPlace interface{ accountPlace() }

func (DetectedAccount) accountPlace() {}
func (*Resolution) accountPlace()     {}

type place struct {
	name                    *string
	configDir, globalConfig string
}

// placeOf is false for a nil account and for a resolution without a directory.
func placeOf(a AccountPlace) (place, bool) {
	switch t := a.(type) {
	case DetectedAccount:
		return place{optStr(t.Name), t.ConfigDir, t.GlobalConfig}, true
	case *DetectedAccount:
		if t != nil {
			return placeOf(*t)
		}
	case *Resolution:
		if t != nil && t.ConfigDir != nil && t.GlobalConfig != nil {
			return place{t.Account, *t.ConfigDir, *t.GlobalConfig}, true
		}
	}
	return place{}, false
}

func mustPlace(a AccountPlace) (place, error) {
	p, ok := placeOf(a)
	if !ok {
		return p, newError(CodeAccountNotFound, "", "there is no account directory: none was found, or it is a pool")
	}
	return p, nil
}
