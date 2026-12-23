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
	// Session.Cwd is where claude --resume has to run. It is nil when the transcript names no such directory or cannot be read.
	SessionCopy
	// Others are the accounts that have the session too, in the order in which they would have been taken.
	Others []SessionCopy `json:"others"`
	// Unread are the paths that may hold a copy but cannot be read now, sorted.
	Unread []string `json:"unread"`
}

// FindSessionOptions are the options of [FindSession].
type FindSessionOptions struct {
	// LastOn is the ConfigDir of the account that the session last ran on, when the program stored it. Empty means not known.
	// A relative path is INVALID_ENTRY, also with an account in front of the id.
	LastOn string
	// NoLogins leaves Login and OverriddenBy of the accounts nil.
	NoLogins bool
}

// FindSession says where a session is and which account goes on with it (B4). id is a session id, or <account>:<id>, where the
// account is binding: without the session there it is SESSION_NOT_FOUND. For an id alone it is the account of LastOn, then
// the one with the newest copy, and of equally new ones the account of this process and then default.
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
	} else if opts.LastOn != "" {
		a := w.stated(w.accountAt(opts.LastOn, d))
		if a.State == StateUnreadable {
			return nil, newError(CodeAccountUnavailable, a.ConfigDir, "the session last ran on %s, which cannot be read now", a.Label)
		}
		// a path over ~/.claude that is a link says nothing about an account that has a path of its own
		moved := w.canMove(opts.LastOn) && (a.Home != "" || !w.canMove(a.ConfigDir))
		if a.State == StateOK && !moved {
			a.State = "" // as in the accounts of detect
			last = index(*a)
		}
	}
	type found struct {
		SessionCopy
		at int
		ms int64
	}
	var hits []found
	unread := make([][]string, len(accounts))
	for i, a := range accounts {
		entries, closed, err := w.locateUnread(id, searchedAt([]DetectedAccount{a}), true, true)
		if err != nil {
			return nil, err
		}
		unread[i] = closed
		if len(entries) > 0 {
			hits = append(hits, found{SessionCopy{a, entries[0].loc}, i, entries[0].ms})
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
	case front != "" && !has:
		for _, i := range bound {
			if len(unread[i]) > 0 {
				return nil, notSeen(id, unread[i][0])
			}
		}
		return nil, sessionNotFound(id, front)
	case front != "" && len(hits) > 1 && taken(hits[1]):
		return nil, newError(CodeReferenceAmbiguous, "", "session %q is in several homes of %s", id, front)
	case last >= 0 && !has && len(unread[last]) > 0:
		return nil, newError(CodeAccountUnavailable, unread[last][0], "the session last ran on %s, where this cannot be read now", accounts[last].Label)
	}
	all := append(slices.Concat(unread...), w.unseen(d)...)
	slices.Sort(all)
	all = slices.Compact(all)
	if len(hits) == 0 {
		if len(all) > 0 {
			return nil, notSeen(id, all[0])
		}
		return nil, nil
	}
	w.noLogins = opts.NoLogins
	for i := range hits {
		a := &hits[i].Account
		a.Login, a.OverriddenBy = w.loginUnlessLeftOut(a.GlobalConfig), w.stillOverriddenBy(a.ConfigDir)
	}
	res = &FoundSession{SessionCopy: hits[0].SessionCopy, Others: []SessionCopy{}, Unread: append([]string{}, all...)}
	res.Session.Cwd = w.transcriptCwd(res.Session.TranscriptPath, res.Session.Slug)
	for _, h := range hits[1:] {
		res.Others = append(res.Others, h.SessionCopy)
	}
	return res, nil
}

func notSeen(id, path string) error {
	return newError(CodeIOError, path, "session %q was not found, and this cannot be read", id)
}

// unseen are the paths at which there may be an account that detect could not look into. What is gone holds nothing.
func (w *world) unseen(d *Detected) []string {
	var out []string
	for _, x := range d.Warnings {
		if x.Code == WarnListingFailed || x.Code == WarnConfigDirMissing && (!w.p.isAbs(x.Path) || w.stated(DetectedAccount{ConfigDir: x.Path}).State != StateGone) {
			out = append(out, x.Path)
		}
	}
	for _, a := range d.Unavailable {
		if a.State != StateGone {
			out = append(out, a.ConfigDir)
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
