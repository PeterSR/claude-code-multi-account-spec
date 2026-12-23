//go:build !windows

package multiaccount

import (
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

// vanishing removes a file before the second look at it.
type vanishing struct {
	FS
	path  string
	looks int
}

func (v *vanishing) Lstat(p string) (FileInfo, error) {
	if p == v.path {
		if v.looks++; v.looks == 2 {
			_ = os.Remove(p)
		}
	}
	return v.FS.Lstat(p)
}

// A transcript that was in its folder a moment ago may still be somewhere, so nobody says that there is no such session.
func TestTranscriptThatVanishes(t *testing.T) {
	in := machine(t, ".claude.json", "{}", ".claude/projects/-p/s-1.jsonl", "{}\n", ".claude-b/.claude.json", "{}", ".claude-b/projects/-p/s-1.jsonl", "{}\n")
	folder := filepath.Join(in.Home, ".claude/projects/-p")
	path := filepath.Join(folder, "s-1.jsonl")
	in.FS = &vanishing{FS: OSFS{}, path: path}
	found, err := FindSession(in, "s-1", FindSessionOptions{})
	if err != nil || found == nil || found.Account.Name != "b" || len(found.Unread) != 1 || found.Unread[0] != (UnreadPath{folder, CodeIOError}) {
		t.Errorf("found %+v, %v", found, err)
	}
}

// Claude Code reads a line that is nested deeper than the parser here goes, so its organization is not known.
func TestOwnerLineTooDeep(t *testing.T) {
	const org = "99999999-9999-4999-8999-999999999999"
	login := `{"oauthAccount":{"accountUuid":"11111111-1111-4111-8111-111111111111","organizationUuid":"` + org + `"}}`
	owner := `{"type":"session-owner","accountUuid":"11111111-1111-4111-8111-111111111111","organizationUuid":"` + org + `"}` + "\n"
	for depth, want := range map[int]Tri{100: TriFalse, 20000: TriUnknown} {
		deep := `{"type":"session-owner","organizationUuid":"` + org + `","x":` + strings.Repeat("[", depth) + strings.Repeat("]", depth) + "}\n"
		in := machine(t, ".claude.json", "{}", ".claude-b/.claude.json", login, ".claude/projects/-p/s-1.jsonl", owner+deep)
		found, err := FindSession(in, "s-1", FindSessionOptions{})
		if err != nil || found == nil {
			t.Fatal(found, err)
		}
		if o, err := OrganizationsOf(in, found.Session, "b"); err != nil || o.Crosses != want || o.Ask != (want != TriFalse) {
			t.Errorf("at %d levels: %+v, %v", depth, o, err)
		}
	}
}

// What a program prints is only the message.
func TestMessagesNameThePath(t *testing.T) {
	in := machine(t, ".claude.json", "{}", ".claude-old", "->nowhere/old", ".claude-work/settings.json", `{"env":{"CLAUDE_CONFIG_DIR":"/elsewhere"}}`, ".claude-work/.claude.json", "{}")
	old, work := filepath.Join(in.Home, ".claude-old"), filepath.Join(in.Home, ".claude-work")
	_, err := SelectAccounts(in, []string{"old"}, DetectOptions{})
	wantCode(t, err, CodeAccountUnavailable, old)
	var e *Error
	if !asError(err, &e) || !strings.Contains(e.Message, old) || strings.Count(err.Error(), old) != 1 {
		t.Errorf("the message is %v", err)
	}
	_, err = FindSession(in, "work:s-1", FindSessionOptions{})
	wantCode(t, err, CodeConfigDirRedirected, filepath.Join(work, "settings.json"))
	if !asError(err, &e) || e.Target != "/elsewhere" || !strings.Contains(e.Message, "/elsewhere") {
		t.Errorf("target %q: %v", e.Target, err)
	}
	launch, err := LaunchEnv(in, ResolveOptions{})
	if err != nil {
		t.Fatal(err)
	}
	for _, w := range launch.Warnings {
		if w.Code == WarnAccountUnavailable && w.State != StateUnreadable { // the directory that held it is missing too
			t.Errorf("warning %+v", w)
		}
	}
}

// An account that is not there is not the same as none given.
func TestFindSessionOnNoAccount(t *testing.T) {
	in := machine(t, ".claude.json", "{}", ".claude/projects/-p/s-1.jsonl", "{}\n")
	var none *DetectedAccount
	_, err := FindSession(in, "s-1", FindSessionOptions{OnAccount: none})
	wantCode(t, err, CodeAccountNotFound, "")
	d, err := Detect(in, DetectOptions{})
	if err != nil {
		t.Fatal(err)
	}
	if found, err := FindSession(in, "s-1", FindSessionOptions{OnAccount: d.Current}); err != nil || found.Account.Name != DefaultName {
		t.Errorf("found %+v, %v", found, err)
	}
	_, err = FindSession(in, "s-1", FindSessionOptions{OnAccount: d.Current, On: DefaultName})
	wantCode(t, err, CodeInvalidEntry, "")
}

// A hook of a real process: a child stands for Claude Code, and its record says where it was started.
func TestAccountOfHookAfterASwitch(t *testing.T) {
	in := machine(t, "a/.claude.json", "{}", "b/.claude.json", "{}", ".claude-a", "->a", ".claude-b", "->b", ".claude", "->b", "a/sessions", "dir", "b/sessions", "dir")
	payload := map[string]any{"transcript_path": filepath.Join(in.Home, ".claude/projects/-p/s-1.jsonl"), "session_id": "s-1"}
	// without a process table nothing is known of a switch
	if got, err := AccountOfHook(in, payload, DetectOptions{}); err != nil || got.Account == nil || got.Account.Name != "b" {
		t.Fatalf("no process table: %+v, %v", got, err)
	}
	in.Processes = OSProcessTable{}
	cmd := exec.Command("sleep", "60")
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { _ = cmd.Process.Kill(); _ = cmd.Wait() }()
	pid := cmd.Process.Pid
	info, st := in.Processes.Lookup(pid)
	if st != ProcFound || info.Start == nil {
		t.Skip("no start time of a process here")
	}
	record, _ := json.Marshal(map[string]any{"pid": pid, "sessionId": "s-1", "procStart": *info.Start, "startedAt": time.Now().UnixMilli(), "pidDomain": in.Processes.PidDomain()})
	in.Env["CLAUDE_PID"] = strconv.Itoa(pid)
	for _, c := range []struct{ in, want, reason string }{{"a", "", ReasonSwitched}, {"b", "b", ""}} {
		file := filepath.Join(in.Home, c.in, "sessions", strconv.Itoa(pid)+".json")
		write(t, file, string(record))
		got, err := AccountOfHook(in, payload, DetectOptions{})
		_ = os.Remove(file)
		name := ""
		if err != nil {
			t.Fatal(err)
		}
		if got.Account != nil {
			name = got.Account.Name
		}
		if name != c.want || got.Reason != c.reason {
			t.Errorf("recorded in %s: %q, %q", c.in, name, got.Reason)
		}
	}
}

// moving runs something before a look at a path: at the given call to Stat or Lstat of it.
type moving struct {
	FS
	path  string
	at    int
	looks int
	do    func()
}

func (m *moving) look(p string) {
	if p == m.path {
		if m.looks++; m.looks == m.at {
			m.do()
		}
	}
}
func (m *moving) Lstat(p string) (FileInfo, error) { m.look(p); return m.FS.Lstat(p) }
func (m *moving) Stat(p string) (FileInfo, error)  { m.look(p); return m.FS.Stat(p) }

// A project folder, or all of projects, that goes away between two looks may be back in a moment.
func TestProjectsThatVanish(t *testing.T) {
	for _, gone := range []string{".claude/projects", ".claude/projects/-p"} {
		in := machine(t, ".claude.json", "{}", ".claude/projects/-p/s-1.jsonl", "{}\n")
		path := filepath.Join(in.Home, gone)
		seen := false
		for at := 1; at < 9 && !seen; at++ { // which look it is does not matter: one of them is after the transcript was seen
			aside := path + ".aside"
			in.FS = &moving{FS: OSFS{}, path: path, at: at, do: func() { _ = os.Rename(path, aside) }}
			found, err := FindSession(in, "s-1", FindSessionOptions{})
			if _, statErr := os.Stat(aside); statErr != nil {
				break // no look so late
			}
			var e *Error
			seen = asError(err, &e) && e.Code == CodeIOError && e.Path == path
			if err == nil && found == nil {
				t.Errorf("%s goes away at look %d: no session, and nothing says that it was not looked for", gone, at)
			}
			if err := os.Rename(aside, path); err != nil {
				t.Fatal(err)
			}
		}
		if !seen {
			t.Errorf("%s is never the reason", gone)
		}
	}
}

func TestFindSessionOnRelativePath(t *testing.T) {
	in := machine(t, ".claude.json", "{}", ".claude/projects/-p/s-1.jsonl", "{}\n")
	d, err := Detect(in, DetectOptions{})
	if err != nil {
		t.Fatal(err)
	}
	a := *d.Current
	a.ConfigDir = ".claude"
	_, err = FindSession(in, "s-1", FindSessionOptions{OnAccount: a})
	wantCode(t, err, CodeInvalidEntry, "")
}

// An account whose settings lead elsewhere does not resume what is still in its own directory.
func TestNoResumeWhereNobodyLooks(t *testing.T) {
	in := machine(t, ".claude.json", "{}", ".claude/projects/-p/s-1.jsonl", "{}\n", "s/.claude.json", "{}")
	found, err := FindSession(in, "s-1", FindSessionOptions{})
	if err != nil {
		t.Fatal(err)
	}
	write(t, filepath.Join(in.Home, ".claude/settings.json"), `{"env":{"CLAUDE_CONFIG_DIR":"`+filepath.Join(in.Home, "s")+`"}}`)
	if o, err := OrganizationsFor(in, found.Session, found.Account); err != nil || o.Resume != nil {
		t.Errorf("%+v, %v", o, err)
	}
}

func TestTextsForPeople(t *testing.T) {
	for want, v := range map[string]Tri{"false": TriFalse, "true": TriTrue, "unknown": TriUnknown} {
		if got := fmt.Sprint(v); got != want {
			t.Errorf("%q, want %q", got, want)
		}
	}
	for _, ref := range []string{"work", "work:a/b", ":s-1"} {
		_, err := ParseSessionRef(ref)
		if e, ok := err.(*Error); !ok || e.Code != CodeInvalidSessionRef || !strings.Contains(e.Message, strconv.Quote(ref)) || !strings.Contains(e.Message, "<account>:<session-id>") {
			t.Errorf("%s: %v", ref, err)
		}
	}
}
