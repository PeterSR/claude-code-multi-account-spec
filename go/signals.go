package multiaccount

import (
	"encoding/json"
	"math"
	"time"
)

// lastSecondOf9999 is the largest whole epoch second that formats with a four digit year.
const lastSecondOf9999 = 253402300799

// anyNumber converts a decoded JSON number (float64, json.Number or an integer type) to a finite
// float64. Booleans, strings and everything else are not numbers.
func anyNumber(v any) (float64, bool) {
	var f float64
	switch t := v.(type) {
	case float64:
		f = t
	case float32:
		f = float64(t)
	case int:
		f = float64(t)
	case int64:
		f = float64(t)
	case json.Number:
		return numberValue(t)
	default:
		return 0, false
	}
	return f, !math.IsInf(f, 0) && !math.IsNaN(f)
}

// LimitFromStatusLine turns a status line payload into entries for MarkLimited (B5). It looks at
// payload.rate_limits.five_hour and then payload.rate_limits.seven_day (the payload as decoded by
// encoding/json). A window gives an entry when it is an object whose used_percentage is a number of at
// least 100 and whose resets_at is a number of Unix epoch seconds later than now; Until is the reset
// instant with the fraction dropped, in UTC, and Reason is "rate_limit". It never fails: input it does
// not understand gives no entries. The caller sets UpdatedBy. The list is never nil.
func LimitFromStatusLine(payload any, now time.Time) []LimitEntry {
	out := []LimitEntry{}
	p, _ := payload.(map[string]any)
	limits, _ := p["rate_limits"].(map[string]any)
	nowSec := float64(now.UnixNano()) / 1e9
	for _, window := range []string{"five_hour", "seven_day"} {
		w, ok := limits[window].(map[string]any)
		if !ok {
			continue
		}
		pct, ok := anyNumber(w["used_percentage"])
		if !ok || !(pct >= 100) {
			continue
		}
		resets, ok := anyNumber(w["resets_at"])
		if !ok || !(resets > nowSec) {
			continue
		}
		whole := math.Floor(resets)
		if whole > lastSecondOf9999 {
			continue
		}
		out = append(out, LimitEntry{Window: window, Until: time.Unix(int64(whole), 0).UTC(), Reason: "rate_limit"})
	}
	return out
}

// LimitFromStopFailure turns a StopFailure hook input into entries for MarkLimited (B5): when the
// input's error is the string "rate_limit" the last status line payload decides (the hook carries no
// reset time), otherwise there are none. lastPayload may be nil. The list is never nil.
func LimitFromStopFailure(input, lastPayload any, now time.Time) []LimitEntry {
	if m, ok := input.(map[string]any); ok {
		if e, ok := m["error"].(string); ok && e == "rate_limit" {
			return LimitFromStatusLine(lastPayload, now)
		}
	}
	return []LimitEntry{}
}

// usageLimitWindows maps the keys of the cached usage that limit Claude Code to a window and model.
var usageLimitWindows = []struct{ key, window, model string }{
	{"five_hour", "five_hour", ""}, {"seven_day", "seven_day", ""},
	{"seven_day_opus", "seven_day", "opus"}, {"seven_day_sonnet", "seven_day", "sonnet"},
}

// LimitFromUsage turns the result of [Usage] into entries for MarkLimited (B5): one for each window at
// 100 percent or more that resets after now. A stale cache, or nil, gives none. The caller sets
// UpdatedBy. The list is never nil.
func LimitFromUsage(usage *UsageInfo, now time.Time) []LimitEntry {
	out := []LimitEntry{}
	if usage == nil || usage.Stale {
		return out
	}
	for _, k := range usageLimitWindows {
		w, ok := usage.Windows[k.key]
		if !ok || w.Utilization == nil || !(*w.Utilization >= 100) || w.ResetsAt == nil {
			continue
		}
		until, ok := parseInstant(*w.ResetsAt)
		if !ok || !until.After(now) {
			continue
		}
		e := LimitEntry{Window: k.window, Until: until.UTC().Truncate(time.Second), Reason: "rate_limit"}
		if k.model != "" {
			e.Model = strp(k.model)
		}
		out = append(out, e)
	}
	return out
}
