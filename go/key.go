package multiaccount

// ConfigDirKey gives the key to store data about a config directory under (A2): its real path, with links and
// junctions followed. It is the Key of an account from [Detect], for a directory that comes from somewhere else,
// such as a setting of your own. The directory can be missing. A path that is not absolute is INVALID_ENTRY.
func ConfigDirKey(in Inputs, dir string) (string, error) {
	w := newWorld(in)
	if err := w.checkAbs(dir); err != nil {
		return "", err
	}
	return w.key(dir), nil
}

func (w *world) checkAbs(dir string) error {
	if !w.p.isAbs(dir) {
		return newError(CodeInvalidEntry, "", "the directory must be an absolute path, got %q", dir)
	}
	return nil
}

// maxLinks is how many links are followed before it counts as a loop.
const maxLinks = 40

// key is the real path of dir. Links are followed as far as they lead, so that a directory on a drive that is not
// there now keeps its key. What cannot be resolved is added to the real path of its parent as it is.
func (w *world) key(dir string) string {
	hops := 0
	var real func(p string) string
	real = func(p string) string {
		r, err := w.fs.Realpath(p)
		if err == nil {
			return r
		}
		par, ok := w.p.parent(p)
		if !ok {
			return p
		}
		_, comps := w.p.split(p)
		par = real(par)
		p = w.p.join(par, comps[len(comps)-1])
		if t, lerr := w.fs.Readlink(p); lerr == nil && isErrno(err, ENOENT, ENOTDIR) && hops < maxLinks {
			hops++
			if !w.p.isAbs(t) {
				t = w.p.join(par, t)
			}
			return real(w.p.normalize(t))
		}
		return p
	}
	return real(w.p.normalize(dir))
}
