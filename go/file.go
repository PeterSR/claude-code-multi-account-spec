package multiaccount

import (
	"slices"
	"strings"
)

// AccountOfFileOptions are the options of [AccountOfFile].
type AccountOfFileOptions struct {
	// Detected is an earlier result of [Detect] in the same environment. The answer is then about that moment, and the
	// accounts are not looked for again. Give it when there are many paths.
	Detected *Detected
	// NoLogins leaves Login and OverriddenBy nil.
	NoLogins bool
}

// AccountOfFile gives the account that a transcript belongs to, or any other file in a config directory (A2), as
// [AccountAt] describes it. It is nil when there is none. The file need not exist. A transcript in a directory that is
// not listed gives a custom account. A path that is not absolute is INVALID_ENTRY.
//
// The file of a session that two accounts share belongs to the one that the path leads through, else to the one this
// process runs on, else to the first of them.
//
// Store paths below ProjectsDir, not below ~/.claude: after a switch, an old path below ~/.claude gives the account that is
// there now.
func AccountOfFile(in Inputs, path string, opts AccountOfFileOptions) (res *DetectedAccount, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	if err := w.checkAbs(path); err != nil {
		return nil, err
	}
	w.noLogins = opts.NoLogins
	d := opts.Detected
	if d == nil {
		d = w.detectQuick()
	}
	dir := w.homeOfFile(path, d)
	if dir == "" {
		return nil, nil
	}
	return w.stated(w.accountAt(dir, d)), nil
}

// homeOfFile is the config directory that a file belongs to, empty for none.
func (w *world) homeOfFile(path string, d *Detected) string {
	path = w.p.normalize(path)
	real := w.key(path)
	form := w.p.transcriptHome(path)
	for _, p := range []string{path, real} {
		inside := w.accountAbove(p, d)
		if inside == "" {
			continue
		}
		if t := w.p.transcriptHome(p); t == "" || !w.p.below(t, inside) {
			return inside
		}
		break
	}
	for _, p := range []string{real, path} { // a project folder below the shared projects can be a link itself
		if shared := accountSharing(w.p, p, d); shared != nil {
			if t := w.p.transcriptHome(p); t == "" || !w.p.below(t, w.p.dirname(shared.ProjectsDir)) {
				return shared.ConfigDir
			}
		}
	}
	return form
}

// accountAbove is the nearest directory at or above path that is that of an account.
func (w *world) accountAbove(path string, d *Detected) string {
	for p, ok := path, true; ok; p, ok = w.p.parent(p) {
		key := w.key(p)
		if slices.ContainsFunc(d.Accounts, func(a DetectedAccount) bool { return a.Key == key }) ||
			slices.ContainsFunc(d.Unavailable, func(a UnavailableAccount) bool { return a.Key == key }) {
			return p
		}
	}
	return ""
}

// accountSharing is the account whose transcripts are at a path: with the deepest projects directory, then
// the current one, then the first.
func accountSharing(p pathFlavor, path string, d *Detected) *DetectedAccount {
	var best *DetectedAccount
	for i, a := range d.Accounts {
		if !p.below(path, a.ProjectsDir) {
			continue
		}
		if best == nil || p.below(a.ProjectsDir, best.ProjectsDir) || a.ProjectsDir == best.ProjectsDir && d.isCurrent(a) {
			best = &d.Accounts[i]
		}
	}
	return best
}

func (d *Detected) isCurrent(a DetectedAccount) bool {
	return d.Current != nil && d.Current.Key == a.Key
}

// below says whether a normalised path is below dir, by text.
func (p pathFlavor) below(path, dir string) bool {
	return len(path) > len(dir) && strings.HasPrefix(path, strings.TrimSuffix(dir, p.sep())+p.sep())
}

// transcriptHome is the config directory of a path that has the form of a transcript, also of a subagent, else empty.
func (p pathFlavor) transcriptHome(path string) string {
	root, comps := p.split(path)
	n := len(comps)
	if n == 0 || !strings.HasSuffix(comps[n-1], ".jsonl") {
		return ""
	}
	for i := n - 3; i >= 0; i-- {
		if comps[i] != "projects" || !isSlug(comps[i+1]) {
			continue
		}
		id := comps[i+2]
		if i+3 == n {
			id = strings.TrimSuffix(id, ".jsonl")
		} else if comps[i+3] != "subagents" {
			continue
		}
		if sessionIDPattern.MatchString(id) {
			return root + strings.Join(comps[:i], p.sep())
		}
	}
	return ""
}

// isSlug says whether a folder has the name that Claude Code gives to that of an absolute path.
func isSlug(s string) bool {
	return strings.HasPrefix(s, "-") || len(s) > 2 && isLetter(s[0]) && s[1:3] == "--"
}
