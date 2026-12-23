package multiaccount

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"slices"
	"sort"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf16"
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
	"CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
	"CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD", "ANTHROPIC_PROFILE",
}

// truthyOnlyVars are the switches for another provider (A1, with the version for which the list is complete).
var truthyOnlyVars = []string{
	"CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
	"CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
}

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

// settings is what a settings.json says about the login. The values of env are as in the file, see settingsText.
type settings struct {
	env    map[string]any
	helper bool
}

// settingsEnv reads the env object and the apiKeyHelper of a settings.json in the config home cfg, once in a
// call. A file that Claude Code does not use gives nothing.
func (w *world) settingsEnv(cfg string) (env map[string]any, helper bool) {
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

func (w *world) readSettings(cfg string) (env map[string]any, helper bool) {
	if cfg == "" || !w.p.isAbs(cfg) {
		return nil, false
	}
	b, ok := w.readFile(w.p.join(cfg, "settings.json"))
	if !ok {
		return nil, false
	}
	v, _ := decodeJSON(settingsUTF8(b))
	d, _ := v.(map[string]any)
	// one of these with another type, null too, makes Claude Code ignore the whole file
	e, isObject := d["env"].(map[string]any)
	h, isString := d["apiKeyHelper"].(string)
	if _, set := d["env"]; set && !isObject {
		return nil, false
	}
	if _, set := d["apiKeyHelper"]; set && !isString {
		return nil, false
	}
	return e, h != ""
}

// settingsUTF8 decodes a settings.json as Claude Code does: UTF-16LE or UTF-8 by its byte order mark, and with a
// replacement for bytes that are not valid.
func settingsUTF8(b []byte) []byte {
	if u, ok := bytes.CutPrefix(b, []byte("\xff\xfe")); ok {
		units := make([]uint16, len(u)/2)
		for i := range units {
			units[i] = binary.LittleEndian.Uint16(u[2*i:])
		}
		return []byte(string(utf16.Decode(units)))
	}
	return bytes.ToValidUTF8(bytes.TrimPrefix(b, []byte("\xef\xbb\xbf")), []byte("\uFFFD"))
}

// settingsText is a value in the env object of a settings.json as Claude Code puts it in its environment, which is
// what JavaScript makes of it. Only whether it is empty or a word for yes counts, so every number but 1 is "0".
func settingsText(v any) string {
	switch v := v.(type) {
	case nil:
		return "null"
	case string:
		return v
	case bool:
		return strconv.FormatBool(v)
	case json.Number:
		if f, ok := numberValue(v); ok && f == 1 {
			return "1"
		}
		return "0"
	case []any:
		texts := make([]string, len(v))
		for i, x := range v {
			if x != nil {
				texts[i] = settingsText(x)
			}
		}
		return strings.Join(texts, ",")
	}
	return "[object Object]"
}

// settingsReplaceLogin says whether the account's own settings.json makes Claude Code use something else than
// the login. Unlike a variable, that holds for every program that asks.
func (w *world) settingsReplaceLogin(cfg string) bool {
	senv, helper := w.settingsEnv(cfg)
	moved, _ := w.settingsMoveCredentials(cfg)
	return helper || moved || slices.ContainsFunc(authClearable, func(k string) bool {
		v, set := senv[k]
		return set && authVarApplies(k, settingsText(v))
	})
}

// settingsMoveCredentials says whether the settings of the config home cfg make Claude Code use the credentials of
// another directory, and whether they say anything about it. Empty means that of default, and only blanks count as
// not there.
func (w *world) settingsMoveCredentials(cfg string) (moved, set bool) {
	senv, _ := w.settingsEnv(cfg)
	v, set := senv[EnvSecureStorageConfigDir]
	if !set {
		return false, false
	}
	to := settingsText(v)
	switch {
	case to == "":
		to = w.configHome(DefaultName)
	case trimJS(to) == "":
		return false, false
	}
	return !w.p.isAbs(to) || w.key(to) != w.key(cfg), true
}

// loginMayBeReplaced says whether an account that is started with its launchEnv may use something else than the
// login in cfg: something overrides it, or settings.json is there and cannot be read, so that nobody can tell.
func (w *world) loginMayBeReplaced(cfg string) bool {
	if len(w.stillOverriddenBy(cfg)) > 0 {
		return true
	}
	return w.settingsClosed(cfg)
}

// settingsClosed says whether the settings.json of the config home cfg is there, or may be, and cannot be read.
func (w *world) settingsClosed(cfg string) bool {
	path := w.p.join(cfg, "settings.json")
	if _, ok := w.readFile(path); ok {
		return false
	}
	_, err := w.fs.Stat(path)
	return err == nil || !isErrno(err, ENOENT, ENOTDIR)
}

// processOverriddenBy is what replaces the login in cfg for a process that runs there with this environment as it is. Other
// than for a start with launchEnv, the credentials can be those that CLAUDE_SECURESTORAGE_CONFIG_DIR names.
func (w *world) processOverriddenBy(cfg string) []string {
	if w.noLogins {
		return nil
	}
	moved, set := w.settingsMoveCredentials(cfg)
	if v, has := w.env[EnvSecureStorageConfigDir]; has && !set {
		if v == "" {
			v = w.configHome(DefaultName)
		}
		moved = !w.p.isAbs(v) || w.key(v) != w.key(cfg)
	}
	return slices.DeleteFunc(w.overriddenBy(cfg, false), func(k string) bool { return k == EnvSecureStorageConfigDir && !moved })
}

// trimJS trims as JavaScript does (A4). [strings.TrimSpace] also takes U+0085, and leaves U+FEFF.
func trimJS(s string) string {
	return strings.TrimFunc(s, func(r rune) bool { return r == 0xFEFF || r != 0x85 && unicode.IsSpace(r) })
}

func authVarApplies(k, v string) bool {
	v = trimJS(v)
	if slices.Contains(truthyOnlyVars, k) {
		switch strings.ToLower(v) {
		case "1", "true", "yes", "on":
			return true
		}
		return false
	}
	return v != ""
}

// overriddenBy lists what replaces the account's login (A4 overriddenBy), in a fixed order. cfg is
// the config home whose settings.json is consulted; empty skips it. clear drops the variables
// that clearAuthOverrides unsets from the process env, but not those set in settings.json. A variable that is set in
// settings.json has that value, whatever the process has.
func (w *world) overriddenBy(cfg string, clear bool) []string {
	senv, helper := w.settingsEnv(cfg)
	out := []string{}
	for _, k := range authClearable {
		v := w.env[k]
		if clear {
			v = ""
		}
		if s, set := senv[k]; set {
			v = settingsText(s)
		}
		if authVarApplies(k, v) {
			out = append(out, k)
		}
	}
	moved, set := w.settingsMoveCredentials(cfg)
	if !set {
		_, moved = w.env[EnvSecureStorageConfigDir]
	}
	if moved {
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
