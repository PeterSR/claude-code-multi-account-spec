package multiaccount

import (
	"bytes"
	"cmp"
	"encoding/json"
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

// scanTranscript reads a transcript once: the cwd of this project, the last owner, the organizations
// seen, and the sessions of the first derived-from line (hasDerived says whether there is one; derived
// is empty when its sessions is not a list, B8).
func (w *world) scanTranscript(path, slug string) (cwd *string, owner *SessionOwner, orgs []string, derived []any, hasDerived bool, err error) {
	data, err := w.readNoFollow(path)
	if err != nil {
		return nil, nil, nil, nil, false, err
	}
	orgs = []string{}
	for {
		i := bytes.IndexByte(data, '\n')
		if i < 0 {
			break // what is left has no trailing newline: it may be half written
		}
		line := data[:i]
		data = data[i+1:]
		if len(line) > maxTranscriptLine {
			continue
		}
		v, ok := decodeJSON(line)
		if !ok {
			continue
		}
		obj, ok := v.(map[string]any)
		if !ok {
			continue
		}
		if c, ok := obj["cwd"].(string); ok && cwd == nil && ProjectSlug(c) == slug {
			cwd = &c
		}
		kind, _ := obj["type"].(string)
		if kind == "derived-from" && !hasDerived {
			hasDerived = true
			derived, _ = obj["sessions"].([]any)
		}
		if kind != "session-owner" && kind != "credential_org" {
			continue
		}
		org := strField(obj, "organizationUuid")
		if org != nil && !slices.Contains(orgs, *org) {
			orgs = append(orgs, *org)
		}
		if kind == "session-owner" {
			owner = &SessionOwner{AccountUUID: strField(obj, "accountUuid"), OrganizationUUID: org}
		}
	}
	return cwd, owner, orgs, derived, hasDerived, nil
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
		if !slices.ContainsFunc(out, func(s searched) bool { return w.sameDir(s.dir, p.configDir) || w.key(s.dir) == w.key(p.configDir) }) {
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

// located is a SessionLocation with the first derived-from sessions of its transcript (B8).
type located struct {
	loc        SessionLocation
	ms         int64 // the mtime
	derived    []any
	hasDerived bool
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
	lost := func(path string) bool { return w.isLink(path) && !w.leadsToDir(path) && w.lostState(path) != StateGone }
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
		case isErrno(err, ENOTDIR): // a file
		case !isErrno(err, ENOENT), lost(folder):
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
		if len(slugs) == 0 || !isFolder(projects) {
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
			if !isFolder(folder) || links && seen.has(w, folder) {
				continue
			}
			seen.add(w, folder)
			path := w.p.join(folder, id+".jsonl")
			if fi, err := w.fs.Lstat(path); err == nil && fi.Type == TypeFile {
				hits = append(hits, hit{slug, path, fi})
			}
		}
		if len(hits) == 0 {
			continue
		}
		status := w.statusOf(w.sessions(a.dir), id)
		for _, h := range hits {
			l := located{ms: h.fi.Mtime.UnixMilli(), loc: SessionLocation{
				Account: a.name, Home: optStr(a.home), ConfigDir: a.dir, Slug: h.slug, TranscriptPath: h.path, Mtime: formatMtime(h.fi.Mtime), Status: status,
			}}
			if !noScan {
				l.loc.Cwd, l.loc.Owner, l.loc.OrgsSeen, l.derived, l.hasDerived, err = w.scanTranscript(h.path, h.slug)
				if err != nil {
					return nil, nil, err
				}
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
