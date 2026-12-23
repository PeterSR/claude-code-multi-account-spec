"""What three programs still had to write themselves: states in every list, findSession on one account, why there is no answer, and accountOfHook (spec v0.6)."""
from gen_lib import *
from gen_v5 import *
from gen_v13 import *
from gen_v4 import homes, hm, found, acc, al, afile, hdir
from gen_v13 import at

# ----- planMove names the organizations (B8): why, those that have it, that of the account. Most cases go from org-a to org-b
org = lambda o: side(o) if o else None
PLANS = {
    'accounts-same': (None, ['org-a'], 'org-a'), 'accounts-unknown-no-identity': ('account_unknown', ['org-a'], None), 'accounts-unknown-owner-missing': (None, ['org-x'], 'org-b'),
    'accounts-unknown-owner-without-account-uuid': (None, ['org-b'], 'org-b'), 'accounts-unknown-owner-without-org': ('session_unknown', [], 'org-b'),
    'crosses-credentials-own': (None, ['org-b'], 'org-b'), 'crosses-false-owner-org-only': (None, ['org-b'], 'org-b'), 'crosses-false-same-org': (None, ['org-b'], 'org-b'),
    'crosses-redirected-own': (None, ['org-b'], 'org-b'), 'crosses-settings-not-parsed': (None, ['org-b'], 'org-b'), 'crosses-true-earlier-org': (None, ['org-old', 'org-b'], 'org-b'),
    'crosses-unknown-no-owner-no-orgs': ('session_unknown', [], 'org-b'), 'crosses-unknown-source-shows-no-org': ('session_unknown', [], 'org-b'),
    'crosses-unknown-target-org-null': ('account_unknown', ['org-a'], None), 'folder-case': ('account_unknown', [], None), 'folder-case-ahead': ('account_unknown', [], None),
    'newest-entry-other-slug': (None, ['org-b'], 'org-b'), 'source-linked-other-home': ('session_unknown', [], O2), 'to-default': (None, ['org-a'], 'org-d'),
    **{'crosses-' + i: ('account_login_replaced', ['org-b'], None) for i in ('api-key', 'credentials-elsewhere', 'helper', 'redirected', 'settings-unreadable', 'variable')},
    **{'crosses-true-' + i: ('account_login_replaced', ['org-a'], None) for i in ('redirected', 'with-key')}}
for k, c in CASES.items():
    x = c['expect'].get('result')
    if x and c['op']['name'] == 'plan_move' and 'reason' not in x:
        why, from_, to = PLANS.get(k[len('b8-plan-'):], (None, ['org-a'], 'org-b'))
        c['expect'] = ok({**x, 'reason': why, 'from': [org(o) for o in from_], 'to': org(to)})


# ----- one set of states (A2)
def three(id, desc, st, fs, key, plat='linux', **k):
    """What list, homes and detect say of an entry work that leads nowhere. st is the state, None when it is not listed. k: home, the id."""
    w = W(plat)
    base = {**plain('default', LG1, plat), **fs}
    found('a2-list-state-' + id, desc, base, *([acc('work', plat, home=k.get('home'), state=st)] if st else []), plat=plat)
    CASES['a2-list-state-' + id]['expect']['result']['accounts'][0]['hasGlobalConfig'] = True
    homes('a2-homes-state-' + id, desc, base, hm('default', plat, login=LG1), *([hm('work', plat, id=k.get('home'), state=st)] if st else []), plat=plat)
    if st:
        mk('a2-detect-state-list-' + id, desc, 'A2 detect', op('detect'), ok({}), fs=base, plat=plat)
        c = CASES['a2-detect-state-list-' + id]
        me = described(c, entry('default', LG1, plat))
        c['expect'] = ok({'accounts': [me], 'current': me, 'default': me, 'unavailable': [gone('work', st, plat, id=k.get('home'), key=key, label='work')], 'complete': False, 'warnings': []})


HID1 = hdir(ID1)
three('deleted', 'what the link leads to was deleted', 'gone', {WORK: L('/data/work'), '/data': D()}, '/data/work')
three('drive', 'its drive is not mounted', 'unreadable', {WORK: L(OFFDISK)}, OFFDISK)
three('loop', 'a loop', 'unreadable', {WORK: L(WORK)}, WORK)
three('home-deleted', 'the managed home was deleted', 'gone', {WORK: L(HID1), hdir(ID2)[:-len(ID2) - 1]: D()}, HID1, home=ID1)
three('alias-file-deleted', 'the same for an alias file on macOS', 'gone', {afile('work'): F(ID1 + '\n'), hdir(ID1, 'darwin')[:-len(ID1) - 1]: D()}, hdir(ID1, 'darwin'), 'darwin', home=ID1)
three('alias-file-to-file', 'a file has the place of the home that the alias file names', 'gone', {afile('work'): F(ID1 + '\n'), hdir(ID1, 'darwin'): F('')}, hdir(ID1, 'darwin'), 'darwin', home=ID1)
homes('a2-homes-state-file-unnamed', 'and one that no name leads to is no home', {**DEF, hdir(ID1): F('')}, hm('default', login=LG1))
for i, desc, fs, st, more in (('nothing', 'default is ok when nothing is there', {}, 'ok', ()), ('file', 'and when a file is', {DFLT: F('')}, 'ok', ['NOT_A_DIRECTORY']),
                              ('drive', 'and not when it is a link to a drive that is away', {DFLT: L(OFFDISK)}, 'unreadable', ()), ('deleted', 'or to what was deleted', {DFLT: L('/data/c'), '/data': D()}, 'gone', ())):
    fs = {wl('.claude.json'): gconf(LG1), **fs}
    mk('a2-list-state-default-' + i, desc, 'A2 Discovery', op('discover'), ok({'accounts': [acc('default', state=st, hasG=st == 'ok')], 'conflicts': [], 'warnings': list(more)}), fs=fs)
    homes('a2-homes-state-default-' + i, desc, fs, hm('default', state=st, login=LG1 if st == 'ok' else None))
mk('a2-detect-state-default-drive', 'plain claude that never ran is on no account', 'A2 detect', op('detect'),
   ok({'accounts': [described({'platform': 'linux', 'fs': {WORK: D()}, 'env': {}, 'home': wl(), 'caseInsensitive': False, 'op': op('detect')}, entry('work', LG2))], 'current': None, 'default': None,
       'unavailable': [gone('default', 'unreadable', key=OFFDISK, label='default')], 'complete': False, 'warnings': []}), fs={**plain('work', LG2), DFLT: L(OFFDISK)})
# one that is gone is still there to be addressed
LOST = {**DEF, WORK: L('/data/work'), '/data': D(), CW: D()}
mk('a2-state-gone-by-name', 'an entry that is gone is never one that does not exist', 'A2', op('login', name='work'), err('ACCOUNT_UNAVAILABLE', WORK), fs=LOST)
fails('gone-by-marker', 'nor by a marker', err('ACCOUNT_UNAVAILABLE', WORK), {**LOST, **marker('work')}, cwd=CW)
fails('gone-by-variable', 'nor by the variable', err('ACCOUNT_UNAVAILABLE', WORK), LOST, env={'CLAUDE_CODE_MULTI_ACCOUNT': 'work'})
start('nothing-deleted', 'the warning says that it is gone, so that a program can pass over it', 'default', 'default', NONE, LOST, cwd=CW, warnings=[{'code': 'ACCOUNT_UNAVAILABLE', 'state': 'gone'}])
for i, desc, there in (('drive', 'a name can be removed whose home is on a drive that is away', '/mnt/usb/' + N + '/homes/' + ID1), ('loop', 'or leads into a loop', '/srv/' + N + '/homes/' + ID1)):
    al('a2-alias-remove-state-' + i, desc, op('remove_alias', alias='work'), [], {**DEF, WORK: L(there), **({there: L(there)} if i == 'loop' else {})}, {WORK: None})
# .. after a name in a target (A2)
state('link-dots', 'a target that goes up again depends on what is not there', 'unreadable', {'/srv/cc': L('/data/x/../old'), '/data': D()}, x=entry(None, dir='/srv/cc', key='/data/old'))
state('link-dots-relative', 'also a relative one', 'unreadable', {'/srv/cc': L('x/../old')}, x=entry(None, dir='/srv/cc', key='/srv/old'))
state('link-dots-parent', 'and that of a link further up', 'unreadable', {'/srv': L('/data/x/../old'), '/data': D()}, x=entry(None, dir='/srv/cc', key='/data/old/cc'))
state('link-dots-first', 'at the start it is the directory of the link', 'gone', {'/srv/cc': L('./../data/old'), '/data': D()}, x=entry(None, dir='/srv/cc', key='/data/old'))
state('link-dots-there', 'and what is there is there', 'ok', {'/srv/cc': L('/data/x/../old'), '/data/x': D(), '/data/old': D()}, x=entry(None, dir='/srv/cc', key='/data/old'))
state('path-dots', 'in the path itself it is text', 'gone', {'/srv': D()}, '/data/x/../../srv/cc', entry(None, dir='/data/x/../../srv/cc', key='/srv/cc', globalConfig='/srv/cc/.claude.json', launchEnv=go_dir('/data/x/../../srv/cc')))

# ----- findSession on one account, and codes (B4)
on = lambda x, **k: {'on': x, **k}
AT_CC = {'/srv/cc/.claude.json': gconf(LG3), **tx('/srv/cc')}
CC = entry(None, LG3, dir='/srv/cc')
find('on-name', 'bound to an account, though another copy is newer', BOTH_, at(E), at(W2, NEW_), args=on('default'))
find('on-login', 'any reference does', BOTH_, at(W2, NEW_), at(E), args=on(F2))
find('on-account', 'or an account of detect', BOTH_, at(E), at(W2, NEW_), args=on({'detect': DFLT}))
find('on-current', 'such as the current one', BOTH_, at(E), at(W2, NEW_), args=on({'detect': 'current'}))
find('on-custom', 'also one that is not listed', {**BOTH_, **AT_CC}, at(CC), at(W2, NEW_), at(E), args=on({'at': '/srv/cc'}))
find('on-last-on', 'lastOn decides nothing then', BOTH_, at(E), at(W2, NEW_), args=on('default', lastOn=WORK))
find('on-last-on-drive', 'and is not looked at', BOTH_, at(E), at(W2, NEW_), args=on({'detect': DFLT}, lastOn=OFFDISK))
find('on-last-on-relative', 'a relative one is refused all the same', BOTH_, args=on('default', lastOn='cc'), expect=err('INVALID_ENTRY', None))
find('on-empty', 'an empty reference is as not given', BOTH_, at(W2, NEW_), at(E), args=on(''))
find('on-not-there', 'without the session there no other account is tried', BOTH_, args=on('personal'), expect=err('SESSION_NOT_FOUND', None))
find('on-account-not-there', 'the same for an account object', BOTH_, args=on({'detect': PERS}), expect=err('SESSION_NOT_FOUND', None))
find('on-unknown', 'an account that does not exist', BOTH_, args=on('nobody'), expect=err('ACCOUNT_NOT_FOUND', wl('.claude-nobody')))
find('on-none', 'no account at all, as current can be, is not the same as not bound', BOTH_, args=on({'detect': 'current'}), env={'CLAUDE_CONFIG_DIR': '/srv/new'}, expect=err('ACCOUNT_NOT_FOUND', None))
find('on-invalid', 'no reference', BOTH_, args=on('a/b'), expect=err('INVALID_NAME', None))
find('on-and-front', 'the account is given twice', BOTH_, sid='default:' + SID, args=on('default'), expect=err('INVALID_ENTRY', None))
find('on-account-and-front', 'the same with an object', BOTH_, sid='default:' + SID, args=on({'detect': DFLT}), expect=err('INVALID_ENTRY', None))
find('on-drive', 'its drive is away', BOTH_, args=on({'at': OFFDISK}), expect=STOP(OFFDISK))
find('on-name-drive', 'the same by name', {**BOTH_, wl('.claude-usb'): L(OFFDISK)}, args=on('usb'), expect=STOP(wl('.claude-usb')))
find('on-gone', 'nothing is there', {**BOTH_, '/srv': D()}, args=on({'at': '/srv/cc'}), expect=err('SESSION_NOT_FOUND', None))
find('on-folder-closed', 'the session may be there', {**BOTH_, PERS + '/projects/-q': D(unreadable=True)}, args=on({'detect': PERS}), expect=err('IO_ERROR', PERS + '/projects/-q'))
find('on-away', 'its settings send its sessions elsewhere', {**BOTH_, **AWAY(WORK, '/srv/s')}, args=on('work'), expect=AWAY_AT(WORK, '/srv/s'))
find('on-account-away', 'the same for an account object', {**BOTH_, **AWAY(WORK, '/srv/s')}, args=on({'detect': WORK}), expect=AWAY_AT(WORK, '/srv/s'))
find('away-relative-only', 'the target is the value as it is there', {**DEF, **AWAY(DFLT, 'cc')}, expect=AWAY_AT(DFLT, 'cc'))
find('away-number-only', 'and is not given when that is no text', {**DEF, **AWAY(DFLT, 5)}, expect=err('CONFIG_DIR_REDIRECTED', SET_(DFLT)))
find('away-two', 'of two the first path', {**DOCS, **AWAY(WORK, '/srv/w'), **AWAY(DFLT, '/srv/s')}, expect=AWAY_AT(WORK, '/srv/w'))
find('away-and-closed', 'what cannot be read goes first, wherever it sorts', {**DEF, **AWAY(DFLT, '/srv/s'), wl('.claude2'): D(), '/srv/z': D(unreadable=True), wl('.claude-z'): L('/srv/z')},
     expect=err('IO_ERROR', wl('.claude-z')))
find('away-closed-after', 'also after it', {**DEF, **AWAY(WORK, '/srv/s'), **plain('work', LG2), PERS: L(OFFDISK), wl('.claude-zz'): L(OFFDISK), WORK + '/a': D()}, expect=err('IO_ERROR', PERS))
find('unread-two-reasons', 'a path that cannot be read for two reasons is there once', {**DEF, **tx(DFLT), PERS: L(OFFDISK)}, at(E), unread=[PERS], env={'CLAUDE_CONFIG_DIR': PERS})
CASES['b4-find-unread-two-reasons']['expect']['result']['unread'] = [{'path': PERS, 'code': 'ACCOUNT_UNAVAILABLE'}]
find('unread-config-dir-relative', 'a relative one, as it is written', {**DEF, **tx(DFLT)}, at(E), unread=['cc'], env={'CLAUDE_CONFIG_DIR': 'cc'})

# ----- organizationsOf: ask, reason and resume (B8)
CAME = said(ORG3, ORG1)  # moved here, with consent, and gone on with
KEY_, HELP = {'ANTHROPIC_API_KEY': 'k'}, lambda dir: {dir + '/settings.json': F(jd({'apiKeyHelper': 'x'}))}
FROM3 = {'accountUuid': A2, 'organizationUuid': ORG3}
alone('moved', 'moved here after the user agreed: nobody is asked again', SAYS({'cwd': wl(), 'type': 'session-owner', **FROM3}, {'type': 'credential_org', 'organizationUuid': ORG1}), True, [side(ORG3), ONE], ONE, flag=True)
alone('moved-key', 'with a key nobody knows, and the refusal of Claude Code is the question', SAYS({'cwd': wl(), 'type': 'session-owner', **FROM3}, {'type': 'credential_org', 'organizationUuid': ORG1}),
      True, [side(ORG3), ONE], None, env=KEY_)
alone('new-login-key', 'somebody has signed in to another organization since, and a key is set too', mine_(ORG3), True, side(ORG3), None, env=KEY_, ask=True, flag=True)
alone('other-person', 'another person in the same organization', said(owner={'accountUuid': A2, 'organizationUuid': ORG1}), False, ONE, ONE, flag=True)
alone('no-owner', 'the organization is known and the person is not', said(ORG1), False, ONE, ONE, flag=True)
alone('half', 'half a line about somebody', mine_(ORG1) + HALF_, 'unknown', ONE, ONE)
alone('half-new-login', 'which changes nothing when none is that of the account', mine_(ORG3) + HALF_, True, side(ORG3), ONE, ask=True, flag=True)
alone('no-cwd', 'no line says where', SAYS({'type': 'session-owner', 'accountUuid': A1, 'organizationUuid': ORG1}), False, ONE, ONE, resume=RES(cwd=None))
orgs('same-by-path', 'the account of the session by another path', mine_(ORG1), False, ONE, ONE, {'/srv/d': L(DFLT)}, target={'at': '/srv/d'}, resume=RES())
orgs('same-by-inode', 'or by device and inode', mine_(ORG1), False, ONE, ONE, {DFLT: D(inode=7), '/srv/d': D(inode=7)}, target={'at': '/srv/d'}, resume=RES())
def sends_here(id, desc, text, ask, crosses, from_):
    """~/.claude sends its sessions to /srv/s, where this one is."""
    orgs(id, desc, 'x', crosses, from_, None, {**AWAY(DFLT, '/srv/s'), **tx('/srv/s', text=text)}, ref=SID, target=SELF, ask=ask, env={'CLAUDE_CONFIG_DIR': '/srv/s'})


sends_here('sends-here', 'the settings of the account lead to where the session is, so it is the same account, and nothing here can start it', mine_(ORG1), False, 'unknown', ONE)
sends_here('sends-here-new-login', 'and a new login asks there too', mine_(ORG3), True, True, side(ORG3))
for i, more, kw in (('helper', HELP(DFLT), {}), ('settings-closed', {SET_(DFLT): F('{}', unreadable=True)}, {}), ('settings-key', {SET_(DFLT): F(jd({'env': KEY_}))}, {})):
    orgs('session-replaced-' + i, 'what was said on this account may have gone to somebody else', mine_(ORG2), 'unknown', TWO__, TWO__, more, reason='session_login_replaced', **kw)
orgs('session-replaced-differs', 'one that differs still does', mine_(ORG1), True, ONE, TWO__, HELP(DFLT))
orgs('session-replaced-no-lines', 'it goes before what the transcript does not say', said(), 'unknown', None, TWO__, HELP(DFLT), reason='session_login_replaced')
orgs('session-replaced-both', 'and after the login of the account', mine_(ORG2), 'unknown', TWO__, None, env=KEY_)
orgs('session-replaced-unknown', 'and after an account without a login', mine_(ORG2), 'unknown', TWO__, None, {WORK + '/.claude.json': F('{}'), **HELP(DFLT), **HELP(WORK)}, reason='account_unknown')
CASES['b8-orgs-session-replaced-unknown']['expect']['result']['from'] = [side(ORG2)]
alone('session-replaced-same', 'on the same account there is only one login', mine_(ORG1), 'unknown', ONE, None, HELP(DFLT))
mk('b8-plan-session-replaced', 'planMove says the same, with the names', 'B8', op('plan_move', ref='default:' + SID, to='work'),
   ok({'sourceStatus': 'none', 'targetStatus': 'none', 'targetHolds': 'none', 'loginsDiffer': True, 'crossesOrg': 'unknown', 'reason': 'session_login_replaced', 'from': [TWO__], 'to': TWO__,
       'resume': RES(True)}),
   fs={DFLT: D(), wl('.claude.json'): who(A1, ORG1, 'One'), WORK + '/.claude.json': who(A2, ORG2, 'Two'), **HELP(DFLT), **tx(DFLT, text=mine_(ORG2))})

# ----- accountOfProcess: the record, and why (B3)
WHY.update({'home-empty': ('other_environment',), 'home-relative': ('other_environment',), 'env-other-domain-switch': ('no_record',), 'two-records-neither': ('several_records',), 'file': ('no_account',),
            'settings-closed-record': ('unreadable', W2, SID), 'redirected-other-record': ('redirected', W2, SID), 'custom-home-closed': ('unreadable',)})
proc('home-empty', 'with an empty HOME it is not known what Claude Code takes', {**DEF, **record(DFLT)}, None, env={'HOME': ''})
proc('home-relative', 'nor with a relative one', {**DEF, **record(DFLT)}, None, env={'HOME': 'p'})
proc('env-other-domain', 'a record of another machine that shares the directory says nothing of this process', {**DEF, **record(DFLT, dom='host-2')}, E, None, env=HOME_)
proc('env-other-domain-switch', 'and is none where one is needed', {**SW, **record(hdir(ID1), dom='host-2')}, None, env=HOME_)
proc('other-domain-too', 'one of another machine beside its own', {**TWO_, **record(WORK), **record(PERS, dom='host-2')}, W2)
proc('two-records-neither', 'two records, and the environment names a third account', {**TWO_, **record(WORK), **record(PERS)}, None, env=HOME_)
proc('file', 'a file has the place of the directory', {**DEF, '/srv/cc': F('')}, None, env={**HOME_, 'CLAUDE_CONFIG_DIR': '/srv/cc'})
proc('settings-closed-record', 'the settings of the account with the record cannot be read', {**TWO_, **record(WORK), WORK + '/settings.json': SHUT}, None, env=HOME_)
proc('redirected-other-record', 'or send its sessions elsewhere', {**TWO_, **record(WORK), **AWAY(WORK, '/srv/s')}, None, env=HOME_)
FULL = {'pid': 7, 'sessionId': SID, 'procStart': 'T1', 'pidDomain': 'host-1', 'cwd': '/srv/x', 'kind': 'interactive', 'n': {'a': [1, None]}}
proc('record-fields', 'the record is given as it is', {**DEF, DFLT + '/sessions/7.json': F(jd(FULL))}, E)


# ----- accountOfHook (B3)
def hook(id, desc, fs, x, dir=DFLT, env=None, over=(), args=None, payload=None, sid=SID, plat='linux', **kw):
    """x is the account, or the reason why there is none. dir is the config directory in transcript_path, None when that is absent. over: overriddenBy."""
    sep = '\\' if plat == 'win32' else '/'
    if payload is None:
        payload = {'session_id': sid, 'hook_event_name': 'Stop', **({'transcript_path': dir + sep + sep.join(('projects', '-home-p', sid + '.jsonl'))} if dir else {})}
    mk('b3-hook-' + id, desc, 'B3 accountOfHook', op('account_of_hook', payload=payload, **(args or {})), ok({'account': None, 'reason': x}), fs=fs, env=env, plat=plat, **kw)
    c = CASES['b3-hook-' + id]
    if not isinstance(x, str):
        c['expect'] = ok({'account': {**described(c, x), 'state': 'ok', 'overriddenBy': None if over is None or args else list(over)}, 'reason': None})


PATH_ = lambda p: {'session_id': SID, 'transcript_path': p}
CFG = lambda dir, **k: {'CLAUDE_CONFIG_DIR': dir, **k}
hook('standard', 'one account', DEF, E)
hook('standard-no-path', 'before there is a transcript', DEF, E, None)
hook('standard-null', 'a path that is null', DEF, E, payload=PATH_(None))
hook('standard-empty', 'or empty', DEF, E, payload=PATH_(''))
hook('standard-subagent', 'the transcript of a subagent', DEF, E, payload=PATH_(DFLT + '/projects/-home-p/' + SID + '/subagents/agent-1.jsonl'))
hook('standard-nothing', 'Claude Code has not been used here', {}, 'no_account', None)
hook('standard-no-logins', 'without the login', DEF, entry('default'), args={'logins': False})
hook('standard-darwin', 'on macOS', plain('default', LG1, 'darwin'), entry('default', LG1, 'darwin'), wd('.claude'), plat='darwin')
hook('standard-win32', 'on Windows', plain('default', LG1, 'win32'), entry('default', LG1, 'win32'), ww('.claude'), plat='win32')
hook('standard-key', 'a key replaces the login', DEF, E, env=KEY_, over=['ANTHROPIC_API_KEY'])
hook('standard-helper', 'so does one of the settings', {**DEF, **HELP(DFLT)}, E, over=['apiKeyHelper'])
hook('standard-credentials', 'and the credentials of another directory', DOCS, E, env={SEC: WORK}, over=[SEC])
hook('standard-scrubbed', 'Claude Code took the keys away, so nobody knows whether there was one', DEF, E, env={'CLAUDE_CODE_SUBPROCESS_ENV_SCRUB': '1'}, over=None)
hook('standard-scrubbed-empty', 'an empty variable takes nothing away', DEF, E, env={'CLAUDE_CODE_SUBPROCESS_ENV_SCRUB': ''})
hook('named', 'the account of the transcript', TWO_, W2, WORK, env=CFG(WORK))
hook('named-empty-variable', 'an empty variable is none', TWO_, E, env=CFG(''))
hook('named-no-path', 'without a path that of the variable', TWO_, W2, None, env=CFG(WORK))
hook('named-scrubbed', 'the variable was taken away: the account is known, and what replaces its login is not', TWO_, W2, WORK, over=None)
hook('named-scrubbed-key', 'also when there is a key, which can be of somebody else', TWO_, W2, WORK, env=KEY_, over=None)
hook('named-link', 'a config directory that is a link is given as it is written', {**DOCS, '/srv/w': L(WORK)}, entry('work', LG2, dir='/srv/w', key=WORK, launchEnv=go_dir('/srv/w', 'work')), '/srv/w', env=CFG('/srv/w'))
hook('custom', 'a directory without a name', {**DEF, **AT_CC}, CC, '/srv/cc', env=CFG('/srv/cc'))
hook('custom-scrubbed', 'also without the variable', {**DEF, **AT_CC}, CC, '/srv/cc', over=None)
hook('disagree', 'the variable names another account', TWO_, 'disagree', WORK, env=CFG(PERS))
hook('disagree-default', 'also for a transcript in ~/.claude', TWO_, 'disagree', env=CFG(PERS))
hook('disagree-relative', 'or nobody knows which', DOCS, 'disagree', WORK, env=CFG('cc'))
hook('disagree-missing', 'or one that is not there', DOCS, 'disagree', WORK, env=CFG('/srv/new'))
hook('no-account', 'nor is there a path', DEF, 'no_account', None, env=CFG('/srv/new'))
for i, desc, p in (('relative', 'a relative path is no reason to take the current account', 'projects/-home-p/' + SID + '.jsonl'), ('windows', 'nor is one of Windows, as in WSL', ww('.claude') + '\\projects\\C--r\\' + SID + '.jsonl'),
                   ('other-machine', 'or of another machine', '/Users/x/.claude/projects/-Users-x/' + SID + '.jsonl'), ('other-file', 'or one that belongs to nobody', '/tmp/x.jsonl'), ('number', 'or no text', 5)):
    hook('unknown-path-' + i, desc, DOCS, 'unknown_path', payload=PATH_(p))
hook('unknown-path-closed', 'an account that cannot be looked into', {**DEF, WORK: D(unreadable=True)}, 'unknown_path', WORK)
hook('unknown-path-gone', 'or that is gone', {**DEF, '/srv': D()}, 'unknown_path', '/srv/cc')
hook('payload-text', 'a payload that is no object', DEF, 'unknown_path', payload='x')
# one directory with two logins
BY_HAND = {DFLT: L(WORK), wl('.claude.json'): gconf(LG1), **plain('work', LG2)}
hook('by-hand', '~/.claude is a link that somebody made: plain claude has the login beside it', BY_HAND, {**LW, 'configDir': DFLT})
hook('by-hand-own-path', 'and the directory itself has its own', BY_HAND, entry('work', LG2, aliases=ALIASES), WORK, over=None)
hook('by-hand-variable', 'also with the variable', BY_HAND, entry('work', LG2, aliases=ALIASES), WORK, env=CFG(WORK))
# a projects folder that two accounts share
SHARE = {**TWO_, WORK + '/projects': L(DFLT + '/projects'), DFLT + '/projects': D()}
hook('shared', 'the path as it is written says which', SHARE, W2, WORK, env=CFG(WORK))
hook('shared-scrubbed', 'also without the variable', SHARE, W2, WORK, over=None)
hook('shared-default', 'and for the one that has the folder', SHARE, E)
hook('shared-real-path', 'the variable decides for the real path', SHARE, W2, env=CFG(WORK))
FAR = {**TWO_, WORK + '/projects': L('/srv/s'), PERS + '/projects': L('/srv/s'), '/srv/s': D()}
FAR_ = PATH_('/srv/s/-home-p/' + SID + '.jsonl')
hook('shared-elsewhere', 'a path in none of them, and nothing decides', FAR, 'several_accounts', payload=FAR_)
hook('shared-elsewhere-variable', 'here the variable does', FAR, P3, payload=FAR_, env=CFG(PERS))
hook('shared-elsewhere-one', 'or there is only one', {**DOCS, WORK + '/projects': L('/srv/s'), '/srv/s': D()}, W2, payload=FAR_, over=None)
# ~/.claude is switched under a running session
P_ = entry('personal', LG3, id=ID2)
PID_ = {'CLAUDE_PID': '7'}
NOW_ = {'processes': {'7': LIVE, '9': LIVE}}
hook('switch-before', '~/.claude still leads to the account that the session began on', {**SW, **record(hdir(ID1))}, WS, env=PID_, **NOW_)
hook('switch-after', 'and now to another: the usage in the payload can be that of the first', {**SW, **record(hdir(ID2))}, 'switched', env=PID_, **NOW_)
hook('switch-after-clear', 'the record keeps the old session id', {**SW, **record(hdir(ID2))}, 'switched', env=PID_, sid=SID2, **NOW_)
hook('switch-after-no-pid', 'without the pid the session id tells', {**SW, **record(hdir(ID2))}, 'switched', **NOW_)
hook('switch-pid-invalid', 'also when it is no number', {**SW, **record(hdir(ID2))}, 'switched', env={'CLAUDE_PID': 'x'}, **NOW_)
hook('switch-pid-first', 'the pid goes first', {**SW, hdir(ID2) + '/sessions/9.json': F(jd({'pid': 9, 'sessionId': SID, **LIVE}))}, WS, env=PID_, **NOW_)
hook('switch-both', 'a record in each', {**SW, **record(hdir(ID1)), **record(hdir(ID2))}, WS, env=PID_, **NOW_)
hook('switch-old-record', 'one that a process left does not count', {**SW, **record(hdir(ID2), start='T0')}, WS, env=PID_, **NOW_)
hook('switch-no-path', 'without a path too', {**SW, **record(hdir(ID2))}, 'switched', None, env=PID_, **NOW_)
hook('switch-variable', 'and with the variable set to ~/.claude', {**SW, **record(hdir(ID2))}, 'switched', env=CFG(DFLT, **PID_), **NOW_)
hook('switch-own-path', 'one that was started on the directory itself does not follow', {**SW, **record(hdir(ID2))}, P_, hdir(ID2), env=CFG(hdir(ID2), **PID_), **NOW_)
hook('switch-own-path-scrubbed', 'also without the variable', {**SW, **record(hdir(ID2))}, P_, hdir(ID2), env=PID_, over=None, **NOW_)
hook('switch-own-path-in-slot', 'and in the account that ~/.claude leads to', {**SW, **record(hdir(ID1))}, WS, hdir(ID1), env=PID_, over=None, **NOW_)
# settings that send the sessions elsewhere
TO_S = {**DEF, **AWAY(DFLT, '/srv/s'), '/srv/s': D()}
hook('redirected', 'the directory is only where the settings of an account lead', TO_S, 'redirected', '/srv/s', env=CFG('/srv/s'))
hook('redirected-scrubbed', 'also without the variable', TO_S, 'redirected', '/srv/s')
hook('redirected-old-path', 'and the account itself is not where its sessions are', TO_S, 'redirected')
hook('redirected-no-path', 'also without a path', TO_S, 'redirected', None)
hook('redirected-own-config', 'a directory that Claude Code was started on is an account', {**TO_S, '/srv/s/.claude.json': gconf(LG3)}, S_, '/srv/s', env=CFG('/srv/s'))
hook('redirected-to-other', 'so is one that has a name', {**TWO_, **AWAY(DFLT, WORK)}, W2, WORK, env=CFG(WORK))
hook('redirected-to-new', 'and here it has not been used itself', {**DEF, WORK: D(), **AWAY(DFLT, WORK)}, 'redirected', WORK, env=CFG(WORK))
