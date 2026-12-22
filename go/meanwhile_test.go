//go:build !windows

package multiaccount

import (
	"os"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"
)

// meanwhile is a file system on which something else happens right before the n-th call.
type meanwhile struct {
	FS
	calls, n int
	at       string
	do       func()
}

func (f *meanwhile) call(op, p string) FS {
	if f.calls++; f.calls == f.n {
		f.at = op + " " + p
		f.do()
	}
	return f.FS
}

func (f *meanwhile) Lstat(p string) (FileInfo, error)   { return f.call("lstat", p).Lstat(p) }
func (f *meanwhile) Stat(p string) (FileInfo, error)    { return f.call("stat", p).Stat(p) }
func (f *meanwhile) Readlink(p string) (string, error)  { return f.call("readlink", p).Readlink(p) }
func (f *meanwhile) ReadDir(p string) ([]string, error) { return f.call("readdir", p).ReadDir(p) }
func (f *meanwhile) Realpath(p string) (string, error)  { return f.call("realpath", p).Realpath(p) }
func (f *meanwhile) Mkdir(p string, m uint32) error     { return f.call("mkdir", p).Mkdir(p, m) }
func (f *meanwhile) Rename(a, b string) error           { return f.call("rename", a).Rename(a, b) }
func (f *meanwhile) Symlink(t, p string, k LinkKind) error {
	return f.call("symlink", p).Symlink(t, p, k)
}
func (f *meanwhile) Unlink(p string) error { return f.call("unlink", p).Unlink(p) }
func (f *meanwhile) Rmdir(p string) error  { return f.call("rmdir", p).Rmdir(p) }
func (f *meanwhile) Open(p string, flags OpenFlag, m uint32) (File, error) {
	return f.call("open", p).Open(p, flags, m)
}

type action func(Inputs) error

// outcome is what two operations left behind and what each of them said.
type outcome struct {
	tree        map[string]string
	first, then string
}

func said(err error) string {
	var e *Error
	if asError(err, &e) {
		return e.Code
	}
	if err != nil {
		return err.Error()
	}
	return "ok"
}

// atEveryCall runs b in the middle of a, once for each call to the file system that a makes, and gives check what came of
// it, with the results of one after the other. late is how much later the clock of b is.
func atEveryCall(t *testing.T, has map[string]MemEntry, a, b action, late time.Duration, check func(at string, got, ab, ba outcome, onlyA, onlyB map[string]string)) {
	t.Helper()
	start := func() *MemFS { _, mem := inMemory(t, PlatformLinux, has); return mem }
	side := func(fs FS, who string, late time.Duration) Inputs {
		return Inputs{Env: map[string]string{}, Cwd: hp, Home: hp, Platform: PlatformLinux, FS: fs, Clock: FixedClock(time.Unix(0, 0).Add(late)),
			TempSuffix: func() string { return "1." + strings.Repeat(who, 12) }, HomeID: func() string { return "h." + strings.Repeat(who, 12) }}
	}
	var ab, ba outcome
	mem := start()
	ab.first = said(a(side(mem, "a", 0)))
	onlyA := held(mem, hp)
	ab.then = said(b(side(mem, "b", late)))
	ab.tree = held(mem, hp)
	mem = start()
	ba.then = said(b(side(mem, "b", late)))
	onlyB := held(mem, hp)
	ba.first = said(a(side(mem, "a", 0)))
	ba.tree = held(mem, hp)
	for n := 1; ; n++ {
		mem := start()
		var got outcome
		f := &meanwhile{FS: mem, n: n, do: func() { got.then = said(b(side(mem, "b", late))) }}
		got.first = said(a(side(f, "a", 0)))
		if f.at == "" {
			if n < 10 {
				t.Fatalf("only %d calls", n)
			}
			return
		}
		got.tree = held(mem, hp)
		check(f.at, got, ab, ba, onlyA, onlyB)
	}
}

// While the slot is switched or adopted, a writer of default comes before or after, or one of the two is told to wait. The
// spec file of one account never gets what belongs to another. MULTIACCOUNT_LONG=1 takes every writer, else one of each kind.
func TestWritersOfDefaultDuringASwitch(t *testing.T) {
	slotted := threeHomes()
	slotted[hp+"/.claude"], slotted[hp+"/.claude.json"] = link(home1), link(home1+"/.claude.json")
	slotted[home1+"/"+SpecFileName], slotted[home2+"/"+SpecFileName] = text(`{"version":1,"directories":["/one"]}`), text(`{"version":1,"directories":["/two"]}`)
	plain := map[string]MemEntry{hp + "/.claude/.credentials.json": text("cred"), hp + "/.claude/" + SpecFileName: text(`{"version":1,"directories":["/one"]}`), hp + "/.claude.json": signedIn(7)}
	missing := map[string]MemEntry{hp + "/.claude.json": signedIn(7)}
	signedOut := threeHomes()
	signedOut[home1+"/.claude.json"], signedOut[home2+"/.claude.json"] = text("{}"), text("{}")
	signedOut[hp+"/.claude"], signedOut[hp+"/.claude.json"] = link(home1), link(home1+"/.claude.json")
	activate := func(in Inputs) error { _, err := Activate(in, "two", SlotOptions{}); return err }
	adopt := func(in Inputs) error { _, err := Adopt(in, "new", SlotOptions{}); return err }
	for name, writer := range map[string]action{
		"claim":   func(in Inputs) error { _, err := Claim(in, "default", "/x"); return err },
		"unclaim": func(in Inputs) error { _, err := Unclaim(in, "default", "/one"); return err },
		"updateSpecFile": func(in Inputs) error {
			_, err := UpdateSpecFile(in, "default", map[string]any{"label": "x"})
			return err
		},
		"confirmLogin": func(in Inputs) error { _, err := ConfirmLogin(in, "default"); return err },
		"markLimited": func(in Inputs) error {
			_, err := MarkLimited(in, "default", LimitEntry{Window: "w", Until: time.Unix(1000, 0)})
			return err
		},
	} {
		for kind, m := range map[string]struct {
			has    map[string]MemEntry
			change action
		}{"activate": {slotted, activate}, "activate, signed out": {signedOut, activate}, "adopt": {plain, adopt}, "adopt, no directory": {missing, adopt}} {
			if name == "markLimited" && strings.HasPrefix(kind, "adopt") {
				continue // of a login, so it is not in ~/.claude
			}
			if name != "markLimited" && kind == "activate, signed out" && os.Getenv("MULTIACCOUNT_LONG") == "" {
				continue // the same as with a login
			}
			if (name == "unclaim" || name == "updateSpecFile") && os.Getenv("MULTIACCOUNT_LONG") == "" {
				continue
			}
			t.Run(name+" and "+kind, func(t *testing.T) {
				t.Parallel()
				check := func(at string, got, ab, ba outcome, onlyA, onlyB map[string]string) {
					fits := func(o outcome) bool { return sameTree(got.tree, o.tree) && got.first == o.first && got.then == o.then }
					refused := got.first != "ok" && sameTree(got.tree, onlyB) || got.then != "ok" && sameTree(got.tree, onlyA)
					if !fits(ab) && !fits(ba) && !refused {
						t.Errorf("%s and %s, at %s: %+v", name, kind, at, got)
					}
					if got.first == CodeIOError || got.then == CodeIOError {
						t.Errorf("%s and %s, at %s: %s, %s", name, kind, at, got.first, got.then)
					}
				}
				atEveryCall(t, m.has, writer, m.change, 0, check)
				atEveryCall(t, m.has, m.change, writer, 0, check)
			})
		}
	}
}

// Of two that find the same stale lock one takes it over, and what both wrote is there.
func TestTakeoverTwiceAtOnce(t *testing.T) {
	t.Parallel()
	claim := func(dir string) action {
		return func(in Inputs) error { _, err := Claim(in, "work", dir); return err }
	}
	has := threeHomes()
	lock := home1 + "/" + SpecFileName + ".lock"
	has[lock] = MemEntry{Type: TypeDir, Mtime: time.Unix(-60, 0)}
	busy := 0
	atEveryCall(t, has, claim("/x"), claim("/y"), 0, func(at string, got, _, _ outcome, _, _ map[string]string) {
		spec := got.tree[strings.TrimPrefix(home1, hp+"/")+"/"+SpecFileName]
		for dir, said := range map[string]string{"/x": got.first, "/y": got.then} {
			if said != "ok" && said != CodeLockBusy {
				t.Errorf("at %s: %s", at, said)
			}
			if said == CodeLockBusy {
				busy++
			}
			if strings.Contains(spec, dir) != (said == "ok") {
				t.Errorf("at %s: %s for %s, and the file is %s", at, said, dir, spec)
			}
		}
		for p := range got.tree {
			if strings.Contains(p, ".lock") {
				t.Errorf("at %s: left over: %s", at, p)
			}
		}
	})
	if busy == 0 {
		t.Error("nobody was in the way")
	}
}

// At no moment do two have a lock, wherever the second one tries.
func TestLockIsForOne(t *testing.T) {
	const lock = hp + "/x.lock"
	for n := 1; ; n++ {
		in, mem := inMemory(t, PlatformLinux, map[string]MemEntry{lock: {Type: TypeDir, Mtime: time.Unix(-60, 0)}})
		var other error
		f := &meanwhile{FS: mem, n: n, do: func() { other = newWorld(in).tryLock(lock) }}
		mine := in
		mine.FS = f
		err := newWorld(mine).tryLock(lock)
		if f.at == "" {
			if n < 6 {
				t.Errorf("only %d calls", n)
			}
			return
		}
		if got := []string{said(err), said(other)}; !slices.Contains(got, "ok") || !slices.Contains(got, CodeLockBusy) {
			t.Errorf("at %s: %v", f.at, got)
		}
	}
}

// What another program does to the two places in the middle of an adopt is not moved and not replaced.
func TestAdoptWhileOthersWrite(t *testing.T) {
	t.Parallel()
	inner, config := hp+"/.claude/.claude.json", hp+"/.claude.json"
	has := map[string]MemEntry{hp + "/.claude/a": text("a"), config: signedIn(7)}
	adopt := func(in Inputs) error { _, err := Adopt(in, "one", SlotOptions{}); return err }
	atEveryCall(t, has, adopt, func(in Inputs) error {
		return in.FS.(*MemFS).Load(map[string]MemEntry{inner: text("theirs")})
	}, 0, func(at string, got, _, _ outcome, _, _ map[string]string) {
		n := map[string]int{}
		for _, c := range got.tree {
			n[c]++
		}
		if got.then == "ok" && n["=theirs"] != 1 || n["="+signedIn(7).Content] != 1 {
			t.Errorf("at %s: %+v", at, got)
		}
	})
	atEveryCall(t, has, adopt, func(in Inputs) error {
		if fi, err := in.FS.Lstat(config); err != nil || fi.Type != TypeFile {
			return fsErr("replace", config, ENOENT) // moved already
		}
		if err := in.FS.Unlink(config); err != nil {
			return err
		}
		return in.FS.Symlink("/far", config, LinkFile)
	}, 0, func(at string, got, _, _ outcome, _, _ map[string]string) {
		theirs := got.tree[".claude.json"] == "->/far"
		if at != "rename "+config && theirs != (got.then == "ok") || theirs && got.first != CodeSlotTargetInvalid && got.first != CodeSlotState {
			t.Errorf("at %s: %+v", at, got)
		}
	})
}

// An adopt that stands still for longer than its lock lasts, while another one is made, loses nothing.
func TestAdoptThatStandsStill(t *testing.T) {
	t.Parallel()
	adopt := func(name string) action {
		return func(in Inputs) error { _, err := Adopt(in, name, SlotOptions{}); return err }
	}
	for _, has := range []map[string]MemEntry{
		{hp + "/.claude.json": signedIn(7), hp + "/.claude/.credentials.json": text("cred")},
		{hp + "/.claude.json": signedIn(7)},
		{hp + "/.claude/.credentials.json": text("cred")},
	} {
		atEveryCall(t, has, adopt("one"), adopt("two"), time.Minute, func(at string, got, _, _ outcome, _, onlyB map[string]string) {
			n := map[string]int{}
			for _, c := range got.tree {
				n[c]++
			}
			for _, e := range has {
				if n["="+e.Content] != 1 {
					t.Errorf("at %s: %+v", at, got)
				}
			}
			if got.first == CodeIOError && sameTree(got.tree, onlyB) {
				t.Errorf("at %s: the second one adopted, and the first says %s", at, got.first)
			}
			if got.first != "ok" && got.then != "ok" {
				t.Errorf("at %s: %s, %s", at, got.first, got.then)
			}
		})
	}
}

// A name that somebody takes after it was looked for is in use, for everybody who makes names.
func TestNameTakenMeanwhile(t *testing.T) {
	t.Parallel()
	create := func(in Inputs) error { _, err := Create(in, "x"); return err }
	unmanaged := threeHomes()
	unmanaged[hp+"/.claude/a"], unmanaged[hp+"/.claude.json"] = text("a"), signedIn(7)
	for name, op := range map[string]action{
		"create":      create,
		"addAlias":    func(in Inputs) error { _, err := AddAlias(in, "work", "x", AliasOptions{}); return err },
		"renameAlias": func(in Inputs) error { _, err := RenameAlias(in, "work", "x"); return err },
		"adopt":       func(in Inputs) error { _, err := Adopt(in, "x", SlotOptions{}); return err },
	} {
		atEveryCall(t, unmanaged, op, create, 0, func(at string, got, _, _ outcome, _, onlyB map[string]string) {
			both := []string{got.first, got.then}
			slices.Sort(both)
			if !slices.Equal(both, []string{CodeAccountExists, "ok"}) {
				t.Errorf("%s, at %s: %s, %s", name, at, got.first, got.then)
			}
			if got.first != "ok" {
				homes := strings.TrimPrefix(home1, hp+"/")
				homes = homes[:strings.LastIndex(homes, "/")]
				delete(got.tree, homes+"/h.aaaaaaaaaaaa")
				if !sameTree(got.tree, onlyB) {
					t.Errorf("%s, at %s: something was changed: %v", name, at, got.tree)
				}
			}
		})
	}
}

// Nobody who switches at the same time as somebody else hears that the slot is broken.
func TestActivateManyAtOnce(t *testing.T) {
	t.Parallel()
	in := machine(t, ".claude-one/.claude.json", "{}", ".claude-two/.claude.json", "{}", ".claude", "->.claude-one", ".claude.json", "->.claude-one/.claude.json")
	in.LockWait = time.Minute
	var all sync.WaitGroup
	for i := range 5 {
		all.Go(func() {
			for n := range 100 {
				if s, err := Activate(in, []string{"one", "two"}[(i+n)%2], SlotOptions{}); err != nil || s.State != SlotManaged {
					t.Errorf("Activate = %+v, %v", s, err)
				}
			}
		})
	}
	all.Wait()
}

// LockWait is for the whole operation: what it waited for the slot is not there for the file.
func TestLockWaitIsForAll(t *testing.T) {
	slot, file := hp+"/.claude-slot.lock", hp+"/.claude/"+SpecFileName+".lock"
	in, mem := inMemory(t, PlatformLinux, map[string]MemEntry{hp + "/.claude.json": text("{}"), slot: {Type: TypeDir}, file: {Type: TypeDir}})
	clock := &freeing{after: 600 * time.Millisecond, free: func() { _ = mem.Rmdir(slot) }}
	in.Clock, in.LockWait = clock, time.Second
	_, err := Claim(in, "default", "/x")
	var e *Error
	if !asError(err, &e) || e.Code != CodeLockBusy || e.Path != file || clock.slept != time.Second {
		t.Errorf("%v after %s", err, clock.slept)
	}
	if held(mem, hp)[".claude-slot.lock"] != "" {
		t.Error("the slot lock is left")
	}
}

type freeing struct {
	slept, after time.Duration
	free         func()
}

func (c *freeing) Now() time.Time { return time.Unix(0, 0).Add(c.slept) }
func (c *freeing) Sleep(d time.Duration) {
	if c.slept += d; c.slept == c.after {
		c.free()
	}
}

// On macOS an alias can have a link beside its file. When somebody took the place of the link, nothing is left of the alias.
func TestLinkOfAnAliasTakenMeanwhile(t *testing.T) {
	const id = "h.000000000001"
	share := hp + "/.local/share/claude-code-multi-account"
	in, mem := inMemory(t, PlatformDarwin, map[string]MemEntry{share + "/homes/" + id + "/.claude.json": text("{}"), share + "/aliases/work": text(id + "\n")})
	for name, op := range map[string]action{
		"addAlias": func(in Inputs) error { _, err := AddAlias(in, "work", "x", AliasOptions{Link: true}); return err },
		"renameAlias": func(in Inputs) error {
			if err := mem.Symlink(share+"/homes/"+id, hp+"/.claude-work", LinkDir); err != nil {
				return err
			}
			_, err := RenameAlias(in, "work", "x")
			return err
		},
	} {
		taker := &takes{FS: mem, path: hp + "/.claude-x"}
		in.FS = taker
		if err := op(in); said(err) != CodeAccountExists {
			t.Errorf("%s = %v", name, err)
		}
		tree := held(mem, hp)
		if rel := strings.TrimPrefix(share, hp+"/") + "/aliases/"; tree[rel+"x"] != "" || tree[rel+"work"] == "" {
			t.Errorf("%s left %v", name, tree)
		}
		if err := mem.Rmdir(hp + "/.claude-x"); err != nil {
			t.Error(err)
		}
	}
}

// takes makes a directory at a path right before a link is made there.
type takes struct {
	FS
	path string
}

func (f *takes) Symlink(t, p string, k LinkKind) error {
	if p == f.path {
		if err := f.FS.Mkdir(p, 0o700); err != nil {
			return err
		}
	}
	return f.FS.Symlink(t, p, k)
}

// noSlotLock is a file system on which the slot lock cannot be made.
type noSlotLock struct {
	FS
	with Errno
}

func (f noSlotLock) Mkdir(p string, mode uint32) error {
	if strings.HasPrefix(p, hp+"/.claude-slot.lock") {
		return fsErr("mkdir", p, f.with)
	}
	return f.FS.Mkdir(p, mode)
}

// Only where the home directory is not writable a writer goes on without the slot lock. Adopt never does.
func TestNoSlotLock(t *testing.T) {
	has := map[string]MemEntry{hp + "/.claude": {Type: TypeDir}, hp + "/.claude.json": signedIn(7)}
	for errno, want := range map[Errno]string{EACCES: "ok", EROFS: "ok", EIO: CodeIOError, ENOENT: CodeIOError} {
		in, mem := inMemory(t, PlatformLinux, has)
		in.FS = noSlotLock{mem, errno}
		if _, err := Claim(in, "default", "/x"); said(err) != want {
			t.Errorf("Claim with %s: %v", errno, err)
		}
		before := held(mem, hp)
		if _, err := Adopt(in, "new", SlotOptions{}); said(err) != CodeIOError || !sameTree(before, held(mem, hp)) {
			t.Errorf("Adopt with %s: %v", errno, err)
		}
	}
}

// As in a container that mounts only ~/.claude.
func TestWritersWhereHomeIsNotWritable(t *testing.T) {
	in := machine(t, ".claude/settings.json", "{}", ".claude.json", `{"oauthAccount":{"accountUuid":"a","organizationUuid":"o"}}`)
	close000(t, in.Home)
	if err := os.Chmod(in.Home, 0o555); err != nil {
		t.Fatal(err)
	}
	if _, err := Claim(in, "default", "/x"); err != nil {
		t.Error(err)
	}
	if _, err := ConfirmLogin(in, "default"); err != nil {
		t.Error(err)
	}
	if _, err := Unclaim(in, "default", "/x"); err != nil {
		t.Error(err)
	}
	wantCode(t, func() error { _, err := Adopt(in, "new", SlotOptions{}); return err }(), CodeIOError, in.Home+"/.claude-slot.lock")
}

// A writer in a sandbox where the home directory is read-only, while somebody outside switches ~/.claude.
func TestSwitchOutsideASandbox(t *testing.T) {
	t.Parallel()
	has := threeHomes()
	has[hp+"/.claude"], has[hp+"/.claude.json"] = link(home1), link(home1+"/.claude.json")
	has[home1+"/"+SpecFileName], has[home2+"/"+SpecFileName] = text(`{"version":1,"directories":["/one"]}`), text(`{"version":1,"directories":["/two"]}`)
	spec := strings.TrimPrefix(home2, hp+"/") + "/" + SpecFileName
	switched := func(in Inputs) error { _, err := Activate(in, "two", SlotOptions{}); return err }
	for name, writer := range map[string]action{
		"claim":        func(in Inputs) error { _, err := Claim(in, "default", "/x"); return err },
		"confirmLogin": func(in Inputs) error { _, err := ConfirmLogin(in, "default"); return err },
		"claim by its own name": func(in Inputs) error {
			_, err := Claim(in, "work", "/x")
			return err
		},
	} {
		inside := func(in Inputs) error { in.FS = noSlotLock{in.FS, EROFS}; return writer(in) }
		atEveryCall(t, has, inside, switched, 0, func(at string, got, _, _ outcome, _, onlyB map[string]string) {
			if got.then != "ok" || got.tree[spec] != onlyB[spec] {
				t.Errorf("%s, at %s: %s, %s, and the file of two is %s", name, at, got.first, got.then, got.tree[spec])
			}
			for p := range got.tree {
				if strings.Contains(p, ".lock") || strings.Contains(p, ".tmp.") {
					t.Errorf("%s, at %s: left over: %s", name, at, p)
				}
			}
		})
	}
}
