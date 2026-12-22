package multiaccount

import "regexp"

// Login says who is signed in, by Claude Code's own ids (B2). Both are needed: one account can belong
// to several organizations, each with its own plan and limits. Two logins are the same when they are ==.
// An account name is only a local alias for where a login is kept.
type Login struct {
	AccountUUID      string `json:"accountUuid"`
	OrganizationUUID string `json:"organizationUuid"`
}

var loginIDRe = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9-]{0,63}$`)

func (l Login) valid() bool {
	return loginIDRe.MatchString(l.AccountUUID) && loginIDRe.MatchString(l.OrganizationUUID)
}

// key names the files kept per login. The ids cannot contain a dot.
func (l Login) key() string { return l.AccountUUID + "." + l.OrganizationUUID }

// loginOf is the login of two ids as read, nil when either is missing or not usable.
func loginOf(account, organization *string) *Login {
	if account == nil || organization == nil {
		return nil
	}
	if l := (Login{*account, *organization}); l.valid() {
		return &l
	}
	return nil
}

// configLogin is the login in a parsed global config.
func configLogin(d map[string]any) *Login {
	o, _ := d["oauthAccount"].(map[string]any)
	return loginOf(strField(o, "accountUuid"), strField(o, "organizationUuid"))
}

func (w *world) loginAt(gc string) *Login {
	d, _ := w.readJSONObject(gc)
	return configLogin(d)
}

// LoginOf gives the login of an account, nil when nobody is signed in or it uses an API key (B2).
func LoginOf(in Inputs, name string) (login *Login, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	gc, err := w.globalConfigOf(name)
	if err != nil {
		return nil, err
	}
	return w.loginAt(gc), nil
}

// LoginFor is LoginOf for an account from [Detect] or a resolution (see [IdentityFor]).
func LoginFor(in Inputs, a AccountPlace) (login *Login, err error) {
	defer func() { err = ioErr(err) }()
	p, ok := placeOf(a)
	if !ok {
		return nil, nil
	}
	return newWorld(in).loginAt(p.globalConfig), nil
}
