//go:build !windows

package multiaccount

import (
	"math/rand/v2"
	"os"
	"strings"
	"testing"
	"time"
)

// twoDisks has the destination account on a file system of its own, which can treat case in another way.
type twoDisks struct {
	FS
	b *MemFS
	// renames counts down to the one that fails; from then on so does every later one when stuck, and every
	// operation when dead, as when the process has ended.
	renames     int
	stuck, dead bool
	failed      bool
	during      func() // runs once, when the first file of the source is read
}

const diskB = "/home/p/.claude-b"

func (d *twoDisks) on(path string) FS {
	if path == diskB || strings.HasPrefix(path, diskB+"/") {
		return d.b
	}
	return d.FS
}

func (d *twoDisks) gone(path string) error {
	if d.failed && d.dead {
		return fsErr("gone", path, EIO)
	}
	return nil
}

func (d *twoDisks) Lstat(p string) (FileInfo, error) {
	if err := d.gone(p); err != nil {
		return FileInfo{}, err
	}
	fi, err := d.on(p).Lstat(p)
	if d.on(p) == FS(d.b) {
		fi.Dev = 2
	}
	return fi, err
}

func (d *twoDisks) Stat(p string) (FileInfo, error) {
	fi, err := d.on(p).Stat(p)
	if d.on(p) == FS(d.b) {
		fi.Dev = 2
	}
	return fi, err
}
func (d *twoDisks) ReadDir(p string) ([]string, error) { return d.on(p).ReadDir(p) }
func (d *twoDisks) Realpath(p string) (string, error)  { return d.on(p).Realpath(p) }
func (d *twoDisks) Readlink(p string) (string, error)  { return d.on(p).Readlink(p) }
func (d *twoDisks) Open(p string, f OpenFlag, m uint32) (File, error) {
	if run := d.during; run != nil && strings.HasSuffix(p, ".claude-a/projects/P/s-1.jsonl") {
		d.during = nil
		run()
	}
	return d.on(p).Open(p, f, m)
}
func (d *twoDisks) Mkdir(p string, m uint32) error { return d.on(p).Mkdir(p, m) }

// A session that Claude Code or somebody else makes in the destination during the copy is not replaced.
func TestSessionMadeDuringTheCopy(t *testing.T) {
	a := map[string]MemEntry{"projects/P/s-1.jsonl": text("1\n2\n"), "tasks/s-1/a": text("new")}
	for _, made := range []string{"projects/P/s-1.jsonl", "tasks/s-1/a"} {
		in, d := disks(t, false, false, a, nil)
		d.during = func() {
			if err := d.b.Load(map[string]MemEntry{diskB + "/" + made: text("theirs")}); err != nil {
				t.Error(err)
			}
		}
		_, err := HandoverSession(in, "s-1", "a", "b", HandoverOptions{Overwrite: true})
		wantCode(t, err, CodeSessionExists, "")
		if after := held(d.b, diskB); after[made] != "=theirs" || len(after) > 5 {
			t.Errorf("%s: %v", made, after)
		}
	}
}

func (d *twoDisks) Rmdir(p string) error {
	if err := d.gone(p); err != nil {
		return err
	}
	return d.on(p).Rmdir(p)
}

func (d *twoDisks) Unlink(p string) error {
	if err := d.gone(p); err != nil {
		return err
	}
	return d.on(p).Unlink(p)
}

func (d *twoDisks) Rename(a, b string) error {
	if d.failed && (d.stuck || d.dead) {
		return fsErr("rename", a, EIO)
	}
	if d.renames--; d.renames == 0 {
		d.failed = true
		return fsErr("rename", a, EACCES)
	}
	return d.on(a).Rename(a, b)
}

// disks makes the two accounts; paths are below the config homes.
func disks(t *testing.T, foldA, foldB bool, a, b map[string]MemEntry) (Inputs, *twoDisks) {
	t.Helper()
	at := func(root string, fold bool, files map[string]MemEntry) *MemFS {
		mem := NewMemFS(PlatformLinux, fold, time.Unix(0, 0))
		entries := map[string]MemEntry{"/home/p": {Type: TypeDir}, root + "/.claude.json": {Type: TypeFile, Content: "{}"}}
		for p, e := range files {
			entries[root+"/"+p] = e
		}
		if root != diskB { // the entry of the other account, which is looked up below it on the other disk
			entries[diskB] = MemEntry{Type: TypeDir}
		}
		if err := mem.Load(entries); err != nil {
			t.Fatal(err)
		}
		return mem
	}
	d := &twoDisks{FS: at("/home/p/.claude-a", foldA, a), b: at(diskB, foldB, b)}
	return Inputs{Env: map[string]string{}, Cwd: "/home/p", Home: "/home/p", Platform: PlatformLinux, FS: d, Clock: FixedClock(time.Unix(0, 0))}, d
}

// held is what a disk holds below the config home, with the content of files and the targets of links.
func held(m FS, root string) map[string]string {
	out := map[string]string{}
	for p, e := range m.(*MemFS).Dump() {
		rel, ok := strings.CutPrefix(p, root+"/")
		if !ok {
			continue
		}
		switch {
		case e.Content != nil:
			out[rel] = "=" + *e.Content
		case e.Target != nil:
			out[rel] = "->" + *e.Target
		default:
			out[rel] = "dir"
		}
	}
	return out
}

func sameTree(a, b map[string]string) bool {
	if len(a) != len(b) {
		return false
	}
	for p, c := range a {
		if b[p] != c {
			return false
		}
	}
	return true
}

func text(c string) MemEntry { return MemEntry{Type: TypeFile, Content: c} }

// Whichever rename of the swap fails, the destination is as it was, or the error says where the old copy is. When the
// process ends there, nothing is lost and the same move succeeds afterwards.
func TestSwapThatStops(t *testing.T) {
	a := map[string]MemEntry{"projects/P/s-1.jsonl": text("1\n2\n"), "projects/P/s-1/tool": text("new"), "tasks/s-1/a": text("new"), "projects/Q/s-1.jsonl": text("q\n")}
	b := map[string]MemEntry{"projects/P/s-1.jsonl": text("1\n"), "projects/P/s-1/tool": text("old"), "tasks/s-1/a": text("old"), "file-history/s-1/v": text("old"), "projects/P/other.jsonl": text("o")}
	for _, how := range []string{"once", "stuck", "dead"} {
		stopped := 0
		for n := 1; ; n++ {
			in, d := disks(t, false, false, a, b)
			d.renames, d.stuck, d.dead = n, how == "stuck", how == "dead"
			before := held(d.b, diskB)
			_, err := HandoverSession(in, "s-1", "a", "b", HandoverOptions{FastForward: true})
			if !d.failed {
				if err != nil || stopped != 8 { // four that go and four that come
					t.Fatalf("%s: %d renames, %v", how, stopped, err)
				}
				break
			}
			stopped++
			var e *Error
			if !asError(err, &e) || e.Code != CodeIOError {
				t.Fatalf("%s %d: %v", how, n, err)
			}
			after := held(d.b, diskB)
			if how == "once" && !sameTree(before, after) {
				t.Errorf("%d: %v\nis now %v", n, before, after)
			}
			for p, c := range before { // each old file is where it was, or beside it
				found := after[p] == c
				for q, d := range after {
					at, rest, ok := strings.Cut(q, ".old.")
					if _, below, sub := strings.Cut(rest, "/"); sub {
						at += "/" + below
					}
					found = found || ok && at == p && d == c
				}
				if !found {
					t.Errorf("%s %d: %s is lost: %v", how, n, p, after)
				}
			}
			if how == "stuck" && n > 1 {
				if _, err := d.b.Lstat(e.Path); err != nil || !strings.Contains(e.Path, ".old.") {
					t.Errorf("%d: the error does not say where the old copy is: %v", n, e)
				}
			}
			if how == "dead" {
				d.failed = false
				if _, err := HandoverSession(in, "s-1", "a", "b", HandoverOptions{FastForward: true}); err != nil {
					t.Errorf("after stopping at %d: %v\n%v", n, err, after)
				}
				got := held(d.b, diskB)
				for p := range a {
					if want := "=" + a[p].Content; got[p] != want {
						t.Errorf("after stopping at %d: %s = %q", n, p, got[p])
					}
				}
			}
		}
	}
}

// Two folders of the source that differ by case do not fit into a destination that ignores it.
func TestTwoFoldersOfTheSourceInOne(t *testing.T) {
	for _, b := range []map[string]MemEntry{{}, {"projects/x/f": text("f")}, {"projects/-dev/f": text("f")}, {"projects/-DEV/s-1.jsonl": text("1\n")}} {
		in, d := disks(t, false, true, map[string]MemEntry{"projects/-Dev/s-1.jsonl": text("1\n2\n"), "projects/-dev/s-1.jsonl": text("1\n3\n")}, b)
		before := held(d.b, diskB)
		_, err := HandoverSession(in, "s-1", "a", "b", HandoverOptions{Overwrite: true})
		wantCode(t, err, CodeDestinationBlocked, diskB+"/projects/-dev")
		if after := held(d.b, diskB); !sameTree(before, after) {
			t.Errorf("%v\nis now %v", before, after)
		}
		plan, err := PlanMove(in, "a:s-1", "b")
		if _, ok := before["projects/-dev"]; ok || before["projects/-DEV"] != "" {
			wantCode(t, err, CodeDestinationBlocked, diskB+"/projects/-dev")
		} else if err != nil || plan.TargetHolds != HoldsNone { // it shows only when the folders are made
			t.Errorf("PlanMove = %+v, %v", plan, err)
		}
	}
}

// On many machines, with folder names that differ by case on either side: the source stays as it is, an error changes
// nothing, and after success every file of the source is in the destination and nothing older is left of the session.
func TestHandoverOnManyMachines(t *testing.T) {
	rounds := 1000
	if os.Getenv("MULTIACCOUNT_LONG") != "" {
		rounds = 300_000
	}
	r := rand.New(rand.NewPCG(5, 6))
	pick := func(of ...string) string { return of[r.IntN(len(of))] }
	const id = "s-1"
	moved, codes := 0, map[string]int{}
	for round := range rounds {
		foldA, foldB := r.IntN(2) == 0, r.IntN(2) == 0
		side := func(fold bool) map[string]MemEntry {
			m, used := map[string]MemEntry{}, map[string]bool{}
			for _, slug := range []string{pick("dev", "Dev", "DEV"), pick("dev", "Dev", "DEV"), "x"} {
				key := slug
				if fold {
					key = strings.ToLower(slug)
				}
				if used[key] {
					continue
				}
				used[key] = true
				dir := "projects/" + slug
				switch r.IntN(8) {
				case 0: // no such folder
				case 1:
					m[dir] = MemEntry{Type: TypeSymlink, Target: "/home/p/far"}
				case 2:
					m[dir] = MemEntry{Type: TypeDir, Unreadable: true}
				case 3:
					m[dir+"/other.jsonl"] = text("o")
				default:
					if r.IntN(4) > 0 {
						m[dir+"/"+id+".jsonl"] = text(pick("1\n", "1\n", "1\n2\n", "1\n2\n", "1\n2\n3\n", "9\n"))
					}
					if r.IntN(3) == 0 {
						m[dir+"/"+id+"/"+pick("f", "g")] = text(pick("a", "b"))
					}
					if r.IntN(12) == 0 {
						m[dir+"/"+id+"/shut"] = MemEntry{Type: TypeDir, Unwritable: true}
						m[dir+"/"+id+"/shut/f"] = text("s")
					}
				}
			}
			for _, kind := range sessionKindDirs {
				switch r.IntN(9) {
				case 0:
					m[kind+"/"+id+"/f"] = text(pick("a", "b"))
				case 1:
					m[kind+"/"+id] = MemEntry{Type: TypeSymlink, Target: "/home/p/far"}
				case 2:
					m[kind] = MemEntry{Type: TypeDir, Unwritable: true}
					m[kind+"/"+id+"/f"] = text("a")
				}
			}
			return m
		}
		a, b := side(foldA), side(foldB)
		in, d := disks(t, foldA, foldB, a, b)
		src, dst := held(d.FS, "/home/p/.claude-a"), held(d.b, diskB)
		var copied, skipped []string
		var err error
		way := pick("overwrite", "fastForward", "move", "plain")
		if way == "move" {
			var res *MoveResult
			if res, err = MoveSession(in, "a:"+id, "b", MoveOptions{}); err == nil {
				copied, skipped = res.Copied, res.Skipped
			}
		} else {
			var res *HandoverResult
			if res, err = HandoverSession(in, id, "a", "b", HandoverOptions{Overwrite: way == "overwrite", FastForward: way == "fastForward"}); err == nil {
				copied, skipped = res.Copied, res.Skipped
			}
		}
		fail := func(what string) {
			t.Fatalf("round %d, %s, case ignored %v %v: %s\nerror %v\ncopied %v, skipped %v\nsource %v\ndestination %v\nis now %v", round, way, foldA, foldB, what, err, copied, skipped, src, dst, held(d.b, diskB))
		}
		if !sameTree(src, held(d.FS, "/home/p/.claude-a")) {
			fail("the source has changed")
		}
		after := held(d.b, diskB)
		if err != nil {
			var e *Error
			if !asError(err, &e) {
				fail("not an error of the library")
			}
			codes[e.Code]++
			if !sameTree(dst, after) {
				fail("an error that changed something")
			}
			continue
		}
		moved++
		key := func(p string) string {
			if foldB {
				return strings.ToLower(p)
			}
			return p
		}
		now := map[string]string{}
		for p, c := range after {
			if !strings.Contains(p, ".old.") {
				now[key(p)] = c
			}
			if strings.Contains(p, ".tmp.") {
				fail("left over: " + p)
			}
		}
		ours := func(p string) bool { return strings.Contains(p, "/"+id+".jsonl") || strings.Contains(p, "/"+id+"/") }
		inside := func(p string) bool { // of a folder that is no location: a link, or closed
			for _, s := range skipped {
				if p == s || strings.HasPrefix(p, s+"/") {
					return true
				}
			}
			return false
		}
		wanted := map[string]string{}
		for p, c := range src {
			if ours(p) && strings.HasPrefix(c, "=") && !inside(p) {
				if wanted[key(p)] = c; now[key(p)] != c {
					fail("not in the destination: " + p)
				}
			}
		}
		for p, c := range now {
			if _, ok := wanted[p]; ours(p) && strings.HasPrefix(c, "=") && !ok {
				fail("still in the destination: " + p)
			}
		}
		for p, c := range dst { // what is not of the session stays
			if !ours(p) && c != "dir" && !strings.HasSuffix(p, "/"+id) && now[key(p)] != c {
				fail("gone from the destination: " + p)
			}
		}
		if way == "fastForward" || way == "move" {
			for p, c := range dst { // and nothing newer was replaced
				if strings.HasSuffix(p, "/"+id+".jsonl") && c != "dir" && !strings.HasPrefix(c, "->") && !strings.HasPrefix(now[key(p)], c) {
					fail("a transcript that was no prefix: " + p)
				}
			}
		}
	}
	t.Logf("%d moved, %v", moved, codes)
	if moved < rounds/10 || codes[CodeDestinationBlocked] == 0 || codes[CodeSessionDiverged] == 0 || codes[CodeIOError] == 0 {
		t.Errorf("the sample shows too little: %d moved, %v", moved, codes)
	}
}
