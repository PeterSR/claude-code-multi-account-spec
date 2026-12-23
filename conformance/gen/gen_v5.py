"""One place to look: evidence, detect and launchEnv (spec v0.5). Also brings the earlier tables up to date."""
import posixpath
import re
from gen_lib import *
import hashlib
from gen_v4 import *

# ----- earlier tables: a plain directory is listed when Claude Code has run on it, so these get a global config
LISTING = {'discover', 'select_accounts', 'homes', 'locate_session', 'sessions_for_all'}
CONFIGS = ('.claude.json', '.claude-custom-oauth.json', '.config.json')
EVIDENCE = CONFIGS + ('.claude-code-multi-account.json',)
NAME = re.compile(r'^[a-z0-9][a-z0-9_-]{0,31}$')


HOME_ID = re.compile(r'[/\\]' + N + r'[/\\]homes[/\\]h\.[0-9a-f]{12}$')


def link_target(w, path, t):
    if w.win:
        return t if t[1:2] == ':' else path.rsplit('\\', 1)[0] + '\\' + t
    return posixpath.normpath(posixpath.join(posixpath.dirname(path), t))


def follow(c, path):
    """The directory that path leads to, or None."""
    w, fs = W(c['platform']), c['fs']
    spelled = {k.lower(): k for k in fs} if c['caseInsensitive'] else {}
    for _ in range(45):
        path = spelled.get(path.lower(), path)
        e = fs.get(path)
        if e is None:
            return path if any(k.startswith(path + w.sep) for k in fs) else None
        if e['type'] == 'dir':
            return None if e.get('unreadable') else path
        if e['type'] == 'file':
            return None
        path = link_target(w, path, e['target'])
    return None


# these say what is found where nothing is, so what they expect changes instead
NOTHING = {'a2-discover-empty-home', 'a2-discover-missing-home', 'a2-homes-none'}


def bring_up_to_date(c):
    w, fs, home, res = W(c['platform']), c['fs'], c['home'], c['expect'].get('result', {})
    pre = home + w.sep + '.claude-'
    names = sorted({k[len(pre):].split(w.sep)[0] for k in fs if k.startswith(pre)})
    links = [fs[pre + n] for n in names if 'target' in fs.get(pre + n, {})]
    managed = {l['target'] for l in links if HOME_ID.search(l['target'])}
    given = set()
    for n in names:
        d = follow(c, pre + n)
        if d and NAME.match(n) and d not in managed and not any(d + w.sep + x in fs for x in EVIDENCE):
            fs[d + w.sep + '.claude.json'] = F('{}')
            given.add(d)
    listed = res.get('accounts') or res.get('homes') or []
    default = home + w.sep + '.claude'
    if c['id'] in NOTHING:
        listed.clear()
    elif listed and listed[0]['name'] == 'default' and not any(k == default or k.startswith((default + w.sep, default + '.json')) for k in fs):
        fs[default] = D()
    if c['op']['name'] == 'discover' and not c['env'].get('CLAUDE_CODE_CUSTOM_OAUTH_URL'):
        for a in listed:
            if a['name'] != 'default' and a['state'] == 'ok' and follow(c, a['configDir']) in given:
                a['hasGlobalConfig'] = True


for c in list(CASES.values()):
    if c['op']['name'] in LISTING:
        bring_up_to_date(c)
CASES['a2-discover-empty-home']['description'] = 'nothing there: nothing is listed'
CASES['a2-discover-missing-home']['description'] = 'home missing entirely: nothing is listed'
CASES['a2-homes-none']['description'] = 'nothing is listed where Claude Code has not been used'


# ----- what detect gives
def go_plain(unset=()):
    """The change that starts plain claude."""
    return {'set': {'CLAUDE_CODE_MULTI_ACCOUNT': 'default'}, 'unset': ['CLAUDE_CODE_MULTI_ACCOUNT_SOURCE', 'CLAUDE_CONFIG_DIR', 'CLAUDE_SECURESTORAGE_CONFIG_DIR']}


def go_dir(dir, name=None):
    """The change that starts Claude Code on a directory. A managed home and a custom directory have no name to give."""
    if name:
        return {'set': {'CLAUDE_CONFIG_DIR': dir, 'CLAUDE_CODE_MULTI_ACCOUNT': name}, 'unset': ['CLAUDE_CODE_MULTI_ACCOUNT_SOURCE', 'CLAUDE_SECURESTORAGE_CONFIG_DIR']}
    return {'set': {'CLAUDE_CONFIG_DIR': dir}, 'unset': ['CLAUDE_CODE_MULTI_ACCOUNT', 'CLAUDE_CODE_MULTI_ACCOUNT_SOURCE', 'CLAUDE_SECURESTORAGE_CONFIG_DIR']}


NONE = {'set': {}, 'unset': ['CLAUDE_SECURESTORAGE_CONFIG_DIR']}


def entry(name=None, login=None, plat='linux', id=None, dir=None, **k):
    """An account as detect gives it: default, plain, managed (with id) or custom (without a name)."""
    w = W(plat)
    kind = 'managed' if id else 'default' if name == 'default' else 'plain' if name else 'custom'
    dir = dir or (hdir(id, plat) if id else w('.claude') if name == 'default' else w('.claude-' + (name or '')))
    e = {'name': name, 'home': id, 'kind': kind, 'aliases': [name] if name and name != id else [], 'configDir': dir,
         'globalConfig': w('.claude.json') if name == 'default' and not id else w.j(dir, '.claude.json'), 'login': login, 'key': dir,
         'launchEnv': go_plain() if name == 'default' and not id else go_dir(dir, None if id else name)}
    return {**e, **k}


def gone(name, state, plat='linux', id=None, dir=None, **k):
    e = entry(name, plat=plat, id=id, dir=dir)
    return {**{x: e[x] for x in ('name', 'home', 'kind', 'configDir', 'key')}, 'state': state, **k}


SAME = object()


def redirected(to):
    return {'code': 'CONFIG_DIR_REDIRECTED', 'target': to}


REDIRECT = redirected('/srv/s')


def detect(id, desc, fs, accounts, current=SAME, unavailable=(), warnings=(), args=None, sec='A2 detect', complete=None, **kw):
    """current is the first account when left out."""
    if isinstance(accounts, dict):
        x = accounts
    else:
        x = ok({'accounts': list(accounts), 'current': (accounts[0] if accounts else None) if current is SAME else current,
                'unavailable': list(unavailable), 'complete': (not unavailable and 'CONFIG_DIR_MISSING' not in warnings) if complete is None else complete, 'warnings': list(warnings)})
    mk('a2-detect-' + id, desc, sec, op('detect', **(args or {})), x, fs=fs, **kw)


DEF = plain('default', LG1)
E = entry('default', LG1)
detect('one', 'one account in the normal place', DEF, [E])
detect('one-new-machine', 'Claude Code has started once and nobody has signed in', {wl('.claude.json'): F('{}')}, [entry('default')])
detect('one-directory-only', 'the directory alone is enough', {wl('.claude'): D()}, [entry('default')])
DOCS = {**DEF, **plain('work', LG2)}
detect('documented', 'a second account as the documentation shows', DOCS, [E, entry('work', LG2)])
detect('documented-and-managed', 'and one with a managed home', {**DOCS, **home(ID1, 'personal', 'me', login=LG3)},
       [E, entry('me', LG3, id=ID1, aliases=['me', 'personal']), entry('work', LG2)])
detect('own-place', 'a directory of its own: the standard one and the one this runs on', {**DEF, '/srv/cc/.claude.json': gconf(LG2)},
       [E, entry(None, LG2, dir='/srv/cc')], entry(None, LG2, dir='/srv/cc'), env={'CLAUDE_CONFIG_DIR': '/srv/cc'})
detect('nothing', 'Claude Code has not been used here', {}, err('CLAUDE_NOT_FOUND', wl('.claude')))
detect('no-home', 'not even a home directory', {}, err('CLAUDE_NOT_FOUND', wl('.claude')), nohome=True)
detect('only-other-tools', 'other tools alone are not Claude Code', {wl('.claude-mem', 'settings.json'): F('{}')}, err('CLAUDE_NOT_FOUND', wl('.claude')))
OTHERS = {wl('.claude-mem', 'settings.json'): F('{}'), wl('.claude-squad', 'state.json'): F('{}'), wl('.claude-backup', 'settings.json'): F('{}'),
          wl('.claude-backup', 'projects', '-home-p', 'x.jsonl'): F(''), wl('.claude-note'): F('x')}
detect('other-tools', 'the data of other tools and a copy of ~/.claude are no accounts', {**DEF, **OTHERS}, [E], warnings=['NOT_A_DIRECTORY'])
detect('empty-named', 'an empty directory is not listed', {**DEF, wl('.claude-work'): D()}, [E])

for i, f, evidence in (
        ('global-config', {'.claude.json': F('')}, True), ('custom-oauth', {'.claude-custom-oauth.json': F('{}')}, True), ('legacy', {'.config.json': F('{}')}, True),
        ('spec-file', {'.claude-code-multi-account.json': F('{"version":1}')}, True), ('spec-file-invalid', {'.claude-code-multi-account.json': F('{')}, True),
        ('spec-file-dir', {'.claude-code-multi-account.json': D()}, True),
        ('config-link', {'.claude.json': L('/srv/c.json')}, True), ('config-link-dangling', {'.claude.json': L('/mnt/gone.json')}, True), ('config-link-loop', {'.claude.json': L('.claude.json')}, True),
        ('config-link-to-dir', {'.claude.json': L('/srv')}, False), ('config-unreadable', {'.claude.json': F('', unreadable=True)}, True),
        ('config-dir', {'.claude.json': D()}, False), ('config-fifo', {'.claude.json': X()}, False), ('config-device', {'.claude.json': DEV()}, False),
        ('state-file', {'.claude-code-multi-account-state.json': F('{}')}, False), ('settings', {'settings.json': F('{}'), 'projects': D(), '.credentials.json': F('{}')}, False)):
    fs = {**DEF, '/srv/c.json': F('{}'), **{wl('.claude-work', k): v for k, v in f.items()}}
    e = entry('work', globalConfig=wl('.claude-work', '.config.json')) if i == 'legacy' else entry('work')
    detect('evidence-' + i, 'what makes a directory an account, without reading it', fs, [E, e] if evidence else [E])
detect('default-custom-oauth', 'the custom name counts without its variable', {wl('.claude-custom-oauth.json'): F('{}')}, [entry('default')])
detect('default-config-dangling', 'a link of the global config that leads nowhere counts', {wl('.claude.json'): L('/mnt/gone')}, [entry('default')])
detect('default-config-fifo', 'a FIFO does not and is not opened', {wl('.claude.json'): X()}, err('CLAUDE_NOT_FOUND', wl('.claude')))
detect('default-is-file', 'a file named ~/.claude is no account', {wl('.claude'): F('')}, err('CLAUDE_NOT_FOUND', wl('.claude')))
detect('default-is-file-beside-config', 'with a global config there is one', {wl('.claude'): F(''), wl('.claude.json'): gconf(LG1)}, [E], warnings=['NOT_A_DIRECTORY'])

# ~/.claude linked to a plain account
LINKED = {wl('.claude'): L(wl('.claude-work')), wl('.claude-work'): D(), wl('.claude.json'): gconf(LG1)}
ALIASES = ['default', 'work']
LW = entry('work', LG1, aliases=ALIASES, globalConfig=wl('.claude.json'), launchEnv=go_plain())
detect('linked', 'plain claude leaves nothing in the directory that ~/.claude leads to', LINKED, [LW], {**LW, 'configDir': wl('.claude')})
detect('linked-spec-file', 'the same with a spec file', {**LINKED, wl('.claude-work', '.' + N + '.json'): F(spec(pool='p'))}, [LW], {**LW, 'configDir': wl('.claude')})
detect('linked-own-config', 'with a global config of its own it has two logins', {**LINKED, wl('.claude-work', '.claude.json'): gconf(LG2)}, [entry('work', LG2, aliases=ALIASES)],
       {**LW, 'configDir': wl('.claude')})
detect('linked-own-config-of-other-name', 'whatever the name of the file', {**LINKED, wl('.claude-work', '.claude-custom-oauth.json'): F('{}')}, [entry('work', aliases=ALIASES)],
       {**LW, 'configDir': wl('.claude')})
detect('linked-config-dir', 'CLAUDE_CONFIG_DIR with its name does not find the login', LINKED, [entry('work', aliases=ALIASES, launchEnv=LW['launchEnv'], globalConfig=wl('.claude.json'), login=LG1)],
       entry('work', aliases=ALIASES), env={'CLAUDE_CONFIG_DIR': wl('.claude-work')})

# CLAUDE_CONFIG_DIR
INNER = {wl('.claude', '.claude.json'): gconf(LG1)}
DC = entry('default', LG1, globalConfig=wl('.claude', '.claude.json'), launchEnv=go_dir(wl('.claude'), 'default'))
detect('devcontainer', "CLAUDE_CONFIG_DIR is ~/.claude, as in Anthropic's development container", INNER, [DC], env={'CLAUDE_CONFIG_DIR': wl('.claude')})
detect('devcontainer-two-logins', 'the login in use is the one that is given', {**INNER, **DEF, wl('.claude.json'): gconf(LG2)}, [DC], env={'CLAUDE_CONFIG_DIR': wl('.claude')})
detect('devcontainer-linked', 'the same when ~/.claude is a link to a plain account',
       {wl('.claude'): L(wl('.claude-work')), wl('.claude-work', '.claude.json'): gconf(LG1)},
       [entry('work', LG1, aliases=ALIASES, globalConfig=wl('.claude', '.claude.json'), launchEnv=go_dir(wl('.claude'), 'work'))],
       entry('work', LG1, aliases=ALIASES, configDir=wl('.claude'), globalConfig=wl('.claude', '.claude.json'), launchEnv=go_dir(wl('.claude'), 'work')),
       env={'CLAUDE_CONFIG_DIR': wl('.claude')})
detect('config-dir-new', 'a new account that this runs on is there without evidence', {**DEF, wl('.claude-new'): D()}, [E, entry('new')], entry('new'), env={'CLAUDE_CONFIG_DIR': wl('.claude-new')})
detect('config-dir-named', 'the account this runs on is not listed twice', DOCS, [E, entry('work', LG2)], entry('work', LG2), env={'CLAUDE_CONFIG_DIR': wl('.claude-work')})
V = wl('.claude-work') + '//'
detect('config-dir-not-normalised', 'the value stays as given and the key does not', DOCS, [E, entry('work', LG2)],
       entry('work', LG2, configDir=V, launchEnv=go_dir(V, 'work')), env={'CLAUDE_CONFIG_DIR': V})
detect('config-dir-link', 'another path to an account is that account', {**DOCS, '/srv/w': L(wl('.claude-work'))}, [E, entry('work', LG2)],
       entry('work', LG2, configDir='/srv/w', globalConfig='/srv/w/.claude.json', launchEnv=go_dir('/srv/w', 'work')), env={'CLAUDE_CONFIG_DIR': '/srv/w'})
detect('config-dir-alias', 'the link of a managed home', home(ID1, 'work', login=LG1), [entry('work', LG1, id=ID1)],
       entry('work', LG1, id=ID1, configDir=wl('.claude-work'), globalConfig=wl('.claude-work', '.claude.json'), launchEnv=go_dir(wl('.claude-work'))),
       env={'CLAUDE_CONFIG_DIR': wl('.claude-work')})
detect('config-dir-unnamed-home', 'a managed home without a name', {**DEF, **home(ID1, login=LG2)}, [E, entry(ID1, LG2, id=ID1)], entry(ID1, LG2, id=ID1), env={'CLAUDE_CONFIG_DIR': hdir(ID1)})
detect('config-dir-custom-empty', 'a custom directory needs no evidence either', {**DEF, '/srv/cc': D()}, [E, entry(dir='/srv/cc')], entry(dir='/srv/cc'), env={'CLAUDE_CONFIG_DIR': '/srv/cc'})
for i, v in (('missing', '/srv/gone'), ('relative', 'srv/cc'), ('dangling', '/srv/l'), ('loop', '/srv/loop'), ('file', '/srv/f'), ('under-file', '/srv/f/x')):
    detect('config-dir-' + i, 'CLAUDE_CONFIG_DIR names no directory', {**DEF, '/srv/l': L('/mnt/x'), '/srv/loop': L('/srv/loop'), '/srv/f': F('')}, [E], None, warnings=['CONFIG_DIR_MISSING'], env={'CLAUDE_CONFIG_DIR': v})
detect('config-dir-empty', 'an empty CLAUDE_CONFIG_DIR is unset', DEF, [E], env={'CLAUDE_CONFIG_DIR': ''})
detect('config-dir-missing-alone', 'nothing but a CLAUDE_CONFIG_DIR that is not there', {}, err('CLAUDE_NOT_FOUND', wl('.claude')), env={'CLAUDE_CONFIG_DIR': '/srv/gone'})
detect('config-dir-closed', 'a directory that cannot be looked into is current and unavailable', {**DEF, '/srv/cc': D(unreadable=True)}, [E], entry(dir='/srv/cc'),
       [gone(None, 'unreadable', dir='/srv/cc')], env={'CLAUDE_CONFIG_DIR': '/srv/cc'})
detect('config-dir-behind-closed', 'nor when its parent cannot', {**DEF, '/srv': D(unreadable=True)}, [E], entry(dir='/srv/cc'),
       [gone(None, 'unreadable', dir='/srv/cc')], env={'CLAUDE_CONFIG_DIR': '/srv/cc'})
detect('config-dir-closed-named', 'a named one keeps its name', {**DEF, wl('.claude-work'): D(unreadable=True)}, [E], entry('work', launchEnv=go_dir(wl('.claude-work'))),
       [gone('work', 'unreadable')], env={'CLAUDE_CONFIG_DIR': wl('.claude-work')})
detect('config-dir-custom-by-case', 'a directory whose name has upper case', {**DEF, wl('.claude-clientA', '.claude.json'): gconf(LG2)}, [E, entry(None, LG2, dir=wl('.claude-clientA'))],
       entry(None, LG2, dir=wl('.claude-clientA')), env={'CLAUDE_CONFIG_DIR': wl('.claude-clientA')})
detect('stale-name', 'CLAUDE_CODE_MULTI_ACCOUNT is not looked at', DEF, [E], env={'CLAUDE_CODE_MULTI_ACCOUNT': 'gone'})
WC = wd('.claude-WORK')
detect('config-dir-other-case', 'another spelling on a case-insensitive file system', plain('work', LG2, 'darwin'), [entry('work', LG2, 'darwin')],
       entry('work', LG2, 'darwin', configDir=WC, globalConfig=WC + '/.claude.json', launchEnv=go_dir(WC, 'work')), env={'CLAUDE_CONFIG_DIR': WC}, plat='darwin')

# names
detect('only-named', 'only named accounts: plain claude has not been used', plain('work', LG2), [entry('work', LG2)], None)
detect('unnamed-home', 'a managed home without a name comes after the others', {**DOCS, **home(ID1, login=LG3)}, [E, entry('work', LG2), entry(ID1, LG3, id=ID1)])
detect('upper-case', 'a name with upper case letters is no name', {**DOCS, wl('.claude-clientA', '.claude.json'): gconf(LG3), wl('.claude-Empty'): D()},
       [E, entry('work', LG2), entry(None, LG3, dir=wl('.claude-clientA'))])
detect('unusable-names', 'any other name gives a warning', {**DEF, wl('.claude-work.bak', '.claude.json'): F('{}'), wl('.claude-' + 'a' * 33, '.claude.json'): F('{}'), wl('.claude-empty.bak'): D()},
       [E], warnings=['NAME_NOT_USABLE', 'NAME_NOT_USABLE'])
detect('unusable-name-of-known', 'a link with such a name to an account that is listed says nothing', {**DOCS, wl('.claude-Work'): L(wl('.claude-work')), wl('.claude-w.2'): L(wl('.claude-work'))},
       [E, entry('work', LG2)])

# what cannot be looked into
detect('dangling', 'the drive of an account is not there', {**DEF, wl('.claude-work'): L('/mnt/work')}, [E], unavailable=[gone('work', 'dangling', key='/mnt/work')])
detect('dangling-home', 'nor a managed home', {**DEF, wl('.claude-work'): L(hdir(ID1))}, [E], unavailable=[gone('work', 'dangling', id=ID1)])
detect('dangling-default', 'nor ~/.claude', {wl('.claude'): L('/mnt/c')}, [], None, [gone('default', 'dangling', key='/mnt/c')])
detect('dangling-default-with-config', 'it is still what claude runs on', {wl('.claude'): L('/mnt/c'), wl('.claude.json'): gconf(LG1)}, [], entry('default', LG1, key='/mnt/c'),
       [gone('default', 'dangling', key='/mnt/c')])
detect('closed', 'a directory without permissions', {**DEF, wl('.claude-mem'): D(unreadable=True)}, [E], unavailable=[gone('mem', 'unreadable')])
detect('closed-default', 'also ~/.claude', {wl('.claude'): D(unreadable=True), wl('.claude.json'): gconf(LG1)}, [], E, [gone('default', 'unreadable')])
detect('closed-homes', 'managed homes with and without a name', {**DEF, wl('.claude-work'): L(hdir(ID1)), hdir(ID1): D(unreadable=True), hdir(ID2): D(unreadable=True)}, [E],
       unavailable=[gone('work', 'unreadable', id=ID1), gone(ID2, 'unreadable', id=ID2)])
detect('closed-upper-case', 'a custom one too, others are left out', {**DEF, wl('.claude-clientA'): D(unreadable=True), wl('.claude-x.bak'): D(unreadable=True)}, [E],
       unavailable=[gone(None, 'unreadable', dir=wl('.claude-clientA'))])
detect('loop', 'a link to itself', {**DEF, wl('.claude-work'): L(wl('.claude-work'))}, [E], unavailable=[gone('work', 'dangling')])
detect('conflict', 'one name for two directories', {**home(ID1, 'work', plat='darwin', login=LG1), **plain('work', LG2, 'darwin')}, [entry(ID1, LG1, 'darwin', id=ID1)], None,
       [gone('work', 'conflict', 'darwin')], plat='darwin')
detect('homes-closed', 'the homes directory cannot be read', {**DEF, DATA['linux'] + '/homes': D(unreadable=True)}, [E], warnings=['LISTING_FAILED'], complete=False)
detect('home-closed', 'the home directory cannot be read', {wl(): D(unreadable=True)}, err('IO_ERROR', wl()))
detect('cwd-gone', 'the working directory does not matter', DEF, [E], cwd=GONE)

# the slot
SLOT = {wl('.claude'): L(hdir(ID1)), wl('.claude.json'): L(hdir(ID1) + '/.claude.json')}
WS = entry('work', LG1, id=ID1, aliases=ALIASES)
detect('slot', 'the account in the slot by its own path', {**home(ID1, 'work', login=LG1), **SLOT}, [WS])
detect('slot-unnamed', 'one without another name is default', {**home(ID1, login=LG1), **SLOT}, [entry('default', LG1, id=ID1)])
detect('slot-new', 'its global config is not there yet', {**home(ID1, 'work'), **SLOT}, [{**WS, 'login': None}])
PLAIN_SLOT = {**plain('work', LG1), wl('.claude'): L(wl('.claude-work')), wl('.claude.json'): L(wl('.claude-work', '.claude.json'))}
detect('slot-plain', 'a plain account in the slot', PLAIN_SLOT, [entry('work', LG1, aliases=ALIASES)])

# settings
def redirect(to, *dir):
    return {wl(*dir, 'settings.json'): F(jd({'env': {'CLAUDE_CONFIG_DIR': to}}))}


detect('redirected', 'the settings of an account send its sessions elsewhere', {**DOCS, **redirect('/srv/s', '.claude-work')}, [E, entry('work', LG2)], warnings=[REDIRECT])
detect('redirected-to-itself', 'to itself is nothing to tell', {**DOCS, **redirect(wl('.claude-work') + '/', '.claude-work')}, [E, entry('work', LG2)])
detect('redirected-empty', 'nor is an empty value', {**DOCS, **redirect('', '.claude-work')}, [E, entry('work', LG2)])
detect('no-logins', 'without the logins no file is read', {**DOCS, **redirect('/srv/s', '.claude-work')}, [entry('default'), entry('work')], args={'logins': False})

# keys and Windows
detect('home-is-link', 'the home directory is itself a link', {'/data/p': D(), '/home/q': L('/data/p'), '/data/p/.claude.json': gconf(LG1), '/data/p/.claude-work/.claude.json': gconf(LG2)},
       [entry('default', LG1, configDir='/home/q/.claude', globalConfig='/home/q/.claude.json', key='/data/p/.claude'),
        entry('work', LG2, dir='/home/q/.claude-work', key='/data/p/.claude-work')], home='/home/q', nohome=True)
detect('win32', 'on Windows, with a junction', {**plain('default', LG1, 'win32'), 'D:\\cc\\.claude.json': gconf(LG2), ww('.claude-work'): J('D:\\cc')},
       [entry('default', LG1, 'win32'), entry('work', LG2, 'win32', key='D:\\cc')], plat='win32')


# ----- the earlier cases of selectAccounts: an account is described as detect does
def names_of(c, dir):
    pre = W(c['platform'])('.claude')
    found = {k.split(W(c['platform']).sep)[3] for k in c['fs'] if k.startswith(pre) and not k.startswith(pre + '.')}
    return sorted(n.removeprefix('.claude').removeprefix('-') or 'default' for n in found if follow(c, W(c['platform'])(n)) == dir)


for c in CASES.values():
    if c['op']['name'] == 'select_accounts' and 'result' in c['expect']:
        for a in c['expect']['result']['accounts']:
            dir = follow(c, a['configDir']) or a['configDir']
            plain_claude = a['name'] == 'default'
            a.update(kind='managed' if a['home'] else 'default' if plain_claude else 'plain', aliases=names_of(c, dir) or (['default'] if plain_claude else []), key=dir,
                     launchEnv=go_plain() if plain_claude else go_dir(a['configDir'], None if a['home'] else a['name']))


# ----- configDirKey
def key(id, desc, dir, x, fs=None, plat='linux', **kw):
    mk('a2-key-' + id, desc, 'A2 Keys', op('config_dir_key', dir=dir), ok({'key': x}) if isinstance(x, str) else x, fs=fs, plat=plat, **kw)


key('directory', 'a directory', wl('.claude'), wl('.claude'), DEF)
key('alias', 'links are followed', wl('.claude-work'), hdir(ID1), home(ID1, 'work'))
key('normalised', 'the path is normalised', '/srv//x/../cc/', '/srv/cc', {'/srv/cc': D()})
key('missing', 'a missing directory', '/srv/gone', '/srv/gone', {'/srv': D()})
key('missing-below-link', 'the real path of what is there, and the rest', '/l/a/b', '/srv/a/b', {'/srv': D(), '/l': L('/srv')})
key('dangling', 'a link to a missing directory has the key of that directory', '/l', '/mnt/x', {'/l': L('/mnt/x')})
key('dangling-relative', 'also with a relative target below a link', '/k/l', '/srv/x', {'/srv/l': L('x'), '/k': L('/srv')})
key('loop', 'links that lead nowhere', '/a', '/a', {'/a': L('/b'), '/b': L('/a')})
key('closed-parent', 'a parent that cannot be looked into', '/srv/x/y', '/srv/x/y', {'/srv': D(unreadable=True)})
key('root', 'the root', '/', '/')
key('case', 'the spelling is that of the file system', wd('.CLAUDE'), wd('.claude'), {wd('.claude'): D()}, 'darwin')
key('case-missing', 'and that of the caller for what is missing', wd('.CLAUDE-X'), wd('.CLAUDE-X'), {}, 'darwin')
key('junction', 'a junction is followed', ww('.claude-work'), 'D:\\cc', {'D:\\cc': D(), ww('.claude-work'): J('D:\\cc')}, 'win32')
key('junction-missing-drive', 'to a drive that is not there', ww('.claude-work'), 'E:\\cc', {ww('.claude-work'): J('E:\\cc')}, 'win32')
key('relative', 'a relative path', 'srv/cc', err('INVALID_ENTRY', None))
key('empty', 'nothing', '', err('INVALID_ENTRY', None))
key('drive-relative', 'a path on whichever drive', '\\cc', err('INVALID_ENTRY', None), plat='win32')


# ----- launchEnv
def start(id, desc, account, source, change, fs, candidates=None, warnings=(), over=(), **kw):
    if candidates is None:
        candidates = [account] if account else []
    mk('b1-launch-' + id, desc, 'B1 launchEnv', op('launch_env'),
       ok({**change, 'account': account, 'source': source, 'candidates': candidates, 'warnings': list(warnings), 'overriddenBy': list(over)}) if account != 'error' else source, fs=fs, **kw)


def fails(id, desc, x, fs, **kw):
    start(id, desc, 'error', x, None, fs, **kw)


def env(**k):
    return {'CLAUDE_CONFIG_DIR' if a == 'dir' else 'CLAUDE_CODE_MULTI_ACCOUNT' if a == 'name' else 'CLAUDE_CODE_MULTI_ACCOUNT_SOURCE' if a == 'by' else a: b for a, b in k.items()}


CW = wl('proj')
MARK = CW + '/.' + N


def marker(text):
    return {MARK: F(text + '\n')}


GO_WORK = go_dir(wl('.claude-work'), 'work')
# an error of resolve
fails('error-conflict', 'the variables disagree', err('ENV_CONFLICT', None), DOCS, env=env(name='work', dir=wl('.claude')))
fails('error-stale-name', 'the account that was asked for is gone', err('ACCOUNT_NOT_FOUND', wl('.claude-work')), DEF, env=env(name='work'))
fails('error-marker', 'a marker for an account that is not there', err('ACCOUNT_NOT_FOUND', MARK), {**DEF, **marker('work')}, cwd=CW)
# CLAUDE_CONFIG_DIR
start('config-dir', 'CLAUDE_CONFIG_DIR is set: nothing to change', 'work', 'config-dir', NONE, DOCS, env=env(dir=wl('.claude-work')))
start('config-dir-secure-storage', 'but the variable that would take the login from another directory goes', 'work', 'config-dir', NONE, DOCS,
      env=env(dir=wl('.claude-work'), CLAUDE_SECURESTORAGE_CONFIG_DIR='/x'))
start('config-dir-custom', 'a directory of its own has no name', None, 'config-dir', NONE, {'/srv/cc/.claude.json': gconf(LG1)}, env=env(dir='/srv/cc'), warnings=['NON_CANONICAL_CONFIG_DIR'])
start('config-dir-devcontainer', 'and ~/.claude is default', 'default', 'config-dir', NONE, INNER, env=env(dir=wl('.claude')), warnings=['NON_CANONICAL_CONFIG_DIR'])
# the slot
SLOTTED = {**home(ID1, 'work', login=LG1), **SLOT}
start('slot', 'the account in the slot by its own path', 'work', 'default', go_dir(hdir(ID1)), SLOTTED, ['default'])
start('slot-by-name', 'also when default is asked for', 'work', 'env', go_dir(hdir(ID1)), SLOTTED, ['default'], env=env(name='default'))
start('slot-by-marker', 'by a marker too', 'work', 'marker-file', go_dir(hdir(ID1)), {**SLOTTED, **marker('default')}, ['default'], cwd=CW)
start('slot-unnamed', 'a home without another name', 'default', 'default', go_dir(hdir(ID1)), {**home(ID1, login=LG1), **SLOT})
start('slot-plain', 'a plain account in the slot', 'work', 'default', GO_WORK, PLAIN_SLOT, ['default'])
# a name, a marker, a claim
start('name', 'CLAUDE_CODE_MULTI_ACCOUNT', 'work', 'env', GO_WORK, DOCS, env=env(name='work'))
start('name-default', 'default by name', 'default', 'env', go_plain(), DOCS, env=env(name='default'))
start('name-empty-directory', 'a new account that is not listed yet', 'work', 'env', GO_WORK, {**DEF, wl('.claude-work'): D()}, env=env(name='work'))
start('name-alias', 'the name that was asked for, since macOS keeps a login per path', 'work', 'env', go_dir(wd('.claude-work'), 'work'),
      {**plain('work', LG1, 'darwin'), wd('.claude-abc'): L(wd('.claude-work'))}, env=env(name='work'), plat='darwin')
start('name-managed', 'a managed home', 'work', 'env', go_dir(hdir(ID1)), {**DEF, **home(ID1, 'work', login=LG2)}, env=env(name='work'))
start('marker', 'a marker', 'work', 'marker-file', GO_WORK, {**DOCS, **marker('work')}, cwd=CW)
start('marker-list', 'a list starts the first, and says that there was a choice', 'work', 'marker-file', GO_WORK, {**DOCS, **marker('work, default')}, ['work', 'default'], cwd=CW)
start('claim', 'a claim', 'work', 'claim', GO_WORK, {**DEF, **plain('work', LG2, spec={'directories': ['~/proj']}), CW: D()}, cwd=CW)
start('claim-managed', 'of a managed home', 'work', 'claim', go_dir(hdir(ID1)), {**DEF, **home(ID1, 'work', login=LG2, spec={'directories': ['~/proj']}), CW: D()}, cwd=CW)
start('claim-default', 'of default', 'default', 'claim', go_plain(), {**DEF, wl('.claude', '.' + N + '.json'): F(spec(directories=['~/proj'])), CW: D()}, cwd=CW)
LCLAIM = {**LINKED, wl('.claude-work', '.' + N + '.json'): F(spec(directories=['~/proj'], pool='team')), CW: D()}
start('linked-claim', 'an account that only plain claude has used is started as plain claude', 'work', 'claim', go_plain(), LCLAIM, cwd=CW)
start('linked-name', 'the same by name', 'work', 'env', go_plain(), LINKED, env=env(name='work'))
start('linked-pool', 'and from a pool', 'work', 'marker-file', go_plain(), {**LCLAIM, **marker('@team')}, cwd=CW)
start('linked-nothing', 'and when nothing decides', 'work', 'default', NONE, LINKED, ['default'])
start('linked-own-config', 'one with a global config of its own is started by its path', 'work', 'claim', GO_WORK, {**LCLAIM, wl('.claude-work', '.claude.json'): gconf(LG2)}, cwd=CW)


# a pool
def lim(*names, model=None):
    return {wl('.claude-' + n, '.' + N + '-state.json'): F(jd({'version': 1, 'limits': [{'window': 'five_hour', 'model': model, 'until': '2026-10-06T15:00:00Z', 'reason': 'usage_limit'}]})) for n in names}


POOL = {**DEF, **plain('work', spec={'pool': 'team', 'priority': 2}), **plain('job', spec={'pool': 'team', 'priority': 1}), **marker('@team')}
GO_JOB = go_dir(wl('.claude-job'), 'job')
start('pool', 'the member that pick gives', 'work', 'marker-file', GO_WORK, POOL, ['work', 'job'], cwd=CW)
start('pool-limited', 'the next when the first is limited', 'job', 'marker-file', GO_JOB, {**POOL, **lim('work')}, ['work', 'job'], cwd=CW)
start('pool-all-limited', 'the first when all are', 'work', 'marker-file', GO_WORK, {**POOL, **lim('work', 'job')}, ['work', 'job'], cwd=CW)
OTHER = {**POOL, **plain('work', LG2, spec={'pool': 'team', 'priority': 2, 'login': LG1})}
start('pool-other-login', 'a member with another login than recorded is left out', 'job', 'marker-file', GO_JOB, OTHER, ['work', 'job'], cwd=CW)
start('pool-other-login-and-limited', 'also when the rest are limited', 'job', 'marker-file', GO_JOB, {**OTHER, **lim('job')}, ['work', 'job'], cwd=CW)
fails('pool-only-other-login', 'no member can be used', err('ACCOUNT_NOT_FOUND', MARK), {**DEF, **plain('work', LG2, spec={'pool': 'team', 'login': LG1}), **marker('@team')}, cwd=CW)
fails('pool-empty', 'a pool without members', err('ACCOUNT_NOT_FOUND', MARK), {**DEF, **marker('@team')}, cwd=CW)
fails('pool-invalid-spec', 'a member list that cannot be read', err('SPEC_FILE_INVALID', wl('.claude-job', '.' + N + '.json')), {**POOL, wl('.claude-job', '.' + N + '.json'): F('{')}, cwd=CW)
start('pool-default', 'default can be a member', 'default', 'marker-file', go_plain(), {**DEF, wl('.claude', '.' + N + '.json'): F(spec(pool='team')), **marker('@team')}, cwd=CW)
start('pool-managed', 'and a managed home', 'work', 'marker-file', go_dir(hdir(ID1)), {**DEF, **home(ID1, 'work', spec={'pool': 'team'}), **marker('@team')}, cwd=CW)
# nothing
start('nothing', 'nothing decides: nothing to change', 'default', 'default', NONE, DOCS)
start('nothing-new-machine', 'nor on a machine where Claude Code has not run', 'default', 'default', NONE, {})
start('nothing-empty-variables', 'empty variables are unset', 'default', 'default', NONE, DEF, env=env(dir='', name=''), warnings=['EMPTY_ENV', 'EMPTY_ENV'])
start('nothing-default-unused', 'there are only named accounts', 'default', 'default', NONE, plain('work', LG2), warnings=['DEFAULT_UNUSED'])
start('nothing-other-tools', 'other tools do not make it so', 'default', 'default', NONE, {wl('.claude-mem'): D()})
start('nothing-missing-drive', 'the drive of an account that claims the directory is missing', 'default', 'default', NONE, {**DEF, wl('.claude-work'): L('/mnt/work'), CW: D()}, cwd=CW,
      warnings=[{'code': 'ACCOUNT_UNAVAILABLE', 'state': 'unreadable'}])
start('nothing-closed-directory', 'a directory of another tool without permissions stops nothing', 'default', 'default', NONE, {**DEF, wl('.claude-mem'): D(unreadable=True)}, warnings=[{'code': 'ACCOUNT_UNAVAILABLE', 'state': 'unreadable'}])
start('name-missing-drive', 'no warning when the environment decides', 'default', 'env', go_plain(), {**DEF, wl('.claude-work'): L('/mnt/work')}, env=env(name='default'))
start('overridden', 'what still replaces the login', 'default', 'default', NONE, DEF, env=env(ANTHROPIC_API_KEY='k', CLAUDE_SECURESTORAGE_CONFIG_DIR='/x'), over=['ANTHROPIC_API_KEY'])
start('redirected', 'the settings of the account send its sessions elsewhere', 'work', 'env', GO_WORK, {**DOCS, **redirect('/srv/s', '.claude-work')}, env=env(name='work'), warnings=[REDIRECT])
# a hook's variables
HOOK = env(dir=wl('.claude-job'), name='job', by='hook')
IGN = {'opts': {'ignoreHookEnv': True}}
HOOKED = {**DOCS, **plain('job', LG3)}


def cleared(change):
    """Without what the hook set."""
    return {**change, 'unset': sorted(set(change['unset']) | {'CLAUDE_CONFIG_DIR', 'CLAUDE_CODE_MULTI_ACCOUNT', 'CLAUDE_CODE_MULTI_ACCOUNT_SOURCE'} - set(change['set']))}


start('hook-kept', 'without the option they decide', 'job', 'config-dir', NONE, HOOKED, env=HOOK)
start('hook-nothing', 'the child does not inherit them', 'default', 'default', cleared(NONE), HOOKED, env=HOOK, **IGN)
start('hook-marker', 'an account sets them again', 'work', 'marker-file', cleared(GO_WORK), {**HOOKED, **marker('work')}, env=HOOK, cwd=CW, **IGN)
start('hook-slot', 'in the slot', 'work', 'default', cleared(go_dir(hdir(ID1))), {**SLOTTED, **plain('job', LG3)}, ['default'], env=HOOK, **IGN)
start('hook-pool', 'from a pool', 'work', 'marker-file', cleared(GO_WORK), POOL, ['work', 'job'], env=HOOK, cwd=CW, **IGN)
start('hook-not-set', 'variables that somebody else set are kept', 'job', 'config-dir', NONE, HOOKED, env=env(dir=wl('.claude-job'), name='job'), **IGN)
# where it runs
start('cwd-gone', 'a deleted working directory with one account', 'default', 'default', NONE, {**DEF, **OTHERS}, cwd=GONE, warnings=['CWD_UNAVAILABLE'])
start('cwd-gone-env', 'the environment still decides', 'work', 'env', GO_WORK, DOCS, cwd=GONE, env=env(name='work'))
fails('cwd-gone-two', 'with two accounts it is not known which', err('CWD_UNAVAILABLE', None), DOCS, cwd=GONE)
fails('home-closed', 'the home directory cannot be read, so nor can the claims', err('IO_ERROR', wl()), {wl(): D(unreadable=True)}, cwd='/srv')
start('home-closed-config-dir', 'they are not needed here', None, 'config-dir', NONE, {wl(): D(unreadable=True), '/srv/cc/.claude.json': F('{}')}, cwd='/srv', env=env(dir='/srv/cc'),
      warnings=['NON_CANONICAL_CONFIG_DIR'])
start('win32', 'on Windows', 'work', 'claim', go_dir(ww('.claude-work'), 'work'), {**plain('work', LG1, 'win32', {'directories': ['~\\proj']}), ww('proj'): D()}, cwd=ww('proj'), plat='win32')


# ----- resolve
def res(id, desc, fs, over, **kw):
    """A result of resolve that ends at default."""
    r = {'account': 'default', 'home': None, 'pool': None, 'configDir': wl('.claude'), 'canonical': True, 'reason': None, 'source': 'default', 'matchedPath': None, 'exists': True, 'aliasOf': None,
         'candidates': ['default'], 'applied': True, 'globalConfig': wl('.claude.json'), 'launchEnv': go_plain(), 'overriddenBy': [], 'ignoredMarkers': [], 'warnings': []}
    mk('a4-' + id, desc, 'A4 Resolution', op('resolve'), ok({**r, **over}), fs=fs, **kw)


res('cwd-gone', 'a deleted working directory with one account', DEF, {'warnings': ['CWD_UNAVAILABLE']}, cwd=GONE)
mk('a4-cwd-gone-two-accounts', 'with two it is an error', 'A4 Resolution', op('resolve'), err('CWD_UNAVAILABLE', None), fs=DOCS, cwd=GONE)
res('cwd-gone-env', 'unless the environment decides', DOCS, {'source': 'env'}, cwd=GONE, env=env(name='default'))
res('closed-directory', 'a directory of another tool without permissions stops nothing', {**DEF, wl('.claude-mem'): D(unreadable=True)}, {})
res('closed-homes', 'nor do managed homes', {**DEF, wl('.claude-work'): L(hdir(ID1)), hdir(ID1): D(unreadable=True), hdir(ID2): D(unreadable=True)}, {})
res('redirected', 'the settings send the sessions elsewhere', {**DEF, **redirect('/srv/s', '.claude')}, {'warnings': [REDIRECT]})
mk('a4-closed-account-by-name', 'an account without permissions by name', 'A4 Resolution', op('resolve'), err('ACCOUNT_UNAVAILABLE', wl('.claude-work')), fs={wl('.claude-work'): D(unreadable=True)}, env=env(name='work'))

mk('a4-redirected-foreign', 'also those of a foreign directory', 'A4 Resolution', op('resolve'),
   ok({'account': None, 'home': None, 'pool': None, 'configDir': '/srv/cc', 'canonical': False, 'reason': 'foreign', 'source': 'config-dir', 'matchedPath': None, 'exists': True, 'aliasOf': None,
       'candidates': [], 'applied': True, 'globalConfig': '/srv/cc/.claude.json', 'launchEnv': None, 'overriddenBy': [], 'ignoredMarkers': [], 'warnings': [redirected('relative'), 'NON_CANONICAL_CONFIG_DIR']}),
   fs={'/srv/cc/settings.json': F(jd({'env': {'CLAUDE_CONFIG_DIR': 'relative'}}))}, env=env(dir='/srv/cc'))
mk('a4-map-closed-home', 'a managed home without a name that cannot be looked into', 'A4 step 1', op('map_config_dir', value=hdir(ID1)),
   ok({'account': None, 'canonical': False, 'reason': 'foreign', 'warnings': ['NON_CANONICAL_CONFIG_DIR']}), fs={hdir(ID1): D(unreadable=True)})


# ----- applyEnv
def apply(id, desc, e, change, x, plat='linux'):
    mk('b1-apply-env-' + id, desc, 'B1 applyEnv', op('apply_env', env=e, change=change), ok({'env': x}), plat=plat)


apply('set-and-unset', 'one variable goes, one is replaced and one is new', {'A': '1', 'B': '2', 'C': '3'}, {'set': {'B': 'x', 'D': 'y'}, 'unset': ['A', 'Z']}, {'B': 'x', 'C': '3', 'D': 'y'})
apply('nothing', 'an empty change', {'A': '', 'B': 'x=y'}, {'set': {}, 'unset': []}, {'A': '', 'B': 'x=y'})
apply('case', 'names are compared exactly', {'path': '1'}, {'set': {'PATH': '2'}, 'unset': ['Path']}, {'path': '1', 'PATH': '2'})
apply('set-wins', 'a name in both is set', {'A': '1'}, {'set': {'A': '2'}, 'unset': ['A']}, {'A': '2'})
apply('win32', 'and without case on Windows', {'Path': '1', 'claude_config_dir': 'x', 'Other': '3'}, {'set': {'PATH': '2'}, 'unset': ['CLAUDE_CONFIG_DIR']}, {'PATH': '2', 'Other': '3'}, 'win32')

# ----- listing
found('a2-discover-evidence', 'other tools are not listed', {**plain('default'), **OTHERS, wl('.claude-new'): D(), wl('.claude-work', '.claude.json'): F('{}')}, acc('work', hasG=True), warnings=['NOT_A_DIRECTORY'])
found('a2-discover-names-not-usable', 'directories that Claude Code has run on and whose names do not fit',
      {**plain('default'), wl('.claude-clientA', '.claude.json'): F('{}'), wl('.claude-work.bak', '.claude.json'): F('{}'), wl('.claude-x.y'): D()}, warnings=['NAME_NOT_USABLE', 'NAME_NOT_USABLE'])
found('a2-discover-closed', 'a directory without permissions is listed with its state', {**plain('default'), wl('.claude-mem'): D(unreadable=True)}, acc('mem', state='unreadable'))
found('a2-discover-one-name-counts', 'the evidence belongs to the directory and not to a name', {**plain('default'), '/srv/w/.config.json': F('{}'), wl('.claude-abc'): L('/srv/w'), wl('.claude-work'): L('/srv/w')},
      acc('abc', hasG=True), acc('work', hasG=True, aliasOf='abc'))
REDIRECTED = acc('work', hasG=True)
REDIRECTED['warnings'] = [REDIRECT]
found('a2-discover-redirected', 'a warning at the account', {**plain('default'), wl('.claude-work', '.claude.json'): F('{}'), **redirect('/srv/s', '.claude-work')}, REDIRECTED)
mk('a2-discover-default-dangling', 'a dangling ~/.claude has that state', 'A2 Discovery', op('discover'), ok({'accounts': [acc('default', state='dangling')], 'conflicts': [], 'warnings': []}),
   fs={wl('.claude'): L('/mnt/c')})
mk('a2-discover-linked-default', '~/.claude leads to it: it counts, with the global config of plain claude', 'A2 Discovery', op('discover'),
   ok({'accounts': [acc('default', hasG=True, aliasOf='work'), acc('work', hasG=True)], 'conflicts': [], 'warnings': []}), fs=LINKED)
homes('a2-homes-evidence', 'only what has been used, and what cannot be looked into', {**DEF, wl('.claude-mem'): D(), wl('.claude-work'): D(unreadable=True), hdir(ID1): D(unreadable=True)},
      hm('default', login=LG1), hm('work', state='unreadable'), hm(ID1, id=ID1, aliases=[], state='unreadable'))


def select(id, desc, fs, names, x, args=None, **kw):
    mk('b1-select-accounts-' + id, desc, 'B1 selectAccounts', op('select_accounts', **({} if names is None else {'names': names}), **(args or {})), ok({'accounts': x}) if isinstance(x, list) else x, fs=fs, **kw)


select('evidence', 'other tools are left out', {**DOCS, **OTHERS}, None, [E, entry('work', LG2)])
select('new-by-name', 'an account that is named is not checked', {**DEF, wl('.claude-work'): D()}, ['work'], [entry('work')])
select('linked', 'an account that only plain claude has used', LINKED, None, [LW])
select('default-closed', 'default by name when it cannot be looked into', {wl('.claude'): D(unreadable=True)}, ['default'], err('ACCOUNT_UNAVAILABLE', wl('.claude')))

SID = '0b0b0b0b-0b0b-4b0b-8b0b-0b0b0b0b0b0b'


def at(name, plat='linux'):
    return {W(plat)('.claude' if name == 'default' else '.claude-' + name, 'projects', '-home-p', SID + '.jsonl'): F('')}


def where(id, desc, fs, accounts, *names, **kw):
    def one(n):
        d = wl('.claude' if n == 'default' else '.claude-' + n, 'projects', '-home-p', SID + '.jsonl')
        return {'account': n, 'home': None, 'status': 'none', 'mtime': '2026-10-06T12:00:00.000Z', 'transcriptPath': d, 'slug': '-home-p', 'cwd': None, 'owner': None, 'orgsSeen': []}
    x = names[0] if names and isinstance(names[0], dict) else ok({'entries': [one(n) for n in names]})
    mk('b4-locate-' + id, desc, 'B4', op('locate_session', id=SID, **({} if accounts is None else {'accounts': accounts})), x, fs=fs, **kw)


MOVED = {**DEF, **at('default'), wl('.claude-work'): D(), **at('work')}
where('evidence', 'an account that Claude Code has not run on is not searched', MOVED, None, 'default')
where('accounts', 'unless it is named', MOVED, ['work'], 'work')
where('accounts-several', 'each once, in the usual order', MOVED, ['work', 'default', 'work'], 'default', 'work')
where('accounts-none', 'an empty list searches nothing', MOVED, [])
where('accounts-missing', 'an account that is not there', MOVED, ['gone'], err('ACCOUNT_NOT_FOUND', wl('.claude-gone')))
mk('b4-sessions-for-all-evidence', 'an account that Claude Code has not run on is not searched', 'B4', op('sessions_for_all', cwd='/home/p'),
   ok({'sessions': [{'id': SID, 'mtime': '2026-10-06T12:00:00.000Z', 'account': 'default', 'home': None}]}), fs=MOVED)


# ----- an account from detect in place of a name
def given(id, desc, o, x, fs, which='current', efs=None, at=None, **kw):
    mk('b1-account-' + id, desc, 'B1 Accounts as arguments', op(o.pop('op'), **({'at': at} if at else {'detect': which}), **o), ok(x) if not isinstance(x, dict) or 'error' not in x else x, fs=fs, expectFs=efs, **kw)


USED = {'cachedUsageUtilization': {'fetchedAtMs': 1791287400000, 'accountUuid': A1, 'utilization': {'five_hour': {'utilization': 12, 'resets_at': None}}}}
USAGE = {'source': 'claude-code', 'fetchedAt': '2026-10-06T11:50:00.000Z', 'data': USED['cachedUsageUtilization'], 'windows': {'five_hour': {'utilization': 12, 'resetsAt': None}}, 'limits': [], 'stale': False}
LIMIT = {'window': 'five_hour', 'model': None, 'until': '2026-10-06T15:00:00Z'}
STATE1 = wl('.local', 'state', N, 'limits', F1 + '.json')
LIMITED = {STATE1: F(jd({'version': 1, **LG1, 'limits': [LIMIT]}))}
IDENT = {'emailAddress': None, 'accountUuid': A1, 'organizationName': None, 'organizationUuid': O1, 'organizationType': None, 'billingType': None, 'userRateLimitTier': None, 'organizationRateLimitTier': None}
for i, fs, e in (
        ('devcontainer', {wl('.claude', '.claude.json'): gconf(LG1, **USED)}, env(dir=wl('.claude'))),
        ('linked', {**LINKED, wl('.claude.json'): gconf(LG1, **USED)}, {}),
        ('custom', {**plain('default', LG3), '/srv/cc/.claude.json': gconf(LG1, **USED)}, env(dir='/srv/cc'))):
    given('login-' + i, 'who is signed in there', {'op': 'login'}, LG1, fs, env=e)
    given('identity-' + i, 'and its details', {'op': 'identity'}, IDENT, fs, env=e)
    given('usage-' + i, 'the usage Claude Code wrote there', {'op': 'usage'}, USAGE, fs, env=e)
    given('limits-' + i, 'the limits of that login', {'op': 'limits'}, {'limits': [{**LIMIT, 'reason': None, 'updatedBy': None, 'updatedAt': None}]}, {**fs, **LIMITED}, env=e)
    given('available-' + i, 'which is limited', {'op': 'available'}, {'available': False}, {**fs, **LIMITED}, env=e)
    given('available-at-' + i, 'until then', {'op': 'available_at'}, {'availableAt': '2026-10-06T15:00:00Z'}, {**fs, **LIMITED}, env=e)
    new = {**LIMIT, 'updatedAt': NOW}
    given('mark-limited-' + i, 'a limit is kept with that login', {'op': 'mark_limited', 'entry': LIMIT}, {'limits': [new]}, fs, env=e, efs={STATE1: {'contentJson': {'version': 1, **LG1, 'limits': [new]}}})
    given('clear-limited-' + i, 'and removed there', {'op': 'clear_limited', 'window': 'five_hour', 'model': None}, {'limits': []}, {**fs, **LIMITED}, env=e,
          efs={STATE1: {'contentJson': {'version': 1, **LG1, 'limits': []}}})
HAS = {'sessions/7.json': F(jd({'pid': 7, 'sessionId': SID, 'procStart': 'T1', 'pidDomain': 'host-1'})), 'projects/-home-p/' + SID + '.jsonl': F(''),
       '.credentials.json': F(jd({'claudeAiOauth': {'accessToken': 'at', 'refreshToken': 'rt', 'expiresAt': 1791306000000, 'scopes': [], 'subscriptionType': 'max', 'rateLimitTier': None}})), '.claude.json': F('{}')}
CC = {'/srv/cc/' + k: v for k, v in HAS.items()}
given('live-sessions-custom', 'sessions that run on a custom directory', {'op': 'live_sessions'}, {'sessions': [{'pid': 7, 'sessionId': SID, 'status': 'live'}]}, CC, env=env(dir='/srv/cc'),
      processes={'7': {'procStart': 'T1', 'pidDomain': 'host-1'}})
given('sessions-for-custom', 'the sessions of a directory', {'op': 'sessions_for', 'cwd': '/home/p'}, {'sessions': [{'id': SID, 'mtime': '2026-10-06T12:00:00.000Z'}]}, CC, env=env(dir='/srv/cc'))
given('credentials-custom', 'the stored credentials', {'op': 'credentials'},
      {'source': 'file', 'path': '/srv/cc/.credentials.json', 'accessToken': 'at', 'expiresAt': '2026-10-06T17:00:00.000Z', 'expired': False, 'scopes': [], 'subscriptionType': 'max', 'rateLimitTier': None},
      CC, env=env(dir='/srv/cc'))
given('mark-limited-signed-out', 'without a login the limit is kept in the directory', {'op': 'mark_limited', 'entry': LIMIT}, {'limits': [{**LIMIT, 'updatedAt': NOW}]}, {'/srv/cc': D()}, env=env(dir='/srv/cc'),
      efs={'/srv/cc/.' + N + '-state.json': {'mode': '0600', 'contentJson': {'version': 1, 'limits': [{**LIMIT, 'updatedAt': NOW}]}}})
given('by-key', 'one of the list', {'op': 'login'}, LG2, DOCS, which=wl('.claude-work'))
given('upper-case', 'one without a name', {'op': 'login'}, LG3, {**DOCS, wl('.claude-clientA', '.claude.json'): gconf(LG3)}, which=wl('.claude-clientA'))
given('none-login', 'no current account: nobody', {'op': 'login'}, None, plain('work', LG1))
given('none-limits', 'and no limits to read', {'op': 'limits'}, err('ACCOUNT_NOT_FOUND', None), plain('work', LG1))

# by name, when ~/.claude leads to an account that only plain claude has used
mk('b2-login-linked-default', 'the login of plain claude is that of the account', 'A1 Global config', op('login', name='work'), ok(LG1), fs=LINKED)
mk('b2-login-linked-own-config', 'unless it has a global config of its own', 'A1 Global config', op('login', name='work'), ok(LG2), fs={**LINKED, wl('.claude-work', '.claude.json'): gconf(LG2)})
mk('b2-login-linked-slot-new', 'in a managed slot ~/.claude.json is that file', 'A1 Global config', op('login', name='work'), ok(None), fs={**home(ID1, 'work'), **SLOT})
mk('b6-pick-linked-limited', 'and so are its limits', 'B6', op('pick', pool='team'), ok({'account': 'job'}),
   fs={**LCLAIM, **LIMITED, **plain('job', LG2, spec={'pool': 'team', 'priority': -1})})
mk('a4-linked-login-mismatch', 'and the login that a claim checks', 'A4 Resolution', op('resolve'), err('LOGIN_MISMATCH', wl('.claude-work', '.' + N + '.json')),
   fs={**LINKED, wl('.claude-work', '.' + N + '.json'): F(spec(directories=['~/proj'], login=LG2)), CW: D()}, cwd=CW)

# ----- the capability table: what the other tables do not have
SF, ST = '.' + N + '.json', '.' + N + '-state.json'
KINDS = (('managed', home(ID1, 'work', login=LG1), 'work', hdir(ID1)), ('plain', plain('work', LG1), 'work', wl('.claude-work')), ('default', DEF, 'default', wl('.claude')))
for kind, fs, name, dir in KINDS:
    mk('a2-kind-claim-' + kind, 'every kind can claim', 'A1 Capabilities', op('claim', name=name, dir='/srv/a'), ok({'directories': ['/srv/a']}), fs=fs,
       expectFs={dir + '/' + SF: {'mode': '0600', 'contentJson': {'version': 1, 'directories': ['/srv/a']}}})
    mk('a2-kind-limit-' + kind, 'every kind has limits, kept per login', 'A1 Capabilities', op('mark_limited', name=name, entry=LIMIT), ok({'limits': [new]}), fs=fs,
       expectFs={STATE1: {'contentJson': {'version': 1, **LG1, 'limits': [new]}}, dir + '/' + ST: None})
    mk('a2-kind-usage-' + kind, 'and usage', 'A1 Capabilities', op('usage', name=name), ok(USAGE), fs={**fs, (wl('.claude.json') if name == 'default' else dir + '/.claude.json'): gconf(LG1, **USED)})
    mk('a2-kind-sessions-' + kind, 'and sessions', 'A1 Capabilities', op('sessions_for', name=name, cwd='/home/p'), ok({'sessions': [{'id': SID, 'mtime': '2026-10-06T12:00:00.000Z'}]}),
       fs={**fs, dir + '/projects/-home-p/' + SID + '.jsonl': F('')})
al('a2-alias-remove-default', 'default is no alias', op('remove_alias', alias='default'), err('HOME_NOT_MANAGED', None), DEF)
al('a2-alias-rename-only-default', 'nor can it get another name', op('rename_alias', alias='default', to='job'), err('HOME_NOT_MANAGED', None), DEF)

# ----- writers on a default that has no directory yet
NEWDEF = {wl('.claude.json'): F('{}')}
NOTHING_MADE = {wl('.claude'): None}
mk('a3-claim-default-without-directory', '~/.claude is made when only the global config is there', 'A3', op('claim', name='default', dir='/srv/a'), ok({'directories': ['/srv/a']}), fs=NEWDEF,
   expectFs={wl('.claude'): {'type': 'dir', 'mode': '0700'}, wl('.claude', SF): {'mode': '0600', 'contentJson': {'version': 1, 'directories': ['/srv/a']}}})
mk('a3-update-spec-file-default-without-directory', 'by the other writers too', 'A3', op('update_spec_file', name='default', patch={'pool': 'p'}), ok({'version': 1, 'pool': 'p'}), fs=NEWDEF,
   expectFs={wl('.claude'): {'type': 'dir', 'mode': '0700'}, wl('.claude', SF): {'contentJson': {'version': 1, 'pool': 'p'}}})
mk('a3-update-spec-file-default-without-directory-refused', 'nothing is left when the change is refused', 'A3', op('update_spec_file', name='default', patch={'version': 2}), err('INVALID_ENTRY', None), fs=NEWDEF,
   expectFs=NOTHING_MADE)
mk('a3-unclaim-default-without-directory', 'or when there is nothing to write', 'A3', op('unclaim', name='default', dir='/srv/a'), ok({'directories': []}), fs=NEWDEF, expectFs=NOTHING_MADE)
mk('a3-claim-default-not-used', 'it is not made where Claude Code has not run', 'A3', op('claim', name='default', dir='/srv/a'), err('IO_ERROR'), fs={}, expectFs=NOTHING_MADE)
mk('a3-claim-default-dangling', 'nor through a link that leads nowhere', 'A3', op('claim', name='default', dir='/srv/a'), err('IO_ERROR'), fs={**NEWDEF, wl('.claude'): L('/mnt/c'), '/mnt': D()},
   expectFs={wl('.claude'): {'type': 'symlink'}, '/mnt/c': None})
mk('b5-mark-default-without-directory', 'a limit without a login is kept there as well', 'B5', op('mark_limited', name='default', entry=LIMIT), ok({'limits': [new]}), fs=NEWDEF,
   expectFs={wl('.claude'): {'type': 'dir', 'mode': '0700'}, wl('.claude', ST): {'contentJson': {'version': 1, 'limits': [new]}}})


# ----- ~/.claude-default: default is never a name taken from an entry
DFT = wl('.claude-default')
NAMED_DEFAULT = {**DEF, wl('.claude-default', '.claude.json'): gconf(LG2)}
detect('directory-named-default', 'a directory with that name has no name', NAMED_DEFAULT, [E, entry(None, LG2, dir=DFT)])
detect('config-dir-named-default', 'also when this runs on it', NAMED_DEFAULT, [E, entry(None, LG2, dir=DFT)], entry(None, LG2, dir=DFT), env={'CLAUDE_CONFIG_DIR': DFT})
detect('closed-named-default', 'and when it cannot be looked into', {**DEF, DFT: D(unreadable=True)}, [E], unavailable=[gone(None, 'unreadable', dir=DFT)])
detect('alias-file-named-default', 'an alias file with that name is none', {**plain('default', LG1, 'darwin'), **home(ID1, plat='darwin', login=LG2), afile('default'): F(ID1 + '\n')},
       [entry('default', LG1, 'darwin'), entry(ID1, LG2, 'darwin', id=ID1)], plat='darwin')
found('a2-discover-directory-named-default', 'it is not listed, and gives the warning', {**plain('default'), wl('.claude-default', '.claude.json'): F('{}')}, warnings=['NAME_NOT_USABLE'])
res('claim-directory-named-default', 'its claims do not count', {**DEF, wl('.claude-default', SF): F(spec(directories=['~/proj'])), CW: D()}, {}, cwd=CW)
fails('pool-directory-named-default', 'nor is it in a pool', err('ACCOUNT_NOT_FOUND', MARK), {**DEF, wl('.claude-default', SF): F(spec(pool='team')), **marker('@team')}, cwd=CW)

# ----- a pool member gets the warnings of a named account
start('pool-login-unknown', 'the login of the member cannot be checked', 'work', 'marker-file', GO_WORK,
      {**POOL, **plain('work', spec={'pool': 'team', 'priority': 2, 'login': LG1}), wl('.claude-work', '.claude.json'): F('', unreadable=True)}, ['work', 'job'], warnings=['LOGIN_UNKNOWN'], cwd=CW)
start('pool-reserved', 'the member has a reserved name', 'profiles', 'marker-file', go_dir(wl('.claude-profiles'), 'profiles'),
      {**DEF, **plain('profiles', spec={'pool': 'team'}), **marker('@team')}, warnings=['RESERVED_NAME'], cwd=CW)
start('pool-settings', 'what replaces the login and moves the sessions is in the settings of the member', 'work', 'marker-file', GO_WORK,
      {**POOL, wl('.claude-work', 'settings.json'): F(jd({'env': {'ANTHROPIC_API_KEY': 'k', 'CLAUDE_CONFIG_DIR': '/srv/s'}}))}, ['work', 'job'], warnings=[REDIRECT], over=['ANTHROPIC_API_KEY'], cwd=CW)
start('pool-slot-unnamed', 'default in a pool, in a slot, by the path of the home', 'default', 'marker-file', go_dir(hdir(ID1)),
      {**home(ID1, login=LG1, spec={'pool': 'team'}), **SLOT, **marker('@team')}, cwd=CW)
fails('pool-home-closed', 'the members of a pool cannot be read', err('IO_ERROR', wl()), {wl(): D(unreadable=True), '/srv/proj/.' + N: F('@team\n')}, cwd='/srv/proj')
fails('home-closed-cwd-gone', 'nor is it known what there is when the working directory is gone', err('IO_ERROR', wl()), {wl(): D(unreadable=True)}, cwd=GONE)


# ----- ~/.claude leads to an account that only plain claude has used: every way to start it agrees
def envd(id, desc, fs, change, over=(), name='work'):
    mk('b1-env-' + id, desc, 'B1', op('env', name=name), ok({**change, 'overriddenBy': list(over)}), fs=fs)


envd('linked', 'an account that only plain claude has used is started as plain claude', LINKED, go_plain())
envd('linked-own-config', 'one with a global config of its own by its path', {**LINKED, wl('.claude-work', '.claude.json'): gconf(LG2)}, GO_WORK)
envd('linked-slot', 'in a managed slot by its path', PLAIN_SLOT, GO_WORK)
LINKED_WORK = {'home': None, 'configDir': wl('.claude-work'), 'globalConfig': wl('.claude.json'), 'launchEnv': go_plain()}
for i, source, extra, matched, kw in (
        ('claim', 'claim', {wl('.claude-work', SF): F(spec(directories=['~/proj'])), CW: D()}, CW, {'cwd': CW}),
        ('marker', 'marker-file', marker('work'), MARK, {'cwd': CW})):
    mk('a4-linked-' + i, 'resolve starts it as plain claude too', 'A4 Resolution', op('resolve'), ok(rr(wl, 'work', source, matched, **LINKED_WORK)), fs={**LINKED, **extra}, **kw)
mk('a4-linked-config-dir', 'with CLAUDE_CONFIG_DIR the value is reported as given', 'A4 Resolution', op('resolve'),
   ok(rr(wl, 'work', 'config-dir', home=None, configDir=wl('.claude-work'), globalConfig=wl('.claude-work', '.claude.json'), launchEnv=GO_WORK)), fs=LINKED, env=env(dir=wl('.claude-work')))

# ----- NAME_NOT_USABLE only for what is not in the list
BAK = wl('.claude-work.bak')
detect('config-dir-unusable-name', 'it is in the list when this runs on it', {**DEF, wl('.claude-work.bak', '.claude.json'): gconf(LG2)}, [E, entry(None, LG2, dir=BAK)],
       entry(None, LG2, dir=BAK), env={'CLAUDE_CONFIG_DIR': BAK})
detect('upper-case-link-to-unusable', 'it is in the list by another name', {**DEF, wl('.claude-a.bak', '.claude.json'): gconf(LG2), wl('.claude-clientA'): L(wl('.claude-a.bak'))},
       [E, entry(None, LG2, dir=wl('.claude-clientA'), key=wl('.claude-a.bak'))])

# ----- a directory once, also among the managed homes
detect('unnamed-home-is-link', 'a home that is a link to a listed account', {**DOCS, hdir(ID1): L(wl('.claude-work'))}, [E, entry('work', LG2)])
detect('two-ids-one-directory', 'the first id is kept', {**DEF, hdir(ID1): L(hdir(ID2)), **home(ID2, login=LG2)}, [E, entry(ID1, LG2, id=ID1, key=hdir(ID2))])
homes('a2-homes-one-directory', 'each directory once', {**DOCS, **home(ID1, login=LG3), hdir(ID2): L(hdir(ID1)), hdir(ID3): L(wl('.claude-work'))},
      hm('default', login=LG1), hm('work', login=LG2), hm(ID1, id=ID1, aliases=[], login=LG3))

# ----- the account named default is described as plain claude uses it
HAND = {wl('.claude'): L(hdir(ID1)), **home(ID1, login=LG2), wl('.claude.json'): gconf(LG1)}
detect('linked-unnamed-home-own-config', '~/.claude links by hand to a home with a global config', HAND,
       [entry('default', LG1, id=ID1, aliases=['default'], configDir=wl('.claude'), globalConfig=wl('.claude.json'), launchEnv=go_plain())])
mk('b2-login-linked-unnamed-home', 'by name it is the same login', 'A1 Global config', op('login', name='default'), ok(LG1), fs=HAND)

# ----- rules that need their own case
detect('devcontainer-slot', 'in a managed slot the entry keeps what it has', SLOTTED, [WS],
       entry('work', LG1, id=ID1, aliases=ALIASES, configDir=wl('.claude'), globalConfig=wl('.claude', '.claude.json'), launchEnv=go_dir(wl('.claude'))), env={'CLAUDE_CONFIG_DIR': wl('.claude')})
start('config-dir-linked', '~/.claude is the account it leads to', 'work', 'config-dir', NONE, LINKED, ['default'], env=env(dir=wl('.claude')), warnings=['NON_CANONICAL_CONFIG_DIR'])
start('config-dir-slot', 'in the slot too', 'work', 'config-dir', NONE, SLOTTED, ['default'], env=env(dir=wl('.claude')), warnings=['NON_CANONICAL_CONFIG_DIR'])
detect('under-file', 'a link to a path below a file leads nowhere', {**DEF, '/srv/f': F(''), wl('.claude-work'): L('/srv/f/x')}, [E], unavailable=[gone('work', 'dangling', key='/srv/f/x')])
detect('upper-case-twice', 'a custom directory once', {**DEF, wl('.claude-Work', '.claude.json'): gconf(LG2), wl('.claude-WORK'): L(wl('.claude-Work'))},
       [E, entry(None, LG2, dir=wl('.claude-WORK'), key=wl('.claude-Work'))])
detect('config-dir-closed-home', 'a home without a name has no aliases', {**DEF, hdir(ID1): D(unreadable=True)}, [E], entry(ID1, id=ID1),
       [gone(ID1, 'unreadable', id=ID1)], env={'CLAUDE_CONFIG_DIR': hdir(ID1)})
key('loop-relative', 'a longer loop with relative targets', '/a', '/a', {'/a': L('b'), '/b': L('c'), '/c': L('a')})
key('link-below-closed', 'a link that cannot be read keeps its name, below the real path of its parent', '/l/closed/x', '/srv/closed/x',
    {'/srv': D(), '/l': L('/srv'), '/srv/closed': D(unreadable=True), '/srv/closed/x': L('/other'), '/other': D()})


# ----- the launchEnv and the globalConfig of one result lead to the same file
INNER_DEFAULT = dict(canonical=False, reason='default-via-config-dir', home=None, configDir=wl('.claude'), globalConfig=wl('.claude', '.claude.json'), warnings=['NON_CANONICAL_CONFIG_DIR'])
mk('a4-config-dir-slot', 'in a managed slot plain claude reads the same file', 'A4 Result', op('resolve'),
   ok(rr(wl, 'default', 'config-dir', **{**INNER_DEFAULT, 'home': ID1, 'aliasOf': 'work'})), fs=SLOTTED, env=env(dir=wl('.claude')))
mk('a4-config-dir-linked-own-config', 'the value is kept, with the name that ~/.claude leads to', 'A4 Result', op('resolve'),
   ok(rr(wl, 'default', 'config-dir', **{**INNER_DEFAULT, 'aliasOf': 'work', 'launchEnv': go_dir(wl('.claude'), 'work')})),
   fs={**LINKED, wl('.claude-work', '.claude.json'): gconf(LG2)}, env=env(dir=wl('.claude')))
mk('a4-config-dir-default-missing', 'also when the directory is not there yet', 'A4 Result', op('resolve'),
   ok(rr(wl, 'default', 'config-dir', **{**INNER_DEFAULT, 'exists': False, 'launchEnv': go_dir(wl('.claude'), 'default')})), fs={}, env=env(dir=wl('.claude')))

# ----- credential locations of an account that only plain claude has used


def creds(id, desc, fs, service, dir, plat='darwin'):
    w = W(plat)
    locs = ([{'keychain': {'service': service, 'account': 'user'}}] if service else []) + [{'file': w.j(dir, '.credentials.json')}]
    mk('b1-cred-' + id, desc, 'B1', op('credential_locations', name='work'), ok({'locations': locs}), fs=fs, plat=plat, env={'USER': 'user'})


DLINKED = {wd('.claude'): L(wd('.claude-work')), wd('.claude-work'): D(), wd('.claude.json'): gconf(LG1)}
creds('darwin-linked', 'it has the keychain item of plain claude', DLINKED, 'Claude Code-credentials', wd('.claude'))
creds('darwin-linked-own-config', 'with a global config of its own, that of its path', {**DLINKED, wd('.claude-work', '.claude.json'): gconf(LG2)},
      'Claude Code-credentials-' + hashlib.sha256(wd('.claude-work').encode()).hexdigest()[:8], wd('.claude-work'))
creds('linux-linked', 'and the file by the path plain claude uses', LINKED, None, wl('.claude'), 'linux')

# ----- a link to a managed home without a name
detect('config-dir-link-to-unnamed-home', 'another path to it: its id is its name', {**DEF, **home(ID1, login=LG2), '/srv/l': L(hdir(ID1))}, [E, entry(ID1, LG2, id=ID1)],
       entry(ID1, LG2, id=ID1, configDir='/srv/l', globalConfig='/srv/l/.claude.json', launchEnv=go_dir('/srv/l')), env={'CLAUDE_CONFIG_DIR': '/srv/l'})

detect('custom-order', '~/.claude-default is sorted among the other custom directories',
       {**DEF, wl('.claude-projX', '.claude.json'): F('{}'), wl('.claude-default', '.claude.json'): F('{}'), wl('.claude-clientA', '.claude.json'): F('{}')},
       [E, entry(dir=wl('.claude-clientA')), entry(dir=wl('.claude-default')), entry(dir=wl('.claude-projX'))])

# ----- default is no new name, whatever the list of reserved names holds
NOT_RESERVED = {'reserved': []}
mk('a2-create-default-not-reserved', 'default cannot be created', 'A2 Names', op('create', name='default'), err('RESERVED_NAME', None), expectFs={wl('.claude'): None}, **NOT_RESERVED)
al('a2-alias-add-default-not-reserved', 'nor be added as a name', op('add_alias', ref='work', alias='default'), err('RESERVED_NAME', None), W1, **NOT_RESERVED)
al('a2-alias-rename-default-not-reserved', 'nor be renamed to', op('rename_alias', alias='work', to='default'), err('RESERVED_NAME', None), W1, **NOT_RESERVED)
mk('b7-adopt-default-not-reserved', 'nor be adopted as', 'B7', op('adopt', name='default'), err('INVALID_NAME', None), fs=DEF, **NOT_RESERVED)

# ----- a home that a lookup by account has seen to be closed stays closed by its id
mk('a4-home-marker-list-closed-home', 'a later entry that cannot be looked into, after one by account', 'A4 Marker parsing', op('resolve'),
   ok(rr(wl, 'work', 'marker-file', MARK, home=None, candidates=[F1, ID2], warnings=['CANDIDATE_UNAVAILABLE'])),
   fs={**plain('work', LG1), hdir(ID2): D(unreadable=True), **marker(F1 + ', ' + ID2)}, cwd=CW)

# ----- one description of an account: selectAccounts gives what detect gives
IN_DC = {'env': {'CLAUDE_CONFIG_DIR': wl('.claude')}}
DC_LINKED = {wl('.claude'): L(wl('.claude-work')), wl('.claude-work', '.claude.json'): gconf(LG1)}
DCL = entry('work', LG1, aliases=ALIASES, globalConfig=wl('.claude', '.claude.json'), launchEnv=go_dir(wl('.claude'), 'work'))
select('devcontainer', 'the login that is in use, as in detect', INNER, None, [DC], **IN_DC)
select('devcontainer-by-name', 'also when it is named', {**INNER, **DEF, wl('.claude.json'): gconf(LG2)}, ['default'], [DC], **IN_DC)
select('devcontainer-linked-by-name', 'also when ~/.claude is a link to it', DC_LINKED, ['work'], [DCL], **IN_DC)
select('devcontainer-slot-by-name', 'not in a managed slot, where it is one file', SLOTTED, ['work'], [WS], **IN_DC)
select('linked-by-name', 'an account that only plain claude has used', LINKED, ['work'], [LW])
select('slot-unnamed-by-name', 'default is the home in the slot by its own path', {**home(ID1, login=LG1), **SLOT}, ['default'], [entry('default', LG1, id=ID1)])
select('no-logins', 'without the logins', DOCS, None, [entry('default'), entry('work')], args={'logins': False})
select('no-logins-by-login', 'a login that is asked for is still looked up', DOCS, [LG2['accountUuid'] + '.' + LG2['organizationUuid']], [entry('work')], args={'logins': False})
select('config-dir-custom', 'a custom directory that this runs on is not one of them', {**DEF, '/srv/cc/.claude.json': gconf(LG2)}, None, [E], env={'CLAUDE_CONFIG_DIR': '/srv/cc'})
select('no-home', 'no home directory: nothing', {}, None, [], nohome=True)

# ----- what cannot be listed
UNLISTED = {wl(): D(unlistable=True)}
HOMES = DATA['linux'] + '/homes'
detect('home-unlistable', 'default is found without listing the home directory', {**DOCS, **UNLISTED}, [E], warnings=['LISTING_FAILED'], complete=False)
detect('home-unlistable-config-dir', 'and what this runs on', {**DEF, **UNLISTED, '/srv/cc/.claude.json': gconf(LG2)}, [E, entry(None, LG2, dir='/srv/cc')], entry(None, LG2, dir='/srv/cc'),
       warnings=['LISTING_FAILED'], complete=False, env={'CLAUDE_CONFIG_DIR': '/srv/cc'})
detect('home-unlistable-homes', 'managed homes by their ids, since their names are not known', {**DEF, **UNLISTED, **home(ID1, 'work', login=LG2)}, [E, entry(ID1, LG2, id=ID1)],
       warnings=['LISTING_FAILED'], complete=False)
detect('home-unlistable-nothing', 'nothing found, and that does not mean that there is nothing', {**plain('work', LG2), **UNLISTED}, err('IO_ERROR', wl()))
detect('home-unlistable-closed-default', 'default is there and cannot be looked into', {**UNLISTED, wl('.claude'): D(unreadable=True)}, [], entry('default'), [gone('default', 'unreadable')],
       warnings=['LISTING_FAILED'], complete=False)
detect('home-unlistable-closed-config-dir', 'this runs on a directory that is there and cannot be looked into', {**UNLISTED, '/srv/cc': D(unreadable=True)}, [], entry(dir='/srv/cc'),
       [gone(None, 'unreadable', dir='/srv/cc')], warnings=['LISTING_FAILED'], env={'CLAUDE_CONFIG_DIR': '/srv/cc'})
detect('home-closed-config-dir', 'a home directory that cannot even be entered', {wl(): D(unreadable=True), '/srv/cc/.claude.json': gconf(LG2)}, [entry(None, LG2, dir='/srv/cc')],
       unavailable=[gone('default', 'unreadable')], warnings=['LISTING_FAILED', 'LISTING_FAILED'], env={'CLAUDE_CONFIG_DIR': '/srv/cc'})
detect('home-closed-config-dir-inside', 'a CLAUDE_CONFIG_DIR inside it says as little', {wl(): D(unreadable=True)}, err('IO_ERROR', wl()), env={'CLAUDE_CONFIG_DIR': wl('.claude-work')})
detect('homes-closed-nothing', 'the homes directory alone', {HOMES: D(unreadable=True)}, err('IO_ERROR', HOMES))
detect('homes-closed-named', 'a named home in it is known and unavailable', {HOMES: D(unreadable=True), wl('.claude-work'): L(hdir(ID1))}, [], None, [gone('work', 'unreadable', id=ID1)], warnings=['LISTING_FAILED'])
detect('homes-unlistable', 'named homes are still found', {**DEF, HOMES: D(unlistable=True), **home(ID1, 'work', login=LG2)}, [E, entry('work', LG2, id=ID1)], warnings=['LISTING_FAILED'], complete=False)
detect('homes-is-file', 'a file in its place is no homes directory', {**DEF, HOMES: F('')}, [E])
AFILES = DATA['darwin'] + '/aliases'
detect('aliases-unlistable', 'on macOS the names are in another directory', {**plain('default', LG1, 'darwin'), **home(ID1, 'work', plat='darwin', login=LG2), AFILES: D(unlistable=True)},
       [entry('default', LG1, 'darwin'), entry(ID1, LG2, 'darwin', id=ID1)], warnings=['LISTING_FAILED'], complete=False, plat='darwin')
select('home-unlistable', 'a list cannot say that something is missing', {**DOCS, **UNLISTED}, None, err('IO_ERROR', wl()))
select('home-unlistable-by-name', 'default needs no list', {**DOCS, **UNLISTED}, ['default'], [E])
select('homes-unlistable', 'nor do the names', {**DEF, HOMES: D(unlistable=True), **home(ID1, 'work', login=LG2)}, None, [E, entry('work', LG2, id=ID1)])
select('aliases-unlistable', 'which are in two places on macOS', {**plain('default', LG1, 'darwin'), AFILES: D(unlistable=True)}, None, err('IO_ERROR', AFILES), plat='darwin')
for i, fs, bad, plat in (('home', {**DOCS, **UNLISTED}, wl(), 'linux'), ('homes', {**DEF, HOMES: D(unlistable=True)}, HOMES, 'linux'), ('aliases', {**plain('default', LG1, 'darwin'), AFILES: D(unlistable=True)}, AFILES, 'darwin')):
    mk('a2-homes-' + i + '-unlistable', 'homes is a list too', 'A2 homes', op('homes'), err('IO_ERROR', bad), fs=fs, plat=plat)
found('a2-discover-home-unlistable', 'list gives what it finds and says so', {**plain('default'), wl('.claude-work', '.claude.json'): F('{}'), **UNLISTED}, warnings=['LISTING_FAILED'])
found('a2-discover-aliases-unlistable', 'on macOS also for the alias files', {**plain('default', plat='darwin'), AFILES: D(unlistable=True)}, plat='darwin', warnings=['LISTING_FAILED'])
found('a2-discover-homes-unlistable', 'a home without a name is not in list, so nothing is missing', {**plain('default'), HOMES: D(unlistable=True)})
fails('home-unlistable', 'claims that cannot be found', err('IO_ERROR', wl()), {**DEF, **UNLISTED})
fails('aliases-unlistable', 'also those of accounts whose names are files', err('IO_ERROR', AFILES), {**plain('default', LG1, 'darwin'), AFILES: D(unlistable=True)}, plat='darwin')
start('home-unlistable-marker', 'a marker decides before claims are searched', 'default', 'marker-file', go_plain(), {**DEF, **UNLISTED, '/srv/proj/.' + N: F('default\n')}, cwd='/srv/proj')

# ----- the second name of a directory
detect('config-dir-second-name', 'current has the name of the path, the list the first one', {**DEF, **plain('work', LG2), wl('.claude-abc'): L(wl('.claude-work'))},
       [E, entry('abc', LG2, aliases=['abc', 'work'], key=wl('.claude-work'))], entry('work', LG2, aliases=['abc', 'work']), env={'CLAUDE_CONFIG_DIR': wl('.claude-work')})
detect('config-dir-new-second-name', 'also when it is in the list only because this runs on it', {**DEF, wl('.claude-work'): D(), wl('.claude-abc'): L(wl('.claude-work'))},
       [E, entry('abc', aliases=['abc', 'work'], key=wl('.claude-work'))], entry('work', aliases=['abc', 'work']), env={'CLAUDE_CONFIG_DIR': wl('.claude-work')})
detect('config-dir-closed-linked', 'a named directory that ~/.claude leads to goes before default', {wl('.claude'): L(wl('.claude-work')), wl('.claude-work'): D(unreadable=True)}, [],
       entry('work', aliases=ALIASES, launchEnv=go_dir(wl('.claude-work'))), [gone('default', 'unreadable', key=wl('.claude-work')), gone('work', 'unreadable')], env={'CLAUDE_CONFIG_DIR': wl('.claude-work')})
detect('devcontainer-missing', 'CLAUDE_CONFIG_DIR is ~/.claude and that is not there yet', {wl('.claude.json'): gconf(LG1)}, [E], None, warnings=['CONFIG_DIR_MISSING'], **IN_DC)


# ----- accountAt
def account_at(id, desc, dir, x, fs, args=None, **kw):
    mk('a2-account-at-' + id, desc, 'A2 accountAt', op('account_at', dir=dir, **(args or {})), ok(x) if 'name' in x else x, fs=fs, **kw)


CLOSED_WORK = {**DEF, wl('.claude-work'): D(unreadable=True)}
account_at('default', 'the path of ~/.claude is never exported', wl('.claude'), E, DOCS)
account_at('default-config-dir', 'unless this process has it set', wl('.claude'), DC, INNER, **IN_DC)
account_at('default-missing', 'also when it is not there', wl('.claude'), entry('default'), {})
account_at('default-dangling', 'or leads nowhere', wl('.claude'), entry('default', LG1, key='/mnt/c'), {wl('.claude'): L('/mnt/c'), wl('.claude.json'): gconf(LG1)})
account_at('default-target-missing', 'by the path it leads to as well', '/mnt/c', entry('default', LG1, key='/mnt/c'), {wl('.claude'): L('/mnt/c'), wl('.claude.json'): gconf(LG1)})
account_at('default-closed', 'or cannot be looked into', wl('.claude'), E, {wl('.claude'): D(unreadable=True), wl('.claude.json'): gconf(LG1)})
account_at('default-link', 'by a link to it', '/srv/l', E, {**DEF, '/srv/l': L(wl('.claude'))})
account_at('default-link-missing', 'also when that is not there', '/srv/l', entry('default'), {'/srv/l': L(wl('.claude'))})
account_at('default-other-case', 'in another spelling', wd('.CLAUDE'), entry('default', plat='darwin'), {}, plat='darwin')
account_at('default-linked', 'the account that ~/.claude leads to', wl('.claude'), LW, LINKED)
account_at('default-slot', 'the account in the slot', wl('.claude'), WS, SLOTTED)
account_at('plain', 'a listed account', wl('.claude-work'), entry('work', LG2), DOCS)
account_at('plain-not-normalised', 'by any spelling of its path', wl('x') + '/../.claude-work//', entry('work', LG2), DOCS)
account_at('plain-new', 'one that has not been used', wl('.claude-new'), entry('new'), {**DEF, wl('.claude-new'): D()})
account_at('plain-second-name', 'by its second name', wl('.claude-work'), entry('abc', LG2, aliases=['abc', 'work'], key=wl('.claude-work')), {**DEF, **plain('work', LG2), wl('.claude-abc'): L(wl('.claude-work'))})
account_at('alias', 'the link of a managed home gives the home', wl('.claude-work'), entry('work', LG1, id=ID1), home(ID1, 'work', login=LG1))
account_at('unnamed-home', 'a managed home without a name', hdir(ID1), entry(ID1, LG1, id=ID1), home(ID1, login=LG1))
account_at('missing-home', 'a managed home that is gone is a path like any other', hdir(ID1), entry(dir=hdir(ID1)), DEF)
account_at('missing', 'a directory that is not there has no name', wl('.claude-gone'), entry(dir=wl('.claude-gone')), DEF)
account_at('custom', 'a directory elsewhere', '/srv/cc', entry(None, LG2, dir='/srv/cc'), {**DEF, '/srv/cc/.claude.json': gconf(LG2)})
account_at('custom-as-given', 'the path is kept as given, as Claude Code would get it', '/srv/cc/', entry(None, LG2, dir='/srv/cc/', globalConfig='/srv/cc/.claude.json', key='/srv/cc'), {'/srv/cc/.claude.json': gconf(LG2)})
account_at('custom-current', 'the one this runs on', '/srv/cc', entry(None, LG2, dir='/srv/cc'), {'/srv/cc/.claude.json': gconf(LG2)}, env={'CLAUDE_CONFIG_DIR': '/srv/cc'})
account_at('custom-other-current', 'this process runs on another', '/srv/cc', entry(None, LG2, dir='/srv/cc'), {**INNER, '/srv/cc/.claude.json': gconf(LG2)}, **IN_DC)
account_at('upper-case', 'a directory whose name does not fit', wl('.claude-clientA'), entry(None, LG2, dir=wl('.claude-clientA')), {**DEF, wl('.claude-clientA', '.claude.json'): gconf(LG2)})
account_at('unusable-name', 'also one that detect does not list', BAK, entry(None, LG2, dir=BAK), {**DEF, wl('.claude-work.bak', '.claude.json'): gconf(LG2)})
account_at('file', 'not a directory at all', '/srv/f', entry(dir='/srv/f'), {'/srv/f': F('')})
account_at('unavailable', 'an account whose drive is missing keeps its name', wl('.claude-work'), entry('work', key='/mnt/work', launchEnv=go_dir(wl('.claude-work'))), {**DEF, wl('.claude-work'): L('/mnt/work')})
account_at('unavailable-target', 'by the path on the drive too', '/mnt/work', entry('work', key='/mnt/work', launchEnv=go_dir(wl('.claude-work'))), {**DEF, wl('.claude-work'): L('/mnt/work')})
account_at('unavailable-linked', 'also when ~/.claude leads to it', wl('.claude-work'), entry('work', aliases=ALIASES, key='/mnt/work', launchEnv=go_dir(wl('.claude-work'))),
           {wl('.claude'): L(wl('.claude-work')), wl('.claude-work'): L('/mnt/work')})
account_at('default-to-closed-custom', 'default goes before a directory without a name', wl('.claude-Big'), entry('default', key=wl('.claude-Big')),
           {wl('.claude'): L(wl('.claude-Big')), wl('.claude-Big'): D(unreadable=True)})
account_at('same-directory', 'another path to the same directory, by device and inode', '/srv/cc', entry('work', LG2), {**DEF, wl('.claude-work'): D(inode=7), '/srv/cc': D(inode=7), wl('.claude-work', '.claude.json'): gconf(LG2)})
account_at('unavailable-home', 'and a managed home', hdir(ID1), entry('work', id=ID1), {**DEF, wl('.claude-work'): L(hdir(ID1))})
account_at('unavailable-closed', 'one that cannot be looked into', wl('.claude-work'), entry('work', launchEnv=go_dir(wl('.claude-work'))), CLOSED_WORK)
account_at('home-unlistable', 'the name may be missing when the names cannot be listed', wl('.claude-work'), entry(None, LG2, dir=wl('.claude-work')), {**DOCS, **UNLISTED})
account_at('nothing-here', 'where Claude Code has not been used', '/srv/cc', entry(dir='/srv/cc'), {})
account_at('no-logins', 'without the login', wl('.claude-work'), entry('work'), DOCS, {'logins': False})
account_at('relative', 'a relative path', 'srv/cc', err('INVALID_ENTRY', None), DEF)
account_at('win32-junction', 'on Windows, by the target of a junction', 'D:\\cc', entry('work', LG2, 'win32', key='D:\\cc'), {'D:\\cc\\.claude.json': gconf(LG2), ww('.claude-work'): J('D:\\cc')}, plat='win32')

# ----- the kind custom: what works without a name
AT = '/srv/cc'
CUSTOM = {**DEF, AT + '/.claude.json': gconf(LG2)}
given('at-login', 'an account from accountAt', {'op': 'login'}, LG2, CUSTOM, at=AT)
given('at-identity', 'and its details', {'op': 'identity'}, {**IDENT, 'accountUuid': A1, 'organizationUuid': O2}, CUSTOM, at=AT)
given('at-usage', 'its usage', {'op': 'usage'}, USAGE, {**CUSTOM, AT + '/.claude.json': gconf(LG1, **USED)}, at=AT)
given('at-limits', 'its limits', {'op': 'limits'}, {'limits': [{**LIMIT, 'reason': None, 'updatedBy': None, 'updatedAt': None}]}, {**CUSTOM, AT + '/.claude.json': gconf(LG1), **LIMITED}, at=AT)
given('at-mark-limited', 'kept per login', {'op': 'mark_limited', 'entry': LIMIT}, {'limits': [new]}, {AT + '/.claude.json': gconf(LG1)}, at=AT, efs={STATE1: {'contentJson': {'version': 1, **LG1, 'limits': [new]}}})
given('at-clear-limited', 'and removed', {'op': 'clear_limited', 'window': 'five_hour', 'model': None}, {'limits': []}, {AT + '/.claude.json': gconf(LG1), **LIMITED}, at=AT,
      efs={STATE1: {'contentJson': {'version': 1, **LG1, 'limits': []}}})
given('at-available', 'whether it can be used', {'op': 'available'}, {'available': False}, {AT + '/.claude.json': gconf(LG1), **LIMITED}, at=AT)
given('at-available-at', 'and when', {'op': 'available_at'}, {'availableAt': '2026-10-06T15:00:00Z'}, {AT + '/.claude.json': gconf(LG1), **LIMITED}, at=AT)
given('at-live-sessions', 'what runs there', {'op': 'live_sessions'}, {'sessions': [{'pid': 7, 'sessionId': SID, 'status': 'live'}]}, CC, at=AT, processes={'7': {'procStart': 'T1', 'pidDomain': 'host-1'}})
given('at-sessions-for', 'its sessions', {'op': 'sessions_for', 'cwd': '/home/p'}, {'sessions': [{'id': SID, 'mtime': '2026-10-06T12:00:00.000Z'}]}, CC, at=AT)
given('at-credentials', 'the stored credentials', {'op': 'credentials'},
      {'source': 'file', 'path': AT + '/.credentials.json', 'accessToken': 'at', 'expiresAt': '2026-10-06T17:00:00.000Z', 'expired': False, 'scopes': [], 'subscriptionType': 'max', 'rateLimitTier': None}, CC, at=AT)
given('at-missing', 'a directory that is not there has no login', {'op': 'login'}, None, DEF, at='/srv/gone')


def kind(id, desc, o, x, fs=CUSTOM, **kw):
    if isinstance(o, str):
        o = op(o)
    mk('a2-kind-' + id, desc, 'A1 Setups of your own', o, x, fs=fs, **kw)


NO_NAME = err('INVALID_NAME', None)
WITH_SPEC = {**CUSTOM, AT + '/' + SF: F(spec(directories=['~/proj'], pool='team')), CW: D()}
IN_AT = {'env': {'CLAUDE_CONFIG_DIR': AT}}
kind('custom-claim', 'a path is no reference: it cannot claim', op('claim', name=AT, dir='/srv/a'), NO_NAME)
kind('custom-claim-in-file', 'and a claim in its spec file does not count', 'resolve', ok(rr(wl, 'default', 'default', home=None)), WITH_SPEC, cwd=CW)
kind('custom-marker', 'a marker cannot name it', 'resolve', err('MARKER_INVALID', MARK), {**CUSTOM, **marker(AT)}, cwd=CW)
kind('custom-variable', 'nor can the variable', 'resolve', NO_NAME, env=env(name=AT))
kind('custom-pool', 'it is in no pool, also when this runs on it', op('pool_members', pool='team'), ok({'members': []}), WITH_SPEC, **IN_AT)
kind('custom-login-reference', 'nor is it found by its login', op('resolve_reference', ref=LG2['accountUuid'] + '.' + LG2['organizationUuid']), err('ACCOUNT_NOT_FOUND', None), **IN_AT)
MOVABLE = {**CUSTOM, **plain('work', LG3), AT + '/projects/-home-p/' + SID + '.jsonl': F(''), **at('work')}
kind('custom-move-from', 'a session cannot be moved from it', op('plan_move', ref=AT + ':' + SID, to='work'), err('INVALID_SESSION_REF', None), MOVABLE, **IN_AT)
kind('custom-move-to', 'nor to it', op('plan_move', ref='work:' + SID, to=AT), NO_NAME, MOVABLE, **IN_AT)
kind('custom-handover-from', 'nor copied from it', op('handover_session', **{'id': SID, 'from': AT, 'to': 'work'}), NO_NAME, MOVABLE)
kind('custom-handover-to', 'nor to it', op('handover_session', **{'id': SID, 'from': 'work', 'to': AT}), NO_NAME, MOVABLE)
kind('custom-locate', 'a session in it is found while this runs on it', op('locate_session', id=SID),
     ok({'entries': [{'account': None, 'home': None, 'status': 'none', 'mtime': '2026-10-06T12:00:00.000Z', 'transcriptPath': AT + '/projects/-home-p/' + SID + '.jsonl', 'slug': '-home-p', 'cwd': None, 'owner': None, 'orgsSeen': []}]}), {**CUSTOM, AT + '/projects/-home-p/' + SID + '.jsonl': F('')}, **IN_AT)
kind('custom-slot', 'it cannot be in the slot', op('activate', name=AT), NO_NAME)
kind('custom-alias', 'nor get a name', op('add_alias', ref=AT, alias='job'), NO_NAME)
kind('custom-rename', 'or another one', op('rename_alias', alias=AT, to='job'), NO_NAME)
# a link in the home directory makes it a plain account
JOB = {**CUSTOM, wl('.claude-job'): L(AT)}
PJ = entry('job', LG2, key=AT)
detect('custom-linked', 'with a link in the home directory it is a plain account', JOB, [E, PJ])
account_at('custom-linked', 'its path means that account', AT, PJ, JOB)
kind('custom-linked-claim', 'it can claim', op('claim', name='job', dir='/srv/a'), ok({'directories': ['/srv/a']}), JOB, expectFs={AT + '/' + SF: {'contentJson': {'version': 1, 'directories': ['/srv/a']}}})
start('custom-linked-claim', 'and the claim starts it through the link', 'job', 'claim', GO_JOB, {**JOB, AT + '/' + SF: F(spec(directories=['~/proj'])), CW: D()}, cwd=CW)
start('custom-linked-pool', 'be in a pool', 'job', 'marker-file', GO_JOB, {**JOB, AT + '/' + SF: F(spec(pool='team')), **marker('@team')}, cwd=CW)
where('custom-linked', 'its sessions are found', {**JOB, AT + '/projects/-home-p/' + SID + '.jsonl': F('')}, None, 'job')
kind('custom-linked-handover', 'and can be copied to another account', op('handover_session', **{'id': SID, 'from': 'job', 'to': 'default'}),
     ok({'copied': ['projects/-home-p/' + SID + '.jsonl'], 'skipped': []}), {**JOB, AT + '/projects/-home-p/' + SID + '.jsonl': F('')}, expectFs={wl('.claude', 'projects', '-home-p', SID + '.jsonl'): {'type': 'file'}})
DJOB = {AT + '/.claude.json': gconf(LG2), wd('.claude-job'): L(AT)}
mk('b1-cred-darwin-custom-linked', 'on macOS the keychain item is that of the link and not of the path', 'B1', op('credential_locations', name='job'),
   ok({'locations': [{'keychain': {'service': 'Claude Code-credentials-' + hashlib.sha256(wd('.claude-job').encode()).hexdigest()[:8], 'account': 'user'}}, {'file': wd('.claude-job', '.credentials.json')}]}),
   fs=DJOB, plat='darwin', env={'USER': 'user'})

# ----- a managed home without a name whose entry is a link that leads nowhere
LOST = {hdir(ID1): L('/mnt/h')}
LOST_GONE = gone(ID1, 'dangling', id=ID1, key='/mnt/h')
detect('unnamed-home-dangling', 'it is there and cannot be looked into', {**DEF, **LOST}, [E], unavailable=[LOST_GONE])
detect('unnamed-home-dangling-alone', 'also with nothing else: Claude Code has been used here', LOST, [], None, [LOST_GONE])
homes('a2-homes-unnamed-dangling', 'listed with its state', {**DEF, **LOST}, hm('default', login=LG1), hm(ID1, id=ID1, aliases=[], state='dangling'))
detect('unnamed-home-is-file', 'a file in the homes directory is no home', {**DEF, hdir(ID1): F(''), hdir(ID2): L(wl('.claude.json'))}, [E])
mk('a2-ref-id-unnamed-dangling', 'addressing it says that it cannot be reached', 'A2 References', op('resolve_reference', ref=ID1), err('ACCOUNT_UNAVAILABLE', hdir(ID1)), fs={**DEF, **LOST})

# ----- a directory behind a link that leads nowhere is not a directory that is not there
BEHIND = {DATA['linux']: L('/mnt/data')}
detect('homes-behind-dangling-link', 'the homes may be there', {**DEF, **BEHIND}, [E], warnings=['LISTING_FAILED'], complete=False)
detect('homes-behind-dangling-parent', 'also further up', {**DEF, wl('.local'): L('/mnt/local')}, [E], warnings=['LISTING_FAILED'], complete=False)
detect('homes-behind-link-under-file', 'and a link that leads under a file', {**DEF, DATA['linux']: L('/srv/f/x'), '/srv/f': F('')}, [E], warnings=['LISTING_FAILED'], complete=False)
detect('homes-behind-link-to-nothing-yet', 'a link to a directory that holds none yet is fine', {**DEF, DATA['linux']: L('/mnt/data'), '/mnt/data': D()}, [E])
AGONE = {DATA['darwin']: L('/mnt/data')}
detect('aliases-behind-dangling-link', 'on macOS the names are there too', {**plain('default', LG1, 'darwin'), **AGONE}, [entry('default', LG1, 'darwin')],
       warnings=['LISTING_FAILED', 'LISTING_FAILED'], complete=False, plat='darwin')
mk('a2-homes-behind-dangling-link', 'homes cannot say that something is missing', 'A2 homes', op('homes'), err('IO_ERROR', HOMES), fs={**DEF, **BEHIND})
fails('aliases-behind-dangling-link', 'claims may be there', err('IO_ERROR', AFILES), {**plain('default', LG1, 'darwin'), **AGONE}, plat='darwin')

# ----- the macOS alias directory that can be listed and not searched
SHUT = {**plain('default', LG1, 'darwin'), **home(ID1, 'work', plat='darwin', login=LG2), AFILES: D(unsearchable=True)}
detect('aliases-unsearchable', 'its files cannot be reached', SHUT, [entry('default', LG1, 'darwin'), entry(ID1, LG2, 'darwin', id=ID1)], warnings=['LISTING_FAILED'], complete=False, plat='darwin')
fails('aliases-unsearchable', 'nor their claims', err('IO_ERROR', AFILES), SHUT, plat='darwin')

# ----- one directory in both lists
CLIENT = {wl('.claude.json'): gconf(LG1), wl('.claude-clientA'): L(wl('.claude'))}
detect('in-both-lists', '~/.claude is not there yet and a link to it leads nowhere', CLIENT, [E], unavailable=[gone(None, 'dangling', dir=wl('.claude-clientA'), key=wl('.claude'))])

# ----- a login reference means the login that the account object shows
OLD = {**INNER, **DEF, wl('.claude.json'): gconf(LG2)}
R1, R2 = (x['accountUuid'] + '.' + x['organizationUuid'] for x in (LG1, LG2))
select('devcontainer-by-login', 'the login that detect shows', OLD, [R1], [DC], **IN_DC)
select('devcontainer-by-stale-login', 'not the one in ~/.claude.json, which is not in use', OLD, [R2], err('ACCOUNT_NOT_FOUND', None), **IN_DC)
where('devcontainer-by-login', 'the login that detect shows', {**OLD, **at('default')}, [R1], 'default', **IN_DC)
where('devcontainer-by-stale-login', 'not the one in ~/.claude.json', {**OLD, **at('default')}, [R2], err('ACCOUNT_NOT_FOUND', None), **IN_DC)

# ----- a reference that cannot be followed because something cannot be listed
where('home-unlistable', 'every account cannot be known', {**DEF, **at('default'), **UNLISTED}, None, err('IO_ERROR', wl()))
where('home-unlistable-by-name', 'default needs no list', {**DEF, **at('default'), **UNLISTED}, ['default'], 'default')
where('aliases-unlistable', 'on macOS the names are in another directory', {**plain('default', LG1, 'darwin'), AFILES: D(unlistable=True)}, None, err('IO_ERROR', AFILES), plat='darwin')
mk('b4-sessions-for-all-home-unlistable', 'every account cannot be known', 'B4', op('sessions_for_all', cwd='/home/p'), err('IO_ERROR', wl()), fs={**DEF, **UNLISTED})


def reference(id, desc, ref, x, fs=None, **kw):
    mk('a2-ref-' + id, desc, 'A2 References', op('resolve_reference', ref=ref), x, fs={**DEF, **UNLISTED} if fs is None else fs, **kw)


reference('login-home-unlistable', 'there may be another home signed in to it, also when one is found', R1, err('IO_ERROR', wl()))
reference('login-homes-unlistable', 'the homes directory holds homes too', R1, err('IO_ERROR', HOMES), {**DEF, HOMES: D(unlistable=True)})
reference('name-home-unlistable', 'a name that is not found may be there', 'work', err('IO_ERROR', wl()))
reference('default-home-unlistable', 'default is always found', 'default', ok({'homes': ['default'], 'login': LG1}))
reference('id-home-unlistable', 'nor is an id that is not found', ID1, err('IO_ERROR', wl()))
reference('id-found-home-unlistable', 'a home that is found by its id is the one', ID1, ok({'homes': [ID1], 'login': LG2}), {**DEF, **UNLISTED, **home(ID1, login=LG2)})
mk('a4-env-login-and-config-dir-home-unlistable', 'whether the two agree cannot be known', 'A4 Step 1', op('resolve'), err('IO_ERROR', wl()), fs={**DEF, **UNLISTED}, env=env(name=R1, dir=wl('.claude')))
mk('a4-env-login-home-unlistable', 'nor which account is meant', 'A4 Step 1', op('resolve'), err('IO_ERROR', wl()), fs={**DEF, **UNLISTED}, env=env(name=R1))
for i, o in (('pick-from', op('pick_from', candidates=['work', 'default'])), ('pick-from-login', op('pick_from', candidates=[R1])),
             ('next-from-current', op('next_from', candidates=['default'], current=R1)), ('next-from-candidate', op('next_from', candidates=['default', 'work'], current='default')),
             ('next-current', op('next', pool='p', current=R1))):
    mk('b6-' + i + '-home-unlistable', 'a reference that cannot be followed is not skipped', 'B6', o, err('IO_ERROR', wl()), fs={**DEF, **UNLISTED})

# ----- what is not found where not everything can be listed, for every operation that follows a name or looks through accounts
MAC_UNLISTED = {**plain('default', LG1, 'darwin'), AFILES: D(unlistable=True)}
HUN = {**DEF, **UNLISTED}


def hidden(id, desc, sec, o, x=None, fs=None, **kw):
    mk(id + '-unlistable', desc, sec, o, x or err('IO_ERROR', AFILES if kw.get('plat') == 'darwin' else wl()), fs=fs or (MAC_UNLISTED if kw.get('plat') == 'darwin' else HUN), **kw)


hidden('b1-env-name-home', 'a name that is not found may be there', 'B1', op('env', name='work'))
hidden('b1-env-name-aliases', 'also as a file', 'B1', op('env', name='work'), plat='darwin')
hidden('b1-cred-name-home', 'nor are its credentials guessed', 'B1', op('credential_locations', name='work'))
hidden('b6-pick-home', 'there may be more members', 'B6', op('pick', pool='p'))
hidden('b6-next-home', 'for the next one too', 'B6', op('next', pool='p', current='default'))
hidden('b6-pool-members-home', 'a list of members cannot say that one is missing', 'B6', op('pool_members', pool='p'))
hidden('b6-pool-members-aliases', 'on macOS also the alias files', 'B6', op('pool_members', pool='p'), plat='darwin')
mk('b6-next-current-homes-unlistable', 'the login of current may be anywhere', 'B6', op('next', pool='p', current=R1), err('IO_ERROR', HOMES), fs={**DEF, HOMES: D(unlistable=True)})
mk('b6-next-from-last-unknown-home-unlistable', 'also when one before it is available', 'B6', op('next_from', candidates=['default', ID1, 'work'], current='default'),
   err('IO_ERROR', wl()), fs={**HUN, **home(ID1, login=LG2)})
mk('b6-pick-from-first-found-home-unlistable', 'a later candidate is not reached', 'B6', op('pick_from', candidates=['default', 'work']), ok({'account': 'default'}), fs=HUN)
hidden('a3-claim-home', 'another account may claim it', 'A3', op('claim', name='default', dir='/srv/a'), expectFs={wl('.claude', SF): None})
hidden('b8-ancestors-home', 'the parent may be there, so the walk does not stop short', 'B8', op('ancestors', ref='default:x'),
       fs={**HUN, wl('.claude', 'projects', '-home-p', 'x.jsonl'): F(''), wl('.local', 'state', N, 'hops', '20261001T100000Z-1.json'): F(jd({'version': 1, 'via': 'switch', 'at': NOW,
           'from': {'account': 'work', 'sessionId': 'x', 'accountUuid': None, 'organizationUuid': None}, 'to': {'account': 'default', 'sessionId': 'x', 'accountUuid': None, 'organizationUuid': None}}))})
MACH = {**plain('default', LG1, 'darwin'), **home(ID1, 'work', 'abc', plat='darwin', login=LG2), wd(): D(unlistable=True)}
for i, o in (('rename', op('rename_alias', alias='work', to='job')), ('remove', op('remove_alias', alias='work'))):
    mk('a2-alias-' + i + '-darwin-home-unlistable', 'another name may go through this one', 'A2 Aliases', o, err('IO_ERROR', wd()), plat='darwin', fs=MACH, expectFs={})

mk('a2-alias-add-by-id-home-unlistable', 'the names of the home cannot be given', 'A2 Aliases', op('add_alias', ref=ID1, alias='job'), err('IO_ERROR', wl()), fs={**home(ID1, login=LG2), **UNLISTED}, expectFs={wl('.claude-job'): None})

# a home id that leads to a file is nothing
TOFILE = {**DEF, '/srv/f': F(''), hdir(ID1): L('/srv/f')}
mk('a2-ref-id-link-to-file', 'a link to a file is no home', 'A2 References', op('resolve_reference', ref=ID1), err('ACCOUNT_NOT_FOUND', hdir(ID1)), fs=TOFILE)
homes('a2-homes-id-link-to-file', 'nor is it listed', TOFILE, hm('default', login=LG1))

# ----- rules that need their own case
reference('login-aliases-unlistable', 'on macOS a home may be named by a file', R1, err('IO_ERROR', AFILES), MAC_UNLISTED, plat='darwin')
reference('name-aliases-unlistable', 'and so may a name', 'work', err('IO_ERROR', AFILES), MAC_UNLISTED, plat='darwin')
reference('id-homes-unlistable', 'a home may be behind the homes directory', ID1, err('IO_ERROR', HOMES), {**DEF, HOMES: D(unlistable=True)})
hidden('b4-sessions-for-all-aliases', 'on macOS also the alias files', 'B4', op('sessions_for_all', cwd='/home/p'), plat='darwin')
detect('home-is-dangling-link', 'a home directory on a drive that is not there', {wl(): L('/mnt/h')}, err('IO_ERROR', wl()))
detect('aliases-unsearchable-empty', 'with no file in it there is nothing to miss', {**plain('default', LG1, 'darwin'), AFILES: D(unsearchable=True)}, [entry('default', LG1, 'darwin')], plat='darwin')

# ----- the marker file in the home directory is ours, not an entry that should be a directory
HM = wl('.' + N)
for i, desc, fs in (('file', 'a marker file in the home directory', {HM: F('default\n')}), ('link', 'or a link to one', {HM: L('/srv/m'), '/srv/m': F('default\n')})):
    detect('home-marker-' + i, desc, {**DEF, **fs}, [E])
    found('a2-discover-home-marker-' + i, desc, {**plain('default'), **fs})
detect('home-marker-dangling', 'also when it leads nowhere, as to a drive that is not there', {**DEF, HM: L('/mnt/m')}, [E])
found('a2-discover-home-marker-dangling', 'also when it leads nowhere', {**plain('default'), HM: L('/mnt/m')})

# ----- the config dir of default is the NFC form, as Claude Code computes it
NFD, NFCH = '/home/jose\u0301', '/home/jos\u00e9'
detect('default-decomposed-home', 'a home directory in decomposed Unicode', {NFCH + '/.claude': D(), NFD + '/.claude.json': gconf(LG1)},
       [entry('default', LG1, dir=NFCH + '/.claude', globalConfig=NFD + '/.claude.json')], home=NFD)
mk('a2-canonical-default-nfc', 'the canonical path of default is NFC too', ['A2 Canonical path', 'A1'], op('canonical_path', name='default'), ok({'path': NFCH + '/.claude'}), home=NFD, nohome=True)

# CLAUDE_CONFIG_DIR under the other spelling: the account that is listed, not another one
V = NFD + '/.claude'
DV = entry('default', LG1, dir=NFCH + '/.claude', globalConfig=V + '/.claude.json', launchEnv=go_dir(V, 'default'))
detect('default-decomposed-home-config-dir', 'CLAUDE_CONFIG_DIR names ~/.claude as the home path spells it',
       {NFCH + '/.claude': D(), V + '/.claude.json': gconf(LG1)}, [DV], current={**DV, 'configDir': V}, home=NFD, env={'CLAUDE_CONFIG_DIR': V})
V, C = NFD + '/.claude-work', NFCH + '/.claude-work'
BOTH_E = entry('default', dir=NFCH + '/.claude', globalConfig=NFD + '/.claude.json')
BOTH_W = entry('work', LG1, dir=C)
detect('work-both-spellings-config-dir', 'a directory under both spellings, and the variable names the decomposed one',
       {NFCH + '/.claude': D(), NFD + '/.claude.json': F('{}'), C + '/.claude.json': gconf(LG1), V + '/.claude.json': gconf(LG1)},
       [BOTH_E, BOTH_W], current={**BOTH_W, 'configDir': V, 'globalConfig': V + '/.claude.json', 'launchEnv': go_dir(V, 'work')},
       home=NFD, env={'CLAUDE_CONFIG_DIR': V})
detect('work-unreadable-both-spellings-config-dir', 'nor is it given as unavailable a second time',
       {NFCH + '/.claude': D(), NFD + '/.claude.json': F('{}'), C: D(), V: D(unreadable=True)},
       [BOTH_E], current={**BOTH_W, 'login': None, 'configDir': V, 'globalConfig': V + '/.claude.json', 'launchEnv': go_dir(V)},
       unavailable=[gone('work', 'unreadable', dir=C)], home=NFD, env={'CLAUDE_CONFIG_DIR': V})

# ----- applyEnv
apply('win32-drive', "Windows' own entries stay", {'=C:': 'C:\\x', 'A': '1'}, {'set': {}, 'unset': ['A']}, {'=C:': 'C:\\x'}, 'win32')
