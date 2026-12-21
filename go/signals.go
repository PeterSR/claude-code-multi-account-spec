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

// usageLimitWindows maps the keys of the cached usage that limit Claude Code to a window and model.
var usageLimitWindows = []struct{ key, window, model string }{
	{"five_hour", "five_hour", ""}, {"seven_day", "seven_day", ""},
	{"seven_day_opus", "seven_day", "opus"}, {"seven_day_sonnet", "seven_day", "sonnet"},
}

// limitKey maps a meter to a window and model, by its kind only.
func (l UsageLimit) limitKey() (window string, model *string, ok bool) {
	switch {
	case l.Kind == "session":
		return "five_hour", nil, true
	case l.Kind == "weekly_all":
		return "seven_day", nil, true
	case l.Kind == "weekly_scoped" && l.ScopeKey != nil:
		return "seven_day", l.ScopeKey, true
	}
	return "", nil, false
}

// LimitFromUsage turns the result of [Usage] into entries for MarkLimited (B5): one for each window or meter
// at 100 percent or more that resets after now, and the later reset when both report the same limit. Model
// is Claude Code's scope key, such as "opus", not a model id. A stale cache, or nil, gives none. The caller sets
// UpdatedBy. The list is never nil.
func LimitFromUsage(usage *UsageInfo, now time.Time) []LimitEntry {
	out := []LimitEntry{}
	if usage == nil || usage.Stale {
		return out
	}
	add := func(window string, model *string, percent *float64, resetsAt *string) {
		if percent == nil || !(*percent >= 100) || resetsAt == nil {
			return
		}
		until, ok := parseInstant(*resetsAt)
		if !ok || !until.After(now) {
			return
		}
		e := LimitEntry{Window: window, Model: model, Until: until.UTC().Truncate(time.Second), Reason: "rate_limit"}
		for i, o := range out {
			if sameKey(o.Window, o.Model, window, model) {
				if e.Until.After(o.Until) {
					out[i] = e
				}
				return
			}
		}
		out = append(out, e)
	}
	for _, k := range usageLimitWindows {
		var model *string
		if k.model != "" {
			model = strp(k.model)
		}
		if w, ok := usage.Windows[k.key]; ok {
			add(k.window, model, w.Utilization, w.ResetsAt)
		}
	}
	for _, l := range usage.Limits {
		if window, model, ok := l.limitKey(); ok {
			add(window, model, l.Percent, l.ResetsAt)
		}
	}
	return out
}
