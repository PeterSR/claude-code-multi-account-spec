//go:build !windows

package multiaccount

import (
	"encoding/json"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"
)

// waiting is a file system on which something else happens while an operation waits for its lock.
type waiting struct {
	FS
	meanwhile func(lock string)
}

func (f *waiting) Mkdir(p string, m uint32) error {
	if strings.HasSuffix(p, ".lock") && f.meanwhile != nil {
		f.meanwhile(p)
	}
	return f.FS.Mkdir(p, m)
}

const (
	hp    = "/home/p"
	home1 = hp + "/.local/share/claude-code-multi-account/homes/h.000000000001"
	home2 = hp + "/.local/share/claude-code-multi-account/homes/h.000000000002"
	home3 = hp + "/.local/share/claude-code-multi-account/homes/h.000000000003"
)

func signedIn(n int) MemEntry {
	return text(fmt.Sprintf(`{"oauthAccount":{"accountUuid":"%[1]s","organizationUuid":"%[1]s"}}`, uuidOf(n)))
}

func uuidOf(n int) string { return fmt.Sprintf("00000000-0000-4000-8000-%012d", n) }

func link(to string) MemEntry { return MemEntry{Type: TypeSymlink, Target: to} }

func inMemory(t *testing.T, platform string, entries map[string]MemEntry) (Inputs, *MemFS) {
	t.Helper()
	mem := NewMemFS(platform, false, time.Unix(0, 0))
	if err := mem.Load(entries); err != nil {
		t.Fatal(err)
	}
	return Inputs{Env: map[string]string{}, Cwd: hp, Home: hp, Platform: platform, FS: mem, Clock: FixedClock(time.Unix(0, 0))}, mem
}

func threeHomes() map[string]MemEntry {
	return map[string]MemEntry{
		home1 + "/.claude.json": signedIn(1), home2 + "/.claude.json": signedIn(2), home3 + "/.claude.json": signedIn(3),
		hp + "/.claude-work": link(home1), hp + "/.claude-job": link(home1), hp + "/.claude-two": link(home2), hp + "/.claude-three": link(home3),
	}
}

// An operation decides on what it sees once it has the lock, not on what it saw before it waited for it.
func TestLooksAgainUnderTheLock(t *testing.T) {
	must := func(err error) {
		t.Helper()
		if err != nil {
			t.Errorf("meanwhile: %v", err)
		}
	}
	names := func(in Inputs, ref string) string {
		homes, err := Homes(in)
		if err != nil {
			t.Fatal(err)
		}
		for _, h := range homes {
			if h.ConfigDir == ref {
				return strings.Join(h.Aliases, " ")
			}
		}
		return "none"
	}
	jobToTwo := func(in Inputs) {
		_, err := RemoveAlias(in, "job", AliasOptions{})
		must(err)
		_, err = AddAlias(in, "two", "job", AliasOptions{})
		must(err)
	}
	specOf := func(in Inputs, ref string) string {
		d, err := SpecFile(in, ref)
		must(err)
		b, _ := json.Marshal(d)
		return string(b)
	}
	signIn := func(in Inputs) { // somebody else signs in at home 1
		must(in.FS.Unlink(home1 + "/.claude.json"))
		must(in.FS.(*MemFS).Load(map[string]MemEntry{home1 + "/.claude.json": signedIn(3)}))
	}
	until := time.Unix(1000, 0)
	limitsAt := func(in Inputs, n int) string {
		w := newWorld(in)
		b, _ := w.readFile(OSDirs(in).State + "/limits/" + uuidOf(n) + "." + uuidOf(n) + ".json")
		return fmt.Sprint(strings.Count(string(b), `"window"`))
	}
	slotted := func(m map[string]MemEntry) map[string]MemEntry {
		m[hp+"/.claude"], m[hp+"/.claude.json"] = link(home1), link(home1+"/.claude.json")
		return m
	}
	for name, c := range map[string]struct {
		has       map[string]MemEntry
		meanwhile func(Inputs)
		run       func(Inputs) error
		code      string
		check     func(Inputs) string
		want      string
	}{
		"adopt": {
			map[string]MemEntry{hp + "/.claude/projects/P/s.jsonl": text("1"), hp + "/.claude.json": signedIn(1)},
			func(in Inputs) {
				in.HomeID = func() string { return "h.000000000001" }
				_, err := Adopt(in, "first", SlotOptions{})
				must(err)
			},
			func(in Inputs) error {
				in.HomeID = func() string { return "h.000000000002" }
				_, err := Adopt(in, "second", SlotOptions{})
				return err
			},
			CodeSlotState,
			func(in Inputs) string {
				s, _ := Slot(in)
				b, _ := newWorld(in).readFile(home1 + "/.claude.json")
				return s.State + " " + *cmpOr(s.Name, "none") + " " + string(b)
			},
			"managed first " + signedIn(1).Content,
		},
		"activate, with a session in the account that is in the slot by now": {
			func() map[string]MemEntry {
				m := slotted(threeHomes())
				m[home3+"/sessions/12.json"] = MemEntry{Type: TypeFile, Unreadable: true} // a session nobody can rule out
				return m
			}(),
			func(in Inputs) { _, err := Activate(in, "three", SlotOptions{}); must(err) },
			func(in Inputs) error { _, err := Activate(in, "two", SlotOptions{}); return err },
			CodeSessionLive,
			func(in Inputs) string { s, _ := Slot(in); return *cmpOr(s.Name, "none") }, "three",
		},
		"activate, by a name that leads elsewhere by now": {
			slotted(threeHomes()), jobToTwo,
			func(in Inputs) error { _, err := Activate(in, "job", SlotOptions{}); return err },
			"", func(in Inputs) string { l, _ := in.FS.Readlink(hp + "/.claude"); return l }, home2,
		},
		"removeAlias, two of the last two": {
			threeHomes(), func(in Inputs) { _, err := RemoveAlias(in, "work", AliasOptions{}); must(err) },
			func(in Inputs) error { _, err := RemoveAlias(in, "job", AliasOptions{}); return err },
			CodeLastAlias, func(in Inputs) string { return names(in, home1) }, "job",
		},
		"renameAlias, twice the same": {
			threeHomes(), func(in Inputs) { _, err := RenameAlias(in, "job", "one"); must(err) },
			func(in Inputs) error { _, err := RenameAlias(in, "job", "other"); return err },
			CodeAccountNotFound, func(in Inputs) string { return names(in, home1) }, "one work",
		},
		"addAlias": {
			threeHomes(), jobToTwo, func(in Inputs) error { _, err := AddAlias(in, "job", "new", AliasOptions{}); return err },
			"", func(in Inputs) string { return names(in, home1) + ", " + names(in, home2) }, "work, job new two",
		},
		"claim": {
			threeHomes(), func(in Inputs) { _, err := Claim(in, "two", "/srv/x"); must(err) },
			func(in Inputs) error { _, err := Claim(in, "work", "/srv/x"); return err },
			CodeClaimConflict, func(in Inputs) string { return specOf(in, "work") }, "null",
		},
		"claim, by a name that leads elsewhere by now": {
			threeHomes(), jobToTwo, func(in Inputs) error { _, err := Claim(in, "job", "/srv/x"); return err },
			"", func(in Inputs) string { return specOf(in, "work") + specOf(in, "two") }, `null{"directories":["/srv/x"],"version":1}`,
		},
		"unclaim": {
			func() map[string]MemEntry {
				m := threeHomes()
				m[home1+"/"+SpecFileName], m[home2+"/"+SpecFileName] = text(`{"version":1,"directories":["/srv/x"]}`), text(`{"version":1,"directories":["/srv/x"]}`)
				return m
			}(),
			jobToTwo, func(in Inputs) error { _, err := Unclaim(in, "job", "/srv/x"); return err },
			"", func(in Inputs) string { return specOf(in, "work") + specOf(in, "two") }, `{"directories":["/srv/x"],"version":1}{"directories":[],"version":1}`,
		},
		"updateSpecFile": {
			threeHomes(), jobToTwo, func(in Inputs) error { _, err := UpdateSpecFile(in, "job", map[string]any{"label": "x"}); return err },
			"", func(in Inputs) string { return specOf(in, "work") + specOf(in, "two") }, `null{"label":"x","version":1}`,
		},
		"confirmLogin": {
			threeHomes(), signIn, func(in Inputs) error {
				res, err := ConfirmLogin(in, "work")
				if err == nil && res.Login.AccountUUID != uuidOf(3) {
					t.Errorf("confirmed %v", res.Login)
				}
				return err
			},
			"", func(in Inputs) string { return specOf(in, "work") }, `{"login":{"accountUuid":"` + uuidOf(3) + `","organizationUuid":"` + uuidOf(3) + `"},"version":1}`,
		},
		"markLimited": {
			threeHomes(), signIn, func(in Inputs) error {
				_, err := MarkLimited(in, "work", LimitEntry{Window: "w", Until: until})
				return err
			},
			"", func(in Inputs) string { return limitsAt(in, 1) + limitsAt(in, 3) }, "01",
		},
		"clearLimited": {
			threeHomes(), func(in Inputs) {
				_, err := MarkLimited(in, "three", LimitEntry{Window: "w", Until: until})
				must(err)
				signIn(in)
			},
			func(in Inputs) error {
				if _, err := MarkLimited(Inputs{Home: in.Home, Platform: in.Platform, Clock: in.Clock, FS: in.FS.(*waiting).FS}, "work", LimitEntry{Window: "w", Until: until}); err != nil {
					return err
				}
				_, err := ClearLimited(in, "work", "w", nil)
				return err
			},
			"", func(in Inputs) string { return limitsAt(in, 1) + limitsAt(in, 3) }, "10",
		},
	} {
		t.Run(name, func(t *testing.T) {
			plain, mem := inMemory(t, PlatformLinux, c.has)
			f := &waiting{FS: mem}
			f.meanwhile = func(string) { f.meanwhile = nil; c.meanwhile(plain) }
			in := plain
			in.FS = f
			err := c.run(in)
			var e *Error
			if asError(err, &e) != (c.code != "") || e != nil && e.Code != c.code || e == nil && err != nil {
				t.Errorf("error = %v, want %q", err, c.code)
			}
			if f.meanwhile != nil {
				t.Error("no lock was taken")
			}
			if got := c.check(plain); got != c.want {
				t.Errorf("%s, want %s", got, c.want)
			}
			noLocks(t, mem)
		})
	}
}

func noLocks(t *testing.T, mem FS) {
	t.Helper()
	for p := range held(mem, hp) {
		if strings.HasSuffix(p, ".lock") || strings.Contains(p, ".tmp.") {
			t.Errorf("left over: %s", p)
		}
	}
}

func cmpOr(s *string, or string) *string {
	if s == nil {
		return &or
	}
	return s
}

// A reference that leads to another home at every look ends as a lock that cannot be had.
func TestNeverTheRightLock(t *testing.T) {
	plain, mem := inMemory(t, PlatformLinux, threeHomes())
	n := 0
	in := plain
	in.FS = &waiting{FS: mem, meanwhile: func(string) {
		n++
		to := []string{"two", "work"}[(n+1)%2]
		if _, err := RemoveAlias(plain, "job", AliasOptions{}); err != nil {
			t.Fatal(err)
		}
		if _, err := AddAlias(plain, to, "job", AliasOptions{}); err != nil {
			t.Fatal(err)
		}
	}}
	_, err := Claim(in, "job", "/srv/x")
	var e *Error
	if !asError(err, &e) || e.Code != CodeLockBusy || !strings.HasSuffix(e.Path, SpecFileName+".lock") || n > 20 {
		t.Errorf("error = %v after %d times", err, n)
	}
	noLocks(t, mem)
}

// Two that adopt at the same time: one does it, the other is told, and nothing is lost.
func TestAdoptTwiceAtOnce(t *testing.T) {
	t.Parallel()
	for range 20 {
		in := machine(t, ".claude/projects/P/s.jsonl", "1", ".claude.json", signedIn(1).Content)
		in.LockWait = 5 * time.Second
		errs := make([]error, 2)
		var both sync.WaitGroup
		for i := range errs {
			both.Go(func() { _, errs[i] = Adopt(in, []string{"one", "two"}[i], SlotOptions{}) })
		}
		both.Wait()
		if errs[0] != nil {
			errs[0], errs[1] = errs[1], errs[0]
		}
		if errs[0] != nil {
			t.Fatal(errs)
		}
		var e *Error // of the slot as it is now, or as it was in the middle of the other one
		if !asError(errs[1], &e) {
			t.Errorf("both adopted: %v", errs)
		}
		if s, err := Slot(in); err != nil || s.State != SlotManaged {
			t.Errorf("slot = %+v, %v", s, err)
		}
		for p, want := range map[string]string{".claude.json": signedIn(1).Content, ".claude/projects/P/s.jsonl": "1"} {
			if b, err := os.ReadFile(filepath.Join(in.Home, p)); string(b) != want {
				t.Errorf("%s = %q, %v", p, b, err)
			}
		}
	}
}

// breaks fails one changing operation, the n-th, or with rest also every later one.
type breaks struct {
	FS
	n      int
	rest   bool
	failed bool
	at     func()
}

func (f *breaks) change(op, p string) error {
	if strings.HasSuffix(p, ".lock") {
		return nil
	}
	if f.n--; f.n == 0 || f.failed && f.rest {
		if f.at != nil && !f.failed {
			f.at()
		}
		f.failed = true
		return fsErr(op, p, EIO)
	}
	return nil
}

func (f *breaks) Mkdir(p string, m uint32) error {
	if err := f.change("mkdir", p); err != nil {
		return err
	}
	return f.FS.Mkdir(p, m)
}

func (f *breaks) Rename(a, b string) error {
	if err := f.change("rename", a); err != nil {
		return err
	}
	return f.FS.Rename(a, b)
}

func (f *breaks) Symlink(to, p string, k LinkKind) error {
	if err := f.change("symlink", p); err != nil {
		return err
	}
	return f.FS.Symlink(to, p, k)
}

func (f *breaks) Unlink(p string) error {
	if err := f.change("unlink", p); err != nil {
		return err
	}
	return f.FS.Unlink(p)
}

func (f *breaks) Rmdir(p string) error {
	if err := f.change("rmdir", p); err != nil {
		return err
	}
	return f.FS.Rmdir(p)
}

// Activate switches both links or none, or says which one is wrong.
func TestActivateThatStops(t *testing.T) {
	for _, platform := range []string{PlatformLinux, PlatformWin32} {
		p := func(s string) string { return s }
		if platform == PlatformWin32 {
			p = func(s string) string {
				s = strings.ReplaceAll(s, "/.local/share/", "/AppData/Local/")
				return "C:" + strings.ReplaceAll(s, "/", `\`)
			}
		}
		kind := MemEntry{Type: TypeSymlink}
		if platform == PlatformWin32 {
			kind.Type = TypeJunction
		}
		to := func(s string) MemEntry { e := kind; e.Target = p(s); return e }
		l, j := p(hp+"/.claude"), p(hp+"/.claude.json")
		was := map[string]string{l: p(home1), j: p(home1 + "/.claude.json")}
		for _, rest := range []bool{false, true} {
			for n := 1; ; n++ {
				in, mem := inMemory(t, platform, map[string]MemEntry{
					p(home1 + "/.claude.json"): signedIn(1), p(home2 + "/.claude.json"): signedIn(2), p(hp + "/.claude-one"): to(home1), p(hp + "/.claude-two"): to(home2),
					l: to(home1), j: {Type: TypeSymlink, Target: p(home1 + "/.claude.json")},
				})
				in.Home, in.Cwd = p(hp), p(hp)
				f := &breaks{FS: mem, n: n, rest: rest}
				in.FS = f
				_, err := Activate(in, "two", SlotOptions{})
				if !f.failed {
					if err != nil || n < 4 {
						t.Fatalf("%s, %d: %v", platform, n, err)
					}
					break
				}
				if err == nil {
					t.Fatalf("%s, %d: no error", platform, n)
				}
				for at, target := range was {
					now, lerr := mem.Readlink(at)
					if now == target {
						continue
					}
					if lerr != nil {
						now = "nothing"
					}
					if !rest {
						t.Errorf("%s, %d: %s leads to %s: %v", platform, n, at, now, err)
					}
					var e *Error
					if !asError(err, &e) || e.Code != CodeIOError || !strings.Contains(e.Message, at) || !strings.Contains(e.Message, target) {
						t.Errorf("%s, %d: %s leads to %s, and the error does not say it: %v", platform, n, at, now, err)
					}
				}
				if !rest {
					names, err := mem.ReadDir(p(hp))
					if err != nil || slices.ContainsFunc(names, func(s string) bool { return strings.Contains(s, ".tmp.") }) {
						t.Errorf("%s, %d: left over: %v, %v", platform, n, names, err)
					}
				}
			}
		}
	}
}

// What somebody else has put at ~/.claude.json meanwhile is not replaced when the first link goes back.
func TestActivateLeavesWhatOthersMade(t *testing.T) {
	m := threeHomes()
	m[hp+"/.claude"], m[hp+"/.claude.json"] = link(home1), link(home1+"/.claude.json")
	in, mem := inMemory(t, PlatformLinux, m)
	in.FS = &breaks{FS: mem, n: 3, at: func() { // the new ~/.claude
		if err := mem.Unlink(hp + "/.claude.json"); err != nil {
			t.Error(err)
		}
		if err := mem.Load(map[string]MemEntry{hp + "/.claude.json": text("theirs")}); err != nil {
			t.Error(err)
		}
	}}
	_, err := Activate(in, "two", SlotOptions{})
	wantCode(t, err, CodeIOError, hp+"/.claude.json")
	if b, _ := newWorld(in).readFile(hp + "/.claude.json"); string(b) != "theirs" {
		t.Errorf("~/.claude.json = %q", b)
	}
}

// Adopt that cannot go back says where the data is. What others made meanwhile stays.
func TestAdoptThatStops(t *testing.T) {
	t.Parallel()
	const config, line = `{"projects":{}}`, "1"
	for _, has := range []map[string]MemEntry{
		{hp + "/.claude/projects/P/s.jsonl": text(line), hp + "/.claude.json": text(config)},
		{hp + "/.claude.json": text(config)},
	} {
		for _, made := range []string{"", hp + "/.claude", hp + "/.claude.json"} {
			for _, rest := range []bool{false, true} {
				for n := 1; ; n++ {
					in, mem := inMemory(t, PlatformLinux, has)
					in.HomeID = func() string { return "h.000000000001" }
					f := &breaks{FS: mem, n: n, rest: rest}
					theirs := false
					f.at = func() {
						fi, err := mem.Lstat(made)
						if err == nil && fi.Type.IsLink() { // the one that was just made
							err = mem.Unlink(made)
							if err != nil {
								t.Error(err)
							}
							_, err = mem.Lstat(made)
						}
						if made != "" && err != nil {
							theirs = true
							if err := mem.Load(map[string]MemEntry{made: text("theirs")}); err != nil {
								t.Error(err)
							}
						}
					}
					in.FS = f
					_, err := Adopt(in, "work", SlotOptions{})
					if !f.failed {
						if err != nil || n < 6 {
							t.Fatalf("%d: %v", n, err)
						}
						break
					}
					if err == nil {
						t.Fatalf("%d: no error", n)
					}
					after := held(mem, "")
					if theirs && after[strings.TrimPrefix(made, "/")] != "=theirs" {
						t.Errorf("%d: %s of somebody else is gone: %v", n, made, err)
					}
					first := ""
					for p, e := range has {
						if after[strings.TrimPrefix(p, "/")] == "="+e.Content {
							continue
						}
						if !rest && !theirs {
							t.Errorf("%d: %s did not go back: %v", n, p, err)
						}
						now, where := "", ""
						for q, c := range after {
							if c == "="+e.Content {
								now, where = "/"+q, "/"+q
							}
						}
						if p != hp+"/.claude.json" { // the directory is named, not what is in it
							where = home1
							first = where
						} else if first == "" {
							first = where
						}
						var e *Error
						if now == "" || !asError(err, &e) || e.Code != CodeIOError || !strings.Contains(e.Message, where) {
							t.Errorf("%d: %s is at %q, and the error does not say it: %v", n, p, now, err)
						}
					}
					var e *Error
					if first != "" && (!asError(err, &e) || e.Path != first) {
						t.Errorf("%d: the path is %v, want %s", n, err, first)
					}
				}
			}
		}
	}
}

// A lock that cannot be removed does not make a failure of what was done.
func TestLockThatStays(t *testing.T) {
	in, mem := inMemory(t, PlatformLinux, threeHomes())
	in.FS = &lockStays{mem}
	if _, err := Create(in, "new"); err != nil {
		t.Error(err)
	}
	if _, err := Claim(in, "work", "/srv/x"); err != nil {
		t.Error(err)
	}
	if _, err := RemoveAlias(in, "job", AliasOptions{}); err != nil {
		t.Error(err)
	}
	_, err := Claim(in, "work", "/srv/y")
	wantCode(t, err, CodeLockBusy, home1+"/"+SpecFileName+".lock")
}

type lockStays struct{ FS }

func (f *lockStays) Rmdir(p string) error {
	if strings.HasSuffix(p, ".lock") {
		return fsErr("rmdir", p, EACCES)
	}
	return f.FS.Rmdir(p)
}

// A socket is no regular file.
func TestSocketIsNoFile(t *testing.T) {
	in := machine(t, ".claude-a/projects/P/s-1.jsonl", "1", ".claude-a/tasks/s-1/a", "a", ".claude-b/.claude.json", "{}")
	short, err := os.MkdirTemp("", "s") // the path of a socket has to be short
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(short)
	s, err := net.Listen("unix", short+"/s")
	if err != nil {
		t.Skip(err)
	}
	defer s.Close()
	if err := os.Rename(short+"/s", filepath.Join(in.Home, ".claude-a/tasks/s-1/socket")); err != nil {
		t.Skip(err) // another file system
	}
	if fi, err := in.FS.Stat(filepath.Join(in.Home, ".claude-a/tasks/s-1/socket")); err != nil || fi.Type != TypeDevice {
		t.Errorf("a socket is %v, %v", fi.Type, err)
	}
	res, err := HandoverSession(in, "s-1", "a", "b", HandoverOptions{})
	if err != nil || !slices.Equal(res.Skipped, []string{"tasks/s-1/socket"}) || len(res.Copied) != 2 {
		t.Errorf("%+v, %v", res, err)
	}
}

// What is there is EEXIST, also where nothing can be made.
func TestMemFSExistsBeforePermission(t *testing.T) {
	mem := NewMemFS(PlatformLinux, false, time.Unix(0, 0))
	if err := mem.Load(map[string]MemEntry{"/d": {Type: TypeDir, Unwritable: true}, "/d/f": text("")}); err != nil {
		t.Fatal(err)
	}
	for name, want := range map[string]Errno{"/d/f": EEXIST, "/d/g": EACCES} {
		if _, err := mem.Open(name, OpenCreateExcl, 0o600); ErrnoOf(err) != want {
			t.Errorf("open %s: %v, want %s", name, err, want)
		}
	}
}
