package multiaccount

import (
	"slices"
)

// Organization is one side of [Organizations].
type Organization struct {
	UUID string `json:"uuid"`
	// Name is what the login of an account on this machine calls it, nil when no login here knows it. Show UUID then.
	Name *string `json:"name"`
}

// Organizations says whether a conversation would reach another organization (B8).
type Organizations struct {
	// Crosses is true, false or unknown. Unless it is TriFalse, ask the user before the account goes on with the
	// conversation, or reads it: the admins of that organization can read it then.
	Crosses Tri `json:"crosses"`
	// From is an organization that has the conversation, nil when the transcript names none. When Crosses is TriTrue it is one
	// that differs from the one of the account.
	From *Organization `json:"from"`
	// To is the organization that the account sends it to, nil when nobody knows: nobody is signed in, or something may
	// replace the login.
	To *Organization `json:"to"`
}

// OrganizationsOf says whether the conversation of a session, from [FindSession] or [LocateSession], would reach another
// organization when an account goes on with it. The account can be any reference. It is what CrossesOrg of [PlanMove] says, and
// has the names to ask with. The transcript is read, whatever the entry says: one that cannot be read is IO_ERROR.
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
	if err := w.checkAbs(session.TranscriptPath); err != nil {
		return nil, err
	}
	_, owner, seen, _, _, err := w.scanTranscript(session.TranscriptPath, session.Slug)
	if err != nil {
		return nil, err
	}
	var target *string
	if ident := w.identityAt(globalConfig); ident != nil {
		target = ident.OrganizationUUID
	}
	crosses, from, to := w.crossing(owner, seen, target, configDir)
	return &Organizations{Crosses: crosses, From: w.organization(from, globalConfig), To: w.organization(to, globalConfig)}, nil
}

// crossing compares the organizations that a conversation has been sent to with that of the account in configDir (B8). from
// and to are empty when they are not known.
func (w *world) crossing(owner *SessionOwner, seen []string, target *string, configDir string) (crosses Tri, from, to string) {
	if owner != nil { // its organization is in seen too, unless it has none
		seen = append([]string{deref(owner.OrganizationUUID)}, seen...)
	}
	known := slices.DeleteFunc(slices.Clone(seen), func(o string) bool { return !loginIDRe.MatchString(o) })
	if t := deref(target); loginIDRe.MatchString(t) {
		to = t
	}
	if len(known) > 0 {
		from = known[0]
	}
	crosses = TriUnknown
	if to != "" && from != "" {
		if i := slices.IndexFunc(known, func(o string) bool { return o != to }); i >= 0 {
			crosses, from = TriTrue, known[i]
		} else if len(known) == len(seen) {
			crosses = TriFalse
		}
	}
	// the content goes to the organization of whatever replaces the login, which nobody knows;
	// settings that send the sessions elsewhere take the credentials from there
	if w.loginMayBeReplaced(configDir) || len(w.redirectWarnings(configDir)) > 0 {
		to = ""
		if crosses == TriFalse {
			crosses = TriUnknown
		}
	}
	return crosses, from, to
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
