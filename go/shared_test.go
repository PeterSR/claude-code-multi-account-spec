//go:build !windows

package multiaccount

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// Two accounts that share projects by a link, on a real file system. The sessions are listed once and found in both, and a
// move says that there is nothing to move and changes nothing.
func TestSharedProjects(t *testing.T) {
	for _, how := range []string{"both linked", "target linked", "source linked", "source linked to its own"} {
		entries := []string{".claude-a/.claude.json", "{}", ".claude-b/.claude.json", "{}"}
		root, code, both := "shared", CodeSourceBlocked, true
		switch how {
		case "both linked":
			entries = append(entries, "shared/-p/s-1.jsonl", "{}\n", ".claude-a/projects", "->shared", ".claude-b/projects", "->shared")
		case "target linked":
			root, code = ".claude-a/projects", CodeDestinationBlocked
			entries = append(entries, ".claude-a/projects/-p/s-1.jsonl", "{}\n", ".claude-b/projects", "->.claude-a/projects")
		case "source linked":
			root = ".claude-b/projects"
			entries = append(entries, ".claude-b/projects/-p/s-1.jsonl", "{}\n", ".claude-a/projects", "->.claude-b/projects")
		default:
			both = false
			entries = append(entries, "shared/-p/s-1.jsonl", "{}\n", ".claude-a/projects", "->shared")
		}
		in := machine(t, entries...)
		found, err := LocateSession(in, "s-1")
		if err != nil || (len(found) == 2) != both {
			t.Errorf("%s: LocateSession = %+v, %v", how, found, err)
		}
		all, err := AllSessions(in)
		if err != nil || len(all.Sessions) != 1 || all.Sessions[0].Account != "a" || len(all.Unread) != 0 {
			t.Errorf("%s: AllSessions = %+v, %v", how, all, err)
		}
		check := func(what string, err error) {
			var e *Error
			if !asError(err, &e) || e.Code != code || !strings.HasSuffix(e.Path, "projects") || !strings.Contains(e.Message, e.Path) || strings.Contains(e.Message, `"b" already has`) != both {
				t.Errorf("%s: %s = %v", how, what, err)
			}
		}
		if _, err = PlanMove(in, "a:s-1", "b"); how != "target linked" { // which a plan does not look at
			check("PlanMove", err)
		}
		_, err = MoveSession(in, "a:s-1", "b", MoveOptions{Force: true})
		check("MoveSession", err)
		_, err = HandoverSession(in, "s-1", "a", "b", HandoverOptions{Overwrite: true, Force: true})
		check("HandoverSession", err)
		if b, err := os.ReadFile(filepath.Join(in.Home, root, "-p", "s-1.jsonl")); err != nil || string(b) != "{}\n" {
			t.Errorf("%s: the transcript is %q, %v", how, b, err)
		}
		if names, err := os.ReadDir(filepath.Join(in.Home, root, "-p")); err != nil || len(names) != 1 {
			t.Errorf("%s: the folder has %v, %v", how, names, err)
		}
	}
}
