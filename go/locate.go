package multiaccount

import (
	"bytes"
	"slices"
	"sort"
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
	// Account is the alias group's representative.
	Account string `json:"account"`
	// Home is the id of a managed home, nil for another.
	Home *string `json:"home"`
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

// LocateSession finds a session in every account that is in use, or in the given ones, which can be new
// (B4). Accounts are given as references, and each directory is searched once. Each project folder that holds <id>.jsonl as a regular file gives one entry;
// folders and transcripts that are links are skipped. Entries are sorted newest transcript first,
// then by account, then by folder. No match is an empty list. An id that fails the grammar is
// INVALID_SESSION_ID. A transcript that cannot be read is IO_ERROR, and so, without accounts, is a home directory
// that cannot be listed. The list is never nil.
func LocateSession(in Inputs, id string, accounts ...string) (res []SessionLocation, err error) {
	defer func() { err = ioErr(err) }()
	if !sessionIDPattern.MatchString(id) {
		return nil, newError(CodeInvalidSessionID, "", "invalid session id %q", id)
	}
	w := newWorld(in)
	var search []*acct
	if accounts != nil {
		search, err = w.chosen(accounts)
	} else if err = w.unlisted(w.nameDirs()...); err == nil {
		search = w.counted()
	}
	if err != nil {
		return nil, err
	}
	located, err := w.locateAmong(id, search)
	if err != nil {
		return nil, err
	}
	out := make([]SessionLocation, 0, len(located))
	for _, l := range located {
		out = append(out, l.loc)
	}
	return out, nil
}

// located is a SessionLocation with the first derived-from sessions of its transcript (B8).
type located struct {
	loc        SessionLocation
	derived    []any
	hasDerived bool
}

// locateIn finds a session, by a valid id, in the account of that (representative) name.
func (w *world) locateIn(id, name string) ([]located, error) {
	var search []*acct
	for _, a := range append(w.primaries(), w.extras...) {
		if a.name == name {
			search = append(search, a)
		}
	}
	if search == nil { // it may be there
		if err := w.unlisted(w.nameDirs()...); err != nil {
			return nil, err
		}
	}
	return w.locateAmong(id, search)
}

func (w *world) locateAmong(id string, search []*acct) ([]located, error) {
	type row struct {
		ms int64
		l  located
	}
	var rows []row
	for _, a := range search {
		projects := w.p.join(w.configHome(a.name), "projects")
		if fi, err := w.fs.Lstat(projects); err != nil || fi.Type != TypeDir {
			continue
		}
		slugs, err := w.fs.ReadDir(projects)
		if err != nil {
			continue
		}
		type hit struct {
			slug, path string
			fi         FileInfo
		}
		var hits []hit
		for _, slug := range slugs {
			folder := w.p.join(projects, slug)
			if fi, err := w.fs.Lstat(folder); err != nil || fi.Type != TypeDir {
				continue
			}
			path := w.p.join(folder, id+".jsonl")
			if fi, err := w.fs.Lstat(path); err == nil && fi.Type == TypeFile {
				hits = append(hits, hit{slug, path, fi})
			}
		}
		if len(hits) == 0 {
			continue
		}
		seen := map[string]bool{}
		for _, s := range w.sessions(w.configHome(a.name)) {
			if s.SessionID != nil && *s.SessionID == id {
				seen[s.Status] = true
			}
		}
		status := SessionNone
		for _, c := range []string{SessionLive, SessionUnknown, SessionDead} {
			if seen[c] {
				status = c
				break
			}
		}
		for _, h := range hits {
			cwd, owner, orgs, derived, hasDerived, err := w.scanTranscript(h.path, h.slug)
			if err != nil {
				return nil, err
			}
			rows = append(rows, row{h.fi.Mtime.UnixMilli(), located{SessionLocation{
				Account: a.name, Home: optStr(a.home), Slug: h.slug, TranscriptPath: h.path, Mtime: formatMtime(h.fi.Mtime),
				Cwd: cwd, Status: status, Owner: owner, OrgsSeen: orgs,
			}, derived, hasDerived}})
		}
	}
	sort.SliceStable(rows, func(i, j int) bool {
		a, b := rows[i], rows[j]
		if a.ms != b.ms {
			return a.ms > b.ms
		}
		if a.l.loc.Account != b.l.loc.Account {
			return a.l.loc.Account < b.l.loc.Account
		}
		return a.l.loc.Slug < b.l.loc.Slug
	})
	out := make([]located, 0, len(rows))
	for _, r := range rows {
		out = append(out, r.l)
	}
	return out, nil
}
