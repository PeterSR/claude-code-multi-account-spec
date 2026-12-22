package multiaccount

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestKeyThroughJunction(t *testing.T) {
	home, err := OSFS{}.Realpath(t.TempDir())
	if err != nil || strings.HasPrefix(home, `\\?\`) {
		t.Fatalf("Realpath(temporary directory) = %q, %v", home, err)
	}
	real := filepath.Join(home, "Real")
	if err := os.Mkdir(real, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(real, ".claude.json"), []byte("{}"), 0o600); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(home, ".claude-work")
	if err := (OSFS{}).Symlink(real, link, LinkDir); err != nil {
		t.Fatal(err)
	}
	gone := filepath.Join(home, ".claude-gone")
	if err := (OSFS{}).Symlink(filepath.Join(home, "None"), gone, LinkDir); err != nil {
		t.Fatal(err)
	}
	in := Inputs{Env: map[string]string{}, Cwd: home, Home: home, Platform: PlatformWin32, CaseInsensitive: true, FS: OSFS{}, Clock: SystemClock{}}
	for dir, want := range map[string]string{link: real, strings.ToUpper(link): real, gone: filepath.Join(home, "None"), filepath.Join(link, "x"): filepath.Join(real, "x")} {
		if got, err := ConfigDirKey(in, dir); err != nil || got != want {
			t.Errorf("ConfigDirKey(%q) = %q, %v, want %q", dir, got, err, want)
		}
	}
	d, err := Detect(in, DetectOptions{})
	if err != nil || len(d.Accounts) != 1 || d.Accounts[0].Key != real || len(d.Unavailable) != 1 {
		t.Errorf("Detect = %+v, %v", d, err)
	}
}

func TestSlotOnWindows(t *testing.T) {
	home, err := OSFS{}.Realpath(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	write := func(content string, parts ...string) {
		t.Helper()
		if err := os.WriteFile(filepath.Join(append([]string{home}, parts...)...), []byte(content), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	read := func(want string, parts ...string) {
		t.Helper()
		if got, err := os.ReadFile(filepath.Join(append([]string{home}, parts...)...)); err != nil || string(got) != want {
			t.Fatalf("%v = %q, %v, want %q", parts, got, err, want)
		}
	}
	if err := os.Mkdir(filepath.Join(home, ".claude"), 0o755); err != nil {
		t.Fatal(err)
	}
	write("{}", ".claude", "settings.json")
	write(`{"first":1}`, ".claude.json")
	in := Inputs{Env: map[string]string{}, Cwd: home, Home: home, Platform: PlatformWin32, CaseInsensitive: true, FS: OSFS{}, Clock: SystemClock{}}
	other, err := Create(in, "other")
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(other.ConfigDir, ".claude.json"), []byte(`{"second":2}`), 0o600); err != nil {
		t.Fatal(err)
	}
	if s, err := Adopt(in, "work", SlotOptions{}); err != nil || s.State != SlotManaged || *s.Name != "work" {
		t.Fatalf("Adopt = %+v, %v", s, err)
	}
	read("{}", ".claude", "settings.json")
	for _, name := range []string{"other", "work", "other", "work"} {
		content := `{"first":1}`
		if name == "other" {
			content = `{"second":2}`
		}
		if s, err := Activate(in, name, SlotOptions{}); err != nil || s.State != SlotManaged || *s.Name != name {
			t.Fatalf("Activate(%s) = %+v, %v", name, s, err)
		}
		if s, err := Slot(in); err != nil || s.State != SlotManaged || *s.Name != name {
			t.Fatalf("Slot after %s = %+v, %v", name, s, err)
		}
		read(content, ".claude.json")
		read(content, ".claude", ".claude.json")
	}
	read("{}", ".claude", "settings.json")
	entries, err := os.ReadDir(home)
	if err != nil {
		t.Fatal(err)
	}
	for _, e := range entries {
		if strings.Contains(e.Name(), ".tmp.") || strings.HasSuffix(e.Name(), ".lock") {
			t.Errorf("%s was left", e.Name())
		}
	}
}
