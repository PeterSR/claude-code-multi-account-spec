"""Cases added for spec v0.3."""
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
   ok({**NONE_IDENT, 'email': 'a@b.c', 'orgUuid': 'org-1'}),
   fs={GC: F(jd({'oauthAccount': {'emailAddress': 'a@b.c', 'accountUuid': 12345, 'organizationUuid': 'org-1'}}))})
mk('b2-identity-empty-string-is-a-string', 'an empty string is a string and is kept', 'B2', op('identity', name='work'),
   ok({**NONE_IDENT, 'email': '', 'accountUuid': ''}), fs={GC: F(jd({'oauthAccount': {'emailAddress': '', 'accountUuid': ''}}))})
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
loc('b4-locate-linked-projects-dir-skipped', 'a linked projects directory is never read',
    {cfgdir('a') + '/projects': LNK('/data/pp'), '/data/pp/%s/%s.jsonl' % (PSLUG, SID): F('x\n'), **tfile('b', 'x\n')}, [ent('b')])
loc('b4-locate-linked-slug-dir-skipped', 'a linked project folder is never read',
    {cfgdir('a') + '/projects/' + PSLUG: LNK('/data/p'), '/data/p/%s.jsonl' % SID: F('x\n'), **tfile('a', 'y\n', slug='-other')}, [ent('a', slug='-other')])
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
allc('b4-sessions-for-all-skips-linked-parents-and-transcripts', 'linked parents and transcripts are not listed',
     {cfgdir('a') + '/projects': LNK('/data/pp'), '/data/pp/%s/x1.jsonl' % PSLUG: F('x'), cfgdir('b') + '/projects/' + PSLUG: LNK('/data/p'), '/data/p/x2.jsonl': F('x'),
      tpath('c', id_='x3'): LNK('/data/t.jsonl'), '/data/t.jsonl': F('x'), **tf2('d', 'ok-1', '2026-10-01T10:00:00Z')}, [sa('d', 'ok-1', '2026-10-01T10:00:00.000Z')])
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


def sfail(id, desc, input_, last, entries):
    mk(id, desc, 'B5', op('limit_from_stop_failure', input=input_, lastPayload=last), ok({'entries': entries}))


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
SF_ERR = {'error': 'rate_limit'}
sfail('b5-stop-failure-rate-limit-uses-last-payload', 'a rate_limit stop reads the last status line payload', SF_ERR, BOTH, [lent('five_hour', R5), lent('seven_day', R7)])
sfail('b5-stop-failure-rate-limit-no-window-at-100', 'a rate_limit stop with no window at 100 gives nothing', SF_ERR, {'rate_limits': {'five_hour': win(60, R5), 'seven_day': win(99.9, R7)}}, [])
sfail('b5-stop-failure-rate-limit-null-last-payload', 'a rate_limit stop with no stored payload', SF_ERR, None, [])
sfail('b5-stop-failure-other-error', 'another error gives nothing even with a limited payload', {'error': 'server_error'}, BOTH, [])
sfail('b5-stop-failure-error-case-sensitive', 'the error string is compared exactly', {'error': 'RATE_LIMIT'}, BOTH, [])
sfail('b5-stop-failure-error-not-a-string', 'an error that is not a string', {'error': ['rate_limit']}, BOTH, [])
sfail('b5-stop-failure-no-error-key', 'an input without error', {'reason': 'rate_limit'}, BOTH, [])
sfail('b5-stop-failure-input-null', 'a null input', None, BOTH, [])
sfail('b5-stop-failure-input-string', 'an input that is a string', 'rate_limit', BOTH, [])
sfail('b5-stop-failure-input-array', 'an input that is an array', [SF_ERR], BOTH, [])
sfail('b5-stop-failure-last-payload-not-an-object', 'a last payload that is not an object', SF_ERR, 'x', [])
sfail('b5-stop-failure-extra-input-keys-ignored', 'extra input keys do not matter', {'error': 'rate_limit', 'session_id': 'x', 'error_details': 'y'}, {'rate_limits': {'seven_day': win(100, R7)}},
      [lent('seven_day', R7)])
sfail('b5-stop-failure-reset-in-the-past', 'a stale last payload whose reset has passed gives nothing', SF_ERR, {'rate_limits': {'five_hour': win(100, NOW_S - 60)}}, [])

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
