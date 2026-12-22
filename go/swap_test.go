//go:build !windows

package multiaccount

import (
	"encoding/json"
	"math/rand/v2"
	"os"
	"slices"
	"strings"
	"testing"
	"testing/iotest"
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
	before      func(op, path string) // is called before every operation on the destination
}

func (d *twoDisks) event(op, path string) {
	if d.before != nil && d.on(path) == FS(d.b) {
		d.before(op, path)
	}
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
	d.event("lstat", p)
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
func (d *twoDisks) ReadDir(p string) ([]string, error) {
	d.event("readdir", p)
	return d.on(p).ReadDir(p)
}
func (d *twoDisks) Realpath(p string) (string, error) { return d.on(p).Realpath(p) }
func (d *twoDisks) Readlink(p string) (string, error) { return d.on(p).Readlink(p) }
func (d *twoDisks) Open(p string, f OpenFlag, m uint32) (File, error) {
	d.event("open", p)
	return d.on(p).Open(p, f, m)
}
func (d *twoDisks) Mkdir(p string, m uint32) error { d.event("mkdir", p); return d.on(p).Mkdir(p, m) }

func (d *twoDisks) Rmdir(p string) error {
	if err := d.gone(p); err != nil {
		return err
	}
	d.event("rmdir", p)
	return d.on(p).Rmdir(p)
}

func (d *twoDisks) Unlink(p string) error {
	if err := d.gone(p); err != nil {
		return err
	}
	d.event("unlink", p)
	return d.on(p).Unlink(p)
}

func (d *twoDisks) Rename(a, b string) error {
	if !strings.Contains(a+b, ".tmp.") && !strings.Contains(a, ".old.") { // the others look first, and that is an event
		d.event("rename", a)
	}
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
	t.Parallel()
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

// addTo adds to a file of the destination, as somebody who opens it by its path.
func (d *twoDisks) addTo(t *testing.T, rel, line string) {
	t.Helper()
	old := strings.TrimPrefix(held(d.b, diskB)[rel], "=")
	if err := d.b.Load(map[string]MemEntry{diskB + "/" + rel: text(old + line)}); err != nil {
		t.Error(err)
	}
}

// What Claude Code or somebody else makes in the destination while a session is swapped in stays, with the old copy
// beside it.
func TestSessionMadeDuringTheCopy(t *testing.T) {
	a := map[string]MemEntry{"projects/P/s-1.jsonl": text("1\n2\n"), "tasks/s-1/a": text("new")}
	b := map[string]MemEntry{"projects/P/s-1.jsonl": text("1\n"), "tasks/s-1/a": text("old")}
	for _, opts := range []HandoverOptions{{Overwrite: true}, {FastForward: true}} {
		for _, made := range []string{"projects/P/s-1.jsonl", "tasks/s-1/a"} {
			for _, had := range []map[string]MemEntry{nil, b} {
				in, d := disks(t, false, false, a, had)
				at := diskB + "/" + strings.TrimSuffix(made, "/a")
				d.before = func(op, path string) { // when the old one, if any, has stepped aside
					if op != "lstat" || path != at {
						return
					}
					now := held(d.b, diskB)
					_, there := now[strings.TrimSuffix(made, "/a")]
					if there {
						return
					}
					for p := range now {
						if strings.HasPrefix(diskB+"/"+p, at+".tmp.") {
							d.addTo(t, made, "theirs")
							return
						}
					}
				}
				_, err := HandoverSession(in, "s-1", "a", "b", opts)
				after := held(d.b, diskB)
				if after[made] != "=theirs" {
					t.Errorf("%+v, %s: theirs is gone: %v, %v", opts, made, err, after)
				}
				if had == nil {
					wantCode(t, err, CodeSessionExists, "")
					if len(after) > 5 {
						t.Errorf("%+v, %s: left over: %v", opts, made, after)
					}
					continue
				}
				var e *Error
				if !asError(err, &e) || e.Code != CodeIOError || !strings.HasPrefix(e.Path, at+".old.") || !strings.Contains(e.Error(), e.Path) {
					t.Fatalf("%+v, %s: %v", opts, made, err)
				}
				rel, _ := strings.CutPrefix(e.Path, diskB+"/")
				if after[rel] != "="+had[made].Content && after[rel+"/a"] != "="+had[made].Content {
					t.Errorf("%+v, %s: the old copy is not in %s: %v", opts, made, rel, after)
				}
				for p, old := range had { // the other one is back
					if p != made && after[p] != "="+old.Content {
						t.Errorf("%+v, %s: %s = %q", opts, made, p, after[p])
					}
				}
			}
		}
	}
}

// A link that takes the place of a folder of the destination after it was looked at is not written through.
func TestParentThatBecomesALink(t *testing.T) {
	for _, parent := range []string{"projects", "projects/P", "tasks"} {
		in, d := disks(t, false, false, map[string]MemEntry{"projects/P/s-1.jsonl": text("1\n"), "tasks/s-1/a": text("new")}, map[string]MemEntry{"elsewhere": {Type: TypeDir}})
		at := diskB + "/" + parent
		d.before = func(op, path string) {
			if op == "mkdir" && path == at {
				d.before = nil
				if err := d.b.Load(map[string]MemEntry{at: {Type: TypeSymlink, Target: diskB + "/elsewhere"}}); err != nil {
					t.Error(err)
				}
			}
		}
		_, err := HandoverSession(in, "s-1", "a", "b", HandoverOptions{})
		wantCode(t, err, CodeDestinationBlocked, at)
		for p := range held(d.b, diskB) {
			if strings.HasPrefix(p, "elsewhere/") || strings.Contains(p, ".tmp.") {
				t.Errorf("%s: written: %s", parent, p)
			}
		}
	}
}

// A line that is added to the old transcript up to the moment it would be removed keeps it from being removed.
func TestLineAddedToTheOldCopy(t *testing.T) {
	const rel = "projects/P/s-1.jsonl"
	for _, closed := range []bool{false, true} {
		in, d := disks(t, false, false, map[string]MemEntry{rel: text("1\n2\n"), "projects/Q/s-1.jsonl": text("q\n"), "tasks/s-1/a": text("new")},
			map[string]MemEntry{rel: text("1\n"), "projects/Q/s-1.jsonl": text("q\n"), "tasks/s-1/a": text("old")})
		opened, aside := 0, ""
		d.before = func(op, path string) {
			if op != "open" || !strings.HasPrefix(path, diskB+"/"+rel+".old.") {
				return
			}
			aside = strings.TrimPrefix(path, diskB+"/")
			if opened++; opened == 2 {
				e := text("1\ntheirs\n")
				e.Unreadable = closed
				if err := d.b.Load(map[string]MemEntry{path: e}); err != nil {
					t.Error(err)
				}
			}
		}
		res, err := HandoverSession(in, "s-1", "a", "b", HandoverOptions{FastForward: true})
		if err != nil {
			t.Fatal(err)
		}
		if !slices.Equal(res.Kept, []string{diskB + "/" + aside}) {
			t.Errorf("closed %v: Kept = %q, not %q", closed, res.Kept, aside)
		}
		if _, err := d.b.Lstat(diskB + "/" + aside); opened != 2 || err != nil {
			t.Errorf("closed %v: the old copy with the line is gone: %v, compared %d times", closed, err, opened)
		}
		left := 0
		for p := range held(d.b, diskB) {
			if strings.Contains(p, ".old.") {
				left++
			}
		}
		if after := held(d.b, diskB); left != 1 || after[rel] != "=1\n2\n" || after["tasks/s-1/a"] != "=new" {
			t.Errorf("closed %v: %v", closed, after)
		}
	}
}

// A move says so too, and nothing is said when nothing was kept, also when an old copy could not be removed.
func TestKept(t *testing.T) {
	const rel = "projects/P/s-1.jsonl"
	for _, how := range []string{"added", "stuck", ""} {
		in, d := disks(t, false, false, map[string]MemEntry{rel: text("1\n2\n")}, map[string]MemEntry{rel: text("1\n")})
		opened := 0
		d.before = func(op, path string) {
			if op != "open" || !strings.HasPrefix(path, diskB+"/"+rel+".old.") {
				return
			}
			if opened++; opened == 2 && how == "added" {
				if err := d.b.Load(map[string]MemEntry{path: text("1\ntheirs\n")}); err != nil {
					t.Error(err)
				}
			}
		}
		if how == "stuck" {
			in.FS = noUnlink{d}
		}
		res, err := MoveSession(in, "a:s-1", "b", MoveOptions{})
		if err != nil {
			t.Fatal(err)
		}
		out, err := json.Marshal(res)
		if err != nil {
			t.Fatal(err)
		}
		if n := len(res.Kept); (n == 1) != (how == "added") || strings.Contains(string(out), `"kept"`) != (n == 1) {
			t.Errorf("%q: Kept = %q in %s", how, res.Kept, out)
		}
	}
}

type noUnlink struct{ *twoDisks }

func (noUnlink) Unlink(p string) error { return fsErr("unlink", p, EACCES) }

// Before an old copy goes back, a place that cannot be looked at counts as taken.
func TestOldCopyGoesNowhereUnseen(t *testing.T) {
	in, d := disks(t, false, false, map[string]MemEntry{"projects/P/s-1.jsonl": text("1\n2\n")}, map[string]MemEntry{"projects/P/s-1.jsonl": text("1\n"), "tasks/s-1/a": text("old")})
	d.renames = 3 // the copy of the transcript cannot come in
	place := diskB + "/projects/P/s-1.jsonl"
	in.FS = &afterFailure{twoDisks: d, path: place}
	_, err := HandoverSession(in, "s-1", "a", "b", HandoverOptions{FastForward: true})
	var e *Error
	if !asError(err, &e) || e.Code != CodeIOError || !strings.HasPrefix(e.Path, place+".old.") {
		t.Errorf("error = %v", err)
	}
	if after := held(d.b, diskB); after["tasks/s-1/a"] != "=old" || after[strings.TrimPrefix(e.Path, diskB+"/")] != "=1\n" {
		t.Errorf("the destination holds %v", after)
	}
}

type afterFailure struct {
	*twoDisks
	path string
}

func (f *afterFailure) Lstat(p string) (FileInfo, error) {
	if f.failed && p == f.path {
		return FileInfo{}, fsErr("lstat", p, EACCES)
	}
	return f.twoDisks.Lstat(p)
}

// A line that is added to the transcript in the destination, before whatever step, is never lost by a fast-forward.
func TestLineAddedDuringTheSwap(t *testing.T) {
	t.Parallel()
	const rel = "projects/P/s-1.jsonl"
	codes := map[string]int{}
	for _, byOpen := range []bool{false, true} { // byOpen: by somebody who has the file open, up to where it is compared
		for n := 1; ; n++ {
			in, d := disks(t, false, false, map[string]MemEntry{rel: text("1\n2\n"), "projects/Q/s-1.jsonl": text("q\n"), "tasks/s-1/a": text("new")},
				map[string]MemEntry{rel: text("1\n"), "tasks/s-1/a": text("old")})
			seen, added := 0, false
			compared := false
			d.before = func(op, path string) {
				if byOpen && compared {
					return
				}
				compared = compared || op == "open" && strings.Contains(path, ".old.")
				if byOpen && op != "rename" && !(op == "open" && strings.Contains(path, ".old.")) {
					return
				}
				if seen++; seen != n {
					return
				}
				added = true
				to := rel
				if byOpen {
					for p := range held(d.b, diskB) {
						if strings.HasPrefix(p, rel+".old.") {
							to = p
						}
					}
				}
				d.addTo(t, to, "theirs\n")
			}
			_, err := HandoverSession(in, "s-1", "a", "b", HandoverOptions{FastForward: true})
			if !added {
				if err != nil || n < 3 {
					t.Fatalf("after %d steps: %v", n, err)
				}
				break
			}
			var e *Error
			if asError(err, &e) {
				codes[e.Code]++
			} else {
				codes["done"]++
			}
			kept := false
			after := held(d.b, diskB)
			for p, c := range after {
				kept = kept || strings.HasPrefix(p, rel) && strings.Contains(c, "theirs\n")
			}
			if !kept {
				t.Errorf("step %d: the line is lost: %v, %v", n, err, after)
			}
			if byOpen && (e == nil || e.Code != CodeSessionDiverged || e.Path != diskB+"/"+rel || after["tasks/s-1/a"] != "=old" || len(after) != 7) {
				t.Errorf("step %d: %v, %v", n, err, after)
			}
		}
	}
	if codes[CodeSessionDiverged] == 0 || codes[CodeIOError] == 0 || codes["done"] == 0 {
		t.Errorf("not every way was seen: %v", codes)
	}
}

// Transcripts are compared in pieces, whatever a read gives.
func TestIsPrefixInPieces(t *testing.T) {
	long := strings.Repeat("0123456789abcdef", 3*compareSize/16)
	for _, c := range []struct {
		old, new string
		want     bool
	}{{"", "", true}, {"", "a", true}, {"a", "", false}, {long, long, true}, {long, long + "x", true}, {long + "x", long, false}, {long[:compareSize], long, true},
		{long[:compareSize+1], long[:compareSize], false}, {long[:compareSize] + "x", long, false}, {long[:len(long)-1] + "x", long, false}} {
		if got, err := isPrefix(iotest.HalfReader(strings.NewReader(c.old)), iotest.DataErrReader(strings.NewReader(c.new))); got != c.want || err != nil {
			t.Errorf("isPrefix(%d bytes, %d bytes) = %v, %v", len(c.old), len(c.new), got, err)
		}
	}
	if _, err := isPrefix(iotest.TimeoutReader(strings.NewReader(long)), strings.NewReader(long)); err == nil {
		t.Error("a failed read is no answer")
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
	t.Parallel()
	rounds := 300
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
