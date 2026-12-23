package multiaccount

import (
	"encoding/json"
	"fmt"
	"slices"
	"strings"
)

// DetectedAccount is an account as [Detect], [SelectAccounts] and [AccountAt] describe it. Give it to the operations
// whose names end in For, such as [LoginFor] and [UsageFor], to read its data, and its LaunchEnv to [ApplyEnv] to
// start Claude Code on it. A struct that embeds it takes over its MarshalJSON, and loses its own fields in JSON.
type DetectedAccount struct {
	// Name is empty when Kind is [KindCustom].
	Name string `json:"name"`
	// Label is what to show to a person: the name, or the directory of an account without one. Not a reference: use Name or
	// ConfigDir for that.
	Label string `json:"label"`
	// Home is the id of a managed home, empty for another.
	Home string `json:"home"`
	// Kind is managed, plain, default or custom. Most programs do not need it.
	Kind string `json:"kind"`
	// Aliases are all its names.
	Aliases []string `json:"aliases"`
	// ConfigDir holds its sessions and settings. Do not export it as CLAUDE_CONFIG_DIR: use LaunchEnv.
	ConfigDir string `json:"configDir"`
	// ProjectsDir is where its transcripts are, links followed. Two accounts can share one. A path found by walking it goes
	// to [AccountOfFile]. It may not exist.
	ProjectsDir string `json:"projectsDir"`
	// GlobalConfig is the path of its .claude.json, which may not exist.
	GlobalConfig string `json:"globalConfig"`
	// Login is who is signed in, nil when nobody is.
	Login *Login `json:"login"`
	// Key is what to store data about this account under. It survives a switch and a rename of a managed home.
	Key string `json:"key"`
	// LaunchEnv is the change that starts Claude Code on this account. Check OverriddenBy: an API key in the environment
	// still replaces this login.
	LaunchEnv EnvDelta `json:"launchEnv"`
	// OverriddenBy names what still replaces the login when Claude Code is started with LaunchEnv, from the environment of
	// this process and the settings of the account. It is empty when nothing does, and nil when it was not read, which is
	// only so with [DetectOptions.NoLogins].
	OverriddenBy []string `json:"overriddenBy"`
	// State is about the directory: [StateOK], [StateGone] or [StateUnreadable]. Gone means that it is not there, while the
	// directory that would hold it can be listed. That is normal for default and for a new account, and for custom it means
	// that Claude Code would start signed out in a new directory. Unreadable means that nobody can tell now: it cannot be
	// looked into, or it may be on a drive that is not mounted. Pass over an account that is gone, and stop at one that is
	// unreadable. Only [AccountAt] and [AccountOfFile] give it, and it is empty elsewhere.
	State string `json:"state,omitempty"`
}

func nullable(s string) any {
	if s == "" {
		return nil
	}
	return s
}

// MarshalJSON writes an empty name or home as null.
func (a DetectedAccount) MarshalJSON() ([]byte, error) {
	type plain DetectedAccount
	return json.Marshal(struct {
		Name any `json:"name"`
		Home any `json:"home"`
		plain
	}{nullable(a.Name), nullable(a.Home), plain(a)})
}

// UnavailableAccount is a directory or link that is there but cannot be looked into, for example because its
// drive is not mounted. A program that deletes data about accounts it no longer finds has to keep that of these.
// A struct that embeds it takes over its MarshalJSON, and loses its own fields in JSON.
type UnavailableAccount struct {
	// Name is empty when Kind is [KindCustom].
	Name string `json:"name"`
	// Label is what to show to a person, as in [DetectedAccount].
	Label string `json:"label"`
	// Home is the id of a managed home, empty for another.
	Home      string `json:"home"`
	Kind      string `json:"kind"`
	ConfigDir string `json:"configDir"`
	Key       string `json:"key"`
	// State is gone, unreadable (both as in [DetectedAccount]) or conflict.
	State string `json:"state"`
}

// MarshalJSON writes an empty name or home as null.
func (a UnavailableAccount) MarshalJSON() ([]byte, error) {
	type plain UnavailableAccount
	return json.Marshal(struct {
		Name any `json:"name"`
		Home any `json:"home"`
		plain
	}{nullable(a.Name), nullable(a.Home), plain(a)})
}

// Detected is the result of [Detect].
type Detected struct {
	// Accounts are the accounts to read, each directory once.
	Accounts []DetectedAccount `json:"accounts"`
	// Current is the account this process runs on, nil when it is on none. Its directory is in Accounts too, or
	// in Unavailable. Its GlobalConfig, Login and LaunchEnv are the ones in use now.
	Current *DetectedAccount `json:"current"`
	// Default is what plain claude uses: what Current would be without CLAUDE_CONFIG_DIR. It is nil when plain claude
	// has not been used. When CLAUDE_CONFIG_DIR means ~/.claude it is Current. It can be signed in to another login than the
	// entry of Accounts with the same Key.
	Default     *DetectedAccount     `json:"default"`
	Unavailable []UnavailableAccount `json:"unavailable"`
	// Complete says that everything could be listed, Unavailable is empty and CLAUDE_CONFIG_DIR does not name a
	// missing directory. It says nothing about custom directories, except the one this process runs on.
	//
	// Delete a record you have stored when you have just read the directory it came from and the record is not in
	// it. An account that is not in Accounts is no reason to delete, since the empty mount point of a drive that is
	// not mounted cannot be told from a directory that has not been used. For data you cannot tie to a directory you
	// read, such as rows under an old path, Complete must be true as well.
	Complete bool      `json:"complete"`
	Warnings []Warning `json:"warnings"`
}

// DetectOptions are the options of [Detect], [SelectAccounts] and [AccountAt].
type DetectOptions struct {
	// NoLogins leaves out what takes reading a file of each account: Login and OverriddenBy are nil and nothing is said
	// about settings that send sessions elsewhere. It is for programs that run on every repaint.
	NoLogins bool
}

// Detect finds the Claude Code accounts on this machine (A2), one or several. A machine where Claude Code has not
// been used gives CLAUDE_NOT_FOUND. Where not everything can be listed it gives what it finds, with Complete false
// and the warning LISTING_FAILED, and only when that is nothing it is IO_ERROR.
func Detect(in Inputs, opts DetectOptions) (res *Detected, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	w.noLogins = opts.NoLogins
	d, seen := w.detect()
	if !seen {
		if err := w.listError(w.accountDirs()...); err != nil {
			return nil, err
		}
		if len(d.Unavailable) == 0 {
			msg := "Claude Code has not been used here: there is no ~/.claude and no other account"
			if v := in.Env[EnvConfigDir]; v != "" {
				msg += fmt.Sprintf(", and CLAUDE_CONFIG_DIR, %q, is no directory", v)
			}
			return nil, newError(CodeClaudeNotFound, w.configHome(DefaultName), "%s", msg)
		}
	}
	return d, nil
}

// AccountAt describes the account of a directory, for a program that has stored a path (A2). It is the account that
// [Detect] gives for that directory, under whichever path, and else a custom one: LaunchEnv then starts Claude Code
// on the path as given. The directory can be missing. A path that is not absolute is INVALID_ENTRY.
//
// A path that a link ~/.claude-<name> leads to is that account, and LaunchEnv starts it through the link. On macOS
// the login belongs to the text of the path, so that is another keychain item than the one of dir.
//
// To keep a choice of an account, store the ConfigDir of an entry of Accounts of [Detect], and start with the LaunchEnv
// that AccountAt gives for it then. For "whatever plain claude uses" store that choice and not a path, and take
// Default of [Detect].
//
// It looks for all accounts each time. For many paths, compare [ConfigDirKey] with the keys from Detect first.
//
// It takes any path for a config directory. For a transcript or another file in one, use [AccountOfFile].
func AccountAt(in Inputs, dir string, opts DetectOptions) (res *DetectedAccount, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	if err := w.checkAbs(dir); err != nil {
		return nil, err
	}
	w.noLogins = opts.NoLogins
	return w.stated(w.accountAt(dir, w.detectQuick())), nil
}

// stated fills in the state of the directory.
func (w *world) stated(a DetectedAccount) *DetectedAccount {
	st, isDir := w.entryState(a.ConfigDir)
	if st == stateDangling || !isDir && st == StateOK {
		st = w.lostState(a.ConfigDir)
	}
	a.State = st
	return &a
}

// holdsDrives says whether drives are mounted right below a directory, given by its key. Their mount points can be removed
// with them. Each of the directories for drives can be a link, such as /mnt to /var/mnt, so their keys are compared.
func (w *world) holdsDrives(dir string) bool {
	if w.p.win {
		return false
	}
	is := func(p string) bool { return w.samePath(dir, w.key(p)) }
	if is("/Volumes") || is("/mnt") || is("/media") {
		return true
	}
	up, _ := w.p.parent(dir)
	for _, users := range []string{"/media", "/run/media"} { // these have a directory for each user
		if w.samePath(up, w.key(users)) {
			return true
		}
		names, _ := w.fs.ReadDir(users)
		if slices.ContainsFunc(names, func(n string) bool { return is(w.p.join(users, n)) }) {
			return true
		}
	}
	return false
}

// lostState says of a path that leads nowhere whether what it leads to is gone, or may be somewhere that cannot be looked
// at now. It is gone only when the directory that would hold it can be listed and is not one for drives. Links are followed as far as they lead. A
// loop is not gone: nobody deleted anything.
//
// Nor is it gone when a link on the way has .. after a name in its target: where that leads depends on a directory that is not there.
func (w *world) lostState(path string) string {
	fi, err := w.fs.Stat(path)
	if err == nil && fi.Type != TypeDir {
		return StateGone // a file has its place
	}
	if !isErrno(err, ENOENT, ENOTDIR) {
		return StateUnreadable
	}
	at, sure := w.follow(path)
	holder, ok := w.p.parent(at)
	if !ok || !sure {
		return StateUnreadable // without a parent it is a drive
	}
	if _, err := w.fs.Lstat(at); !isErrno(err, ENOENT) || w.holdsDrives(holder) {
		return StateUnreadable
	}
	if _, err := w.fs.ReadDir(holder); err != nil {
		return StateUnreadable
	}
	return StateGone
}

// shownState is the state of an entry as it is reported.
func (w *world) shownState(a *acct) string {
	if a.state == stateDangling {
		return w.lostState(a.dir)
	}
	return a.state
}

// detectQuick is detect without logins.
func (w *world) detectQuick() *Detected {
	left := w.noLogins
	w.noLogins = true
	d, _ := w.detect()
	w.noLogins = left
	return d
}

// accountAt describes the account of dir, given what detect says.
func (w *world) accountAt(dir string, d *Detected) DetectedAccount {
	key, sure := w.follow(dir) // when it is not sure, another account can have the same key
	for _, a := range d.Accounts {
		if sure && a.Key == key || w.sameDir(a.ConfigDir, dir) {
			a.Login, a.OverriddenBy = w.loginUnlessLeftOut(a.GlobalConfig), w.stillOverriddenBy(a.ConfigDir) // d has neither
			return a
		}
	}
	// an account that is not listed: it has not been used yet, or cannot be looked into
	if m := w.mapConfigDir(dir).account; m != "" {
		return w.detected(w.account(m).representative())
	}
	u, aliases := w.unavailableAt(d, key, sure)
	def, sureDef := w.follow(w.configHome(DefaultName))
	switch {
	case u != nil && u.Name != DefaultName:
		a := w.custom(u.ConfigDir)
		a.Name, a.Label, a.Home, a.Kind, a.Aliases = u.Name, u.Label, u.Home, u.Kind, aliases
		return a
	case u != nil || sure == sureDef && (key == def || w.in.CaseInsensitive && fold(key) == fold(def)):
		return w.detected(w.account(DefaultName))
	}
	return w.custom(dir)
}

// unavailableAt is what is known about a directory that cannot be looked into, with all its names. default represents
// it only when there is no other, and a name that follows ~/.claude never does.
func (w *world) unavailableAt(d *Detected, key string, sure bool) (found *UnavailableAccount, aliases []string) {
	aliases = []string{}
	best := 0
	for i, a := range d.Unavailable {
		if a.Key != key {
			continue
		}
		if _, same := w.follow(a.ConfigDir); same != sure { // a key that is not sure can be that of another one
			continue
		}
		rank := 4
		switch {
		case w.follower(a.Name) != nil:
			rank = 0
		case a.State == StateConflict: // it means two directories
			rank = 1
		case a.Name == "":
			rank = 2
		case a.Name == DefaultName:
			rank = 3
		}
		if rank > best {
			best, found = rank, &d.Unavailable[i]
		}
		if a.Name != "" && a.Name != a.Home {
			aliases = append(aliases, a.Name)
		}
	}
	slices.Sort(aliases)
	return found, aliases
}

// accountDirs are the directories that have to be listed to know every account.
func (w *world) accountDirs() []string { return append(w.nameDirs(), w.homesDir()) }

// detect gives what there is. seen is false when nothing was found for certain: an entry at a known path that cannot
// be looked at may as well not be there.
func (w *world) detect() (d *Detected, seen bool) {
	d = &Detected{Accounts: []DetectedAccount{}, Unavailable: []UnavailableAccount{}}
	unavailable := func(a *acct, kind, name string) {
		d.Unavailable = append(d.Unavailable, UnavailableAccount{Name: name, Label: w.label(name, a.dir), Home: a.home, Kind: kind, ConfigDir: a.dir, Key: w.key(a.dir), State: w.shownState(a)})
		seen = seen || a.name != DefaultName || w.isThere(a.dir)
	}
	for _, a := range w.counted() {
		d.Accounts = append(d.Accounts, w.detected(a))
	}
	for _, a := range w.entries() {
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
	d.Warnings = append(w.listingWarnings(w.accountDirs()...), w.warns...)
	custom, unusable := w.otherEntries()
	for _, a := range custom {
		if a.state == StateOK {
			d.Accounts = append(d.Accounts, w.custom(a.dir))
		} else {
			unavailable(a, KindCustom, "")
		}
	}
	d.Warnings = append(d.Warnings, unusable...)
	w.addCurrent(d)
	if d.Default = w.plainDefault(); w.defaultVia() != "" {
		d.Default = d.Current
	}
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
	d.Complete = len(d.Unavailable) == 0 && w.listError(w.accountDirs()...) == nil &&
		!slices.ContainsFunc(d.Warnings, func(x Warning) bool { return x.Code == WarnConfigDirMissing })
	seen = seen || len(d.Accounts) > 0 || d.Current != nil && w.isThere(d.Current.ConfigDir)
	return d, seen
}

func (w *world) isThere(path string) bool {
	_, err := w.fs.Lstat(path)
	return err == nil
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
	isDefault := a.name == DefaultName || w.leadsToDefault(a)
	if v := w.defaultVia(); isDefault && v != "" {
		return w.describe(a, a.dir, w.globalConfigForHome(v), w.keptDelta(DefaultName, v))
	}
	if a.name == DefaultName && (a.home == "" || !w.slotManaged()) || w.usesDefaultConfig(a) {
		return w.asDefault(a)
	}
	dir := w.realDir(a)
	return w.describe(a, dir, w.globalConfigForHome(dir), w.launchDelta(a.name, dir))
}

// defaultVia is the value of CLAUDE_CONFIG_DIR when it means ~/.claude, as in a development container, else empty.
// Claude Code then has its global config inside that directory, and the account would look signed out by another. In
// a managed slot both are one file.
func (w *world) defaultVia() string {
	if w.viaDefault == nil {
		v := w.env[EnvConfigDir]
		if v == "" || !w.namesDir(v) || w.mapConfigDir(v).account != DefaultName || w.slotManaged() {
			v = ""
		}
		w.viaDefault = &v
	}
	return *w.viaDefault
}

// namesDir says whether a CLAUDE_CONFIG_DIR leads to a directory, also one that cannot be looked at.
func (w *world) namesDir(v string) bool {
	if !w.p.isAbs(v) {
		return false
	}
	fi, err := w.fs.Stat(v)
	return err == nil && fi.Type == TypeDir || err != nil && !isErrno(err, ENOENT, ENOTDIR, ELOOP)
}

// asDefault describes an account as plain claude uses it.
func (w *world) asDefault(a *acct) DetectedAccount {
	return w.describe(a, a.dir, w.ownGlobalConfigPath(DefaultName), w.launchEnv(DefaultName, false))
}

// plainClaude is what claude runs on when CLAUDE_CONFIG_DIR is not set. The account in a managed slot is given
// by its own path, so that a later switch does not change it.
func (w *world) plainClaude() DetectedAccount {
	a := w.account(DefaultName).representative()
	if w.slotManaged() {
		return w.detected(a)
	}
	d := w.asDefault(a)
	d.ConfigDir = w.configHome(DefaultName)
	d.ProjectsDir = w.projectsDir(d.ConfigDir)
	return d
}

func (w *world) describe(a *acct, dir, globalConfig string, env EnvDelta) DetectedAccount {
	return DetectedAccount{Name: a.name, Label: w.label(a.name, dir), Home: a.home, Kind: a.kind(), Aliases: a.aliases(), ConfigDir: dir, ProjectsDir: w.projectsDir(dir),
		GlobalConfig: globalConfig, Login: w.loginUnlessLeftOut(globalConfig), Key: w.key(dir), LaunchEnv: env, OverriddenBy: w.stillOverriddenBy(dir)}
}

// custom describes a directory that no name leads to.
func (w *world) custom(dir string) DetectedAccount {
	gc := w.globalConfigForHome(dir)
	return DetectedAccount{Label: w.label("", dir), Kind: KindCustom, Aliases: []string{}, ConfigDir: dir, ProjectsDir: w.projectsDir(dir), GlobalConfig: gc,
		Login: w.loginUnlessLeftOut(gc), Key: w.key(dir), LaunchEnv: w.launchDelta("", dir), OverriddenBy: w.stillOverriddenBy(dir)}
}

// label is what a person calls an account: its name, else its directory, with ~ for the home directory.
func (w *world) label(name, dir string) string {
	if name != "" {
		return name
	}
	dir = w.p.normalize(dir)
	home := w.p.normalize(w.in.Home)
	a, b := dir, home
	if w.in.CaseInsensitive {
		a, b = fold(a), fold(b)
	}
	switch {
	case a == b:
		return "~"
	case w.p.below(a, b):
		return "~" + dir[len(strings.TrimSuffix(home, w.p.sep())):]
	}
	return dir
}

// projectsDir is where the transcripts of a config directory are. Several can share one by a link.
func (w *world) projectsDir(configDir string) string { return w.key(w.p.join(configDir, "projects")) }

// stillOverriddenBy is what replaces the login of an account that is started with its launchEnv, nil without logins.
// That unsets CLAUDE_SECURESTORAGE_CONFIG_DIR, but not where the settings have it.
func (w *world) stillOverriddenBy(configDir string) []string {
	if w.noLogins {
		return nil
	}
	moved, _ := w.settingsMoveCredentials(configDir)
	return slices.DeleteFunc(w.overriddenBy(configDir, false), func(k string) bool { return k == EnvSecureStorageConfigDir && !moved })
}

func (w *world) loginUnlessLeftOut(gc string) *Login {
	if w.noLogins {
		return nil
	}
	return w.loginAt(gc)
}

// plainDefault is plainClaude, nil when default is not used.
func (w *world) plainDefault() *DetectedAccount {
	if def := w.listAccounts()[0]; !w.counts(def) || def.state == stateDangling && !w.hasHomeConfig() {
		return nil
	}
	c := w.plainClaude()
	return &c
}

// addCurrent fills in the account this process runs on, by CLAUDE_CONFIG_DIR alone.
func (w *world) addCurrent(d *Detected) {
	v := w.env[EnvConfigDir]
	if v == "" {
		d.Current = w.plainDefault()
		return
	}
	if !w.namesDir(v) {
		d.Warnings = append(d.Warnings, warn(WarnConfigDirMissing, v))
		return
	}
	c := w.custom(v)
	d.Current = &c
	mapped := w.mapConfigDir(v).account
	if mapped != "" {
		a := w.account(mapped)
		if mapped == DefaultName {
			a = a.representative()
		}
		c.Name, c.Home, c.Kind, c.Aliases = a.name, a.home, a.kind(), a.aliases()
		c.LaunchEnv = w.keptDelta(mapped, v)
		c.Label = w.label(c.Name, v)
	}
	// the key of the account that v means, which can be another spelling of its directory than v
	key := c.Key
	if mapped != "" {
		key = w.key(w.account(mapped).representative().dir)
	}
	for _, a := range d.Accounts {
		if a.Key != c.Key && a.Key != key && !w.sameDir(a.ConfigDir, v) {
			continue
		}
		c.Key, c.Label = a.Key, a.Label
		if mapped == "" {
			c.Name, c.Home, c.Kind, c.Aliases = a.Name, a.Home, a.Kind, a.Aliases
		}
		return
	}
	u, aliases := w.unavailableAt(d, c.Key, true)
	if u == nil {
		u, aliases = w.unavailableAt(d, key, true)
	}
	// one that is not ok is not mapped to, so it is looked for under the NFC form of v, which Claude Code reads
	if u == nil && mapped == "" {
		if nu, na := w.unavailableAt(d, w.key(nfc(w.p.normalize(v))), true); nu != nil && nu.Name != "" {
			u, aliases = nu, na
		}
	}
	if u != nil {
		c.Key, c.Label = u.Key, u.Label
		if mapped == "" {
			c.Name, c.Home, c.Kind, c.Aliases = u.Name, u.Home, u.Kind, aliases
		}
		return
	}
	if _, err := w.fs.Stat(v); err != nil || w.closed(v) {
		d.Unavailable = append(d.Unavailable, UnavailableAccount{Name: c.Name, Label: c.Label, Home: c.Home, Kind: c.Kind, ConfigDir: v, Key: c.Key, State: StateUnreadable})
		return
	}
	if mapped != "" {
		entry := w.detected(w.account(mapped).representative())
		c.Label = entry.Label
		d.Accounts = append(d.Accounts, entry)
	} else {
		d.Accounts = append(d.Accounts, c)
	}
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
	known := append(append([]*acct{}, w.listAccounts()...), w.unnamedHomes()...)
	seen := dirSet{}
	for _, a := range known {
		if a.state == StateOK {
			seen.add(w, a.dir)
		}
	}
	for _, n := range w.list(w.in.Home) {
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
	v, set := env[EnvConfigDir]
	to := settingsText(v)
	if !set || to == "" || w.p.isAbs(to) && w.key(to) == w.key(configDir) {
		return nil
	}
	warning := Warning{Code: WarnConfigDirRedirected, Path: w.p.join(configDir, "settings.json"),
		Message: "the settings of this account set CLAUDE_CONFIG_DIR, so its sessions are somewhere else"}
	if target, ok := v.(string); ok {
		warning.Target = target
		warning.Message = "the settings of this account set CLAUDE_CONFIG_DIR, so its sessions are in " + target
	}
	return []Warning{warning}
}

// AccountPlace says where an account is: an account from [Detect], [SelectAccounts] or [AccountAt], or a [*Resolution].
type AccountPlace interface{ accountPlace() }

func (DetectedAccount) accountPlace() {}
func (*Resolution) accountPlace()     {}

type place struct {
	name                          *string
	home, configDir, globalConfig string
	launchEnv                     *EnvDelta // nil for a resolution to a directory without a name
}

// placeOf is false for a nil account and for a resolution without a directory.
func placeOf(a AccountPlace) (place, bool) {
	switch t := a.(type) {
	case DetectedAccount:
		return place{optStr(t.Name), t.Home, t.ConfigDir, t.GlobalConfig, &t.LaunchEnv}, true
	case *DetectedAccount:
		if t != nil {
			return placeOf(*t)
		}
	case *Resolution:
		if t != nil && t.ConfigDir != nil && t.GlobalConfig != nil {
			return place{t.Account, deref(t.Home), *t.ConfigDir, *t.GlobalConfig, t.LaunchEnv}, true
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
