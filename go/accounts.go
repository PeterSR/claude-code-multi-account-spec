package multiaccount

import (
	"math"
	"slices"
	"sort"
	"strings"
)

// CanonicalPath returns the canonical config dir of account name: nfc(join(home, ".claude-"+name)),
// or $HOME/.claude for "default". It is a pure function: symlinks are never resolved, reserved
// names are allowed and the filesystem is not touched.
//
// Only in.Home and in.Platform are used.
func CanonicalPath(in Inputs, name string) (string, error) {
	if name != DefaultName && !ValidName(name) {
		return "", newError(CodeInvalidName, "", "invalid account name %q", name)
	}
	w := &world{in: in, p: flavorFor(in.Platform)}
	if name == DefaultName {
		return nfc(w.p.join(in.Home, ".claude")), nil
	}
	return w.canon(name), nil
}

// SpecError reports an invalid .claude-code-multi-account.json.
type SpecError struct {
	Code string `json:"code"`
	Path string `json:"path"`
}

// Account is one entry of List.
type Account struct {
	Name string `json:"name"`
	// Home is the id of a managed home, nil for another.
	Home            *string    `json:"home"`
	ConfigDir       string     `json:"configDir"`
	State           string     `json:"state"`
	HasSpecFile     bool       `json:"hasSpecFile"`
	HasGlobalConfig bool       `json:"hasGlobalConfig"`
	AliasOf         *string    `json:"aliasOf"`
	SpecError       *SpecError `json:"specError"`
	Warnings        []Warning  `json:"warnings"`
}

// Conflict is a directory claimed by two or more accounts.
type Conflict struct {
	Path     string   `json:"path"`
	Accounts []string `json:"accounts"`
}

// ListResult is the result of List.
type ListResult struct {
	Accounts  []Account  `json:"accounts"`
	Conflicts []Conflict `json:"conflicts"`
	Warnings  []Warning  `json:"warnings"`
}

func strp(s string) *string { return &s }

func optStr(s string) *string {
	if s == "" {
		return nil
	}
	return &s
}

// acct is a discovered account.
type acct struct {
	name, dir, state string
	home             string // id of a managed home
	file             bool   // the alias is a file (macOS)
	ident            FileInfo
	hasIdent         bool
	group            []*acct  // alias group (ok accounts with one identity), nil without identity
	rep              *acct    // alias representative, nil without identity
	also             []string // the names that follow ~/.claude, on default and what represents its directory
}

// aliasOf is the representative's name when a is not the representative, else "".
func (a *acct) aliasOf() string {
	if a.rep != nil && a.rep != a {
		return a.rep.name
	}
	return ""
}

// representative is the member of its alias group that a goes by: default only when there is no other name.
func (a *acct) representative() *acct {
	if a.rep != nil {
		return a.rep
	}
	return a
}

// listAccounts discovers accounts once per world.
func (w *world) listAccounts() []*acct {
	if w.listed {
		return w.accts
	}
	w.listed = true
	w.warns = []Warning{}
	w.accts = []*acct{w.defaultAccount()}
	for _, n := range w.list(w.in.Home) {
		if !strings.HasPrefix(n, ".claude-") {
			continue
		}
		nm := n[len(".claude-"):]
		if !ValidName(nm) || nm == DefaultName { // ~/.claude-default is not default
			continue
		}
		path := w.p.join(w.in.Home, n)
		l, err := w.fs.Lstat(path)
		if err != nil {
			if n != MarkerFileName {
				w.accts = append(w.accts, &acct{name: nm, dir: w.canon(nm), state: StateUnreadable})
			}
			continue
		}
		home, dir := "", w.canon(nm)
		if l.Type.IsLink() {
			if t, err := w.fs.Readlink(path); err == nil && w.p.isAbs(t) {
				if id, ok := w.managedHome(w.p.normalize(t)); ok {
					home, dir = id, w.p.normalize(t)
				}
			}
		}
		st, isDir := w.entryState(path)
		if n == MarkerFileName && !isDir && st != StateOK { // the marker file, and not known to be a directory
			continue
		}
		if !isDir {
			if st == StateOK && n != MarkerFileName { // ours, in the home directory
				w.warns = append(w.warns, warn(WarnNotADirectory, path))
			}
			if st == StateUnreadable || st == stateDangling && l.Type.IsLink() {
				w.accts = append(w.accts, &acct{name: nm, home: home, dir: dir, state: st})
			}
			continue
		}
		w.accts = append(w.accts, &acct{name: nm, home: home, dir: dir, state: st})
	}
	w.mergeAliasFiles()
	w.takeFollowers()
	var groups [][]*acct
	index := map[[2]uint64]int{}
	for _, a := range w.accts {
		if a.state != StateOK {
			continue
		}
		s, err := w.fs.Stat(a.dir)
		if err != nil || s.Type != TypeDir {
			continue // an identity that cannot be determined never forms an alias
		}
		a.ident, a.hasIdent = s, true
		k := [2]uint64{s.Dev, s.Ino}
		if i, ok := index[k]; ok {
			groups[i] = append(groups[i], a)
		} else {
			index[k] = len(groups)
			groups = append(groups, []*acct{a})
		}
	}
	for _, g := range groups {
		// the representative is the first named member; default only when it is alone
		rep := g[0]
		for _, m := range g {
			if m.name != DefaultName {
				rep = m
				break
			}
		}
		managed := g[0]
		for _, m := range g {
			m.group, m.rep = g, rep
			if managed.home == "" {
				managed = m
			}
		}
		// one link to a managed home makes the group managed, whatever the others go through
		for _, m := range g {
			if managed.home != "" {
				m.home = managed.home
				if m.name != DefaultName {
					m.dir = managed.dir
				}
			}
		}
	}
	if d := w.accts[0]; len(d.group) < 2 {
		d.home = w.slotHome() // the slot can hold a home that has no name
	}
	w.nameFollowers()
	return w.accts
}

// takeFollowers moves the names that follow ~/.claude out of the accounts.
func (w *world) takeFollowers() {
	def, err := w.lstatOrNil(w.entryOf(DefaultName))
	if err != nil || def != nil && !def.Type.IsLink() {
		return
	}
	w.noDefault = def == nil // also for a moment during a switch on Windows
	w.accts = slices.DeleteFunc(w.accts, func(a *acct) bool {
		// an alias file holds an id, so it follows nothing
		follows := a.name != DefaultName && !a.file && w.arrivesAt(w.entryPath(a.name), def)
		if follows {
			w.followers = append(w.followers, a)
		}
		return follows
	})
}

// arrivesAt says whether following a link, one at a time, leads over the entry ~/.claude, which lstat describes as def
// (nil when it is not there).
func (w *world) arrivesAt(path string, def *FileInfo) bool {
	home, err := w.fs.Stat(w.in.Home)
	isHome := err == nil
	for range maxLinks {
		t, err := w.fs.Readlink(path)
		if err != nil {
			return false
		}
		if !w.p.isAbs(t) {
			t = w.p.dirname(path) + w.p.sep() + t
		}
		dir, last := w.p.splitLast(t)
		if last == ".." { // a directory above, which is not the entry
			return false
		}
		// the directory as it is on disk, so that .. and links in it lead where the system takes them
		if dir, err = w.fs.Realpath(dir); err != nil {
			return false
		}
		path = w.p.join(dir, last)
		// by its name too, since a switch replaces the link and with it device and inode
		if last == ".claude" || w.in.CaseInsensitive && fold(last) == ".claude" {
			if d, err := w.fs.Stat(dir); err == nil && isHome && d.Same(home) {
				return true
			}
		}
		if l, err := w.fs.Lstat(path); err != nil {
			return false
		} else if def != nil && l.Same(*def) {
			return true
		}
	}
	return false
}

// nameFollowers describes the names that follow ~/.claude by the account they mean now, and adds them to its names.
func (w *world) nameFollowers() {
	def := w.accts[0]
	for _, a := range w.followers {
		if w.noDefault { // it leads nowhere, so no account has it as a name
			a.state = stateDangling
			continue
		}
		a.state = def.state
		if rep := def.representative(); a.state == StateOK {
			a.home, a.dir, a.rep, a.group = rep.home, rep.dir, rep, def.group
		}
		def.also = append(def.also, a.name)
	}
	for _, a := range def.group {
		a.also = def.also
	}
}

// follower is the entry of a name that follows ~/.claude, nil for another name.
func (w *world) follower(name string) *acct {
	w.listAccounts()
	for _, a := range w.followers {
		if a.name == name {
			return a
		}
	}
	return nil
}

// entries are the accounts and the names that follow ~/.claude, default first and then by name.
func (w *world) entries() []*acct {
	out := append(slices.Clone(w.listAccounts()), w.followers...)
	slices.SortStableFunc(out[1:], func(a, b *acct) int { return strings.Compare(a.name, b.name) })
	return out
}

// defaultAccount is ~/.claude, which discovery always has. It is ok when it does not exist yet.
func (w *world) defaultAccount() *acct {
	a := &acct{name: DefaultName, dir: w.configHome(DefaultName), state: StateOK}
	l, err := w.fs.Lstat(a.dir)
	if err != nil {
		if !isErrno(err, ENOENT, ENOTDIR) {
			a.state = StateUnreadable
		}
		return a
	}
	st, isDir := w.entryState(a.dir)
	if isDir || st == StateUnreadable || l.Type.IsLink() {
		a.state = st
	}
	if !isDir && st == StateOK {
		w.warns = append(w.warns, warn(WarnNotADirectory, a.dir))
	}
	return a
}

// entryState is the state of an entry that exists, and whether it leads to a directory.
func (w *world) entryState(path string) (state string, isDir bool) {
	s, err := w.fs.Stat(path)
	switch {
	case isErrno(err, ENOENT, ENOTDIR, ELOOP):
		return stateDangling, false
	case err != nil:
		return StateUnreadable, false
	case s.Type != TypeDir:
		return StateOK, false
	case w.closed(path):
		return StateUnreadable, true
	}
	return StateOK, true
}

// closed says whether a directory cannot be looked into: looking for a file in it fails, and not because the
// file is missing.
func (w *world) closed(dir string) bool {
	_, err := w.fs.Lstat(w.p.join(dir, SpecFileName))
	return err != nil && !isErrno(err, ENOENT, ENOTDIR)
}

// configFileNames are the names a global config file can have (A1). As evidence they all count, whatever the
// environment of the caller says.
var configFileNames = []string{".claude.json", ".claude-custom-oauth.json", ".config.json"}

// hasFile says whether path is a regular file. A link that cannot be followed counts: Claude Code writes its
// global config through one.
func (w *world) hasFile(path string) bool {
	l, err := w.fs.Lstat(path)
	if err != nil {
		return false
	}
	s, err := w.fs.Stat(path)
	return err != nil && l.Type.IsLink() || err == nil && s.Type == TypeFile
}

// hasOwnConfig says whether a directory has a global config file of its own.
func (w *world) hasOwnConfig(dir string) bool {
	return slices.ContainsFunc(configFileNames, func(n string) bool { return w.hasFile(w.p.join(dir, n)) })
}

// hasEvidence says whether Claude Code or a tool of this spec has used a directory (A2).
func (w *world) hasEvidence(dir string) bool {
	_, err := w.fs.Lstat(w.p.join(dir, SpecFileName))
	return err == nil || w.hasOwnConfig(dir)
}

// counts says whether an account belongs in a list (A2). The rule is applied to the directory and not to one of
// its names. An entry that cannot be looked into always does, with its state.
func (w *world) counts(a *acct) bool {
	switch {
	case a.home != "" || a.state != StateOK:
		return true
	case a.name != DefaultName:
		return w.leadsToDefault(a) || w.hasEvidence(a.dir)
	}
	if fi, err := w.fs.Stat(a.dir); err == nil && fi.Type == TypeDir {
		return true
	}
	return w.hasHomeConfig()
}

// hasHomeConfig says whether plain claude has a global config file.
func (w *world) hasHomeConfig() bool {
	return w.hasFile(w.p.join(w.in.Home, ".claude.json")) || w.hasFile(w.p.join(w.in.Home, ".claude-custom-oauth.json"))
}

// leadsToDefault says whether ~/.claude is the directory of a.
func (w *world) leadsToDefault(a *acct) bool {
	return slices.ContainsFunc(a.group, func(m *acct) bool { return m.name == DefaultName })
}

// counted are the primaries that belong in a list.
func (w *world) counted() []*acct {
	var out []*acct
	for _, a := range w.primaries() {
		if w.counts(a) {
			out = append(out, a)
		}
	}
	return out
}

// account finds an account by name. One that follows ~/.claude means the account it leads to now, and is its own
// entry when that cannot be used.
func (w *world) account(name string) *acct {
	if f := w.follower(name); f != nil {
		return f.representative()
	}
	for _, a := range w.listAccounts() {
		if a.name == name {
			return a
		}
	}
	for _, a := range w.extras {
		if a.name == name {
			return a
		}
	}
	return nil
}

// sameAccount reports whether two names are one account: equal, or ok members of one alias group.
func (w *world) sameAccount(x, y string) bool {
	if x == y {
		return true
	}
	a, b := w.account(x), w.account(y)
	return a != nil && b != nil && a.group != nil && b.group != nil && a.rep == b.rep
}

// primaries are the ok accounts that count once per alias group (the representatives).
func (w *world) primaries() []*acct {
	var out []*acct
	for _, a := range w.listAccounts() {
		if a.state == StateOK && (a.rep == nil || a.rep == a) {
			out = append(out, a)
		}
	}
	return out
}

// specResult is the outcome of reading an account's .claude-code-multi-account.json.
type specResult struct {
	present bool           // false: no spec file
	invalid bool           // present but invalid
	path    string         // spec file path
	data    map[string]any // valid content
}

func (w *world) expandClaim(x any) (string, bool) {
	s, ok := x.(string)
	if !ok {
		return "", false
	}
	if w.p.isAbs(s) {
		return w.p.normalize(s), true
	}
	if strings.HasPrefix(s, "~/") || (w.p.win && strings.HasPrefix(s, `~\`)) {
		return w.p.join(w.in.Home, s[2:]), true
	}
	return "", false
}

func (w *world) spec(a *acct) *specResult {
	if r, ok := w.specs[a.name]; ok {
		return r
	}
	r := w.readSpec(a)
	w.specs[a.name] = r
	return r
}

func (w *world) readSpec(a *acct) *specResult {
	p := w.p.join(a.dir, SpecFileName)
	invalid := &specResult{present: true, invalid: true, path: p}
	if _, err := w.fs.Lstat(p); err != nil {
		if isErrno(err, ENOENT, ENOTDIR) {
			return &specResult{path: p}
		}
		return invalid
	}
	fi, err := w.fs.Stat(p)
	if err != nil || fi.Type != TypeFile || fi.Size > int64(maxJSONBytes) {
		return invalid
	}
	f, err := w.fs.Open(p, OpenRead|OpenNonBlock, 0)
	if err != nil {
		return invalid
	}
	defer f.Close()
	b, ok, err := readCapped(f)
	if err != nil || !ok {
		return invalid
	}
	v, ok := decodeJSON(b)
	if !ok {
		return invalid
	}
	data, ok := w.validSpecDoc(v)
	if !ok {
		return invalid
	}
	return &specResult{present: true, path: p, data: data}
}

// validSpecDoc applies the A3 validity rules to a decoded document: an object nested at most 100
// levels, version 1, login (when present) two usable ids, priority an integer within +-(2^53-1), directories an array of valid claims.
func (w *world) validSpecDoc(v any) (map[string]any, bool) {
	if jsonDepth(v) > maxJSONDepth {
		return nil, false
	}
	data, ok := v.(map[string]any)
	if !ok {
		return nil, false
	}
	if ver, ok := numberValue(data["version"]); !ok || ver != 1 {
		return nil, false
	}
	if pr, has := data["priority"]; has {
		if _, ok := specPriority(pr); !ok {
			return nil, false
		}
	}
	if _, has := data["login"]; has && specLogin(data) == nil {
		return nil, false
	}
	if ds, has := data["directories"]; has {
		list, ok := ds.([]any)
		if !ok {
			return nil, false
		}
		for _, x := range list {
			if _, ok := w.expandClaim(x); !ok {
				return nil, false
			}
		}
	}
	return data, true
}

// specPriority validates a spec file priority: a number with an integer value within +-(2^53-1).
func specPriority(v any) (int64, bool) {
	f, ok := numberValue(v)
	if !ok || f != math.Trunc(f) || math.Abs(f) > 1<<53-1 {
		return 0, false
	}
	return int64(f), true
}

// claims returns the expanded claim directories of a valid spec.
func (w *world) claims(r *specResult) []string {
	var out []string
	if list, ok := r.data["directories"].([]any); ok {
		for _, x := range list {
			if e, ok := w.expandClaim(x); ok {
				out = append(out, e)
			}
		}
	}
	return out
}

// List gives the accounts under home (A2), default first when it is used, and claim conflicts. A directory that
// Claude Code has not run on is left out.
//
// When the home directory cannot be listed, the result has what can be found without, and the warning LISTING_FAILED.
func List(in Inputs) (res *ListResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	accts := w.entries()
	res = &ListResult{Accounts: []Account{}, Conflicts: []Conflict{}, Warnings: append(w.listingWarnings(w.nameDirs()...), w.warns...)}
	for _, a := range accts {
		if !w.counts(a) {
			continue
		}
		acc := Account{Name: a.name, Home: optStr(a.home), ConfigDir: a.dir, State: w.shownState(a), AliasOf: optStr(a.aliasOf()), Warnings: []Warning{}}
		if a.state == StateOK {
			acc.HasSpecFile = w.isRegular(w.p.join(a.dir, SpecFileName))
			config := a.name
			if slices.Contains(w.followers, a) {
				config = a.representative().name
			}
			acc.HasGlobalConfig = w.isRegular(w.globalConfigPath(config))
			if sp := w.spec(a); sp.invalid {
				acc.SpecError = &SpecError{Code: CodeSpecFileInvalid, Path: sp.path}
			}
			acc.Warnings = append(acc.Warnings, w.redirectWarnings(a.dir)...)
		}
		if a.name != DefaultName && w.isReserved(a.name) {
			acc.Warnings = append(acc.Warnings, warn(WarnReservedName, ""))
		}
		sortWarnings(acc.Warnings)
		res.Accounts = append(res.Accounts, acc)
	}
	custom, unusable := w.otherEntries()
	for _, f := range custom {
		if f.state == StateOK {
			res.Warnings = append(res.Warnings, warn(WarnNameNotUsable, f.dir))
		}
	}
	res.Warnings = append(res.Warnings, unusable...)
	sortWarnings(res.Warnings)
	type claim struct{ path, name string }
	var order [][2]uint64
	byIdent := map[[2]uint64][]claim{}
	for _, a := range w.primaries() {
		sp := w.spec(a)
		if !sp.present || sp.invalid {
			continue
		}
		for _, e := range w.claims(sp) {
			s, err := w.fs.Stat(e)
			if err != nil {
				continue
			}
			k := [2]uint64{s.Dev, s.Ino}
			lst, seen := byIdent[k]
			if !seen {
				order = append(order, k)
			}
			dup := false
			for _, c := range lst {
				dup = dup || c.name == a.name
			}
			if !dup {
				byIdent[k] = append(lst, claim{e, a.name})
			}
		}
	}
	for _, k := range order {
		lst := byIdent[k]
		if len(lst) < 2 {
			continue
		}
		c := Conflict{Path: lst[0].path}
		for _, x := range lst {
			c.Accounts = append(c.Accounts, x.name)
		}
		res.Conflicts = append(res.Conflicts, c)
	}
	sort.SliceStable(res.Conflicts, func(i, j int) bool { return res.Conflicts[i].Path < res.Conflicts[j].Path })
	return res, nil
}

// MapResult is the result of MapConfigDir.
type MapResult struct {
	Account   *string   `json:"account"`
	Canonical bool      `json:"canonical"`
	Reason    *string   `json:"reason"`
	Warnings  []Warning `json:"warnings"`
}

// Reasons a CLAUDE_CONFIG_DIR value is not canonical.
const (
	ReasonNotNormalized       = "not-normalized"
	ReasonAliasPath           = "alias-path"
	ReasonCaseMismatch        = "case-mismatch"
	ReasonDefaultViaConfigDir = "default-via-config-dir"
	ReasonResolvedTarget      = "resolved-target"
	ReasonForeign             = "foreign"
)

type mapping struct {
	account   string // "" for foreign
	canonical bool
	reason    string // "" for canonical
}

func (w *world) mapConfigDir(v string) mapping {
	accts := w.listAccounts()
	var named []*acct
	for _, a := range accts {
		if a.name != DefaultName && a.state == StateOK {
			named = append(named, a)
		}
	}
	for _, a := range named {
		if v == a.dir {
			return mapping{a.name, true, ""}
		}
	}
	for _, a := range named {
		if a.home == "" || !w.p.isAbs(v) {
			continue
		}
		if n, c := nfc(w.p.normalize(v)), w.canon(a.name); n == c || w.in.CaseInsensitive && fold(n) == fold(c) {
			return mapping{a.name, false, ReasonAliasPath}
		}
	}
	if w.p.isAbs(v) {
		n := nfc(w.p.normalize(v))
		for _, a := range named {
			if n == a.dir {
				return mapping{a.name, false, ReasonNotNormalized}
			}
		}
		if w.in.CaseInsensitive {
			for _, a := range named {
				if fold(n) == fold(a.dir) {
					return mapping{a.name, false, ReasonCaseMismatch}
				}
			}
		}
		if n == w.configHome(DefaultName) {
			return mapping{DefaultName, false, ReasonDefaultViaConfigDir}
		}
		if rv, err := w.fs.Realpath(v); err == nil {
			// named accounts first, in name order, then default
			for _, a := range append(append([]*acct{}, named...), accts[0]) {
				if a.state != StateOK {
					continue
				}
				if ra, err := w.fs.Realpath(a.dir); err == nil && ra == rv {
					return mapping{a.name, false, ReasonResolvedTarget}
				}
			}
		}
		if id, ok := w.managedHome(n); ok && w.dirState(n) == StateOK {
			w.extra(id, n)
			if v == n {
				return mapping{id, true, ""}
			}
			return mapping{id, false, ReasonNotNormalized}
		}
	}
	return mapping{"", false, ReasonForeign}
}

// MapConfigDir maps a CLAUDE_CONFIG_DIR value to an account (A4 step 1 table).
func MapConfigDir(in Inputs, value string) (res *MapResult, err error) {
	defer func() { err = ioErr(err) }()
	m := newWorld(in).mapConfigDir(value)
	res = &MapResult{Account: optStr(m.account), Canonical: m.canonical, Reason: optStr(m.reason), Warnings: []Warning{}}
	if !m.canonical {
		res.Warnings = append(res.Warnings, warn(WarnNonCanonicalConfigDir, ""))
	}
	return res, nil
}

// SelectAccounts gives the accounts a tool should look in, each directory once, as [Detect] describes them (B1).
// With nil names it is every account that is in use, has a name and can be read, default first, then by name, and
// IO_ERROR when it cannot be found out which there are. Otherwise it is the named ones in the order given. Any
// reference does, and an account means every home signed in to it. One that does not exist is an error, never skipped.
// An alias is given under the name of its group's representative. The list is never nil.
func SelectAccounts(in Inputs, names []string, opts DetectOptions) (res []DetectedAccount, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	w.noLogins = opts.NoLogins
	var chosen []*acct
	if names == nil {
		if err := w.listError(w.nameDirs()...); err != nil {
			return nil, err
		}
		chosen = w.counted()
	} else if chosen, err = w.chosen(names); err != nil {
		return nil, err
	}
	out := []DetectedAccount{}
	for _, a := range chosen {
		out = append(out, w.detected(a))
	}
	return out, nil
}

// chosen gives the accounts that references mean, each directory once. One that cannot be reached is an error.
func (w *world) chosen(refs []string) ([]*acct, error) {
	var out []*acct
	for _, n := range refs {
		homes, err := w.lookupBy(n, "", w.shownLogin)
		if err != nil {
			return nil, err
		}
		for _, a := range homes {
			if a.state != StateOK { // only default gets this far
				return nil, newError(CodeAccountUnavailable, a.dir, "account %q is %s: %s", a.name, w.shownState(a), a.dir)
			}
			if a = a.representative(); !slices.Contains(out, a) {
				out = append(out, a)
			}
		}
	}
	return out, nil
}
