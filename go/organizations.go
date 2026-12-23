package multiaccount

import (
	"encoding/json"
	"slices"
	"strings"
)

// Organization is an organization of a login.
type Organization struct {
	UUID string `json:"uuid"`
	// Name is what the login of an account on this machine calls it, nil when no login here knows it. Show UUID then.
	Name *string `json:"name"`
}

// String is the name, or the UUID when no login here knows the name, to ask the user with.
func (o Organization) String() string {
	if o.Name != nil {
		return *o.Name
	}
	return o.UUID
}

// Why Crosses of [Organizations] is TriUnknown, or To is not known.
const (
	// ReasonAccountUnknown: no organization is known for the account, for example because nobody is signed in.
	ReasonAccountUnknown = "account_unknown"
	// ReasonAccountLoginReplaced: something such as an API key replaces the login of the account.
	ReasonAccountLoginReplaced = "account_login_replaced"
	// ReasonSessionLoginReplaced: something replaces the login of the account that the session is in, so what was said may
	// have gone to somebody that the transcript does not name.
	ReasonSessionLoginReplaced = "session_login_replaced"
	// ReasonSessionUnknown: the transcript does not say everywhere which organization it went to.
	ReasonSessionUnknown = "session_unknown"
)

// Organizations says whether to ask before an account goes on with a conversation (B8).
type Organizations struct {
	// Ask says whether the user MUST be asked first. On another account than the one the session is in it is Crosses other
	// than TriFalse. On the same account it is only true when somebody has signed in to another organization there since.
	Ask bool `json:"ask"`
	// Crosses says whether the conversation would reach an organization that does not have it: its admins can read it then.
	Crosses Tri `json:"crosses"`
	// Reason is why Crosses is TriUnknown or To is nil, empty else. It is one of the constants above.
	Reason string `json:"reason"`
	// From are the organizations that have the conversation, those that differ from that of the account first.
	From []Organization `json:"from"`
	// To is the organization that the account sends it to, nil when nobody knows: nobody is signed in, or something may
	// replace the login.
	To *Organization `json:"to"`
	// Resume is how to go on, nil when the session is not in this account: take that of [MoveSession] then. Use it only
	// after the question of Ask, since --allow-account-switch in it takes away the check of Claude Code.
	Resume *Resume `json:"resume"`
}

// MarshalJSON writes an empty reason as null.
func (o Organizations) MarshalJSON() ([]byte, error) {
	type plain Organizations
	return json.Marshal(struct {
		plain
		Reason any `json:"reason"`
	}{plain(o), nullable(o.Reason)})
}

// OrganizationsOf says whether to ask the user before an account goes on with the conversation of a session, from
// [FindSession] or [LocateSession], and how it is resumed. The account can be any reference. The transcript is read, whatever the
// entry says: one that cannot be read is IO_ERROR.
func OrganizationsOf(in Inputs, session SessionLocation, name string) (res *Organizations, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	a, err := w.gate(name)
	if err != nil {
		return nil, err
	}
	return w.organizations(session, w.globalConfigPath(a.name), w.configHome(a.name))
}

// OrganizationsFor is OrganizationsOf for an account from [FindSession] or [Detect], also one without a name, or a resolution.
func OrganizationsFor(in Inputs, session SessionLocation, a AccountPlace) (res *Organizations, err error) {
	defer func() { err = ioErr(err) }()
	p, err := mustPlace(a)
	if err != nil {
		return nil, err
	}
	return newWorld(in).organizations(session, p.globalConfig, p.configDir)
}

func (w *world) organizations(session SessionLocation, globalConfig, configDir string) (*Organizations, error) {
	for _, p := range []string{session.TranscriptPath, session.ConfigDir} {
		if err := w.checkAbs(p); err != nil {
			return nil, err
		}
	}
	t, err := w.scanTranscript(session.TranscriptPath, session.Slug)
	if err != nil {
		return nil, err
	}
	o := w.crossing(t, session.ConfigDir, globalConfig, configDir)
	// on an account whose sessions are elsewhere, claude --resume does not find it
	if w.oneDir(session.ConfigDir, configDir) && w.redirectWarnings(configDir) == nil {
		differ := loginsDiffer(t.owner, w.identityAt(globalConfig))
		// where nobody is asked although something is not known, the refusal of Claude Code is the question
		r := resumeArgs(w.sessionOf(session), t.cwd, differ != TriFalse && (o.Ask || o.Reason == ""))
		o.Resume = &r
	}
	return o, nil
}

// sessionOf is the id of a session by its transcript.
func (w *world) sessionOf(s SessionLocation) string {
	_, name := w.p.splitLast(s.TranscriptPath)
	return strings.TrimSuffix(name, ".jsonl")
}

// oneDir says whether two paths are one config directory.
func (w *world) oneDir(a, b string) bool { return w.key(a) == w.key(b) || w.sameDir(a, b) }

// leadsTo says whether the settings of an account send its sessions to dir.
func (w *world) leadsTo(configDir, dir string) bool {
	away := w.redirectWarnings(configDir)
	return away != nil && w.p.isAbs(away[0].Target) && w.oneDir(away[0].Target, dir)
}

// mayBeElsewhere says whether what an account sends may go to another organization than that of its login: something replaces
// the login, or its settings send the sessions elsewhere, and then the credentials are taken from there.
func (w *world) mayBeElsewhere(configDir string) bool {
	return w.loginMayBeReplaced(configDir) || w.redirectWarnings(configDir) != nil
}

// crossing compares the organizations that a conversation in sessionDir has been sent to with that of the account in configDir
// (B8). It leaves Resume out.
func (w *world) crossing(content *transcript, sessionDir, globalConfig, configDir string) *Organizations {
	var seen []string
	for _, o := range append([]string{ownerOrg(content.owner)}, content.orgsSeen...) {
		if loginIDRe.MatchString(o) && !slices.Contains(seen, o) {
			seen = append(seen, o)
		}
	}
	to := ""
	if ident := w.identityAt(globalConfig); ident != nil && loginIDRe.MatchString(deref(ident.OrganizationUUID)) {
		to = *ident.OrganizationUUID
	}
	same := w.oneDir(sessionDir, configDir) || w.leadsTo(configDir, sessionDir)
	replaced := w.mayBeElsewhere(configDir)
	differs := func(o string) bool { return to != "" && o != to }

	o := &Organizations{From: []Organization{}}
	switch {
	case to == "":
		o.Reason = ReasonAccountUnknown
	case replaced:
		o.Reason = ReasonAccountLoginReplaced
	case slices.ContainsFunc(seen, differs):
	case !same && w.mayBeElsewhere(sessionDir):
		o.Reason = ReasonSessionLoginReplaced
	case len(seen) == 0 || content.orgUnknown:
		o.Reason = ReasonSessionUnknown
	}
	switch {
	case slices.ContainsFunc(seen, differs):
		o.Crosses = TriTrue
	case o.Reason != "":
		o.Crosses = TriUnknown
	}
	o.Ask = o.Crosses != TriFalse
	if same {
		o.Ask = to != "" && len(seen) > 0 && !slices.Contains(seen, to)
	}
	slices.SortStableFunc(seen, func(a, b string) int { return first(differs(a), differs(b)) })
	for _, s := range seen {
		o.From = append(o.From, *w.organization(s, globalConfig))
	}
	if !replaced {
		o.To = w.organization(to, globalConfig)
	}
	return o
}

func ownerOrg(o *SessionOwner) string {
	if o == nil {
		return ""
	}
	return deref(o.OrganizationUUID)
}

// organization gives an organization the name that a login on this machine has for it, that in the given global config first.
func (w *world) organization(uuid, globalConfig string) *Organization {
	if uuid == "" {
		return nil
	}
	d := w.detectQuick()
	configs := []string{globalConfig}
	for _, a := range []*DetectedAccount{d.Current, d.Default} { // these can have another one than their entry in Accounts
		if a != nil {
			configs = append(configs, a.GlobalConfig)
		}
	}
	for _, a := range d.Accounts {
		configs = append(configs, a.GlobalConfig)
	}
	for _, gc := range configs {
		if i := w.identityAt(gc); i != nil && deref(i.OrganizationUUID) == uuid && trimJS(deref(i.OrganizationName)) != "" {
			return &Organization{UUID: uuid, Name: i.OrganizationName}
		}
	}
	return &Organization{UUID: uuid}
}
