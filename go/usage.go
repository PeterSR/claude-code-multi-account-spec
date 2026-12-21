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
	out := &UsageInfo{Source: r.Source, FetchedAt: strp(formatMillis(ms)), Windows: map[string]UsageWindow{}, Stale: w.staleAt(ms)}
	for k, v := range r.Windows {
		if v.Utilization != nil && (math.IsNaN(*v.Utilization) || math.IsInf(*v.Utilization, 0)) {
			v.Utilization = nil
		}
		out.Windows[k] = v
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
	return w.reportInfo(&UsageReport{Source: source, FetchedAt: at, Windows: usageWindows(d["windows"], "resetsAt")})
}

// usageWindows reads an object of windows, leaving out what is not an object.
func usageWindows(v any, resetKey string) map[string]UsageWindow {
	out := map[string]UsageWindow{}
	m, _ := v.(map[string]any)
	for k, v := range m {
		x, ok := v.(map[string]any)
		if !ok {
			continue
		}
		uw := UsageWindow{ResetsAt: strField(x, resetKey)}
		if f, ok := numberValue(x["utilization"]); ok {
			uw.Utilization = &f
		}
		out[k] = uw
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
	cache, pub := w.cachedUsage(d), w.publishedUsage(login)
	if pub == nil || cache != nil && !cache.Stale && (pub.Stale || *cache.FetchedAt > *pub.FetchedAt) {
		return cache, nil
	}
	return pub, nil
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
	windows := map[string]UsageWindow{}
	for k, v := range report.Windows {
		if v.Utilization != nil && !(*v.Utilization >= 0 && !math.IsInf(*v.Utilization, 0)) {
			return "", newError(CodeInvalidEntry, "", "invalid utilization in usage report")
		}
		if v.ResetsAt != nil {
			if _, ok := parseInstant(*v.ResetsAt); !ok {
				return "", newError(CodeInvalidEntry, "", "invalid resetsAt in usage report")
			}
		}
		windows[k] = v
	}
	w := newWorld(in)
	path = w.usageReportPath(login)
	dir := w.p.dirname(path)
	if err := w.mkdirState(dir, w.p.dirname(dir), dir); err != nil {
		return "", err
	}
	data, err := marshalPlain(map[string]any{
		"version": 2, "accountUuid": login.AccountUUID, "organizationUuid": login.OrganizationUUID, "source": report.Source,
		"fetchedAt": formatMillis(float64(at.UnixMilli())), "windows": windows,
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
