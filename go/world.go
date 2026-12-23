package multiaccount

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"slices"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
)

// Account states of a discovered entry.
const (
	StateOK = "ok"
	// StateUnreadable is a directory that cannot be looked into, or that may be on a drive that is not mounted.
	StateUnreadable = "unreadable"
	// StateGone is a directory that is not there now, while the one that would hold it can be listed. Pass over it for a start or
	// a search, and keep what was recorded about it.
	StateGone = "gone"
	// StateConflict is a name that means two different directories (macOS, A2).
	StateConflict = "conflict"
)

// stateDangling is a link, or an alias file, that leads nowhere. The rules are about that, and what is reported is gone or
// unreadable (see shownState).
const stateDangling = "dangling"

// DefaultName is the account that lives at $HOME/.claude.
const DefaultName = "default"

// maxJSONDepth is the nesting limit of spec and state files (the top-level object is level 1).
const maxJSONDepth = 100

// world is the per-call view of Inputs with memoised discovery.
type world struct {
	in       Inputs
	p        pathFlavor
	fs       FS
	env      map[string]string
	reserved []string
	hasClock bool
	now      time.Time

	listed bool
	accts  []*acct
	extras []*acct // managed homes without a name
	// followers are the names that follow ~/.claude (A2). They are not in accts, since nothing is decided by them.
	followers []*acct
	noDefault bool // ~/.claude was not there when they were looked for, so they lead nowhere
	warns     []Warning
	lists     map[string]listing
	specs     map[string]*specResult

	slotState   string
	hookDropped bool    // ignoreHookEnv had something to drop
	noLogins    bool    // leave out what takes reading a file of each account
	needNames   bool    // not knowing which accounts there are is an error when claims are searched
	viaDefault  *string // see defaultVia
	settings    map[string]settings
}

func newWorld(in Inputs) *world {
	w := &world{in: in, p: flavorFor(in.Platform), fs: in.FS, env: in.Env, reserved: in.Reserved, specs: map[string]*specResult{}, lists: map[string]listing{}}
	if w.env == nil {
		w.env = map[string]string{}
	}
	if o, ok := w.fs.(OSFS); ok {
		o.listings = &map[string][]string{}
		w.fs = o
	}
	if w.reserved == nil {
		w.reserved = ReservedNames()
	}
	if in.Clock != nil {
		w.hasClock = true
		w.now = in.Clock.Now()
	}
	return w
}

// needClock fails with ErrNoClock when the inputs carry no clock.
func (w *world) needClock() error {
	if !w.hasClock {
		return ErrNoClock
	}
	return nil
}

func (w *world) isReserved(name string) bool { return slices.Contains(w.reserved, name) }

// canon is the canonical path of a named account: nfc(join(home, ".claude-" + name)).
func (w *world) canon(name string) string { return nfc(w.p.join(w.in.Home, ".claude-"+name)) }

// entryPath is the (non NFC) path of an account entry under home, used in error paths.
func (w *world) entryPath(name string) string { return w.p.join(w.in.Home, ".claude-"+name) }

// configHome of an account: $HOME/.claude for default, the real path of a managed home, else ~/.claude-<name>.
func (w *world) configHome(name string) string {
	if name == DefaultName {
		return nfc(w.p.join(w.in.Home, ".claude")) // as Claude Code computes it (A1)
	}
	if a := w.account(name); a != nil {
		return a.dir
	}
	if ValidHomeID(name) {
		return w.p.join(w.homesDir(), name)
	}
	return w.canon(name)
}

func (w *world) suffix() string {
	if w.env["CLAUDE_CODE_CUSTOM_OAUTH_URL"] != "" {
		return "-custom-oauth"
	}
	return ""
}

func (w *world) isRegular(path string) bool {
	fi, err := w.fs.Stat(path)
	return err == nil && fi.Type == TypeFile
}

// maxJSONBytes is the longest file that is read as JSON. A longer one is one that is not valid JSON (A3). Only
// tests change it.
var maxJSONBytes = 64 << 20

// readCapped reads all of f, ok false when it is longer than maxJSONBytes.
func readCapped(f io.Reader) (b []byte, ok bool, err error) {
	b, err = io.ReadAll(io.LimitReader(f, int64(maxJSONBytes)+1))
	return b, len(b) <= maxJSONBytes, err
}

// readFileFlags reads a regular file (after Stat follows links) of at most maxJSONBytes. ok is false on any failure.
func (w *world) readFileFlags(path string, flags OpenFlag) ([]byte, bool) {
	fi, err := w.fs.Stat(path)
	if err != nil || fi.Type != TypeFile || fi.Size > int64(maxJSONBytes) {
		return nil, false
	}
	f, err := w.fs.Open(path, flags, 0)
	if err != nil {
		return nil, false
	}
	defer f.Close()
	b, ok, err := readCapped(f)
	if err != nil || !ok {
		return nil, false
	}
	return b, true
}

func (w *world) readFile(path string) ([]byte, bool) {
	return w.readFileFlags(path, OpenRead|OpenNonBlock)
}

// decodeJSON parses one strict UTF-8 JSON document. Numbers stay [json.Number].
func decodeJSON(b []byte) (any, bool) {
	if !utf8.Valid(b) {
		return nil, false
	}
	dec := json.NewDecoder(bytes.NewReader(b))
	dec.UseNumber()
	var v any
	if dec.Decode(&v) != nil {
		return nil, false
	}
	if _, err := dec.Token(); err != io.EOF {
		return nil, false
	}
	return v, true
}

// jsonDepth is the nesting depth of v; the top-level container is level 1.
func jsonDepth(v any) int {
	best := 0
	var rec func(x any, d int)
	rec = func(x any, d int) {
		if d > best {
			best = d
		}
		if d > maxJSONDepth+1 {
			return
		}
		switch t := x.(type) {
		case map[string]any:
			for _, c := range t {
				rec(c, d+1)
			}
		case []any:
			for _, c := range t {
				rec(c, d+1)
			}
		}
	}
	switch v.(type) {
	case map[string]any, []any:
		rec(v, 1)
	}
	return best
}

// readJSONObject reads a strict UTF-8 JSON object file; any failure or a non-object is "no data".
func (w *world) readJSONObject(path string) (map[string]any, bool) {
	b, ok := w.readFile(path)
	if !ok {
		return nil, false
	}
	v, ok := decodeJSON(b)
	if !ok {
		return nil, false
	}
	m, ok := v.(map[string]any)
	return m, ok
}

// numberValue converts a decoded JSON value to a float64 when it is a number.
func numberValue(v any) (float64, bool) {
	n, ok := v.(json.Number)
	if !ok {
		return 0, false
	}
	f, err := strconv.ParseFloat(string(n), 64)
	if err != nil || math.IsInf(f, 0) || math.IsNaN(f) {
		return 0, false
	}
	return f, true
}

// marshalPlain marshals without HTML escaping.
func marshalPlain(v any) ([]byte, error) {
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(v); err != nil {
		return nil, err
	}
	return bytes.TrimRight(buf.Bytes(), "\n"), nil
}

// globalConfigForHome is the effective global config file of a config home (A1): a legacy
// <home>/.config.json if it is a regular file, else .claude<suffix>.json inside it.
func (w *world) globalConfigForHome(ch string) string {
	legacy := w.p.join(ch, ".config.json")
	if w.isRegular(legacy) {
		return legacy
	}
	return w.p.join(ch, ".claude"+w.suffix()+".json")
}

// globalConfigPath is the effective global config file of an account: for default it sits in
// $HOME (with the legacy file taking precedence inside ~/.claude), for others in the config home, except for one
// that only plain claude has used.
func (w *world) globalConfigPath(name string) string {
	if name != DefaultName {
		if a := w.account(name); a != nil && w.usesDefaultConfig(a) {
			name = DefaultName
		}
	}
	return w.ownGlobalConfigPath(name)
}

// usesDefaultConfig says whether an account is a directory that ~/.claude leads to and that has no global config
// file of its own: what is signed in there is in ~/.claude.json, and only plain claude finds it. In a managed
// slot ~/.claude.json is a link into the account, which may not be there yet.
func (w *world) usesDefaultConfig(a *acct) bool {
	return w.leadsToDefault(a) && !w.hasOwnConfig(a.dir) && !w.slotManaged()
}

// listing is what a directory held when it was first looked at.
type listing struct {
	names []string
	err   error
}

// list gives the entries of a directory that says which accounts there are. It is read once, so that every part of
// an operation sees the same. A directory that is not there has none, and one that cannot be listed has none and an
// error for listError.
func (w *world) list(dir string) []string {
	l, ok := w.lists[dir]
	if !ok {
		l.names, l.err = w.fs.ReadDir(dir)
		if isErrno(l.err, ENOENT) || dir != w.in.Home && isErrno(l.err, ENOTDIR) {
			if at := w.deadLink(dir); at == "" {
				l.err = nil
			} else {
				l.err = &Error{Code: CodeIOError, Path: dir, Message: fmt.Sprintf("cannot list %s: the link %s on the way leads nowhere", dir, at)}
			}
		}
		// alias files that are listed and cannot be reached must not be passed over
		if l.err == nil && len(l.names) > 0 && w.usesAliasFiles() && dir == w.aliasesDir() && w.closed(dir) {
			l.names, l.err = nil, fsErr("readdir", dir, EACCES)
		}
		w.lists[dir] = l
	}
	return l.names
}

// deadLink is the first part of path that is a link that leads nowhere, "" when there is none. What is behind
// such a link may well be there.
func (w *world) deadLink(path string) string {
	at, comps := w.p.split(path)
	for _, c := range comps {
		at = w.p.join(at, c)
		l, err := w.fs.Lstat(at)
		if err != nil {
			return ""
		}
		if l.Type.IsLink() {
			if _, err := w.fs.Stat(at); err != nil {
				return at
			}
		}
	}
	return ""
}

// unlisted is the IO_ERROR for the first of the directories that cannot be listed, nil when all can.
func (w *world) unlisted(dirs ...string) error { return ioErr(w.listError(dirs...)) }

// nameDirs are the directories that hold the names of accounts.
func (w *world) nameDirs() []string {
	if w.usesAliasFiles() {
		return []string{w.in.Home, w.aliasesDir()}
	}
	return []string{w.in.Home}
}

// listError is why one of the directories cannot be listed, nil when all can.
func (w *world) listError(dirs ...string) error {
	for _, d := range dirs {
		w.list(d)
		if err := w.lists[d].err; err != nil {
			return err
		}
	}
	return nil
}

func (w *world) listingWarnings(dirs ...string) []Warning {
	out := []Warning{}
	for _, d := range dirs {
		if w.listError(d) != nil {
			out = append(out, warn(WarnListingFailed, d))
		}
	}
	return out
}

// claimsKnown fails when it cannot be found out which accounts there are, for operations that must not take that
// for a machine without claims.
func (w *world) claimsKnown() error {
	if !w.needNames {
		return nil
	}
	return w.listError(w.nameDirs()...)
}

func (w *world) slotManaged() bool {
	if w.slotState == "" {
		w.slotState = w.slot().State
	}
	return w.slotState == SlotManaged
}

// ownGlobalConfigPath is where Claude Code started as that account looks.
func (w *world) ownGlobalConfigPath(name string) string {
	ch := w.configHome(name)
	legacy := w.p.join(ch, ".config.json")
	if w.isRegular(legacy) {
		return legacy
	}
	base := ".claude" + w.suffix() + ".json"
	if name == DefaultName {
		return w.p.join(w.in.Home, base)
	}
	return w.p.join(ch, base)
}

// gate finds the one home a reference means, for ops that read or write inside it. Callers go on with the name
// of the result, not with the reference.
func (w *world) gate(ref string) (*acct, error) { return w.gateAt(ref, "") }

// gateAt is gate with the path reported in ACCOUNT_NOT_FOUND (a marker file or claimed directory).
func (w *world) gateAt(ref, bindPath string) (*acct, error) {
	homes, err := w.lookup(ref, bindPath)
	if err != nil {
		return nil, err
	}
	if len(homes) > 1 {
		return nil, newError(CodeReferenceAmbiguous, bindPath, "account %s is signed in at several homes: %s", ref, strings.Join(namesOf(homes), ", "))
	}
	return homes[0], nil
}

func (w *world) checkName(name string) error {
	if !ValidReference(name) {
		return newError(CodeInvalidName, "", "invalid account reference %q", name)
	}
	return nil
}

// checkSlotName accepts a valid reference other than default (B7).
func (w *world) checkSlotName(name string) error {
	if !ValidReference(name) || name == DefaultName {
		return newError(CodeInvalidName, "", "a named account is required, got %q", name)
	}
	return nil
}
