package multiaccount

import (
	"cmp"
	"encoding/json"
	"slices"
	"sort"
	"strconv"
	"strings"
	"time"
	"unicode/utf16"
)

// Session statuses reported by LiveSessions.
const (
	SessionLive    = "live"
	SessionDead    = "dead"
	SessionUnknown = "unknown"
)

// Session is one entry of <config home>/sessions/<pid>.json.
type Session struct {
	PID       int     `json:"pid"`
	SessionID *string `json:"sessionId"`
	Status    string  `json:"status"`
	// Record is the file as Claude Code wrote it, only with [LiveSessionsOptions.Records]. Its fields are Claude Code's
	// and may change or be missing. Numbers are [json.Number]. Do not pass it on unread.
	Record map[string]any `json:"record,omitzero"`
}

// LiveSessionsOptions are the options of [LiveSessions] and [LiveSessionsFor]. Give at most one.
type LiveSessionsOptions struct {
	// Records gives each session its Record.
	Records bool
}

// LiveSessionsResult is the result of LiveSessions.
type LiveSessionsResult struct {
	Sessions []Session `json:"sessions"`
}

// canonicalPidFile reports the pid of a session file name: ^[1-9][0-9]{0,9}\.json$ with ASCII
// digits, so that String(pid) equals the stem, as Claude Code requires.
func canonicalPidFile(name string) (int, bool) {
	stem, ok := strings.CutSuffix(name, ".json")
	if !ok || len(stem) == 0 || len(stem) > 10 || stem[0] == '0' {
		return 0, false
	}
	for i := 0; i < len(stem); i++ {
		if stem[i] < '0' || stem[i] > '9' {
			return 0, false
		}
	}
	pid, err := strconv.Atoi(stem)
	return pid, err == nil
}

// sessions reads the session records of a config home. What cannot be read is no record.
func (w *world) sessions(configDir string) []Session {
	out, _, _ := w.readSessions(configDir)
	return out
}

// readSessions is sessions with what could not be read: the records, and an error for the list.
func (w *world) readSessions(configDir string) (out []Session, unread []unreadRecord, err error) {
	dir := w.p.join(configDir, "sessions")
	out = []Session{}
	names, err := w.fs.ReadDir(dir)
	if isErrno(err, ENOENT, ENOTDIR) {
		return out, nil, nil
	}
	if err != nil {
		return out, nil, ioPath(err, dir)
	}
	for _, n := range names {
		pid, ok := canonicalPidFile(n)
		if !ok {
			continue
		}
		path := w.p.join(dir, n)
		d, ok := w.readJSONObject(path)
		if !ok {
			if w.unreadable(path) {
				unread = append(unread, unreadRecord{pid, path})
			}
			continue
		}
		out = append(out, Session{PID: pid, SessionID: strField(d, "sessionId"), Status: w.sessionStatus(pid, d), Record: d})
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].PID < out[j].PID })
	return out, unread, nil
}

// unreadable says whether a file is there and cannot be opened or read.
func (w *world) unreadable(path string) bool {
	fi, err := w.fs.Stat(path)
	if err != nil {
		return !isErrno(err, ENOENT, ENOTDIR)
	}
	if fi.Type != TypeFile {
		return false
	}
	f, err := w.fs.Open(path, OpenRead|OpenNonBlock, 0)
	if err != nil {
		return !isErrno(err, ENOENT, ENOTDIR)
	}
	defer f.Close()
	_, _, err = readCapped(f)
	return err != nil
}

// notInUse refuses to change the files of a config home that a session uses (B3): the one with that id, or any when
// it is nil. A record that cannot be read counts as unknown and as that session. exempt are pids that do not count.
func (w *world) notInUse(configDir string, force bool, exempt []int, id *string) error {
	sessions, unread, err := w.readSessions(configDir)
	if err != nil {
		return err
	}
	if err := blockedBy(withoutPids(sessions, exempt), force, id); err != nil || force {
		return err
	}
	for _, r := range unread {
		if !slices.Contains(exempt, r.pid) {
			return newError(CodeSessionLive, "", "%s cannot be read, so whether this session runs is unknown; remove the file if it is left over, or pass force", r.path)
		}
	}
	return nil
}

// unreadRecord is a record of a session that is there and cannot be read.
type unreadRecord struct {
	pid  int
	path string
}

// statusFor is the status of a session for somebody who wants to change its files: at least unknown when a record or
// the list of them cannot be read.
func (w *world) statusFor(configDir, id string) string {
	sessions, unread, err := w.readSessions(configDir)
	status := w.statusOf(sessions, id)
	if (err != nil || unread != nil) && status != SessionLive {
		return SessionUnknown
	}
	return status
}

// sessionStatus decides a record's status (B3): a differing pidDomain is unknown; else a missing
// process is dead; else the start marker (procStartFt if the record has one, else procStart)
// decides live or dead; a record with no marker whose pid exists is unknown.
func (w *world) sessionStatus(pid int, d map[string]any) string {
	caller := ""
	if w.in.Processes != nil {
		caller = w.in.Processes.PidDomain()
	}
	if dom, present := d["pidDomain"]; present && dom != nil {
		if s, ok := dom.(string); !ok || s != caller {
			return SessionUnknown
		}
	}
	if w.in.Processes == nil {
		return SessionDead
	}
	p, st := w.in.Processes.Lookup(pid)
	switch st {
	case ProcNone:
		return SessionDead
	case ProcError:
		return SessionUnknown // Claude Code treats an unreadable start marker as the same process
	}
	if ft, ok := d["procStartFt"].(string); ok && ft != "" {
		return liveIf(p.StartFt != nil && *p.StartFt == ft)
	}
	if ps, ok := d["procStart"].(string); ok {
		return liveIf(p.Start != nil && *p.Start == ps)
	}
	return SessionUnknown
}

func liveIf(b bool) string {
	if b {
		return SessionLive
	}
	return SessionDead
}

// statusOf aggregates the status of the sessions with this id: live, else unknown, else dead, else none.
func (w *world) statusOf(sessions []Session, id string) string {
	seen := map[string]bool{}
	for _, s := range sessions {
		if s.SessionID != nil && *s.SessionID == id {
			seen[s.Status] = true
		}
	}
	for _, c := range []string{SessionLive, SessionUnknown, SessionDead} {
		if seen[c] {
			return c
		}
	}
	return SessionNone
}

// blockedBy returns an error when a session of sessions blocks: it is live, or unknown and force
// is unset. When id is non-nil only that session id counts.
func blockedBy(sessions []Session, force bool, id *string) error {
	for _, s := range sessions {
		if id != nil && (s.SessionID == nil || *s.SessionID != *id) {
			continue
		}
		switch {
		case s.Status == SessionLive:
			return newError(CodeSessionLive, "", "session with pid %d is live", s.PID)
		case s.Status == SessionUnknown && !force:
			return newError(CodeSessionLive, "", "session with pid %d is unknown (another pid domain or no start marker); pass force to override", s.PID)
		}
	}
	return nil
}

// LiveSessions lists <config home>/sessions/<pid>.json (B3). Only canonical file names count. A
// session is live when the pid exists and its start marker matches, which survives pid reuse. An
// entry whose pidDomain differs from the caller's, or that has no start marker, is unknown, never
// dead. A missing pidDomain means the caller's own. B3 is best effort: Claude Code does not
// register every process.
func LiveSessions(in Inputs, name string, opts ...LiveSessionsOptions) (res *LiveSessionsResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	a, err := w.gate(name)
	if err != nil {
		return nil, err
	}
	return w.liveSessions(a.dir, opts), nil
}

// LiveSessionsFor is LiveSessions for an account from [Detect] or a resolution.
func LiveSessionsFor(in Inputs, a AccountPlace, opts ...LiveSessionsOptions) (res *LiveSessionsResult, err error) {
	defer func() { err = ioErr(err) }()
	p, err := mustPlace(a)
	if err != nil {
		return nil, err
	}
	return newWorld(in).liveSessions(p.configDir, opts), nil
}

func (w *world) liveSessions(configDir string, opts []LiveSessionsOptions) *LiveSessionsResult {
	out := w.sessions(configDir)
	if !slices.ContainsFunc(opts, func(o LiveSessionsOptions) bool { return o.Records }) {
		for i := range out {
			out[i].Record = nil
		}
	}
	return &LiveSessionsResult{Sessions: out}
}

// SessionOfPidResult is the result of SessionOfPid.
type SessionOfPidResult struct {
	SessionID *string `json:"sessionId"`
}

// SessionOfPid returns the sessionId recorded for a pid in <config home>/sessions/<pid>.json, or
// nil when there is no such record, it is not an object, or the id is not a non-empty string (B3).
// A pid below 1 gives nil. No liveness check is made.
func SessionOfPid(in Inputs, name string, pid int) (res *SessionOfPidResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	a, err := w.gate(name)
	if err != nil {
		return nil, err
	}
	return w.sessionOfPid(w.configHome(a.name), pid), nil
}

// SessionOfPidFor is SessionOfPid for an account from [Detect] or a resolution.
func SessionOfPidFor(in Inputs, a AccountPlace, pid int) (res *SessionOfPidResult, err error) {
	defer func() { err = ioErr(err) }()
	p, err := mustPlace(a)
	if err != nil {
		return nil, err
	}
	return newWorld(in).sessionOfPid(p.configDir, pid), nil
}

func (w *world) sessionOfPid(configDir string, pid int) *SessionOfPidResult {
	out := &SessionOfPidResult{}
	if pid < 1 {
		return out
	}
	d, ok := w.readJSONObject(w.p.join(configDir, "sessions", strconv.Itoa(pid)+".json"))
	if ok {
		if s, ok := d["sessionId"].(string); ok && s != "" {
			out.SessionID = &s
		}
	}
	return out
}

// ProjectSession is one entry of SessionsFor.
type ProjectSession struct {
	ID    string `json:"id"`
	Mtime string `json:"mtime"`
}

// SessionsForResult is the result of SessionsFor.
type SessionsForResult struct {
	Sessions []ProjectSession `json:"sessions"`
}

// ProjectSlug is Claude Code's project folder name for a working directory: every UTF-16 code unit
// that is not [A-Za-z0-9] becomes "-"; a result longer than 200 characters is cut to 200, then "-"
// and the base 36 text of abs(h), where h is the 32-bit signed hash h = h*31 + c over the UTF-16
// code units of the original cwd. It is pure.
func ProjectSlug(cwd string) string {
	units := utf16.Encode([]rune(cwd))
	var b strings.Builder
	for _, u := range units {
		if (u >= 'a' && u <= 'z') || (u >= 'A' && u <= 'Z') || (u >= '0' && u <= '9') {
			b.WriteByte(byte(u))
		} else {
			b.WriteByte('-')
		}
	}
	s := b.String()
	if len(s) <= 200 {
		return s
	}
	var h int32
	for _, u := range units {
		h = h*31 + int32(u)
	}
	abs := int64(h)
	if abs < 0 {
		abs = -abs
	}
	return s[:200] + "-" + strconv.FormatInt(abs, 36)
}

type projectEntry struct {
	id string
	t  time.Time
}

// leadsToDir says whether path is a directory or a link to one. Claude Code follows links to its project folders.
func (w *world) leadsToDir(path string) bool {
	fi, err := w.fs.Stat(path)
	return err == nil && fi.Type == TypeDir
}

// transcriptsIn lists the transcripts in a project folder, newest first, then id bytewise. Links are not listed. unread
// has what may hold more: the folder when it cannot be listed, and files that cannot be looked at.
func (w *world) transcriptsIn(folder string) (found []projectEntry, unread []string) {
	names, err := w.fs.ReadDir(folder)
	if err != nil {
		if !isErrno(err, ENOENT, ENOTDIR) {
			unread = append(unread, folder)
		}
		return nil, unread
	}
	for _, n := range names {
		id, ok := strings.CutSuffix(n, ".jsonl")
		if !ok || !sessionIDPattern.MatchString(id) {
			continue
		}
		path := w.p.join(folder, n)
		switch fi, err := w.fs.Lstat(path); {
		case err == nil && fi.Type == TypeFile:
			found = append(found, projectEntry{id, fi.Mtime})
		case err != nil && !isErrno(err, ENOENT):
			unread = append(unread, path)
		}
	}
	sort.SliceStable(found, func(i, j int) bool {
		if !found[i].t.Equal(found[j].t) {
			return found[i].t.After(found[j].t)
		}
		return found[i].id < found[j].id
	})
	return found, unread
}

// slugOf is the name of the project folder for a working directory, which is that of its real path.
func (w *world) slugOf(cwd string) (string, error) {
	if !w.p.isAbs(cwd) {
		return "", newError(CodeInvalidEntry, cwd, "the working directory must be an absolute path, got %q", cwd)
	}
	return ProjectSlug(w.key(cwd)), nil
}

// formatMtime is an mtime as UTC with exactly three fractional digits.
func formatMtime(t time.Time) string { return t.UTC().Format("2006-01-02T15:04:05.000Z") }

// SessionsFor lists the session transcripts of a working directory, newest first (B4): the
// <id>.jsonl regular files (not links) with a valid session id inside
// <config home>/projects/<ProjectSlug of the real path of cwd>. Links to the folder are followed, as Claude Code does.
// Without such a folder the list is empty. Mtime is UTC with milliseconds. A cwd that is not absolute is INVALID_ENTRY.
func SessionsFor(in Inputs, name, cwd string) (res *SessionsForResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	slug, err := w.slugOf(cwd)
	if err != nil {
		return nil, err
	}
	a, err := w.gate(name)
	if err != nil {
		return nil, err
	}
	return w.sessionsFor(a.dir, slug), nil
}

// SessionsForAccount is SessionsFor for an account from [Detect] or a resolution.
func SessionsForAccount(in Inputs, a AccountPlace, cwd string) (res *SessionsForResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	slug, err := w.slugOf(cwd)
	if err != nil {
		return nil, err
	}
	p, err := mustPlace(a)
	if err != nil {
		return nil, err
	}
	return w.sessionsFor(p.configDir, slug), nil
}

func (w *world) sessionsFor(configDir, slug string) *SessionsForResult {
	out := &SessionsForResult{Sessions: []ProjectSession{}}
	found, _ := w.transcriptsIn(w.p.join(configDir, "projects", slug))
	for _, e := range found {
		out.Sessions = append(out.Sessions, ProjectSession{ID: e.id, Mtime: formatMtime(e.t)})
	}
	return out
}

// AccountSession is one entry of [SessionsForAll] and [AllSessions].
type AccountSession struct {
	// Account is the name of the account, empty for a directory without one. Show ConfigDir then.
	Account string `json:"account"`
	// Home is the id of a managed home, nil for another.
	Home *string `json:"home"`
	// ConfigDir is that of the account in Accounts of [Detect].
	ConfigDir string `json:"configDir"`
	// Slug is the project folder name.
	Slug           string `json:"slug"`
	ID             string `json:"id"`
	TranscriptPath string `json:"transcriptPath"`
	// Mtime is UTC with three fractional digits.
	Mtime string `json:"mtime"`
}

// MarshalJSON writes an empty account as null.
func (s AccountSession) MarshalJSON() ([]byte, error) {
	type plain AccountSession
	return json.Marshal(struct {
		Account any `json:"account"`
		plain
	}{nullable(s.Account), plain(s)})
}

// sessionLister collects the sessions of project folders, each folder once.
type sessionLister struct {
	w      *world
	seen   dirSet
	rows   []sessionRow
	unread []string
}

type sessionRow struct {
	ms int64
	s  AccountSession
}

func (l *sessionLister) add(a searched, slug string) {
	folder := l.w.p.join(a.dir, "projects", slug)
	if !l.first(folder) {
		return
	}
	found, unread := l.w.transcriptsIn(folder)
	l.unread = append(l.unread, unread...)
	for _, e := range found {
		l.rows = append(l.rows, sessionRow{e.t.UnixMilli(), AccountSession{a.name, optStr(a.home), a.dir, slug, e.id, l.w.p.join(folder, e.id+".jsonl"), formatMtime(e.t)}})
	}
}

// first is true for a directory that has not been seen under any path. What cannot be looked at is unread.
func (l *sessionLister) first(dir string) bool {
	fi, err := l.w.fs.Stat(dir)
	if err != nil {
		if _, lerr := l.w.fs.Lstat(dir); !isErrno(lerr, ENOENT, ENOTDIR) { // it is there, or that cannot be told
			l.unread = append(l.unread, dir)
		}
		return false
	}
	id := [2]uint64{fi.Dev, fi.Ino}
	if fi.Type != TypeDir || l.seen[id] {
		return false
	}
	l.seen[id] = true
	return true
}

func (l *sessionLister) sorted() []AccountSession {
	slices.SortStableFunc(l.rows, func(a, b sessionRow) int {
		return cmp.Or(cmp.Compare(b.ms, a.ms), compareNames(a.s.Account, b.s.Account), strings.Compare(a.s.ConfigDir, b.s.ConfigDir),
			strings.Compare(a.s.Slug, b.s.Slug), strings.Compare(a.s.ID, b.s.ID))
	})
	out := make([]AccountSession, 0, len(l.rows))
	for _, r := range l.rows {
		out = append(out, r.s)
	}
	return out
}

// currentFirst are the accounts to list sessions of. A folder that several share is listed for the current one.
func currentFirst(d *Detected) []searched {
	accounts := slices.Clone(d.Accounts)
	slices.SortStableFunc(accounts, func(a, b DetectedAccount) int { return first(d.isCurrent(a), d.isCurrent(b)) })
	return searchedAt(accounts)
}

// SessionsForAll is SessionsFor for every account in Accounts of [Detect], newest first, then account (one without a
// name last), then ConfigDir, then id (bytewise). The same id in two accounts is listed twice, and a folder that accounts
// share by a link once, for the account this process runs on or else the first. When a directory that
// has to be listed to know the accounts cannot be, that is IO_ERROR. The list is never nil.
func SessionsForAll(in Inputs, cwd string) (res []AccountSession, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	slug, err := w.slugOf(cwd)
	if err != nil {
		return nil, err
	}
	d, err := w.everywhere()
	if err != nil {
		return nil, err
	}
	l := sessionLister{w: w, seen: dirSet{}}
	for _, a := range currentFirst(d) {
		l.add(a, slug)
	}
	return l.sorted(), nil
}

// foldersFirst sorts the entries of a projects directory: a folder goes by its own name before that of a link to it.
func (w *world) foldersFirst(projects string, slugs []string) []string {
	slugs = sorted(slugs)
	plain := map[string]bool{}
	for _, s := range slugs {
		plain[s] = w.isPlainDir(w.p.join(projects, s))
	}
	slices.SortStableFunc(slugs, func(a, b string) int { return first(plain[a], plain[b]) })
	return slugs
}

// AllSessionsResult is the result of [AllSessions].
type AllSessionsResult struct {
	Sessions []AccountSession `json:"sessions"`
	// Unread are the paths that may hold more sessions but cannot be read: directories, links that lead nowhere, and
	// transcripts. When it is empty, everything that can hold sessions of an account was read. Two things are not in it:
	// a transcript that is a link itself, which is never listed, and an account whose settings send its sessions to
	// another directory, which [Detect] has the warning CONFIG_DIR_REDIRECTED for.
	Unread []string `json:"unread"`
}

// AllSessions lists the sessions of every project in every account in Accounts of [Detect], in the order of
// [SessionsForAll] and then by project folder (B4). No transcript is opened, and those of subagents are not listed. A session
// that was copied to another account is listed for both. What cannot be read is in Unread and is no error, and a machine
// where Claude Code has not been used gives two empty lists.
func AllSessions(in Inputs) (res *AllSessionsResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	d := w.detectQuick()
	l := sessionLister{w: w, seen: dirSet{}}
	roots := sessionLister{w: w, seen: dirSet{}} // apart: what is projects of one account can be a project folder of another
	for _, x := range d.Warnings {
		if x.Code == WarnListingFailed || x.Code == WarnConfigDirMissing {
			l.unread = append(l.unread, x.Path)
		}
	}
	for _, a := range d.Unavailable {
		l.unread = append(l.unread, a.ConfigDir)
	}
	for _, a := range currentFirst(d) {
		projects := w.p.join(a.dir, "projects")
		if !roots.first(projects) {
			continue
		}
		slugs, err := w.fs.ReadDir(projects)
		if err != nil {
			if !isErrno(err, ENOENT, ENOTDIR) {
				l.unread = append(l.unread, projects)
			}
			continue
		}
		for _, s := range w.foldersFirst(projects, slugs) {
			l.add(a, s)
		}
	}
	unread := append(l.unread, roots.unread...)
	slices.Sort(unread)
	unread = slices.Compact(unread)
	return &AllSessionsResult{Sessions: l.sorted(), Unread: append([]string{}, unread...)}, nil
}
