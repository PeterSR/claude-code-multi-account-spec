package multiaccount

import (
	"crypto/rand"
	"encoding/hex"
	"io"
	"regexp"
	"sort"
	"strings"
)

// Kinds of home (A1).
const (
	KindManaged = "managed"
	KindPlain   = "plain"
	KindDefault = "default"
	// KindCustom is a directory in a place of the user's own choosing. It has no name.
	KindCustom = "custom"
)

const (
	homesDirName   = "homes"
	aliasesDirName = "aliases"
)

var (
	homeIDRe = regexp.MustCompile(`^h\.[0-9a-f]{12}$`)
	uuidRe   = regexp.MustCompile(`^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$`)
)

// ValidHomeID reports whether s has the form of a managed home's id: h. and 12 lower-case hex digits.
func ValidHomeID(s string) bool { return homeIDRe.MatchString(s) }

// accountRef splits the two account forms of a reference. org is empty for the short one.
func accountRef(s string) (account, org string, ok bool) {
	account, org, long := strings.Cut(s, ".")
	if !uuidRe.MatchString(account) || long && !uuidRe.MatchString(org) {
		return "", "", false
	}
	return account, org, true
}

// ValidReference reports whether s has one of the forms of a reference (A2): a name or default, a home
// id, <accountUuid>.<organizationUuid>, or <accountUuid>.
func ValidReference(s string) bool {
	_, _, ok := accountRef(s)
	return ok || ValidName(s) || ValidHomeID(s)
}

// managedHome gives the id when path is that of a managed home: it is absolute and ends in
// claude-code-multi-account/homes/<id>. No file is read.
func (w *world) managedHome(path string) (id string, ok bool) {
	root, comps := w.p.split(path)
	n := len(comps)
	if root == "" || n < 3 || comps[n-3] != osDirsName || comps[n-2] != homesDirName || !ValidHomeID(comps[n-1]) {
		return "", false
	}
	return comps[n-1], true
}

func (w *world) homesDir() string { return w.p.join(OSDirs(w.in).Data, homesDirName) }

// aliasFile is where macOS keeps an alias, since a link in the home directory would be another login there.
func (w *world) aliasFile(name string) string {
	return w.p.join(OSDirs(w.in).Data, aliasesDirName, name)
}

func (w *world) aliasesDir() string { return w.p.join(OSDirs(w.in).Data, aliasesDirName) }

func (w *world) usesAliasFiles() bool { return w.in.Platform == PlatformDarwin }

// aliasFiles discovers the aliases kept as files (macOS).
func (w *world) aliasFiles() []*acct {
	if !w.usesAliasFiles() {
		return nil
	}
	var out []*acct
	for _, n := range w.list(w.aliasesDir()) {
		path := w.aliasFile(n)
		if fi, err := w.fs.Lstat(path); !ValidName(n) || n == DefaultName || err != nil || fi.Type != TypeFile {
			continue
		}
		a := &acct{name: n, dir: w.canon(n), state: StateUnreadable, file: true}
		if b, ok := w.readFile(path); ok && ValidHomeID(trimASCII(b)) {
			a.home = trimASCII(b)
			a.dir = w.p.join(w.homesDir(), a.home)
			a.state = w.dirState(a.dir)
		}
		out = append(out, a)
	}
	return out
}

func (w *world) dirState(dir string) string {
	st, isDir := w.entryState(dir)
	if !isDir && st == StateOK {
		return stateDangling
	}
	return st
}

func (w *world) isDir(path string) bool {
	fi, err := w.fs.Stat(path)
	return err == nil && fi.Type == TypeDir
}

// mergeAliasFiles adds the aliases kept as files to the entries of the home directory. One name for two
// different directories is a conflict, whichever way it came about.
func (w *world) mergeAliasFiles() {
	files := w.aliasFiles()
	if len(files) == 0 {
		return
	}
	for _, f := range files {
		merged := false
		for _, a := range w.accts {
			if a.name != f.name {
				continue
			}
			merged = true
			a.file = true
			if a.home == "" || a.home != f.home {
				a.home, a.dir, a.state = "", w.canon(a.name), StateConflict
			}
		}
		if !merged {
			w.accts = append(w.accts, f)
		}
	}
	named := w.accts[1:]
	sort.SliceStable(named, func(i, j int) bool { return named[i].name < named[j].name })
}

// extra gives the managed home at dir an entry when no name leads to it. It goes by its id.
func (w *world) extra(id, dir string) *acct {
	for _, a := range w.extras {
		if a.name == id {
			return a
		}
	}
	a := &acct{name: id, home: id, dir: dir, state: w.dirState(dir)}
	a.rep, a.group = a, []*acct{a}
	if d := w.listAccounts()[0]; d.home == id {
		a.rep, a.group, a.also = d.rep, append(d.group, a), d.also
	}
	w.extras = append(w.extras, a)
	return a
}

// byHome finds a managed home by id: through its names, else in the homes directory.
func (w *world) byHome(id, bindPath string) (*acct, error) {
	for _, a := range w.extras {
		if a.name == id && a.state == StateOK {
			return a, nil
		}
	}
	for _, a := range w.listAccounts() {
		if a.home != id || a.name == DefaultName {
			continue
		}
		if a.state != StateOK {
			return nil, newError(CodeAccountUnavailable, a.dir, "home %s is %s: %s", id, w.shownState(a), a.dir)
		}
		return a.representative(), nil
	}
	dir := w.p.join(w.homesDir(), id)
	switch st, isDir := w.entryState(dir); {
	case st == StateOK && isDir:
		return w.extra(id, dir), nil
	case st == StateUnreadable || st == stateDangling && w.isLink(dir):
		return nil, newError(CodeAccountUnavailable, dir, "home %s is %s: %s", id, w.stated(DetectedAccount{ConfigDir: dir}).State, dir)
	}
	if err := w.unlisted(w.accountDirs()...); err != nil {
		return nil, err
	}
	if bindPath == "" {
		bindPath = dir
	}
	return nil, newError(CodeAccountNotFound, bindPath, "home %s not found", id)
}

// allHomes is every home once that can be read: those with a name first, default before the others, then the
// managed homes that no name leads to.
func (w *world) allHomes() []*acct {
	out := w.primaries()
	for _, a := range w.unnamedHomes() {
		if a.state == StateOK {
			out = append(out, a)
		}
	}
	return out
}

// unnamedHomes are the managed homes that no name leads to, by id, also those that cannot be read. A directory
// is given once: one that is listed by a name, or under an earlier id, is left out.
func (w *world) unnamedHomes() []*acct {
	var out []*acct
	known := map[string]bool{}
	seen := dirSet{}
	for _, a := range w.listAccounts() {
		if a.home != "" {
			known[a.home] = true
		}
		if (a.state == StateOK || a.state == StateUnreadable) && w.counts(a) {
			seen.add(w, a.dir)
		}
	}
	for _, id := range w.list(w.homesDir()) {
		dir := w.p.join(w.homesDir(), id)
		if ValidHomeID(id) && !known[id] && w.isHomeEntry(dir) && !seen.has(w, dir) {
			seen.add(w, dir)
			out = append(out, w.extra(id, dir))
		}
	}
	return out
}

// isHomeEntry says whether an entry of the homes directory is a home: a directory, one that cannot be looked at,
// or a link that leads nowhere. A file there is not.
func (w *world) isHomeEntry(dir string) bool {
	st, isDir := w.entryState(dir)
	switch st {
	case StateOK:
		return isDir
	case stateDangling:
		return w.isLink(dir)
	}
	return true
}

func (w *world) isLink(path string) bool {
	l, err := w.fs.Lstat(path)
	return err == nil && l.Type.IsLink()
}

// lookup finds the homes a reference means: one for a name or a home id, and every home signed in to it for
// an account. A home whose settings replace the login is not found by account.
func (w *world) lookup(ref, bindPath string) ([]*acct, error) {
	return w.lookupBy(ref, bindPath, func(a *acct) *Login { return w.loginAt(w.globalConfigPath(a.name)) })
}

// shownLogin is the login in the account object of a, which follows the environment where an operation by name
// does not (B1).
func (w *world) shownLogin(a *acct) *Login {
	left := w.noLogins
	w.noLogins = false
	defer func() { w.noLogins = left }()
	return w.detected(a).Login
}

// lookupBy is lookup with the login that a home is found by.
func (w *world) lookupBy(ref, bindPath string, loginOf func(*acct) *Login) ([]*acct, error) {
	account, org, isAccount := accountRef(ref)
	switch {
	case ValidName(ref):
		a, err := w.byName(ref, bindPath)
		return []*acct{a}, err
	case ValidHomeID(ref):
		a, err := w.byHome(ref, bindPath)
		return []*acct{a}, err
	case !isAccount:
		return nil, newError(CodeInvalidName, "", "invalid account reference %q", ref)
	}
	// also when one is found: there may be another
	if err := w.unlisted(w.accountDirs()...); err != nil {
		return nil, err
	}
	var out []*acct
	var login Login
	for _, a := range w.allHomes() {
		l := loginOf(a)
		if l == nil || l.AccountUUID != account || org != "" && l.OrganizationUUID != org || w.settingsReplaceLogin(a.dir) {
			continue
		}
		if len(out) > 0 && *l != login {
			return nil, newError(CodeReferenceAmbiguous, bindPath, "account %s is signed in to several organizations here: add the organization", account)
		}
		login = *l
		out = append(out, a)
	}
	if out == nil {
		return nil, newError(CodeAccountNotFound, bindPath, "nothing is signed in to account %s here", ref)
	}
	return out, nil
}

func (w *world) byName(name, bindPath string) (*acct, error) {
	if name == DefaultName {
		return w.account(DefaultName), nil
	}
	p := w.entryPath(name)
	a := w.account(name)
	switch {
	case a == nil:
		if err := w.unlisted(w.nameDirs()...); err != nil {
			return nil, err
		}
		if bindPath != "" {
			p = bindPath
		}
		return nil, newError(CodeAccountNotFound, p, "account %q not found", name)
	case a.state == StateConflict:
		return nil, newError(CodeAliasConflict, p, "%q is both an alias and another entry in the home directory", name)
	case a.state != StateOK:
		return nil, newError(CodeAccountUnavailable, p, "account %q is %s: %s", name, w.shownState(a), p)
	}
	return a, nil
}

func namesOf(accts []*acct) []string {
	out := make([]string, len(accts))
	for i, a := range accts {
		out[i] = a.name
	}
	return out
}

// nameFor turns a reference into a name for an operation that does not need the account to exist.
func (w *world) nameFor(ref string) (string, error) {
	if ValidName(ref) {
		if w.follower(ref) != nil {
			return w.account(DefaultName).representative().name, nil
		}
		switch a := w.account(ref); {
		case a == nil: // it may be there
			if err := w.unlisted(w.nameDirs()...); err != nil {
				return "", err
			}
		case a.state == StateConflict:
			_, err := w.byName(ref, "")
			return "", err
		}
		return ref, nil
	}
	a, err := w.gate(ref)
	if err != nil {
		if e, ok := err.(*Error); ok && e.Code == CodeAccountNotFound && ValidHomeID(ref) {
			return ref, nil
		}
		return "", err
	}
	return a.name, nil
}

// known is the name a reference stands for, or the reference itself when it leads to no single home.
func (w *world) known(ref string) string {
	if a, err := w.gate(ref); err == nil {
		return a.name
	}
	return ref
}

// ResolvedReference is the result of ResolveReference. Every entry of Homes is a reference to one home:
// its name, or its id when it has none. Login is who is signed in there, nil when nobody is.
type ResolvedReference struct {
	Homes []string `json:"homes"`
	Login *Login   `json:"login"`
}

// ResolveReference finds what a reference means (A2). An account can be signed in at several homes, and an
// account id alone is REFERENCE_AMBIGUOUS when it is signed in to several organizations here.
func ResolveReference(in Inputs, ref string) (res *ResolvedReference, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	homes, err := w.lookup(ref, "")
	if err != nil {
		return nil, err
	}
	return &ResolvedReference{Homes: namesOf(homes), Login: w.loginAt(w.globalConfigPath(homes[0].name))}, nil
}

// Home is one Claude Code config directory (A1), as Homes lists it.
type Home struct {
	// ID is a managed home's id, nil for the others: their name cannot change.
	ID   *string `json:"id"`
	Kind string  `json:"kind"`
	// Name is a reference to it: its first name, or its id when no name leads to it.
	Name      string   `json:"name"`
	ConfigDir string   `json:"configDir"`
	Aliases   []string `json:"aliases"`
	Login     *Login   `json:"login"`
	// ExpectedLogin is the login recorded with ConfirmLogin.
	ExpectedLogin *Login `json:"expectedLogin"`
	State         string `json:"state"`
}

// Homes lists every home once with all its names, also managed homes without one (A2). Default is first when it
// is used, then by name, then by id. A directory that Claude Code has not run on is left out. When a
// directory that has to be listed for this cannot be, that is IO_ERROR. The list is never nil.
func Homes(in Inputs) (res []Home, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	if err := w.listError(append(w.nameDirs(), w.homesDir())...); err != nil {
		return nil, err
	}
	out := []Home{}
	add := func(a *acct) {
		h := Home{ID: optStr(a.home), Kind: a.kind(), Name: a.name, ConfigDir: a.dir, Aliases: a.aliases(), State: w.shownState(a)}
		if a.state == StateOK {
			h.Login, h.ExpectedLogin = w.loginAt(w.globalConfigPath(a.name)), specLogin(w.spec(a).data)
		}
		out = append(out, h)
	}
	for _, a := range w.entries() {
		if (a.rep == nil || a.rep == a) && w.counts(a) {
			add(a)
		}
	}
	for _, a := range w.unnamedHomes() {
		add(a)
	}
	return out, nil
}

func (a *acct) kind() string {
	switch {
	case a.home != "":
		return KindManaged
	case a.name == DefaultName:
		return KindDefault
	}
	return KindPlain
}

// aliases are all names of the directory of a, sorted.
func (a *acct) aliases() []string {
	members := a.group
	if members == nil {
		members = []*acct{a}
	}
	out := append([]string{}, a.also...)
	for _, m := range members {
		if m.name != m.home {
			out = append(out, m.name)
		}
	}
	sort.Strings(out)
	return out
}

// AliasOptions are the options of AddAlias and RemoveAlias. They matter on macOS only.
type AliasOptions struct {
	// Link is about the link ~/.claude-<alias> next to the alias, for tools that know only such
	// directories. Claude Code started through it is a login of its own on macOS, so it is not made
	// unless asked for. RemoveAlias removes only the link when it is set.
	Link bool
}

// AliasResult is the result of AddAlias, RenameAlias and RemoveAlias: the names of the home afterwards.
type AliasResult struct {
	Home    string   `json:"home"`
	Aliases []string `json:"aliases"`
}

func (w *world) checkNewName(name string) error {
	if !ValidName(name) {
		return newError(CodeInvalidName, "", "invalid account name %q", name)
	}
	if name == DefaultName || w.isReserved(name) {
		return newError(CodeReservedName, "", "account name %q is reserved", name)
	}
	return nil
}

// taken gives the entry that already has a name, "" when it is free.
func (w *world) taken(name string) (string, error) {
	paths := []string{w.entryPath(name)}
	if w.usesAliasFiles() {
		paths = append(paths, w.aliasFile(name))
	}
	for _, p := range paths {
		if fi, err := w.lookAt(p); err != nil {
			return "", err
		} else if fi != nil {
			return p, nil
		}
	}
	return "", nil
}

func (w *world) newHomeID() string {
	if w.in.HomeID != nil {
		return w.in.HomeID()
	}
	var b [6]byte
	_, _ = rand.Read(b[:])
	return "h." + hex.EncodeToString(b[:])
}

// newHomeDir creates the homes directory with its missing parents and gives the path of a new home in it.
func (w *world) newHomeDir() (id, dir string, err error) {
	homes := w.homesDir()
	if err := w.mkdirState(homes, w.p.dirname(homes), homes); err != nil {
		return "", "", err
	}
	id = w.newHomeID()
	return id, w.p.join(homes, id), nil
}

func (w *world) writeAliasFile(id, name string) error {
	path := w.aliasFile(name)
	dir := w.p.dirname(path)
	if err := w.mkdirState(dir, w.p.dirname(dir), dir); err != nil {
		return err
	}
	f, err := w.fs.Open(path, OpenCreateExcl, 0o600)
	if err != nil {
		return inUse(err, path, name)
	}
	if _, err = io.WriteString(f, id+"\n"); err == nil {
		err = f.Sync()
	}
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		_ = w.fs.Unlink(path)
	}
	return err
}

// writeAlias makes a new name for a managed home: a link, or a file on macOS.
func (w *world) writeAlias(id, dir, name string) error {
	if w.usesAliasFiles() {
		return w.writeAliasFile(id, name)
	}
	return w.linkEntry(dir, name)
}

// linkEntry makes the link ~/.claude-<name>. When somebody took the name since it was looked for, it is in use.
func (w *world) linkEntry(dir, name string) error {
	p := w.entryPath(name)
	return inUse(w.fs.Symlink(dir, p, LinkDir), p, name)
}

func inUse(err error, path, name string) error {
	if isErrno(err, EEXIST) {
		return newError(CodeAccountExists, path, "%q is in use", name)
	}
	return err
}

// nameHome is writeAlias with, on macOS, the link beside the alias file. It makes both or none.
func (w *world) nameHome(id, dir, name string, link bool) error {
	err := w.writeAlias(id, dir, name)
	if err == nil && link {
		if err = w.linkEntry(dir, name); err != nil {
			_ = w.fs.Unlink(w.aliasFile(name))
		}
	}
	return err
}

// dropLink removes the link of an alias, and nothing else: a real directory is never touched.
func (w *world) dropLink(name string) error {
	p := w.entryPath(name)
	if fi, err := w.lookAt(p); err != nil || fi == nil || !fi.Type.IsLink() {
		return err
	}
	return w.removeLink(p)
}

func (w *world) dropAlias(a *acct) error {
	if a.file {
		if err := w.fs.Unlink(w.aliasFile(a.name)); err != nil && !isErrno(err, ENOENT) {
			return err
		}
	}
	return w.dropLink(a.name)
}

// aliasLock is the lock that every change to the aliases of a homes directory takes, "" when that directory is gone
// and there is nothing to protect.
func (w *world) aliasLock(home string) (string, error) {
	dir := w.p.dirname(w.p.dirname(home))
	if _, err := w.fs.Stat(dir); isErrno(err, ENOENT, ENOTDIR) {
		return "", nil
	} else if err != nil {
		return "", ioPath(err, dir)
	}
	return w.p.join(dir, "aliases.lock"), nil
}

// changeAliases runs an operation on the aliases of a managed home. plan makes its checks and gives the account, the
// path of the home and the change.
func changeAliases(in Inputs, plan func(w *world) (a *acct, home string, do func() error, err error)) (res *AliasResult, err error) {
	err = locked(in, func(w *world) (planned, error) {
		a, home, do, err := plan(w)
		if err != nil {
			return planned{}, err
		}
		if err := w.unlisted(w.nameDirs()...); err != nil { // another name may go through this one, and the result names them all
			return planned{}, err
		}
		lock, err := w.aliasLock(home)
		return planned{lock, func() error {
			if err := do(); err != nil {
				return err
			}
			res = &AliasResult{Home: a.home, Aliases: newWorld(in).namesOfHome(a.home)}
			return nil
		}}, err
	})
	if err != nil {
		return nil, err
	}
	return res, nil
}

func (w *world) namesOfHome(id string) []string {
	out := []string{}
	for _, a := range w.listAccounts() {
		if a.home == id && a.name != DefaultName {
			out = append(out, a.name)
		}
	}
	return out
}

func notManaged(name string) error {
	return newError(CodeHomeNotManaged, "", "%q is not a managed home: its name is its directory", name)
}

// throughSlot refuses to take a name away that ~/.claude goes through.
func (w *world) throughSlot(name string) error {
	l, _ := w.slotPaths()
	if through, err := w.goesThrough(l, name); err != nil {
		return err
	} else if through {
		return newError(CodeSlotState, l, "~/.claude goes through %q: activate it again first", name)
	}
	return nil
}

// goesThrough says whether path is a link to the entry of a name. Not knowing is an IO_ERROR, since that link would
// lead nowhere afterwards.
func (w *world) goesThrough(path, name string) (bool, error) {
	fi, err := w.lookAt(path)
	if err != nil || fi == nil || !fi.Type.IsLink() {
		return false, err
	}
	t, err := w.fs.Readlink(path)
	if isErrno(err, ENOENT) {
		return false, nil
	}
	if err != nil {
		return false, ioPath(err, path)
	}
	return w.linkTarget(t) == w.entryPath(name), nil
}

// slotHome is the id of the managed home that ~/.claude links straight to, empty when it does not.
func (w *world) slotHome() string {
	l, _ := w.slotPaths()
	t, err := w.fs.Readlink(l)
	if err != nil || !w.p.isAbs(t) {
		return ""
	}
	id, _ := w.managedHome(w.p.normalize(t))
	return id
}

// throughAlias refuses to take a name away that the link of another one goes through.
func (w *world) throughAlias(name string) error {
	for _, a := range w.listAccounts() {
		if a.name == name || a.name == DefaultName {
			continue
		}
		p := w.entryPath(a.name)
		if through, err := w.goesThrough(p, name); err != nil {
			return err
		} else if through {
			return newError(CodeAliasInUse, p, "%q links to %q: remove or rename it first", a.name, name)
		}
	}
	return nil
}

func hasEntryLink(w *world, name string) bool {
	fi, err := w.fs.Lstat(w.entryPath(name))
	return err == nil && fi.Type.IsLink()
}

// AddAlias gives a managed home another name (A2). A home that is not managed is HOME_NOT_MANAGED, and a name
// that is in use ACCOUNT_EXISTS. On macOS, Link also adds the link to an alias that the home already has.
func AddAlias(in Inputs, ref, alias string, opts AliasOptions) (res *AliasResult, err error) {
	defer func() { err = ioErr(err) }()
	return changeAliases(in, func(w *world) (*acct, string, func() error, error) {
		a, err := w.gate(ref)
		if err != nil {
			return nil, "", nil, err
		}
		if a.home == "" {
			return nil, "", nil, notManaged(a.name)
		}
		if err := w.checkNewName(alias); err != nil {
			return nil, "", nil, err
		}
		home := w.realDir(a)
		link := opts.Link && w.usesAliasFiles()
		return a, home, func() error {
			have := w.account(alias)
			if link && have != nil && have.home == a.home && have.file && !hasEntryLink(w, alias) {
				return w.linkEntry(home, alias)
			}
			if err := w.free(alias); err != nil {
				return err
			}
			return w.nameHome(a.home, home, alias, link)
		}, nil
	})
}

// free fails when a name is in use.
func (w *world) free(name string) error {
	if p, err := w.taken(name); err != nil {
		return err
	} else if p != "" {
		return newError(CodeAccountExists, p, "%q is in use", name)
	}
	return nil
}

// realDir is the path of a managed home, also when the account is default because the slot holds it.
func (w *world) realDir(a *acct) string {
	if a.name != DefaultName || a.home == "" {
		return a.dir
	}
	for _, m := range a.group {
		if m.name != DefaultName {
			return m.dir
		}
	}
	l, _ := w.slotPaths()
	if t, err := w.fs.Readlink(l); err == nil {
		return w.linkTarget(t)
	}
	return a.dir
}

// RenameAlias gives an alias another name (A2). The new one is made first, so an interrupted rename leaves both
// and never none. On macOS a link of the alias is renamed with it, which is a new login for whoever uses it.
// The caller makes sure that nothing runs with the old link as CLAUDE_CONFIG_DIR.
func RenameAlias(in Inputs, old, name string) (res *AliasResult, err error) {
	defer func() { err = ioErr(err) }()
	return changeAliases(in, func(w *world) (*acct, string, func() error, error) {
		if !ValidName(old) {
			return nil, "", nil, newError(CodeInvalidName, "", "invalid alias %q", old)
		}
		if w.follower(old) != nil {
			return nil, "", nil, notManaged(old)
		}
		a, err := w.gate(old)
		if err != nil {
			return nil, "", nil, err
		}
		if a.home == "" || a.name == DefaultName {
			return nil, "", nil, notManaged(old)
		}
		if err := w.checkNewName(name); err != nil {
			return nil, "", nil, err
		}
		return a, a.dir, func() error {
			if err := w.free(name); err != nil {
				return err
			}
			if err := w.throughSlot(old); err != nil {
				return err
			}
			if err := w.throughAlias(old); err != nil {
				return err
			}
			link := w.usesAliasFiles() && hasEntryLink(w, old)
			if err := w.nameHome(a.home, a.dir, name, link); err != nil {
				return err
			}
			return w.dropAlias(a)
		}, nil
	})
}

// RemoveAlias takes a name away from a managed home (A2), never the home. The last name of a home that exists is
// LAST_ALIAS. A name whose home is gone can be removed.
func RemoveAlias(in Inputs, alias string, opts AliasOptions) (res *AliasResult, err error) {
	defer func() { err = ioErr(err) }()
	return changeAliases(in, func(w *world) (*acct, string, func() error, error) {
		if !ValidName(alias) {
			return nil, "", nil, newError(CodeInvalidName, "", "invalid alias %q", alias)
		}
		if w.follower(alias) != nil {
			return nil, "", nil, notManaged(alias)
		}
		a := w.account(alias)
		if a == nil || a.home == "" || a.state == StateUnreadable {
			if _, err := w.gate(alias); err != nil {
				return nil, "", nil, err
			}
			return nil, "", nil, notManaged(alias)
		}
		if a.name == DefaultName {
			return nil, "", nil, notManaged(alias)
		}
		return a, a.dir, func() error {
			if err := w.throughSlot(alias); err != nil {
				return err
			}
			if err := w.throughAlias(alias); err != nil {
				return err
			}
			if opts.Link && a.file {
				return w.dropLink(alias)
			}
			if a.state == StateOK && len(w.namesOfHome(a.home)) < 2 {
				return newError(CodeLastAlias, "", "%q is the only name of its home", alias)
			}
			return w.dropAlias(a)
		}, nil
	})
}

// What a home's recorded login says about the current one.
const (
	loginFine = iota
	loginUnclear
	loginOther
	loginSpecInvalid
)

func specLogin(doc map[string]any) *Login {
	m, _ := doc["login"].(map[string]any)
	return loginOf(strField(m, "accountUuid"), strField(m, "organizationUuid"))
}

// checkLogin compares the login a home is meant for with the one in the global config gc. Nothing recorded,
// signed out and replaced by settings are all fine: no other account is billed. An invalid spec file is not: which
// login it recorded is not known.
func (w *world) checkLogin(a *acct, gc string) int {
	sp := w.spec(a)
	if sp.invalid {
		return loginSpecInvalid
	}
	want := specLogin(sp.data)
	if want == nil || w.settingsReplaceLogin(a.dir) {
		return loginFine
	}
	d, ok := w.readJSONObject(gc)
	if !ok {
		if _, err := w.fs.Stat(gc); isErrno(err, ENOENT, ENOTDIR) {
			return loginFine
		}
		return loginUnclear
	}
	if have := configLogin(d); have != nil && *have != *want {
		return loginOther
	}
	return loginFine
}

// refused says that a marker or a claim would not start a: another login than it is meant for, or an invalid spec file.
func (w *world) refused(a *acct) bool {
	c := w.checkLogin(a, w.globalConfigPath(a.name))
	return c == loginOther || c == loginSpecInvalid
}

// ConfirmLoginResult is the result of ConfirmLogin.
type ConfirmLoginResult struct {
	Login Login `json:"login"`
}

// ConfirmLogin records who is signed in at a home as the login it is meant for (A3), in its spec file. A claim or
// marker then refuses the home when someone else is signed in (LOGIN_MISMATCH). It fails with LOGIN_UNKNOWN when
// nobody is signed in or the global config cannot be read.
func ConfirmLogin(in Inputs, ref string) (res *ConfirmLoginResult, err error) {
	defer func() { err = ioErr(err) }()
	err = locked(in, func(w *world) (planned, error) {
		a, err := w.gate(ref)
		if err != nil {
			return planned{}, err
		}
		gc := w.globalConfigPath(a.name)
		l := w.loginAt(gc)
		if l == nil {
			return planned{}, newError(CodeLoginUnknown, gc, "nobody is signed in to %q", a.name)
		}
		return planned{w.specLock(a), func() error {
			res = &ConfirmLoginResult{Login: *l}
			_, err := w.mergeSpec(a, map[string]any{"login": map[string]any{"accountUuid": l.AccountUUID, "organizationUuid": l.OrganizationUUID}})
			return err
		}}, nil
	})
	if err != nil {
		return nil, err
	}
	return res, nil
}

func trimASCII(b []byte) string { return strings.Trim(string(b), " \t\n\v\f\r") }
