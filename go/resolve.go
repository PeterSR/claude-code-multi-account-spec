package multiaccount

import (
	"errors"
	"slices"
)

// Sources of a resolution.
const (
	SourceEnv        = "env"
	SourceConfigDir  = "config-dir"
	SourceMarkerFile = "marker-file"
	SourceClaim      = "claim"
	SourceDefault    = "default"
)

// Names the spec defines.
const (
	EnvConfigDir    = "CLAUDE_CONFIG_DIR"
	EnvMultiAccount = "CLAUDE_CODE_MULTI_ACCOUNT"
	EnvSource       = "CLAUDE_CODE_MULTI_ACCOUNT_SOURCE"
	// EnvSecureStorageConfigDir is a variable of Claude Code that takes the login from another directory (A1). Every
	// change to start an account unsets it.
	EnvSecureStorageConfigDir = "CLAUDE_SECURESTORAGE_CONFIG_DIR"
	MarkerFileName            = ".claude-code-multi-account"
	SpecFileName              = ".claude-code-multi-account.json"
	StateFileName             = ".claude-code-multi-account-state.json"
	sourceHookValue           = "hook"
)

// Resolution is the result of Resolve (A4 Result). Nullable fields are pointers.
type Resolution struct {
	Account *string `json:"account"`
	// Home is the id of a managed home, nil for another.
	Home           *string   `json:"home"`
	Pool           *string   `json:"pool"`
	ConfigDir      *string   `json:"configDir"`
	Canonical      bool      `json:"canonical"`
	Reason         *string   `json:"reason"`
	Source         string    `json:"source"`
	MatchedPath    *string   `json:"matchedPath"`
	Exists         bool      `json:"exists"`
	AliasOf        *string   `json:"aliasOf"`
	Candidates     []string  `json:"candidates"`
	Applied        bool      `json:"applied"`
	GlobalConfig   *string   `json:"globalConfig"`
	LaunchEnv      *EnvDelta `json:"launchEnv"`
	OverriddenBy   []string  `json:"overriddenBy"`
	IgnoredMarkers []string  `json:"ignoredMarkers"`
	Warnings       []Warning `json:"warnings"`
}

// Resolve decides which account applies (A4): the environment first, then the directory walk
// from cwd (marker files and claims), then default.
//
// It is the detailed answer. To start Claude Code, use [LaunchEnv].
func Resolve(in Inputs, opts ResolveOptions) (res *Resolution, err error) {
	defer func() { err = ioErr(err) }()
	return newWorld(in).resolve(opts)
}

// resolve leaves w with the environment after step 0.
func (w *world) resolve(opts ResolveOptions) (*Resolution, error) {
	r, err := w.decide(opts)
	if r != nil {
		sortWarnings(r.Warnings)
	}
	return r, err
}

func (w *world) decide(opts ResolveOptions) (*Resolution, error) {
	var warnings []Warning
	env := map[string]string{}
	for k, v := range w.in.Env {
		env[k] = v
	}
	for _, k := range []string{EnvConfigDir, EnvMultiAccount, EnvSource} {
		if v, ok := env[k]; ok && v == "" {
			delete(env, k)
			warnings = append(warnings, warn(WarnEmptyEnv, ""))
		}
	}
	if opts.IgnoreHookEnv && env[EnvSource] == sourceHookValue {
		delete(env, EnvMultiAccount)
		delete(env, EnvConfigDir)
		w.hookDropped = true
	}
	w.env = env
	m, hasM := env[EnvMultiAccount]
	v, hasV := env[EnvConfigDir]
	if hasM && !ValidReference(m) {
		return nil, newError(CodeInvalidName, "", "invalid %s %q", EnvMultiAccount, m)
	}
	if hasV {
		mp := w.mapConfigDir(v)
		agree := false
		if hasM {
			var err error
			if agree, err = w.means(m, mp.account); err != nil {
				return nil, err
			}
		}
		if hasM && !agree {
			if m != DefaultName && w.p.isAbs(v) && nfc(w.p.normalize(v)) == w.configHome(m) {
				if _, err := w.gate(m); err != nil {
					return nil, err
				}
			}
			return nil, newError(CodeEnvConflict, "", "%s=%q conflicts with %s=%q", EnvMultiAccount, m, EnvConfigDir, v)
		}
		return w.resolveConfigDir(v, mp, warnings)
	}
	if hasM {
		r, err := w.resolveAccount(m, SourceEnv, "", warnings, nil, "", nil)
		if err != nil {
			return nil, err
		}
		if !w.sameAccount(*r.Account, DefaultName) {
			if env["CLAUDECODE"] == "1" {
				return nil, newError(CodeEnvConflict, "", "%s=%q was not applied: claude ignores it and %s is unset", EnvMultiAccount, m, EnvConfigDir)
			}
			r.Applied = false
			r.Warnings = append(r.Warnings, warn(WarnEnvNotApplied, ""))
		}
		return r, nil
	}
	return w.walk(opts, warnings)
}

func (w *world) resolveConfigDir(v string, mp mapping, warnings []Warning) (*Resolution, error) {
	exists := false
	var gc *string
	if w.p.isAbs(v) {
		if fi, err := w.fs.Stat(v); err == nil && fi.Type == TypeDir {
			exists = true
		}
		gc = strp(w.globalConfigForHome(v))
	}
	if !mp.canonical {
		warnings = append(warnings, warn(WarnNonCanonicalConfigDir, ""))
	}
	if mp.account == "" {
		return &Resolution{
			ConfigDir: strp(v), Reason: strp(ReasonForeign), Source: SourceConfigDir, Exists: exists,
			Candidates: []string{}, Applied: true, GlobalConfig: gc,
			OverriddenBy: w.overriddenBy(v, false), IgnoredMarkers: []string{}, Warnings: nonNil(append(warnings, w.redirectWarnings(v)...)),
		}, nil
	}
	r, err := w.resolveAccount(mp.account, SourceConfigDir, "", nil, nil, "", nil)
	if err != nil {
		return nil, err
	}
	r.ConfigDir, r.Canonical, r.Reason, r.Exists, r.GlobalConfig = strp(v), mp.canonical, optStr(mp.reason), exists, gc
	r.Warnings = nonNil(append(warnings, r.Warnings...))
	r.OverriddenBy = w.overriddenBy(v, false)
	if gc != nil && w.key(w.configAfter(*r.LaunchEnv)) != w.key(*gc) {
		kept := w.keptDelta(mp.account, v)
		r.LaunchEnv = &kept
	}
	if a := w.account(mp.account); gc != nil {
		r.Warnings = append(r.Warnings, w.loginWarnings(a, *gc)...)
	}
	return r, nil
}

// means reports whether a reference leads to the account of that name, "" for none. The error is that the
// reference cannot be followed because something cannot be listed.
func (w *world) means(ref, name string) (bool, error) {
	if ref == name {
		return true, nil
	}
	homes, err := w.lookup(ref, "")
	if err != nil {
		return false, ioOnly(err)
	}
	return slices.ContainsFunc(homes, func(a *acct) bool { return w.sameAccount(a.name, name) }), nil
}

// ioOnly keeps an IO_ERROR and drops any other error of a lookup.
func ioOnly(err error) error {
	var e *Error
	if errors.As(err, &e) && e.Code == CodeIOError {
		return err
	}
	return nil
}

// loginWarnings says what is wrong with the login of a, which is read from the global config gc.
func (w *world) loginWarnings(a *acct, gc string) []Warning {
	switch w.checkLogin(a, gc) {
	case loginOther:
		return []Warning{warn(WarnLoginMismatch, w.p.join(a.dir, SpecFileName))}
	case loginUnclear:
		return []Warning{warn(WarnLoginUnknown, gc)}
	case loginSpecInvalid:
		return []Warning{{Code: WarnLoginUnknown, Path: w.spec(a).path,
			Message: "whether the right account is signed in cannot be checked: the spec file of this home is invalid"}}
	}
	return nil
}

func nonNil[T any](s []T) []T {
	if s == nil {
		return []T{}
	}
	return s
}

// resolveAccount builds the result for a binding to a named account or default. bindPath is the
// path reported in ACCOUNT_NOT_FOUND (the marker file or claimed directory). candidates defaults
// to [name].
func (w *world) resolveAccount(name, source, matched string, warnings []Warning, ignored []string, bindPath string, candidates []string) (*Resolution, error) {
	a, err := w.gateAt(name, bindPath)
	if err != nil {
		return nil, err
	}
	name = a.name
	cfg := a.dir
	ws := append([]Warning{}, warnings...)
	if name != DefaultName && w.isReserved(name) {
		ws = append(ws, warn(WarnReservedName, ""))
	}
	if candidates == nil {
		candidates = []string{name}
	}
	if source != SourceConfigDir { // which has its own global config
		gc := w.globalConfigPath(name)
		if source == SourceMarkerFile || source == SourceClaim {
			switch w.checkLogin(a, gc) {
			case loginOther:
				return nil, newError(CodeLoginMismatch, w.p.join(a.dir, SpecFileName), "another account is signed in to %q than the one it is meant for", name)
			case loginSpecInvalid:
				return nil, newError(CodeSpecFileInvalid, w.spec(a).path, "invalid spec file, so whether the right account is signed in to %q cannot be checked", name)
			}
		}
		ws = append(ws, w.loginWarnings(a, gc)...)
	}
	ws = append(ws, w.redirectWarnings(cfg)...)
	le := w.launchEnv(name, false)
	return &Resolution{
		Account: strp(name), Home: optStr(a.home), ConfigDir: strp(cfg), Canonical: true, Source: source,
		MatchedPath: optStr(matched), Exists: true, AliasOf: optStr(a.aliasOf()),
		Candidates: candidates, Applied: true, GlobalConfig: strp(w.globalConfigPath(name)), LaunchEnv: &le,
		OverriddenBy: w.overriddenBy(cfg, false), IgnoredMarkers: nonNil(ignored), Warnings: ws,
	}, nil
}

// bind binds a marker: the first entry must exist (the gate), later entries that are not usable
// accounts only add a CANDIDATE_UNAVAILABLE warning. The first entry is launched.
func (w *world) bind(names []string, source, matched string, warnings []Warning, ignored []string, bindPath string) (*Resolution, error) {
	if _, err := w.gateAt(names[0], bindPath); err != nil {
		return nil, err
	}
	ws := append([]Warning{}, warnings...)
	for _, n := range names[1:] {
		if a, err := w.gate(n); err == nil {
			ws = append(ws, w.loginWarnings(a, w.globalConfigPath(a.name))...)
		} else {
			path := ""
			if ValidName(n) {
				path = w.entryPath(n)
			}
			ws = append(ws, warn(WarnCandidateUnavailable, path))
		}
	}
	return w.resolveAccount(names[0], source, matched, ws, ignored, bindPath, append([]string{}, names...))
}

// usable reports whether a reference leads to one home that can be used now: it exists, its spec file is not
// invalid, and the login it is meant for has not been replaced by another.
func (w *world) usable(ref string) (bool, error) {
	a, err := w.gate(ref)
	if err != nil {
		return false, ioOnly(err)
	}
	return !w.refused(a), nil
}

// oneAccount fails when more than one account could apply in a working directory that cannot be looked at.
func (w *world) oneAccount() error {
	if err := w.claimsKnown(); err != nil {
		return err
	}
	if len(w.counted()) > 1 {
		return newError(CodeCwdUnavailable, "", "the working directory is gone or cannot be looked into, so which account it belongs to is not known")
	}
	return nil
}

// walk is A4 step 2 and step 3.
func (w *world) walk(opts ResolveOptions, warnings []Warning) (*Resolution, error) {
	if w.in.Cwd == "" {
		// a deleted working directory: markers and claims cannot be looked up
		if err := w.oneAccount(); err != nil {
			return nil, err
		}
		warnings = append(warnings, warn(WarnCwdUnavailable, ""))
		return w.resolveAccount(DefaultName, SourceDefault, "", warnings, nil, "", nil)
	}
	var levels []string
	ceil := make([]string, len(opts.CeilingDirs))
	for i, c := range opts.CeilingDirs {
		ceil[i] = w.p.normalize(c)
	}
	for cur := w.p.normalize(w.in.Cwd); ; {
		levels = append(levels, cur)
		stop := false
		for _, c := range ceil {
			if cur == c || (w.in.CaseInsensitive && fold(cur) == fold(c)) {
				stop = true
			}
		}
		par, ok := w.p.parent(cur)
		if stop || !ok {
			break
		}
		cur = par
	}
	git := make([]bool, len(levels))
	for i, d := range levels {
		_, err := w.fs.Lstat(w.p.join(d, ".git"))
		git[i] = err == nil
	}
	inGitTree := func(i int) bool {
		for _, g := range git[i:] {
			if g {
				return true
			}
		}
		return false
	}
	var ignored []string
	claimsLoaded, unknown := false, false
	var claimants []*acct
	for i, d := range levels {
		mp := w.p.join(d, MarkerFileName)
		candidate := false
		if _, err := w.fs.Lstat(mp); err == nil {
			fi, err := w.fs.Stat(mp)
			candidate = err == nil && fi.Type != TypeDir || err != nil && !isErrno(err, ENOENT, ENOTDIR, ELOOP)
		} else if !isErrno(err, ENOENT, ENOTDIR) {
			if i == 0 {
				if err := w.oneAccount(); err != nil {
					return nil, err
				}
				warnings = append(warnings, warn(WarnCwdUnavailable, ""))
			} else if !unknown && len(w.counted()) > 1 {
				unknown = true
				warnings = append(warnings, warn(WarnMarkerUnknown, mp))
			}
		}
		if candidate && !opts.TrustRepoMarkers && inGitTree(i) {
			ignored = append(ignored, mp)
			warnings = append(warnings, warn(WarnMarkerIgnoredInRepo, mp))
		} else {
			m, err := parseMarker(w.fs, mp)
			if err != nil {
				return nil, err
			}
			switch m.Kind {
			case MarkerAccount, MarkerDefault, MarkerList:
				return w.bind(m.Candidates, SourceMarkerFile, mp, warnings, ignored, mp)
			case MarkerPool:
				return &Resolution{
					Pool: m.Pool, Source: SourceMarkerFile, MatchedPath: strp(mp), Candidates: []string{}, Applied: true,
					OverriddenBy: w.overriddenBy("", false), IgnoredMarkers: nonNil(ignored), Warnings: nonNil(warnings),
				}, nil
			}
		}
		if !claimsLoaded {
			claimsLoaded = true
			if err := w.claimsKnown(); err != nil {
				return nil, err
			}
			for _, a := range w.listAccounts() {
				if a.state != StateOK {
					continue
				}
				if sp := w.spec(a); sp.invalid {
					return nil, newError(CodeSpecFileInvalid, sp.path, "invalid spec file")
				}
			}
			claimants = w.primaries()
		}
		var hit []string
		if ls, err := w.fs.Stat(d); err == nil {
			for _, a := range claimants {
				sp := w.spec(a)
				if !sp.present || sp.invalid {
					continue
				}
				for _, e := range w.claims(sp) {
					if s, err := w.fs.Stat(e); err == nil && s.Same(ls) {
						hit = append(hit, a.name)
						break
					}
				}
			}
		}
		if len(hit) > 1 {
			return nil, newError(CodeClaimConflict, d, "directory claimed by %v", hit)
		}
		if len(hit) == 1 {
			return w.resolveAccount(hit[0], SourceClaim, d, warnings, ignored, d, nil)
		}
	}
	return w.resolveAccount(DefaultName, SourceDefault, "", warnings, ignored, "", nil)
}
