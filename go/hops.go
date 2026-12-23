package multiaccount

import (
	"cmp"
	"encoding/json"
	"regexp"
	"sort"
	"strconv"
	"strings"
)

// Tri is a true, false or unknown answer (B8 loginsDiffer and crossesOrg). It marshals to the JSON
// values true, false and "unknown".
type Tri int

// The three answers.
const (
	TriFalse Tri = iota
	TriTrue
	TriUnknown
)

// String is true, false or unknown.
func (t Tri) String() string {
	switch t {
	case TriTrue:
		return "true"
	case TriUnknown:
		return "unknown"
	}
	return "false"
}

// MarshalJSON writes true, false or "unknown".
func (t Tri) MarshalJSON() ([]byte, error) {
	switch t {
	case TriTrue:
		return []byte("true"), nil
	case TriUnknown:
		return []byte(`"unknown"`), nil
	}
	return []byte("false"), nil
}

// Resume says where and how to resume a session: run claude with Args in Cwd (nil when unknown).
type Resume struct {
	Cwd  *string  `json:"cwd"`
	Args []string `json:"args"`
}

// MovePlan is the result of PlanMove (B8).
type MovePlan struct {
	// SourceStatus is the status of the newest source entry: live, unknown, dead or none.
	SourceStatus string `json:"sourceStatus"`
	// TargetStatus is B3's status for the session id in the target account: live, unknown, dead or none.
	TargetStatus string `json:"targetStatus"`
	// TargetHolds is none, prefix, diverged or other.
	TargetHolds  string `json:"targetHolds"`
	LoginsDiffer Tri    `json:"loginsDiffer"`
	CrossesOrg   Tri    `json:"crossesOrg"`
	// Reason, From and To are those of [Organizations], to ask the user with.
	Reason string         `json:"reason"`
	From   []Organization `json:"from"`
	To     *Organization  `json:"to"`
	Resume Resume         `json:"resume"`
}

// MarshalJSON writes an empty reason as null.
func (p MovePlan) MarshalJSON() ([]byte, error) {
	type plain MovePlan
	return json.Marshal(struct {
		plain
		Reason any `json:"reason"`
	}{plain(p), nullable(p.Reason)})
}

// HopEnd is one side of a hop record. A uuid is nil when unknown, in To also when something may have replaced the login.
type HopEnd struct {
	Account          string  `json:"account"`
	SessionID        string  `json:"sessionId"`
	AccountUUID      *string `json:"accountUuid"`
	OrganizationUUID *string `json:"organizationUuid"`
	// Home is the id of a managed home, left out for another.
	Home *string `json:"home,omitempty"`
}

// HopRecord is a hop record as written (B8). The field order is the key order of the file.
type HopRecord struct {
	Version int    `json:"version"`
	Via     string `json:"via"`
	At      string `json:"at"`
	From    HopEnd `json:"from"`
	To      HopEnd `json:"to"`
}

// MoveOptions are the options of MoveSession.
type MoveOptions struct {
	// Force proceeds although B3 reports an unknown source session. It never overrides a live one.
	Force bool
}

// MoveResult is the result of MoveSession (B8).
type MoveResult struct {
	Hop     HopRecord `json:"hop"`
	Copied  []string  `json:"copied"`
	Skipped []string  `json:"skipped"`
	// Kept is that of [HandoverResult]: old transcripts in the target to tell the user about.
	Kept   []string `json:"kept,omitempty"`
	Resume Resume   `json:"resume"`
}

// Ancestor is one step of a session's ancestry (B8). Via is how the session continued from the
// previous entry (nil for the first). Found is false only for a first entry whose transcript is gone.
type Ancestor struct {
	Account   string  `json:"account"`
	SessionID string  `json:"sessionId"`
	Via       *string `json:"via"`
	Found     bool    `json:"found"`
}

const maxAncestorSteps = 1000

var hopFilePattern = regexp.MustCompile(`^[0-9]{8}T[0-9]{6}Z-[1-9][0-9]*\.json$`)

// representative is the name of the alias group's representative of an account, else the name.
func (w *world) representative(name string) string {
	if a := w.account(name); a != nil && a.rep != nil {
		return a.rep.name
	}
	return name
}

type checkedMove struct {
	plan   MovePlan
	ref    SessionRef
	source SessionLocation
	toRep  string
	login  IdentityInfo // for the hop record
}

func (w *world) checkMove(ref, to string) (*checkedMove, error) {
	r, err := ParseSessionRef(ref)
	if err != nil {
		return nil, err
	}
	r, err = w.homeOfSession(r, true)
	if err != nil {
		return nil, err
	}
	target, err := w.gate(to)
	if err != nil {
		return nil, err
	}
	to = target.name
	if w.sameAccount(r.Account, to) {
		return nil, newError(CodeSameAccount, "", "%q and %q are the same account", r.Account, to)
	}
	if err := w.staysHere(w.detected(target)); err != nil { // claude --resume would not find it
		return nil, err
	}
	sv, err := w.surveyHandover(r.SessionID, w.configHome(r.Account), w.configHome(to))
	if err != nil {
		return nil, err
	}
	entries, err := w.locateIn(r.SessionID, w.representative(r.Account))
	if err != nil {
		return nil, err
	}
	if err := w.sourceBlocked(r.SessionID, r.Account, sv.src.root, w.looksAt(sv.src.paths(w, r.SessionID)...), to, sv.dst.root); err != nil {
		return nil, err
	}
	if len(entries) == 0 {
		return nil, sessionNotFound(r.SessionID, r.Account)
	}
	source := entries[0].loc
	if _, ok := sv.unpaired(r.SessionID); !ok { // else that comes first, and TargetHolds says it
		if err := w.targetBlocked(r.SessionID, to, sv); err != nil {
			return nil, err
		}
	}
	holds, _, err := w.fastForwardState(r.SessionID, sv)
	if err != nil {
		return nil, err
	}
	if holds == HoldsPrefix {
		if err := w.canReplace(sv.dst); err != nil {
			return nil, err
		}
	}
	sourceStatus, targetStatus := w.statusFor(w.configHome(r.Account), r.SessionID), w.statusFor(w.configHome(to), r.SessionID)
	config := w.globalConfigPath(to)
	ident := w.identityAt(config)
	differ := loginsDiffer(source.Owner, ident)
	orgs, _ := w.crossing(&entries[0].transcript, source.ConfigDir, config, w.configHome(to))
	return &checkedMove{
		plan: MovePlan{SourceStatus: sourceStatus, TargetStatus: targetStatus, TargetHolds: holds, LoginsDiffer: differ, CrossesOrg: orgs.Crosses,
			Reason: orgs.Reason, From: orgs.From, To: orgs.To, Resume: resumeArgs(r.SessionID, source.Cwd, differ != TriFalse)},
		ref:    r,
		source: source,
		toRep:  w.representative(to),
		login:  w.recordedLogin(ident, w.configHome(to)),
	}, nil
}

// recordedLogin is the login that a hop record names: none when something may replace it, since the content goes elsewhere then.
func (w *world) recordedLogin(ident *IdentityInfo, configDir string) IdentityInfo {
	if ident == nil || w.mayBeElsewhere(configDir) {
		return IdentityInfo{}
	}
	return *ident
}

// loginsDiffer compares the owner of a transcript with who is signed in (B8).
func loginsDiffer(owner *SessionOwner, ident *IdentityInfo) Tri {
	if owner == nil || ident == nil {
		return TriUnknown
	}
	from, to := loginOf(owner.AccountUUID, owner.OrganizationUUID), loginOf(ident.AccountUUID, ident.OrganizationUUID)
	if from == nil || to == nil {
		return TriUnknown
	}
	return boolTri(*from != *to)
}

func resumeArgs(id string, cwd *string, allowSwitch bool) Resume {
	args := []string{"--resume", id}
	if allowSwitch {
		args = append(args, "--allow-account-switch")
	}
	return Resume{Cwd: cwd, Args: args}
}

// homeOfSession turns the account of a session reference into a name. An account that is signed in at several
// homes means the one that holds the session. With move it must not have a newer one behind a link in another home.
func (w *world) homeOfSession(r SessionRef, move bool) (SessionRef, error) {
	homes, err := w.lookup(r.Account, "")
	if err != nil {
		return r, err
	}
	if len(homes) > 1 {
		var holding []*acct
		var have []string
		for _, a := range homes {
			entries, err := w.locateIn(r.SessionID, a.name)
			if err != nil {
				return r, err
			}
			if len(entries) > 0 {
				holding = append(holding, a)
			}
			for _, e := range entries {
				have = append(have, e.loc.TranscriptPath)
			}
		}
		switch len(holding) {
		case 0, 1:
			if move {
				if err := w.anyBlocked(r.SessionID, homes, w.looksAt(have...)); err != nil {
					return r, err
				}
			}
			if holding == nil {
				return r, sessionNotFound(r.SessionID, r.Account)
			}
			homes = holding
		default:
			return r, newError(CodeReferenceAmbiguous, "", "session %q is in several homes of %s: %s", r.SessionID, r.Account, strings.Join(namesOf(holding), ", "))
		}
	}
	return SessionRef{Account: homes[0].name, SessionID: r.SessionID}, nil
}

// anyBlocked is sourceBlocked for several homes: a session behind a link before a home where that cannot be seen.
func (w *world) anyBlocked(id string, homes []*acct, have []FileInfo) error {
	var closed error
	for _, a := range homes {
		err := w.sourceBlocked(id, a.name, a.dir, have, "", "")
		if isSourceBlocked(err) {
			return err
		}
		closed = cmp.Or(closed, err)
	}
	return closed
}

// recordRef is homeOfSession for reading records, whose accounts may be gone: then it is the reference as given.
func (w *world) recordRef(r SessionRef) (SessionRef, error) {
	named, err := w.homeOfSession(r, false)
	if e, ok := err.(*Error); ok && (e.Code == CodeReferenceAmbiguous || e.Code == CodeIOError) || err != nil && !ok {
		return r, err
	} else if err != nil {
		return r, nil
	}
	return SessionRef{Account: w.recordName(named.Account), SessionID: r.SessionID}, nil
}

// recordName is the name records of a managed home are compared by: its first one, since any of them may have
// been written. Another account goes by the name as given.
func (w *world) recordName(name string) string {
	if w.follower(name) != nil { // what it meant when it was written is not known
		return name
	}
	if a := w.account(name); a != nil && a.home != "" && a.name != DefaultName {
		return w.representative(name)
	}
	return name
}

func boolTri(b bool) Tri {
	if b {
		return TriTrue
	}
	return TriFalse
}

// PlanMove describes a hop of ref ("<account>:<session-id>") to the account to without changing
// anything (B8). Errors in order: INVALID_SESSION_REF, the account gate for the ref's account then
// to, SAME_ACCOUNT, CONFIG_DIR_REDIRECTED when the settings of to send its sessions elsewhere, then every error that MoveSession would give before it writes. Only what the plan can say itself is no
// error: SESSION_LIVE is in SourceStatus and TargetStatus, SESSION_DIVERGED and SESSION_EXISTS are in TargetHolds.
func PlanMove(in Inputs, ref, to string) (res *MovePlan, err error) {
	defer func() { err = ioErr(err) }()
	p, err := newWorld(in).checkMove(ref, to)
	if err != nil {
		return nil, err
	}
	return &p.plan, nil
}

// mkdirState creates path with mode 0700 and missing parents that are inside home, or are the state
// directory or dir themselves. Any other missing parent makes Mkdir fail.
func (w *world) mkdirState(path, state, dir string) error {
	if _, err := w.fs.Lstat(path); err == nil {
		return nil
	}
	if par, ok := w.p.parent(path); ok && (par == state || par == dir || w.insideHome(par)) {
		if err := w.mkdirState(par, state, dir); err != nil {
			return err
		}
	}
	if err := w.fs.Mkdir(path, 0o700); err != nil && ErrnoOf(err) != EEXIST {
		return err
	}
	return nil
}

func (w *world) insideHome(path string) bool {
	home := strings.TrimRight(w.p.join(w.in.Home), w.p.sep())
	return strings.HasPrefix(path, home+w.p.sep())
}

func (w *world) writeHop(hop HopRecord) error {
	state := OSDirs(w.in).State
	hops := w.p.join(state, "hops")
	if err := w.mkdirState(hops, state, hops); err != nil {
		return err
	}
	data, err := marshalPlain(hop)
	if err != nil {
		return err
	}
	data = append(data, '\n')
	stamp := strings.NewReplacer("-", "", ":", "").Replace(hop.At)
	for n := 1; ; n++ {
		path := w.p.join(hops, stamp+"-"+strconv.Itoa(n)+".json")
		f, err := w.fs.Open(path, OpenCreateExcl, 0o600)
		if err != nil {
			if ErrnoOf(err) == EEXIST {
				continue
			}
			return err
		}
		_, err = f.Write(data)
		if err == nil {
			err = f.Sync()
		}
		if cerr := f.Close(); err == nil {
			err = cerr
		}
		return err
	}
}

// MoveSession hops ref to the account to (B8): the checks of PlanMove, then HandoverSession with
// FastForward and Force (so SESSION_LIVE and SESSION_DIVERGED apply), then a hop record in
// <state>/hops/. The Hop of the result is the record as written.
func MoveSession(in Inputs, ref, to string, opts MoveOptions) (res *MoveResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	p, err := w.checkMove(ref, to)
	if err != nil {
		return nil, err
	}
	if err := w.needClock(); err != nil {
		return nil, err
	}
	h, err := HandoverSession(in, p.ref.SessionID, p.ref.Account, p.toRep, HandoverOptions{FastForward: true, Force: opts.Force})
	if err != nil {
		return nil, err
	}
	var fromUUID, fromOrg *string
	if o := p.source.Owner; o != nil {
		fromUUID, fromOrg = o.AccountUUID, o.OrganizationUUID
	}
	hop := HopRecord{
		Version: 1, Via: "switch", At: w.now.UTC().Format("2006-01-02T15:04:05Z"),
		From: HopEnd{Account: p.source.Account, SessionID: p.ref.SessionID, AccountUUID: fromUUID, OrganizationUUID: fromOrg, Home: p.source.Home},
		To:   HopEnd{Account: p.toRep, SessionID: p.ref.SessionID, AccountUUID: p.login.AccountUUID, OrganizationUUID: p.login.OrganizationUUID, Home: optStr(w.account(p.toRep).home)},
	}
	if err := w.writeHop(hop); err != nil {
		return nil, err
	}
	return &MoveResult{Hop: hop, Copied: h.Copied, Skipped: h.Skipped, Kept: h.Kept, Resume: p.plan.Resume}, nil
}

func isHopEnd(v any) bool {
	m, ok := v.(map[string]any)
	if !ok {
		return false
	}
	_, a := m["account"].(string)
	_, s := m["sessionId"].(string)
	return a && s
}

// allHops returns every valid hop record with its file name added, sorted by file name bytewise.
func (w *world) allHops() ([]map[string]any, error) {
	dir := w.p.join(OSDirs(w.in).State, "hops")
	names, err := w.fs.ReadDir(dir)
	if err != nil {
		if isErrno(err, ENOENT, ENOTDIR) {
			return []map[string]any{}, nil
		}
		return nil, ioPath(err, dir)
	}
	var files []string
	for _, n := range names {
		if hopFilePattern.MatchString(n) {
			files = append(files, n)
		}
	}
	sort.Strings(files)
	out := []map[string]any{}
	for _, n := range files {
		path := w.p.join(dir, n)
		f, err := w.fs.Open(path, OpenRead|OpenNonBlock, 0)
		if err != nil {
			if ErrnoOf(err) == ENOENT {
				continue
			}
			return nil, ioPath(err, path)
		}
		data, short, err := readCapped(f)
		f.Close()
		if err != nil {
			return nil, ioPath(err, path)
		}
		v, ok := decodeJSON(data)
		rec, isObj := v.(map[string]any)
		if !short || !ok || !isObj {
			continue
		}
		if ver, isNum := numberValue(rec["version"]); !isNum || ver != 1 {
			continue
		}
		if !isHopEnd(rec["from"]) || !isHopEnd(rec["to"]) {
			continue
		}
		rec["file"] = n
		out = append(out, rec)
	}
	return out, nil
}

// hopEndOf gives the session of one side of a record. A recorded home finds the account under its present name, so
// that a rename loses nothing.
func (w *world) hopEndOf(rec map[string]any, side string) (account, sessionID string) {
	m := rec[side].(map[string]any)
	account, sessionID = m["account"].(string), m["sessionId"].(string)
	if id, ok := m["home"].(string); ok && ValidHomeID(id) {
		if names := w.namesOfHome(id); len(names) > 0 {
			return names[0], sessionID
		}
		return id, sessionID
	}
	return w.recordName(account), sessionID
}

// HopsOf returns the hop records that start or end at ref, sorted by file name, each with "file"
// added (B8). A record is returned as it was written, with its unknown keys.
func HopsOf(in Inputs, ref string) (res []map[string]any, err error) {
	defer func() { err = ioErr(err) }()
	r, err := ParseSessionRef(ref)
	if err != nil {
		return nil, err
	}
	w := newWorld(in)
	if r, err = w.recordRef(r); err != nil {
		return nil, err
	}
	all, err := w.allHops()
	if err != nil {
		return nil, err
	}
	out := []map[string]any{}
	for _, h := range all {
		for _, side := range []string{"from", "to"} {
			if a, s := w.hopEndOf(h, side); a == r.Account && s == r.SessionID {
				out = append(out, h)
				break
			}
		}
	}
	return out, nil
}

// Ancestors walks back from ref, oldest first (B8). The parent of a session is the from of the last
// hop record (by file name) that ends at it and sorts before the hop the walk arrived through (any
// hop for ref itself), with via "switch", so a round trip is walked back through both hops; else the first other session id in
// the first derived-from line of its account's newest transcript, with that entry's via. The walk
// stops at a session without a parent, at a parent already visited with the same hop bound, after 1000 steps, or at a parent
// whose transcript is not found. The last entry is ref.
func Ancestors(in Inputs, ref string) (res []Ancestor, err error) {
	defer func() { err = ioErr(err) }()
	r, err := ParseSessionRef(ref)
	if err != nil {
		return nil, err
	}
	w := newWorld(in)
	if r, err = w.recordRef(r); err != nil {
		return nil, err
	}
	hops, err := w.allHops()
	if err != nil {
		return nil, err
	}
	type key struct{ account, id string }
	// hopsInto lists, per session, the from of every hop that ends at it with that hop's file name,
	// in file name order.
	type hopFrom struct {
		file string
		from key
	}
	hopsInto := map[key][]hopFrom{}
	for _, h := range hops {
		ta, ts := w.hopEndOf(h, "to")
		fa, fs := w.hopEndOf(h, "from")
		hopsInto[key{ta, ts}] = append(hopsInto[key{ta, ts}], hopFrom{h["file"].(string), key{fa, fs}})
	}
	cache := map[key][]located{}
	lookup := func(k key) ([]located, error) {
		if v, ok := cache[k]; ok {
			return v, nil
		}
		var v []located
		if sessionIDPattern.MatchString(k.id) {
			var err error
			if v, err = w.locateIn(k.id, k.account); err != nil {
				return nil, err
			}
		}
		cache[k] = v
		return v, nil
	}
	derivedParent := func(k key) (string, *string, bool, error) {
		entries, err := lookup(k)
		if err != nil || len(entries) == 0 {
			return "", nil, false, err
		}
		for _, item := range entries[0].derived {
			m, ok := item.(map[string]any)
			if !ok {
				continue
			}
			id, ok := m["id"].(string)
			if !ok || id == k.id || !sessionIDPattern.MatchString(id) {
				continue
			}
			return id, strField(m, "via"), true, nil
		}
		return "", nil, false, nil
	}
	// A step is bounded by the hop it arrived through (empty for the start and for derived-from steps).
	type node struct {
		k     key
		bound string
	}
	cur := node{key{r.Account, r.SessionID}, ""}
	chain := []key{cur.k}
	vias := []*string{nil}
	seen := map[node]bool{cur: true}
	for step := 0; step < maxAncestorSteps; step++ {
		var parent node
		var via *string
		found := false
		list := hopsInto[cur.k]
		for i := len(list) - 1; i >= 0; i-- {
			if cur.bound == "" || list[i].file < cur.bound {
				s := "switch"
				parent, via, found = node{list[i].from, list[i].file}, &s, true
				break
			}
		}
		if !found {
			id, v, ok, err := derivedParent(cur.k)
			if err != nil {
				return nil, err
			}
			if !ok {
				break
			}
			parent, via = node{key{cur.k.account, id}, ""}, v
		}
		if seen[parent] {
			break
		}
		seen[parent] = true
		vias[len(vias)-1] = via
		chain = append(chain, parent.k)
		vias = append(vias, nil)
		cur = parent
		entries, err := lookup(cur.k)
		if err != nil {
			return nil, err
		}
		if len(entries) == 0 {
			break
		}
	}
	out := make([]Ancestor, 0, len(chain))
	for i := len(chain) - 1; i >= 0; i-- {
		found := true
		if i == len(chain)-1 {
			entries, err := lookup(chain[i])
			if err != nil {
				return nil, err
			}
			found = len(entries) > 0
		}
		out = append(out, Ancestor{Account: chain[i].account, SessionID: chain[i].id, Via: vias[i], Found: found})
	}
	return out, nil
}
