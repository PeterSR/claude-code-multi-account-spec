package multiaccount

// osDirsName is the directory name Part B uses inside the OS config and state directories.
const osDirsName = "claude-code-multi-account"

// OSDirsResult is the result of OSDirs.
type OSDirsResult struct {
	Config string `json:"config"`
	State  string `json:"state"`
	// Data holds the managed homes (A2).
	Data string `json:"data"`
}

// OSDirs returns the OS specific directories where Part B keeps records that span accounts, and the managed homes (B1,
// "OS directories"). A variable (XDG_CONFIG_HOME, XDG_STATE_HOME, XDG_DATA_HOME, APPDATA, LOCALAPPDATA) is used only
// when it is set, non-empty and absolute for the platform; otherwise the fallback under in.Home applies.
// macOS ignores the variables. Paths are joined with the platform's path.join and normalised to NFC.
// It is pure: only in.Env, in.Home and in.Platform are used and the filesystem is never touched.
func OSDirs(in Inputs) OSDirsResult {
	p := flavorFor(in.Platform)
	pick := func(variable string, fallback ...string) string {
		base := ""
		if v, ok := in.Env[variable]; ok && v != "" && p.isAbs(v) {
			base = v
		} else {
			base = p.join(append([]string{in.Home}, fallback...)...)
		}
		return nfc(p.join(base, osDirsName))
	}
	switch in.Platform {
	case PlatformDarwin:
		d := nfc(p.join(in.Home, "Library", "Application Support", osDirsName))
		// no space in this one: hooks and other commands get paths inside a home
		return OSDirsResult{Config: d, State: d, Data: nfc(p.join(in.Home, ".local", "share", osDirsName))}
	case PlatformWin32:
		return OSDirsResult{
			Config: pick("APPDATA", "AppData", "Roaming"),
			State:  pick("LOCALAPPDATA", "AppData", "Local"),
			Data:   pick("LOCALAPPDATA", "AppData", "Local"),
		}
	default:
		return OSDirsResult{
			Config: pick("XDG_CONFIG_HOME", ".config"),
			State:  pick("XDG_STATE_HOME", ".local", "state"),
			Data:   pick("XDG_DATA_HOME", ".local", "share"),
		}
	}
}
