package multiaccount

import (
	"bytes"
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
type HandoverResult struct {
	Copied  []string `json:"copied"`
	Skipped []string `json:"skipped"`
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
	blocked map[string]bool // relative paths: "projects", "projects/<slug>", "tasks", ... false for a plain directory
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
	l := layout{blocked: map[string]bool{}}
	plain := func(rel string) (bool, error) {
		fi, err := w.lookAt(w.relPath(root, rel))
		if err != nil || fi == nil {
			return false, err
		}
		l.blocked[rel] = fi.Type != TypeDir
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

func transcriptRel(slug, id string) string { return "projects/" + slug + "/" + id + ".jsonl" }

// surveyOf finds the locations of a session in one config home, by lstat, under the slugs given besides its own.
// Nothing behind a parent that is a link is one. A project folder that cannot be looked into is in closed.
func (w *world) surveyOf(root, id string, slugs []string) (s homeSurvey, err error) {
	s.root = root
	if s.layout, err = w.layoutOf(root); err != nil {
		return s, err
	}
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
	if !s.blocked["projects"] {
		for _, slug := range union(s.slugs, slugs) {
			if s.blocked["projects/"+slug] {
				continue
			}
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

func union(a, b []string) []string {
	out := slices.Concat(a, b)
	slices.Sort(out)
	return slices.Compact(out)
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

// canList fails when a directory in path, or path itself, cannot be listed, so that removeAll would stop halfway.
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
	for _, slug := range union(s.slugs, nil) {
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
	if sv.src, err = w.surveyOf(src, id, nil); err != nil {
		return sv, err
	}
	if len(sv.src.closed) > 0 && len(sv.src.transcripts(id)) == 0 {
		return sv, unknown(sv.src, sv.src.closed[0]) // it may be there
	}
	if sv.dst, err = w.surveyOf(dst, id, sv.src.slugs); err != nil {
		return sv, err
	}
	for _, slug := range sv.src.closed {
		if sv.dst.under(slug) { // it would be taken away without being compared
			return sv, unknown(sv.src, slug)
		}
	}
	for _, slug := range sv.dst.closed {
		if sv.src.under(slug) { // it would be written there
			return sv, unknown(sv.dst, slug)
		}
	}
	return sv, nil
}

// fastForwardState says what a fast-forward would do (B4, B8): none when the destination holds no
// location, diverged (with the first such destination transcript) when a destination transcript is
// not a byte prefix of its source counterpart, prefix when every pair is, other when locations exist
// but no source slug has a transcript in both.
func (w *world) fastForwardState(id string, sv handoverSurvey) (holds, divergedPath string, err error) {
	if len(sv.dst.locs) == 0 {
		return HoldsNone, "", nil
	}
	pairs := 0
	for _, slug := range sv.src.transcripts(id) {
		rel := transcriptRel(slug, id)
		sp, dp := w.relPath(sv.src.root, rel), w.relPath(sv.dst.root, rel)
		if !slices.Contains(sv.dst.locs, sessionLocation{rel, TypeFile}) {
			continue
		}
		pairs++
		sb, err := w.readNoFollow(sp)
		if err != nil {
			return "", "", err
		}
		db, err := w.readNoFollow(dp)
		if err != nil {
			return "", "", err
		}
		if !bytes.HasPrefix(sb, db) {
			return HoldsDiverged, dp, nil
		}
	}
	if pairs == 0 {
		return HoldsOther, "", nil
	}
	return HoldsPrefix, "", nil
}

// HandoverSession copies a conversation from one account to another so claude --resume works under
// the destination (B4). It copies, never moves, and never touches the source.
//
// Checks run in this order: the id grammar (INVALID_SESSION_ID), the account gate for from then to,
// SAME_ACCOUNT, IO_ERROR when it cannot be seen what there is to copy or to replace, SESSION_NOT_FOUND,
// SESSION_LIVE (a live session with this id in from, or an unknown
// one unless Force) and SESSION_EXISTS (unless Overwrite). Only regular files and directories are
// copied; everything else is listed in Skipped. Each destination location is built under a
// temporary name and swapped in, and with Overwrite the old one is removed only after its
// replacement is complete, so a failed copy (IO_ERROR) leaves the destination as it was.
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
	if !found {
		return nil, newError(CodeSessionNotFound, "", "session %q not found in %q", id, from)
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
		for _, slug := range sv.dst.transcripts(id) {
			if !slices.Contains(sv.src.transcripts(id), slug) {
				return nil, newError(CodeSessionExists, "", "session %q has a transcript in %q under project %q that %q lacks", id, to, slug, from)
			}
		}
	}
	// a destination parent that is a link (or file) and would receive a location is an error
	for _, l := range srcLocs {
		parents := []string{parentOf(l.rel)}
		if strings.HasPrefix(l.rel, "projects/") {
			parents = []string{"projects", parentOf(l.rel)}
		}
		for _, par := range parents {
			if sv.dst.blocked[par] {
				return nil, newError(CodeDestinationBlocked, w.relPath(dst, par), "destination %s is not a plain directory", par)
			}
		}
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
		return nil, newError(CodeSessionExists, "", "session %q already exists in %q", id, to)
	}
	for _, l := range dstLocs { // each is taken away or replaced: all of it or nothing
		if err := w.canList(w.relPath(dst, l.rel)); err != nil {
			return nil, err
		}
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
	for _, l := range srcLocs {
		if l.typ != TypeFile && l.typ != TypeDir {
			skipped = append(skipped, l.rel)
			continue
		}
		final := w.relPath(dst, l.rel)
		tmp := final + ".tmp." + w.tempSuffix()
		if par, ok := w.p.parent(final); ok {
			if err := w.mkdirAll(par, &createdDirs); err != nil {
				cleanup()
				return nil, ioPath(err, par)
			}
		}
		stagedAll = append(stagedAll, staged{tmp, final, l.rel})
		if err := w.stage(src, tmp, l.rel, &copied, &skipped); err != nil {
			cleanup()
			return nil, err
		}
	}
	for _, s := range stagedAll {
		if fi, err := w.lookAt(s.final); err != nil {
			cleanup()
			return nil, err
		} else if fi != nil {
			if err := w.removeAll(s.final); err != nil {
				cleanup()
				return nil, ioPath(err, s.final)
			}
		}
		if err := w.fs.Rename(s.tmp, s.final); err != nil {
			cleanup()
			return nil, ioPath(err, s.final)
		}
	}
	// with overwrite every existing destination location goes, also those that got no replacement
	// (the source had a link there, or nothing)
	if overwrite {
		for _, l := range dstLocs {
			if !slices.ContainsFunc(stagedAll, func(s staged) bool { return s.rel == l.rel }) {
				if err := w.removeAll(w.relPath(dst, l.rel)); err != nil {
					return nil, ioPath(err, w.relPath(dst, l.rel))
				}
			}
		}
	}
	sort.Strings(copied)
	sort.Strings(skipped)
	return &HandoverResult{Copied: copied, Skipped: skipped}, nil
}
