//go:build !windows

package multiaccount

import (
	"math/rand/v2"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"
)

// A name that follows ~/.claude on a real file system, over switches of the slot.
func TestNameThatFollowsDefault(t *testing.T) {
	in := machine(t, ".claude-work/.claude.json", `{"oauthAccount":{"accountUuid":"a1","organizationUuid":"o1"}}`,
		".claude-job/.claude.json", `{"oauthAccount":{"accountUuid":"a2","organizationUuid":"o1"}}`,
		".claude", "->.claude-work", ".claude.json", "->.claude-work/.claude.json", ".claude-current", "->.claude")
	path := func(p string) string { return filepath.Join(in.Home, p) }
	spelled := in
	spelled.Home = filepath.Join(resolved(t, t.TempDir()), "home")
	for _, l := range [][2]string{{in.Home, spelled.Home}, {"../" + filepath.Base(in.Home) + "/./.claude//", path(".claude-up")}, {".claude-current", path(".claude-again")}} {
		if err := os.Symlink(l[0], l[1]); err != nil {
			t.Fatal(err)
		}
	}
	active := func(name string) DetectedAccount {
		t.Helper()
		for _, m := range []Inputs{in, spelled} {
			d, err := Detect(m, DetectOptions{})
			if err != nil {
				t.Fatal(err)
			}
			if ok, not := names(d); !slices.Equal(ok, []string{"job", "work"}) || not != nil {
				t.Errorf("accounts %v, unavailable %v", ok, not)
			}
			if d.Current.Name != name || !slices.Equal(d.Current.Aliases, []string{"again", "current", "default", "up", name}) && name == "work" {
				t.Errorf("current = %+v", d.Current)
			}
		}
		if s, err := Slot(in); err != nil || s.State != SlotManaged || *s.Name != name {
			t.Errorf("Slot = %+v, %v", s, err)
		}
		byName, err := SelectAccounts(in, []string{"current"}, DetectOptions{})
		if err != nil {
			t.Fatal(err)
		}
		byPath, err := AccountAt(in, path(".claude-current"), DetectOptions{})
		if err != nil {
			t.Fatal(err)
		}
		if byName[0].Name != name || byPath.Name != name || byPath.LaunchEnv.Set[EnvConfigDir] != path(".claude-"+name) {
			t.Errorf("current by name %+v, by path %+v", byName, byPath)
		}
		return *byPath
	}
	first := active("work")
	for _, to := range []string{"current", "job", "current", "again"} { // by its own name nothing changes
		if _, err := Activate(in, to, SlotOptions{}); err != nil {
			t.Fatalf("Activate(%q): %v", to, err)
		}
		if _, err := os.Stat(path(".claude")); err != nil {
			t.Fatalf("after Activate(%q): %v", to, err)
		}
	}
	active("job")
	// what was started before the switch, or is kept by its path, is still the same account
	if got, err := AccountAt(in, first.ConfigDir, DetectOptions{}); err != nil || got.Name != "work" || got.Login == nil || got.Login.AccountUUID != "a1" {
		t.Errorf("AccountAt(%q) = %+v, %v", first.ConfigDir, got, err)
	}
	var e *Error
	if _, err := RemoveAlias(in, "current", AliasOptions{}); !asError(err, &e) || e.Code != CodeHomeNotManaged {
		t.Errorf("RemoveAlias: %v", err)
	}
	if _, err := RenameAlias(in, "current", "zed"); !asError(err, &e) || e.Code != CodeHomeNotManaged {
		t.Errorf("RenameAlias: %v", err)
	}
	// a directory below ~/.claude is no such name, and ~/.claude as a directory has none
	other := machine(t, ".claude/sub/.claude.json", "{}", ".claude.json", "{}", ".claude-sub", "->.claude/sub", ".claude-current", "->.claude")
	d, err := Detect(other, DetectOptions{})
	if err != nil {
		t.Fatal(err)
	}
	if ok, _ := names(d); !slices.Equal(ok, []string{"current", "sub"}) {
		t.Errorf("accounts %v", ok)
	}
}

// Whatever leads to ~/.claude: no account has a directory that goes through it, except as plain claude, and a switch
// changes nothing for a launchEnv that sets CLAUDE_CONFIG_DIR. What this process has set itself is given again as it is.
func TestSwitchChangesNoLaunchEnv(t *testing.T) {
	for _, platform := range []string{PlatformLinux, PlatformDarwin, PlatformWin32} {
		t.Run(platform, func(t *testing.T) {
			t.Parallel()
			switchChangesNothing(t, platform)
		})
	}
}

func switchChangesNothing(t *testing.T, platform string) {
	win := platform == PlatformWin32
	h, root := "/home/p", "/"
	if win {
		h, root = `C:\Users\p`, `C:\`
	}
	p := flavorFor(platform)
	in := Inputs{Cwd: h, Home: h, Platform: platform, CaseInsensitive: platform != PlatformLinux, Clock: FixedClock(time.Unix(0, 0))}
	homes := p.join(OSDirs(in).Data, "homes")
	id := "h.aaaaaaaaaaaa"
	at := func(name string) string { return p.join(h, ".claude"+name) }
	home, work, aa, dot, other := at(""), at("-work"), p.join(homes, id), p.join(root, "srv", "dot"), p.join(root, "srv", "other")
	file, dir, closed := MemEntry{Type: "file", Content: "{}"}, MemEntry{Type: "dir"}, MemEntry{Type: "dir", Unreadable: true}
	link := func(to string) MemEntry {
		if win {
			return MemEntry{Type: "junction", Target: to}
		}
		return MemEntry{Type: "symlink", Target: to}
	}
	config := func(d string) MemEntry { return MemEntry{Type: "symlink", Target: p.join(d, ".claude.json")} }
	choices := []struct {
		path    string
		entries []MemEntry
	}{
		{home, []MemEntry{{}, link(work), link(aa), link(dot), link(at("-abc")), link(at("-cur")), link(p.join(root, "srv", "gone"))}},
		{at(".json"), []MemEntry{{}, file, config(work), config(aa)}},
		{work, []MemEntry{{}, dir, link(aa), link(dot), closed}},
		{at("-abc"), []MemEntry{{}, link(work), link(home), link(at("-cur"))}},
		{at("-cur"), []MemEntry{link(home), {Type: "symlink", Target: ".claude"}, link(p.join(root, "srv", "l")), link(at("-abc"))}},
		{at("-zed"), []MemEntry{{}, link(aa)}},
		{aa, []MemEntry{{}, dir, closed}},
		{p.join(root, "srv", "l"), []MemEntry{link(home)}},
		{dot, []MemEntry{dir, closed}},
	}
	if platform == PlatformDarwin {
		choices = append(choices, struct {
			path    string
			entries []MemEntry
		}{p.join(OSDirs(in).Data, "aliases", "job"), []MemEntry{{}, {Type: "file", Content: id}}})
	}
	machines := 1
	for _, c := range choices {
		machines *= len(c.entries)
	}
	run := rand.New(rand.NewPCG(3, 4)).Perm(machines)
	if os.Getenv("MULTIACCOUNT_LONG") == "" {
		run = run[:25]
	} else {
		run = run[:4000] // all of them take many minutes
	}
	load := func(fs map[string]MemEntry) *MemFS {
		mem := NewMemFS(platform, in.CaseInsensitive, time.Unix(0, 0))
		if err := mem.Load(fs); err != nil {
			t.Fatal(err)
		}
		return mem
	}
	refs := []string{DefaultName, "work", "abc", "cur", "zed", "job", id}
	seen, followed := 0, 0
	for _, m := range run {
		fs := map[string]MemEntry{h: dir, p.join(other, ".claude.json"): file}
		n := m
		for _, c := range choices {
			if e := c.entries[n%len(c.entries)]; e.Type != "" {
				fs[c.path] = e
			}
			n /= len(c.entries)
		}
		for i, d := range []string{work, aa, dot} { // with and without a global config of its own
			if fs[d].Type == TypeDir && m>>i%2 == 0 {
				fs[p.join(d, ".claude.json")] = file
			}
		}
		before := load(fs)
		switched := map[string]MemEntry{}
		for k, v := range fs {
			switched[k] = v
		}
		switched[home] = link(other)
		after := load(switched)
		in.FS = before
		follows := fs[at("-cur")].Target != at("-abc") || fs[at("-abc")].Target == home
		if key, err := ConfigDirKey(in, home); err != nil {
			t.Fatal(err)
		} else if key == home && fs[home].Type != "" {
			continue // ~/.claude is a loop: nothing can be started on it, and a path in the loop is only itself
		}
		for _, value := range []string{"", home, at("-cur"), work, dot} {
			in.Env = map[string]string{EnvConfigDir: value}
			fail := func(what string, got any) {
				t.Fatalf("machine %v\nwith CLAUDE_CONFIG_DIR=%q\n%s\n%+v", fs, value, what, got)
			}
			leads := func(fsys FS, dir string) string {
				there := in
				there.FS = fsys
				key, err := ConfigDirKey(there, dir)
				if err != nil {
					t.Fatal(err)
				}
				return key
			}
			stays := func(what, dir string, got any) {
				if dir == "" || dir == value {
					return
				}
				seen++
				if leads(before, dir) != leads(after, dir) {
					fail(what, got)
				}
			}
			account := func(what string, a DetectedAccount) {
				set := a.LaunchEnv.Set[EnvConfigDir]
				stays(what+" launchEnv", set, a)
				if a.ConfigDir != home || set != "" && set != value {
					stays(what+" configDir", a.ConfigDir, a)
				}
				if follows && fs[home].Type != "" && slices.Contains(a.Aliases, "cur") {
					followed++
					if a.Name == "cur" {
						fail(what+" goes by a name that follows", a)
					}
				}
			}
			d, err := Detect(in, DetectOptions{})
			if err == nil {
				for _, a := range d.Accounts {
					account("Detect", a)
				}
				if d.Current != nil {
					account("Current", *d.Current)
				}
				if d.Default != nil {
					account("Default", *d.Default)
				}
				if value == "" && (d.Current == nil) != (d.Default == nil) {
					fail("Default", d)
				}
			}
			for _, path := range []string{home, at("-cur"), at("-abc"), work, aa, dot} {
				a, err := AccountAt(in, path, DetectOptions{})
				if err != nil {
					t.Fatal(err)
				}
				account("AccountAt "+path, *a)
			}
			for _, ref := range refs {
				if as, err := SelectAccounts(in, []string{ref}, DetectOptions{}); err == nil {
					account("SelectAccounts "+ref, as[0])
				}
				if e, err := Env(in, ref, EnvOptions{}); err == nil {
					stays("Env "+ref, e.Set[EnvConfigDir], e)
				}
				named := in
				named.Env = map[string]string{EnvMultiAccount: ref}
				if r, err := LaunchEnv(named, ResolveOptions{}); err == nil {
					stays("LaunchEnv "+ref, r.Set[EnvConfigDir], r)
				}
			}
			if r, err := LaunchEnv(in, ResolveOptions{}); err == nil {
				stays("LaunchEnv", r.Set[EnvConfigDir], r)
			}
			if s, err := Slot(in); err != nil || s.State == SlotManaged && *s.Name == "cur" {
				fail("Slot", s)
			}
		}
	}
	if seen < 1000 || followed < 30 {
		t.Errorf("the sample shows too little: %d directories, %d accounts with such a name", seen, followed)
	}
}

func TestVariableNamesOnWindows(t *testing.T) {
	environ := []string{`=C:=C:\x`, "claude_config_dir=a", "Claude_Config_Dir=b", "claude_code_multi_account=lower", "CLAUDE_CODE_MULTI_ACCOUNT=exact", "LocalAppData=c", "UserProfile=d", "Path=p"}
	env := envMap(PlatformWin32, environ)
	want := map[string]string{EnvConfigDir: "a", EnvMultiAccount: "exact", "LOCALAPPDATA": "c", "USERPROFILE": "d", "Path": "p"}
	for k, v := range want {
		if env[k] != v {
			t.Errorf("%s = %q, want %q", k, env[k], v)
		}
	}
	if len(env) != len(want) {
		t.Errorf("env = %v", env)
	}
	// a change then takes every spelling out of the environment as the process has it
	got := ApplyEnv(PlatformWin32, environ, EnvDelta{Set: map[string]string{EnvConfigDir: "new"}, Unset: []string{EnvMultiAccount}})
	if s := strings.Join(got, " "); s != `=C:=C:\x LocalAppData=c UserProfile=d Path=p CLAUDE_CONFIG_DIR=new` {
		t.Errorf("ApplyEnv = %s", s)
	}
	if env := envMap(PlatformLinux, environ); env["claude_config_dir"] != "a" || env[EnvConfigDir] != "" {
		t.Errorf("on Linux names are exact: %v", env)
	}
}
