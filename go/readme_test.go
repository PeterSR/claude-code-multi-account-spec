//go:build !windows

package multiaccount

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"testing"
	"time"
)

// Every Go example of the READMEs is compiled as a user would, outside of this module, and run on a machine with no
// account, with one and with two. What each has to do is in conformance/readme-examples.json, for all languages.
func TestReadmeExamples(t *testing.T) {
	var want struct {
		Stdin    json.RawMessage
		Env      map[string]map[string]string
		Machines map[string]json.RawMessage
		Examples map[string]map[string]any
	}
	data, err := os.ReadFile("../conformance/readme-examples.json")
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(data, &want); err != nil {
		t.Fatal(err)
	}
	blocks := readmeBlocks(t, "../README.md", "README.md")
	for name := range blocks {
		if want.Examples[name] == nil && name != "inputs" { // that one is part of every other
			t.Errorf("nothing says what the example %s has to do", name)
		}
	}
	bin := t.TempDir()
	program := filepath.Join(bin, "example")
	buildExamples(t, program, blocks)
	write(t, filepath.Join(bin, "claude"), "#!/bin/sh\necho \"claude${1:+ $*} on ${CLAUDE_CONFIG_DIR:-default}\"\n")
	if err := os.Chmod(filepath.Join(bin, "claude"), 0o755); err != nil {
		t.Fatal(err)
	}
	for name, machines := range want.Examples {
		if blocks[name] == "" {
			t.Errorf("no README has the example %s", name)
			continue
		}
		for machine, expected := range machines {
			t.Run(name+"/"+machine, func(t *testing.T) {
				home := resolved(t, t.TempDir())
				project := filepath.Join(home, "client")
				if err := os.Mkdir(project, 0o755); err != nil {
					t.Fatal(err)
				}
				fill := strings.NewReplacer("{home}", home, "{slug}", ProjectSlug(project), "{true}", "true").Replace
				files := []json.RawMessage{}
				if machine != "none" {
					files = append(files, want.Machines["one"])
				}
				if machine == "two" {
					files = append(files, want.Machines["two"])
				}
				writeMachine(t, home, fill, files...)

				var stdout, stderr strings.Builder
				cmd := exec.Command(program, name)
				cmd.Dir = project
				cmd.Env = []string{"HOME=" + home, "PATH=" + bin}
				for name, value := range want.Env[machine] {
					cmd.Env = append(cmd.Env, name+"="+fill(value))
				}
				cmd.Stdin, cmd.Stdout, cmd.Stderr = strings.NewReader(fill(string(want.Stdin))), &stdout, &stderr
				err := cmd.Run()
				if code, ok := expected.(string); ok {
					if err == nil || !strings.HasPrefix(stderr.String(), code+":") {
						t.Errorf("not the error %s: %v, printed %q and %q", code, err, &stdout, &stderr)
					}
					return
				}
				lines := ""
				for _, line := range expected.([]any) {
					lines += fill(line.(string)) + "\n"
				}
				if err != nil || stdout.String() != lines {
					t.Errorf("printed %q and not %q: %v %s", &stdout, lines, err, &stderr)
				}
			})
		}
	}
}

var (
	readmeBlock = regexp.MustCompile("(?s)(?:<!-- example: ([a-z-]+) -->\n)?```go\n(.*?)```\n")
	packageUse  = regexp.MustCompile(`\b(bytes|errors|json|fmt|os|exec|strings|time)\.[A-Z]`)
)

// readmeBlocks are the Go examples by name. The import line is the only one without a name.
func readmeBlocks(t *testing.T, files ...string) map[string]string {
	t.Helper()
	out := map[string]string{}
	for _, file := range files {
		text, err := os.ReadFile(file)
		if err != nil {
			t.Fatal(err)
		}
		for _, m := range readmeBlock.FindAllStringSubmatch(string(text), -1) {
			if m[1] != "" {
				out[m[1]] = m[2]
			} else if !strings.HasPrefix(m[2], "import multiaccount ") {
				t.Errorf("%s: an example without a name:\n%s", file, m[2])
			}
		}
	}
	return out
}

// buildExamples makes one program that runs an example by its name.
func buildExamples(t *testing.T, program string, blocks map[string]string) {
	t.Helper()
	root, err := filepath.Abs(".")
	if err != nil {
		t.Fatal(err)
	}
	const library = "github.com/PeterSR/claude-code-multi-account-spec/go"
	dir, calls := t.TempDir(), ""
	for name, code := range blocks {
		imports := []string{fmt.Sprintf("multiaccount %q", library)}
		for _, m := range packageUse.FindAllStringSubmatch(code, -1) {
			path := m[1]
			if full := map[string]string{"json": "encoding/json", "exec": "os/exec"}[path]; full != "" {
				path = full
			}
			if line := fmt.Sprintf("%q", path); !slices.Contains(imports, line) {
				imports = append(imports, line)
			}
		}
		function := "run_" + strings.ReplaceAll(name, "-", "_")
		calls += fmt.Sprintf("%q: %s,\n", name, function)
		if strings.HasPrefix(code, "in, err := ") { // it makes its own
			code = "{\n" + code + "_ = in\n}\n"
		}
		write(t, filepath.Join(dir, function+"_.go"), fmt.Sprintf(
			"package main\nimport (\n%s\n)\nfunc %s(in multiaccount.Inputs) error {\n%s\nreturn nil\n}\n", strings.Join(imports, "\n"), function, code))
	}
	write(t, filepath.Join(dir, "main.go"), fmt.Sprintf(`package main

import (
	"fmt"
	"os"

	multiaccount %q
)

func main() {
	in, err := multiaccount.FromProcess()
	if err == nil {
		err = map[string]func(multiaccount.Inputs) error{
%s}[os.Args[1]](in)
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
`, library, calls))
	write(t, filepath.Join(dir, "go.mod"), fmt.Sprintf("module example\ngo 1.25\nrequire %s v0.0.0\nreplace %s => %q\n", library, library, root))
	cmd := exec.Command("go", "build", "-buildvcs=false", "-o", program, ".") // a temporary directory can be in a broken checkout
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "GOPROXY=off", "GOWORK=off", "GOFLAGS=", "GOTOOLCHAIN=local") // needs no network
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("the examples do not compile: %v\n%s", err, out)
	}
}

// writeMachine writes files of one line, each a minute newer than the one before.
func writeMachine(t *testing.T, home string, fill func(string) string, machines ...json.RawMessage) {
	t.Helper()
	at := time.Unix(1_700_000_000, 0)
	for _, files := range machines {
		dec := json.NewDecoder(bytes.NewReader(files)) // a map would lose the order
		if _, err := dec.Token(); err != nil {
			t.Fatal(err)
		}
		for dec.More() {
			name, err := dec.Token()
			if err != nil {
				t.Fatal(err)
			}
			var content json.RawMessage
			var line bytes.Buffer
			if err := dec.Decode(&content); err != nil {
				t.Fatal(err)
			}
			if err := json.Compact(&line, content); err != nil {
				t.Fatal(err)
			}
			path := filepath.Join(home, fill(name.(string)))
			if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
				t.Fatal(err)
			}
			write(t, path, fill(line.String())+"\n")
			at = at.Add(time.Minute)
			if err := os.Chtimes(path, at, at); err != nil {
				t.Fatal(err)
			}
		}
	}
}
