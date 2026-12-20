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

func (w *world) scanTranscript(path, slug string) (cwd *string, owner *SessionOwner, orgs []string, err error) {
	data, err := w.readNoFollow(path)
	if err != nil {
		return nil, nil, nil, err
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
	return cwd, owner, orgs, nil
}

// LocateSession finds a session in every ok account, one per alias group (named after its
// representative) (B4). Each project folder that holds <id>.jsonl as a regular file gives one entry;
// folders and transcripts that are links are skipped. Entries are sorted newest transcript first,
// then by account, then by folder. No match is an empty list. An id that fails the grammar is
// INVALID_SESSION_ID, a transcript that cannot be read is IO_ERROR. The list is never nil.
func LocateSession(in Inputs, id string) (res []SessionLocation, err error) {
	defer func() { err = ioErr(err) }()
	if !sessionIDPattern.MatchString(id) {
		return nil, newError(CodeInvalidSessionID, "", "invalid session id %q", id)
	}
	w := newWorld(in)
	type row struct {
		ms  int64
		loc SessionLocation
	}
	var rows []row
	for _, a := range w.primaries() {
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
		for _, s := range w.sessions(a.name) {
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
			cwd, owner, orgs, err := w.scanTranscript(h.path, h.slug)
			if err != nil {
				return nil, err
			}
			rows = append(rows, row{h.fi.Mtime.UnixMilli(), SessionLocation{
				Account: a.name, Slug: h.slug, TranscriptPath: h.path, Mtime: formatMtime(h.fi.Mtime),
				Cwd: cwd, Status: status, Owner: owner, OrgsSeen: orgs,
			}})
		}
	}
	sort.SliceStable(rows, func(i, j int) bool {
		a, b := rows[i], rows[j]
		if a.ms != b.ms {
			return a.ms > b.ms
		}
		if a.loc.Account != b.loc.Account {
			return a.loc.Account < b.loc.Account
		}
		return a.loc.Slug < b.loc.Slug
	})
	out := make([]SessionLocation, 0, len(rows))
	for _, r := range rows {
		out = append(out, r.loc)
	}
	return out, nil
}
