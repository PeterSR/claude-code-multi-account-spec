package multiaccount

import (
	"encoding/json"
	"reflect"
	"time"
)

// IdentityInfo is the oauthAccount of an account's global config file, under Claude Code's names (B2).
type IdentityInfo struct {
	EmailAddress              *string `json:"emailAddress"`
	AccountUUID               *string `json:"accountUuid"`
	OrganizationName          *string `json:"organizationName"`
	OrganizationUUID          *string `json:"organizationUuid"`
	OrganizationType          *string `json:"organizationType"`
	BillingType               *string `json:"billingType"`
	UserRateLimitTier         *string `json:"userRateLimitTier"`
	OrganizationRateLimitTier *string `json:"organizationRateLimitTier"`
}

func strField(m map[string]any, k string) *string {
	if s, ok := m[k].(string); ok {
		return &s
	}
	return nil
}

// globalConfigOf gates name and returns its effective global config file.
func (w *world) globalConfigOf(name string) (string, error) {
	a, err := w.gate(name)
	if err != nil {
		return "", err
	}
	return w.globalConfigPath(a.name), nil
}

func (w *world) identityAt(gc string) *IdentityInfo {
	if gc == "" {
		return nil
	}
	d, ok := w.readJSONObject(gc)
	if !ok {
		return nil
	}
	o, ok := d["oauthAccount"].(map[string]any)
	if !ok {
		return nil
	}
	return &IdentityInfo{
		EmailAddress: strField(o, "emailAddress"), AccountUUID: strField(o, "accountUuid"), OrganizationName: strField(o, "organizationName"),
		OrganizationUUID: strField(o, "organizationUuid"), OrganizationType: strField(o, "organizationType"),
		BillingType: strField(o, "billingType"), UserRateLimitTier: strField(o, "userRateLimitTier"),
		OrganizationRateLimitTier: strField(o, "organizationRateLimitTier"),
	}
}

// Identity reads oauthAccount from the account's global config file (A1). It returns nil when
// there is no data. No credential is read, so a status line never triggers a keychain prompt.
func Identity(in Inputs, name string) (info *IdentityInfo, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	gc, err := w.globalConfigOf(name)
	if err != nil {
		return nil, err
	}
	return w.identityAt(gc), nil
}

// IdentityFor is Identity for an account from [Detect] or a resolution: it reads the GlobalConfig given there,
// which can be another file than the one the name leads to, for example with CLAUDE_CONFIG_DIR=$HOME/.claude. A
// status line should use it. Without a global config (a pool, a relative directory) it gives nil.
func IdentityFor(in Inputs, a AccountPlace) (info *IdentityInfo, err error) {
	defer func() { err = ioErr(err) }()
	p, ok := placeOf(a)
	if !ok {
		return nil, nil
	}
	return newWorld(in).identityAt(p.globalConfig), nil
}

// UsageWindow is one rate-limit window of the usage cache.
type UsageWindow struct {
	Utilization *float64 `json:"utilization"`
	ResetsAt    *string  `json:"resetsAt"`
}

// UsageLimit is one meter of Claude Code's own list of limits (B2).
type UsageLimit struct {
	// Kind is Claude Code's name for the meter, such as "session", "weekly_all" or "weekly_scoped".
	Kind string `json:"kind"`
	// ScopeKey is Claude Code's short key for what the meter is limited to, such as "fable", nil for all.
	ScopeKey *string  `json:"scopeKey"`
	Percent  *float64 `json:"percent"`
	ResetsAt *string  `json:"resetsAt"`
}

// UsageInfo is how much of its limits an account has used (B2).
type UsageInfo struct {
	// Source is who said so: a provider's name, or "claude-code" for Claude Code's own cache.
	Source string `json:"source"`
	// FetchedAt is when it was fetched, RFC 3339 UTC with milliseconds, nil if the cache does not say.
	FetchedAt *string `json:"fetchedAt"`
	// Data is Claude Code's cachedUsageUtilization object verbatim, null from any other source.
	Data json.RawMessage `json:"data"`
	// Windows holds each window by key; empty when there is none.
	Windows map[string]UsageWindow `json:"windows"`
	// Limits holds the meters Claude Code reports by kind, which also name limits of one model.
	Limits []UsageLimit `json:"limits"`
	// Stale says it should not be trusted: no fetch time, a fetch time in the future or more
	// than an hour old, or an accountUuid that is not the logged-in account's.
	Stale bool `json:"stale"`
}

// cachedUsage reads cachedUsageUtilization from a parsed global config.
func (w *world) cachedUsage(d map[string]any) *UsageInfo {
	u, ok := d["cachedUsageUtilization"].(map[string]any)
	if !ok {
		return nil
	}
	raw, err := marshalPlain(u)
	if err != nil {
		return nil
	}
	out := &UsageInfo{Source: sourceClaudeCode, Data: raw, Windows: usageWindows(u["utilization"], "resets_at"), Limits: []UsageLimit{}, Stale: true}
	if m, ok := u["utilization"].(map[string]any); ok {
		out.Limits = cachedLimits(m["limits"])
	}
	if ms, ok := numberValue(u["fetchedAtMs"]); ok {
		out.FetchedAt = strp(formatMillis(ms))
		out.Stale = w.staleAt(ms)
	}
	var want any
	wantSet := false
	if o, ok := d["oauthAccount"].(map[string]any); ok {
		want, wantSet = o["accountUuid"]
	}
	got, gotSet := u["accountUuid"]
	if gotSet != wantSet || !reflect.DeepEqual(got, want) {
		out.Stale = true
	}
	return out
}

func formatMillis(ms float64) string {
	return time.UnixMilli(int64(ms)).UTC().Format("2006-01-02T15:04:05.000Z")
}

// Usage says how much of its limits an account has used, from the best source there is (B2):
// Inputs.UsageSource, a report published with [PublishUsage], or the usage Claude Code cached. Stale
// says whether to trust it. It returns nil when no source knows. It needs Inputs.Clock.
func Usage(in Inputs, name string) (info *UsageInfo, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	homes, err := w.lookup(name, "")
	if err != nil {
		return nil, err
	}
	if err := w.needClock(); err != nil {
		return nil, err
	}
	if len(homes) == 1 {
		return w.usageAt(w.globalConfigPath(homes[0].name), &homes[0].name)
	}
	return w.usageOf(homes)
}

// UsageFor is Usage for an account from [Detect] or a resolution (see [IdentityFor]).
func UsageFor(in Inputs, a AccountPlace) (info *UsageInfo, err error) {
	defer func() { err = ioErr(err) }()
	p, ok := placeOf(a)
	if !ok {
		return nil, nil
	}
	w := newWorld(in)
	if err := w.needClock(); err != nil {
		return nil, err
	}
	return w.usageAt(p.globalConfig, p.name)
}

// StoredCredentials is the stored OAuth token of an account, read-only (B2). The refresh token is
// deliberately never exposed: it rotates, and a refresh outside Claude Code logs Claude Code out.
type StoredCredentials struct {
	Source           string   `json:"source"`
	Path             string   `json:"path"`
	AccessToken      string   `json:"accessToken"`
	ExpiresAt        *string  `json:"expiresAt"`
	Expired          bool     `json:"expired"`
	Scopes           []string `json:"scopes"`
	SubscriptionType *string  `json:"subscriptionType"`
	RateLimitTier    *string  `json:"rateLimitTier"`
}

// Credentials reads <config home>/.credentials.json only, never a keychain or Credential Manager.
// A link there counts as absent, as Claude Code opens it with O_NOFOLLOW. It returns nil when the
// file is absent, a link, unparseable, or has no claudeAiOauth object with a non-empty string
// accessToken. An expired token is reported with Expired set, never refreshed. It needs
// Inputs.Clock for Expired.
func Credentials(in Inputs, name string) (res *StoredCredentials, err error) {
	defer func() { err = ioErr(err) }()
	w := newWorld(in)
	a, err := w.gate(name)
	if err != nil {
		return nil, err
	}
	return w.credentialsIn(a.dir)
}

// CredentialsFor is Credentials for an account from [Detect] or a resolution, nil when it has no directory.
func CredentialsFor(in Inputs, a AccountPlace) (res *StoredCredentials, err error) {
	defer func() { err = ioErr(err) }()
	p, ok := placeOf(a)
	if !ok {
		return nil, nil
	}
	return newWorld(in).credentialsIn(p.configDir)
}

func (w *world) credentialsIn(configDir string) (*StoredCredentials, error) {
	if err := w.needClock(); err != nil {
		return nil, err
	}
	p := w.p.join(configDir, ".credentials.json")
	if l, err := w.fs.Lstat(p); err != nil || l.Type.IsLink() {
		return nil, nil
	}
	b, ok := w.readFileFlags(p, OpenRead|OpenNoFollow|OpenNonBlock)
	if !ok {
		return nil, nil
	}
	v, ok := decodeJSON(b)
	if !ok {
		return nil, nil
	}
	doc, _ := v.(map[string]any)
	o, ok := doc["claudeAiOauth"].(map[string]any)
	if !ok {
		return nil, nil
	}
	tok, ok := o["accessToken"].(string)
	if !ok || tok == "" {
		return nil, nil
	}
	out := &StoredCredentials{
		Source: "file", Path: p, AccessToken: tok, Scopes: []string{},
		SubscriptionType: strField(o, "subscriptionType"), RateLimitTier: strField(o, "rateLimitTier"),
	}
	if ms, ok := numberValue(o["expiresAt"]); ok {
		out.ExpiresAt = strp(formatMillis(ms))
		out.Expired = !time.UnixMilli(int64(ms)).After(w.now)
	}
	if sc, ok := o["scopes"].([]any); ok {
		for _, x := range sc {
			if s, ok := x.(string); ok {
				out.Scopes = append(out.Scopes, s)
			}
		}
	}
	return out, nil
}
