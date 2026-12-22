package multiaccount

import (
	"bytes"
	"fmt"
	"io"
	"regexp"
	"slices"
	"sort"
	"strings"
)

// HandoverOptions are the options of HandoverSession.
type HandoverOptions struct {
	// Overwrite replaces a session that already exists in the destination account.
	Overwrite bool
	// Force proceeds although B3 reports an unknown session. It never overrides a live one.
	Force bool
	// FastForward moves a session back to an account that still holds an older copy: when every
	// destination transcript that has a source counterpart is a byte prefix of it (equal counts), every
	// destination location of the id is replaced as with Overwrite, otherwise the error is
	// SESSION_DIVERGED. It is ignored with Overwrite; with no pair of transcripts SESSION_EXISTS applies.
	// Right after the source liveness check it also refuses SESSION_LIVE for a session with this id in the
	// target that B3 reports live (or unknown without Force), and SESSION_EXISTS for a target transcript
	// under a project folder where the source has none.
	FastForward bool
}

// HandoverResult is the result of HandoverSession. Copied lists the files copied and Skipped the
// links, FIFOs and devices that were not, relative to the config home with "/" separators, sorted.
// Kept is nil except when somebody added to the old copy of the transcript in the destination while it was replaced, which
// only happens with FastForward: the full paths of the old transcripts, which stay beside the new ones. Tell the user where
// they are: lines in them may be missing from the session, and they can be deleted once the user has seen to that.
type HandoverResult struct {
	Copied  []string `json:"copied"`
	Skipped []string `json:"skipped"`
	Kept    []string `json:"kept,omitempty"`
}

var sessionIDPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$`)

type sessionLocation struct {
	rel string
	typ FileType
}

// layout is what the parents of the session locations of one account look like: the plain-dir
// slugs, and the parents that exist but are not plain directories (links, files), which are never
// locations and are reported in skipped.
type layout struct {
	slugs   []string
	blocked map[string]bool     // relative paths: "projects", "projects/<slug>", "tasks", ... false for a plain directory
	entries map[string]FileInfo // what is in projects
}

var sessionKindDirs = []string{"file-history", "session-env", "tasks"}

// lookAt is lstatOrNil with an IO_ERROR that names path, for what an operation that writes depends on (A3).
func (w *world) lookAt(path string) (*FileInfo, error) {
	fi, err := w.lstatOrNil(path)
	if err != nil {
		return nil, ioPath(err, path)
	}
	return fi, nil
}

func (w *world) layoutOf(root string) (layout, error) {
	l := layout{blocked: map[string]bool{}, entries: map[string]FileInfo{}}
	plain := func(rel string) (bool, error) {
		fi, err := w.lookAt(w.relPath(root, rel))
		if err != nil || fi == nil {
			return false, err
		}
		l.blocked[rel] = fi.Type != TypeDir
		if name, ok := strings.CutPrefix(rel, "projects/"); ok {
			l.entries[name] = *fi
		}
		return fi.Type == TypeDir, nil
	}
	if ok, err := plain("projects"); err != nil {
		return l, err
	} else if ok {
		dir := w.relPath(root, "projects")
		names, err := w.fs.ReadDir(dir)
		if err != nil && !isErrno(err, ENOENT, ENOTDIR) {
			return l, ioPath(err, dir)
		}
		sort.Strings(names)
		for _, n := range names {
			if ok, err := plain("projects/" + n); err != nil {
				return l, err
			} else if ok {
				l.slugs = append(l.slugs, n)
			}
		}
	}
	for _, k := range sessionKindDirs {
		if _, err := plain(k); err != nil {
			return l, err
		}
	}
	return l, nil
}

func parentOf(rel string) string {
	i := strings.LastIndexByte(rel, '/')
	return rel[:i]
}

// parentsOf are the directories in the config home that a location is in, outermost first.
func parentsOf(rel string) []string {
	if strings.HasPrefix(rel, "projects/") {
		return []string{"projects", parentOf(rel)}
	}
	return []string{parentOf(rel)}
}

func blockedParent(path string) error {
	return newError(CodeDestinationBlocked, path, "destination %s is not a plain directory", path)
}

// sameFile says whether the config homes have one and the same file at rel, whichever links lead to it.
func (w *world) sameFile(a, b, rel string) bool {
	x, ea := w.fs.Stat(w.relPath(a, rel))
	y, eb := w.fs.Stat(w.relPath(b, rel))
	return ea == nil && eb == nil && x.Same(y)
}

func isSourceBlocked(err error) bool {
	e, ok := err.(*Error)
	return ok && e.Code == CodeSourceBlocked
}

// sourceBlocked is the error for a session whose newest transcript in the config home src is behind a link: none of have,
// the transcripts that are not, is as new, and it is none of them. When there are none and it cannot be seen whether there is one
// behind a link, that is an IO_ERROR. dst can be empty.
func (w *world) sourceBlocked(id, from, src string, have []FileInfo, to, dst string) error {
	projects := w.relPath(src, "projects")
	top, err := w.fs.Lstat(projects)
	if err != nil {
		return nil
	}
	var closed error
	cannot := func(err error, path, link string) {
		if closed == nil && !isErrno(err, ENOENT, ENOTDIR) {
			closed = &Error{Code: CodeIOError, Path: path, Message: fmt.Sprintf("it cannot be seen whether session %q is behind the link %s: %v", id, link, err), cause: err}
		}
	}
	names, err := w.fs.ReadDir(projects)
	if err != nil && top.Type.IsLink() {
		cannot(err, projects, projects)
	}
	for _, n := range sorted(names) {
		link := projects
		if !top.Type.IsLink() {
			link = w.p.join(projects, n)
			if f, err := w.fs.Lstat(link); err != nil || !f.Type.IsLink() {
				continue
			}
		}
		rel := transcriptRel(n, id)
		f, err := w.fs.Lstat(w.relPath(src, rel))
		if err != nil {
			cannot(err, w.relPath(src, rel), link)
			continue
		}
		// the same file can be newer too, when somebody has written to it since have was looked at
		if f.Type != TypeFile || slices.ContainsFunc(have, func(h FileInfo) bool { return h.Same(f) || h.Mtime.UnixMilli() >= f.Mtime.UnixMilli() }) {
			continue
		}
		switch {
		case dst != "" && w.sameFile(src, dst, rel):
			return newError(CodeSourceBlocked, link, "%s is a link, and %q already has session %q: both accounts use the same folder, so there is nothing to move", link, to, id)
		case have != nil:
			return newError(CodeSourceBlocked, link, "a newer copy of session %q of %q is behind the link %s, and this library does not move sessions through links", id, from, link)
		}
		return newError(CodeSourceBlocked, link, "session %q of %q is behind the link %s, and this library does not move sessions through links", id, from, link)
	}
	if have != nil {
		return nil
	}
	return closed
}

// looksAt gives what is at each path, without those that are gone.
func (w *world) looksAt(paths ...string) (out []FileInfo) {
	for _, p := range paths {
		if fi, err := w.fs.Lstat(p); err == nil {
			out = append(out, fi)
		}
	}
	return out
}

func (sv homeSurvey) paths(w *world, id string) (out []string) {
	for _, slug := range sv.transcripts(id) {
		out = append(out, w.relPath(sv.root, transcriptRel(slug, id)))
	}
	return out
}

func sessionNotFound(id, from string) error {
	return newError(CodeSessionNotFound, "", "session %q not found in %q", id, from)
}

func transcriptRel(slug, id string) string { return "projects/" + slug + "/" + id + ".jsonl" }

// surveyOf finds the locations of a session in one config home, by lstat. Nothing behind a parent that is a link is
// one. A project folder that cannot be looked into is in closed.
func (w *world) surveyOf(root, id string, l layout) (s homeSurvey, err error) {
	s.root, s.layout = root, l
	look := func(rel string) (*sessionLocation, error) {
		p := w.relPath(root, rel)
		if !strings.HasPrefix(p, root+w.p.sep()) { // never outside the config home
			return nil, nil
		}
		fi, err := w.lookAt(p)
		if err != nil || fi == nil {
			return nil, err
		}
		return &sessionLocation{rel, fi.Type}, nil
	}
	for _, slug := range sorted(s.slugs) {
		t, err := look(transcriptRel(slug, id))
		var d *sessionLocation
		if err == nil {
			d, err = look("projects/" + slug + "/" + id)
		}
		if err != nil {
			s.closed = append(s.closed, slug)
			continue
		}
		for _, l := range []*sessionLocation{t, d} {
			if l != nil {
				s.locs = append(s.locs, *l)
			}
		}
	}
	for _, k := range sessionKindDirs {
		if s.blocked[k] {
			continue
		}
		l, err := look(k + "/" + id)
		if err != nil {
			return s, err
		}
		if l != nil {
			s.locs = append(s.locs, *l)
		}
	}
	return s, nil
}

func sorted(a []string) []string {
	out := slices.Clone(a)
	slices.Sort(out)
	return out
}

// spellAs gives the project folders of a destination the names that the source has for them. Where the file system
// ignores case -Dev and -dev are one folder, and what is replaced under one name must not be taken away under the
// other. Only the folders of the source that matter are looked for: those with a location, then the closed ones.
// The result is the name in l of each of them that is there.
func (w *world) spellAs(l *layout, root string, src homeSurvey) (map[string]string, error) {
	names := map[string]string{}
	if blocked, ok := l.blocked["projects"]; !ok || blocked { // not there, or not a directory
		return names, nil
	}
	listed := l.entries
	taken := map[string]string{} // the listed name that has got another one
	var matter []string
	for _, slug := range sorted(src.slugs) {
		if src.under(slug) {
			matter = append(matter, slug)
		}
	}
	for _, slug := range append(matter, src.closed...) {
		if _, ok := listed[slug]; ok {
			names[slug] = slug
			if n, ok := taken[slug]; ok {
				names[slug] = n
			}
			continue
		}
		fi, err := w.lookAt(w.relPath(root, "projects/"+slug))
		if err != nil {
			return nil, err
		}
		if fi == nil {
			continue
		}
		names[slug] = slug
		for n, e := range listed {
			if !e.Same(*fi) {
				continue
			}
			if other, ok := taken[n]; ok {
				names[slug] = other
				break
			}
			if names[n] == n { // an earlier one has this very name
				names[slug] = n
				break
			}
			taken[n] = slug
			l.slugs = slices.DeleteFunc(l.slugs, func(s string) bool { return s == n })
		}
		if names[slug] == slug {
			l.blocked["projects/"+slug] = fi.Type != TypeDir
			if fi.Type == TypeDir {
				l.slugs = append(l.slugs, slug)
			}
		}
	}
	return names, nil
}

func (w *world) relPath(root, rel string) string {
	return w.p.join(append([]string{root}, strings.Split(rel, "/")...)...)
}

func (w *world) removeAll(path string) error {
	fi, err := w.fs.Lstat(path)
	if err != nil {
		return err
	}
	switch fi.Type {
	case TypeDir:
		names, err := w.fs.ReadDir(path)
		if err != nil {
			return err
		}
		for _, n := range names {
			if err := w.removeAll(w.p.join(path, n)); err != nil {
				return err
			}
		}
		return w.fs.Rmdir(path)
	case TypeJunction:
		return w.fs.Rmdir(path)
	}
	return w.fs.Unlink(path)
}

// first sorts what is true before what is not.
func first(a, b bool) int {
	switch {
	case a == b:
		return 0
	case a:
		return -1
	}
	return 1
}

// canList fails when a directory in path, or path itself, cannot be listed, so that it could not be removed.
func (w *world) canList(path string) error {
	fi, err := w.lookAt(path)
	if err != nil || fi == nil || fi.Type != TypeDir {
		return err
	}
	names, err := w.fs.ReadDir(path)
	if err != nil {
		return ioPath(err, path)
	}
	for _, n := range names {
		if err := w.canList(w.p.join(path, n)); err != nil {
			return err
		}
	}
	return nil
}

// mkdirAll creates path and missing ancestors with mode 0700.
func (w *world) mkdirAll(path string, created *[]string) error {
	if _, err := w.fs.Lstat(path); err == nil {
		return nil
	}
	if par, ok := w.p.parent(path); ok {
		if err := w.mkdirAll(par, created); err != nil {
			return err
		}
	}
	if err := w.fs.Mkdir(path, 0o700); err != nil {
		if ErrnoOf(err) == EEXIST {
			return nil
		}
		return err
	}
	*created = append(*created, path)
	return nil
}

// stage copies the source tree at rel to dstPath (a temporary name), recording copied and skipped
// entries. Only regular files and directories are copied, decided by lstat, and source files are
// opened with O_NOFOLLOW and O_NONBLOCK. Any failure is IO_ERROR naming the failing path.
func (w *world) stage(src, dstPath, rel string, copied, skipped *[]string) error {
	sp := w.relPath(src, rel)
	fi, err := w.fs.Lstat(sp)
	if err != nil {
		return ioPath(err, sp)
	}
	switch fi.Type {
	case TypeDir:
		if err := w.fs.Mkdir(dstPath, 0o700); err != nil {
			return ioPath(err, dstPath)
		}
		names, err := w.fs.ReadDir(sp)
		if err != nil {
			return ioPath(err, sp)
		}
		for _, n := range names {
			if err := w.stage(src, w.p.join(dstPath, n), rel+"/"+n, copied, skipped); err != nil {
				return err
			}
		}
	case TypeFile:
		in, err := w.fs.Open(sp, OpenRead|OpenNoFollow|OpenNonBlock, 0)
		if err != nil {
			return ioPath(err, sp)
		}
		defer in.Close()
		data, err := io.ReadAll(in)
		if err != nil {
			return ioPath(err, sp)
		}
		out, err := w.fs.Open(dstPath, OpenCreateExcl, fi.Mode)
		if err != nil {
			return ioPath(err, dstPath)
		}
		_, err = out.Write(data)
		if err == nil {
			err = out.Sync()
		}
		if cerr := out.Close(); err == nil {
			err = cerr
		}
		if err != nil {
			return ioPath(err, dstPath)
		}
		*copied = append(*copied, rel)
	default:
		*skipped = append(*skipped, rel)
	}
	return nil
}

// readNoFollow reads a whole file opened with O_NOFOLLOW and O_NONBLOCK; a failure is IO_ERROR naming path.
func (w *world) readNoFollow(path string) ([]byte, error) {
	f, err := w.fs.Open(path, OpenRead|OpenNoFollow|OpenNonBlock, 0)
	if err != nil {
		return nil, ioPath(err, path)
	}
	defer f.Close()
	b, err := io.ReadAll(f)
	if err != nil {
		return nil, ioPath(err, path)
	}
	return b, nil
}

const compareSize = 64 << 10

// isPrefixFile says whether the content of one file starts that of the other. A failure is IO_ERROR naming the file.
func (w *world) isPrefixFile(old, new string) (bool, error) {
	n, err := w.fs.Open(new, OpenRead|OpenNoFollow|OpenNonBlock, 0)
	if err != nil {
		return false, ioPath(err, new)
	}
	defer n.Close()
	o, err := w.fs.Open(old, OpenRead|OpenNoFollow|OpenNonBlock, 0)
	if err != nil {
		return false, ioPath(err, old)
	}
	defer o.Close()
	return isPrefix(namedReader{o, old}, namedReader{n, new})
}

// namedReader gives IO_ERROR with a path.
type namedReader struct {
	io.Reader
	path string
}

func (r namedReader) Read(p []byte) (int, error) {
	n, err := r.Reader.Read(p)
	if err != nil && err != io.EOF {
		err = ioPath(err, r.path)
	}
	return n, err
}

// isPrefix reads both in pieces, since transcripts can be large.
func isPrefix(old, new io.Reader) (bool, error) {
	a, b := make([]byte, compareSize), make([]byte, compareSize)
	for {
		n, err := io.ReadFull(old, a)
		if err != nil && err != io.EOF && err != io.ErrUnexpectedEOF {
			return false, err
		}
		m, nerr := io.ReadFull(new, b[:n])
		if nerr != nil && nerr != io.EOF && nerr != io.ErrUnexpectedEOF {
			return false, nerr
		}
		if m < n || !bytes.Equal(a[:n], b[:n]) {
			return false, nil
		}
		if err != nil { // the old one ends here
			return true, nil
		}
	}
}

// ioPath makes an IO_ERROR with the given path.
func ioPath(err error, path string) error {
	return &Error{Code: CodeIOError, Path: path, Message: err.Error(), cause: err}
}

// What a destination holds of a session relative to a source (B8 targetHolds).
const (
	HoldsNone     = "none"
	HoldsPrefix   = "prefix"
	HoldsDiverged = "diverged"
	HoldsOther    = "other"
)

// homeSurvey is the read only view of the locations of one session id in a config home.
type homeSurvey struct {
	layout
	root   string
	locs   []sessionLocation
	closed []string // the project folders that cannot be looked into
}

// transcripts are the slugs with a transcript, in order.
func (s homeSurvey) transcripts(id string) []string {
	var out []string
	for _, slug := range sorted(s.slugs) {
		if slices.Contains(s.locs, sessionLocation{transcriptRel(slug, id), TypeFile}) {
			out = append(out, slug)
		}
	}
	return out
}

// under says whether there is a location in that project folder.
func (s homeSurvey) under(slug string) bool {
	return slices.ContainsFunc(s.locs, func(l sessionLocation) bool { return parentOf(l.rel) == "projects/"+slug })
}

type handoverSurvey struct{ src, dst homeSurvey }

// surveyHandover looks at the source and then at the destination (B4). What cannot be looked at is IO_ERROR when a
// handover could then lose something or leave it out. Another closed project folder is passed over.
func (w *world) surveyHandover(id, src, dst string) (sv handoverSurvey, err error) {
	unknown := func(s homeSurvey, slug string) error {
		p := w.relPath(s.root, transcriptRel(slug, id))
		return &Error{Code: CodeIOError, Path: p, Message: "whether the session is in this folder cannot be looked at"}
	}
	l, err := w.layoutOf(src)
	if err != nil {
		return sv, err
	}
	if sv.src, err = w.surveyOf(src, id, l); err != nil {
		return sv, err
	}
	if len(sv.src.closed) > 0 && len(sv.src.transcripts(id)) == 0 {
		return sv, unknown(sv.src, sv.src.closed[0]) // it may be there
	}
	if l, err = w.layoutOf(dst); err != nil {
		return sv, err
	}
	names, err := w.spellAs(&l, dst, sv.src)
	if err != nil {
		return sv, err
	}
	if sv.dst, err = w.surveyOf(dst, id, l); err != nil {
		return sv, err
	}
	for _, slug := range sv.src.closed {
		if n, ok := names[slug]; ok && sv.dst.under(n) { // it would be taken away without being compared
			return sv, unknown(sv.src, slug)
		}
	}
	for _, slug := range sv.dst.closed {
		if sv.src.under(slug) { // it would be written there
			return sv, unknown(sv.dst, slug)
		}
	}
	for _, slug := range sorted(sv.src.slugs) {
		if n, ok := names[slug]; ok && n != slug && sv.src.under(slug) {
			return sv, oneFolder(w.relPath(dst, "projects/"+slug), n)
		}
	}
	return sv, nil
}

// oneFolder says that two project folders of the source are one in the destination, which cannot hold both.
func oneFolder(path, other string) error {
	return newError(CodeDestinationBlocked, path, "%s is the same folder as %q there, and the source has the session in both: one of the two in the source has to be renamed or removed first", path, other)
}

// fastForwardState says what a fast-forward would do (B4, B8): none when the destination holds no
// location, diverged (with the first such destination transcript) when a destination transcript is
// not a byte prefix of its source counterpart, prefix when every pair is, other when locations exist
// but no source slug has a transcript in both.
func (w *world) fastForwardState(id string, sv handoverSurvey) (holds, divergedPath string, err error) {
	if len(sv.dst.locs) == 0 {
		return HoldsNone, "", nil
	}
	if _, ok := sv.unpaired(id); ok {
		return HoldsOther, "", nil
	}
	pairs := 0
	for _, slug := range sv.src.transcripts(id) {
		rel := transcriptRel(slug, id)
		sp, dp := w.relPath(sv.src.root, rel), w.relPath(sv.dst.root, rel)
		if !slices.Contains(sv.dst.locs, sessionLocation{rel, TypeFile}) {
			continue
		}
		pairs++
		if ok, err := w.isPrefixFile(dp, sp); err != nil {
			return "", "", err
		} else if !ok {
			return HoldsDiverged, dp, nil
		}
	}
	if pairs == 0 {
		return HoldsOther, "", nil
	}
	return HoldsPrefix, "", nil
}

// unpaired gives a project folder in which only the destination has a transcript. A fast-forward would delete it
// without comparing it with anything.
func (sv handoverSurvey) unpaired(id string) (slug string, ok bool) {
	for _, slug := range sv.dst.transcripts(id) {
		if !slices.Contains(sv.src.transcripts(id), slug) {
			return slug, true
		}
	}
	return "", false
}

// targetBlocked is the error for a destination parent that is no plain directory and would receive a location.
func (w *world) targetBlocked(id, to string, sv handoverSurvey) error {
	for _, l := range sv.src.locs {
		for _, par := range parentsOf(l.rel) {
			if !sv.dst.blocked[par] {
				continue
			}
			path := w.relPath(sv.dst.root, par)
			if slices.ContainsFunc(sv.src.transcripts(id), func(slug string) bool { return w.sameFile(sv.src.root, sv.dst.root, transcriptRel(slug, id)) }) {
				return newError(CodeDestinationBlocked, path, "%s is a link, and %q already has session %q: both accounts use the same folder, so there is nothing to move", path, to, id)
			}
			return blockedParent(path)
		}
	}
	return nil
}

// canReplace fails when a location in the destination cannot be taken away or replaced as a whole.
func (w *world) canReplace(dst homeSurvey) error {
	for _, l := range dst.locs {
		if err := w.canList(w.relPath(dst.root, l.rel)); err != nil {
			return err
		}
	}
	return nil
}

// HandoverSession copies a conversation from one account to another so claude --resume works under
// the destination (B4). It copies, never moves, and never touches the source.
//
// Checks run in this order: the id grammar (INVALID_SESSION_ID), the account gate for from then to,
// SAME_ACCOUNT, IO_ERROR when it cannot be seen what there is to copy or to replace, SOURCE_BLOCKED for a session whose
// newest transcript is behind a link (Path), SESSION_NOT_FOUND, SESSION_LIVE (a live session with this id in from, or an
// unknown one unless Force), DESTINATION_BLOCKED and SESSION_EXISTS (unless Overwrite). Only regular files and directories are
// copied; everything else is listed in Skipped. Each destination location is built under a
// temporary name. Then the old ones step aside, as <location>.old.<suffix>, the new ones are renamed in and the old
// ones are removed. A failure (IO_ERROR) leaves the destination as it was. An old one that cannot be removed stays
// under that name, and the handover has succeeded. So does, with FastForward, an old transcript that somebody has
// added to meanwhile, and Kept says where it is.
func HandoverSession(in Inputs, id, from, to string, opts HandoverOptions) (res *HandoverResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	if !sessionIDPattern.MatchString(id) {
		return nil, newError(CodeInvalidSessionID, "", "invalid session id %q", id)
	}
	source, err := w.gate(from)
	if err != nil {
		return nil, err
	}
	target, err := w.gate(to)
	if err != nil {
		return nil, err
	}
	from, to = source.name, target.name
	if w.sameAccount(from, to) {
		return nil, newError(CodeSameAccount, "", "%q and %q are the same account", from, to)
	}
	sv, err := w.surveyHandover(id, w.configHome(from), w.configHome(to))
	if err != nil {
		return nil, err
	}
	src, dst, srcLocs, dstLocs := sv.src.root, sv.dst.root, sv.src.locs, sv.dst.locs
	found := false
	for _, l := range srcLocs {
		found = found || l.typ == TypeFile || l.typ == TypeDir
	}
	if err := w.sourceBlocked(id, from, src, w.looksAt(sv.src.paths(w, id)...), to, dst); err != nil {
		return nil, err
	}
	if !found {
		return nil, sessionNotFound(id, from)
	}
	if err := w.notInUse(src, opts.Force, nil, &id); err != nil {
		return nil, err
	}
	if opts.FastForward && !opts.Overwrite {
		// the target's copy is about to be replaced: refuse while it is in use, and refuse a transcript
		// under a slug where the source has none (it would be deleted without being compared)
		if err := w.notInUse(dst, opts.Force, nil, &id); err != nil {
			return nil, err
		}
		if slug, ok := sv.unpaired(id); ok {
			return nil, newError(CodeSessionExists, "", "session %q has a transcript in %q under project %q that %q lacks", id, to, slug, from)
		}
	}
	if err := w.targetBlocked(id, to, sv); err != nil {
		return nil, err
	}
	overwrite := opts.Overwrite
	if len(dstLocs) > 0 && !overwrite && opts.FastForward {
		holds, divergedPath, err := w.fastForwardState(id, sv)
		if err != nil {
			return nil, err
		}
		if holds == HoldsDiverged {
			return nil, newError(CodeSessionDiverged, divergedPath, "%s is not a prefix of the source transcript", divergedPath)
		}
		overwrite = holds == HoldsPrefix
	}
	if len(dstLocs) > 0 && !overwrite {
		return nil, newError(CodeSessionExists, "", "session %q already exists in %q: FastForward goes on when the source continues it, also after an interrupted handover, and Overwrite replaces it", id, to)
	}
	if err := w.canReplace(sv.dst); err != nil {
		return nil, err
	}
	copied, skipped := []string{}, []string{}
	for k, is := range sv.src.blocked {
		if is {
			skipped = append(skipped, k)
		}
	}
	for _, slug := range sv.src.closed {
		skipped = append(skipped, "projects/"+slug)
	}
	type staged struct{ tmp, final, rel string }
	var stagedAll []staged
	var createdDirs []string
	cleanup := func() {
		for _, s := range stagedAll {
			_ = w.removeAll(s.tmp)
		}
		for i := len(createdDirs) - 1; i >= 0; i-- {
			_ = w.fs.Rmdir(createdDirs[i]) // only the parents this call made, and only if empty
		}
	}
	folders := map[string]FileInfo{} // the project folders that are written to
	for _, l := range srcLocs {
		if l.typ != TypeFile && l.typ != TypeDir {
			skipped = append(skipped, l.rel)
			continue
		}
		final := w.relPath(dst, l.rel)
		tmp := final + ".tmp." + w.tempSuffix()
		for _, rel := range parentsOf(l.rel) {
			par := w.relPath(dst, rel)
			err := w.mkdirAll(par, &createdDirs)
			var fi FileInfo
			if err == nil { // it can be another one than was looked at before
				fi, err = w.fs.Lstat(par)
			}
			if err != nil {
				cleanup()
				return nil, ioPath(err, par)
			}
			if fi.Type != TypeDir {
				cleanup()
				return nil, blockedParent(par)
			}
			// two that were not there before can turn out to be one, now that the first is made
			if slug, ok := strings.CutPrefix(rel, "projects/"); ok {
				for other, o := range folders {
					if other != slug && o.Same(fi) {
						cleanup()
						return nil, oneFolder(par, other)
					}
				}
				folders[slug] = fi
			}
		}
		stagedAll = append(stagedAll, staged{tmp, final, l.rel})
		if err := w.stage(src, tmp, l.rel, &copied, &skipped); err != nil {
			cleanup()
			return nil, err
		}
	}
	// The swap. Transcripts step aside last and come in first, so that whenever this process stops, the destination
	// has a transcript that a fast-forward can go on from, or nothing of the session.
	type step struct{ from, to string }
	var steps []step
	undo := func(cause error) error {
		var kept []string
		for _, s := range slices.Backward(steps) {
			if err := w.renameBack(s.to, s.from); err != nil && strings.HasPrefix(s.to, s.from+".old.") {
				kept = append(kept, s.to)
			}
		}
		cleanup()
		if kept != nil {
			return &Error{Code: CodeIOError, Path: kept[0], Message: "the old copy could not be put back and is in " + strings.Join(kept, ", ") + ": " + cause.Error(), cause: cause}
		}
		return cause
	}
	isTranscript := func(rel string) bool { return strings.HasPrefix(rel, "projects/") && strings.HasSuffix(rel, ".jsonl") }
	old := slices.Clone(dstLocs)
	slices.SortStableFunc(old, func(a, b sessionLocation) int { return first(!isTranscript(a.rel), !isTranscript(b.rel)) })
	slices.SortStableFunc(stagedAll, func(a, b staged) int { return first(isTranscript(a.rel), isTranscript(b.rel)) })
	for _, l := range old {
		p := w.relPath(dst, l.rel)
		aside := p + ".old." + w.tempSuffix()
		if err := w.fs.Rename(p, aside); err != nil { // a link itself, never what it leads to
			return nil, undo(ioPath(err, p))
		}
		steps = append(steps, step{p, aside})
	}
	asides := slices.Clone(steps)
	// A transcript can have got more lines since it was compared, so a fast-forward compares each pair again.
	paired := map[string]bool{} // where the old transcripts are that have a copy
	for i, l := range old {
		copyOf := slices.IndexFunc(stagedAll, func(s staged) bool { return s.rel == l.rel })
		if opts.Overwrite || !isTranscript(l.rel) || l.typ != TypeFile || copyOf < 0 {
			continue
		}
		p, aside := asides[i].from, asides[i].to
		paired[aside] = true
		ok, err := w.isPrefixFile(aside, stagedAll[copyOf].tmp)
		if err != nil {
			return nil, undo(ioPath(err, p))
		}
		if !ok {
			return nil, undo(newError(CodeSessionDiverged, p, "%s has changed while the session was copied", p))
		}
	}
	for _, s := range stagedAll {
		if fi, err := w.lookAt(s.final); err != nil {
			return nil, undo(err)
		} else if fi != nil {
			return nil, undo(newError(CodeSessionExists, "", "%s was made while the session was copied", s.final))
		}
		if err := w.fs.Rename(s.tmp, s.final); err != nil {
			return nil, undo(ioPath(err, s.final))
		}
		steps = append(steps, step{s.tmp, s.final})
	}
	var kept []string
	for _, s := range asides {
		if paired[s.to] { // somebody who has it open can still have added to it
			if ok, err := w.isPrefixFile(s.to, s.from); err != nil || !ok {
				kept = append(kept, s.to)
				continue
			}
		}
		_ = w.removeAll(s.to) // it is out of the way, so what cannot be removed does no harm
	}
	sort.Strings(copied)
	sort.Strings(skipped)
	sort.Strings(kept)
	return &HandoverResult{Copied: copied, Skipped: skipped, Kept: kept}, nil
}
