package multiaccount

import (
	"slices"
	"sort"
	"time"
)

// PickResult is the result of Pick, Next, PickFrom and NextFrom. Account is nil when none is
// available.
type PickResult struct {
	Account *string `json:"account"`
}

// members returns the pool's members in order: priority descending, then name bytewise. Members
// are default and the ok accounts with a valid spec naming the pool, each alias group counted once
// through its representative. An invalid spec file anywhere is SPEC_FILE_INVALID.
func (w *world) members(pool string) ([]string, error) {
	if !ValidName(pool) {
		return nil, newError(CodeInvalidName, "", "invalid pool name %q", pool)
	}
	// a list of members cannot say that one is missing
	if err := w.unlisted(w.nameDirs()...); err != nil {
		return nil, err
	}
	for _, a := range w.listAccounts() {
		if a.state == StateOK {
			if sp := w.spec(a); sp.invalid {
				return nil, newError(CodeSpecFileInvalid, sp.path, "invalid spec file")
			}
		}
	}
	type member struct {
		name string
		prio int64
	}
	var ms []member
	for _, a := range w.primaries() {
		sp := w.spec(a)
		if !sp.present || sp.data["pool"] != pool {
			continue
		}
		var prio int64
		if p, has := sp.data["priority"]; has {
			prio, _ = specPriority(p)
		}
		ms = append(ms, member{a.name, prio})
	}
	sort.SliceStable(ms, func(i, j int) bool {
		if ms[i].prio != ms[j].prio {
			return ms[i].prio > ms[j].prio
		}
		return ms[i].name < ms[j].name
	})
	out := make([]string, len(ms))
	for i, m := range ms {
		out[i] = m.name
	}
	return out, nil
}

func (w *world) firstAvailable(cands []string, now time.Time, model string) *PickResult {
	for _, n := range cands {
		if !w.refused(w.account(n)) && w.isAvailable(w.limitsFile(n), now, model) {
			return &PickResult{Account: strp(n)}
		}
	}
	return &PickResult{}
}

// otherLoginsFirst moves the candidates that share current's login behind the others, keeping the order. A
// limit belongs to the login, so they are no way around one.
func (w *world) otherLoginsFirst(cands []string, current string) []string {
	if _, err := w.gate(current); err != nil {
		return cands
	}
	login := w.limitsFile(w.known(current)).login
	if login == nil {
		return cands
	}
	var others, same []string
	for _, c := range cands {
		if l := w.limitsFile(w.known(c)).login; l != nil && *l == *login {
			same = append(same, c)
		} else {
			others = append(others, c)
		}
	}
	return append(others, same...)
}

// nextOf orders the candidates after current first, then those up to and including it, wrapping;
// a current outside the list starts from the top. Members with current's login come last.
func (w *world) nextOf(list []string, current string, now time.Time, model string) *PickResult {
	cands := list
	if i := slices.Index(list, current); i >= 0 {
		cands = append(append([]string{}, list[i+1:]...), list[:i+1]...)
	}
	return w.firstAvailable(w.otherLoginsFirst(cands, current), now, model)
}

// Pick returns the available pool member with the highest priority, ties broken by name (B6). When the accounts
// cannot all be listed it is IO_ERROR, as for Next and PoolMembers.
func Pick(in Inputs, pool string, now time.Time, model string) (res *PickResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	m, err := w.members(pool)
	if err != nil {
		return nil, err
	}
	return w.firstAvailable(m, now, model), nil
}

// Next returns the next available member after current in pick order, wrapping (B6). It returns
// current itself when it is the only available member, and starts from the top when current is not
// a member.
func Next(in Inputs, pool, current string, now time.Time, model string) (res *PickResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	m, err := w.members(pool)
	if err != nil {
		return nil, err
	}
	a, err := w.gate(current)
	switch {
	case err != nil:
		if err := ioOnly(err); err != nil {
			return nil, err
		}
	case a.rep != nil && !slices.Contains(m, current):
		current = a.rep.name
	}
	return w.nextOf(m, current, now, model), nil
}

// checkNames validates every candidate name (INVALID_NAME). A candidate that is not default or an
// ok account is never available and is skipped by the pick functions, with no error.
func (w *world) checkNames(candidates []string) error {
	for _, n := range candidates {
		if err := w.checkName(n); err != nil {
			return err
		}
	}
	return nil
}

func (w *world) firstUsableAvailable(cands []string, now time.Time, model string) (*PickResult, error) {
	for _, n := range cands {
		ok, err := w.usable(n)
		if err != nil {
			return nil, err
		}
		if ok && w.isAvailable(w.limitsFile(w.known(n)), now, model) {
			return &PickResult{Account: strp(n)}, nil
		}
	}
	return &PickResult{}, nil
}

// PickFrom returns the first available candidate of an ordered list, normally the Candidates of a
// resolution (B6). Names are validated (INVALID_NAME); candidates that are not usable accounts are
// skipped, and so is a home where another account is signed in than the one it is meant for, or whose spec file is
// invalid. An empty list gives nil.
// A candidate that cannot be followed because something cannot be listed is IO_ERROR (A2).
func PickFrom(in Inputs, candidates []string, now time.Time, model string) (res *PickResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	if err := w.checkNames(candidates); err != nil {
		return nil, err
	}
	return w.firstUsableAvailable(candidates, now, model)
}

// NextFrom returns the next available candidate after current in the list, wrapping (B6). An alias
// group is one account: the position is the first candidate that is the same account as current,
// the candidates after it come first, then those before it, each skipping any that are the same
// account as current, and finally the candidate at the position itself. Without a match all
// candidates are tried in order. Unusable candidates are skipped. Candidates with current's login come after
// all others.
func NextFrom(in Inputs, candidates []string, current string, now time.Time, model string) (res *PickResult, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	if err := w.checkNames(candidates); err != nil {
		return nil, err
	}
	// every one of them is compared with current, so none may be left unknown
	for _, c := range append([]string{current}, candidates...) {
		if _, err := w.gate(c); ioOnly(err) != nil {
			return nil, ioOnly(err)
		}
	}
	same := func(c string) bool { return c == current || w.sameAccount(w.known(c), w.known(current)) }
	pos := -1
	for i, c := range candidates {
		if same(c) {
			pos = i
			break
		}
	}
	if pos < 0 {
		return w.firstUsableAvailable(w.otherLoginsFirst(candidates, current), now, model)
	}
	var order []string
	for _, c := range append(append([]string{}, candidates[pos+1:]...), candidates[:pos]...) {
		if !same(c) {
			order = append(order, c)
		}
	}
	order = append(order, candidates[pos])
	return w.firstUsableAvailable(w.otherLoginsFirst(order, current), now, model)
}

// PoolMembersResult is the result of PoolMembers.
type PoolMembersResult struct {
	Members []string `json:"members"`
}

// PoolMembers lists the members of a pool in pick order, without availability (B6). Errors are
// those of [Pick].
func PoolMembers(in Inputs, pool string) (res *PoolMembersResult, err error) {
	defer func() { err = ioErr(err) }()
	m, err := newWorld(in).members(pool)
	if err != nil {
		return nil, err
	}
	return &PoolMembersResult{Members: nonNil(m)}, nil
}
