//go:build !windows

package multiaccount

import (
	"errors"
	"fmt"
	"math/rand/v2"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"
)

// machine is a real home directory: a path that ends in / is a directory, one with -> a link, others are files.
func machine(t *testing.T, entries ...string) Inputs {
	t.Helper()
	home := resolved(t, t.TempDir())
	for i := 0; i < len(entries); i += 2 {
		p, content := filepath.Join(home, entries[i]), entries[i+1]
		if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
			t.Fatal(err)
		}
		switch {
		case content == "dir":
			if err := os.MkdirAll(p, 0o755); err != nil {
				t.Fatal(err)
			}
		case len(content) > 2 && content[:2] == "->":
			if err := os.Symlink(filepath.Join(home, content[2:]), p); err != nil {
				t.Fatal(err)
			}
		default:
			write(t, p, content)
		}
	}
	return Inputs{Env: map[string]string{}, Cwd: home, Home: home, Platform: PlatformLinux, FS: OSFS{}, Clock: SystemClock{}}
}

func close000(t *testing.T, dir string) {
	t.Helper()
	if os.Getuid() == 0 {
		t.Skip("root can read everything")
	}
	if err := os.Chmod(dir, 0); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = os.Chmod(dir, 0o755) })
}

func names(d *Detected) (ok, not []string) {
	for _, a := range d.Accounts {
		ok = append(ok, a.Name)
	}
	for _, a := range d.Unavailable {
		not = append(not, a.Name+" "+a.State)
	}
	return ok, not
}

func TestDirectoryWithoutPermissions(t *testing.T) {
	in := machine(t, ".claude.json", "{}", ".claude-mem", "dir", ".claude-work/.claude.json", "{}")
	close000(t, filepath.Join(in.Home, ".claude-mem"))
	d, err := Detect(in, DetectOptions{})
	if err != nil {
		t.Fatal(err)
	}
	if ok, not := names(d); !slices.Equal(ok, []string{"default", "work"}) || !slices.Equal(not, []string{"mem unreadable"}) {
		t.Errorf("accounts %v, unavailable %v", ok, not)
	}
	if r, err := Resolve(in, ResolveOptions{}); err != nil || *r.Account != DefaultName {
		t.Errorf("Resolve = %+v, %v", r, err)
	}
	l, err := LaunchEnv(in, ResolveOptions{})
	if err != nil || len(l.Set) != 0 || len(l.Warnings) != 1 || l.Warnings[0].Code != WarnAccountUnavailable {
		t.Errorf("LaunchEnv = %+v, %v", l, err)
	}
}

func TestHomeWithoutPermissions(t *testing.T) {
	in := machine(t, ".claude.json", "{}")
	in.Cwd = "/"
	close000(t, in.Home)
	var e *Error
	if _, err := Detect(in, DetectOptions{}); !asError(err, &e) || e.Code != CodeIOError {
		t.Errorf("Detect error = %v", err)
	}
	if _, err := LaunchEnv(in, ResolveOptions{}); !asError(err, &e) || e.Code != CodeIOError {
		t.Errorf("LaunchEnv error = %v", err)
	}
}

// The home directory can be entered and not listed, so ~/.claude is found and its other accounts are not.
func TestHomeThatCannotBeListed(t *testing.T) {
	in := machine(t, ".claude.json", "{}", ".claude", "dir", ".claude-work/.claude.json", "{}")
	close000(t, in.Home)
	if err := os.Chmod(in.Home, 0o311); err != nil {
		t.Fatal(err)
	}
	d, err := Detect(in, DetectOptions{})
	if err != nil {
		t.Fatal(err)
	}
	if ok, _ := names(d); !slices.Equal(ok, []string{"default"}) || d.Complete || d.Current == nil || len(d.Warnings) != 1 ||
		d.Warnings[0].Code != WarnListingFailed || d.Warnings[0].Path != in.Home {
		t.Errorf("Detect = %+v", d)
	}
	var e *Error
	if _, err := SelectAccounts(in, nil, DetectOptions{}); !asError(err, &e) || e.Code != CodeIOError || e.Path != in.Home {
		t.Errorf("SelectAccounts error = %v", err)
	}
	if _, err := Homes(in); !asError(err, &e) || e.Code != CodeIOError {
		t.Errorf("Homes error = %v", err)
	}
	if l, err := List(in); err != nil || len(l.Accounts) != 1 || len(l.Warnings) != 1 {
		t.Errorf("List = %+v, %v", l, err)
	}
	if a, err := AccountAt(in, filepath.Join(in.Home, ".claude"), DetectOptions{}); err != nil || a.Name != DefaultName || len(a.LaunchEnv.Unset) != 3 {
		t.Errorf("AccountAt = %+v, %v", a, err)
	}
}

// On every machine Detect, SelectAccounts and AccountAt describe a directory in the same way, and ~/.claude is only
// exported when this process has it so.
func TestOneDescription(t *testing.T) {
	for _, platform := range []string{PlatformLinux, PlatformDarwin, PlatformWin32} {
		t.Run(platform, func(t *testing.T) {
			t.Parallel()
			oneDescription(t, platform)
		})
	}
}

// oneDescription makes machines from every combination of what can be at a few paths, and checks that the operations
// that return account objects agree on each. A run takes a fixed sample of them; MULTIACCOUNT_LONG=1 takes all.
func oneDescription(t *testing.T, platform string) {
	win := platform == PlatformWin32
	h, root := "/home/p", "/"
	if win {
		h, root = `C:\Users\p`, `C:\`
	}
	p := flavorFor(platform)
	in := Inputs{Cwd: h, Home: h, Platform: platform, CaseInsensitive: platform != PlatformLinux, Clock: FixedClock(time.Unix(0, 0))}
	data := OSDirs(in).Data
	home, homes := p.join(h, ".claude"), p.join(data, "homes")
	aa, work, cc, x := p.join(homes, "h.aaaaaaaaaaaa"), p.join(h, ".claude-work"), p.join(root, "srv", "cc"), p.join(root, "mnt", "x")
	file, dir, closed := MemEntry{Type: "file"}, MemEntry{Type: "dir"}, MemEntry{Type: "dir", Unreadable: true}
	link := func(to string) MemEntry { // to a directory
		if win {
			return MemEntry{Type: "junction", Target: to}
		}
		return MemEntry{Type: "symlink", Target: to}
	}
	fileLink := func(to ...string) MemEntry { return MemEntry{Type: "symlink", Target: p.join(to...)} }
	choices := []struct {
		path    string
		entries []MemEntry
	}{
		{home, []MemEntry{{}, dir, link(work), link(aa), link(x), closed}},
		{p.join(h, ".claude.json"), []MemEntry{{}, file, fileLink(work, ".claude.json"), fileLink(aa, ".claude.json")}},
		{work, []MemEntry{{}, dir, link(aa), link(x), link(cc), closed}},
		{p.join(h, ".claude-abc"), []MemEntry{{}, link(work), link(cc)}},
		{aa, []MemEntry{{}, dir, closed}},
		{p.join(homes, "h.bbbbbbbbbbbb"), []MemEntry{{}, link(x)}},
		{p.join(cc, ".claude.json"), []MemEntry{file}},
		{p.join(h, ".claude-Big", ".claude.json"), []MemEntry{file}},
		{p.join(h, ".claude-cur"), []MemEntry{{}, link(home)}},
	}
	if platform == PlatformDarwin {
		choices = append(choices, struct {
			path    string
			entries []MemEntry
		}{p.join(data, "aliases", "job"), []MemEntry{{}, {Type: "file", Content: "h.aaaaaaaaaaaa"}}})
	}
	paths := []string{home, work, p.join(h, ".claude-abc"), p.join(h, ".claude-Big"), p.join(h, ".claude-none"), aa, cc, x}
	machines := 1
	for _, c := range choices {
		machines *= len(c.entries)
	}
	run := rand.New(rand.NewPCG(1, 2)).Perm(machines)
	if os.Getenv("MULTIACCOUNT_LONG") == "" {
		run = run[:12]
	}
	kinds := map[string]bool{}
	for _, m := range run {
		fs := map[string]MemEntry{h: dir}
		n := m
		for _, c := range choices {
			if e := c.entries[n%len(c.entries)]; e.Type != "" {
				fs[c.path] = e
			}
			n /= len(c.entries)
		}
		if e := fs[work]; e.Type == "dir" && m%2 == 0 {
			fs[p.join(work, ".claude.json")] = file
		}
		mem := NewMemFS(platform, in.CaseInsensitive, time.Unix(0, 0))
		if err := mem.Load(fs); err != nil {
			t.Fatal(err)
		}
		in.FS = mem
		for _, value := range []string{"", home, work, cc} {
			in.Env = map[string]string{EnvConfigDir: value}
			d, err := Detect(in, DetectOptions{})
			var e *Error
			if asError(err, &e) && e.Code == CodeClaudeNotFound {
				continue
			}
			if err != nil {
				t.Fatalf("%v: %v", fs, err)
			}
			fail := func(what string, got, want any) {
				t.Fatalf("machine %v\nwith CLAUDE_CONFIG_DIR=%q\n%s\n%+v\n%+v", fs, value, what, got, want)
			}
			exported := func(a DetectedAccount) {
				if set := a.LaunchEnv.Set[EnvConfigDir]; set == home && value != home || fs[home].Type.IsLink() && set == p.join(h, ".claude-cur") {
					fail("exports ~/.claude", a, nil)
				}
			}
			listed, err := SelectAccounts(in, nil, DetectOptions{})
			if err != nil || len(listed) > len(d.Accounts) || !reflect.DeepEqual(listed, append([]DetectedAccount{}, d.Accounts[:len(listed)]...)) {
				fail("SelectAccounts", listed, d.Accounts)
			}
			keys, labels := map[string]bool{}, map[string]bool{}
			for _, a := range d.Accounts {
				kinds[a.Kind] = true
				if keys[a.Key] {
					fail("listed twice", a, d.Accounts)
				}
				keys[a.Key] = true
				if labels[a.Label] || a.Label == "" || a.Name != "" && a.Label != a.Name {
					fail("label", a, d.Accounts)
				}
				labels[a.Label] = true
				if dir, err := ConfigDirKey(in, p.join(a.ConfigDir, "projects")); err != nil || dir != a.ProjectsDir || a.OverriddenBy == nil {
					fail("projectsDir", a, dir)
				}
				exported(a)
				want, err := AccountAt(in, a.ConfigDir, DetectOptions{})
				if err != nil {
					t.Fatal(err)
				}
				for _, path := range []string{p.join(a.ConfigDir, "projects", "-p", "s.jsonl"), p.join(a.ProjectsDir, "-p", "s.jsonl"), p.join(a.ConfigDir, "x")} {
					for _, earlier := range []*Detected{nil, d} {
						if got, err := AccountOfFile(in, path, AccountOfFileOptions{Detected: earlier}); err != nil || !reflect.DeepEqual(got, want) {
							fail("AccountOfFile "+path, got, want)
						}
					}
				}
				if got, err := AccountOfFile(in, a.ProjectsDir, AccountOfFileOptions{Detected: d, NoLogins: true}); err != nil || got == nil || got.Login != nil || got.OverriddenBy != nil {
					fail("AccountOfFile without logins", got, a)
				}
				for _, path := range slices.Compact([]string{a.ConfigDir, a.Key}) {
					got, err := AccountAt(in, path, DetectOptions{})
					if err != nil || got.State == "" {
						t.Fatalf("AccountAt(%q) = %+v, %v", path, got, err)
					}
					if got.State = ""; !reflect.DeepEqual(*got, a) { // which only AccountAt gives
						fail("AccountAt "+path, got, a)
					}
				}
				for _, n := range a.Aliases {
					if got, err := SelectAccounts(in, []string{n}, DetectOptions{}); err != nil || !reflect.DeepEqual(got, []DetectedAccount{a}) {
						fail("SelectAccounts by name "+n, got, a)
					}
				}
			}
			for _, c := range []*DetectedAccount{d.Current, d.Default} {
				if c == nil {
					continue
				}
				ok := slices.ContainsFunc(d.Accounts, func(a DetectedAccount) bool { return a.Key == c.Key && a.Label == c.Label }) ||
					slices.ContainsFunc(d.Unavailable, func(a UnavailableAccount) bool { return a.Key == c.Key && a.Label == c.Label })
				if !ok {
					fail("the label of its entry", c, d)
				}
			}
			for _, a := range d.Unavailable {
				// one directory can be in both lists, and then it is the account
				if got, err := AccountAt(in, a.ConfigDir, DetectOptions{}); err != nil || got.Key != a.Key || !keys[a.Key] && got.Name != a.Name && !slices.Contains([]string{"work", "abc", "job"}, got.Name) && (a.Name != "cur" || got.Name == "cur") {
					fail("AccountAt of an unavailable one", got, a)
				}
			}
			if d.Complete && (len(d.Unavailable) > 0 || slices.ContainsFunc(d.Warnings, func(w Warning) bool { return w.Code == WarnConfigDirMissing })) {
				fail("complete", d, nil)
			}
			for _, path := range paths {
				got, err := AccountAt(in, path, DetectOptions{})
				if err != nil {
					t.Fatal(err)
				}
				exported(*got)
			}
		}
	}
	for _, k := range []string{KindDefault, KindPlain, KindManaged, KindCustom} {
		if !kinds[k] {
			t.Errorf("no machine of the sample has an account of kind %s", k)
		}
	}
}

func TestNotFoundNamesConfigDir(t *testing.T) {
	m := NewMemFS(PlatformLinux, false, time.Unix(0, 0))
	if err := m.Load(map[string]MemEntry{"/home/p": {Type: "dir"}}); err != nil {
		t.Fatal(err)
	}
	_, err := Detect(Inputs{Env: map[string]string{EnvConfigDir: "/srv/gone"}, Cwd: "/home/p", Home: "/home/p", Platform: PlatformLinux, FS: m}, DetectOptions{})
	var e *Error
	if !asError(err, &e) || e.Code != CodeClaudeNotFound || !strings.Contains(e.Message, "/srv/gone") {
		t.Errorf("Detect = %v", err)
	}
}

func asError(err error, e **Error) bool {
	var ok bool
	*e, ok = err.(*Error)
	return ok
}

func TestDanglingLinks(t *testing.T) {
	in := machine(t, ".claude", "->gone/default", ".claude-work", "->gone/work", ".claude-loop", "->.claude-loop", ".claude-old", "->deleted")
	d, err := Detect(in, DetectOptions{})
	if err != nil {
		t.Fatal(err)
	}
	if ok, not := names(d); ok != nil || !slices.Equal(not, []string{"default unreadable", "loop unreadable", "old gone", "work unreadable"}) || d.Current != nil {
		t.Errorf("accounts %v, unavailable %v, current %+v", ok, not, d.Current)
	}
	if d.Unavailable[3].Key != filepath.Join(in.Home, "gone", "work") {
		t.Errorf("key = %q", d.Unavailable[3].Key)
	}
}

func TestDeletedWorkingDirectory(t *testing.T) {
	if _, err := os.Stat("/proc/self"); err != nil {
		t.Skip("other systems may still give the path")
	}
	was, err := os.Getwd()
	if err != nil {
		t.Fatal(err)
	}
	in := machine(t, ".claude.json", "{}")
	gone := filepath.Join(in.Home, "gone")
	if err := os.Mkdir(gone, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.Chdir(gone); err != nil {
		t.Fatal(err)
	}
	defer func() { _ = os.Chdir(was) }()
	if err := os.Remove(gone); err != nil {
		t.Fatal(err)
	}
	t.Setenv("HOME", in.Home)
	t.Setenv(EnvConfigDir, "")
	t.Setenv(EnvMultiAccount, "")
	p, err := FromProcess()
	if err != nil || p.Cwd != "" {
		t.Fatalf("FromProcess: cwd %q, %v", p.Cwd, err)
	}
	if d, err := Detect(p, DetectOptions{}); err != nil || d.Current == nil {
		t.Errorf("Detect = %+v, %v", d, err)
	}
	if _, err := LaunchEnv(p, ResolveOptions{}); err != nil {
		t.Errorf("one account: %v", err)
	}
	if err := os.Mkdir(filepath.Join(in.Home, ".claude-work"), 0o755); err != nil {
		t.Fatal(err)
	}
	write(t, filepath.Join(in.Home, ".claude-work", ".claude.json"), "{}")
	var e *Error
	if _, err := LaunchEnv(p, ResolveOptions{}); !asError(err, &e) || e.Code != CodeCwdUnavailable {
		t.Errorf("two accounts: %v", err)
	}
}

func TestConfigDirKey(t *testing.T) {
	in := machine(t, "real/.claude.json", "{}", ".claude-work", "->real", ".claude-gone", "->mnt/x", "closed/in", "dir")
	home := func(p string) string { return filepath.Join(in.Home, p) }
	for dir, want := range map[string]string{
		".claude-work": "real", "real/": "real", ".claude-gone": "mnt/x", "none/x": "none/x", ".claude-work/x": "real/x", "closed/in": "closed/in",
	} {
		if dir == "closed/in" {
			if os.Getuid() == 0 {
				continue
			}
			close000(t, home("closed"))
		}
		if got, err := ConfigDirKey(in, home(dir)); err != nil || got != home(want) {
			t.Errorf("%s: %q, %v, want %q", dir, got, err, home(want))
		}
	}
	linked := in
	linked.Home = filepath.Join(resolved(t, t.TempDir()), "h")
	if err := os.Symlink(in.Home, linked.Home); err != nil {
		t.Fatal(err)
	}
	if d, err := Detect(linked, DetectOptions{}); err != nil || d.Accounts[0].Key != home("real") {
		t.Errorf("home that is a link: %+v, %v", d, err)
	}
}

func TestStoredCase(t *testing.T) {
	dir := resolved(t, t.TempDir())
	if err := os.MkdirAll(filepath.Join(dir, "Work", "x"), 0o755); err != nil {
		t.Fatal(err)
	}
	if got := storedCase(filepath.Join(dir, "WORK", "x", "none"), nil); got != filepath.Join(dir, "Work", "x", "none") {
		t.Errorf("storedCase = %q", got)
	}
}

func TestFifoNeverBlocks(t *testing.T) {
	in := machine(t, ".claude", "dir", ".claude-work", "dir")
	for _, p := range []string{".claude.json", ".claude-work/.claude.json", ".claude-work/" + SpecFileName, ".claude/settings.json", ".claude-pipe"} {
		if err := syscall.Mkfifo(filepath.Join(in.Home, p), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	// one that is read never ends, and then the timeout of go test ends this
	d, err := Detect(in, DetectOptions{})
	if err != nil || len(d.Accounts) != 2 {
		t.Errorf("Detect = %+v, %v", d, err)
	}
	_, _ = LaunchEnv(in, ResolveOptions{})
	_, _ = AllSessions(in)
}

// failing is a file system where call number n and all later ones fail, as when a drive goes away, and where
// writing or an open that can block is a mistake.
type failing struct {
	*MemFS
	t    *testing.T
	left int
	with Errno
}

func (f *failing) next(path string) error {
	if f.left--; f.left < 0 {
		return fsErr("gone", path, f.with)
	}
	return nil
}

func (f *failing) Lstat(p string) (FileInfo, error) {
	if err := f.next(p); err != nil {
		return FileInfo{}, err
	}
	return f.MemFS.Lstat(p)
}

func (f *failing) Stat(p string) (FileInfo, error) {
	if err := f.next(p); err != nil {
		return FileInfo{}, err
	}
	return f.MemFS.Stat(p)
}

func (f *failing) Readlink(p string) (string, error) {
	if err := f.next(p); err != nil {
		return "", err
	}
	return f.MemFS.Readlink(p)
}

func (f *failing) ReadDir(p string) ([]string, error) {
	if err := f.next(p); err != nil {
		return nil, err
	}
	return f.MemFS.ReadDir(p)
}

func (f *failing) Realpath(p string) (string, error) {
	if err := f.next(p); err != nil {
		return "", err
	}
	return f.MemFS.Realpath(p)
}

func (f *failing) Open(p string, flags OpenFlag, mode uint32) (File, error) {
	if flags&OpenNonBlock == 0 || flags&OpenCreateExcl != 0 {
		f.t.Errorf("open of %s with flags %d", p, flags)
	}
	if err := f.next(p); err != nil {
		return nil, err
	}
	return f.MemFS.Open(p, flags, mode)
}

func (f *failing) Mkdir(p string, _ uint32) error { f.t.Errorf("mkdir %s", p); return nil }
func (f *failing) Rename(p, _ string) error       { f.t.Errorf("rename %s", p); return nil }
func (f *failing) Unlink(p string) error          { f.t.Errorf("unlink %s", p); return nil }
func (f *failing) Rmdir(p string) error           { f.t.Errorf("rmdir %s", p); return nil }
func (f *failing) Symlink(_, p string, _ LinkKind) error {
	f.t.Errorf("symlink %s", p)
	return nil
}

// Wherever the drive goes away in the middle, a read gives a result or an error of the library, and writes nothing.
func TestFileSystemThatGoesAway(t *testing.T) {
	const id = "h.aaaaaaaaaaaa"
	homes := "/home/p/.local/share/claude-code-multi-account/homes/"
	entries := map[string]MemEntry{
		"/home/p/.claude":                         {Type: "symlink", Target: "/home/p/.claude-work"},
		"/home/p/.claude.json":                    {Type: "file"},
		"/home/p/.claude-work/" + SpecFileName:    {Type: "file"},
		"/home/p/.claude-job":                     {Type: "symlink", Target: homes + id},
		"/home/p/.claude-clientA/.claude.json":    {Type: "file"},
		"/home/p/.claude-gone":                    {Type: "symlink", Target: "/mnt/x"},
		homes + id + "/.claude.json":              {Type: "file"},
		homes + "h.bbbbbbbbbbbb/settings.json":    {Type: "file"},
		"/home/p/proj/.claude-code-multi-account": {Type: "dir"},
		homes + id + "/projects":                  {Type: "symlink", Target: "/srv/p"},
		"/srv/p/-p/s.jsonl":                       {Type: "file"},
	}
	operations := map[string]func(Inputs) error{
		"Detect":       func(in Inputs) error { _, err := Detect(in, DetectOptions{}); return err },
		"LaunchEnv":    func(in Inputs) error { _, err := LaunchEnv(in, ResolveOptions{}); return err },
		"ConfigDirKey": func(in Inputs) error { _, err := ConfigDirKey(in, "/home/p/.claude-job/x"); return err },
		"AllSessions":  func(in Inputs) error { _, err := AllSessions(in); return err },
		"AccountOfFile": func(in Inputs) error {
			_, err := AccountOfFile(in, "/home/p/.claude-job/projects/-p/s.jsonl", AccountOfFileOptions{})
			return err
		},
	}
	for i, env := range []map[string]string{{}, {EnvConfigDir: "/home/p/.claude-job"}, {EnvConfigDir: "/home/p/.claude"}, {EnvMultiAccount: "work"}} {
		for _, with := range []Errno{ENOENT, EACCES, EIO, ELOOP} {
			for what, run := range operations {
				t.Run(fmt.Sprintf("%s/%d/%s", what, i, with), func(t *testing.T) {
					t.Parallel()
					mem := NewMemFS(PlatformLinux, false, time.Unix(0, 0))
					if err := mem.Load(entries); err != nil {
						t.Fatal(err)
					}
					for n := 0; ; n++ {
						f := &failing{MemFS: mem, t: t, left: n, with: with}
						err := run(Inputs{Env: env, Cwd: "/home/p/proj", Home: "/home/p", Platform: PlatformLinux, FS: f, Clock: FixedClock(time.Unix(0, 0))})
						var e *Error
						if err != nil && !asError(err, &e) {
							t.Errorf("at call %d: %v", n, err)
						}
						if f.left >= 0 { // nothing failed
							t.Logf("%d calls", n-f.left)
							break
						}
					}
				})
			}
		}
	}
}

func TestApplyEnvForExec(t *testing.T) {
	env := []string{"B=2", "A=1", "not a variable", "D=x=y", ""}
	got := ApplyEnv(PlatformLinux, env, EnvDelta{Set: map[string]string{"D": "4", "C": "3"}, Unset: []string{"A"}})
	if want := []string{"B=2", "not a variable", "", "C=3", "D=4"}; !slices.Equal(got, want) {
		t.Errorf("ApplyEnv = %q, want %q", got, want)
	}
	if !slices.Equal(env, []string{"B=2", "A=1", "not a variable", "D=x=y", ""}) {
		t.Errorf("env was changed: %q", env)
	}
	got = ApplyEnv(PlatformWin32, []string{"=::=::\\", "=C:=C:\\x", "Path=p", "claude_config_dir=y"}, EnvDelta{Unset: []string{EnvConfigDir}})
	if want := []string{"=::=::\\", "=C:=C:\\x", "Path=p"}; !slices.Equal(got, want) {
		t.Errorf("ApplyEnv on Windows = %q, want %q", got, want)
	}
	if ApplyEnv(PlatformLinux, nil, EnvDelta{}) == nil {
		t.Error("nil would make exec.Cmd take the environment of this process")
	}
}

func TestNoAccountGiven(t *testing.T) {
	in := machine(t)
	var none *DetectedAccount
	var unresolved *Resolution
	for _, a := range []AccountPlace{nil, none, unresolved} {
		if l, err := LoginFor(in, a); l != nil || err != nil {
			t.Errorf("LoginFor = %v, %v", l, err)
		}
		var e *Error
		if _, err := LimitsFor(in, a); !asError(err, &e) || e.Code != CodeAccountNotFound {
			t.Errorf("LimitsFor error = %v", err)
		}
	}
}

// counting is a file system that counts the calls that only look.
type counting struct {
	FS
	calls  int
	opened map[string]int
}

func (c *counting) Lstat(p string) (FileInfo, error)  { c.calls++; return c.FS.Lstat(p) }
func (c *counting) Stat(p string) (FileInfo, error)   { c.calls++; return c.FS.Stat(p) }
func (c *counting) Readlink(p string) (string, error) { c.calls++; return c.FS.Readlink(p) }
func (c *counting) ReadDir(p string) ([]string, error) {
	c.calls++
	return c.FS.ReadDir(p)
}
func (c *counting) Realpath(p string) (string, error) { c.calls++; return c.FS.Realpath(p) }
func (c *counting) Open(p string, flags OpenFlag, mode uint32) (File, error) {
	c.calls++
	c.opened[p]++
	return c.FS.Open(p, flags, mode)
}

// The work for a home directory with many custom directories grows with their number and not with its square: every
// one more costs the same. Time is not measured, since it says more about the machine that runs this.
func TestManyOtherEntries(t *testing.T) {
	t.Parallel()
	calls := func(n int, op func(in Inputs) (int, error)) int {
		mem := NewMemFS(PlatformLinux, false, time.Unix(0, 0))
		entries := map[string]MemEntry{"/home/p/.claude.json": {Type: TypeFile, Content: "{}"}}
		for i := range n {
			dir := "/home/p/.claude-Client" + strconv.Itoa(i)
			entries[dir+"/.claude.json"] = MemEntry{Type: TypeFile, Content: "{}"}
			entries[dir+"/projects/-x/s.jsonl"] = MemEntry{Type: TypeFile}
		}
		if err := mem.Load(entries); err != nil {
			t.Fatal(err)
		}
		fs := &counting{FS: mem, opened: map[string]int{}}
		found, err := op(Inputs{Env: map[string]string{}, Cwd: "/home/p", Home: "/home/p", Platform: PlatformLinux, FS: fs, Clock: FixedClock(time.Unix(0, 0))})
		if err != nil || found != n {
			t.Fatalf("found %d of %d, %v", found, n, err)
		}
		return fs.calls
	}
	for name, op := range map[string]func(in Inputs) (int, error){
		"Detect": func(in Inputs) (int, error) {
			d, err := Detect(in, DetectOptions{})
			return len(d.Accounts) - 1, err
		},
		"AllSessions": func(in Inputs) (int, error) {
			res, err := AllSessions(in)
			return len(res.Sessions), err
		},
	} {
		a, b, c := calls(20, op), calls(40, op), calls(80, op)
		if c-b != 2*(b-a) || b-a > 20*40 {
			t.Errorf("%s: %d calls for 20 directories, %d for 40, %d for 80", name, a, b, c)
		}
	}
}

// Settings are read once for each account, and AllSessions opens nothing that holds a conversation.
func TestReadOnce(t *testing.T) {
	mem := NewMemFS(PlatformLinux, false, time.Unix(0, 0))
	file := MemEntry{Type: TypeFile, Content: "{}"}
	if err := mem.Load(map[string]MemEntry{"/home/p/.claude.json": file, "/home/p/.claude/settings.json": file, "/home/p/.claude-work/settings.json": file, "/home/p/.claude-work/.claude.json": file,
		"/home/p/.claude-work/projects/-x/s.jsonl": file}); err != nil {
		t.Fatal(err)
	}
	fs := &counting{FS: mem, opened: map[string]int{}}
	in := Inputs{Env: map[string]string{}, Cwd: "/home/p", Home: "/home/p", Platform: PlatformLinux, FS: fs, Clock: FixedClock(time.Unix(0, 0))}
	if _, err := Detect(in, DetectOptions{}); err != nil {
		t.Fatal(err)
	}
	for _, dir := range []string{"/home/p/.claude", "/home/p/.claude-work"} {
		if n := fs.opened[dir+"/settings.json"]; n != 1 {
			t.Errorf("the settings in %s were read %d times", dir, n)
		}
	}
	fs.opened = map[string]int{}
	if res, err := AllSessions(in); err != nil || len(res.Sessions) != 1 || len(res.Unread) != 0 || len(fs.opened) != 0 {
		t.Errorf("AllSessions = %+v, %v, and opened %v", res, err, fs.opened)
	}
	if _, err := Detect(in, DetectOptions{NoLogins: true}); err != nil || len(fs.opened) != 0 {
		t.Errorf("without logins %v was opened, %v", fs.opened, err)
	}
}

// A file that is read as JSON is read up to 64 MiB. A longer one is not valid JSON. The tests of the rule itself
// use a lower limit, since reading that much takes seconds with the race detector.
func TestLongJSONFile(t *testing.T) {
	if maxJSONBytes != 64<<20 {
		t.Fatalf("maxJSONBytes = %d", maxJSONBytes)
	}
	in := machine(t, ".claude-work/.claude.json", "{}")
	// sparse, and far more than could be read
	spec := filepath.Join(in.Home, ".claude-work", SpecFileName)
	write(t, spec, `{"version":1}`)
	if err := os.Truncate(spec, 1<<40); err != nil {
		t.Fatal(err)
	}
	var e *Error
	if _, err := SpecFile(in, "work"); !errors.As(err, &e) || e.Code != CodeSpecFileInvalid {
		t.Errorf("SpecFile of a long file: %v", err)
	}

	defer func(n int) { maxJSONBytes = n }(maxJSONBytes)
	maxJSONBytes = 4096
	gc := filepath.Join(in.Home, ".claude-work", ".claude.json")
	login := `{"oauthAccount":{"accountUuid":"a","organizationUuid":"o"}}`
	for _, size := range []int{maxJSONBytes, maxJSONBytes + 1} {
		write(t, gc, login+strings.Repeat(" ", size-len(login)))
		if l, err := LoginOf(in, "work"); err != nil || (l != nil) != (size == maxJSONBytes) {
			t.Errorf("LoginOf with %d bytes = %v, %v", size, l, err)
		}
	}
	write(t, spec, `{"version":1}`)
	if _, err := UpdateSpecFile(in, "work", map[string]any{"label": strings.Repeat("x", maxJSONBytes)}); !errors.As(err, &e) || e.Code != CodeInvalidEntry {
		t.Errorf("UpdateSpecFile to a long file: %v", err)
	}
}

// Order is not compared by the conformance runner.
func TestWarningsSortedByPath(t *testing.T) {
	in := machine(t, ".claude.json", "{}",
		".claude-b.b/.claude.json", "{}", ".claude-a.a/.claude.json", "{}", ".claude-note", "x",
		".claude-zz/.claude.json", "{}", ".claude-zz/settings.json", `{"env":{"CLAUDE_CONFIG_DIR":"/x"}}`)
	d, err := Detect(in, DetectOptions{})
	if err != nil {
		t.Fatal(err)
	}
	got := []string{}
	for _, w := range d.Warnings {
		got = append(got, w.Code+" "+filepath.Base(w.Path))
	}
	want := []string{"NAME_NOT_USABLE .claude-a.a", "NAME_NOT_USABLE .claude-b.b", "NOT_A_DIRECTORY .claude-note", "CONFIG_DIR_REDIRECTED settings.json"}
	if !reflect.DeepEqual(got, want) {
		t.Errorf("warnings = %v, want %v", got, want)
	}
	ws := []Warning{{Code: "B", Path: "/b"}, {Code: "Z"}, {Code: "B", Path: "/a"}, {Code: "A", Path: "/b"}, {Code: "A"}}
	sortWarnings(ws)
	if want := []Warning{{Code: "Z"}, {Code: "A"}, {Code: "B", Path: "/a"}, {Code: "A", Path: "/b"}, {Code: "B", Path: "/b"}}; !reflect.DeepEqual(ws, want) {
		t.Errorf("sortWarnings = %v", ws)
	}
}

// So are those of List, at the top and at each account.
func TestListWarningsSortedByPath(t *testing.T) {
	in := machine(t, ".claude.json", "{}",
		".claude-b.b/.claude.json", "{}", ".claude-note", "x", ".claude-a.a/.claude.json", "{}",
		".claude-profiles/.claude.json", "{}", ".claude-profiles/settings.json", `{"env":{"CLAUDE_CONFIG_DIR":"/x"}}`)
	l, err := List(in)
	if err != nil {
		t.Fatal(err)
	}
	codes := func(ws []Warning) (out []string) {
		for _, w := range ws {
			out = append(out, strings.TrimSpace(w.Code+" "+filepath.Base(w.Path+"-")))
		}
		return out
	}
	if got, want := codes(l.Warnings), []string{"NAME_NOT_USABLE .claude-a.a-", "NAME_NOT_USABLE .claude-b.b-", "NOT_A_DIRECTORY .claude-note-"}; !reflect.DeepEqual(got, want) {
		t.Errorf("warnings = %v, want %v", got, want)
	}
	got := codes(l.Accounts[len(l.Accounts)-1].Warnings)
	if want := []string{"RESERVED_NAME -", "CONFIG_DIR_REDIRECTED settings.json-"}; !reflect.DeepEqual(got, want) {
		t.Errorf("warnings of the account = %v, want %v", got, want)
	}
}

// The cases compare warnings by code, so their paths are checked here (docs/REFERENCE.md A4, the table of codes).
func TestLoginWarningPaths(t *testing.T) {
	const h = "/home/p"
	const work = h + "/.claude-work"
	const gc = work + "/.claude.json"
	login := func(account string) string {
		return `{"accountUuid":"` + account + `","organizationUuid":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}`
	}
	for _, c := range []struct{ config, code, path string }{
		{`{"oauthAccount":` + login("22222222-2222-4222-8222-222222222222") + `}`, WarnLoginMismatch, work + "/" + SpecFileName},
		{`not json`, WarnLoginUnknown, gc},
		{`{}`, WarnLoginUnknown, work + "/" + SpecFileName},
	} {
		m := NewMemFS(PlatformLinux, false, time.Unix(0, 0))
		spec := `{"version":1,"login":` + login("11111111-1111-4111-8111-111111111111") + `}`
		if c.config == `{}` {
			spec = `{"version":1,"directories":5}`
		}
		err := m.Load(map[string]MemEntry{
			gc:                         {Type: "file", Content: c.config},
			work + "/" + SpecFileName:  {Type: "file", Content: spec},
			h + "/a/" + MarkerFileName: {Type: "file", Content: "default, work"},
		})
		if err != nil {
			t.Fatal(err)
		}
		in := Inputs{Env: map[string]string{EnvMultiAccount: "work"}, Cwd: h, Home: h, Platform: PlatformLinux, FS: m, Clock: FixedClock(time.Unix(0, 0))}
		check := func(what string, r *Resolution, err error) {
			t.Helper()
			if err != nil {
				t.Errorf("%s: %v", what, err)
				return
			}
			i := slices.IndexFunc(r.Warnings, func(w Warning) bool { return w.Code == c.code })
			if i < 0 || r.Warnings[i].Path != c.path {
				t.Errorf("%s: %+v, want %s at %s", what, r.Warnings, c.code, c.path)
			}
		}
		r, err := Resolve(in, ResolveOptions{})
		check("a named account", r, err)
		in.Env = map[string]string{EnvConfigDir: work}
		r, err = Resolve(in, ResolveOptions{})
		check("CLAUDE_CONFIG_DIR", r, err)
		in.Env, in.Cwd = map[string]string{}, h+"/a"
		r, err = Resolve(in, ResolveOptions{})
		check("a later entry of a marker", r, err)
	}
}
