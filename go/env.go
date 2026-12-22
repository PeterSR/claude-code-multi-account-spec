package multiaccount

import (
	"slices"
	"sort"
	"strings"
)

// EnvDelta is a change to the environment that starts Claude Code on an account. Give it to [ApplyEnv].
// Launch with this, never with CLAUDE_CONFIG_DIR=$configDir, and apply all of it.
type EnvDelta struct {
	Set   map[string]string `json:"set"`
	Unset []string          `json:"unset"`
}

// EnvOptions are the options of Env.
type EnvOptions struct {
	// ClearAuthOverrides also unsets the variables that replace the login (authClearable).
	ClearAuthOverrides bool
}

// EnvResult is the result of Env: the launch delta plus what still overrides the login.
type EnvResult struct {
	EnvDelta
	OverriddenBy []string `json:"overriddenBy"`
}

// authClearable are the variables that replace the login and that clearAuthOverrides unsets, in
// the fixed order overriddenBy reports them.
var authClearable = []string{
	"CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
	"CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY", "ANTHROPIC_PROFILE",
}

var truthyOnlyVars = []string{"CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"}

const envCustomOAuth = "CLAUDE_CODE_CUSTOM_OAUTH_URL"

// startedAs is the name of the account that Claude Code is started on for name. One that only plain claude has
// used is started as plain claude, since it is signed out by its path (A2).
func (w *world) startedAs(name string) string {
	if a := w.account(name); a != nil && w.usesDefaultConfig(a) {
		return DefaultName
	}
	return name
}

func (w *world) launchEnv(name string, clear bool) EnvDelta {
	name = w.startedAs(name)
	d := EnvDelta{Set: map[string]string{EnvMultiAccount: name}, Unset: []string{EnvConfigDir, EnvSource, EnvSecureStorageConfigDir}}
	if name != DefaultName {
		d = w.launchDelta(name, w.configHome(name))
	}
	if clear {
		d.Unset = append(d.Unset, authClearable...)
	}
	sort.Strings(d.Unset)
	return d
}

// launchDelta starts Claude Code on a directory by its path. The path of a managed home already says which home it
// is, and an alias would be wrong after a rename, so its name is left out, and a custom directory has none.
func (w *world) launchDelta(name, dir string) EnvDelta {
	d := EnvDelta{Set: map[string]string{EnvConfigDir: dir}, Unset: []string{EnvSource, EnvSecureStorageConfigDir}}
	if _, managed := w.managedHome(dir); managed || name == "" {
		d.Unset = append(d.Unset, EnvMultiAccount)
	} else {
		d.Set[EnvMultiAccount] = name
	}
	sort.Strings(d.Unset)
	return d
}

// keptDelta starts Claude Code with the CLAUDE_CONFIG_DIR value v, which means the account mapped.
func (w *world) keptDelta(mapped, v string) EnvDelta {
	a := w.account(mapped)
	if mapped == DefaultName {
		a = a.representative()
	}
	if a.home != "" {
		return w.launchDelta("", v)
	}
	return w.launchDelta(a.name, v)
}

// configAfter is the global config that Claude Code reads once a change from launchEnv is made.
func (w *world) configAfter(d EnvDelta) string {
	if dir, ok := d.Set[EnvConfigDir]; ok {
		return w.globalConfigForHome(dir)
	}
	return w.ownGlobalConfigPath(DefaultName)
}

// settings is what a settings.json says about the login.
type settings struct {
	env    map[string]string
	helper bool
}

// settingsEnv reads the string values of the env object and the apiKeyHelper of a settings.json
// in the config home cfg, once in a call. An unparseable file gives nothing.
func (w *world) settingsEnv(cfg string) (env map[string]string, helper bool) {
	s, ok := w.settings[cfg]
	if !ok {
		s.env, s.helper = w.readSettings(cfg)
		if w.settings == nil {
			w.settings = map[string]settings{}
		}
		w.settings[cfg] = s
	}
	return s.env, s.helper
}

func (w *world) readSettings(cfg string) (env map[string]string, helper bool) {
	env = map[string]string{}
	if cfg == "" || !w.p.isAbs(cfg) {
		return env, false
	}
	d, ok := w.readJSONObject(w.p.join(cfg, "settings.json"))
	if !ok {
		return env, false
	}
	if e, ok := d["env"].(map[string]any); ok {
		for k, v := range e {
			if s, ok := v.(string); ok {
				env[k] = s
			}
		}
	}
	h, _ := d["apiKeyHelper"].(string)
	return env, h != ""
}

// settingsReplaceLogin says whether the account's own settings.json makes Claude Code use something else than
// the login. Unlike a variable, that holds for every program that asks.
func (w *world) settingsReplaceLogin(cfg string) bool {
	senv, helper := w.settingsEnv(cfg)
	return helper || slices.ContainsFunc(authClearable, func(k string) bool { return authVarApplies(senv, k) })
}

func authVarApplies(src map[string]string, k string) bool {
	v, ok := src[k]
	if !ok {
		return false
	}
	if slices.Contains(truthyOnlyVars, k) {
		switch strings.ToLower(strings.TrimSpace(v)) {
		case "1", "true", "yes", "on":
			return true
		}
		return false
	}
	return v != ""
}

// overriddenBy lists what replaces the account's login (A4 overriddenBy), in a fixed order. cfg is
// the config home whose settings.json is consulted; empty skips it. clear drops the variables
// that clearAuthOverrides unsets from the process env, but not those set in settings.json.
func (w *world) overriddenBy(cfg string, clear bool) []string {
	senv, helper := w.settingsEnv(cfg)
	out := []string{}
	for _, k := range authClearable {
		if (!clear && authVarApplies(w.env, k)) || authVarApplies(senv, k) {
			out = append(out, k)
		}
	}
	if _, ok := w.env[EnvSecureStorageConfigDir]; ok {
		out = append(out, EnvSecureStorageConfigDir)
	}
	if w.env[envCustomOAuth] != "" {
		out = append(out, envCustomOAuth)
	}
	if helper {
		out = append(out, "apiKeyHelper")
	}
	return out
}

// Env returns the launch delta for an account (B1). It does not check that the account exists: with a mistyped name,
// Claude Code starts signed out in a new directory. To start an account that exists, use [SelectAccounts] and the
// LaunchEnv of what it returns. Env reads where the account is and its settings.json, for what still overrides the login. A name that
// is not found while the home directory cannot be listed is IO_ERROR, since it may be there.
func Env(in Inputs, name string, opts EnvOptions) (res *EnvResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	name, err = w.nameFor(name)
	if err != nil {
		return nil, err
	}
	return &EnvResult{EnvDelta: w.launchEnv(name, opts.ClearAuthOverrides), OverriddenBy: w.overriddenBy(w.configHome(name), opts.ClearAuthOverrides)}, nil
}
