//go:build !windows

package multiaccount

import (
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"testing"
	"time"
)

// everything is what a directory holds, with the content of files.
func everything(t *testing.T, dir string) map[string]string {
	t.Helper()
	out := map[string]string{}
	err := filepath.WalkDir(dir, func(p string, d os.DirEntry, err error) error {
		if err != nil {
			return err
		}
		out[p] = "dir"
		if d.Type().IsRegular() {
			b, err := os.ReadFile(p)
			out[p] = string(b)
			return err
		}
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	return out
}

func wantCode(t *testing.T, err error, code, path string) {
	t.Helper()
	var e *Error
	if !asError(err, &e) || e.Code != code || e.Path != path {
		t.Errorf("error = %v, want %s (%s)", err, code, path)
	}
}

// What cannot be looked at in the source or the destination costs nothing in the destination.
func TestHandoverKeepsWhatItCannotCompare(t *testing.T) {
	const x = "/s-1.jsonl"
	hand := func(opts HandoverOptions) func(Inputs) error {
		return func(in Inputs) error { _, err := HandoverSession(in, "s-1", "a", "b", opts); return err }
	}
	move := func(in Inputs) error { _, err := MoveSession(in, "a:s-1", "b", MoveOptions{}); return err }
	both := []string{".claude-a/projects/P1" + x, "1\n2\n", ".claude-b/projects/P1" + x, "1\n"}
	for name, c := range map[string]struct {
		files       []string
		closed, bad string
		run         func(Inputs) error
	}{
		"file history": {append([]string{".claude-a/file-history/s-1/v", "h", ".claude-b/file-history/s-1/v", "h"}, both...), ".claude-a/file-history", ".claude-a/file-history/s-1", move},
		"directory of the session": {append([]string{".claude-a/projects/P2/s-1/f", "x", ".claude-b/projects/P2/s-1/f", "x"}, both...), ".claude-a/projects/P2",
			".claude-a/projects/P2" + x, move},
		"projects":    {append([]string{".claude-a/tasks/s-1/t", "t"}, both...), ".claude-a/projects", ".claude-a/projects", hand(HandoverOptions{Overwrite: true})},
		"the project": {append([]string{".claude-a/tasks/s-1/t", "t"}, both...), ".claude-a/projects/P1", ".claude-a/projects/P1" + x, hand(HandoverOptions{Overwrite: true})},
		"another project": {append([]string{".claude-a/projects/P2" + x, "old", ".claude-b/projects/P2" + x, "newer"}, both...), ".claude-a/projects/P2",
			".claude-a/projects/P2" + x, hand(HandoverOptions{Overwrite: true})},
		"only tasks":      {[]string{".claude-a/tasks/s-1/t", "t", ".claude-a/projects/P1" + x, "1", ".claude-b", "dir"}, ".claude-a/projects/P1", ".claude-a/projects/P1" + x, hand(HandoverOptions{})},
		"the destination": {[]string{".claude-a/projects/P1" + x, "1", ".claude-b/projects/P2" + x, "2"}, ".claude-b/projects", ".claude-b/projects", hand(HandoverOptions{})},
		"inside the destination": {append([]string{".claude-a/tasks/s-1/t", "t", ".claude-b/tasks/s-1/a", "a", ".claude-b/tasks/s-1/sub/b", "b"}, both...), ".claude-b/tasks/s-1/sub",
			".claude-b/tasks/s-1/sub", hand(HandoverOptions{Overwrite: true})},
	} {
		t.Run(name, func(t *testing.T) {
			in := machine(t, c.files...)
			b := filepath.Join(in.Home, ".claude-b")
			before := everything(t, b)
			close000(t, filepath.Join(in.Home, c.closed))
			err := c.run(in)
			if cerr := os.Chmod(filepath.Join(in.Home, c.closed), 0o755); cerr != nil {
				t.Fatal(cerr)
			}
			wantCode(t, err, CodeIOError, filepath.Join(in.Home, c.bad))
			after := everything(t, b)
			for p, content := range before {
				if after[p] != content {
					t.Errorf("%s was %q and is %q", p, content, after[p])
				}
			}
			if len(after) != len(before) {
				t.Errorf("made in the destination: %v", after)
			}
		})
	}
}

// A session that cannot be read about stops what would move its files.
func TestSessionsThatCannotBeRead(t *testing.T) {
	for _, closed := range []string{".claude/sessions", ".claude/sessions/12.json"} {
		in := machine(t, ".claude/sessions/12.json", `{"sessionId":"s-1"}`, ".claude.json", "{}", ".claude-b", "dir", ".claude/projects/P/s-1.jsonl", "1")
		path := filepath.Join(in.Home, closed)
		close000(t, path)
		code, at := CodeIOError, path
		if closed != ".claude/sessions" {
			code, at = CodeSessionLive, ""
		}
		_, err := Adopt(in, "work", SlotOptions{})
		wantCode(t, err, code, at)
		if err == nil || !strings.Contains(err.Error(), path) {
			t.Errorf("the error does not name %s: %v", path, err)
		}
		if l, err := os.Lstat(filepath.Join(in.Home, ".claude")); err != nil || !l.IsDir() {
			t.Errorf("~/.claude = %v, %v", l, err)
		}
		_, err = MoveSession(in, "default:s-1", "b", MoveOptions{})
		wantCode(t, err, code, at)
	}
}

// ~/.claude is another link after every switch, also between two looks of one operation.
func TestFollowerDuringSwitches(t *testing.T) {
	for name, gap := range map[string]bool{"renamed over": false, "removed and made": true} {
		t.Run(name, func(t *testing.T) {
			t.Parallel()
			followerDuringSwitches(t, gap)
		})
	}
}

func followerDuringSwitches(t *testing.T, gap bool) {
	in := machine(t, ".claude-work/.claude.json", "{}", ".claude-job/.claude.json", "{}", ".claude", "->.claude-work", ".claude-aa", "->.claude")
	path := func(p string) string { return filepath.Join(in.Home, p) }
	stop, stopped := make(chan struct{}), make(chan error)
	go func() {
		for i := 0; ; i++ {
			select {
			case <-stop:
				stopped <- nil
				return
			default:
			}
			err := os.Symlink(path([]string{".claude-job", ".claude-work"}[i%2]), path("next"))
			if err == nil && gap { // as on Windows
				err = os.Remove(path(".claude"))
			}
			if err == nil {
				err = os.Rename(path("next"), path(".claude"))
			}
			if err != nil {
				<-stop
				stopped <- err
				return
			}
		}
	}()
	rounds := 50
	if os.Getenv("MULTIACCOUNT_LONG") != "" {
		rounds = 5000
	}
	for i := 0; i < rounds && !t.Failed(); i++ {
		d, err := Detect(in, DetectOptions{NoLogins: true})
		if err != nil {
			t.Error(err)
			break
		}
		as, err := SelectAccounts(in, []string{"aa"}, DetectOptions{NoLogins: true})
		var e *Error
		// it leads nowhere just then; macOS can also fail to look through a link in the moment that another one is renamed over it
		if (gap || runtime.GOOS == "darwin") && asError(err, &e) && e.Code == CodeAccountUnavailable {
			err = nil
		}
		if err != nil {
			t.Error(err)
			break
		}
		if i := slices.IndexFunc(append(d.Accounts, as...), func(a DetectedAccount) bool { return a.Name == "aa" || a.ConfigDir == path(".claude-aa") }); i >= 0 {
			t.Errorf("a name that follows ~/.claude stands for an account: %+v", append(d.Accounts, as...)[i])
		}
	}
	close(stop)
	if err := <-stopped; err != nil {
		t.Error(err)
	}
}

// The path of what is not known, which the shared cases leave out of warnings.
func TestMarkerUnknownPath(t *testing.T) {
	in := Inputs{Cwd: "/home/p/a/b/c", Home: "/home/p", Platform: PlatformLinux, Clock: FixedClock(time.Unix(0, 0))}
	mem := NewMemFS(PlatformLinux, false, time.Unix(0, 0))
	marker := MemEntry{Type: TypeFile, Denied: true}
	if err := mem.Load(map[string]MemEntry{"/home/p/a/b/c": {Type: TypeDir}, "/home/p/a/" + MarkerFileName: marker, "/home/p/a/b/" + MarkerFileName: marker,
		"/home/p/.claude.json": {Type: TypeFile}, "/home/p/.claude-work/.claude.json": {Type: TypeFile}}); err != nil {
		t.Fatal(err)
	}
	in.FS = mem
	r, err := LaunchEnv(in, ResolveOptions{})
	if err != nil || len(r.Warnings) != 1 || r.Warnings[0].Code != WarnMarkerUnknown || r.Warnings[0].Path != "/home/p/a/b/"+MarkerFileName {
		t.Errorf("LaunchEnv = %+v, %v", r, err)
	}
}

// switchingFS has another link at ~/.claude at every look, as when each switch falls between two of them.
// With gap it is not there when it is looked at, as between the two steps of a switch on Windows.
type switchingFS struct {
	FS
	looks uint64
	gap   bool
}

func (s *switchingFS) Lstat(path string) (FileInfo, error) {
	fi, err := s.FS.Lstat(path)
	if fold(filepath.Base(path)) == ".claude" {
		if s.looks++; s.gap {
			return FileInfo{}, &FSError{Op: "lstat", Path: path, Err: ENOENT}
		}
		fi.Ino = 1_000_000 + s.looks
	}
	return fi, err
}

func TestFollowerIsKnownByItsName(t *testing.T) {
	for platform, target := range map[string]string{PlatformLinux: "/home/p/.claude", PlatformDarwin: "/home/p/.Claude"} {
		mem := NewMemFS(platform, platform == PlatformDarwin, time.Unix(0, 0))
		if err := mem.Load(map[string]MemEntry{"/home/p/.claude-work/.claude.json": {Type: TypeFile}, "/home/p/.claude": {Type: TypeSymlink, Target: "/home/p/.claude-work"},
			"/home/p/.claude-aa": {Type: TypeSymlink, Target: target}}); err != nil {
			t.Fatal(err)
		}
		for _, gap := range []bool{false, true} {
			in := Inputs{Cwd: "/home/p", Home: "/home/p", Platform: platform, CaseInsensitive: platform == PlatformDarwin, FS: &switchingFS{FS: mem, gap: gap}, Clock: FixedClock(time.Unix(0, 0))}
			d, err := Detect(in, DetectOptions{})
			if err != nil {
				t.Fatal(err)
			}
			if ok, _ := names(d); !slices.Equal(ok, []string{"work"}) || !slices.Contains(d.Accounts[0].Aliases, "aa") && !gap {
				t.Errorf("%s, gap %v: accounts %+v", platform, gap, d.Accounts)
			}
		}
	}
}

// A directory of the old copy that cannot be written to, as `sudo claude` can leave it.
func TestOldCopyThatCannotBeRemoved(t *testing.T) {
	entries := []string{".claude-a/projects/P/s-1.jsonl", "1\n2\n", ".claude-a/tasks/s-1/a", "new", ".claude-b/projects/P/s-1.jsonl", "1\n",
		".claude-b/tasks/s-1/a", "old", ".claude-b/tasks/s-1/m/f", "old"}
	lock := func(in Inputs, dir string) func() {
		dir = filepath.Join(in.Home, dir)
		close000(t, dir)
		if err := os.Chmod(dir, 0o555); err != nil {
			t.Fatal(err)
		}
		return func() { _ = os.Chmod(dir, 0o755) }
	}
	in := machine(t, entries...)
	open := lock(in, ".claude-b/tasks/s-1/m")
	if _, err := MoveSession(in, "a:s-1", "b", MoveOptions{}); err != nil {
		t.Fatal(err)
	}
	left, _ := filepath.Glob(filepath.Join(in.Home, ".claude-b/tasks/s-1.old.*"))
	if len(left) != 1 {
		t.Fatalf("left over: %v", left)
	}
	t.Cleanup(func() { _ = os.Chmod(filepath.Join(left[0], "m"), 0o755) })
	open()
	now := everything(t, filepath.Join(in.Home, ".claude-b"))
	if now[filepath.Join(in.Home, ".claude-b/tasks/s-1/a")] != "new" || now[filepath.Join(in.Home, ".claude-b/projects/P/s-1.jsonl")] != "1\n2\n" {
		t.Errorf("the destination holds %v", now)
	}
	if es, err := LocateSession(in, "s-1", "b"); err != nil || len(es) != 1 {
		t.Errorf("LocateSession = %+v, %v", es, err)
	}

	in = machine(t, entries...)
	before := everything(t, filepath.Join(in.Home, ".claude-b"))
	if err := os.RemoveAll(filepath.Join(in.Home, ".claude-a/tasks")); err != nil {
		t.Fatal(err)
	}
	open = lock(in, ".claude-b/tasks")
	_, err := MoveSession(in, "a:s-1", "b", MoveOptions{})
	open()
	wantCode(t, err, CodeIOError, filepath.Join(in.Home, ".claude-b/tasks/s-1"))
	if now := everything(t, filepath.Join(in.Home, ".claude-b")); !sameTree(before, now) {
		t.Errorf("%v\nis now %v", before, now)
	}
}

// failsAt fails one operation on one path, from the given time on that it is asked for.
type failsAt struct {
	FS
	op, path string
	after    int
}

func (f *failsAt) check(op, path string) error {
	if op == f.op && path == f.path {
		if f.after--; f.after < 0 {
			return fsErr(op, path, EACCES)
		}
	}
	return nil
}

func (f *failsAt) Lstat(p string) (FileInfo, error) {
	if err := f.check("lstat", p); err != nil {
		return FileInfo{}, err
	}
	return f.FS.Lstat(p)
}

func (f *failsAt) Stat(p string) (FileInfo, error) {
	if err := f.check("stat", p); err != nil {
		return FileInfo{}, err
	}
	return f.FS.Stat(p)
}

func (f *failsAt) Readlink(p string) (string, error) {
	if err := f.check("readlink", p); err != nil {
		return "", err
	}
	return f.FS.Readlink(p)
}

// Taking a name away with something that cannot be looked at: it fails and changes nothing, or it is done.
func TestAliasWithWhatCannotBeLookedAt(t *testing.T) {
	t.Parallel()
	const homes, id = "/home/p/.local/share/claude-code-multi-account/homes/", "h.aaaaaaaaaaaa"
	const job, zed, slot = "/home/p/.claude-job", "/home/p/.claude-zed", "/home/p/.claude"
	link := func(to string) MemEntry { return MemEntry{Type: TypeSymlink, Target: to} }
	refused := map[string]int{}
	for _, where := range [][2]string{{"readlink", zed}, {"lstat", zed}, {"readlink", slot}, {"lstat", slot}, {"lstat", job}, {"stat", "/home/p/.local/share/claude-code-multi-account"}} {
		for _, how := range [][2]bool{{false, true}, {true, true}, {false, false}} {
			rename, through := how[0], how[1]
			for after := range 12 {
				mem := NewMemFS(PlatformLinux, false, time.Unix(0, 0))
				if err := mem.Load(map[string]MemEntry{homes + id + "/.claude.json": {Type: TypeFile}, job: link(homes + id), "/home/p/.claude-work": link(homes + id), zed: link(job), slot: link("/home/p/.claude-work")}); err != nil {
					t.Fatal(err)
				}
				if !through {
					if err := mem.Unlink(zed); err != nil {
						t.Fatal(err)
					}
				}
				f := &failsAt{FS: mem, op: where[0], path: where[1], after: after}
				in := Inputs{Env: map[string]string{}, Cwd: "/home/p", Home: "/home/p", Platform: PlatformLinux, FS: f, Clock: FixedClock(time.Unix(0, 0))}
				var err error
				if rename {
					_, err = RenameAlias(in, "job", "new")
				} else {
					_, err = RemoveAlias(in, "job", AliasOptions{})
				}
				var e *Error
				_, there := mem.Lstat(job)
				if err == nil && !through {
					if there == nil {
						t.Errorf("%v after %d: done, and the name is still there", where, after)
					}
					continue
				}
				if !asError(err, &e) { // ~/.claude-zed goes through it, so it is never done
					t.Fatalf("%v after %d, rename %v: %v", where, after, rename, err)
				}
				if e.Code == CodeIOError && e.Path == where[1] {
					refused[where[0]+where[1]]++
				}
				if there != nil {
					t.Errorf("%v after %d: the name is gone: %v", where, after, there)
				}
			}
		}
	}
	for _, want := range []string{"readlink" + zed, "lstat" + zed, "readlink" + slot, "lstat" + slot, "stat/home/p/.local/share/claude-code-multi-account"} {
		if refused[want] == 0 {
			t.Errorf("never refused for %s: %v", want, refused)
		}
	}
}
