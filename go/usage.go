package multiaccount

import "math"

// UsageReport is what a usage provider says about one login (B2): when it looked, who it is and how
// much of each window is used. Any program that knows can be a provider.
type UsageReport struct {
	// Source names the provider, for example "usage-monitor".
	Source string `json:"source"`
	// FetchedAt is when the numbers were true, as an RFC 3339 instant.
	FetchedAt string `json:"fetchedAt"`
	// Windows holds each window by Claude Code's own key, such as "five_hour" and "seven_day".
	Windows map[string]UsageWindow `json:"windows"`
	// Limits holds the meters by kind, for a provider that knows them. Without it, limits of one model that
	// have no window of their own are not reported.
	Limits []UsageLimit `json:"limits,omitempty"`
}

// UsageLogin says whose usage is wanted from a [UsageSource].
type UsageLogin struct {
	// Account is the name asked for, nil when a resolution without a name was given.
	Account *string
	// Login is who is signed in, nil when nobody is.
	Login *Login
}

// UsageSource is a program's own usage provider (Inputs.UsageSource). It returns nil when it does not
// know. An error is returned to the caller of [Usage].
type UsageSource func(UsageLogin) (*UsageReport, error)

const sourceClaudeCode = "claude-code"

func (w *world) usageReportPath(l Login) string {
	return w.p.join(OSDirs(w.in).State, "usage", l.key()+".json")
}

func (w *world) staleAt(ms float64) bool {
	age := float64(w.now.UnixMilli()) - ms
	return age < 0 || age > 3600000
}

// reportInfo turns a report into the result of Usage, nil when it has no source or no valid time.
func (w *world) reportInfo(r *UsageReport) *UsageInfo {
	if r == nil || r.Source == "" {
		return nil
	}
	at, ok := parseInstant(r.FetchedAt)
	if !ok {
		return nil
	}
	ms := float64(at.UnixMilli())
	out := &UsageInfo{Source: r.Source, FetchedAt: strp(formatMillis(ms)), Windows: map[string]UsageWindow{}, Limits: []UsageLimit{}, Stale: w.staleAt(ms)}
	for k, v := range r.Windows {
		if v.Utilization != nil && (math.IsNaN(*v.Utilization) || math.IsInf(*v.Utilization, 0)) {
			v.Utilization = nil
		}
		out.Windows[k] = v
	}
	for _, l := range r.Limits {
		if l.Kind == "" {
			continue
		}
		if l.Percent != nil && (math.IsNaN(*l.Percent) || math.IsInf(*l.Percent, 0)) {
			l.Percent = nil
		}
		if l.ScopeKey != nil && *l.ScopeKey == "" {
			l.ScopeKey = nil
		}
		out.Limits = append(out.Limits, l)
	}
	return out
}

// publishedUsage reads the report published for a login, nil when there is none to trust.
func (w *world) publishedUsage(l *Login) *UsageInfo {
	if l == nil {
		return nil
	}
	d, ok := w.readJSONObject(w.usageReportPath(*l))
	if !ok {
		return nil
	}
	if v, ok := numberValue(d["version"]); !ok || v != 2 || d["accountUuid"] != l.AccountUUID || d["organizationUuid"] != l.OrganizationUUID {
		return nil
	}
	source, _ := d["source"].(string)
	at, _ := d["fetchedAt"].(string)
	return w.reportInfo(&UsageReport{Source: source, FetchedAt: at, Windows: usageWindows(d["windows"], "resetsAt"), Limits: reportLimits(d["limits"])})
}

// objects gives the objects of a decoded list.
func objects(v any) []map[string]any {
	var out []map[string]any
	list, _ := v.([]any)
	for _, x := range list {
		if m, ok := x.(map[string]any); ok {
			out = append(out, m)
		}
	}
	return out
}

func usageLimit(m map[string]any, scopeKey, resetKey string, percentKeys ...string) (UsageLimit, bool) {
	kind, _ := m["kind"].(string)
	l := UsageLimit{Kind: kind, ScopeKey: strField(m, scopeKey), Percent: firstNumber(m, percentKeys...), ResetsAt: strField(m, resetKey)}
	if l.ScopeKey != nil && *l.ScopeKey == "" {
		l.ScopeKey = nil
	}
	return l, kind != ""
}

// cachedLimits reads Claude Code's list, leaving out meters of one surface: they do not limit an account.
func cachedLimits(v any) []UsageLimit {
	out := []UsageLimit{}
	for _, m := range objects(v) {
		if scope, _ := m["scope"].(map[string]any); scope["surface"] != nil {
			continue
		}
		if l, ok := usageLimit(m, "scope_key", "resets_at", "percent_precise", "percent"); ok {
			out = append(out, l)
		}
	}
	return out
}

func reportLimits(v any) []UsageLimit {
	out := []UsageLimit{}
	for _, m := range objects(v) {
		if l, ok := usageLimit(m, "scopeKey", "resetsAt", "percent"); ok {
			out = append(out, l)
		}
	}
	return out
}

// firstNumber is the first of the keys that holds a number.
func firstNumber(m map[string]any, keys ...string) *float64 {
	for _, k := range keys {
		if f, ok := numberValue(m[k]); ok {
			return &f
		}
	}
	return nil
}

// usageWindows reads an object of windows, leaving out what is not an object. Claude Code rounds utilization
// up, so its precise value is used when there is one.
func usageWindows(v any, resetKey string) map[string]UsageWindow {
	out := map[string]UsageWindow{}
	m, _ := v.(map[string]any)
	for k, v := range m {
		x, ok := v.(map[string]any)
		if !ok {
			continue
		}
		keys := []string{"utilization"}
		if resetKey == "resets_at" {
			keys = []string{"utilization_precise", "utilization"}
		}
		out[k] = UsageWindow{Utilization: firstNumber(x, keys...), ResetsAt: strField(x, resetKey)}
	}
	return out
}

// usageAt picks among the sources in B2's order: the program's own, then the published report unless
// Claude Code's cache is the better one.
func (w *world) usageAt(gc string, name *string) (*UsageInfo, error) {
	if gc == "" {
		return nil, nil
	}
	d, _ := w.readJSONObject(gc)
	login := configLogin(d)
	if w.in.UsageSource != nil {
		r, err := w.in.UsageSource(UsageLogin{Account: name, Login: login})
		if err != nil {
			return nil, err
		}
		if info := w.reportInfo(r); info != nil {
			return info, nil
		}
	}
	return w.recordedUsage(d, login), nil
}

// recordedUsage is the better one of the published report and Claude Code's cache.
func (w *world) recordedUsage(d map[string]any, login *Login) *UsageInfo {
	cache, pub := w.cachedUsage(d), w.publishedUsage(login)
	if pub == nil || cache != nil && !cache.Stale && (pub.Stale || *cache.FetchedAt > *pub.FetchedAt) {
		return cache
	}
	return pub
}

// usageOf is the usage of one account that is signed in at several homes: each has its own cache, and the
// freshest is used.
func (w *world) usageOf(homes []*acct) (*UsageInfo, error) {
	login := w.loginAt(w.globalConfigPath(homes[0].name))
	if w.in.UsageSource != nil {
		r, err := w.in.UsageSource(UsageLogin{Login: login})
		if err != nil {
			return nil, err
		}
		if info := w.reportInfo(r); info != nil {
			return info, nil
		}
	}
	at := func(u *UsageInfo) string {
		if u.FetchedAt == nil {
			return ""
		}
		return *u.FetchedAt
	}
	var best *UsageInfo
	for _, a := range homes {
		d, _ := w.readJSONObject(w.globalConfigPath(a.name))
		u := w.recordedUsage(d, login)
		if u != nil && (best == nil || best.Stale && !u.Stale || best.Stale == u.Stale && at(u) > at(best)) {
			best = u
		}
	}
	return best, nil
}

// PublishUsage publishes a report for every tool on the machine (B2): it replaces
// the file of that login in <state>/usage/, and [Usage] prefers it over Claude Code's cache while it is the
// newer of the two. The path is returned. A report or login that is not valid is INVALID_ENTRY.
func PublishUsage(in Inputs, login Login, report UsageReport) (path string, err error) {
	defer func() { err = ioErr(err) }()
	at, ok := parseInstant(report.FetchedAt)
	if !ok || report.Source == "" || !login.valid() {
		return "", newError(CodeInvalidEntry, "", "invalid usage report")
	}
	valid := func(percent *float64, resetsAt *string) bool {
		if percent != nil && !(*percent >= 0 && !math.IsInf(*percent, 0)) {
			return false
		}
		if resetsAt == nil {
			return true
		}
		_, ok := parseInstant(*resetsAt)
		return ok
	}
	windows := map[string]UsageWindow{}
	for k, v := range report.Windows {
		if !valid(v.Utilization, v.ResetsAt) {
			return "", newError(CodeInvalidEntry, "", "invalid window %q in usage report", k)
		}
		windows[k] = v
	}
	for _, l := range report.Limits {
		if l.Kind == "" || l.ScopeKey != nil && *l.ScopeKey == "" || !valid(l.Percent, l.ResetsAt) {
			return "", newError(CodeInvalidEntry, "", "invalid limit %q in usage report", l.Kind)
		}
	}
	w := newWorld(in)
	path = w.usageReportPath(login)
	dir := w.p.dirname(path)
	if err := w.mkdirState(dir, w.p.dirname(dir), dir); err != nil {
		return "", err
	}
	data, err := marshalPlain(map[string]any{
		"version": 2, "accountUuid": login.AccountUUID, "organizationUuid": login.OrganizationUUID, "source": report.Source,
		"fetchedAt": formatMillis(float64(at.UnixMilli())), "windows": windows, "limits": nonNil(report.Limits),
	})
	if err != nil {
		return "", err
	}
	// no lock: the whole file is replaced, and the last writer wins
	if err := w.writeUnderLock(path, append(data, '\n')); err != nil {
		return "", err
	}
	return path, nil
}
