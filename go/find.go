package multiaccount

import (
	"cmp"
	"slices"
	"strings"
)

// SessionCopy is a session in one account.
type SessionCopy struct {
	// Account is the account as [Detect] describes it. Its LaunchEnv starts Claude Code there.
	Account DetectedAccount `json:"account"`
	// Session is the newest transcript there. Owner and OrgsSeen are nil, which means that they were not read. In Others so is Cwd.
	Session SessionLocation `json:"session"`
}

// FoundSession is the result of [FindSession]: the copy to go on with, and the rest.
type FoundSession struct {
	// ID is the session id, without an account in front.
	ID string `json:"id"`
	// Session.Cwd is where claude --resume has to run. It is nil when the transcript names no such directory or cannot be read.
	SessionCopy
	// Status says whether the session runs, here or in any account of Others: live, else unknown, also when the records of one
	// of them cannot be read, else dead, else none. Ask the user before you resume one that is live or unknown.
	Status string `json:"status"`
	// Others are the accounts that have the session too, in the order in which they would have been taken.
	Others []SessionCopy `json:"others"`
	// Unread are the paths that may hold a copy but were not looked into, sorted, each once.
	Unread []UnreadPath `json:"unread"`
}

// UnreadPath is a path in Unread of [FoundSession].
type UnreadPath struct {
	Path string `json:"path"`
	// Code says why: ACCOUNT_UNAVAILABLE, CONFIG_DIR_MISSING, LISTING_FAILED or IO_ERROR for what cannot be read now, and
	// CONFIG_DIR_REDIRECTED for the settings of an account that keeps its sessions elsewhere.
	Code string `json:"code"`
}

// unreadCodes are in the order in which one goes before another for the same path.
var unreadCodes = []string{CodeAccountUnavailable, WarnConfigDirMissing, WarnListingFailed, CodeIOError, CodeConfigDirRedirected}

// FindSessionOptions are the options of [FindSession].
type FindSessionOptions struct {
	// LastOn is the ConfigDir of the account that the session last ran on, when the program stored it. Empty means not known.
	// A relative path is INVALID_ENTRY, also with an account in front of the id.
	LastOn string
	// On is a reference to the account that it has to be on, as in front of the id. With one in front too it is INVALID_ENTRY.
	On string
	// OnAccount is the same for an account from [Detect] or [AccountAt], or a resolution. Give one of the two. A nil pointer in it is
	// ACCOUNT_NOT_FOUND.
	OnAccount AccountPlace
	// NoLogins leaves Login and OverriddenBy of the accounts nil.
	NoLogins bool
}

// FindSession says where a session is and which account goes on with it (B4). id is a session id, or <account>:<id>, where the
// account is binding: without the session there it is SESSION_NOT_FOUND. For an id alone it is the account of LastOn, then
// the one with the newest copy, and of equally new ones the account of this process and then default.
//
// An account whose settings send its sessions elsewhere is never the answer, since claude --resume does not look there. For the
// account in front, or that of LastOn, it is CONFIG_DIR_REDIRECTED, and so it is when the session is not found and nothing else was left out.
// The sessions are in Target of the error: call FindSession again with that as LastOn, and then start the account with the
// settings in the Cwd that it gives, not the account that it gives.
//
// It is nil when no account that [Detect] lists has the session. When LastOn cannot be read it is ACCOUNT_UNAVAILABLE, since the copies that can be
// may be older. A LastOn that is gone, or that does not have the session any more, is passed over. When the session is not
// found and something could not be read, it is IO_ERROR.
//
// Only the transcript of the answer is opened, and read until the first line that names its directory.
func FindSession(in Inputs, id string, opts FindSessionOptions) (res *FoundSession, err error) {
	defer func() { err = ioErr(err) }()
	front := ""
	if strings.Contains(id, ":") {
		r, err := ParseSessionRef(id)
		if err != nil {
			return nil, err
		}
		front, id = r.Account, r.SessionID
	} else if !sessionIDPattern.MatchString(id) {
		return nil, newError(CodeInvalidSessionID, "", "invalid session id %q", id)
	}
	w := newWorld(in)
	if on := opts.On; on != "" || opts.OnAccount != nil {
		if front != "" || on != "" && opts.OnAccount != nil {
			return nil, newError(CodeInvalidEntry, "", "the account of session %q is given twice", id)
		}
		front = on
	}
	if opts.LastOn != "" {
		if err := w.checkAbs(opts.LastOn); err != nil {
			return nil, err
		}
	}
	w.noLogins = true
	d := w.detectQuick()
	accounts := slices.Clone(d.Accounts)
	index := func(a DetectedAccount) int { // that of its entry, which is made when there is none
		i := slices.IndexFunc(accounts, func(b DetectedAccount) bool { return a.Key == b.Key || w.sameDir(a.ConfigDir, b.ConfigDir) })
		if i < 0 {
			i, accounts = len(accounts), append(accounts, a)
		}
		return i
	}
	var bound []int
	last := -1
	if front != "" {
		chosen, err := w.chosen([]string{front})
		if err != nil {
			return nil, err
		}
		for _, a := range chosen {
			bound = append(bound, index(w.detected(a)))
		}
		slices.Sort(bound)
	} else if opts.OnAccount != nil {
		p, err := mustPlace(opts.OnAccount)
		if err != nil {
			return nil, err
		}
		if err := w.checkAbs(p.configDir); err != nil {
			return nil, err
		}
		a := w.stated(w.accountAt(p.configDir, d))
		front = a.Label
		switch a.State {
		case StateUnreadable:
			return nil, newError(CodeAccountUnavailable, a.ConfigDir, "%s cannot be read now: %s", a.Label, a.ConfigDir)
		case StateGone:
			return nil, sessionNotFound(id, front)
		}
		a.State = "" // as in the accounts of detect
		bound = []int{index(*a)}
	} else if opts.LastOn != "" {
		a := w.stated(w.accountAt(opts.LastOn, d))
		if a.State == StateUnreadable {
			return nil, newError(CodeAccountUnavailable, a.ConfigDir, "the session last ran on %s, which cannot be read now: %s", a.Label, a.ConfigDir)
		}
		// a path over ~/.claude that is a link says nothing about an account that has a path of its own
		moved := w.canMove(opts.LastOn) && (a.Home != "" || !w.canMove(a.ConfigDir))
		if a.State == StateOK && !moved {
			a.State = "" // as in the accounts of detect
			if err := w.staysHere(*a); err != nil {
				return nil, err
			}
			last = index(*a)
		}
	}
	type found struct {
		SessionCopy
		at            int
		ms            int64
		recordsUnread bool
	}
	// lookedIn says whether a directory, as settings name it, is that of an account that is searched
	lookedIn := func(dir string) bool {
		return w.p.isAbs(dir) && slices.ContainsFunc(accounts, func(a DetectedAccount) bool {
			return w.redirectWarnings(a.ConfigDir) == nil && w.oneDir(dir, a.ConfigDir)
		})
	}
	var hits []found
	unread := make([][]string, len(accounts))
	all := w.unseen(d)
	note := func(code string, paths ...string) {
		for _, p := range paths {
			all = append(all, UnreadPath{p, code})
		}
	}
	for i, a := range accounts {
		if away := w.redirectWarnings(a.ConfigDir); away != nil {
			if !lookedIn(away[0].Target) {
				note(CodeConfigDirRedirected, away[0].Path)
			}
			continue
		}
		entries, closed, err := w.locateUnread(id, searchedAt([]DetectedAccount{a}), true, true)
		if err != nil {
			return nil, err
		}
		unread[i] = closed
		note(CodeIOError, closed...)
		if len(entries) > 0 {
			hits = append(hits, found{SessionCopy{a, entries[0].loc}, i, entries[0].ms, entries[0].recordsUnread})
		}
	}
	taken := func(h found) bool { return h.at == last || slices.Contains(bound, h.at) }
	isDefault := func(h found) bool { return d.Default != nil && d.Default.Key == h.Account.Key }
	slices.SortStableFunc(hits, func(x, y found) int {
		return cmp.Or(first(taken(x), taken(y)), cmp.Compare(y.ms, x.ms), first(d.isCurrent(x.Account), d.isCurrent(y.Account)),
			first(isDefault(x), isDefault(y)), compareNames(x.Account.Name, y.Account.Name), strings.Compare(x.Account.ConfigDir, y.Account.ConfigDir))
	})
	has := len(hits) > 0 && taken(hits[0])
	switch {
	case bound != nil && !has:
		for _, i := range bound {
			if err := w.staysHere(accounts[i]); err != nil {
				return nil, err
			}
		}
		for _, i := range bound {
			if len(unread[i]) > 0 {
				return nil, notSeen(id, unread[i][0])
			}
		}
		return nil, sessionNotFound(id, front)
	case bound != nil && len(hits) > 1 && taken(hits[1]):
		return nil, newError(CodeReferenceAmbiguous, "", "session %q is in several homes of %s", id, front)
	case last >= 0 && !has && len(unread[last]) > 0:
		return nil, newError(CodeAccountUnavailable, unread[last][0], "the session last ran on %s, where this cannot be read now: %s", accounts[last].Label, unread[last][0])
	}
	slices.SortFunc(all, func(x, y UnreadPath) int {
		return cmp.Or(strings.Compare(x.Path, y.Path), cmp.Compare(slices.Index(unreadCodes, x.Code), slices.Index(unreadCodes, y.Code)))
	})
	all = slices.CompactFunc(all, func(x, y UnreadPath) bool { return x.Path == y.Path })
	if len(hits) == 0 {
		if i := slices.IndexFunc(all, func(u UnreadPath) bool { return u.Code != CodeConfigDirRedirected }); i >= 0 {
			return nil, notSeen(id, all[i].Path)
		}
		for _, a := range accounts {
			if away := w.redirectWarnings(a.ConfigDir); len(all) > 0 && away != nil && away[0].Path == all[0].Path {
				return nil, w.staysHere(a)
			}
		}
		return nil, nil
	}
	w.noLogins = opts.NoLogins
	for i := range hits {
		a := &hits[i].Account
		a.Login, a.OverriddenBy = w.loginUnlessLeftOut(a.GlobalConfig), w.stillOverriddenBy(a.ConfigDir)
	}
	res = &FoundSession{ID: id, SessionCopy: hits[0].SessionCopy, Status: SessionNone, Others: []SessionCopy{}, Unread: append([]UnreadPath{}, all...)}
	res.Session.Cwd = w.transcriptCwd(res.Session.TranscriptPath, res.Session.Slug)
	for _, h := range hits[1:] {
		res.Others = append(res.Others, h.SessionCopy)
	}
	for _, s := range []string{SessionLive, SessionUnknown, SessionDead} {
		if slices.ContainsFunc(hits, func(h found) bool { return h.Session.Status == s || s == SessionUnknown && h.recordsUnread }) {
			res.Status = s
			break
		}
	}
	return res, nil
}

// staysHere is an error for an account whose settings send its sessions elsewhere.
func (w *world) staysHere(a DetectedAccount) error {
	if away := w.redirectWarnings(a.ConfigDir); away != nil {
		return &Error{Code: CodeConfigDirRedirected, Path: away[0].Path, Target: away[0].Target, Message: a.Label + ": " + away[0].Message}
	}
	return nil
}

func notSeen(id, path string) error {
	return newError(CodeIOError, path, "session %q was not found, and this cannot be read: %s", id, path)
}

// unseen are the paths at which there may be an account that detect could not look into. What is gone holds nothing.
func (w *world) unseen(d *Detected) []UnreadPath {
	var out []UnreadPath
	for _, x := range d.Warnings {
		if x.Code == WarnListingFailed || x.Code == WarnConfigDirMissing && (!w.p.isAbs(x.Path) || w.stated(DetectedAccount{ConfigDir: x.Path}).State != StateGone) {
			out = append(out, UnreadPath{x.Path, x.Code})
		}
	}
	for _, a := range d.Unavailable {
		if a.State != StateGone {
			out = append(out, UnreadPath{a.ConfigDir, CodeAccountUnavailable})
		}
	}
	return out
}

// canMove says whether a path leads over the entry ~/.claude while that is a link, so that it can lead to another account
// tomorrow.
func (w *world) canMove(path string) bool {
	def, err := w.lstatOrNil(w.entryOf(DefaultName))
	if err != nil || def == nil || !def.Type.IsLink() {
		return false
	}
	for p, ok := w.p.normalize(path), true; ok; p, ok = w.p.parent(p) {
		l, err := w.fs.Lstat(p)
		if err == nil && (l.Same(*def) || l.Type.IsLink() && w.arrivesAt(p, def)) {
			return true
		}
	}
	return false
}
