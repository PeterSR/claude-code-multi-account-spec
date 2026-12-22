//go:build !windows

package multiaccount

import (
	"errors"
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

func asError(err error, e **Error) bool {
	var ok bool
	*e, ok = err.(*Error)
	return ok
}

func TestDanglingLinks(t *testing.T) {
	in := machine(t, ".claude", "->gone/default", ".claude-work", "->gone/work", ".claude-loop", "->.claude-loop")
	d, err := Detect(in, DetectOptions{})
	if err != nil {
		t.Fatal(err)
	}
	if ok, not := names(d); ok != nil || !slices.Equal(not, []string{"default dangling", "loop dangling", "work dangling"}) || d.Current != nil {
		t.Errorf("accounts %v, unavailable %v, current %+v", ok, not, d.Current)
	}
	if d.Unavailable[2].Key != filepath.Join(in.Home, "gone", "work") {
		t.Errorf("key = %q", d.Unavailable[2].Key)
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
	done := make(chan struct{})
	go func() {
		defer close(done)
		d, err := Detect(in, DetectOptions{})
		if err != nil || len(d.Accounts) != 2 {
			t.Errorf("Detect = %+v, %v", d, err)
		}
		_, _ = LaunchEnv(in, ResolveOptions{})
	}()
	select {
	case <-done:
	case <-time.After(5 * time.Second):
		t.Fatal("a FIFO was read")
	}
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
	}
	for _, env := range []map[string]string{{}, {EnvConfigDir: "/home/p/.claude-job"}, {EnvConfigDir: "/home/p/.claude"}, {EnvMultiAccount: "work"}} {
		for _, with := range []Errno{ENOENT, EACCES, EIO, ELOOP} {
			for n := 0; ; n++ {
				mem := NewMemFS(PlatformLinux, false, time.Unix(0, 0))
				if err := mem.Load(entries); err != nil {
					t.Fatal(err)
				}
				f := &failing{MemFS: mem, t: t, left: n, with: with}
				in := Inputs{Env: env, Cwd: "/home/p/proj", Home: "/home/p", Platform: PlatformLinux, FS: f, Clock: FixedClock(time.Unix(0, 0))}
				check := func(what string, err error) {
					var e *Error
					if err != nil && !asError(err, &e) {
						t.Errorf("%s with %s at call %d: %v", what, with, n, err)
					}
				}
				_, err := Detect(in, DetectOptions{})
				check("Detect", err)
				longest := n - f.left
				f.left = n
				_, err = LaunchEnv(in, ResolveOptions{})
				check("LaunchEnv", err)
				longest = max(longest, n-f.left)
				f.left = n
				_, err = ConfigDirKey(in, "/home/p/.claude-job/x")
				check("ConfigDirKey", err)
				if longest <= n && f.left >= 0 {
					break // nothing failed
				}
			}
		}
	}
}

func TestApplyEnvForExec(t *testing.T) {
	in := Inputs{Env: map[string]string{"B": "2", "A": "1"}, Platform: PlatformLinux}
	got := ApplyEnv(in, EnvDelta{Set: map[string]string{"C": "3"}, Unset: []string{"A"}})
	if !reflect.DeepEqual(got, []string{"B=2", "C=3"}) || len(in.Env) != 2 {
		t.Errorf("ApplyEnv = %v, env now %v", got, in.Env)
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

// A home directory with thousands of directories that are foreign by case is still quick to look through.
func TestManyOtherEntries(t *testing.T) {
	in := machine(t, ".claude.json", "{}")
	for i := range 3000 {
		dir := filepath.Join(in.Home, ".claude-Client"+strconv.Itoa(i))
		if err := os.Mkdir(dir, 0o755); err != nil {
			t.Fatal(err)
		}
		write(t, filepath.Join(dir, ".claude.json"), "{}")
	}
	start := time.Now()
	d, err := Detect(in, DetectOptions{})
	took := time.Since(start)
	if err != nil || len(d.Accounts) != 3001 {
		t.Fatalf("Detect: %v", err)
	}
	limit := time.Second
	if raceEnabled {
		limit *= 10
	}
	if took > limit {
		t.Errorf("Detect took %v", took)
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
