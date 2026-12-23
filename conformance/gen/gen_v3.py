"""Cases added for spec v0.3."""
import datetime

from gen_lib import *

NAME = 'claude-code-multi-account'


def od(id, desc, config, state, plat='linux', home=None, env=None):
    mk(id, desc, 'B1', op('os_dirs'), ok({'config': config, 'state': state}), plat=plat, home=home, env=env, nohome=True)


L = '/home/p/'
od('b1-os-dirs-linux-defaults', 'linux without XDG variables uses ~/.config and ~/.local/state',
   L + '.config/' + NAME, L + '.local/state/' + NAME)
od('b1-os-dirs-linux-xdg-set', 'absolute XDG_CONFIG_HOME and XDG_STATE_HOME are used',
   '/xdg/cfg/' + NAME, '/xdg/st/' + NAME, env={'XDG_CONFIG_HOME': '/xdg/cfg', 'XDG_STATE_HOME': '/xdg/st'})
od('b1-os-dirs-linux-xdg-empty', 'an empty XDG value falls back',
   L + '.config/' + NAME, L + '.local/state/' + NAME, env={'XDG_CONFIG_HOME': '', 'XDG_STATE_HOME': ''})
od('b1-os-dirs-linux-xdg-relative', 'a relative XDG value is ignored',
   L + '.config/' + NAME, L + '.local/state/' + NAME, env={'XDG_CONFIG_HOME': 'cfg', 'XDG_STATE_HOME': './st'})
od('b1-os-dirs-linux-xdg-normalised', 'a trailing slash and .. are resolved lexically',
   '/xdg/other/' + NAME, '/xdg/st/' + NAME, env={'XDG_CONFIG_HOME': '/xdg/cfg/../other/', 'XDG_STATE_HOME': '/xdg/./st//'})
od('b1-os-dirs-linux-only-config-set', 'only XDG_CONFIG_HOME set: state still falls back',
   '/xdg/cfg/' + NAME, L + '.local/state/' + NAME, env={'XDG_CONFIG_HOME': '/xdg/cfg'})
od('b1-os-dirs-linux-only-state-set', 'only XDG_STATE_HOME set: config still falls back',
   L + '.config/' + NAME, '/xdg/st/' + NAME, env={'XDG_STATE_HOME': '/xdg/st'})
od('b1-os-dirs-linux-env-name-exact', 'variable names are matched exactly (case sensitive)',
   L + '.config/' + NAME, L + '.local/state/' + NAME, env={'xdg_config_home': '/xdg/cfg', 'XDG_STATE_HOME ': '/xdg/st'})
od('b1-os-dirs-linux-home-trailing-sep', 'a home with a trailing separator and a double slash is normalised',
   '/home/p/.config/' + NAME, '/home/p/.local/state/' + NAME, home='/home/p//')
od('b1-os-dirs-linux-xdg-nfc', 'a decomposed character in an XDG value is composed',
   '/xdg/caf\u00e9/' + NAME, '/home/p/.local/state/' + NAME, env={'XDG_CONFIG_HOME': '/xdg/cafe\u0301'})
od('b1-os-dirs-linux-home-nfc', 'a decomposed character in home is composed',
   '/home/jos\u00e9/.config/' + NAME, '/home/jos\u00e9/.local/state/' + NAME, home='/home/jose\u0301')
D = '/Users/p/Library/Application Support/' + NAME
od('b1-os-dirs-darwin-defaults', 'darwin uses Library/Application Support for both', D, D, plat='darwin')
od('b1-os-dirs-darwin-ignores-xdg', 'darwin never reads XDG variables', D, D, plat='darwin',
   env={'XDG_CONFIG_HOME': '/xdg/cfg', 'XDG_STATE_HOME': '/xdg/st'})
od('b1-os-dirs-darwin-ignores-appdata', 'darwin never reads APPDATA either', D, D, plat='darwin',
   env={'APPDATA': '/a', 'LOCALAPPDATA': '/b'})
od('b1-os-dirs-win32-defaults', 'win32 without variables uses AppData\\Roaming and AppData\\Local',
   'C:\\Users\\p\\AppData\\Roaming\\' + NAME, 'C:\\Users\\p\\AppData\\Local\\' + NAME, plat='win32')
od('b1-os-dirs-win32-set', 'APPDATA and LOCALAPPDATA are used when absolute',
   'D:\\Roam\\' + NAME, 'D:\\Loc\\' + NAME, plat='win32', env={'APPDATA': 'D:\\Roam', 'LOCALAPPDATA': 'D:\\Loc\\'})
od('b1-os-dirs-win32-relative', 'a relative or drive-less value falls back',
   'C:\\Users\\p\\AppData\\Roaming\\' + NAME, 'C:\\Users\\p\\AppData\\Local\\' + NAME, plat='win32',
   env={'APPDATA': 'AppData', 'LOCALAPPDATA': '\\\\foo'})
od('b1-os-dirs-win32-drive-relative', 'a drive letter without a separator is not absolute',
   'C:\\Users\\p\\AppData\\Roaming\\' + NAME, 'C:\\Users\\p\\AppData\\Local\\' + NAME, plat='win32',
   env={'APPDATA': 'D:Roam', 'LOCALAPPDATA': ''})
od('b1-os-dirs-win32-forward-slash', 'a forward slash after the drive letter is absolute and joined with backslashes',
   'D:\\Roam\\x\\' + NAME, 'E:\\Loc\\' + NAME, plat='win32', env={'APPDATA': 'D:/Roam/x', 'LOCALAPPDATA': 'e:/Loc'.replace('e', 'E')})
od('b1-os-dirs-win32-home-forward-slash', 'a forward slash home is normalised to backslashes',
   'C:\\Users\\p\\AppData\\Roaming\\' + NAME, 'C:\\Users\\p\\AppData\\Local\\' + NAME, plat='win32', home='C:/Users/p/')
od('b1-os-dirs-win32-ignores-xdg', 'win32 does not read XDG variables',
   'C:\\Users\\p\\AppData\\Roaming\\' + NAME, 'C:\\Users\\p\\AppData\\Local\\' + NAME, plat='win32',
   env={'XDG_CONFIG_HOME': 'D:\\x', 'XDG_STATE_HOME': 'D:\\y'})
od('b1-os-dirs-linux-ignores-appdata', 'linux does not read APPDATA',
   L + '.config/' + NAME, L + '.local/state/' + NAME, env={'APPDATA': '/a', 'LOCALAPPDATA': '/b'})


# ================= v0.3: A6 session references, B2 accountUuid, B4 fastForward and locate, B5 signals, B7 exemptPids
import calendar
DIRE = lambda **k: dict(type='dir', **k)
LNK = lambda t, **k: dict(type='symlink', target=t, **k)
from gen_a import wl
from gen_b import A, B, SID, BASE, src_files, FULL_COPIED, cpok, sess, managed, unmanaged, OA, GC, IDENT
from gen_v2 import ho, crec, DOM, h36

# ---- A6 session references
UID = '4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10'
BAD_REF = err('INVALID_SESSION_REF', None)


def pref(id, desc, ref, expect):
    mk(id, desc, 'A6', op('parse_session_ref', ref=ref), expect)


def fref(id, desc, account, sid, expect):
    mk(id, desc, 'A6', op('format_session_ref', account=account, sessionId=sid), expect)


pref('a6-parse-valid', 'a reference splits into account and session id', 'personal:' + UID, ok({'account': 'personal', 'sessionId': UID}))
pref('a6-parse-default-account', 'default is a valid account part', 'default:abc', ok({'account': 'default', 'sessionId': 'abc'}))
pref('a6-parse-reserved-name-not-applied', 'a reserved name is not rejected', 'swap-backup:x1', ok({'account': 'swap-backup', 'sessionId': 'x1'}))
pref('a6-parse-id-case-and-separators-ok', 'the id grammar allows upper case, underscore and hyphen after the first character', 'work:AB_c-1',
     ok({'account': 'work', 'sessionId': 'AB_c-1'}))
pref('a6-parse-account-name-32-chars-ok', 'a 32 character account name is allowed', 'a' * 32 + ':x', ok({'account': 'a' * 32, 'sessionId': 'x'}))
pref('a6-parse-account-name-33-chars-fails', 'a 33 character account name is not', 'a' * 33 + ':x', BAD_REF)
pref('a6-parse-id-128-chars-ok', 'a 128 character session id is allowed', 'work:' + 'b' * 128, ok({'account': 'work', 'sessionId': 'b' * 128}))
pref('a6-parse-id-129-chars-fails', 'a 129 character session id is not', 'work:' + 'b' * 129, BAD_REF)
pref('a6-parse-no-colon', 'a string without a colon', 'personal', BAD_REF)
pref('a6-parse-empty-string', 'the empty string', '', BAD_REF)
pref('a6-parse-empty-account', 'an empty account part', ':abc', BAD_REF)
pref('a6-parse-empty-id', 'an empty session id part', 'work:', BAD_REF)
pref('a6-parse-colon-only', 'a bare colon', ':', BAD_REF)
pref('a6-parse-uppercase-account', 'an upper case account name is not folded', 'Work:abc', BAD_REF)
pref('a6-parse-account-leading-hyphen', 'an account name cannot start with a hyphen', '-w:abc', BAD_REF)
pref('a6-parse-account-leading-underscore', 'an account name cannot start with an underscore', '_w:abc', BAD_REF)
pref('a6-parse-id-has-dot', 'a dot is not allowed in a session id', 'work:ab.c', BAD_REF)
pref('a6-parse-id-has-space', 'a space is not allowed in a session id', 'work:ab c', BAD_REF)
pref('a6-parse-id-has-slash', 'a slash is not allowed in a session id', 'work:ab/c', BAD_REF)
pref('a6-parse-id-leading-hyphen', 'a session id cannot start with a hyphen', 'work:-abc', BAD_REF)
pref('a6-parse-id-leading-underscore', 'a session id cannot start with an underscore', 'work:_abc', BAD_REF)
pref('a6-parse-id-trailing-newline', 'a trailing newline is not allowed (full match)', 'work:abc\n', BAD_REF)
pref('a6-parse-id-non-ascii', 'a non ASCII character is not allowed in a session id', 'work:caf\u00e9', BAD_REF)
pref('a6-parse-id-non-ascii-digit', 'a non ASCII digit is not a digit', 'work:\u0661', BAD_REF)
pref('a6-parse-multiple-colons', 'it splits at the first colon, then the id part fails', 'work:abc:def', BAD_REF)
pref('a6-parse-three-parts', 'a:b:c is not a reference', 'a:b:c', BAD_REF)
pref('a6-parse-windows-path', 'a Windows path is never a reference', 'C:\\x', BAD_REF)
pref('a6-parse-windows-path-lower-drive', 'a lower case drive letter is a valid name but the backslash fails the id', 'c:\\x', BAD_REF)
pref('a6-parse-windows-path-forward-slash', 'a drive path with a forward slash fails the id', 'c:/x', BAD_REF)
pref('a6-parse-leading-space-not-trimmed', 'nothing is trimmed (leading)', ' work:abc', BAD_REF)
pref('a6-parse-trailing-space-not-trimmed', 'nothing is trimmed (trailing)', 'work:abc ', BAD_REF)
fref('a6-format-valid', 'a valid pair gives account:id', 'personal', UID, ok({'ref': 'personal:' + UID}))
fref('a6-format-default-account', 'default is allowed', 'default', 'abc', ok({'ref': 'default:abc'}))
fref('a6-format-reserved-name-not-applied', 'a reserved name is not rejected', 'profiles', 'x1', ok({'ref': 'profiles:x1'}))
fref('a6-format-account-name-32-chars-ok', 'a 32 character account name', 'a' * 32, 'x', ok({'ref': 'a' * 32 + ':x'}))
fref('a6-format-account-name-33-chars-fails', 'a 33 character account name fails', 'a' * 33, 'x', BAD_REF)
fref('a6-format-id-128-chars-ok', 'a 128 character id', 'work', 'b' * 128, ok({'ref': 'work:' + 'b' * 128}))
fref('a6-format-id-129-chars-fails', 'a 129 character id fails', 'work', 'b' * 129, BAD_REF)
fref('a6-format-uppercase-account', 'an upper case account fails', 'Work', 'abc', BAD_REF)
fref('a6-format-empty-account', 'an empty account fails', '', 'abc', BAD_REF)
fref('a6-format-empty-id', 'an empty id fails', 'work', '', BAD_REF)
fref('a6-format-colon-in-account', 'a colon in the account fails', 'a:b', 'abc', BAD_REF)
fref('a6-format-colon-in-id', 'a colon in the id fails', 'work', 'a:b', BAD_REF)
fref('a6-format-id-has-dot', 'a dot in the id fails', 'work', 'a.b', BAD_REF)
fref('a6-format-id-trailing-newline', 'a trailing newline in the id fails', 'work', 'abc\n', BAD_REF)
fref('a6-format-account-trailing-newline', 'a trailing newline in the account fails', 'work\n', 'abc', BAD_REF)
fref('a6-format-nothing-trimmed', 'a padded account fails', ' work', 'abc', BAD_REF)

# ---- B2 identity: accountUuid, and any value that is not a string is null
NONE_IDENT = {k: None for k in IDENT}
mk('b2-identity-account-uuid-only', 'accountUuid is read from oauthAccount.accountUuid', 'B2', op('identity', name='work'),
   ok({**NONE_IDENT, 'accountUuid': 'acc-9'}), fs={GC: F(jd({'oauthAccount': {'accountUuid': 'acc-9'}}))})
mk('b2-identity-non-string-values-null', 'a value that is not a string is null in every field', 'B2', op('identity', name='work'),
   ok(NONE_IDENT), fs={GC: F(jd({'oauthAccount': {
       'emailAddress': 5, 'accountUuid': True, 'organizationName': ['x'], 'organizationUuid': {'a': 1}, 'organizationType': 1.5,
       'billingType': False, 'userRateLimitTier': 0, 'organizationRateLimitTier': None}}))})
mk('b2-identity-non-string-account-uuid-null', 'a numeric accountUuid is null while strings next to it are kept', 'B2', op('identity', name='work'),
   ok({**NONE_IDENT, 'emailAddress': 'a@b.c', 'organizationUuid': 'org-1'}),
   fs={GC: F(jd({'oauthAccount': {'emailAddress': 'a@b.c', 'accountUuid': 12345, 'organizationUuid': 'org-1'}}))})
mk('b2-identity-empty-string-is-a-string', 'an empty string is a string and is kept', 'B2', op('identity', name='work'),
   ok({**NONE_IDENT, 'emailAddress': '', 'accountUuid': ''}), fs={GC: F(jd({'oauthAccount': {'emailAddress': '', 'accountUuid': ''}}))})
mk('b2-identity-resolve-account-uuid', 'identity of a resolution carries accountUuid too', ['B2', 'A4 Result'], op('identity', resolve=True),
   ok(IDENT), env={'CLAUDE_CONFIG_DIR': '/home/p/.claude-work'}, fs={GC: F(jd({'oauthAccount': OA}))})

# ---- B4 fastForward
SRC_T = 'line1\nline2\n'
TX = '/projects/-home-p-x/sess-1.jsonl'
STALE = {B + '/tasks/sess-1/stale.json': F('stale'), B + '/file-history/sess-1/old': F('oldh'), B + '/session-env/sess-1/old.sh': F('olde'),
         B + '/projects/-home-p-x/sess-1/subagents/old.jsonl': F('olds')}
STALE_GONE = {B + '/tasks/sess-1/stale.json': None, B + '/file-history/sess-1/old': None, B + '/session-env/sess-1/old.sh': None,
              B + '/projects/-home-p-x/sess-1/subagents/old.jsonl': None}
FF = {'fastForward': True}
KEPT = {B + '/projects/-home-p-x/other.jsonl': {'content': 'keep'}}
ho('b4-ff-prefix-replaces-all-five-location-kinds', 'a destination transcript that is a prefix lets the handover replace every location of the id', cpok({'copied': FULL_COPIED}), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\n'), B + '/projects/-home-p-x/other.jsonl': F('keep'), **STALE},
   expectFs={B + TX: {'content': SRC_T}, B + '/tasks/sess-1/t.json': {'content': '{}'}, B + '/file-history/sess-1/v1': {'content': 'hist'},
             B + '/session-env/sess-1/env.sh': {'content': 'export A=1'}, B + '/projects/-home-p-x/sess-1/tool-results/r.txt': {'content': 'res'},
             **STALE_GONE, **KEPT, A + TX: {'content': SRC_T}})
ho('b4-ff-equal-content-replaces', 'equal content counts as a prefix', cpok({'copied': FULL_COPIED}), FF,
   fs={**BASE, **src_files(), B + TX: F(SRC_T), **STALE}, expectFs={B + TX: {'content': SRC_T}, **STALE_GONE})
ho('b4-ff-empty-destination-transcript-is-prefix', 'an empty destination transcript is a prefix of anything', cpok({'copied': FULL_COPIED}), FF,
   fs={**BASE, **src_files(), B + TX: F(''), **STALE}, expectFs={B + TX: {'content': SRC_T}, **STALE_GONE})
ho('b4-ff-prefix-is-bytewise-not-line-wise', 'the comparison is by bytes: a cut inside a line is still a prefix', cpok({'copied': FULL_COPIED}), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\nli'), **STALE}, expectFs={B + TX: {'content': SRC_T}, **STALE_GONE})
ho('b4-ff-prefix-cut-inside-multibyte-character', 'a destination ending in half of a multibyte character is still a byte prefix', cpok({'copied': ['projects/-home-p-x/sess-1.jsonl']}), FF,
   fs={**BASE, A + TX: F('caf\u00e9 au lait\n'), B + TX: FB(b'caf\xc3')}, expectFs={B + TX: {'content': 'caf\u00e9 au lait\n'}})
ho('b4-ff-diverged-fails', 'a destination transcript that is not a prefix fails with SESSION_DIVERGED and nothing changes', err('SESSION_DIVERGED', B + TX), FF,
   fs={**BASE, **src_files(), B + TX: F('lineX\n'), B + '/tasks/sess-1/stale.json': F('stale')},
   expectFs={B + TX: {'content': 'lineX\n'}, B + '/tasks/sess-1/stale.json': {'content': 'stale'}, B + '/tasks/sess-1/t.json': None, B + '/file-history': None})
ho('b4-ff-destination-longer-than-source-is-diverged', 'a destination transcript longer than the source is diverged', err('SESSION_DIVERGED', B + TX), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\nline2\nline3\n')}, expectFs={B + TX: {'content': 'line1\nline2\nline3\n'}})
ho('b4-ff-one-byte-different-is-diverged', 'a single differing byte is enough', err('SESSION_DIVERGED', B + TX), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\nlinE')})
ho('b4-ff-first-diverged-slug-bytewise', 'with two diverged transcripts the path is the first slug bytewise (upper case sorts before lower case)',
   err('SESSION_DIVERGED', B + '/projects/-Zed/sess-1.jsonl'), FF,
   fs={**BASE, A + '/projects/-abc/sess-1.jsonl': F('one\n'), A + '/projects/-Zed/sess-1.jsonl': F('two\n'),
       B + '/projects/-abc/sess-1.jsonl': F('x'), B + '/projects/-Zed/sess-1.jsonl': F('y')})
ho('b4-ff-first-prefix-second-diverged', 'a prefix in the first slug does not hide a divergence in the second', err('SESSION_DIVERGED', B + '/projects/-bbb/sess-1.jsonl'), FF,
   fs={**BASE, A + '/projects/-aaa/sess-1.jsonl': F('one\n'), A + '/projects/-bbb/sess-1.jsonl': F('two\n'),
       B + '/projects/-aaa/sess-1.jsonl': F('on'), B + '/projects/-bbb/sess-1.jsonl': F('x')},
   expectFs={B + '/projects/-aaa/sess-1.jsonl': {'content': 'on'}})
ho('b4-ff-two-slugs-all-prefixes-replaced', 'every pair is a prefix: both transcripts are replaced', cpok({'copied': ['projects/-aaa/sess-1.jsonl', 'projects/-bbb/sess-1.jsonl']}), FF,
   fs={**BASE, A + '/projects/-aaa/sess-1.jsonl': F('one\n'), A + '/projects/-bbb/sess-1.jsonl': F('two\n'),
       B + '/projects/-aaa/sess-1.jsonl': F('on'), B + '/projects/-bbb/sess-1.jsonl': F('')},
   expectFs={B + '/projects/-aaa/sess-1.jsonl': {'content': 'one\n'}, B + '/projects/-bbb/sess-1.jsonl': {'content': 'two\n'}})
ho('b4-ff-other-locations-without-transcript-still-exist', 'other destination locations but no transcript under a source slug: SESSION_EXISTS', err('SESSION_EXISTS', None), FF,
   fs={**BASE, **src_files(), B + '/tasks/sess-1/old.json': F('old')}, expectFs={B + '/tasks/sess-1/old.json': {'content': 'old'}, B + '/projects': None})
ho('b4-ff-transcript-under-other-slug-is-not-compared', 'a destination transcript under a slug the source does not have is not compared: SESSION_EXISTS', err('SESSION_EXISTS', None), FF,
   fs={**BASE, A + '/projects/-x/sess-1.jsonl': F('a'), B + '/projects/-y/sess-1.jsonl': F('zzz')}, expectFs={B + '/projects/-y/sess-1.jsonl': {'content': 'zzz'}, B + '/projects/-x': None})
ho('b4-ff-destination-transcript-link-is-not-a-regular-file', 'a link at the destination transcript is not compared and counts as existing', err('SESSION_EXISTS', None), FF,
   fs={**BASE, **src_files(), B + TX: LNK('/data/old.jsonl'), '/data/old.jsonl': F('line1\n')})
ho('b4-ff-source-has-no-transcript-in-the-slug', 'no source transcript, only a directory: nothing to compare, SESSION_EXISTS', err('SESSION_EXISTS', None), FF,
   fs={**BASE, A + '/projects/-x/sess-1/subagents/a.jsonl': F('s'), B + TX: F('anything')})
ho('b4-ff-nothing-in-destination-copies-normally', 'fastForward with no destination location is a plain copy', cpok({'copied': FULL_COPIED}), FF,
   fs={**BASE, **src_files()}, expectFs={B + TX: {'content': SRC_T}})
ho('b4-ff-overwrite-wins-no-comparison', 'with overwrite and fastForward nothing is compared', cpok({'copied': FULL_COPIED}), {'fastForward': True, 'overwrite': True},
   fs={**BASE, **src_files(), B + TX: F('completely different'), **STALE}, expectFs={B + TX: {'content': SRC_T}, **STALE_GONE})
ho('b4-ff-without-flag-prefix-still-exists', 'without fastForward a prefix is SESSION_EXISTS as before', err('SESSION_EXISTS', None), {},
   fs={**BASE, **src_files(), B + TX: F('line1\n')}, expectFs={B + TX: {'content': 'line1\n'}})
LIVE_FF = {A + '/sessions/200.json': sess(200, sid=SID)}
ho('b4-ff-live-source-checked-before-divergence', 'SESSION_LIVE comes before the comparison', err('SESSION_LIVE', None), FF,
   fs={**BASE, **src_files(), B + TX: F('lineX\n'), **LIVE_FF}, processes={'200': {'procStart': 'T1', 'pidDomain': 'host-1'}})
ho('b4-ff-destination-blocked-checked-before-divergence', 'DESTINATION_BLOCKED comes before the comparison', err('DESTINATION_BLOCKED', B + '/tasks'), FF,
   fs={**BASE, **src_files(), B + TX: F('lineX\n'), B + '/tasks': LNK('/data/t')})
ho('b4-ff-unreadable-destination-transcript-io-error', 'a destination transcript that cannot be read is IO_ERROR with its path', err('IO_ERROR', B + TX), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\n', unreadable=True)}, expectFs={B + '/tasks': None})
ho('b4-ff-win32-prefix-replaced', 'win32 fastForward replaces the prefix transcript', cpok({'copied': ['projects/-s1/sess-1.jsonl']}), FF, plat='win32',
   fs={'C:\\Users\\p\\.claude-a\\projects\\-s1\\sess-1.jsonl': F('abc\n'), 'C:\\Users\\p\\.claude-b\\projects\\-s1\\sess-1.jsonl': F('ab'),
       'C:\\Users\\p\\.claude-b\\tasks\\sess-1\\t.json': F('{}')},
   expectFs={'C:\\Users\\p\\.claude-b\\projects\\-s1\\sess-1.jsonl': {'content': 'abc\n'}, 'C:\\Users\\p\\.claude-b\\tasks\\sess-1\\t.json': None})

# ---- B4 fastForward: the target's own copy (liveness) and unpaired target transcripts
P300 = {'300': {'procStart': 'T1', 'pidDomain': 'host-1'}}
LIVE_T = {B + '/sessions/300.json': sess(300, sid=SID)}
UNK_T = {B + '/sessions/301.json': sess(301, sid=SID, dom='container-9')}
DEAD_T = {B + '/sessions/302.json': sess(302, sid=SID)}
OLD_T = {B + TX: F('line1\n'), **STALE}
UNCHANGED_T = {B + TX: {'content': 'line1\n'}, B + '/tasks/sess-1/stale.json': {'content': 'stale'}, B + '/tasks/sess-1/t.json': None}
REPLACED_T = {B + TX: {'content': SRC_T}, **STALE_GONE}
ho('b4-ff-target-live-refused', 'a live session with the id in the target is SESSION_LIVE with fastForward and nothing changes', err('SESSION_LIVE', None), FF,
   fs={**BASE, **src_files(), **OLD_T, **LIVE_T}, processes=P300, expectFs=UNCHANGED_T)
ho('b4-ff-target-live-not-forceable', 'force never overrides a live target session', err('SESSION_LIVE', None), {'fastForward': True, 'force': True},
   fs={**BASE, **src_files(), **OLD_T, **LIVE_T}, processes=P300, expectFs=UNCHANGED_T)
ho('b4-ff-target-unknown-refused', 'an unknown target session (other pid domain) is SESSION_LIVE without force', err('SESSION_LIVE', None), FF,
   fs={**BASE, **src_files(), **OLD_T, **UNK_T}, expectFs=UNCHANGED_T)
ho('b4-ff-target-unknown-force-proceeds', 'force lets an unknown target session through', cpok({'copied': FULL_COPIED}), {'fastForward': True, 'force': True},
   fs={**BASE, **src_files(), **OLD_T, **UNK_T}, expectFs=REPLACED_T)
ho('b4-ff-target-dead-proceeds', 'a dead record of the id in the target does not block', cpok({'copied': FULL_COPIED}), FF,
   fs={**BASE, **src_files(), **OLD_T, **DEAD_T}, expectFs=REPLACED_T)
ho('b4-ff-target-live-other-id-proceeds', 'a live session with another id in the target does not block', cpok({'copied': FULL_COPIED}), FF,
   fs={**BASE, **src_files(), **OLD_T, B + '/sessions/300.json': sess(300, sid='other-id')}, processes=P300, expectFs=REPLACED_T)
ho('b4-ff-target-live-refused-without-destination-locations', 'the target liveness check does not need a destination location: a live target session still refuses', err('SESSION_LIVE', None), FF,
   fs={**BASE, **src_files(), **LIVE_T}, processes=P300, expectFs={B + TX: None})
ho('b4-ff-target-live-without-fastforward-ignored', 'without fastForward a live target session does not matter for a plain copy', cpok({'copied': FULL_COPIED}), {},
   fs={**BASE, **src_files(), **LIVE_T}, processes=P300, expectFs={B + TX: {'content': SRC_T}})
ho('b4-ff-target-live-with-overwrite-ignored', 'overwrite takes precedence over fastForward: the target liveness is not checked', cpok({'copied': FULL_COPIED}), {'fastForward': True, 'overwrite': True},
   fs={**BASE, **src_files(), **OLD_T, **LIVE_T}, processes=P300, expectFs=REPLACED_T)
ho('b4-ff-target-live-checked-before-destination-blocked', 'target SESSION_LIVE comes before DESTINATION_BLOCKED', err('SESSION_LIVE', None), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\n'), B + '/tasks': LNK('/data/t'), **LIVE_T}, processes=P300)
ho('b4-ff-target-live-checked-before-diverged', 'target SESSION_LIVE comes before SESSION_DIVERGED', err('SESSION_LIVE', None), FF,
   fs={**BASE, **src_files(), B + TX: F('lineX\n'), **LIVE_T}, processes=P300)
ho('b4-ff-source-not-found-before-target-live', 'SESSION_NOT_FOUND comes before the target liveness check', err('SESSION_NOT_FOUND', None), FF,
   fs={**BASE, **LIVE_T}, processes=P300)
ho('b4-ff-source-live-before-target-unpaired', 'a live source is SESSION_LIVE before the unpaired target transcript is looked at', err('SESSION_LIVE', None), FF,
   fs={**BASE, **src_files(), **LIVE_FF, B + '/projects/-y/sess-1.jsonl': F('z')}, processes={'200': {'procStart': 'T1', 'pidDomain': 'host-1'}})
ho('b4-ff-unpaired-target-transcript-refused', 'a target transcript under a slug where the source has none is SESSION_EXISTS even beside a prefix pair', err('SESSION_EXISTS', None), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\n'), B + '/projects/-y/sess-1.jsonl': F('keep me')},
   expectFs={B + TX: {'content': 'line1\n'}, B + '/projects/-y/sess-1.jsonl': {'content': 'keep me'}, B + '/tasks/sess-1/t.json': None})
ho('b4-ff-unpaired-target-transcript-source-link', 'a link at the source transcript is no transcript: the target one is unpaired', err('SESSION_EXISTS', None), FF,
   fs={**BASE, A + '/projects/-x/sess-1.jsonl': LNK('/data/s.jsonl'), '/data/s.jsonl': F('s'), A + '/tasks/sess-1/t.json': F('{}'), B + TX: F('s')})
ho('b4-ff-unpaired-target-transcript-before-destination-blocked', 'the unpaired target transcript is refused before DESTINATION_BLOCKED', err('SESSION_EXISTS', None), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\n'), B + '/projects/-y/sess-1.jsonl': F('z'), B + '/tasks': LNK('/data/t')})
ho('b4-ff-unpaired-target-transcript-before-diverged', 'the unpaired target transcript is refused before SESSION_DIVERGED', err('SESSION_EXISTS', None), FF,
   fs={**BASE, **src_files(), B + TX: F('lineX\n'), B + '/projects/-y/sess-1.jsonl': F('z')})
ho('b4-ff-unpaired-target-transcript-with-overwrite-replaced', 'with overwrite an unpaired target transcript is simply replaced away', cpok({'copied': FULL_COPIED}), {'fastForward': True, 'overwrite': True},
   fs={**BASE, **src_files(), B + TX: F('line1\n'), B + '/projects/-y/sess-1.jsonl': F('z')}, expectFs={B + TX: {'content': SRC_T}, B + '/projects/-y/sess-1.jsonl': None})
ho('b4-ff-unpaired-target-link-slug-ignored', 'a slug that is a link in the target is not a target transcript location', cpok({'copied': FULL_COPIED}), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\n'), B + '/projects/-y': LNK('/data/y'), '/data/y/sess-1.jsonl': F('z')},
   expectFs={B + TX: {'content': SRC_T}, '/data/y/sess-1.jsonl': {'content': 'z'}})
ho('b4-ff-target-sessions-dir-other-id-no-effect-on-pairs', 'a target transcript that has a source counterpart is never unpaired', cpok({'copied': FULL_COPIED}), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\n')}, expectFs={B + TX: {'content': SRC_T}})
ho('b4-ff-unpaired-bytewise-slug-order-irrelevant-to-code', 'two unpaired target transcripts give the same error', err('SESSION_EXISTS', None), FF,
   fs={**BASE, **src_files(), B + TX: F('line1\n'), B + '/projects/-Zed/sess-1.jsonl': F('1'), B + '/projects/-abc/sess-1.jsonl': F('2')})

# ---- B4 locateSession and sessionsForAll
HOMEP = '/home/p'
PSLUG = '-home-p-proj'
PCWD = '/home/p/proj'


def cfgdir(account):
    return HOMEP + ('/.claude' if account == 'default' else '/.claude-' + account)


def tpath(account, slug=PSLUG, id_=SID):
    return '%s/projects/%s/%s.jsonl' % (cfgdir(account), slug, id_)


def jl(*objs, term=True):
    """Transcript text: one JSON object (or raw string) per line, with or without the final newline."""
    lines = [o if isinstance(o, str) else jd(o) for o in objs]
    return '\n'.join(lines) + ('\n' if term else '')


def tfile(account, content, mtime='2026-10-01T10:00:00Z', slug=PSLUG, id_=SID):
    return {tpath(account, slug, id_): content if isinstance(content, dict) else F(content, mtime=mtime)}


def ent(account, slug=PSLUG, mtime='2026-10-01T10:00:00.000Z', cwd=None, status='none', owner=None, orgs=None, id_=SID):
    return {'account': account, 'slug': slug, 'transcriptPath': tpath(account, slug, id_), 'mtime': mtime, 'cwd': cwd, 'status': status,
            'owner': owner, 'orgsSeen': orgs or []}


def loc(id, desc, files, entries, id_=SID, expect=None, **kw):
    mk(id, desc, 'B4', op('locate_session', id=id_), expect if expect is not None else ok({'entries': entries}), fs=files, **kw)


def allc(id, desc, files, sessions, cwd=PCWD, expect=None, **kw):
    mk(id, desc, 'B4', op('sessions_for_all', cwd=cwd), expect if expect is not None else ok({'sessions': sessions}), fs=files, **kw)


def own(acc, org):
    return {'accountUuid': acc, 'organizationUuid': org}


FULL_T = jl({'type': 'user', 'cwd': PCWD, 'message': 'hi'}, {'type': 'session-owner', 'accountUuid': 'acc-1', 'organizationUuid': 'org-1'},
            {'type': 'credential_org', 'organizationUuid': 'org-2'}, {'type': 'session-owner', 'accountUuid': 'acc-2', 'organizationUuid': 'org-2'})
loc('b4-locate-basic', 'cwd, last owner and organizations seen come from the transcript', tfile('a', FULL_T),
    [ent('a', cwd=PCWD, owner=own('acc-2', 'org-2'), orgs=['org-1', 'org-2'])])
loc('b4-locate-no-match', 'no account holds the id: an empty list', {**tfile('a', 'x\n', id_='other-1'), cfgdir('b') + '/tasks/sess-1/t.json': F('{}')}, [])
loc('b4-locate-no-accounts-with-projects', 'no projects directory anywhere: an empty list', {cfgdir('a') + '/tasks/x': DIRE()}, [])
for nm, bad in [('dotdot', '..'), ('slash', 'a/b'), ('empty', ''), ('dot', 'a.b'), ('leading-hyphen', '-x'), ('too-long', 'a' * 129), ('newline', 'abc\n')]:
    loc('b4-locate-invalid-id-' + nm, 'session id %r is INVALID_SESSION_ID' % bad, tfile('a', 'x\n'), None, id_=bad, expect=err('INVALID_SESSION_ID', None))
loc('b4-locate-id-128-chars-ok', 'a 128 character id is looked up', tfile('a', 'x\n', id_='c' * 128),
    [{**ent('a', id_='c' * 128)}], id_='c' * 128)
loc('b4-locate-two-accounts-same-id-newest-first', 'the same id in two accounts gives two entries, newest first',
    {**tfile('a', 'x\n', mtime='2026-10-01T10:00:00Z'), **tfile('b', 'y\n', mtime='2026-10-02T10:00:00Z')},
    [ent('b', mtime='2026-10-02T10:00:00.000Z'), ent('a', mtime='2026-10-01T10:00:00.000Z')])
loc('b4-locate-equal-mtime-account-bytewise', 'equal mtimes sort by account name bytewise (default is just a name)',
    {**tfile('zed', 'x\n'), **tfile('default', 'x\n'), **tfile('abc', 'x\n'), **tfile('a-b', 'x\n')},
    [ent('a-b'), ent('abc'), ent('default'), ent('zed')])
loc('b4-locate-equal-mtime-slug-bytewise', 'one account, two slugs, equal mtimes: the slug decides (upper case first)',
    {**tfile('a', 'x\n', slug='-abc'), **tfile('a', 'x\n', slug='-Zed'), **tfile('a', 'x\n', slug='-abb')},
    [ent('a', slug='-Zed'), ent('a', slug='-abb'), ent('a', slug='-abc')])
loc('b4-locate-mtime-before-account-name', 'mtime outranks the account name', {**tfile('a', 'x\n', mtime='2026-10-01T10:00:00Z'), **tfile('z', 'x\n', mtime='2026-10-03T10:00:00.500Z')},
    [ent('z', mtime='2026-10-03T10:00:00.500Z'), ent('a')])
loc('b4-locate-default-account', 'default is searched under ~/.claude', tfile('default', FULL_T),
    [ent('default', cwd=PCWD, owner=own('acc-2', 'org-2'), orgs=['org-1', 'org-2'])])
loc('b4-locate-other-id-not-listed', 'only the transcript of the asked id counts', {**tfile('a', 'x\n'), **tfile('a', 'y\n', id_='sess-2')}, [ent('a')])
loc('b4-locate-win32', 'win32 paths', {'C:\\Users\\p\\.claude-a\\projects\\C--src-r\\sess-1.jsonl': F(jl({'cwd': 'C:\\src\\r'}), mtime='2026-10-01T10:00:00Z')},
    [{'account': 'a', 'slug': 'C--src-r', 'transcriptPath': 'C:\\Users\\p\\.claude-a\\projects\\C--src-r\\sess-1.jsonl', 'mtime': '2026-10-01T10:00:00.000Z',
      'cwd': 'C:\\src\\r', 'status': 'none', 'owner': None, 'orgsSeen': []}], plat='win32')
# alias groups: one entry per group, named by the representative
loc('b4-locate-alias-slot-reported-once', 'default aliased to the slot account: one entry, named after the slot account',
    managed(wl, extra=tfile('work', FULL_T)), [ent('work', cwd=PCWD, owner=own('acc-2', 'org-2'), orgs=['org-1', 'org-2'])])
loc('b4-locate-alias-symlink-representative-is-first-name', 'two names for one directory: the first name in order represents it',
    {HOMEP + '/.claude-zed': DIRE(), HOMEP + '/.claude-abc': LNK(HOMEP + '/.claude-zed'), HOMEP + '/.claude-zed/projects/%s/%s.jsonl' % (PSLUG, SID): F('x\n', mtime='2026-10-01T10:00:00Z')},
    [{**ent('abc'), 'transcriptPath': HOMEP + '/.claude-abc/projects/%s/%s.jsonl' % (PSLUG, SID)}])
# accounts that are not ok are skipped
loc('b4-locate-dangling-account-skipped', 'a dangling account is skipped, the others are searched',
    {HOMEP + '/.claude-gone': LNK('/mnt/gone'), **tfile('a', 'x\n')}, [ent('a')])
loc('b4-locate-unreadable-account-skipped', 'an unreadable account is skipped even though its target holds the transcript',
    {HOMEP + '/.claude-un': LNK('/data/un', unreadable=True), '/data/un/projects/%s/%s.jsonl' % (PSLUG, SID): F('x\n'), **tfile('a', 'x\n')}, [ent('a')])
loc('b4-locate-not-a-directory-entry-skipped', 'an entry that is a file is not an account', {HOMEP + '/.claude-file': F('x'), **tfile('a', 'x\n')}, [ent('a')])
# parents and transcripts that are links are skipped
loc('b4-locate-linked-projects-dir', 'a linked projects directory is followed',
    {cfgdir('a') + '/projects': LNK('/data/pp'), '/data/pp/%s/%s.jsonl' % (PSLUG, SID): F('x\n'), **tfile('b', 'x\n')}, [ent('a', mtime='2026-10-06T12:00:00.000Z'), ent('b')])
loc('b4-locate-linked-slug-dir', 'a linked project folder is followed',
    {cfgdir('a') + '/projects/' + PSLUG: LNK('/data/p'), '/data/p/%s.jsonl' % SID: F('x\n'), **tfile('a', 'y\n', slug='-other')}, [ent('a', mtime='2026-10-06T12:00:00.000Z'), ent('a', slug='-other')])
loc('b4-locate-symlinked-transcript-skipped', 'a symlinked transcript is not a regular file',
    {tpath('a'): LNK('/data/t.jsonl'), '/data/t.jsonl': F('x\n'), **tfile('b', 'x\n')}, [ent('b')])
loc('b4-locate-transcript-is-a-directory-skipped', 'a directory named <id>.jsonl is not a transcript', {tpath('a') + '/inner': F('x'), **tfile('b', 'x\n')}, [ent('b')])
loc('b4-locate-projects-is-a-file-skipped', 'a projects file is not a directory', {cfgdir('a') + '/projects': F('x'), **tfile('b', 'x\n')}, [ent('b')])
loc('b4-locate-unreadable-transcript-io-error', 'a transcript that cannot be read is IO_ERROR with its path', {tpath('a'): F('x\n', unreadable=True)}, None,
    expect=err('IO_ERROR', tpath('a')))
# transcript scan rules
def line_of(n_bytes, filler='x', head='{"cwd":"' + PCWD + '","pad":"'):
    base = len((head + '"}').encode())
    return head + filler * (n_bytes - base) + '"}'
L65536 = line_of(65536)
L65537 = line_of(65537)
assert len(L65536.encode()) == 65536 and len(L65537.encode()) == 65537
loc('b4-locate-line-of-65536-bytes-is-read', 'a line of exactly 65536 bytes is scanned', tfile('a', L65536 + '\n'), [ent('a', cwd=PCWD)])
loc('b4-locate-line-of-65537-bytes-is-skipped', 'a line of 65537 bytes is skipped', tfile('a', L65537 + '\n'), [ent('a', cwd=None)])
MB_HEAD = '{"cwd":"' + PCWD + '","pad":"'
MB_65536 = MB_HEAD + '\u00e9' * 32000 + 'x' * (65536 - len((MB_HEAD + '"}').encode()) - 64000) + '"}'
MB_65537 = MB_HEAD + '\u00e9' * 32000 + 'x' * (65537 - len((MB_HEAD + '"}').encode()) - 64000) + '"}'
assert len(MB_65536.encode()) == 65536 and len(MB_65537.encode()) == 65537 and len(MB_65537) < 65536
loc('b4-locate-line-limit-counts-bytes-kept', 'the limit counts bytes: a multibyte line of 65536 bytes is scanned', tfile('a', MB_65536 + '\n'), [ent('a', cwd=PCWD)])
loc('b4-locate-line-limit-counts-bytes-skipped', 'the limit counts bytes: a multibyte line of 65537 bytes (fewer characters) is skipped', tfile('a', MB_65537 + '\n'), [ent('a', cwd=None)])
loc('b4-locate-long-line-does-not-stop-the-scan', 'a skipped long line does not hide the lines after it',
    tfile('a', L65537 + '\n' + jl({'type': 'session-owner', 'accountUuid': 'a1', 'organizationUuid': 'o1'})), [ent('a', owner=own('a1', 'o1'), orgs=['o1'])])
BADUTF = ('{"type":"session-owner","organizationUuid":"bad-org","cwd":"' + PCWD + '","x":"').encode() + b'\xff' + b'"}\n'
loc('b4-locate-invalid-utf8-line-skipped', 'a line that is not valid UTF-8 is skipped whole, the others still count',
    tfile('a', FB(BADUTF + jl({'type': 'session-owner', 'accountUuid': 'a1', 'organizationUuid': 'o1'}).encode(), mtime='2026-10-01T10:00:00Z')),
    [ent('a', owner=own('a1', 'o1'), orgs=['o1'])])
loc('b4-locate-non-object-lines-skipped', 'lines that are not JSON objects are skipped',
    tfile('a', '[{"type":"session-owner","organizationUuid":"arr"}]\n"session-owner"\n5\nnull\ntrue\nnot json\n\n' + jl({'cwd': PCWD})), [ent('a', cwd=PCWD)])
loc('b4-locate-non-strict-json-skipped', 'NaN and trailing commas are not strict JSON',
    tfile('a', '{"type":"session-owner","organizationUuid":NaN}\n{"type":"session-owner","organizationUuid":"x",}\n' + jl({'type': 'credential_org', 'organizationUuid': 'ok-org'})),
    [ent('a', orgs=['ok-org'])])
loc('b4-locate-torn-last-line-ignored', 'a last line without a newline is ignored, even the only owner',
    tfile('a', jl({'cwd': PCWD}) + jd({'type': 'session-owner', 'accountUuid': 'a1', 'organizationUuid': 'o1'})), [ent('a', cwd=PCWD, owner=None, orgs=[])])
loc('b4-locate-torn-last-line-half-written', 'a half written last line is ignored too', tfile('a', jl({'cwd': PCWD}) + '{"type":"session-owner","organizationUu'),
    [ent('a', cwd=PCWD)])
loc('b4-locate-only-torn-line', 'a file with no newline at all has no scanned line', tfile('a', jd({'cwd': PCWD, 'type': 'session-owner', 'organizationUuid': 'o'})), [ent('a')])
loc('b4-locate-empty-transcript', 'an empty transcript still gives an entry', tfile('a', ''), [ent('a')])
loc('b4-locate-crlf-lines', 'a carriage return before the newline is JSON whitespace', tfile('a', jd({'cwd': PCWD}) + '\r\n' + jd({'type': 'credential_org', 'organizationUuid': 'o1'}) + '\r\n'),
    [ent('a', cwd=PCWD, orgs=['o1'])])
loc('b4-locate-cwd-slug-mismatch-is-null', 'a cwd whose project folder name is not the slug of the transcript is not used',
    tfile('a', jl({'cwd': '/home/p/elsewhere'}, {'cwd': '/home/p/proj/sub'})), [ent('a', cwd=None)])
loc('b4-locate-cwd-first-matching-wins', 'the first cwd whose slug matches wins, after non matching ones',
    tfile('a', jl({'cwd': '/other'}, {'cwd': 5}, {'cwd': PCWD}, {'cwd': '/home/p.proj'})), [ent('a', cwd=PCWD)])
loc('b4-locate-cwd-equal-slug-other-spelling', 'two spellings with the same slug: the first one is reported',
    tfile('a', jl({'cwd': '/home/p.proj'}, {'cwd': PCWD})), [ent('a', cwd='/home/p.proj')])
loc('b4-locate-cwd-nested-not-read', 'only a top level cwd field counts', tfile('a', jl({'message': {'cwd': PCWD}})), [ent('a', cwd=None)])
loc('b4-locate-cwd-on-any-line-type', 'a cwd on a session-owner line counts too', tfile('a', jl({'type': 'session-owner', 'cwd': PCWD, 'organizationUuid': 'o1'})),
    [ent('a', cwd=PCWD, owner=own(None, 'o1'), orgs=['o1'])])
loc('b4-locate-cwd-uses-folder-slug-of-transcript', 'the slug is the folder the transcript is in',
    tfile('a', jl({'cwd': '/home/p/other'}), slug='-home-p-other'), [ent('a', slug='-home-p-other', cwd='/home/p/other')])
loc('b4-locate-owner-is-last-line', 'the last session-owner line is the owner', tfile('a', jl(
    {'type': 'session-owner', 'accountUuid': 'a1', 'organizationUuid': 'o1'}, {'type': 'session-owner', 'accountUuid': 'a2', 'organizationUuid': 'o2'},
    {'type': 'credential_org', 'organizationUuid': 'o3'})), [ent('a', owner=own('a2', 'o2'), orgs=['o1', 'o2', 'o3'])])
loc('b4-locate-owner-missing-fields-null', 'owner fields that are absent or not strings are null', tfile('a', jl(
    {'type': 'session-owner'}, {'type': 'session-owner', 'accountUuid': 7, 'organizationUuid': None})), [ent('a', owner=own(None, None), orgs=[])])
loc('b4-locate-owner-later-line-overrides-partial', 'a later owner line replaces an earlier one completely', tfile('a', jl(
    {'type': 'session-owner', 'accountUuid': 'a1', 'organizationUuid': 'o1'}, {'type': 'session-owner'})), [ent('a', owner=own(None, None), orgs=['o1'])])
loc('b4-locate-type-must-match-exactly', 'type values are compared exactly', tfile('a', jl(
    {'type': 'Session-Owner', 'organizationUuid': 'x1'}, {'type': 'credential-org', 'organizationUuid': 'x2'}, {'type': ['session-owner'], 'organizationUuid': 'x3'},
    {'organizationUuid': 'x4'}, {'type': 'user', 'organizationUuid': 'x5'})), [ent('a')])
loc('b4-locate-orgs-first-seen-order-deduplicated', 'organizations are listed once, in first seen order', tfile('a', jl(
    {'type': 'credential_org', 'organizationUuid': 'org-b'}, {'type': 'session-owner', 'accountUuid': 'a', 'organizationUuid': 'org-a'},
    {'type': 'credential_org', 'organizationUuid': 'org-b'}, {'type': 'session-owner', 'accountUuid': 'a', 'organizationUuid': 'org-a'},
    {'type': 'credential_org', 'organizationUuid': 'org-c'})), [ent('a', owner=own('a', 'org-a'), orgs=['org-b', 'org-a', 'org-c'])])
loc('b4-locate-orgs-non-string-ignored', 'a non string organizationUuid adds nothing', tfile('a', jl(
    {'type': 'credential_org', 'organizationUuid': 5}, {'type': 'credential_org', 'organizationUuid': None}, {'type': 'credential_org'},
    {'type': 'credential_org', 'organizationUuid': ''})), [ent('a', orgs=[''])])
loc('b4-locate-two-slugs-one-account', 'the same id under two projects gives one entry per slug, cwd per slug', {
    **tfile('a', jl({'cwd': PCWD}), slug=PSLUG, mtime='2026-10-02T10:00:00Z'), **tfile('a', jl({'cwd': '/home/p/other'}), slug='-home-p-other', mtime='2026-10-03T10:00:00Z')},
    [ent('a', slug='-home-p-other', mtime='2026-10-03T10:00:00.000Z', cwd='/home/p/other'), ent('a', mtime='2026-10-02T10:00:00.000Z', cwd=PCWD)])
# statuses from B3 records that carry this session id
def rec(acc, pid, sid=SID, **kw):
    return {cfgdir(acc) + '/sessions/%d.json' % pid: sess(pid, sid=sid, **kw)}
LIVE_P = {'procStart': 'T1', 'pidDomain': 'host-1'}
loc('b4-locate-status-live', 'a live record of this session id', {**tfile('a', 'x\n'), **rec('a', 200)}, [ent('a', status='live')], processes={'200': LIVE_P})
loc('b4-locate-status-unknown', 'a record from another pid domain is unknown', {**tfile('a', 'x\n'), **rec('a', 200, dom='other-host')}, [ent('a', status='unknown')], processes={'200': LIVE_P})
loc('b4-locate-status-unknown-lookup-error', 'a failed process lookup is unknown', {**tfile('a', 'x\n'), **rec('a', 200)}, [ent('a', status='unknown')],
    processes={'200': {'pidDomain': 'host-1', 'lookupError': True}})
loc('b4-locate-status-dead', 'a record whose process is gone is dead', {**tfile('a', 'x\n'), **rec('a', 200)}, [ent('a', status='dead')])
loc('b4-locate-status-dead-pid-reuse', 'a reused pid is dead', {**tfile('a', 'x\n'), **rec('a', 200)}, [ent('a', status='dead')],
    processes={'200': {'procStart': 'OTHER', 'pidDomain': 'host-1'}})
loc('b4-locate-status-none-without-record', 'no record at all is none', tfile('a', 'x\n'), [ent('a', status='none')])
loc('b4-locate-status-none-other-session-record', 'a record of another session id does not count', {**tfile('a', 'x\n'), **rec('a', 200, sid='another')}, [ent('a', status='none')],
    processes={'200': LIVE_P})
loc('b4-locate-status-none-record-without-session-id', 'a record without a session id does not count', {**tfile('a', 'x\n'), cfgdir('a') + '/sessions/200.json': F(jd({'pid': 200, 'procStart': 'T1'}))},
    [ent('a', status='none')], processes={'200': LIVE_P})
loc('b4-locate-status-live-beats-unknown-and-dead', 'live wins over unknown and dead', {**tfile('a', 'x\n'), **rec('a', 200), **rec('a', 201, dom='other-host'), **rec('a', 202)},
    [ent('a', status='live')], processes={'200': LIVE_P, '202': {'procStart': 'OTHER', 'pidDomain': 'host-1'}})
loc('b4-locate-status-unknown-beats-dead', 'unknown wins over dead', {**tfile('a', 'x\n'), **rec('a', 201, dom='other-host'), **rec('a', 202)},
    [ent('a', status='unknown')], processes={'202': {'procStart': 'OTHER', 'pidDomain': 'host-1'}})
loc('b4-locate-status-per-account', 'each entry has the status of its own account', {**tfile('a', 'x\n'), **tfile('b', 'x\n'), **rec('a', 200)},
    [ent('a', status='live'), ent('b', status='none')], processes={'200': LIVE_P})
loc('b4-locate-status-record-in-other-account-not-counted', 'a live record in another account does not give this account a status', {**tfile('a', 'x\n'), **rec('b', 200)},
    [ent('a', status='none')], processes={'200': LIVE_P})
loc('b4-locate-status-claude-record', 'a Claude shaped live record', {**tfile('a', 'x\n'), cfgdir('a') + '/sessions/4242.json': crec(4242, sessionId=SID)},
    [ent('a', status='live')], processes={'4242': {'procStart': '12345678', 'pidDomain': DOM}}, domain=DOM)

# sessions_for_all
def tf2(account, id_, mtime, slug=PSLUG):
    return {tpath(account, slug, id_): F('x\n', mtime=mtime)}
def sa(account, id_, mtime):
    return {'account': account, 'id': id_, 'mtime': mtime}
allc('b4-sessions-for-all-merged-newest-first', 'sessions of every account for a cwd, newest first',
     {**tf2('a', 'one', '2026-10-01T10:00:00Z'), **tf2('b', 'two', '2026-10-03T10:00:00.250Z'), **tf2('default', 'three', '2026-10-02T10:00:00Z')},
     [sa('b', 'two', '2026-10-03T10:00:00.250Z'), sa('default', 'three', '2026-10-02T10:00:00.000Z'), sa('a', 'one', '2026-10-01T10:00:00.000Z')])
allc('b4-sessions-for-all-equal-mtime-account-then-id', 'equal mtimes: account bytewise, then id bytewise',
     {**tf2('b', 'x1', '2026-10-01T10:00:00Z'), **tf2('a', 'z9', '2026-10-01T10:00:00Z'), **tf2('a', 'y1', '2026-10-01T10:00:00Z'), **tf2('z', 'k', '2026-10-01T10:00:00Z')},
     [sa('a', 'y1', '2026-10-01T10:00:00.000Z'), sa('a', 'z9', '2026-10-01T10:00:00.000Z'), sa('b', 'x1', '2026-10-01T10:00:00.000Z'), sa('z', 'k', '2026-10-01T10:00:00.000Z')])
allc('b4-sessions-for-all-same-id-two-accounts', 'the same id in two accounts is listed twice', {**tf2('a', 'same', '2026-10-01T10:00:00Z'), **tf2('b', 'same', '2026-10-02T10:00:00Z')},
     [sa('b', 'same', '2026-10-02T10:00:00.000Z'), sa('a', 'same', '2026-10-01T10:00:00.000Z')])
allc('b4-sessions-for-all-other-cwd-not-listed', 'another project folder is not read', {**tf2('a', 'one', '2026-10-01T10:00:00Z'), **tf2('a', 'two', '2026-10-02T10:00:00Z', slug='-other')},
     [sa('a', 'one', '2026-10-01T10:00:00.000Z')])
allc('b4-sessions-for-all-empty', 'no account has sessions for the cwd', {HOMEP + '/.claude-a': DIRE()}, [])
allc('b4-sessions-for-all-alias-listed-once', 'an alias group is listed once under its representative', managed(wl, extra=tf2('work', 'one', '2026-10-01T10:00:00Z')),
     [sa('work', 'one', '2026-10-01T10:00:00.000Z')])
allc('b4-sessions-for-all-symlink-alias-listed-once', 'two names for one directory: only the first name',
     {HOMEP + '/.claude-zed': DIRE(), HOMEP + '/.claude-abc': LNK(HOMEP + '/.claude-zed'), HOMEP + '/.claude-zed/projects/%s/one.jsonl' % PSLUG: F('x', mtime='2026-10-01T10:00:00Z')},
     [sa('abc', 'one', '2026-10-01T10:00:00.000Z')])
allc('b4-sessions-for-all-skips-accounts-that-are-not-ok', 'dangling and unreadable accounts are skipped',
     {HOMEP + '/.claude-gone': LNK('/mnt/gone'), HOMEP + '/.claude-un': LNK('/data/un', unreadable=True), '/data/un/projects/%s/hid.jsonl' % PSLUG: F('x'),
      **tf2('a', 'one', '2026-10-01T10:00:00Z')}, [sa('a', 'one', '2026-10-01T10:00:00.000Z')])
allc('b4-sessions-for-all-linked-parents', 'linked folders are followed, linked transcripts are not listed',
     {cfgdir('a') + '/projects': LNK('/data/pp'), '/data/pp/%s/x1.jsonl' % PSLUG: F('x'), cfgdir('b') + '/projects/' + PSLUG: LNK('/data/p'), '/data/p/x2.jsonl': F('x'),
      tpath('c', id_='x3'): LNK('/data/t.jsonl'), '/data/t.jsonl': F('x'), **tf2('d', 'ok-1', '2026-10-01T10:00:00Z')},
     [sa('a', 'x1', '2026-10-06T12:00:00.000Z'), sa('b', 'x2', '2026-10-06T12:00:00.000Z'), sa('d', 'ok-1', '2026-10-01T10:00:00.000Z')])
allc('b4-sessions-for-all-ignores-invalid-ids', 'only valid <id>.jsonl names are listed', {**tf2('a', 'ok-1', '2026-10-01T10:00:00Z'), tpath('a', id_='bad.id'): F('x'), cfgdir('a') + '/projects/' + PSLUG + '/notes.txt': F('x')},
     [sa('a', 'ok-1', '2026-10-01T10:00:00.000Z')])
allc('b4-sessions-for-all-hashed-slug', 'a long cwd uses the hashed folder name', {tpath('a', slug='-' + 'a' * 199 + '-' + h36('/' + 'a' * 200), id_='h-1'): F('x', mtime='2026-10-01T10:00:00Z')},
     [sa('a', 'h-1', '2026-10-01T10:00:00.000Z')], cwd='/' + 'a' * 200)

# ---- B5 entries from Claude Code's own signals
import datetime as _dt
NOW_S = calendar.timegm((2026, 10, 6, 12, 0, 0))


def iso_s(sec):
    return _dt.datetime.fromtimestamp(sec, _dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def lent(window, sec):
    return {'window': window, 'model': None, 'until': iso_s(sec), 'reason': 'rate_limit'}


def win(pct, resets):
    return {'used_percentage': pct, 'resets_at': resets}


def sline(id, desc, payload, entries, now=NOW):
    mk(id, desc, 'B5', op('limit_from_status_line', payload=payload), ok({'entries': entries}), now=now)


R5, R7 = NOW_S + 3600, NOW_S + 86400
BOTH = {'rate_limits': {'five_hour': win(100, R5), 'seven_day': win(100, R7)}}
sline('b5-status-line-both-windows-at-100', 'both windows at 100 percent give two entries', BOTH, [lent('five_hour', R5), lent('seven_day', R7)])
sline('b5-status-line-order-five-hour-then-seven-day', 'the order is five_hour then seven_day whatever the key order of the payload',
      {'rate_limits': {'seven_day': win(100, R7), 'five_hour': win(100, R5)}}, [lent('five_hour', R5), lent('seven_day', R7)])
sline('b5-status-line-only-five-hour', 'only the five hour window is at 100', {'rate_limits': {'five_hour': win(100, R5), 'seven_day': win(40, R7)}}, [lent('five_hour', R5)])
sline('b5-status-line-only-seven-day', 'only the seven day window is at 100', {'rate_limits': {'five_hour': win(99, R5), 'seven_day': win(100, R7)}}, [lent('seven_day', R7)])
sline('b5-status-line-99-9-is-not-limited', '99.9 percent is not limited', {'rate_limits': {'five_hour': win(99.9, R5), 'seven_day': win(99.9, R7)}}, [])
sline('b5-status-line-over-100-is-limited', 'more than 100 percent is limited', {'rate_limits': {'five_hour': win(130.5, R5), 'seven_day': win(101, R7)}},
      [lent('five_hour', R5), lent('seven_day', R7)])
sline('b5-status-line-100-point-0-is-limited', 'a float 100.0 is 100', {'rate_limits': {'five_hour': win(100.0, R5)}}, [lent('five_hour', R5)])
sline('b5-status-line-zero-percent', 'zero percent', {'rate_limits': {'five_hour': win(0, R5)}}, [])
sline('b5-status-line-reset-in-the-past', 'a reset in the past gives no entry', {'rate_limits': {'five_hour': win(100, NOW_S - 1), 'seven_day': win(100, R7)}}, [lent('seven_day', R7)])
sline('b5-status-line-reset-equal-to-now', 'a reset equal to now is not later than now', {'rate_limits': {'five_hour': win(100, NOW_S)}}, [])
sline('b5-status-line-reset-one-second-ahead', 'one second ahead is later than now', {'rate_limits': {'five_hour': win(100, NOW_S + 1)}}, [lent('five_hour', NOW_S + 1)])
sline('b5-status-line-fractional-reset-drops-the-fraction', 'fractional seconds are dropped from until', {'rate_limits': {'five_hour': win(100, R5 + 0.75)}}, [lent('five_hour', R5)])
sline('b5-status-line-reset-as-string-ignored', 'a resets_at that is a string is ignored', {'rate_limits': {'five_hour': win(100, str(R5)), 'seven_day': win(100, R7)}}, [lent('seven_day', R7)])
sline('b5-status-line-reset-as-rfc3339-string-ignored', 'an RFC 3339 string is not epoch seconds', {'rate_limits': {'five_hour': win(100, '2026-10-06T13:00:00Z')}}, [])
sline('b5-status-line-reset-as-bool-ignored', 'a boolean resets_at is not a number', {'rate_limits': {'five_hour': win(100, True)}}, [])
sline('b5-status-line-reset-null-ignored', 'a null resets_at', {'rate_limits': {'five_hour': win(100, None)}}, [])
sline('b5-status-line-reset-missing-ignored', 'a missing resets_at', {'rate_limits': {'five_hour': {'used_percentage': 100}}}, [])
sline('b5-status-line-reset-beyond-year-9999-ignored', 'a reset that cannot be written as a four digit year is ignored', {'rate_limits': {'five_hour': win(100, 253402300800), 'seven_day': win(100, R7)}},
      [lent('seven_day', R7)])
sline('b5-status-line-reset-last-second-of-9999', 'the last second of year 9999 is still formatted', {'rate_limits': {'five_hour': win(100, 253402300799)}},
      [{'window': 'five_hour', 'model': None, 'until': '9999-12-31T23:59:59Z', 'reason': 'rate_limit'}])
sline('b5-status-line-percentage-as-string-ignored', 'used_percentage as a string is not a number', {'rate_limits': {'five_hour': win('100', R5), 'seven_day': win(100, R7)}}, [lent('seven_day', R7)])
sline('b5-status-line-percentage-as-bool-ignored', 'a boolean used_percentage is not a number', {'rate_limits': {'five_hour': win(True, R5)}}, [])
sline('b5-status-line-percentage-null-ignored', 'a null used_percentage', {'rate_limits': {'five_hour': win(None, R5)}}, [])
sline('b5-status-line-percentage-missing-ignored', 'a missing used_percentage', {'rate_limits': {'five_hour': {'resets_at': R5}}}, [])
sline('b5-status-line-window-not-an-object', 'a window that is not an object', {'rate_limits': {'five_hour': 100, 'seven_day': [100, R7]}}, [])
sline('b5-status-line-other-windows-ignored', 'other windows are never read', {'rate_limits': {'seven_day_opus': win(100, R7), 'one_hour': win(100, R5)}}, [])
sline('b5-status-line-extra-keys-ignored', 'extra keys do not matter', {'model': {'id': 'x'}, 'rate_limits': {'five_hour': {**win(100, R5), 'extra': 1}}}, [lent('five_hour', R5)])
sline('b5-status-line-no-rate-limits', 'a payload without rate_limits', {'model': {'id': 'x'}}, [])
sline('b5-status-line-rate-limits-not-an-object', 'rate_limits that is not an object', {'rate_limits': [win(100, R5)]}, [])
sline('b5-status-line-rate-limits-null', 'rate_limits that is null', {'rate_limits': None}, [])
sline('b5-status-line-empty-object', 'an empty payload', {}, [])
sline('b5-status-line-payload-null', 'a null payload', None, [])
sline('b5-status-line-payload-array', 'a payload that is an array', [BOTH], [])
sline('b5-status-line-payload-string', 'a payload that is a string', 'rate_limits', [])
sline('b5-status-line-payload-number', 'a payload that is a number', 100, [])
sline('b5-status-line-uses-the-case-now', 'now comes from the case: a later now makes the same reset past', {'rate_limits': {'five_hour': win(100, R5)}}, [], now='2026-10-06T13:00:00Z')
sline('b5-status-line-negative-reset', 'a negative resets_at is long past', {'rate_limits': {'five_hour': win(100, -5)}}, [])
# ---- B7 exemptPids
XP = {'procStart': 'T1', 'pidDomain': 'host-1'}


def ad_x(id, desc, expect, args, files, procs, **kw):
    mk(id, desc, 'B7', op('adopt', name='work', **args), expect, fs=unmanaged(wl, extra=files), processes=procs, **kw)


def ac_x(id, desc, expect, args, files, procs, **kw):
    mk(id, desc, 'B7', op('activate', name='personal', **args), expect, fs={**M2X, **files}, processes=procs, **kw)


M2X = managed(wl, extra={'/home/p/.claude-personal/.claude.json': F('{"p":1}'), '/home/p/.claude-personal/.credentials.json': F('pc'),
                         '/home/p/.claude-work/.credentials.json': F('wc')})
ADOPTED = {'/home/p/.claude': {'type': 'symlink', 'target': '/home/p/.claude-work'}, '/home/p/.claude-work/.credentials.json': {'type': 'file', 'content': 'cred'},
           '/home/p/.claude-slot.lock': None}
NOT_ADOPTED = {'/home/p/.claude': {'type': 'dir'}, '/home/p/.claude-work': None, '/home/p/.claude-slot.lock': None}
STAY = {'/home/p/.claude': {'type': 'symlink', 'target': '/home/p/.claude-work'}, '/home/p/.claude-slot.lock': None}
DS = '/home/p/.claude/sessions/'
WS = '/home/p/.claude-work/sessions/'
MANAGED_OK = ok({'state': 'managed', 'name': 'work'})
MANAGED_P = ok({'state': 'managed', 'name': 'personal'})
ad_x('b7-adopt-exempt-live-pid-proceeds', 'a live session whose pid is exempt does not block adopt', MANAGED_OK, {'exemptPids': [55]},
     {DS + '55.json': sess(55, sid='s-live')}, {'55': XP}, expectFs=ADOPTED)
ad_x('b7-adopt-live-not-exempt-still-refused', 'a live session that is not exempt still blocks', err('SESSION_LIVE', None), {'exemptPids': [56]},
     {DS + '55.json': sess(55, sid='s-live')}, {'55': XP}, expectFs=NOT_ADOPTED)
ad_x('b7-adopt-exempt-empty-list-refused', 'an empty exemptPids is the same as none', err('SESSION_LIVE', None), {'exemptPids': []},
     {DS + '55.json': sess(55, sid='s-live')}, {'55': XP}, expectFs=NOT_ADOPTED)
ad_x('b7-adopt-exempt-unknown-pid-proceeds-without-force', 'an unknown session that is exempt proceeds without force', MANAGED_OK, {'exemptPids': [55]},
     {DS + '55.json': sess(55, dom='other-host')}, {}, expectFs=ADOPTED)
ad_x('b7-adopt-exempt-other-pid-unknown-still-refused', 'exempting another pid does not help an unknown session', err('SESSION_LIVE', None), {'exemptPids': [54, 56]},
     {DS + '55.json': sess(55, dom='other-host')}, {}, expectFs=NOT_ADOPTED)
ad_x('b7-adopt-exempt-one-of-two-live-still-refused', 'with two live sessions exempting one is not enough', err('SESSION_LIVE', None), {'exemptPids': [55]},
     {DS + '55.json': sess(55, sid='s-a'), DS + '56.json': sess(56, sid='s-b')}, {'55': XP, '56': XP}, expectFs=NOT_ADOPTED)
ad_x('b7-adopt-exempt-both-live-proceeds', 'exempting every live session lets adopt proceed', MANAGED_OK, {'exemptPids': [56, 55]},
     {DS + '55.json': sess(55, sid='s-a'), DS + '56.json': sess(56, sid='s-b')}, {'55': XP, '56': XP}, expectFs=ADOPTED)
ad_x('b7-adopt-exempt-is-by-pid-not-session-id', 'a record with the same session id under another pid still blocks', err('SESSION_LIVE', None), {'exemptPids': [55]},
     {DS + '55.json': sess(55, sid='same'), DS + '56.json': sess(56, sid='same')}, {'55': XP, '56': XP}, expectFs=NOT_ADOPTED)
ad_x('b7-adopt-exempt-dead-pid-harmless', 'a dead session never blocked and an exemption changes nothing', MANAGED_OK, {'exemptPids': [55]},
     {DS + '55.json': sess(55, sid='s-dead')}, {}, expectFs=ADOPTED)
ad_x('b7-adopt-exempt-live-with-force-proceeds', 'force and an exemption together: the exempt live session is skipped', MANAGED_OK, {'exemptPids': [55], 'force': True},
     {DS + '55.json': sess(55, sid='s-live')}, {'55': XP}, expectFs=ADOPTED)
ad_x('b7-adopt-exempt-live-other-not-exempt-force-refused', 'force does not override a live session that is not exempt', err('SESSION_LIVE', None), {'exemptPids': [55], 'force': True},
     {DS + '55.json': sess(55, sid='s-a'), DS + '56.json': sess(56, sid='s-b')}, {'55': XP, '56': XP}, expectFs=NOT_ADOPTED)
ad_x('b7-adopt-exempt-lookup-error-pid-proceeds', 'a session whose lookup failed is unknown and an exemption skips it', MANAGED_OK, {'exemptPids': [55]},
     {DS + '55.json': sess(55, sid='s-x')}, {'55': {'pidDomain': 'host-1', 'lookupError': True}}, expectFs=ADOPTED)
ac_x('b7-activate-exempt-live-pid-proceeds', 'a live session in the slot account whose pid is exempt does not block activate', MANAGED_P, {'exemptPids': [300]},
     {WS + '300.json': sess(300, sid='s-live')}, {'300': XP})
ac_x('b7-activate-live-not-exempt-still-refused', 'a live session that is not exempt still blocks', err('SESSION_LIVE', None), {'exemptPids': [301]},
     {WS + '300.json': sess(300, sid='s-live')}, {'300': XP}, expectFs=STAY)
ac_x('b7-activate-exempt-empty-list-refused', 'an empty exemptPids is the same as none', err('SESSION_LIVE', None), {'exemptPids': []},
     {WS + '300.json': sess(300, sid='s-live')}, {'300': XP}, expectFs=STAY)
ac_x('b7-activate-exempt-unknown-pid-proceeds-without-force', 'an unknown session that is exempt proceeds without force', MANAGED_P, {'exemptPids': [300]},
     {WS + '300.json': sess(300, dom='other-host')}, {})
ac_x('b7-activate-exempt-other-pid-unknown-still-refused', 'exempting another pid does not help an unknown session', err('SESSION_LIVE', None), {'exemptPids': [299]},
     {WS + '300.json': sess(300, dom='other-host')}, {}, expectFs=STAY)
ac_x('b7-activate-exempt-one-of-two-live-still-refused', 'with two live sessions exempting one is not enough', err('SESSION_LIVE', None), {'exemptPids': [300]},
     {WS + '300.json': sess(300, sid='s-a'), WS + '301.json': sess(301, sid='s-b')}, {'300': XP, '301': XP}, expectFs=STAY)
ac_x('b7-activate-exempt-both-live-proceeds', 'exempting every live session lets activate proceed', MANAGED_P, {'exemptPids': [301, 300]},
     {WS + '300.json': sess(300, sid='s-a'), WS + '301.json': sess(301, sid='s-b')}, {'300': XP, '301': XP})
ac_x('b7-activate-exempt-is-by-pid-not-session-id', 'a record with the same session id under another pid still blocks', err('SESSION_LIVE', None), {'exemptPids': [300]},
     {WS + '300.json': sess(300, sid='same'), WS + '301.json': sess(301, sid='same')}, {'300': XP, '301': XP}, expectFs=STAY)
ac_x('b7-activate-exempt-live-with-force-proceeds', 'force and an exemption together: the exempt live session is skipped', MANAGED_P, {'exemptPids': [300], 'force': True},
     {WS + '300.json': sess(300, sid='s-live')}, {'300': XP})
ac_x('b7-activate-exempt-live-other-not-exempt-force-refused', 'force does not override a live session that is not exempt', err('SESSION_LIVE', None), {'exemptPids': [300], 'force': True},
     {WS + '300.json': sess(300, sid='s-a'), WS + '301.json': sess(301, sid='s-b')}, {'300': XP, '301': XP}, expectFs=STAY)
ac_x('b7-activate-exempt-only-checks-the-slot-account', 'a live session in the target account never blocked, exempt or not', MANAGED_P, {'exemptPids': []},
     {'/home/p/.claude-personal/sessions/300.json': sess(300, sid='s-live')}, {'300': XP})


# ================= B8 hops between accounts
import json as _json

STATE = '/home/p/.local/state/' + NAME
HOPS = STATE + '/hops'
H1 = '20261006T120000Z-1.json'
AT = '2026-10-06T12:00:00Z'
LIVE_P = {'200': {'procStart': 'T1', 'pidDomain': 'host-1'}}


def cj(o):
    return _json.dumps(o, separators=(',', ':'), ensure_ascii=False) + '\n'


def gpath(account):
    return HOMEP + '/.claude.json' if account == 'default' else cfgdir(account) + '/.claude.json'


def gcfg(account, acc=None, org=None):
    o = {}
    if acc is not None:
        o['accountUuid'] = acc
    if org is not None:
        o['organizationUuid'] = org
    return {gpath(account): F(jd({'oauthAccount': o}))}


def trn(owner=('acc-a', 'org-a'), cwd=PCWD, orgs=()):
    """A transcript: a cwd line, credential_org lines, then the session-owner line."""
    lines = []
    if cwd is not None:
        lines.append({'type': 'user', 'cwd': cwd})
    lines += [{'type': 'credential_org', 'organizationUuid': o} for o in orgs]
    if owner is not None:
        d = {'type': 'session-owner'}
        if owner[0] is not None:
            d['accountUuid'] = owner[0]
        if owner[1] is not None:
            d['organizationUuid'] = owner[1]
        lines.append(d)
    return jl(*lines) if lines else ''


def derived(*ids, via=None):
    """A derived-from line listing session ids (each `id` or `(id, via)`)."""
    items = []
    for i in ids:
        i, v = i if isinstance(i, tuple) else (i, via)
        d = {'type': 'claude_code_session', 'id': i}
        if v is not None:
            d['via'] = v
        items.append(d)
    return {'type': 'derived-from', 'v': 1, 'sessions': items}


def hrec(fa, fid, ta, tid, fu=None, fo=None, tu=None, to=None, via='switch', at=AT):
    return {'version': 1, 'via': via, 'at': at,
            'from': {'account': fa, 'sessionId': fid, 'accountUuid': fu, 'organizationUuid': fo},
            'to': {'account': ta, 'sessionId': tid, 'accountUuid': tu, 'organizationUuid': to}}


def hfile(rec, name=H1, base=HOPS):
    return {base + '/' + name: F(rec if isinstance(rec, str) else jd(rec))}


def resume_of(cwd=PCWD, allow=True, sid=SID):
    return {'cwd': cwd, 'args': ['--resume', sid] + (['--allow-account-switch'] if allow else [])}


def plan_of(status='none', holds='none', differ=True, crosses=True, cwd=PCWD, allow=None, sid=SID, tstatus='none'):
    return {'sourceStatus': status, 'targetStatus': tstatus, 'targetHolds': holds, 'loginsDiffer': differ, 'crossesOrg': crosses,
            'resume': resume_of(cwd, differ is not False if allow is None else allow, sid)}


def fp(id, desc, files, expect, ref='a:' + SID, to='b', **kw):
    mk(id, desc, 'B8', op('plan_move', ref=ref, to=to), expect if 'error' in expect else ok(expect), fs=files, **kw)


SRC = tfile('a', trn())
TGT = gcfg('b', 'acc-b', 'org-b')
fp('b8-plan-basic', 'a session owned by another account in another organization: both differ, resume allows the switch', {**SRC, **TGT, cfgdir('b'): DIRE()}, plan_of())
fp('b8-plan-target-prefix', 'the target holds an older copy of the transcript: prefix',
   {**SRC, **TGT, **tfile('b', trn()[:20])}, plan_of(holds='prefix'))
fp('b8-plan-target-diverged', 'the target holds a different transcript: diverged', {**SRC, **TGT, **tfile('b', 'other\n')}, plan_of(holds='diverged'))
fp('b8-plan-target-other', 'the target holds only a tasks folder of the id, no transcript under a source slug: other',
   {**SRC, **TGT, cfgdir('b') + '/tasks/sess-1/t.json': F('{}')}, plan_of(holds='other'))
fp('b8-plan-target-other-slug', 'a target transcript under a slug the source does not have: other',
   {**SRC, **TGT, **tfile('b', 'x\n', slug='-elsewhere')}, plan_of(holds='other'))
fp('b8-plan-target-equal-is-prefix', 'an identical target transcript is a prefix', {**SRC, **TGT, **tfile('b', trn())}, plan_of(holds='prefix'))
fp('b8-plan-diverged-reports-not-fails', 'divergence in the second slug is reported as diverged, never an error',
   {**tfile('a', trn(), slug='-aaa'), **tfile('a', trn(), slug='-bbb'), **tfile('b', trn(), slug='-aaa'), **tfile('b', 'zzz', slug='-bbb'), **TGT},
   plan_of(holds='diverged', cwd=None))
fp('b8-plan-accounts-same', 'the same login on both sides: loginsDiffer false and no --allow-account-switch',
   {**tfile('a', trn(owner=('acc-1', 'org-a'))), **gcfg('b', 'acc-1', 'org-a')}, plan_of(differ=False, crosses=False))
fp('b8-plan-accounts-same-person-other-org', 'the same account in another organization is another login',
   {**tfile('a', trn(owner=('acc-1', 'org-a'))), **gcfg('b', 'acc-1', 'org-b')}, plan_of(crosses=True))
fp('b8-plan-accounts-unknown-owner-without-org', 'an owner record without organizationUuid: unknown',
   {**tfile('a', trn(owner=('acc-b', None))), **TGT}, plan_of(differ='unknown', crosses='unknown'))
fp('b8-plan-accounts-unknown-no-identity', 'no identity for the target: loginsDiffer and crossesOrg are unknown, the switch flag is kept',
   {**SRC, cfgdir('b'): DIRE()}, plan_of(differ='unknown', crosses='unknown'))
fp('b8-plan-accounts-unknown-target-uuid-null', 'the target identity has no accountUuid: loginsDiffer unknown', {**SRC, **gcfg('b', None, 'org-b')},
   plan_of(differ='unknown', crosses=True))
fp('b8-plan-accounts-unknown-owner-missing', 'no session-owner in the transcript: loginsDiffer unknown, the orgs seen still count',
   {**tfile('a', trn(owner=None, orgs=['org-x'])), **TGT}, plan_of(differ='unknown', crosses=True))
fp('b8-plan-accounts-unknown-owner-without-account-uuid', 'an owner record without accountUuid: unknown',
   {**tfile('a', trn(owner=(None, 'org-b'))), **TGT}, plan_of(differ='unknown', crosses=False))
fp('b8-plan-crosses-false-same-org', 'every organization seen is the target organization', {**tfile('a', trn(owner=('acc-a', 'org-b'), orgs=['org-b'])), **TGT},
   plan_of(crosses=False))
fp('b8-plan-crosses-false-owner-org-only', 'only the owner organization, equal to the target: false', {**tfile('a', trn(owner=('acc-a', 'org-b'))), **TGT},
   plan_of(crosses=False))
fp('b8-plan-crosses-true-earlier-org', 'an earlier organization in orgsSeen differs although the owner organization matches',
   {**tfile('a', trn(owner=('acc-a', 'org-b'), orgs=['org-old'])), **TGT}, plan_of(crosses=True))
fp('b8-plan-crosses-true-owner-org-only', 'the owner organization alone differs from the target', {**SRC, **TGT}, plan_of(crosses=True))
fp('b8-plan-crosses-unknown-target-org-null', 'the target has no organizationUuid: unknown', {**SRC, **gcfg('b', 'acc-b', None)},
   plan_of(differ='unknown', crosses='unknown'))
fp('b8-plan-crosses-unknown-source-shows-no-org', 'the transcript names no organization at all: unknown', {**tfile('a', trn(owner=('acc-a', None))), **TGT},
   plan_of(differ='unknown', crosses='unknown'))
fp('b8-plan-crosses-unknown-no-owner-no-orgs', 'no owner and no credential_org: unknown on both', {**tfile('a', trn(owner=None)), **TGT},
   plan_of(differ='unknown', crosses='unknown'))
# the content goes to the organization of whatever replaces the login of the target, which nobody knows
SAME_ORG = {**tfile('a', trn(owner=('acc-a', 'org-b'))), **TGT}
SETB = cfgdir('b') + '/settings.json'
for i, text, desc, crosses in (
        ('api-key', '{"env": {"ANTHROPIC_API_KEY": "k"}}', 'a key in the settings of the target: unknown', 'unknown'),
        ('helper', '{"apiKeyHelper": "h"}', 'an apiKeyHelper in the settings of the target: unknown', 'unknown'),
        ('credentials-elsewhere', '{"env": {"CLAUDE_SECURESTORAGE_CONFIG_DIR": "/srv/s"}}', 'the settings of the target take the credentials of another directory: unknown', 'unknown'),
        ('credentials-own', jd({'env': {'CLAUDE_SECURESTORAGE_CONFIG_DIR': cfgdir('b')}}), 'the settings of the target name its own credentials: false', False),
        ('settings-not-parsed', 'not json', 'a settings.json that Claude Code does not use: false', False)):
    fp('b8-plan-crosses-%s' % i, desc, {**SAME_ORG, SETB: F(text)}, plan_of(crosses=crosses))
# with CONFIG_DIR_REDIRECTED the credentials are read from the other directory
ELSEWHERE = F(jd({'env': {'CLAUDE_CONFIG_DIR': cfgdir('c')}}))
AWAY_B = {'error': {'code': 'CONFIG_DIR_REDIRECTED', 'path': SETB, 'target': cfgdir('c')}}
fp('b8-plan-target-redirected', 'the settings of the target send its sessions elsewhere, so nothing would find the session there', {**SAME_ORG, SETB: ELSEWHERE}, AWAY_B)
fp('b8-plan-target-redirected-first', 'it goes before what is wrong with the session', {**TGT, cfgdir('a'): DIRE(), SETB: ELSEWHERE}, AWAY_B)
fp('b8-plan-target-redirected-same', 'and after the same account', {**SRC, cfgdir('a') + '/settings.json': ELSEWHERE}, err('SAME_ACCOUNT'), to='a')
fp('b8-plan-crosses-redirected-own', 'the settings of the target name its own directory: false',
   {**SAME_ORG, SETB: F(jd({'env': {'CLAUDE_CONFIG_DIR': cfgdir('b')}}))}, plan_of(crosses=False))
fp('b8-plan-crosses-settings-unreadable', 'the settings of the target cannot be read, so what replaces its login is not known: unknown',
   {**SAME_ORG, SETB: {**F('{}'), 'unreadable': True}}, plan_of(crosses='unknown'))
fp('b8-plan-crosses-variable', 'a variable that launchEnv leaves replaces the login: unknown', SAME_ORG, plan_of(crosses='unknown'),
   env={'ANTHROPIC_API_KEY': 'k'})
fp('b8-plan-crosses-true-with-key', 'true stays true when the login is replaced', {**SRC, **TGT, SETB: F('{"env": {"ANTHROPIC_API_KEY": "k"}}')}, plan_of())
fp('b8-plan-live-source-reported', 'a live source session is reported, not refused',
   {**SRC, **TGT, cfgdir('a') + '/sessions/200.json': sess(200, sid=SID)}, plan_of(status='live'), processes=LIVE_P)
fp('b8-plan-unknown-source-reported', 'an unknown source session is reported as unknown',
   {**SRC, **TGT, cfgdir('a') + '/sessions/201.json': sess(201, sid=SID, dom='container-9')}, plan_of(status='unknown'))
fp('b8-plan-dead-source-reported', 'a dead record is reported as dead',
   {**SRC, **TGT, cfgdir('a') + '/sessions/202.json': sess(202, sid=SID)}, plan_of(status='dead'))
fp('b8-plan-target-live-reported', 'a live session with the id in the target is reported as targetStatus live, never refused',
   {**SRC, **TGT, cfgdir('b') + '/sessions/300.json': sess(300, sid=SID)}, plan_of(tstatus='live'), processes={'300': {'procStart': 'T1', 'pidDomain': 'host-1'}})
fp('b8-plan-target-unknown-reported', 'an unknown session in the target (other pid domain) is reported as unknown',
   {**SRC, **TGT, cfgdir('b') + '/sessions/301.json': sess(301, sid=SID, dom='container-9')}, plan_of(tstatus='unknown'))
fp('b8-plan-target-dead-reported', 'a dead record in the target is reported as dead',
   {**SRC, **TGT, cfgdir('b') + '/sessions/302.json': sess(302, sid=SID)}, plan_of(tstatus='dead'))
fp('b8-plan-target-status-none-other-id', 'a live session with another id in the target does not count: none',
   {**SRC, **TGT, cfgdir('b') + '/sessions/300.json': sess(300, sid='other-id')}, plan_of(tstatus='none'), processes={'300': {'procStart': 'T1', 'pidDomain': 'host-1'}})
fp('b8-plan-target-status-live-beats-unknown-and-dead', 'several records of the id in the target: live wins over unknown and dead',
   {**SRC, **TGT, cfgdir('b') + '/sessions/300.json': sess(300, sid=SID), cfgdir('b') + '/sessions/301.json': sess(301, sid=SID, dom='container-9'),
    cfgdir('b') + '/sessions/302.json': sess(302, sid=SID)}, plan_of(tstatus='live'), processes={'300': {'procStart': 'T1', 'pidDomain': 'host-1'}})
fp('b8-plan-target-status-unknown-beats-dead', 'unknown wins over dead in the target',
   {**SRC, **TGT, cfgdir('b') + '/sessions/301.json': sess(301, sid=SID, dom='container-9'), cfgdir('b') + '/sessions/302.json': sess(302, sid=SID)}, plan_of(tstatus='unknown'))
fp('b8-plan-target-status-independent-of-source', 'source dead and target live are reported separately',
   {**SRC, **TGT, cfgdir('a') + '/sessions/202.json': sess(202, sid=SID), cfgdir('b') + '/sessions/300.json': sess(300, sid=SID)},
   plan_of(status='dead', tstatus='live'), processes={'300': {'procStart': 'T1', 'pidDomain': 'host-1'}})
fp('b8-plan-target-live-with-prefix-holds-unchanged', 'targetHolds is computed as before while the target copy is live',
   {**SRC, **TGT, **tfile('b', trn()[:20]), cfgdir('b') + '/sessions/300.json': sess(300, sid=SID)}, plan_of(holds='prefix', tstatus='live'),
   processes={'300': {'procStart': 'T1', 'pidDomain': 'host-1'}})
fp('b8-plan-cwd-null', 'no cwd of this project in the transcript: resume cwd is null', {**tfile('a', trn(cwd=None)), **TGT}, plan_of(cwd=None))
fp('b8-plan-cwd-of-other-project-is-null', 'a cwd whose project folder is another slug does not count', {**tfile('a', trn(cwd='/home/p/else')), **TGT}, plan_of(cwd=None))
fp('b8-plan-newest-entry-is-the-source', 'two transcripts in the source account: the newest one gives cwd, owner and organizations',
   {**tfile('a', trn(owner=('acc-b', 'org-b'), cwd='/home/p/old'), slug='-home-p-old', mtime='2026-10-01T10:00:00Z'),
    **tfile('a', trn(owner=('acc-a', 'org-a')), mtime='2026-10-02T10:00:00Z'), **TGT}, plan_of(crosses=True))
fp('b8-plan-newest-entry-other-slug', 'the other transcript is the newest: its values win',
   {**tfile('a', trn(owner=('acc-b', 'org-b'), cwd='/home/p/old'), slug='-home-p-old', mtime='2026-10-03T10:00:00Z'),
    **tfile('a', trn(owner=('acc-a', 'org-a')), mtime='2026-10-02T10:00:00Z'), **TGT}, plan_of(differ=False, crosses=False, cwd='/home/p/old'))
fp('b8-plan-to-default', 'the target can be the default account: its identity is read from ~/.claude.json',
   {**SRC, **gcfg('default', 'acc-d', 'org-d')}, plan_of(), to='default')
fp('b8-plan-ref-account-alias-name', 'a ref naming the non-representative alias of the source account finds its transcript',
   {HOMEP + '/.claude-zed': DIRE(), HOMEP + '/.claude-abc': LNK(HOMEP + '/.claude-zed'),
    HOMEP + '/.claude-zed/projects/%s/%s.jsonl' % (PSLUG, SID): F(trn(), mtime='2026-10-01T10:00:00Z'), **TGT}, plan_of(), ref='zed:' + SID)
fp('b8-plan-win32', 'win32 paths', {'C:\\Users\\p\\.claude-a\\projects\\C--src-r\\sess-1.jsonl': F(trn(cwd='C:\\src\\r'), mtime='2026-10-01T10:00:00Z'),
                                   'C:\\Users\\p\\.claude-b\\.claude.json': F(jd({'oauthAccount': {'accountUuid': 'acc-b', 'organizationUuid': 'org-b'}}))},
   plan_of(cwd='C:\\src\\r'), plat='win32')
# errors, in order
fp('b8-plan-invalid-ref-no-colon', 'a ref without a colon', {}, err('INVALID_SESSION_REF', None), ref='a' + SID)
fp('b8-plan-ref-from-default', 'default is a valid ref account: its transcripts live under ~/.claude', {**tfile('default', trn()), **TGT}, plan_of(), ref='default:' + SID)
SLOT_SRC = managed(wl, extra=tfile('work', trn()))
fp('b8-plan-ref-default-in-slot-group', 'default and the slot account are one account: the ref default finds the transcript of the group', {**SLOT_SRC, **TGT}, plan_of(), ref='default:' + SID)
fp('b8-plan-slot-group-same-account', 'the slot account and default are the same account', {**SLOT_SRC, **TGT}, err('SAME_ACCOUNT', None), ref='work:' + SID, to='default')
fp('b8-plan-invalid-ref-before-gate', 'the ref is parsed before any account is looked at', {}, err('INVALID_SESSION_REF', None), ref='nope:', to='alsonope')
fp('b8-plan-ref-account-not-found', 'the ref account is gated first', {cfgdir('b'): DIRE()}, err('ACCOUNT_NOT_FOUND', HOMEP + '/.claude-zz'), ref='zz:' + SID)
fp('b8-plan-ref-gate-before-to-gate', 'both accounts missing: the ref account is reported', {}, err('ACCOUNT_NOT_FOUND', HOMEP + '/.claude-a'), to='b')
fp('b8-plan-to-account-not-found', 'the target account is gated second', {**SRC}, err('ACCOUNT_NOT_FOUND', HOMEP + '/.claude-b'))
fp('b8-plan-to-invalid-name', 'the target name must fit the grammar', {**SRC}, err('INVALID_NAME', None), to='Bad')
fp('b8-plan-to-dangling', 'a dangling target account is unavailable', {**SRC, HOMEP + '/.claude-b': LNK('/mnt/gone')}, err('ACCOUNT_UNAVAILABLE', HOMEP + '/.claude-b'))
fp('b8-plan-same-account', 'the target is the ref account', {**SRC}, err('SAME_ACCOUNT', None), to='a')
fp('b8-plan-same-account-alias', 'two names of one directory are the same account', {A: DIRE(), B: LNK(A), **SRC}, err('SAME_ACCOUNT', None))
fp('b8-plan-gate-before-same-account', 'a missing account is reported before SAME_ACCOUNT', {}, err('ACCOUNT_NOT_FOUND', HOMEP + '/.claude-a'), to='a')
fp('b8-plan-same-account-before-not-found', 'SAME_ACCOUNT comes before SESSION_NOT_FOUND', {cfgdir('a'): DIRE()}, err('SAME_ACCOUNT', None), to='a')
fp('b8-plan-session-not-found', 'the source account holds no transcript', {cfgdir('a'): DIRE(), cfgdir('b'): DIRE()}, err('SESSION_NOT_FOUND', None))
fp('b8-plan-not-found-only-other-locations', 'a tasks folder without a transcript is not enough', {cfgdir('a') + '/tasks/sess-1/t.json': F('{}'), cfgdir('b'): DIRE()},
   err('SESSION_NOT_FOUND', None))
fp('b8-plan-not-found-transcript-only-in-target', 'the transcript is only in the target account', {cfgdir('a'): DIRE(), **tfile('b', trn())}, err('SESSION_NOT_FOUND', None))


# ---- move_session
def move_case(id, desc, files, expect, ref='a:' + SID, to='b', force=None, expectFs=None, **kw):
    a = {'ref': ref, 'to': to}
    if force is not None:
        a['force'] = force
    mk(id, desc, 'B8', op('move_session', **a), expect, fs=files, expectFs=expectFs, **kw)


def move_ok(hop, copied=None, skipped=None, resume=None, **plan_kw):
    return ok({'hop': hop, 'copied': copied if copied is not None else ['projects/%s/%s.jsonl' % (PSLUG, SID)], 'skipped': skipped or [],
               'resume': resume if resume is not None else plan_of(**plan_kw)['resume']})


HOP_AB = hrec('a', SID, 'b', SID, 'acc-a', 'org-a', 'acc-b', 'org-b')
move_case('b8-move-target-redirected', 'the settings of the target send its sessions elsewhere: nothing is copied', {**SRC, **TGT, SETB: ELSEWHERE}, AWAY_B, force=True, expectFs={tpath('b'): None, HOPS: None})
for i, more, kw in (('key', {SETB: F('{"env": {"ANTHROPIC_API_KEY": "k"}}')}, {}), ('variable', {}, {'env': {'ANTHROPIC_API_KEY': 'k'}}), ('settings-closed', {SETB: {**F('{}'), 'unreadable': True}}, {})):
    move_case('b8-move-login-replaced-' + i, 'the record names no login that may not be the one that is used', {**SRC, **TGT, **more}, move_ok(hrec('a', SID, 'b', SID, 'acc-a', 'org-a')), expectFs={HOPS + '/' + H1: {'contentJson': hrec('a', SID, 'b', SID, 'acc-a', 'org-a')}}, **kw)
DIRS_0700 = {HOMEP + '/.local': {'type': 'dir', 'mode': '0700'}, HOMEP + '/.local/state': {'type': 'dir', 'mode': '0700'},
             STATE: {'type': 'dir', 'mode': '0700'}, HOPS: {'type': 'dir', 'mode': '0700'}}
move_case('b8-move-first-hop', 'the first hop copies the session and writes the record, creating the state directories with mode 0700',
          {**SRC, **TGT}, move_ok(HOP_AB),
          expectFs={**DIRS_0700, HOPS + '/' + H1: {'type': 'file', 'mode': '0600', 'content': cj(HOP_AB)},
                    tpath('b'): {'type': 'file', 'content': trn()}, tpath('a'): {'type': 'file', 'content': trn()}})
move_case('b8-move-hop-record-key-order', 'the record is written with fixed key order and no spaces: version, via, at, from, to; account, sessionId, accountUuid, organizationUuid',
          {**SRC, **TGT}, move_ok(HOP_AB),
          expectFs={HOPS + '/' + H1: {'content': '{"version":1,"via":"switch","at":"2026-10-06T12:00:00Z","from":{"account":"a","sessionId":"sess-1","accountUuid":"acc-a",'
                                                 '"organizationUuid":"org-a"},"to":{"account":"b","sessionId":"sess-1","accountUuid":"acc-b","organizationUuid":"org-b"}}\n'}})
move_case('b8-move-existing-state-dirs-untouched', 'existing state directories keep their mode', {**SRC, **TGT, STATE: DIRE(mode='0755'), HOPS: DIRE(mode='0750')}, move_ok(HOP_AB),
          expectFs={STATE: {'mode': '0755'}, HOPS: {'mode': '0750'}, HOPS + '/' + H1: {'type': 'file', 'contentJson': HOP_AB}})
move_case('b8-move-missing-parents-inside-home-created', 'missing parents inside home are created with mode 0700 too',
          {**SRC, **TGT}, move_ok(HOP_AB), env={'XDG_STATE_HOME': HOMEP + '/deep/er/state'},
          expectFs={HOMEP + '/deep': {'type': 'dir', 'mode': '0700'}, HOMEP + '/deep/er': {'type': 'dir', 'mode': '0700'},
                    HOMEP + '/deep/er/state': {'type': 'dir', 'mode': '0700'}, HOMEP + '/deep/er/state/' + NAME + '/hops': {'type': 'dir', 'mode': '0700'},
                    HOMEP + '/deep/er/state/' + NAME + '/hops/' + H1: {'type': 'file', 'contentJson': HOP_AB}})
move_case('b8-move-xdg-state-home', 'XDG_STATE_HOME is honoured', {**SRC, **TGT, '/xdg/st': DIRE()}, move_ok(HOP_AB), env={'XDG_STATE_HOME': '/xdg/st'},
          expectFs={'/xdg/st/' + NAME + '/hops/' + H1: {'type': 'file', 'contentJson': HOP_AB}, HOPS + '/' + H1: None, '/xdg/st/' + NAME: {'type': 'dir', 'mode': '0700'}})
move_case('b8-move-xdg-state-home-missing-outside-home', 'a missing XDG_STATE_HOME outside home is not created: IO_ERROR (the copy has been made)',
          {**SRC, **TGT}, err('IO_ERROR'), env={'XDG_STATE_HOME': '/xdg/st'},
          expectFs={'/xdg': None, tpath('b'): {'type': 'file', 'content': trn()}})
move_case('b8-move-xdg-relative-ignored', 'a relative XDG_STATE_HOME is ignored', {**SRC, **TGT}, move_ok(HOP_AB), env={'XDG_STATE_HOME': 'rel/st'},
          expectFs={HOPS + '/' + H1: {'type': 'file'}})
move_case('b8-move-second-hop-same-second-gets-2', 'a hop record of the same second exists: the new one is -2', {**SRC, **TGT, **hfile(hrec('x', 'o', 'y', 'o'))},
          move_ok(HOP_AB), expectFs={HOPS + '/' + H1: {'contentJson': hrec('x', 'o', 'y', 'o')}, HOPS + '/20261006T120000Z-2.json': {'type': 'file', 'contentJson': HOP_AB},
                                     HOPS + '/20261006T120000Z-3.json': None})
move_case('b8-move-smallest-free-n', 'the smallest free n is used, not the next after the highest', {**SRC, **TGT, **hfile('x', '20261006T120000Z-1.json'),
          **hfile('x', '20261006T120000Z-3.json')}, move_ok(HOP_AB),
          expectFs={HOPS + '/20261006T120000Z-2.json': {'type': 'file', 'contentJson': HOP_AB}, HOPS + '/20261006T120000Z-4.json': None})
move_case('b8-move-existing-garbage-file-is-skipped-over', 'an existing -1 that is not a hop record still takes its name', {**SRC, **TGT, **hfile('half writt')}, move_ok(HOP_AB),
          expectFs={HOPS + '/' + H1: {'content': 'half writt'}, HOPS + '/20261006T120000Z-2.json': {'contentJson': HOP_AB}})
move_case('b8-move-existing-directory-takes-the-name', 'a directory named -1 counts as existing', {**SRC, **TGT, HOPS + '/' + H1: DIRE()}, move_ok(HOP_AB),
          expectFs={HOPS + '/20261006T120000Z-2.json': {'contentJson': HOP_AB}})
move_case('b8-move-other-second-restarts-n', 'a record of another second does not count: n starts at 1', {**SRC, **TGT, **hfile(hrec('x', 'o', 'y', 'o'), '20261006T115959Z-1.json')},
          move_ok(HOP_AB), expectFs={HOPS + '/' + H1: {'contentJson': HOP_AB}})
move_case('b8-move-back-fast-forward', 'moving a session back to an account holding an older copy replaces it', {**SRC, **TGT, **tfile('b', trn()[:20]),
          cfgdir('b') + '/tasks/sess-1/old.json': F('old')}, move_ok(HOP_AB),
          expectFs={tpath('b'): {'content': trn()}, cfgdir('b') + '/tasks/sess-1/old.json': None, HOPS + '/' + H1: {'contentJson': HOP_AB}})
move_case('b8-move-back-with-other-account-roles', 'the hop back from b to a: the same machinery, the other direction',
          {**tfile('b', trn(owner=('acc-b', 'org-b'))), **tfile('a', trn(owner=('acc-b', 'org-b'))[:20]), **gcfg('a', 'acc-a', 'org-a')},
          move_ok(hrec('b', SID, 'a', SID, 'acc-b', 'org-b', 'acc-a', 'org-a')), ref='b:' + SID, to='a',
          expectFs={tpath('a'): {'content': trn(owner=('acc-b', 'org-b'))}, HOPS + '/' + H1: {'contentJson': hrec('b', SID, 'a', SID, 'acc-b', 'org-b', 'acc-a', 'org-a')}})
move_case('b8-move-live-source-refused', 'a live source session is SESSION_LIVE and nothing is written', {**SRC, **TGT, cfgdir('a') + '/sessions/200.json': sess(200, sid=SID)},
          err('SESSION_LIVE', None), processes=LIVE_P, expectFs={tpath('b'): None, STATE: None, HOMEP + '/.local': None})
move_case('b8-move-live-not-forceable', 'force never overrides a live session', {**SRC, **TGT, cfgdir('a') + '/sessions/200.json': sess(200, sid=SID)},
          err('SESSION_LIVE', None), force=True, processes=LIVE_P, expectFs={tpath('b'): None, STATE: None})
move_case('b8-move-unknown-source-refused', 'an unknown source session is refused without force', {**SRC, **TGT, cfgdir('a') + '/sessions/201.json': sess(201, sid=SID, dom='container-9')},
          err('SESSION_LIVE', None), expectFs={tpath('b'): None, STATE: None})
move_case('b8-move-force-with-unknown', 'force lets an unknown source session through', {**SRC, **TGT, cfgdir('a') + '/sessions/201.json': sess(201, sid=SID, dom='container-9')},
          move_ok(HOP_AB, status='unknown'), force=True, expectFs={tpath('b'): {'content': trn()}, HOPS + '/' + H1: {'contentJson': HOP_AB}})
move_case('b8-move-diverged-refused', 'a diverged target is SESSION_DIVERGED with its path and nothing is written', {**SRC, **TGT, **tfile('b', 'other\n')},
          err('SESSION_DIVERGED', tpath('b')), expectFs={tpath('b'): {'content': 'other\n'}, STATE: None})
move_case('b8-move-other-locations-session-exists', 'target locations without a transcript pair: SESSION_EXISTS', {**SRC, **TGT, cfgdir('b') + '/tasks/sess-1/t.json': F('{}')},
          err('SESSION_EXISTS', None), expectFs={tpath('b'): None, STATE: None})
move_case('b8-move-live-checked-before-diverged', 'SESSION_LIVE comes before SESSION_DIVERGED', {**SRC, **TGT, **tfile('b', 'other\n'), cfgdir('a') + '/sessions/200.json': sess(200, sid=SID)},
          err('SESSION_LIVE', None), processes=LIVE_P)
P300 = {'300': {'procStart': 'T1', 'pidDomain': 'host-1'}}
LIVE_TGT = {cfgdir('b') + '/sessions/300.json': sess(300, sid=SID)}
UNK_TGT = {cfgdir('b') + '/sessions/301.json': sess(301, sid=SID, dom='container-9')}
OLD_B = tfile('b', trn()[:20])
move_case('b8-move-target-live-refused', 'a live copy in the target is SESSION_LIVE and nothing is written', {**SRC, **TGT, **OLD_B, **LIVE_TGT},
          err('SESSION_LIVE', None), processes=P300, expectFs={tpath('b'): {'content': trn()[:20]}, STATE: None})
move_case('b8-move-target-live-not-forceable', 'force never overrides a live target', {**SRC, **TGT, **OLD_B, **LIVE_TGT},
          err('SESSION_LIVE', None), force=True, processes=P300, expectFs={tpath('b'): {'content': trn()[:20]}, STATE: None})
move_case('b8-move-target-unknown-refused', 'an unknown target session is refused without force', {**SRC, **TGT, **OLD_B, **UNK_TGT},
          err('SESSION_LIVE', None), expectFs={tpath('b'): {'content': trn()[:20]}, STATE: None})
move_case('b8-move-target-unknown-force-proceeds', 'force lets an unknown target session through', {**SRC, **TGT, **OLD_B, **UNK_TGT},
          move_ok(HOP_AB), force=True, expectFs={tpath('b'): {'content': trn()}, HOPS + '/' + H1: {'contentJson': HOP_AB}})
move_case('b8-move-target-dead-proceeds', 'a dead record in the target does not block', {**SRC, **TGT, **OLD_B, cfgdir('b') + '/sessions/302.json': sess(302, sid=SID)},
          move_ok(HOP_AB), expectFs={tpath('b'): {'content': trn()}, HOPS + '/' + H1: {'contentJson': HOP_AB}})
move_case('b8-move-target-live-without-copy-refused', 'a live target session with no copy there yet still refuses the hop', {**SRC, **TGT, **LIVE_TGT},
          err('SESSION_LIVE', None), processes=P300, expectFs={tpath('b'): None, STATE: None})
move_case('b8-move-target-live-checked-before-diverged', 'target SESSION_LIVE comes before SESSION_DIVERGED', {**SRC, **TGT, **tfile('b', 'other\n'), **LIVE_TGT},
          err('SESSION_LIVE', None), processes=P300)
move_case('b8-move-unpaired-target-transcript-refused', 'a target transcript under a slug the source lacks is SESSION_EXISTS and nothing is written',
          {**SRC, **TGT, **OLD_B, **tfile('b', 'keep', slug='-home-p-other')}, err('SESSION_EXISTS', None),
          expectFs={tpath('b'): {'content': trn()[:20]}, tpath('b', '-home-p-other'): {'content': 'keep'}, STATE: None})
move_case('b8-move-unpaired-checked-before-diverged', 'the unpaired target transcript is refused before SESSION_DIVERGED', {**SRC, **TGT, **tfile('b', 'other\n'), **tfile('b', 'keep', slug='-home-p-other')},
          err('SESSION_EXISTS', None))
move_case('b8-move-invalid-ref', 'an invalid ref fails before anything else', {**SRC, **TGT}, err('INVALID_SESSION_REF', None), ref='a-' + SID, expectFs={STATE: None})
move_case('b8-move-ref-account-not-found', 'the account gate applies', {**TGT}, err('ACCOUNT_NOT_FOUND', HOMEP + '/.claude-a'), expectFs={STATE: None})
move_case('b8-move-to-account-not-found', 'the target account gate applies', {**SRC}, err('ACCOUNT_NOT_FOUND', HOMEP + '/.claude-b'), expectFs={STATE: None})
move_case('b8-move-same-account', 'SAME_ACCOUNT', {**SRC}, err('SAME_ACCOUNT', None), to='a', expectFs={STATE: None})
move_case('b8-move-session-not-found', 'SESSION_NOT_FOUND', {cfgdir('a'): DIRE(), cfgdir('b'): DIRE()}, err('SESSION_NOT_FOUND', None), expectFs={STATE: None})
move_case('b8-move-record-with-unknowns-null', 'unknown owner and identity are null in the record', {**tfile('a', trn(owner=None)), cfgdir('b'): DIRE()},
          move_ok(hrec('a', SID, 'b', SID), differ='unknown', crosses='unknown'), expectFs={HOPS + '/' + H1: {'contentJson': hrec('a', SID, 'b', SID)}})
move_case('b8-move-result-resume-without-switch-flag', 'same accountUuid: the result resume has no --allow-account-switch',
          {**tfile('a', trn(owner=('acc-1', 'org-a'))), **gcfg('b', 'acc-1', 'org-a')}, move_ok(hrec('a', SID, 'b', SID, 'acc-1', 'org-a', 'acc-1', 'org-a'), differ=False, crosses=False),
          expectFs={HOPS + '/' + H1: {'contentJson': hrec('a', SID, 'b', SID, 'acc-1', 'org-a', 'acc-1', 'org-a')}})
move_case('b8-move-to-default', 'a hop to the default account: the record names default, the copy lands in ~/.claude',
          {**SRC, **gcfg('default', 'acc-d', 'org-d')}, move_ok(hrec('a', SID, 'default', SID, 'acc-a', 'org-a', 'acc-d', 'org-d')), to='default',
          expectFs={HOMEP + '/.claude/projects/%s/%s.jsonl' % (PSLUG, SID): {'content': trn()},
                    HOPS + '/' + H1: {'contentJson': hrec('a', SID, 'default', SID, 'acc-a', 'org-a', 'acc-d', 'org-d')}})
move_case('b8-move-from-default', 'a hop from the default account: the record names default', {**tfile('default', trn()), **TGT},
          move_ok(hrec('default', SID, 'b', SID, 'acc-a', 'org-a', 'acc-b', 'org-b')), ref='default:' + SID,
          expectFs={HOPS + '/' + H1: {'contentJson': hrec('default', SID, 'b', SID, 'acc-a', 'org-a', 'acc-b', 'org-b')}, tpath('b'): {'content': trn()}})
move_case('b8-move-from-default-in-slot-group', 'a hop from default while the slot holds work: the record names the group representative work', {**SLOT_SRC, **TGT},
          move_ok(hrec('work', SID, 'b', SID, 'acc-a', 'org-a', 'acc-b', 'org-b')), ref='default:' + SID,
          expectFs={HOPS + '/' + H1: {'contentJson': hrec('work', SID, 'b', SID, 'acc-a', 'org-a', 'acc-b', 'org-b')}, tpath('b'): {'content': trn()}})
move_case('b8-move-record-uses-group-representatives', 'account names in the record are the representatives of their alias groups',
          {HOMEP + '/.claude-zed': DIRE(), HOMEP + '/.claude-abc': LNK(HOMEP + '/.claude-zed'), HOMEP + '/.claude-zed/projects/%s/%s.jsonl' % (PSLUG, SID): F(trn(), mtime='2026-10-01T10:00:00Z'),
           cfgdir('q'): DIRE(), HOMEP + '/.claude-r': LNK(cfgdir('q')), HOMEP + '/.claude-q/.claude.json': F(jd({'oauthAccount': {'accountUuid': 'acc-q', 'organizationUuid': 'org-q'}}))},
          move_ok(hrec('abc', SID, 'q', SID, 'acc-a', 'org-a', 'acc-q', 'org-q')), ref='zed:' + SID, to='r',
          expectFs={HOPS + '/' + H1: {'contentJson': hrec('abc', SID, 'q', SID, 'acc-a', 'org-a', 'acc-q', 'org-q')}, HOMEP + '/.claude-q/projects/%s/%s.jsonl' % (PSLUG, SID): {'content': trn()}})
move_case('b8-move-two-slugs-copied', 'every transcript of the session in the source is copied; the newest decides owner and cwd',
          {**tfile('a', trn(), slug='-aaa', mtime='2026-10-01T10:00:00Z'), **tfile('a', trn(), slug='-bbb', mtime='2026-10-02T10:00:00Z'), **TGT},
          move_ok(HOP_AB, copied=['projects/-aaa/sess-1.jsonl', 'projects/-bbb/sess-1.jsonl'], cwd=None),
          expectFs={HOPS + '/' + H1: {'contentJson': HOP_AB}})
move_case('b8-move-hops-dir-is-a-file', 'a regular file where the hops directory should be: IO_ERROR after the copy', {**SRC, **TGT, HOPS: F('x')}, err('IO_ERROR'),
          expectFs={tpath('b'): {'content': trn()}, HOPS: {'type': 'file', 'content': 'x'}})
move_case('b8-move-darwin-state-path', 'on macOS the state directory is under Library/Application Support (XDG ignored)',
          {'/Users/p/.claude-a/projects/-Users-p-proj/sess-1.jsonl': F(trn(cwd='/Users/p/proj'), mtime='2026-10-01T10:00:00Z'),
           '/Users/p/.claude-b/.claude.json': F(jd({'oauthAccount': {'accountUuid': 'acc-b', 'organizationUuid': 'org-b'}}))},
          move_ok(HOP_AB, copied=['projects/-Users-p-proj/sess-1.jsonl'], cwd='/Users/p/proj'), plat='darwin', home='/Users/p', env={'XDG_STATE_HOME': '/xdg/st'},
          expectFs={'/Users/p/Library': {'type': 'dir', 'mode': '0700'}, '/Users/p/Library/Application Support': {'type': 'dir', 'mode': '0700'},
                    '/Users/p/Library/Application Support/' + NAME + '/hops/' + H1: {'type': 'file', 'contentJson': HOP_AB}})
WS = 'C:\\Users\\p\\AppData\\Local\\' + NAME
move_case('b8-move-win32-state-path', 'on Windows the state directory is under %LOCALAPPDATA%, created with its missing parents',
          {'C:\\Users\\p\\.claude-a\\projects\\C--src-r\\sess-1.jsonl': F(trn(cwd='C:\\src\\r'), mtime='2026-10-01T10:00:00Z'),
           'C:\\Users\\p\\.claude-b\\.claude.json': F(jd({'oauthAccount': {'accountUuid': 'acc-b', 'organizationUuid': 'org-b'}}))},
          move_ok(HOP_AB, copied=['projects/C--src-r/sess-1.jsonl'], cwd='C:\\src\\r'), plat='win32',
          expectFs={'C:\\Users\\p\\AppData': {'type': 'dir', 'mode': '0700'}, 'C:\\Users\\p\\AppData\\Local': {'type': 'dir', 'mode': '0700'},
                    WS + '\\hops': {'type': 'dir', 'mode': '0700'}, WS + '\\hops\\' + H1: {'type': 'file', 'contentJson': HOP_AB}})
move_case('b8-move-win32-localappdata', 'win32 with an absolute %LOCALAPPDATA%',
          {'C:\\Users\\p\\.claude-a\\projects\\C--src-r\\sess-1.jsonl': F(trn(cwd='C:\\src\\r'), mtime='2026-10-01T10:00:00Z'), 'D:\\la': DIRE(),
           'C:\\Users\\p\\.claude-b\\.claude.json': F(jd({'oauthAccount': {'accountUuid': 'acc-b', 'organizationUuid': 'org-b'}}))},
          move_ok(HOP_AB, copied=['projects/C--src-r/sess-1.jsonl'], cwd='C:\\src\\r'), plat='win32', env={'LOCALAPPDATA': 'D:\\la'},
          expectFs={'D:\\la\\' + NAME + '\\hops\\' + H1: {'type': 'file', 'contentJson': HOP_AB}})
move_case('b8-move-at-is-now-utc', 'the record and the file name use the case time in UTC, whole seconds', {**SRC, **TGT}, move_ok({**HOP_AB, 'at': '2027-01-02T03:04:05Z'}),
          now='2027-01-02T03:04:05Z', expectFs={HOPS + '/20270102T030405Z-1.json': {'type': 'file', 'contentJson': {**HOP_AB, 'at': '2027-01-02T03:04:05Z'}}})


# ---- hopsOf
def ho_case(id, desc, files, hops, ref='a:' + SID, **kw):
    mk(id, desc, 'B8', op('hops_of', ref=ref), hops if 'error' in hops else ok({'hops': hops}), fs=files, **kw)


def withfile(rec, name):
    return {**rec, 'file': name}


R1 = hrec('a', SID, 'b', SID, at='2026-10-01T10:00:00Z')
R2 = hrec('c', 'other', 'a', SID, at='2026-10-02T10:00:00Z')
R3 = hrec('x', 'other', 'y', 'other')
N1, N2, N3 = '20261001T100000Z-1.json', '20261002T100000Z-1.json', '20261003T100000Z-1.json'
ho_case('b8-hops-of-from-and-to-sorted-by-name', 'records whose from or to is the ref, sorted by file name with the file added; others are left out',
        {**hfile(R2, N2), **hfile(R3, N3), **hfile(R1, N1)}, [withfile(R1, N1), withfile(R2, N2)])
ho_case('b8-hops-of-from-side-only', 'a record that starts at the ref', hfile(R1, N1), [withfile(R1, N1)])
ho_case('b8-hops-of-to-side-only', 'a record that ends at the ref', hfile(R2, N2), [withfile(R2, N2)])
ho_case('b8-hops-of-account-must-match', 'the same session id under another account is not the ref', hfile(hrec('b', SID, 'c', SID), N1), [])
ho_case('b8-hops-of-session-id-must-match', 'the same account with another session id is not the ref', hfile(hrec('a', 'other', 'b', 'other'), N1), [])
ho_case('b8-hops-of-account-and-id-from-different-ends', 'account from one end and id from the other do not make a match',
        hfile(hrec('a', 'other', 'b', SID), N1), [])
ho_case('b8-hops-of-missing-dir', 'no hops directory: an empty list', {}, [])
ho_case('b8-hops-of-empty-dir', 'an empty hops directory: an empty list', {HOPS: DIRE()}, [])
ho_case('b8-hops-of-hops-is-a-file', 'hops that is not a directory: an empty list', {HOPS: F('x')}, [])
ho_case('b8-hops-of-ref-account-need-not-exist', 'no account gate: records of accounts that are gone are still found', hfile(hrec('gone', SID, 'b', SID), N1),
        [withfile(hrec('gone', SID, 'b', SID), N1)], ref='gone:' + SID)
ho_case('b8-hops-of-extra-keys-kept', 'unknown keys of a record are returned as they are', hfile({**R1, 'note': {'k': [1, 2]}, 'tool': 'x'}, N1),
        [withfile({**R1, 'note': {'k': [1, 2]}, 'tool': 'x'}, N1)])
ho_case('b8-hops-of-via-and-at-not-required', 'only version, from and to are checked', hfile({'version': 1, 'from': R1['from'], 'to': R1['to']}, N1),
        [withfile({'version': 1, 'from': R1['from'], 'to': R1['to']}, N1)])
ho_case('b8-hops-of-sort-is-by-file-name', 'file names decide, not content: -10 sorts before -2 bytewise',
        {**hfile(R1, '20261001T100000Z-2.json'), **hfile(R2, '20261001T100000Z-10.json'), **hfile(R1, '20261001T095959Z-7.json')},
        [withfile(R1, '20261001T095959Z-7.json'), withfile(R2, '20261001T100000Z-10.json'), withfile(R1, '20261001T100000Z-2.json')])
ho_case('b8-hops-of-skips-not-json', 'a file that is not JSON (half written) is skipped', {**hfile('{"version":1,"fr', N1), **hfile(R2, N2)}, [withfile(R2, N2)])
ho_case('b8-hops-of-skips-empty-file', 'an empty file is skipped', {**hfile('', N1), **hfile(R2, N2)}, [withfile(R2, N2)])
ho_case('b8-hops-of-skips-bom', 'a byte order mark makes it not strict JSON: skipped', {**hfile('\ufeff' + jd(R1), N1), **hfile(R2, N2)}, [withfile(R2, N2)])
ho_case('b8-hops-of-skips-invalid-utf8', 'invalid UTF-8 is skipped', {HOPS + '/' + N1: FB(jd(R1).encode() + b'\xff'), **hfile(R2, N2)}, [withfile(R2, N2)])
ho_case('b8-hops-of-skips-non-object', 'a JSON array is skipped', {**hfile('[1]', N1), **hfile(jd([R1]), N3), **hfile(R2, N2)}, [withfile(R2, N2)])
for nm, bad in [('2', 2), ('0', 0), ('string-1', '1'), ('true', True), ('null', None), ('array', [1])]:
    ho_case('b8-hops-of-skips-version-' + nm, 'version %r is another version: skipped' % (bad,), {**hfile({**R1, 'version': bad}, N1), **hfile(R2, N2)}, [withfile(R2, N2)])
ho_case('b8-hops-of-skips-missing-version', 'no version: skipped', {**hfile({k: v for k, v in R1.items() if k != 'version'}, N1), **hfile(R2, N2)}, [withfile(R2, N2)])
for nm, rec in [
    ('no-from', {k: v for k, v in R1.items() if k != 'from'}),
    ('no-to', {k: v for k, v in R1.items() if k != 'to'}),
    ('from-not-object', {**R1, 'from': 'a:sess-1'}),
    ('to-null', {**R1, 'to': None}),
    ('from-no-account', {**R1, 'from': {'sessionId': SID}}),
    ('from-no-session-id', {**R1, 'from': {'account': 'a'}}),
    ('to-no-account', {**R1, 'to': {'sessionId': SID}}),
    ('to-no-session-id', {**R1, 'to': {'account': 'b'}}),
    ('account-not-a-string', {**R1, 'from': {'account': 5, 'sessionId': SID}}),
    ('session-id-not-a-string', {**R1, 'to': {'account': 'b', 'sessionId': None}}),
]:
    ho_case('b8-hops-of-skips-' + nm, 'a record with ' + nm.replace('-', ' ') + ' is skipped', {**hfile(rec, N1), **hfile(R2, N2)}, [withfile(R2, N2)])
ho_case('b8-hops-of-skips-wrong-names', 'only <YYYYMMDDTHHMMSSZ>-<n>.json names count',
        {**hfile(R1, 'x.json'), **hfile(R1, '20261001T100000Z-0.json'), **hfile(R1, '20261001T100000Z-01.json'), **hfile(R1, '20261001T100000Z.json'),
         **hfile(R1, '20261001T100000Z-1.json.tmp'), **hfile(R1, '20261001T100000z-1.json'), **hfile(R1, '2026-10-01T10:00:00Z-1.json'), **hfile(R1, '2026100T100000Z-1.json'),
         **hfile(R1, '20261001T100000Z-1.JSON'), **hfile(R1, '20261001T10000Z-1.json'), **hfile(R1, '20261001T100000Z-1.json.bak'), **hfile(R1, ' 20261001T100000Z-1.json'),
         **hfile(R1, '\u0662\u0660\u0662\u0666\u0661\u0660\u0660\u0661T100000Z-1.json'), **hfile(R2, N2)}, [withfile(R2, N2)])
ho_case('b8-hops-of-name-with-large-n', 'a large n is a valid name', hfile(R1, '20261001T100000Z-123456.json'), [withfile(R1, '20261001T100000Z-123456.json')])
ho_case('b8-hops-of-name-date-not-validated', 'the timestamp is only matched by shape', hfile(R1, '99999999T999999Z-1.json'), [withfile(R1, '99999999T999999Z-1.json')])
ho_case('b8-hops-of-subdirectories-not-read', 'a nested directory is not scanned', {HOPS + '/sub/' + N1: F(jd(R1)), **hfile(R2, N2)}, [withfile(R2, N2)])
ho_case('b8-hops-of-xdg-state-home', 'XDG_STATE_HOME is honoured', {'/xdg/st/' + NAME + '/hops/' + N1: F(jd(R1)), **hfile(R2, N2)}, [withfile(R1, N1)], env={'XDG_STATE_HOME': '/xdg/st'})
ho_case('b8-hops-of-darwin-path', 'macOS reads Library/Application Support', {'/Users/p/Library/Application Support/' + NAME + '/hops/' + N1: F(jd(R1))},
        [withfile(R1, N1)], plat='darwin', home='/Users/p')
ho_case('b8-hops-of-win32-path', 'Windows reads under LOCALAPPDATA', {'C:\\Users\\p\\AppData\\Local\\' + NAME + '\\hops\\' + N1: F(jd(R1))}, [withfile(R1, N1)], plat='win32')
ho_case('b8-hops-of-win32-localappdata-env', 'Windows with an absolute LOCALAPPDATA', {'D:\\la\\' + NAME + '\\hops\\' + N1: F(jd(R1))}, [withfile(R1, N1)], plat='win32',
        env={'LOCALAPPDATA': 'D:\\la'})
ho_case('b8-hops-of-invalid-ref', 'an invalid ref is INVALID_SESSION_REF', {}, err('INVALID_SESSION_REF', None), ref='nope')
ho_case('b8-hops-of-default-ref', 'default is a valid ref account and matches records that name it', hfile(hrec('default', SID, 'b', SID), N1), [withfile(hrec('default', SID, 'b', SID), N1)], ref='default:' + SID)
ho_case('b8-hops-of-unreadable-dir-io-error', 'a hops directory that cannot be listed is IO_ERROR', {HOPS: DIRE(unreadable=True)}, err('IO_ERROR'))
ho_case('b8-hops-of-unreadable-file-io-error', 'a hop file that cannot be read is IO_ERROR', {HOPS + '/' + N1: F(jd(R1), unreadable=True)}, err('IO_ERROR'))


# ---- ancestors
def anc(id, desc, files, entries, ref='a:s3', **kw):
    mk(id, desc, 'B8', op('ancestors', ref=ref), entries if 'error' in entries else ok({'entries': entries}), fs=files, **kw)


def ae(account, sid, via=None, found=True):
    return {'account': account, 'sessionId': sid, 'via': via, 'found': found}


def T(account, sid, *lines, mtime='2026-10-01T10:00:00Z', slug=PSLUG, term=True):
    return tfile(account, F(jl(*lines, term=term) if lines else '', mtime=mtime), slug=slug, id_=sid)


anc('b8-ancestors-no-parent', 'a session with no hop and no derived-from: itself only', T('a', 's3', {'type': 'user'}), [ae('a', 's3')])
anc('b8-ancestors-ref-not-found', 'no transcript and no hop: the ref itself with found false', {cfgdir('a'): DIRE()}, [ae('a', 's3', None, False)])
anc('b8-ancestors-no-accounts', 'no such account at all: the ref itself, not found', {}, [ae('a', 's3', None, False)])
anc('b8-ancestors-derived-chain-in-account', 'derived-from within one account: oldest first, via carried from the derived-from entry',
    {**T('a', 's3', derived('s2', via='compact')), **T('a', 's2', derived('s1', via='clear')), **T('a', 's1', {'type': 'user'})},
    [ae('a', 's1'), ae('a', 's2', 'clear'), ae('a', 's3', 'compact')])
anc('b8-ancestors-via-values-carried', 'every via value Claude Code writes is carried as it is',
    {**T('a', 's5', derived('s4', via='fork')), **T('a', 's4', derived('s3', via='branch')), **T('a', 's3', derived('s2', via='subprocess')),
     **T('a', 's2', derived('s1', via='resume')), **T('a', 's1')}, [ae('a', 's1'), ae('a', 's2', 'resume'), ae('a', 's3', 'subprocess'), ae('a', 's4', 'branch'), ae('a', 's5', 'fork')], ref='a:s5')
anc('b8-ancestors-derived-via-missing-is-null', 'an entry without a string via gives null', {**T('a', 's3', derived('s2')), **T('a', 's2')}, [ae('a', 's2'), ae('a', 's3')])
anc('b8-ancestors-derived-via-not-a-string-is-null', 'a via that is not a string gives null',
    {**T('a', 's3', {'type': 'derived-from', 'v': 1, 'sessions': [{'type': 'claude_code_session', 'id': 's2', 'via': 7}]}), **T('a', 's2')}, [ae('a', 's2'), ae('a', 's3')])
anc('b8-ancestors-hop-across-accounts', 'a hop record links the same id in two accounts: via switch',
    {**T('a', 's3', {'type': 'user'}), **T('b', 's3', {'type': 'user'}), **hfile(hrec('a', 's3', 'b', 's3'), N1)}, [ae('a', 's3'), ae('b', 's3', 'switch')], ref='b:s3')
anc('b8-ancestors-hop-then-derived-in-source', 'after a hop the walk continues in the source account through derived-from',
    {**T('a', 's3', derived('s2', via='compact')), **T('a', 's2'), **T('b', 's3'), **hfile(hrec('a', 's3', 'b', 's3'), N1)},
    [ae('a', 's2'), ae('a', 's3', 'compact'), ae('b', 's3', 'switch')], ref='b:s3')
anc('b8-ancestors-derived-then-hop', 'a derived session in b whose parent was hopped in from a',
    {**T('b', 's3', derived('s2', via='compact')), **T('b', 's2'), **T('a', 's2'), **hfile(hrec('a', 's2', 'b', 's2'), N1)},
    [ae('a', 's2'), ae('b', 's2', 'switch'), ae('b', 's3', 'compact')], ref='b:s3')
anc('b8-ancestors-hop-beats-derived', 'a hop takes precedence over derived-from',
    {**T('b', 's3', derived('s-derived', via='compact')), **T('b', 's-derived'), **T('a', 's3'), **hfile(hrec('a', 's3', 'b', 's3'), N1)},
    [ae('a', 's3'), ae('b', 's3', 'switch')], ref='b:s3')
anc('b8-ancestors-hop-via-always-switch', 'the via of a hop step is switch whatever the record says',
    {**T('a', 's3'), **T('b', 's3'), **hfile(hrec('a', 's3', 'b', 's3', via='teleport'), N1)}, [ae('a', 's3'), ae('b', 's3', 'switch')], ref='b:s3')
anc('b8-ancestors-last-hop-by-name-wins', 'with two hops ending at the session the last by file name is the parent',
    {**T('a', 's3'), **T('b', 's3'), **T('c', 's3'), **hfile(hrec('a', 's3', 'c', 's3'), N1), **hfile(hrec('b', 's3', 'c', 's3'), N2)},
    [ae('b', 's3'), ae('c', 's3', 'switch')], ref='c:s3')
anc('b8-ancestors-last-hop-name-is-bytewise', '-2 is after -10 by file name bytewise, so -2 wins',
    {**T('a', 's3'), **T('b', 's3'), **T('c', 's3'), **hfile(hrec('b', 's3', 'c', 's3'), '20261001T100000Z-2.json'), **hfile(hrec('a', 's3', 'c', 's3'), '20261001T100000Z-10.json')},
    [ae('b', 's3'), ae('c', 's3', 'switch')], ref='c:s3')
anc('b8-ancestors-hop-ignored-when-malformed', 'a malformed hop record does not count', {**T('a', 's3'), **T('b', 's3'), **hfile({**hrec('a', 's3', 'b', 's3'), 'version': 2}, N1)},
    [ae('b', 's3', None)], ref='b:s3')
anc('b8-ancestors-hop-from-other-session-id', 'a hop may change the session id: the walk follows from.sessionId',
    {**T('a', 's2'), **T('b', 's3'), **hfile(hrec('a', 's2', 'b', 's3'), N1)}, [ae('a', 's2'), ae('b', 's3', 'switch')], ref='b:s3')
anc('b8-ancestors-gap-derived-parent-missing', 'a derived-from parent without a transcript becomes the first entry with found false',
    {**T('a', 's3', derived('s2', via='compact'))}, [ae('a', 's2', None, False), ae('a', 's3', 'compact')])
anc('b8-ancestors-gap-stops-the-walk', 'a missing parent ends the walk even if older ancestors are known',
    {**T('a', 's4', derived('s3', via='resume')), **T('a', 's1')}, [ae('a', 's3', None, False), ae('a', 's4', 'resume')], ref='a:s4')
anc('b8-ancestors-gap-hop-parent-missing', 'a hop whose source transcript is gone: found false', {**T('b', 's3'), **hfile(hrec('a', 's3', 'b', 's3'), N1), cfgdir('a'): DIRE()},
    [ae('a', 's3', None, False), ae('b', 's3', 'switch')], ref='b:s3')
anc('b8-ancestors-gap-hop-account-gone', 'a hop from an account that no longer exists: found false', {**T('b', 's3'), **hfile(hrec('gone', 's3', 'b', 's3'), N1)},
    [ae('gone', 's3', None, False), ae('b', 's3', 'switch')], ref='b:s3')
anc('b8-ancestors-parent-looked-up-in-same-account-only', 'a derived parent that exists only in another account is not found',
    {**T('a', 's3', derived('s2')), **T('b', 's2')}, [ae('a', 's2', None, False), ae('a', 's3')])
anc('b8-ancestors-cycle-derived', 'a derived-from cycle stops at the visited session',
    {**T('a', 's1', derived('s2', via='resume')), **T('a', 's2', derived('s1', via='fork'))}, [ae('a', 's2'), ae('a', 's1', 'resume')], ref='a:s1')
anc('b8-ancestors-cycle-hops', 'a to b then b to a, asked from b: a:x is reached through the first hop and the later hop back into it is not before it, so the walk stops',
    {**T('a', 'x'), **T('b', 'x'), **hfile(hrec('a', 'x', 'b', 'x'), N1), **hfile(hrec('b', 'x', 'a', 'x'), N2)}, [ae('a', 'x'), ae('b', 'x', 'switch')], ref='b:x')
anc('b8-ancestors-self-hop', 'a hop from a session to itself is walked once: the second visit has the hop as its bound and finds no earlier hop', {**T('b', 'x'), **hfile(hrec('b', 'x', 'b', 'x'), N1)}, [ae('b', 'x'), ae('b', 'x', 'switch')], ref='b:x')
N4, N5 = '20261004T100000Z-1.json', '20261005T100000Z-1.json'
RT = {**hfile(hrec('a', 'x', 'b', 'x'), N1), **hfile(hrec('b', 'x', 'a', 'x'), N2)}
RT_A = {**T('a', 'x', derived('p1', via='compact')), **T('a', 'p1', derived('p0', via='resume')), **T('a', 'p0'), **T('b', 'x')}
anc('b8-ancestors-round-trip-from-origin', 'a to b then back to a, asked from a:x: back through both hops, then into the derived parents of a:x',
    {**RT_A, **RT}, [ae('a', 'p0'), ae('a', 'p1', 'resume'), ae('a', 'x', 'compact'), ae('b', 'x', 'switch'), ae('a', 'x', 'switch')], ref='a:x')
anc('b8-ancestors-round-trip-from-target', 'a to b then back to a, asked from b:x: the later hop back is ignored, the walk reaches a:x through the first hop and goes into its lineage',
    {**RT_A, **RT}, [ae('a', 'p0'), ae('a', 'p1', 'resume'), ae('a', 'x', 'compact'), ae('b', 'x', 'switch')], ref='b:x')
anc('b8-ancestors-round-trip-without-derived-parent', 'a round trip where a has no derived-from parent: the walk ends at the first a:x',
    {**T('a', 'x'), **T('b', 'x'), **RT}, [ae('a', 'x'), ae('b', 'x', 'switch'), ae('a', 'x', 'switch')], ref='a:x')
TRIP = {**RT, **hfile(hrec('a', 'x', 'b', 'x'), N3)}
anc('b8-ancestors-triple-round-trip-from-target', 'a to b, b to a, a to b again, asked from b:x: all three hops are walked, newest first',
    {**T('a', 'x'), **T('b', 'x'), **TRIP}, [ae('a', 'x'), ae('b', 'x', 'switch'), ae('a', 'x', 'switch'), ae('b', 'x', 'switch')], ref='b:x')
anc('b8-ancestors-triple-round-trip-from-origin-with-lineage', 'the same three hops asked from a:x: two hops are walked and the first a:x continues into its derived parent',
    {**T('a', 'x', derived('p1', via='compact')), **T('a', 'p1'), **T('b', 'x'), **TRIP},
    [ae('a', 'p1'), ae('a', 'x', 'compact'), ae('b', 'x', 'switch'), ae('a', 'x', 'switch')], ref='a:x')
anc('b8-ancestors-four-hops-round-trips', 'a to b, b to a, a to b, b to a, asked from a:x: every hop is walked once, in reverse file name order',
    {**T('a', 'x'), **T('b', 'x'), **TRIP, **hfile(hrec('b', 'x', 'a', 'x'), N4)},
    [ae('a', 'x'), ae('b', 'x', 'switch'), ae('a', 'x', 'switch'), ae('b', 'x', 'switch'), ae('a', 'x', 'switch')], ref='a:x')
anc('b8-ancestors-round-trip-bound-uses-file-name-bytewise', 'the bound compares file names bytewise: -2 sorts after -10, so the hop through -2 is not before the one through -10',
    {**T('a', 'x'), **T('b', 'x'), **hfile(hrec('b', 'x', 'a', 'x'), '20261001T100000Z-10.json'), **hfile(hrec('a', 'x', 'b', 'x'), '20261001T100000Z-2.json')},
    [ae('b', 'x'), ae('a', 'x', 'switch')], ref='a:x')
anc('b8-ancestors-derived-step-has-no-bound', 'a session reached through derived-from has no bound: the walk then continues through the last hop into it',
    {**T('b', 'y', derived('x', via='compact')), **T('b', 'x'), **T('a', 'x'), **hfile(hrec('a', 'x', 'b', 'x'), N1), **hfile(hrec('b', 'x', 'a', 'x'), N2)},
    [ae('a', 'x'), ae('b', 'x', 'switch'), ae('b', 'y', 'compact')], ref='b:y')
anc('b8-ancestors-derived-only-self', 'a derived-from whose entries are only the session itself has no parent',
    T('a', 's3', derived('s3', via='resume')), [ae('a', 's3')])
anc('b8-ancestors-derived-empty-list', 'an empty sessions list has no parent', T('a', 's3', {'type': 'derived-from', 'v': 1, 'sessions': []}), [ae('a', 's3')])
anc('b8-ancestors-derived-sessions-not-a-list', 'sessions that is not a list has no parent', T('a', 's3', {'type': 'derived-from', 'v': 1, 'sessions': 's2'}), [ae('a', 's3')])
anc('b8-ancestors-derived-self-then-other', 'the first entry with another session id is the parent',
    {**T('a', 's3', derived('s3', ('s2', 'compact'), ('s1', 'clear'))), **T('a', 's2'), **T('a', 's1')}, [ae('a', 's2'), ae('a', 's3', 'compact')])
anc('b8-ancestors-derived-skips-malformed-entries', 'entries that are not objects, have no string id or an invalid id are not parents',
    {**T('a', 's3', {'type': 'derived-from', 'sessions': ['s2', 5, None, {'id': 7}, {'via': 'x'}, {'id': '../x'}, {'id': ''}, {'id': 's2', 'via': 'resume'}]}), **T('a', 's2')},
    [ae('a', 's2'), ae('a', 's3', 'resume')])
anc('b8-ancestors-first-derived-line-only', 'only the first derived-from line counts, even when it names no parent',
    {**T('a', 's3', derived('s3'), derived('s2', via='compact')), **T('a', 's2')}, [ae('a', 's3')])
anc('b8-ancestors-first-derived-line-wins', 'a later derived-from line is ignored when the first names a parent',
    {**T('a', 's3', derived('s2', via='clear'), derived('s1', via='compact')), **T('a', 's2'), **T('a', 's1')}, [ae('a', 's2'), ae('a', 's3', 'clear')])
anc('b8-ancestors-derived-type-must-match', 'only type derived-from lines count', {**T('a', 's3', {**derived('s2'), 'type': 'derived_from'}, {**derived('s1'), 'type': 'Derived-From'}), **T('a', 's2')},
    [ae('a', 's3')])
anc('b8-ancestors-derived-on-any-line', 'the derived-from line need not be the first line',
    {**T('a', 's3', {'type': 'user', 'cwd': PCWD}, {'type': 'assistant'}, derived('s2', via='clear')), **T('a', 's2')}, [ae('a', 's2'), ae('a', 's3', 'clear')])
anc('b8-ancestors-derived-torn-last-line-ignored', 'a last line without a newline is never read', {**tfile('a', jl({'type': 'user'}) + jd(derived('s2')), id_='s3'), **T('a', 's2')}, [ae('a', 's3')])
anc('b8-ancestors-derived-bad-lines-skipped', 'a bad line before the derived-from line does not stop the scan',
    {**tfile('a', 'not json\n[1]\n' + jl(derived('s2', via='resume')), id_='s3'), **T('a', 's2')}, [ae('a', 's2'), ae('a', 's3', 'resume')])
LONGD = jd({**derived('s2', via='resume'), 'pad': 'x' * 65536})
anc('b8-ancestors-derived-long-line-skipped', 'a derived-from line over 65536 bytes is skipped by the scan rules',
    {**tfile('a', LONGD + '\n', id_='s3'), **T('a', 's2')}, [ae('a', 's3')])
anc('b8-ancestors-derived-newest-transcript-only', 'with two transcripts of the id in the account, the newest one is read',
    {**T('a', 's3', derived('s-old', via='resume'), slug='-old', mtime='2026-10-01T10:00:00Z'), **T('a', 's3', derived('s2', via='compact'), mtime='2026-10-02T10:00:00Z'),
     **T('a', 's2'), **T('a', 's-old')}, [ae('a', 's2'), ae('a', 's3', 'compact')])
anc('b8-ancestors-derived-in-newest-transcript-even-without-line', 'the newest transcript has no derived-from line: no parent, an older one is not consulted',
    {**T('a', 's3', derived('s2', via='resume'), slug='-old', mtime='2026-10-01T10:00:00Z'), **T('a', 's3', {'type': 'user'}, mtime='2026-10-02T10:00:00Z'), **T('a', 's2')},
    [ae('a', 's3')])
anc('b8-ancestors-empty-transcript', 'an empty transcript is found and has no parent', T('a', 's3'), [ae('a', 's3')])
anc('b8-ancestors-found-only-first', 'found is true for every entry whose transcript exists, false only for a first entry whose transcript is missing',
    {**T('a', 's3', derived('s2')), **T('a', 's2', derived('s1')), **T('a', 's1', derived('s0'))}, [ae('a', 's0', None, False), ae('a', 's1'), ae('a', 's2'), ae('a', 's3')])
anc('b8-ancestors-ref-without-transcript-but-hop', 'the ref has no transcript but a hop leads to it: the walk goes on, found is true for the non-first entry',
    {**T('a', 's3'), cfgdir('b'): DIRE(), **hfile(hrec('a', 's3', 'b', 's3'), N1)}, [ae('a', 's3'), ae('b', 's3', 'switch')], ref='b:s3')
anc('b8-ancestors-unreadable-transcript-io-error', 'a transcript that cannot be read is IO_ERROR', tfile('a', F('x\n', unreadable=True), id_='s3'), err('IO_ERROR'))
anc('b8-ancestors-invalid-ref', 'an invalid ref is INVALID_SESSION_REF', {}, err('INVALID_SESSION_REF', None), ref='a:')
anc('b8-ancestors-xdg-state-home', 'hop records are read from XDG_STATE_HOME', {**T('a', 's3'), **T('b', 's3'), '/xdg/st/' + NAME + '/hops/' + N1: F(jd(hrec('a', 's3', 'b', 's3')))},
    [ae('a', 's3'), ae('b', 's3', 'switch')], ref='b:s3', env={'XDG_STATE_HOME': '/xdg/st'})
anc('b8-ancestors-hop-via-alias-name-not-matched', 'a hop names the representative; asking with the alias name finds nothing',
    {HOMEP + '/.claude-zed': DIRE(), HOMEP + '/.claude-abc': LNK(HOMEP + '/.claude-zed'), HOMEP + '/.claude-zed/projects/%s/s3.jsonl' % PSLUG: F('x\n'),
     **hfile(hrec('q', 's3', 'abc', 's3'), N1)}, [ae('zed', 's3', None, False)], ref='zed:s3')
# a long chain: the walk stops after 1000 steps
CHAIN = {}
for i in range(0, 1002):
    CHAIN.update(T('a', 's%04d' % i, derived('s%04d' % (i - 1), via='resume')) if i else T('a', 's0000'))
anc('b8-ancestors-stops-after-1000-steps', 'a chain of 1002 sessions: 1000 parents are followed, so 1001 entries and the oldest two are not reached', CHAIN,
    [ae('a', 's%04d' % i, 'resume' if i > 1 else None) for i in range(1, 1002)], ref='a:s1001')


# ---- select_accounts (B1)
def sel(id, desc, files, expect, names=None, **kw):
    a = {} if names is None else {'names': names}
    if isinstance(expect, list):
        expect = ok({'accounts': [{'name': n, 'configDir': d, 'globalConfig': g, 'login': None} for n, d, g in expect]})
    mk(id, desc, 'B1', op('select_accounts', **a), expect, fs=files, **kw)


def ad(name):
    return (name, cfgdir(name), HOMEP + '/.claude.json' if name == 'default' else cfgdir(name) + '/.claude.json')


TWO = {cfgdir('work'): DIRE(), cfgdir('personal'): DIRE()}
sel('b1-select-accounts-all', 'without names every account is given, default first, then by name', TWO, [ad('default'), ad('personal'), ad('work')])
sel('b1-select-accounts-only-default', 'default is given when there is no other account', {}, [ad('default')])
sel('b1-select-accounts-slot-counts-once', 'while the slot holds work, default is not given beside it', managed(wl), [ad('work')])
sel('b1-select-accounts-linked-names-count-once', 'two names for one directory: the first name', {cfgdir('zed'): DIRE(), cfgdir('abc'): LNK(cfgdir('zed'))}, [ad('default'), ad('abc')])
sel('b1-select-accounts-all-skips-not-ok', 'without names dangling and unreadable accounts are left out',
    {**TWO, cfgdir('gone'): LNK('/mnt/gone'), cfgdir('un'): LNK('/data/un', unreadable=True), '/data/un': DIRE()}, [ad('default'), ad('personal'), ad('work')])
sel('b1-select-accounts-invalid-spec-file-does-not-matter', 'spec files are not read', {**TWO, cfgdir('work') + '/.claude-code-multi-account.json': F('{')}, [ad('default'), ad('personal'), ad('work')])
sel('b1-select-accounts-config-json', 'an existing .config.json is the global config (A1)', {**TWO, cfgdir('work') + '/.config.json': F('{}')},
    [(*ad('work')[:2], cfgdir('work') + '/.config.json')], names=['work'])
sel('b1-select-accounts-named-in-order', 'named accounts come in the order given, and default only when named', TWO, [ad('work'), ad('personal')], names=['work', 'personal'])
sel('b1-select-accounts-named-duplicate', 'a name given twice counts once', TWO, [ad('work'), ad('personal')], names=['work', 'personal', 'work'])
sel('b1-select-accounts-named-alias', 'default named while the slot holds work is work, once', managed(wl), [ad('work')], names=['default', 'work'])
sel('b1-select-accounts-named-none', 'an empty list of names gives no accounts', TWO, [], names=[])
sel('b1-select-accounts-named-missing', 'a named account that does not exist is an error, not skipped', TWO, err('ACCOUNT_NOT_FOUND', cfgdir('gone')), names=['work', 'gone'])
sel('b1-select-accounts-named-dangling', 'a named account that cannot be reached is an error', {**TWO, cfgdir('gone'): LNK('/mnt/gone')}, err('ACCOUNT_UNAVAILABLE', cfgdir('gone')), names=['gone'])
sel('b1-select-accounts-named-invalid', 'an invalid name is an error', TWO, err('INVALID_NAME', None), names=['work', 'Not Valid'])


# ---- limit_from_usage (B5)
def fuse(id, desc, windows, entries, stale=False, usage=0):
    u = {'fetchedAt': '2026-10-06T11:59:00.000Z', 'data': {}, 'windows': {k: {'utilization': p, 'resetsAt': r} for k, (p, r) in windows.items()}, 'stale': stale}
    mk(id, desc, 'B5', op('limit_from_usage', usage=u if usage == 0 else usage), ok({'entries': entries}), now='2026-10-06T12:00:00Z')


def lim(window, until, model=None):
    return {'window': window, 'model': model, 'until': until, 'reason': 'rate_limit'}


R1, R2 = '2026-10-06T14:00:00Z', '2026-10-09T14:00:00Z'
fuse('b5-usage-limits-in-order', 'windows at 100 give entries in a fixed order, model windows with their model',
     {'seven_day_sonnet': (100, R2), 'seven_day_opus': (101.5, R2), 'seven_day': (100, R2), 'five_hour': (100, R1)},
     [lim('five_hour', R1), lim('seven_day', R2), lim('seven_day', R2, 'opus'), lim('seven_day', R2, 'sonnet')])
fuse('b5-usage-limits-below-100', 'a window below 100 is not limited', {'five_hour': (99.9, R1), 'seven_day': (0, R2)}, [])
fuse('b5-usage-limits-stale', 'a stale cache gives nothing', {'five_hour': (100, R1)}, [], stale=True)
fuse('b5-usage-limits-null', 'no cached usage gives nothing', {}, [], usage=None)
fuse('b5-usage-limits-other-windows-ignored', 'windows that do not limit Claude Code are ignored', {'seven_day_oauth_apps': (100, R2), 'extra_usage': (100, R2), 'iguana': (100, R2)}, [])
fuse('b5-usage-limits-no-reset', 'a window without a reset time, or a use without a number, gives nothing', {'five_hour': (100, None), 'seven_day': (None, R2)}, [])
fuse('b5-usage-limits-reset-passed', 'a reset at or before now gives nothing', {'five_hour': (100, '2026-10-06T12:00:00Z'), 'seven_day': (100, '2026-10-06T11:00:00Z')}, [])
fuse('b5-usage-limits-reset-text-unreadable', 'a reset that is not an RFC 3339 instant gives nothing', {'five_hour': (100, 'tomorrow'), 'seven_day': (100, '2026-10-09')}, [])
fuse('b5-usage-limits-offset-and-fraction', 'the reset is given in UTC with the fraction dropped', {'five_hour': (100, '2026-10-06T16:00:00.987654+02:00')}, [lim('five_hour', R1)])
fuse('b5-usage-limits-fraction-after-now', 'the reset is compared with now before the fraction is dropped', {'five_hour': (100, '2026-10-06T12:00:00.500Z')}, [lim('five_hour', '2026-10-06T12:00:00Z')])


# ---- usage sources (B2). NOW is 2026-10-06T12:00:00Z.
UDIR = HOMEP + '/.local/state/claude-code-multi-account/usage'
UNOW = '2026-10-06T12:00:00Z'
UW1 = {'five_hour': {'utilization': 42, 'resetsAt': '2026-10-06T14:00:00Z'}, 'seven_day': {'utilization': 7.5, 'resetsAt': None}}


def urep(at='2026-10-06T11:50:00Z', source='usage-monitor', windows=UW1, **kw):
    return dict({'source': source, 'fetchedAt': at, 'windows': windows}, **kw)


ORG = 'org-1'


def login(uuid='acc-1', org=ORG):
    return {'accountUuid': uuid, 'organizationUuid': org}


def ufile(uuid='acc-1', org=ORG, **kw):
    return {UDIR + '/' + uuid + '.' + org + '.json': F(json.dumps(urep(**{'version': 2, **login(uuid, org), **kw})))}


def uconf(cache_ms=None, uuid='acc-1', org=ORG):
    d = {}
    if uuid is not None:
        d['oauthAccount'] = login(uuid, org)
    if cache_ms is not None:
        d['cachedUsageUtilization'] = {'fetchedAtMs': cache_ms, 'utilization': {'five_hour': {'utilization': 1, 'resets_at': None}}}
        if uuid is not None:
            d['cachedUsageUtilization']['accountUuid'] = uuid
    return {cfgdir('work') + '/.claude.json': F(json.dumps(d))}


def ures(at='2026-10-06T11:50:00.000Z', source='usage-monitor', windows=UW1, stale=False):
    return {'source': source, 'fetchedAt': at, 'data': None, 'windows': windows, 'stale': stale}


def usrc(id, desc, files, expect, source=None, now=UNOW, **kw):
    a = {'name': 'work'} if source is None else {'name': 'work', 'source': source}
    mk(id, desc, 'B2', op('usage', **a), ok(expect), fs={cfgdir('work'): DIRE(), **files}, now=now, **kw)


UMS = 1791288000000  # UNOW
MIN = 60000


def ucache(ms, uuid='acc-1'):
    d = json.loads(uconf(ms, uuid)[cfgdir('work') + '/.claude.json']['content'])['cachedUsageUtilization']
    at = datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
    return {'source': 'claude-code', 'fetchedAt': at, 'data': d, 'windows': {'five_hour': {'utilization': 1, 'resetsAt': None}}, 'stale': UMS - ms > 3600000}


usrc('b2-usage-published', 'a published report is used when Claude Code cached nothing', {**uconf(), **ufile()}, ures())
usrc('b2-usage-published-newer-than-cache', 'a published report newer than the cache is used', {**uconf(UMS - 20 * MIN), **ufile()}, ures())
usrc('b2-usage-published-same-time-as-cache', 'at the same time the published report is used', {**uconf(UMS - 10 * MIN), **ufile()}, ures())
usrc('b2-usage-cache-newer-than-published', 'a fresh cache newer than the report is used', {**uconf(UMS - 5 * MIN), **ufile()}, ucache(UMS - 5 * MIN))
usrc('b2-usage-published-stale-cache-fresh', 'a stale report loses to a fresh cache', {**uconf(UMS - 50 * MIN), **ufile(at='2026-10-06T12:00:01Z')}, ucache(UMS - 50 * MIN))
usrc('b2-usage-published-stale-no-cache', 'a stale report is returned marked stale', {**uconf(), **ufile(at='2026-10-06T10:59:59Z')}, ures('2026-10-06T10:59:59.000Z', stale=True))
usrc('b2-usage-published-both-stale', 'when both are stale the report is returned', {**uconf(UMS - 61 * MIN), **ufile(at='2026-10-06T10:00:00Z')}, ures('2026-10-06T10:00:00.000Z', stale=True))
usrc('b2-usage-published-offset-and-fraction', 'fetchedAt is given in UTC with three digits', {**uconf(), **ufile(at='2026-10-06T13:50:00.1239+02:00')}, ures('2026-10-06T11:50:00.123Z'))
usrc('b2-usage-published-other-login', 'a report for another login is not read', {**uconf(), **ufile('acc-2')}, None)
usrc('b2-usage-published-uuid-in-file-differs', 'a file that names another login is ignored', {**uconf(), **ufile(accountUuid='acc-2')}, None)
usrc('b2-usage-published-no-login', 'without a login there is no report to read', {**uconf(uuid=None), **ufile()}, None)
usrc('b2-usage-published-uuid-not-a-file-name', 'an accountUuid that could leave the directory is never used as a file name',
     {**uconf(uuid='../acc-1'), UDIR[:-6] + '/acc-1.org-1.json': list(ufile(accountUuid='../acc-1').values())[0]}, None)
usrc('b2-usage-published-version-1', 'a report in the older form is ignored', {**uconf(), **ufile(version=1), UDIR + '/acc-1.json': F(json.dumps(urep(version=1, accountUuid='acc-1')))}, None)
usrc('b2-usage-published-other-org', 'the same account in another organization is another login', {**uconf(), **ufile(org='org-2')}, None)
usrc('b2-usage-published-org-in-file-differs', 'a file that names another organization is ignored', {**uconf(), **ufile(organizationUuid='org-2')}, None)
usrc('b2-usage-published-no-org', 'an account without an organization is not a known login', {**uconf(org=None), **ufile()}, None)
usrc('b2-usage-published-not-json', 'a report that does not parse is ignored', {**uconf(UMS - 20 * MIN), UDIR + '/acc-1.org-1.json': F('{')}, ucache(UMS - 20 * MIN))
usrc('b2-usage-published-no-source', 'a report without a source is ignored', {**uconf(), **ufile(source='')}, None)
usrc('b2-usage-published-bad-time', 'a report without a valid time is ignored', {**uconf(), **ufile(at='yesterday')}, None)
usrc('b2-usage-published-odd-windows', 'values of the wrong type are null, windows that are not objects are left out',
     {**uconf(), **ufile(windows={'five_hour': {'utilization': '1', 'resetsAt': 5}, 'seven_day': 3})}, ures(windows={'five_hour': {'utilization': None, 'resetsAt': None}}))
usrc('b2-usage-published-default', 'an xdg state directory is used', {**uconf(), '/xdg/st/claude-code-multi-account/usage/acc-1.org-1.json': list(ufile().values())[0]}, ures(), env={'XDG_STATE_HOME': '/xdg/st'})
usrc('b2-usage-source-wins', 'the program\'s own source wins over a newer report and cache', {**uconf(UMS), **ufile(at=UNOW)},
     ures('2026-10-06T11:30:00.000Z', source='mine'), source={'acc-1.org-1': urep('2026-10-06T11:30:00Z', source='mine')})
usrc('b2-usage-source-does-not-know', 'a source that does not know falls through to the report', {**uconf(), **ufile()}, ures(), source={'acc-1.org-2': urep(source='mine')})
usrc('b2-usage-source-invalid-report', 'an answer without a valid time counts as not knowing', {**uconf(), **ufile()}, ures(), source={'acc-1.org-1': urep('soon', source='mine')})
usrc('b2-usage-source-stale-still-wins', 'the program\'s own answer is returned even when stale', {**uconf(UMS), **ufile()},
     ures('2026-10-06T09:00:00.000Z', source='mine', stale=True), source={'acc-1.org-1': urep('2026-10-06T09:00:00Z', source='mine')})
usrc('b2-usage-source-without-login', 'the source is asked even when nobody is logged in', {}, ures(source='mine'), source={'': urep(source='mine')})
mk('b2-usage-published-resolve', 'a resolution uses the login of its global config', 'B2', op('usage', resolve=True), ok(ures()),
   fs={**uconf(), **ufile()}, env={'CLAUDE_CONFIG_DIR': cfgdir('work')}, now=UNOW)


def pub(id, desc, report, expect='ok', uuid='acc-1', org=ORG, stored=None, fs=None, path=None, **kw):
    p = path or UDIR + '/' + uuid + '.' + org + '.json'
    good = expect == 'ok'
    mk(id, desc, 'B2', op('publish_usage', login=login(uuid, org), report=report), ok({'path': p}) if good else err('INVALID_ENTRY'), fs=fs or {},
       expectFs={p: {'type': 'file', 'mode': '0600', 'contentJson': stored}} if good else None, now=UNOW, **kw)


def ust(at='2026-10-06T11:50:00.000Z', windows=UW1, uuid='acc-1', limits=None):
    return {'version': 2, **login(uuid), 'source': 'usage-monitor', 'fetchedAt': at, 'windows': windows, 'limits': limits or []}


pub('b2-publish-usage-creates', 'the file and its directories are created', urep(), stored=ust())
pub('b2-publish-usage-replaces', 'an existing report is replaced whole, also one that is not understood', urep(windows={}), stored=ust(windows={}), fs=ufile(version=9))
pub('b2-publish-usage-time-normalised', 'fetchedAt is stored in UTC with three digits', urep('2026-10-06T13:50:00.5+02:00'), stored=ust('2026-10-06T11:50:00.500Z'))
pub('b2-publish-usage-xdg', 'an xdg state directory whose parent exists', urep(), stored=ust(), path='/xdg/st/claude-code-multi-account/usage/acc-1.org-1.json',
    fs={'/xdg/st': DIRE()}, env={'XDG_STATE_HOME': '/xdg/st'})
pub('b2-publish-usage-bad-uuid', 'an accountUuid that is not a plain name', urep(), 'bad', uuid='../x')
pub('b2-publish-usage-empty-uuid', 'an empty accountUuid', urep(), 'bad', uuid='')
pub('b2-publish-usage-no-source', 'an empty source', urep(source=''), 'bad')
pub('b2-publish-usage-bad-time', 'a time that is not RFC 3339', urep('2026-10-06'), 'bad')
pub('b2-publish-usage-negative', 'a negative utilization', urep(windows={'five_hour': {'utilization': -1, 'resetsAt': None}}), 'bad')
pub('b2-publish-usage-bad-reset', 'a reset that is not RFC 3339', urep(windows={'five_hour': {'utilization': 1, 'resetsAt': 'soon'}}), 'bad')
pub('b2-publish-usage-bad-org', 'an organizationUuid that is not a plain name', urep(), 'bad', org='a.b')
pub('b2-publish-usage-empty-org', 'an empty organizationUuid', urep(), 'bad', org='')


# ================= v0.4: logins (B1, B2, B5)
def lf(name, uuid='acc-1', org=ORG):
    return gcfg(name, uuid, org)


def lg(id, desc, files, expect, name='work', **kw):
    mk(id, desc, 'B2', op('login', name=name), expect if isinstance(expect, dict) and 'error' in expect else ok(expect), fs={cfgdir('work'): DIRE(), **files}, **kw)


lg('b2-login', 'both ids of oauthAccount', lf('work'), login())
lg('b2-login-default', 'default reads the file outside its directory', lf('default', 'acc-9'), login('acc-9'), name='default')
lg('b2-login-none', 'nobody is signed in', {}, None)
lg('b2-login-no-org', 'an account without an organization is not a known login', lf('work', 'acc-1', None), None)
lg('b2-login-no-account', 'an organization without an account is not a known login', lf('work', None), None)
lg('b2-login-bad-id', 'an id that could not be a file name', lf('work', 'acc-1', '../org'), None)
lg('b2-login-trailing-newline', 'the whole id must match', lf('work', 'acc-1\n'), None)
lg('b2-login-id-64-chars', 'the longest id', lf('work', 'a' * 64), login('a' * 64))
lg('b2-login-id-65-chars', 'an id that is too long', lf('work', 'a' * 65), None)
lg('b2-login-not-string', 'an id that is not a string', lf('work', 5), None)
lg('b2-login-missing-account', 'the account gate applies', {}, err('ACCOUNT_NOT_FOUND', cfgdir('gone')), name='gone')
mk('b2-login-resolve', 'the login of a resolution comes from its global config', 'B2', op('login', resolve=True), ok(login()),
   fs={**lf('work'), **lf('default', 'acc-9')}, env={'CLAUDE_CONFIG_DIR': cfgdir('work')})


def awl(id, desc, files, expect, who=None, **kw):
    mk(id, desc, 'B2', op('accounts_with_login', login=who or login()), ok({'accounts': expect}) if isinstance(expect, list) else expect, fs=files, **kw)


awl('b2-accounts-with-login', 'the alias of a login', {**lf('work'), **lf('personal', 'acc-2')}, ['work'])
awl('b2-accounts-with-login-several', 'directories with the same login, default first, then by name',
    {**lf('work'), **lf('abc'), **lf('default'), **lf('personal', 'acc-2')}, ['default', 'abc', 'work'])
awl('b2-accounts-with-login-other-org', 'the same account in another organization does not match', {**lf('work', org='org-2')}, [])
awl('b2-accounts-with-login-case', 'ids are compared exactly', {**lf('work', 'ACC-1')}, [])
awl('b2-accounts-with-login-alias-once', 'names of one directory count once, as the representative', {**lf('zed'), cfgdir('abc'): LNK(cfgdir('zed'))}, ['abc'])
awl('b2-accounts-with-login-not-logged-in', 'accounts without a login never match', {cfgdir('work'): DIRE()}, [])
awl('b2-accounts-with-login-bad', 'ids that are not usable', {**lf('work')}, err('INVALID_ENTRY', None), who=login('acc-1', ''))

mk('b1-select-accounts-login', 'each account carries its login, and two directories with one login are both listed', 'B1', op('select_accounts'),
   ok({'accounts': [{'name': n, 'configDir': cfgdir(n), 'globalConfig': gpath(n), 'login': l} for n, l in (('default', None), ('abc', login()), ('work', login()))]}),
   fs={**lf('work'), **lf('abc')})

LDIR = HOMEP + '/.local/state/claude-code-multi-account/limits'
LFILE = LDIR + '/acc-1.org-1.json'
OWN = cfgdir('work') + '/.claude-code-multi-account-state.json'
LE = {'window': 'five_hour', 'model': None, 'until': '2026-10-06T14:00:00Z', 'reason': 'rate_limit', 'updatedBy': 't'}
LS = {**LE, 'updatedAt': UNOW}


def ldoc(*limits, **kw):
    return {'version': 1, **login(), 'limits': list(limits), **kw}


def lmark(id, desc, files, expect=None, expectFs=None, name='work', **kw):
    mk(id, desc, 'B5', op('mark_limited', name=name, entry=LE), expect or ok({'limits': [LS]}), fs=files, expectFs=expectFs, now=UNOW, **kw)


def lavail(id, desc, files, expect, name='work', **kw):
    mk(id, desc, 'B5', op('available', name=name), ok({'available': expect}), fs=files, now=UNOW, **kw)


lmark('b5-login-mark-creates', 'the limit goes in the file of the login, and nothing in the account', lf('work'),
      expectFs={LFILE: {'type': 'file', 'mode': '0600', 'contentJson': ldoc(LS)}, LDIR: {'type': 'dir', 'mode': '0700'}, OWN: None, LFILE + '.lock': None})
lmark('b5-login-mark-merges', 'entries and keys of others are kept', {**lf('work'), LFILE: F(jd(ldoc({**LE, 'window': 'seven_day', 'mine': 1}, extra=2)))},
      ok({'limits': [{**LE, 'window': 'seven_day', 'mine': 1}, LS]}), {LFILE: {'contentJson': ldoc({**LE, 'window': 'seven_day', 'mine': 1}, LS, extra=2)}})
lmark('b5-login-mark-other-ids-refused', 'a file that names another login is never overwritten', {**lf('work'), LFILE: F(jd(ldoc(accountUuid='acc-2')))},
      err('STATE_FILE_INVALID', LFILE), {LFILE: {'contentJson': ldoc(accountUuid='acc-2')}, LFILE + '.lock': None})
lmark('b5-login-mark-ids-missing-refused', 'a file without ids is not understood', {**lf('work'), LFILE: F(jd({'version': 1, 'limits': []}))},
      err('STATE_FILE_INVALID', LFILE), {LFILE: {'contentJson': {'version': 1, 'limits': []}}})
lmark('b5-login-mark-xdg', 'an xdg state directory', {**lf('work'), '/xdg/st': DIRE()}, env={'XDG_STATE_HOME': '/xdg/st'},
      expectFs={'/xdg/st/claude-code-multi-account/limits/acc-1.org-1.json': {'contentJson': ldoc(LS)}})
lmark('b5-login-mark-default', 'default has its login outside its directory', {HOMEP + '/.claude': DIRE(), **lf('default')}, name='default', expectFs={LFILE: {'contentJson': ldoc(LS)}})
lmark('b5-login-mark-win32', 'the local application data directory on Windows',
      {'C:\\Users\\p\\.claude-work\\.claude.json': F(jd({'oauthAccount': login()}))}, plat='win32',
      expectFs={'C:\\Users\\p\\AppData\\Local\\claude-code-multi-account\\limits\\acc-1.org-1.json': {'contentJson': ldoc(LS)}})
LIMITED = {LFILE: F(jd(ldoc(LS)))}
lavail('b5-login-available-limited', 'a limit of the login', {**lf('work'), **LIMITED}, False)
lavail('b5-login-available-shared', 'another directory with the same login is just as limited', {**lf('work'), **lf('abc'), **LIMITED}, False, name='abc')
lavail('b5-login-available-other-login', 'after signing in to another login the limit does not apply', {**lf('work', 'acc-2'), **LIMITED}, True)
lavail('b5-login-available-other-org', 'the same account in another organization has its own limits', {**lf('work', org='org-2'), **LIMITED}, True)
lavail('b5-login-available-own-file-ignored', 'entries kept in the account do not apply once it has a login', {**lf('work'), OWN: F(jd({'version': 1, 'limits': [LS]}))}, True)
lavail('b5-login-available-no-login-own-file', 'without a login the file in the account applies', {cfgdir('work'): DIRE(), OWN: F(jd({'version': 1, 'limits': [LS]}))}, False)
lavail('b5-login-available-other-ids', 'a file that names another login is not understood', {**lf('work'), LFILE: F(jd(ldoc(LS, organizationUuid='org-2')))}, True)
mk('b5-login-clear', 'clearing changes the file of the login', 'B5', op('clear_limited', name='work', window='five_hour', model=None), ok({'limits': []}),
   fs={**lf('work'), **LIMITED}, expectFs={LFILE: {'contentJson': ldoc()}}, now=UNOW)
mk('b5-login-clear-missing', 'clearing without a file writes nothing', 'B5', op('clear_limited', name='work', window='five_hour', model=None), ok({'limits': []}),
   fs=lf('work'), expectFs={LDIR: None}, now=UNOW)
mk('b5-login-limits', 'limits lists the entries of the login', 'B5', op('limits', name='work'), ok({'limits': [LS]}), fs={**lf('work'), **LIMITED}, now=UNOW)
mk('b5-login-available-at', 'when the login is available again', 'B5', op('available_at', name='work'), ok({'availableAt': LE['until']}), fs={**lf('work'), **LIMITED}, now=UNOW)
POOL = {cfgdir(n) + '/.claude-code-multi-account.json': F(jd({'version': 1, 'pool': 'team'})) for n in ('abc', 'work', 'zed')}
mk('b6-pick-same-login-limited-together', 'a member with the same login as a limited one is passed over', 'B6', op('pick', pool='team'), ok({'account': 'zed'}),
   fs={**POOL, **lf('abc'), **lf('work'), **lf('zed', 'acc-2'), **LIMITED}, now=UNOW)


# ----- Claude Code's own list of limits, and its precise percentages (B2, B5)
def meter(kind, pct, key=None, resets=R2, precise=None, surface=None):
    m = {'kind': kind, 'group': 'x', 'percent': pct, 'resets_at': resets, 'severity': 'normal', 'is_active': False,
         'scope': {'model': {'id': None, 'display_name': 'A label'}, 'surface': surface} if key or surface else None}
    if key:
        m['scope_key'] = key
    if precise is not None:
        m['percent_precise'] = precise
    return m


def urow(kind, pct, key=None, resets=R2):
    return {'kind': kind, 'scopeKey': key, 'percent': pct, 'resetsAt': resets}


def cc(id, desc, inner, windows, limits):
    ms = (NOW_S - 600) * 1000
    c = {'fetchedAtMs': ms, 'accountUuid': 'acc-1', 'utilization': inner}
    mk(id, desc, 'B2', op('usage', name='work'),
       ok({'source': 'claude-code', 'fetchedAt': '2026-10-06T11:50:00.000Z', 'data': c, 'windows': windows, 'limits': limits, 'stale': False}),
       fs={gpath('work'): F(jd({'oauthAccount': login(), 'cachedUsageUtilization': c}))}, now=UNOW)


cc('b2-usage-precise', 'Claude Code rounds up, so the precise values are used', {
    'seven_day': {'utilization': 100, 'utilization_precise': 99.1, 'resets_at': R2}, 'limits': [meter('weekly_all', 100, precise=99.1)]},
   {'seven_day': {'utilization': 99.1, 'resetsAt': R2}}, [urow('weekly_all', 99.1)])
cc('b2-usage-precise-not-number', 'a precise value that is not a number is passed over', {
    'seven_day': {'utilization': 7, 'utilization_precise': 'x', 'resets_at': R2}, 'limits': [meter('weekly_all', 7, precise=True)]},
   {'seven_day': {'utilization': 7, 'resetsAt': R2}}, [urow('weekly_all', 7)])
cc('b2-usage-limits', 'the list in its order, with the scope key and unknown kinds', {
    'limits': [meter('session', 10), meter('weekly_scoped', 20, 'fable'), meter('monthly_new', 30)]},
   {}, [urow('session', 10), urow('weekly_scoped', 20, 'fable'), urow('monthly_new', 30)])
cc('b2-usage-limits-odd-rows', 'rows without a kind are left out and odd fields are null', {
    'limits': [5, None, {}, {'kind': ''}, {'kind': 3}, {'kind': 'session', 'percent': '9', 'resets_at': 4, 'scope_key': ''}]},
   {}, [urow('session', None, resets=None)])
cc('b2-usage-limits-surface', 'a meter of one surface does not limit the account', {
    'limits': [meter('weekly_scoped', 100, 'cowork', surface='cowork'), meter('session', 1)]}, {}, [urow('session', 1)])
cc('b2-usage-limits-not-list', 'a list that is an object', {'limits': {'kind': 'session'}}, {'limits': {'utilization': None, 'resetsAt': None}}, [])

usrc('b2-usage-published-limits', 'a published report may carry the list', {**uconf(), **ufile(limits=[urow('weekly_scoped', 100, 'fable'), {'kind': 1}])},
     ures(), None)
CASES['b2-usage-published-limits']['expect']['result']['limits'] = [urow('weekly_scoped', 100, 'fable')]
pub('b2-publish-usage-limits', 'the list is stored, kinds this spec does not know included', urep(limits=[urow('weekly_scoped', 100, 'fable'), urow('new', None, resets=None)]),
    stored=ust(limits=[urow('weekly_scoped', 100, 'fable'), urow('new', None, resets=None)]))
for i, bad in (('kind', urow('', 1)), ('percent', urow('session', -1)), ('resets', urow('session', 1, resets='soon')), ('scope', {**urow('weekly_scoped', 1), 'scopeKey': ''})):
    pub('b2-publish-usage-limits-bad-' + i, 'a row that is not valid', urep(limits=[bad]), 'bad')
mk('b2-publish-usage-login-null', 'no login to publish for', 'B2', op('publish_usage', login=None, report=urep()), err('INVALID_ENTRY'), now=UNOW)
mk('b2-accounts-with-login-null', 'no login to look for', 'B2', op('accounts_with_login', login=None), err('INVALID_ENTRY'))
mk('b2-accounts-with-login-partial', 'a login lacks an id', 'B2', op('accounts_with_login', login={'accountUuid': 'acc-1'}), err('INVALID_ENTRY'))


def fmet(id, desc, limits, entries, windows=None):
    u = {'source': 'x', 'fetchedAt': '2026-10-06T11:59:00.000Z', 'data': None, 'stale': False, 'limits': limits,
         'windows': {k: {'utilization': p, 'resetsAt': r} for k, (p, r) in (windows or {}).items()}}
    mk(id, desc, 'B5', op('limit_from_usage', usage=u), ok({'entries': entries}), now=UNOW)


R3 = '2026-10-10T14:00:00Z'
fmet('b5-usage-meters', 'each kind gives its window, and a scoped one its scope key as the model',
     [urow('weekly_scoped', 100, 'fable'), urow('session', 100, resets=R1), urow('weekly_all', 100)],
     [lim('seven_day', R2, 'fable'), lim('five_hour', R1), lim('seven_day', R2)])
fmet('b5-usage-meters-and-windows', 'both are read, so a list without the session does not hide it', [urow('weekly_scoped', 100, 'fable')],
     [lim('five_hour', R1), lim('seven_day', R2, 'fable')], {'five_hour': (100, R1)})
fmet('b5-usage-meters-same-limit', 'a limit both report is one entry with the later reset',
     [urow('weekly_scoped', 100, 'opus', R3), urow('weekly_all', 100, resets=R2)], [lim('seven_day', R3), lim('seven_day', R3, 'opus')],
     {'seven_day': (100, R3), 'seven_day_opus': (100, R2)})
fmet('b5-usage-meters-below', 'below 100 is not limited', [urow('weekly_all', 99.99)], [])
fmet('b5-usage-meters-unknown', 'unknown kinds, and a scoped one without a key, limit nothing known',
     [urow('monthly_new', 100), urow('weekly_scoped', 100), urow('session', None), urow('session', 100, resets=None)], [])
mk('b5-available-scope-key', 'the model is a scope key', 'B5', op('available', name='work', model='fable'), ok({'available': False}),
   fs={**lf('work'), LFILE: F(jd(ldoc({**LS, 'model': 'fable'})))}, now=UNOW)
mk('b5-available-model-id-does-not-match', 'a model id is not turned into a scope key', 'B5', op('available', name='work', model='claude-fable-5-2'),
   ok({'available': True}), fs={**lf('work'), LFILE: F(jd(ldoc({**LS, 'model': 'fable'})))}, now=UNOW)

# ----- whose limit it is (B5)
GW = gpath('work')
for i, d, entry in (('unparseable', 'is cut short', F('{"oauthAccount": {')), ('bom', 'starts with a byte order mark', F('\ufeff{}')),
                    ('array', 'is not an object', F('[]')), ('unreadable', 'cannot be read', F('{}', unreadable=True)), ('dir', 'is a directory', DIRE())):
    lmark('b5-login-unclear-' + i, 'nothing is recorded when the global config ' + d, {cfgdir('work'): DIRE(), GW: entry}, err('STATE_FILE_INVALID', GW), {OWN: None, LDIR: None})
mk('b5-login-unclear-clear', 'clearing needs to know the login too', 'B5', op('clear_limited', name='work', window='five_hour', model=None), err('STATE_FILE_INVALID', GW),
   fs={GW: F('{'), OWN: F(jd({'version': 1, 'limits': [LS]}))}, expectFs={OWN: {'contentJson': {'version': 1, 'limits': [LS]}}}, now=UNOW)
lavail('b5-login-unclear-available', 'reads use the file in the account', {GW: F('{'), OWN: F(jd({'version': 1, 'limits': [LS]}))}, False)
lmark('b5-login-config-link-to-nothing', 'a link to a missing global config is no login', {cfgdir('work'): DIRE(), GW: LNK('/gone')},
      expectFs={OWN: {'contentJson': {'version': 1, 'limits': [LS]}}})
lmark('b5-login-legacy-config', 'the login in a legacy global config', {cfgdir('work') + '/.config.json': F(jd({'oauthAccount': login()}))}, expectFs={LFILE: {'contentJson': ldoc(LS)}})
SET = cfgdir('work') + '/settings.json'
for i, s in (('env', {'env': {'ANTHROPIC_API_KEY': 'k'}}), ('helper', {'apiKeyHelper': 'get-key'})):
    lmark('b5-login-replaced-' + i, 'settings replace the login, so the limit is not the login\'s', {**lf('work'), SET: F(jd(s))},
          expectFs={OWN: {'contentJson': {'version': 1, 'limits': [LS]}}, LFILE: None})
    lavail('b5-login-replaced-' + i + '-available', 'a limit of the login does not apply when settings replace it', {**lf('work'), SET: F(jd(s)), **LIMITED}, True)
lmark('b5-login-replaced-false', 'a provider switched off replaces nothing', {**lf('work'), SET: F(jd({'env': {'CLAUDE_CODE_USE_BEDROCK': '0', 'ANTHROPIC_API_KEY': ''}}))},
      expectFs={LFILE: {'contentJson': ldoc(LS)}, OWN: None})
lmark('b5-login-variable-is-the-callers', 'a variable of the caller does not change the file', lf('work'), env={'ANTHROPIC_API_KEY': 'k'}, expectFs={LFILE: {'contentJson': ldoc(LS)}})
lmark('b5-login-lock-busy', 'the lock is that of the login\'s file', {**lf('work'), LFILE + '.lock': DIRE(mtime=UNOW)}, err('LOCK_BUSY', LFILE + '.lock'), {LFILE: None, LFILE + '.lock': {'type': 'dir'}})
lmark('b5-login-file-link', 'a link in place of the file is written through', {**lf('work'), LFILE: LNK('/data/l.json'), '/data/l.json': F(jd(ldoc()))},
      expectFs={LFILE: {'type': 'symlink', 'target': '/data/l.json'}, '/data/l.json': {'contentJson': ldoc(LS)}})
mk('b5-login-clear-shared', 'clearing through another directory with the login', 'B5', op('clear_limited', name='abc', window='five_hour', model=None), ok({'limits': []}),
   fs={**lf('work'), **lf('abc'), **LIMITED}, expectFs={LFILE: {'contentJson': ldoc()}}, now=UNOW)
mk('b5-mark-resolve-default-dir', 'CLAUDE_CONFIG_DIR set to ~/.claude uses the global config inside it', 'B5', op('mark_limited', resolve=True, entry=LE), ok({'limits': [LS]}),
   fs={**lf('default', 'acc-9'), HOMEP + '/.claude/.claude.json': F(jd({'oauthAccount': login()}))}, env={'CLAUDE_CONFIG_DIR': HOMEP + '/.claude'},
   expectFs={LFILE: {'contentJson': ldoc(LS)}, LDIR + '/acc-9.org-1.json': None}, now=UNOW)
mk('b5-mark-resolve-foreign-dir', 'a directory that is not an account', 'B5', op('mark_limited', resolve=True, entry=LE), ok({'limits': [LS]}),
   fs={'/srv/cc': DIRE()}, env={'CLAUDE_CONFIG_DIR': '/srv/cc'},
   expectFs={'/srv/cc/.claude-code-multi-account-state.json': {'contentJson': {'version': 1, 'limits': [LS]}}}, now=UNOW)
mk('b5-mark-resolve-relative', 'a resolution without a usable directory', 'B5', op('mark_limited', resolve=True, entry=LE), err('ACCOUNT_NOT_FOUND', None),
   env={'CLAUDE_CONFIG_DIR': 'rel'}, now=UNOW)

# ----- the next account is another login when there is one (B6)
SHARED = {**POOL, **lf('abc'), **lf('work'), **lf('zed', 'acc-2')}


def nx(id, desc, expect, files, current='abc', cands=None):
    o = op('next_from', candidates=cands, current=current) if cands else op('next', pool='team', current=current)
    mk(id, desc, 'B6', o, ok({'account': expect}), fs=files, now=UNOW)


ZL = {LDIR + '/acc-2.org-1.json': F(jd({**ldoc(LS), 'accountUuid': 'acc-2'}))}
nx('b6-next-other-login-first', 'a member with the same login is no way around a limit', 'zed', SHARED)
nx('b6-next-from-other-login-first', 'the same in a list', 'zed', SHARED, cands=['abc', 'work', 'zed'])
nx('b6-next-same-login-last', 'it is offered before current when no other login is available', 'work', {**SHARED, **ZL})
nx('b6-next-from-same-login-last', 'the same in a list', 'work', {**SHARED, **ZL}, cands=['abc', 'work', 'zed'])
nx('b6-next-from-unlisted-current-login', 'an account outside the list still has a login', 'zed', SHARED, cands=['work', 'zed'])
nx('b6-next-no-login', 'accounts without a login are not the same login', 'work', {**POOL})
nx('b6-next-replaced-login', 'settings that replace the login make it another one', 'work', {**SHARED, SET: F(jd({'apiKeyHelper': 'x'}))})

# every usage result carries the list, empty unless given above
for _c in CASES.values():
    if _c['op']['name'] == 'usage' and isinstance(_c['expect'].get('result'), dict):
        _c['expect']['result'].setdefault('limits', [])
