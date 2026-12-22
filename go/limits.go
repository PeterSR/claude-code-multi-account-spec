package multiaccount

import (
	"regexp"
	"strconv"
	"time"
)

// LimitsResult is the result of MarkLimited and ClearLimited: the limits as written. Entries are
// kept exactly as read (entries written by other tools keep their own keys), so they are generic
// JSON values.
type LimitsResult struct {
	Limits []any `json:"limits"`
}

// AvailableResult is the result of Available.
type AvailableResult struct {
	Available bool `json:"available"`
}

var rfc3339 = regexp.MustCompile(`^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$`)

// parseInstant parses an RFC 3339 instant with upper-case T and Z or a numeric offset, optional
// fractional seconds, a real calendar date, hour 0 to 23, minute and second 0 to 59 (no leap
// second) and offset hour 0 to 23 and minute 0 to 59.
func parseInstant(s string) (time.Time, bool) {
	m := rfc3339.FindStringSubmatch(s)
	if m == nil {
		return time.Time{}, false
	}
	n := func(i int) int { v, _ := strconv.Atoi(m[i]); return v }
	y, mo, d, h, mi, se := n(1), n(2), n(3), n(4), n(5), n(6)
	if h > 23 || mi > 59 || se > 59 {
		return time.Time{}, false
	}
	nsec := 0
	if f := m[7]; f != "" {
		nsec, _ = strconv.Atoi((f[1:] + "000000000")[:9])
	}
	off := 0
	if z := m[8]; z != "Z" {
		oh, _ := strconv.Atoi(z[1:3])
		om, _ := strconv.Atoi(z[4:6])
		if oh > 23 || om > 59 {
			return time.Time{}, false
		}
		off = oh*3600 + om*60
		if z[0] == '-' {
			off = -off
		}
	}
	t := time.Date(y, time.Month(mo), d, h, mi, se, nsec, time.UTC)
	if t.Year() != y || int(t.Month()) != mo || t.Day() != d {
		return time.Time{}, false // not a real calendar date
	}
	// the same instant, shown with the offset it was written with
	return t.Add(-time.Duration(off) * time.Second).In(time.FixedZone("", off)), true
}

// ParseInstant parses an RFC 3339 instant as B5 requires: upper-case T and Z or a numeric offset,
// optional fractional seconds, a real calendar date, no leap second. The result keeps the offset
// it was written with.
func ParseInstant(s string) (time.Time, bool) { return parseInstant(s) }

// limitsFile is where an account's limits are kept (B5): a file of its login, so that they follow the
// login and not the directory, or one in the account's directory when it has none.
type limitsFile struct {
	path  string
	login *Login
	// unclear is the global config that is there but cannot be understood, so who is signed in is not known.
	unclear string
}

func (w *world) limitsFile(name string) limitsFile {
	return w.limitsFileAt(w.configHome(name), w.globalConfigPath(name))
}

// sharedLimits is the limits file of a reference. Every home of an account has the same.
func (w *world) sharedLimits(ref string) (limitsFile, error) {
	homes, err := w.lookup(ref, "")
	if err != nil {
		return limitsFile{}, err
	}
	return w.limitsFile(homes[0].name), nil
}

// limitsOfRef finds the limits file of a reference, and limitsOfPlace that of an account from Detect or a
// resolution. Who is signed in is read each time.
func limitsOfRef(ref string) func(*world) (limitsFile, error) {
	return func(w *world) (limitsFile, error) { return w.sharedLimits(ref) }
}

func limitsOfPlace(a AccountPlace) func(*world) (limitsFile, error) {
	return func(w *world) (limitsFile, error) {
		p, err := mustPlace(a)
		if err != nil {
			return limitsFile{}, err
		}
		return w.limitsFileAt(p.configDir, p.globalConfig), nil
	}
}

// limitsFor is the world and the limits file of an account from Detect or a resolution, for what only reads.
func limitsFor(in Inputs, a AccountPlace) (*world, limitsFile, error) {
	w := newWorld(in)
	f, err := limitsOfPlace(a)(w)
	return w, f, err
}

func (w *world) limitsFileAt(configDir, globalConfig string) limitsFile {
	own := limitsFile{path: w.p.join(configDir, StateFileName)}
	if w.settingsReplaceLogin(configDir) {
		return own
	}
	if d, ok := w.readJSONObject(globalConfig); ok {
		if l := configLogin(d); l != nil {
			return limitsFile{path: w.p.join(OSDirs(w.in).State, "limits", l.key()+".json"), login: l}
		}
	} else if _, err := w.fs.Stat(globalConfig); !isErrno(err, ENOENT, ENOTDIR) {
		own.unclear = globalConfig
	}
	return own
}

// forWrite refuses when who is signed in is not known: the entry could end up where nobody looks.
func (f limitsFile) forWrite() error {
	if f.unclear != "" {
		return newError(CodeStateFileInvalid, f.unclear, "the global config cannot be read, so whose limit this is is not known")
	}
	return nil
}

// doc checks a decoded limits document: an object, version 1, the login's ids, limits absent or an
// array, not nested deeper than 100 levels.
func (f limitsFile) doc(v any, ok bool) (map[string]any, bool) {
	if !ok || jsonDepth(v) > maxJSONDepth {
		return nil, false
	}
	d, isObj := v.(map[string]any)
	if !isObj {
		return nil, false
	}
	if ver, ok := numberValue(d["version"]); !ok || ver != 1 {
		return nil, false
	}
	if f.login != nil && (d["accountUuid"] != f.login.AccountUUID || d["organizationUuid"] != f.login.OrganizationUUID) {
		return nil, false
	}
	if l, has := d["limits"]; has {
		if _, ok := l.([]any); !ok {
			return nil, false
		}
	}
	return d, true
}

func limitsOf(d map[string]any) []any {
	l, _ := d["limits"].([]any)
	return l
}

// readState is for reads: anything not understood is an empty state.
func (w *world) readState(f limitsFile) []any {
	b, ok := w.readFile(f.path)
	if !ok {
		return nil
	}
	v, ok := decodeJSON(b)
	d, ok := f.doc(v, ok)
	if !ok {
		return nil
	}
	return limitsOf(d)
}

// readStateForWrite is for writes: a missing file (or a link to a missing target) is empty, a file
// that is present but not understood is STATE_FILE_INVALID.
func (w *world) readStateForWrite(f limitsFile) (map[string]any, error) {
	sp := f.path
	invalid := newError(CodeStateFileInvalid, sp, "state file is not understood and will not be overwritten")
	fi, err := w.fs.Stat(sp)
	if err != nil {
		if isErrno(err, ENOENT, ENOTDIR) {
			d := map[string]any{"version": 1, "limits": []any{}}
			if f.login != nil {
				d["accountUuid"], d["organizationUuid"] = f.login.AccountUUID, f.login.OrganizationUUID
			}
			return d, nil
		}
		return nil, invalid
	}
	if fi.Type != TypeFile {
		return nil, invalid
	}
	b, ok := w.readFile(sp)
	if !ok {
		return nil, invalid
	}
	v, ok := decodeJSON(b)
	d, ok := f.doc(v, ok)
	if !ok {
		return nil, invalid
	}
	if _, has := d["limits"]; !has {
		d["limits"] = []any{}
	}
	return d, nil
}

// entryKey is the (window, model) key of an entry. Entries that are not objects, lack a string
// window or carry a model that is neither null nor a string have no key and never match.
func entryKey(x any) (window string, model *string, ok bool) {
	m, isObj := x.(map[string]any)
	if !isObj {
		return "", nil, false
	}
	window, ok = m["window"].(string)
	if !ok {
		return "", nil, false
	}
	switch mv := m["model"].(type) {
	case nil:
		return window, nil, true
	case string:
		return window, &mv, true
	}
	return "", nil, false
}

func sameKey(w1 string, m1 *string, w2 string, m2 *string) bool {
	if w1 != w2 || (m1 == nil) != (m2 == nil) {
		return false
	}
	return m1 == nil || *m1 == *m2
}

func entryUntil(x any) (time.Time, bool) {
	m, ok := x.(map[string]any)
	if !ok {
		return time.Time{}, false
	}
	s, ok := m["until"].(string)
	if !ok {
		return time.Time{}, false
	}
	return parseInstant(s)
}

func validEntry(e map[string]any) bool {
	if s, ok := e["window"].(string); !ok || s == "" {
		return false
	}
	if mv, has := e["model"]; has && mv != nil {
		if s, ok := mv.(string); !ok || s == "" {
			return false
		}
	}
	if s, ok := e["until"].(string); !ok {
		return false
	} else if _, ok := parseInstant(s); !ok {
		return false
	}
	for _, k := range []string{"reason", "updatedBy"} {
		if v, has := e[k]; has {
			if _, ok := v.(string); !ok {
				return false
			}
		}
	}
	return true
}

// dropPast removes entries whose readable until is at or before now.
func (w *world) dropPast(limits []any) []any {
	out := []any{}
	for _, x := range limits {
		if u, ok := entryUntil(x); ok && !u.After(w.now) {
			continue
		}
		out = append(out, x)
	}
	return out
}

// stateWrite merges into the limits file, whose lock is held: fn returns the limits to write.
func (w *world) stateWrite(f limitsFile, fn func(limits []any) []any) (*LimitsResult, error) {
	doc, err := w.readStateForWrite(f)
	if err != nil {
		return nil, err
	}
	limits := fn(limitsOf(doc))
	doc["version"] = 1
	doc["limits"] = limits
	b, err := marshalPlain(doc)
	if err != nil {
		return nil, err
	}
	if err := w.writeUnderLock(f.path, b); err != nil {
		return nil, err
	}
	return &LimitsResult{Limits: limits}, nil
}

// LimitEntry is the entry MarkLimited records. Model is nil for a window covering all models.
// Until keeps the offset it carries when written (RFC 3339, UTC as Z). Empty Reason and UpdatedBy
// are left out of the file.
type LimitEntry struct {
	Window    string
	Model     *string
	Until     time.Time
	Reason    string
	UpdatedBy string
}

// MarkLimited records a limit (B5) under the A3 lock: read, merge, write, holding the lock across
// all three. An empty Window, an empty non-nil Model or a zero Until is INVALID_ENTRY (checked
// after the account gate). Merging keeps the new entry for a key when its until is equal or later and drops
// entries already past. Everything else in the file is preserved as read, and a limits file that is
// present but not understood is never overwritten (STATE_FILE_INVALID). updatedAt is set to the
// clock's now.
func MarkLimited(in Inputs, name string, entry LimitEntry) (res *LimitsResult, err error) {
	defer func() { err = ioErr(err) }()
	return markLimited(in, limitsOfRef(name), entry.document())
}

func (entry LimitEntry) document() map[string]any {
	m := map[string]any{"window": entry.Window, "model": nil, "until": ""}
	if entry.Model != nil {
		m["model"] = *entry.Model
	}
	if !entry.Until.IsZero() {
		m["until"] = entry.Until.Format(time.RFC3339Nano)
	}
	if entry.Reason != "" {
		m["reason"] = entry.Reason
	}
	if entry.UpdatedBy != "" {
		m["updatedBy"] = entry.UpdatedBy
	}
	return m
}

// MarkLimitedFor is MarkLimited for an account from [Detect] or a resolution (see [IdentityFor]). A program that
// runs inside a session, such as a status line or a hook, should use it. A limit seen while the resolution has
// OverriddenBy is not the login's and must not be recorded. Without a directory (a pool) it is ACCOUNT_NOT_FOUND.
func MarkLimitedFor(in Inputs, a AccountPlace, entry LimitEntry) (res *LimitsResult, err error) {
	defer func() { err = ioErr(err) }()
	return markLimited(in, limitsOfPlace(a), entry.document())
}

func markLimited(in Inputs, find func(*world) (limitsFile, error), entry map[string]any) (res *LimitsResult, err error) {
	err = locked(in, func(w *world) (planned, error) {
		f, err := find(w)
		if err != nil {
			return planned{}, err
		}
		if !validEntry(entry) {
			return planned{}, newError(CodeInvalidEntry, "", "invalid limit entry")
		}
		if err := f.forWrite(); err != nil {
			return planned{}, err
		}
		if err := w.needClock(); err != nil {
			return planned{}, err
		}
		if f.login != nil { // the lock is in there
			dir := w.p.dirname(f.path)
			if err := w.mkdirState(dir, w.p.dirname(dir), dir); err != nil {
				return planned{}, err
			}
		}
		return planned{f.path + ".lock", func() error {
			res, err = w.stateWrite(f, func(limits []any) []any { return w.dropPast(w.mergeLimit(limits, entry)) })
			return err
		}}, nil
	})
	if err != nil {
		return nil, err
	}
	return res, nil
}

// mergeLimit puts a valid entry in the place of the one with its key, unless that one lasts longer.
func (w *world) mergeLimit(limits []any, entry map[string]any) []any {
	e := make(map[string]any, len(entry)+2)
	for k, v := range entry {
		e[k] = v
	}
	e["updatedAt"] = w.now.UTC().Format("2006-01-02T15:04:05Z")
	if _, has := e["model"]; !has {
		e["model"] = nil
	}
	ew, em, _ := entryKey(e)
	nu, _ := parseInstant(e["until"].(string))
	for i, o := range limits {
		if ow, om, ok := entryKey(o); ok && sameKey(ew, em, ow, om) {
			if ou, ok := entryUntil(o); !ok || !nu.Before(ou) {
				limits[i] = e
			}
			return limits
		}
	}
	return append(limits, e)
}

// ClearLimited removes the limit for (window, model) and drops entries already past (B5). With no
// state file nothing is written. model nil means a window covering all models.
func ClearLimited(in Inputs, name, window string, model *string) (res *LimitsResult, err error) {
	defer func() { err = ioErr(err) }()
	return clearLimited(in, limitsOfRef(name), window, model)
}

// ClearLimitedFor is ClearLimited for an account from [Detect] or a resolution.
func ClearLimitedFor(in Inputs, a AccountPlace, window string, model *string) (res *LimitsResult, err error) {
	defer func() { err = ioErr(err) }()
	return clearLimited(in, limitsOfPlace(a), window, model)
}

func clearLimited(in Inputs, find func(*world) (limitsFile, error), window string, model *string) (res *LimitsResult, err error) {
	err = locked(in, func(w *world) (planned, error) {
		f, err := find(w)
		if err != nil {
			return planned{}, err
		}
		if err := f.forWrite(); err != nil {
			return planned{}, err
		}
		if fi, err := w.lookAt(f.path); err != nil {
			return planned{}, err
		} else if fi == nil {
			return planned{"", func() error { res = &LimitsResult{Limits: []any{}}; return nil }}, nil
		}
		return planned{f.path + ".lock", func() error {
			res, err = w.stateWrite(f, func(limits []any) []any {
				kept := []any{}
				for _, x := range limits {
					if xw, xm, ok := entryKey(x); !ok || !sameKey(xw, xm, window, model) {
						kept = append(kept, x)
					}
				}
				return w.dropPast(kept)
			})
			return err
		}}, nil
	})
	if err != nil {
		return nil, err
	}
	return res, nil
}

// isAvailable is B5 availability: model is "" for all-models limits only.
func (w *world) isAvailable(f limitsFile, now time.Time, model string) bool {
	for _, x := range w.readState(f) {
		if !appliesTo(x, model) {
			continue
		}
		if u, ok := entryUntil(x); ok && u.After(now) {
			return false
		}
	}
	return true
}

// Available reports whether no limit applying to model runs past now (B5). A limit applies when
// its model is null or equals model; with an empty model only all-models limits apply. A state
// file that is not understood counts as empty.
func Available(in Inputs, name string, now time.Time, model string) (res *AvailableResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	f, err := w.sharedLimits(name)
	if err != nil {
		return nil, err
	}
	return &AvailableResult{Available: w.isAvailable(f, now, model)}, nil
}

// AvailableFor is Available for an account from [Detect] or a resolution.
func AvailableFor(in Inputs, a AccountPlace, now time.Time, model string) (res *AvailableResult, err error) {
	defer func() { err = ioErr(err) }()
	w, f, err := limitsFor(in, a)
	if err != nil {
		return nil, err
	}
	return &AvailableResult{Available: w.isAvailable(f, now, model)}, nil
}

// LimitInfo is one entry of Limits: the state file entry as stored, with missing strings as nil.
type LimitInfo struct {
	Window    string  `json:"window"`
	Model     *string `json:"model"`
	Until     string  `json:"until"`
	Reason    *string `json:"reason"`
	UpdatedBy *string `json:"updatedBy"`
	UpdatedAt *string `json:"updatedAt"`
}

// LimitsListResult is the result of Limits.
type LimitsListResult struct {
	Limits []LimitInfo `json:"limits"`
}

// Limits lists the entries of the account's limits file in file order, past ones included (B5). Only
// entries that are objects with a string window and a readable until are listed. A state file that
// is missing or not understood has none. Nothing is written.
func Limits(in Inputs, name string) (res *LimitsListResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	f, err := w.sharedLimits(name)
	if err != nil {
		return nil, err
	}
	return w.limits(f), nil
}

// LimitsFor is Limits for an account from [Detect] or a resolution.
func LimitsFor(in Inputs, a AccountPlace) (res *LimitsListResult, err error) {
	defer func() { err = ioErr(err) }()
	w, f, err := limitsFor(in, a)
	if err != nil {
		return nil, err
	}
	return w.limits(f), nil
}

func (w *world) limits(f limitsFile) *LimitsListResult {
	out := []LimitInfo{}
	for _, x := range w.readState(f) {
		m, ok := x.(map[string]any)
		if !ok {
			continue
		}
		win, ok := m["window"].(string)
		if !ok {
			continue
		}
		until, ok := m["until"].(string)
		if _, good := parseInstant(until); !ok || !good {
			continue
		}
		out = append(out, LimitInfo{Window: win, Model: strField(m, "model"), Until: until,
			Reason: strField(m, "reason"), UpdatedBy: strField(m, "updatedBy"), UpdatedAt: strField(m, "updatedAt")})
	}
	return &LimitsListResult{Limits: out}
}

// AvailableAtResult is the result of AvailableAt. AvailableAt is nil when the account is available
// now, else the latest applying until as UTC, with milliseconds only when non-zero.
type AvailableAtResult struct {
	AvailableAt *string `json:"availableAt"`
}

// AvailableAt reports when the account is next available for model (B5): nil when no applying
// entry has until after now, else the latest such until. Entries apply as in [Available].
func AvailableAt(in Inputs, name string, now time.Time, model string) (res *AvailableAtResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	f, err := w.sharedLimits(name)
	if err != nil {
		return nil, err
	}
	return w.availableAt(f, now, model), nil
}

// AvailableAtFor is AvailableAt for an account from [Detect] or a resolution.
func AvailableAtFor(in Inputs, a AccountPlace, now time.Time, model string) (res *AvailableAtResult, err error) {
	defer func() { err = ioErr(err) }()
	w, f, err := limitsFor(in, a)
	if err != nil {
		return nil, err
	}
	return w.availableAt(f, now, model), nil
}

func (w *world) availableAt(f limitsFile, now time.Time, model string) *AvailableAtResult {
	var latest time.Time
	found := false
	for _, x := range w.readState(f) {
		if !appliesTo(x, model) {
			continue
		}
		if u, ok := entryUntil(x); ok && u.After(now) && (!found || u.After(latest)) {
			latest, found = u, true
		}
	}
	out := &AvailableAtResult{}
	if found {
		u := latest.UTC()
		layout := "2006-01-02T15:04:05Z"
		if u.Nanosecond()/1e6 != 0 {
			layout = "2006-01-02T15:04:05.000Z"
			u = u.Truncate(time.Millisecond)
		}
		out.AvailableAt = strp(u.Format(layout))
	}
	return out
}

// appliesTo reports whether a state entry applies to model ("" means all-models limits only).
func appliesTo(x any, model string) bool {
	m, ok := x.(map[string]any)
	if !ok {
		return false
	}
	if mv := m["model"]; mv != nil {
		s, ok := mv.(string)
		return ok && model != "" && s == model
	}
	return true
}
