package multiaccount

import (
	"bufio"
	"bytes"
	"cmp"
	"encoding/json"
	"io"
	"slices"
	"strings"
)

// maxTranscriptLine is the longest transcript line (in bytes) LocateSession reads.
const maxTranscriptLine = 65536

// SessionOwner is the last session-owner record of a transcript. A part is nil when the key is
// absent or not a string.
type SessionOwner struct {
	AccountUUID      *string `json:"accountUuid"`
	OrganizationUUID *string `json:"organizationUuid"`
}

// SessionLocation is one transcript of a session id, as found by LocateSession (B4).
type SessionLocation struct {
	// Account is the name of the account, empty for a directory without one. Show ConfigDir then.
	Account string `json:"account"`
	// Home is the id of a managed home, nil for another.
	Home *string `json:"home"`
	// ConfigDir is that of the account in Accounts of [Detect], or of the one that was given.
	ConfigDir string `json:"configDir"`
	// Slug is the project folder name.
	Slug           string `json:"slug"`
	TranscriptPath string `json:"transcriptPath"`
	// Mtime is UTC with three fractional digits.
	Mtime string `json:"mtime"`
	// Cwd is where claude --resume must run: the first cwd in the transcript whose project slug is Slug.
	Cwd *string `json:"cwd"`
	// Status is B3's for this session id in this account: live, else unknown, else dead, else none.
	Status string        `json:"status"`
	Owner  *SessionOwner `json:"owner"`
	// OrgsSeen lists the organizations the conversation has been sent to, first seen first.
	OrgsSeen []string `json:"orgsSeen"`
}

// MarshalJSON writes an empty account as null.
func (l SessionLocation) MarshalJSON() ([]byte, error) {
	type plain SessionLocation
	return json.Marshal(struct {
		Account any `json:"account"`
		plain
	}{nullable(l.Account), plain(l)})
}

// SessionNone is the status of a location with no session record of its id.
const SessionNone = "none"

// transcript is what one scan of a transcript gives.
type transcript struct {
	cwd      *string       // the first of this project
	owner    *SessionOwner // the last one
	orgsSeen []string
	// orgUnknown says that a line about an organization does not say which, may not be finished, or is broken. Only what
	// compares organizations asks (B8).
	orgUnknown bool
	// derived are the sessions of the first derived-from line, empty when that has no list, and hasDerived whether there is
	// such a line (B8).
	derived    []any
	hasDerived bool
}

// transcriptLines gives the lines of a transcript that can be read, until line returns false. It reads in pieces, and passes
// over a line that is too long. ended is false for a last line without a newline, which may be half written. A failure is
// IO_ERROR naming path.
func (w *world) transcriptLines(path string, line func(text []byte, ended bool) bool) error {
	f, err := w.fs.Open(path, OpenRead|OpenNoFollow|OpenNonBlock, 0)
	if err != nil {
		return ioPath(err, path)
	}
	defer f.Close()
	r := bufio.NewReaderSize(f, maxTranscriptLine+1) // the longest line with its newline
	for long := false; ; {
		text, err := r.ReadSlice('\n')
		switch {
		case err == bufio.ErrBufferFull:
			long = true
			continue
		case err != nil && err != io.EOF:
			return ioPath(err, path)
		}
		ended := err == nil
		if ended {
			text = text[:len(text)-1]
		}
		if !long && len(text) > 0 && !line(text, ended) || !ended {
			return nil
		}
		long = false
	}
}

func transcriptObject(text []byte) (obj map[string]any, isJSON bool) {
	v, isJSON := decodeJSON(text)
	obj, _ = v.(map[string]any)
	return obj, isJSON
}

// cwdOf is the first cwd in a line whose project folder is slug, nil for none.
func cwdOf(obj map[string]any, slug string) *string {
	if c, ok := obj["cwd"].(string); ok && ProjectSlug(c) == slug {
		return &c
	}
	return nil
}

// transcriptCwd is the cwd that scanTranscript gives. It reads no further than it has to. It is nil when the transcript has none, and
// when it cannot be read.
func (w *world) transcriptCwd(path, slug string) (cwd *string) {
	_ = w.transcriptLines(path, func(text []byte, ended bool) bool {
		// only an escape can write that key in another way
		if ended && (bytes.Contains(text, []byte(`"cwd"`)) || bytes.Contains(text, []byte(`\u`))) {
			obj, _ := transcriptObject(text)
			cwd = cwdOf(obj, slug)
		}
		return cwd == nil
	})
	return cwd
}

func (w *world) scanTranscript(path, slug string) (*transcript, error) {
	t := &transcript{orgsSeen: []string{}}
	err := w.transcriptLines(path, func(text []byte, ended bool) bool {
		obj, isJSON := transcriptObject(text)
		if !isJSON { // a process that was killed can leave half a line, and the next one goes on in it
			t.orgUnknown = t.orgUnknown || bytes.Contains(text, []byte("session-owner")) || bytes.Contains(text, []byte("credential_org"))
			return true
		}
		kind, _ := obj["type"].(string)
		aboutOrg := kind == "session-owner" || kind == "credential_org"
		if !ended {
			t.orgUnknown = t.orgUnknown || aboutOrg
			return true
		}
		if t.cwd == nil {
			t.cwd = cwdOf(obj, slug)
		}
		if kind == "derived-from" && !t.hasDerived {
			t.hasDerived = true
			t.derived, _ = obj["sessions"].([]any)
		}
		if !aboutOrg {
			return true
		}
		org := strField(obj, "organizationUuid")
		if org != nil && !slices.Contains(t.orgsSeen, *org) {
			t.orgsSeen = append(t.orgsSeen, *org)
		}
		t.orgUnknown = t.orgUnknown || !loginIDRe.MatchString(deref(org))
		if kind == "session-owner" {
			t.owner = &SessionOwner{AccountUUID: strField(obj, "accountUuid"), OrganizationUUID: org}
		}
		return true
	})
	if err != nil {
		return nil, err
	}
	return t, nil
}

// LocateSession finds a session in every account in Accounts of [Detect], or in the given ones, which can be new (B4).
// Accounts are given as references, and each directory is searched once. Each project folder that holds <id>.jsonl as
// a regular file gives one entry. Links to folders are followed, as Claude Code does, and a transcript that is a link is
// skipped. A folder that two accounts share gives an entry for each, since each can resume the session. Entries are sorted newest
// transcript first, then by account (one without a name last), then by ConfigDir, then by folder. No match is an empty
// list. An id that fails the grammar is INVALID_SESSION_ID. A transcript that cannot be read is IO_ERROR, and so,
// without accounts, is a directory that has to be listed to know them and cannot be. The list is never nil.
//
// [LocateSessionWith] also takes accounts from [Detect], and can leave the transcripts closed.
func LocateSession(in Inputs, id string, accounts ...string) ([]SessionLocation, error) {
	return LocateSessionWith(in, id, LocateOptions{References: accounts})
}

// LocateOptions are the options of [LocateSessionWith].
type LocateOptions struct {
	// References and Accounts say where to look, both together when both are given. When both are nil it is every
	// account. Accounts are those of [Detect], [SelectAccounts] and [AccountAt], or a [*Resolution], and are not
	// looked up again.
	References []string
	Accounts   []AccountPlace
	// NoScan opens no transcript. Cwd, Owner and OrgsSeen are nil then, which means that they are not known.
	NoScan bool
}

// LocateSessionWith is [LocateSession] with options.
func LocateSessionWith(in Inputs, id string, opts LocateOptions) (res []SessionLocation, err error) {
	defer func() { err = ioErr(err) }()
	if !sessionIDPattern.MatchString(id) {
		return nil, newError(CodeInvalidSessionID, "", "invalid session id %q", id)
	}
	w := newWorld(in)
	var search []searched
	if opts.References == nil && opts.Accounts == nil {
		var d *Detected
		if d, err = w.everywhere(); err == nil {
			search = searchedAt(d.Accounts)
		}
	} else {
		search, err = w.searchedIn(opts)
	}
	if err != nil {
		return nil, err
	}
	located, err := w.locateAmong(id, search, opts.NoScan, true)
	if err != nil {
		return nil, err
	}
	out := make([]SessionLocation, 0, len(located))
	for _, l := range located {
		out = append(out, l.loc)
	}
	return out, nil
}

// searched is a directory to look for sessions in.
type searched struct{ name, home, dir string }

func searchedAt(accounts []DetectedAccount) []searched {
	var out []searched
	for _, a := range accounts {
		out = append(out, searched{a.Name, a.Home, a.ConfigDir})
	}
	return out
}

// everywhere is what detect gives, without logins. It is an error when the accounts cannot all be known.
func (w *world) everywhere() (*Detected, error) {
	if err := w.listError(w.accountDirs()...); err != nil {
		return nil, err
	}
	return w.detectQuick(), nil
}

func (w *world) searchedIn(opts LocateOptions) ([]searched, error) {
	chosen, err := w.chosen(opts.References)
	if err != nil {
		return nil, err
	}
	w.noLogins = true
	var named []DetectedAccount
	for _, a := range chosen {
		named = append(named, w.detected(a))
	}
	out := searchedAt(named)
	for _, a := range opts.Accounts {
		p, err := mustPlace(a)
		if err != nil {
			return nil, err
		}
		if !slices.ContainsFunc(out, func(s searched) bool { return w.oneDir(s.dir, p.configDir) }) {
			out = append(out, searched{deref(p.name), p.home, p.configDir})
		}
	}
	return out, nil
}

// compareNames sorts names bytewise, and no name last.
func compareNames(a, b string) int {
	if (a == "") != (b == "") {
		return strings.Compare(b, a)
	}
	return strings.Compare(a, b)
}

// located is a SessionLocation with the rest of what its transcript says.
type located struct {
	loc SessionLocation
	ms  int64 // the mtime
	// recordsUnread says that not every session record of the account could be read, so that Status may be too low.
	recordsUnread bool
	transcript
}

// locateIn finds a session, by a valid id, in the account of that (representative) name. It finds nothing behind a
// link: this is for what moves sessions and follows their moves (B4 step 4).
func (w *world) locateIn(id, name string) ([]located, error) {
	var search []searched
	for _, a := range append(w.primaries(), w.extras...) {
		if a.name == name {
			search = append(search, searched{a.name, a.home, w.configHome(a.name)})
		}
	}
	if search == nil { // it may be there
		if err := w.unlisted(w.nameDirs()...); err != nil {
			return nil, err
		}
	}
	return w.locateAmong(id, search, false, false)
}

// isPlainDir says whether path itself is a directory and no link to one.
func (w *world) isPlainDir(path string) bool {
	fi, err := w.fs.Lstat(path)
	return err == nil && fi.Type == TypeDir
}

// foldersWith are the entries of a projects directory in which the transcript of a session can be seen, and those in which
// it may be but that cannot be told. It takes one look for each folder, since there can be thousands.
func (w *world) foldersWith(projects, id string) (slugs, unread []string) {
	// a link that may lead to something, while a file or a link to one holds nothing
	lost := func(path string) bool {
		return w.isLink(path) && w.stated(DetectedAccount{ConfigDir: path}).State == StateUnreadable
	}
	names, err := w.fs.ReadDir(projects)
	if err != nil {
		if !isErrno(err, ENOENT, ENOTDIR) || lost(projects) {
			unread = []string{projects}
		}
		return nil, unread
	}
	for _, slug := range names {
		folder := w.p.join(projects, slug)
		switch _, err := w.fs.Lstat(w.p.join(folder, id+".jsonl")); {
		case err == nil:
			slugs = append(slugs, slug)
		case !isErrno(err, ENOENT, ENOTDIR), lost(folder):
			unread = append(unread, folder)
		}
	}
	return slugs, unread
}

// locateAmong finds a session in directories. With links it goes through a projects and project folders that are links,
// and gives a folder that an account has under several names once, as AllSessions does.
func (w *world) locateAmong(id string, search []searched, noScan, links bool) ([]located, error) {
	out, _, err := w.locateUnread(id, search, noScan, links)
	return out, err
}

// locateUnread is locateAmong with the paths that may hold the session too but cannot be looked at.
func (w *world) locateUnread(id string, search []searched, noScan, links bool) (out []located, unread []string, err error) {
	isFolder := w.isPlainDir
	if links {
		isFolder = w.leadsToDir
	}
	for _, a := range search {
		projects := w.p.join(a.dir, "projects")
		slugs, closed := w.foldersWith(projects, id)
		unread = append(unread, closed...)
		if len(slugs) == 0 {
			continue
		}
		if !isFolder(projects) {
			if links { // it was there a moment ago
				unread = append(unread, projects)
			}
			continue
		}
		type hit struct {
			slug, path string
			fi         FileInfo
		}
		var hits []hit
		seen := dirSet{}
		if links {
			slugs = w.foldersFirst(projects, slugs)
		}
		for _, slug := range slugs {
			folder := w.p.join(projects, slug)
			if !isFolder(folder) {
				if links {
					unread = append(unread, folder)
				}
				continue
			}
			if links && seen.has(w, folder) {
				continue
			}
			seen.add(w, folder)
			path := w.p.join(folder, id+".jsonl")
			if fi, err := w.fs.Lstat(path); err != nil { // it was there a moment ago
				unread = append(unread, folder)
			} else if fi.Type == TypeFile {
				hits = append(hits, hit{slug, path, fi})
			}
		}
		if len(hits) == 0 {
			continue
		}
		records, closedRecords, listErr := w.readSessions(a.dir)
		status := w.statusOf(records, id)
		for _, h := range hits {
			l := located{ms: h.fi.Mtime.UnixMilli(), recordsUnread: listErr != nil || closedRecords != nil, loc: SessionLocation{
				Account: a.name, Home: optStr(a.home), ConfigDir: a.dir, Slug: h.slug, TranscriptPath: h.path, Mtime: formatMtime(h.fi.Mtime), Status: status,
			}}
			if !noScan {
				t, err := w.scanTranscript(h.path, h.slug)
				if err != nil {
					return nil, nil, err
				}
				l.transcript = *t
				l.loc.Cwd, l.loc.Owner, l.loc.OrgsSeen = t.cwd, t.owner, t.orgsSeen
			}
			out = append(out, l)
		}
	}
	slices.SortStableFunc(out, func(x, y located) int {
		a, b := x.loc, y.loc
		return cmp.Or(cmp.Compare(y.ms, x.ms), compareNames(a.Account, b.Account), strings.Compare(a.ConfigDir, b.ConfigDir), strings.Compare(a.Slug, b.Slug))
	})
	return out, unread, nil
}
