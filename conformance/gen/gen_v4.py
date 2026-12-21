"""Homes, aliases and references (spec v0.4). Also brings the earlier tables up to date with them."""
from gen_lib import *
from gen_b import managed, unmanaged

N = 'claude-code-multi-account'
HID = 'h.0123456789ab'  # the id every runner gives a new home
ID1, ID2, ID3 = 'h.aaaaaaaaaaaa', 'h.bbbbbbbbbbbb', 'h.cccccccccccc'
wl, wd, ww = W('linux'), W('darwin'), W('win32')
DATA = {'linux': wl('.local', 'share', N), 'darwin': wd('.local', 'share', N), 'win32': ww('AppData', 'Local', N)}


def hdir(id, plat='linux'):
    return W(plat).j(DATA[plat], 'homes', id)


def afile(name, plat='darwin'):
    return W(plat).j(DATA[plat], 'aliases', name)


# ----- earlier tables: results say which home, and create and adopt make managed ones
def moved(w, name, x):
    """What was in ~/.claude-<name> is in the new home."""
    old, new = w('.claude-' + name), hdir(HID, w.plat)
    if isinstance(x, str) and (x == old or x.startswith(old + w.sep)):
        return new + x[len(old):]
    return {**x, 'target': moved(w, name, x['target'])} if isinstance(x, dict) and 'target' in x else x


def alias_entry(w, name, id=HID):
    if w.plat == 'darwin':
        return {afile(name): {'type': 'file', 'content': id + '\n', 'mode': '0600'}, w('.claude-' + name): None}
    return {w('.claude-' + name): {'type': 'junction' if w.win else 'symlink', 'target': hdir(id, w.plat)}}


for c in CASES.values():
    n, w, res = c['op']['name'], W(c['platform']), c['expect'].get('result')
    if not isinstance(res, dict):
        continue
    if n in ('create', 'adopt'):
        name = c['op']['args']['name']
        res['home'] = HID
        if n == 'create':
            res['configDir'] = hdir(HID, w.plat)
        fs = c.get('expectFs') or {}
        c['expectFs'] = {**{moved(w, name, k): moved(w, name, v) for k, v in fs.items()}, **alias_entry(w, name)}
    elif n in ('resolve', 'slot', 'activate'):
        res['home'] = None
    elif n == 'discover' or n == 'select_accounts':
        for a in res['accounts']:
            a['home'] = None
    elif n == 'locate_session':
        for a in res['entries']:
            a['home'] = None
    elif n == 'sessions_for_all':
        for a in res['sessions']:
            a['home'] = None
for id in [i for i, c in CASES.items() if c['op']['name'] == 'accounts_with_login']:
    del CASES[id]

import posixpath, unicodedata
for c in CASES.values():
    if c['op']['name'] == 'os_dirs':
        res = c['expect']['result']
        res['data'] = res['state'] if c['platform'] == 'win32' else unicodedata.normalize('NFC', posixpath.normpath(c['home']) + '/.local/share/' + N)


def dirs(id, desc, data, env, plat='linux'):
    w = W(plat)
    if plat == 'darwin':
        config = state = w('Library', 'Application Support', N)
    else:
        config, state = w('.config', N), w('.local', 'state', N)
    mk(id, desc, 'B1', op('os_dirs'), ok({'config': config, 'state': state, 'data': data}), plat=plat, env=env, nohome=True)


dirs('b1-os-dirs-data-xdg', 'XDG_DATA_HOME is used when absolute', '/xdg/data/' + N, {'XDG_DATA_HOME': '/xdg/data'})
dirs('b1-os-dirs-data-relative', 'a relative XDG_DATA_HOME is ignored', DATA['linux'], {'XDG_DATA_HOME': 'data'})
dirs('b1-os-dirs-data-darwin', 'macOS has a fixed data directory without a space', DATA['darwin'], {'XDG_DATA_HOME': '/xdg/data'}, 'darwin')

# ----- a world with managed homes
A1, A2 = '11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'
O1, O2 = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
LG1, LG2, LG3 = ({'accountUuid': a, 'organizationUuid': o} for a, o in ((A1, O1), (A1, O2), (A2, O1)))


def gconf(login=None, **k):
    return F(jd({**({'oauthAccount': login} if login else {}), **k}))


def home(id, *names, login=None, plat='linux', links=(), spec=None, at=None, **files):
    """A managed home with its aliases; links are the ones macOS has beside the alias files."""
    w = W(plat)
    d = at or hdir(id, plat)
    out = {d: D()}
    for n in names:
        if plat == 'darwin':
            out[afile(n)] = F(id + '\n')
        else:
            out[w('.claude-' + n)] = (J if w.win else L)(d)
    for n in links:
        out[w('.claude-' + n)] = L(d)
    if login:
        out[w.j(d, '.claude.json')] = gconf(login)
    if spec:
        out[w.j(d, '.' + N + '.json')] = F(jd({'version': 1, **spec}))
    return out


def plain(name, login=None, plat='linux', spec=None):
    w = W(plat)
    d = w('.claude' if name == 'default' else '.claude-' + name)
    out = {d: D()}
    if login:
        out[w('.claude.json') if name == 'default' else w.j(d, '.claude.json')] = gconf(login)
    if spec:
        out[w.j(d, '.' + N + '.json')] = F(jd({'version': 1, **spec}))
    return out


def acc(name, plat='linux', home=None, state='ok', aliasOf=None, hasG=False, hasS=False, dir=None):
    w = W(plat)
    return {'name': name, 'home': home, 'configDir': dir or (hdir(home, plat) if home else w('.claude' if name == 'default' else '.claude-' + name)),
            'state': state, 'hasSpecFile': hasS, 'hasGlobalConfig': hasG, 'aliasOf': aliasOf, 'specError': None, 'warnings': []}


def found(id, desc, fs, *accs, plat='linux', warnings=(), **kw):
    mk(id, desc, ['A1', 'A2 Discovery'], op('discover'), ok({'accounts': [acc('default', plat), *accs], 'conflicts': [], 'warnings': list(warnings)}), plat=plat, fs=fs, **kw)


found('a2-home-link', 'a link into a homes directory is an alias of a managed home', home(ID1, 'work'), acc('work', home=ID1))
found('a2-home-aliases', 'several aliases of one home, the first by name represents it', home(ID1, 'work', 'abc', login=LG1),
      acc('abc', home=ID1, hasG=True), acc('work', home=ID1, aliasOf='abc', hasG=True))
found('a2-home-elsewhere', 'the link decides, not where this process looks for homes', home(ID1, 'work', at='/srv/x/' + N + '/homes/' + ID1),
      acc('work', home=ID1, dir='/srv/x/' + N + '/homes/' + ID1), env={'XDG_DATA_HOME': '/elsewhere'})
found('a2-home-dangling', 'an alias whose home is gone', {wl('.claude-work'): L(hdir(ID1))}, acc('work', home=ID1, state='dangling'))
found('a2-home-target-normalised', 'the target is normalised', {hdir(ID1): D(), wl('.claude-work'): L(DATA['linux'] + '//homes/./' + ID1 + '/')}, acc('work', home=ID1))
for i, bad in (('short', 'h.aaaaaaaaaaa'), ('upper', 'h.AAAAAAAAAAAA'), ('no-prefix', 'aaaaaaaaaaaa'), ('other', 'work')):
    found('a2-home-bad-id-' + i, 'a link to something else is a plain home', {hdir(bad): D(), wl('.claude-work'): L(hdir(bad))}, acc('work'))
found('a2-home-bad-parent', 'the two directories above it have fixed names', {'/srv/homes/' + ID1: D(), wl('.claude-work'): L('/srv/homes/' + ID1)}, acc('work'))
found('a2-home-relative-link', 'a relative link does not make a managed home', {hdir(ID1): D(), wl('.claude-work'): L('.local/share/' + N + '/homes/' + ID1)}, acc('work'))
found('a2-home-link-to-link', 'a link to a link belongs to the group, which is managed', {**home(ID1, 'work'), wl('.claude-abc'): L(wl('.claude-work'))},
      acc('abc', home=ID1), acc('work', home=ID1, aliasOf='abc'))
found('a2-home-only-link-to-link', 'and is plain when no name links straight to the home', {hdir(ID1): D(), '/srv/l': L(hdir(ID1)), wl('.claude-abc'): L('/srv/l')}, acc('abc'))
found('a2-home-unnamed-not-listed', 'a home without a name is not an account name', home(ID1))
found('a2-home-win32', 'a junction is an alias on Windows', home(ID1, 'work', plat='win32'), acc('work', 'win32', home=ID1), plat='win32')
found('a2-home-linux-no-files', 'alias files mean nothing on Linux', {hdir(ID1): D(), afile('work', 'linux'): F(ID1)})
found('a2-home-win32-no-files', 'nor on Windows', {hdir(ID1, 'win32'): D(), afile('work', 'win32'): F(ID1)}, plat='win32')
found('a2-home-darwin-file', 'an alias is a file on macOS', home(ID1, 'work', plat='darwin'), acc('work', 'darwin', home=ID1), plat='darwin')
found('a2-home-darwin-sorted', 'files and directories are listed together by name', {**home(ID1, 'bbb', plat='darwin'), **plain('aaa', plat='darwin'), **plain('ccc', plat='darwin')},
      acc('aaa', 'darwin'), acc('bbb', 'darwin', home=ID1), acc('ccc', 'darwin'), plat='darwin')
found('a2-home-darwin-link', 'a link is an alias on macOS too', home(ID1, plat='darwin', links=('work',)), acc('work', 'darwin', home=ID1), plat='darwin')
found('a2-home-darwin-file-and-link', 'a file and a link to the same home are one alias', home(ID1, 'work', plat='darwin', links=('work',)),
      acc('work', 'darwin', home=ID1), plat='darwin')
found('a2-home-darwin-conflict-dir', 'a file and a directory of the same name', {**home(ID1, 'work', plat='darwin'), **plain('work', plat='darwin')},
      acc('work', 'darwin', state='conflict'), plat='darwin')
found('a2-home-darwin-conflict-link', 'a file and a link to another home', {**home(ID1, 'work', plat='darwin'), **home(ID2, plat='darwin', links=('work',))},
      acc('work', 'darwin', state='conflict'), plat='darwin')
found('a2-home-darwin-file-dangling', 'the home of the file is gone', {afile('work'): F(ID1)}, acc('work', 'darwin', home=ID1, state='dangling'), plat='darwin')
found('a2-home-darwin-file-spaces', 'space around the id is ignored', {hdir(ID1, 'darwin'): D(), afile('work'): F(' ' + ID1 + '\r\n')}, acc('work', 'darwin', home=ID1), plat='darwin')
for i, entry in (('text', F('work')), ('empty', F('')), ('unreadable', F(ID1, unreadable=True))):
    found('a2-home-darwin-file-' + i, 'an alias file that names no home', {hdir(ID1, 'darwin'): D(), afile('work'): entry}, acc('work', 'darwin', state='unreadable'), plat='darwin')
found('a2-home-darwin-ignored', 'other entries among the alias files', {hdir(ID1, 'darwin'): D(), afile('Work'): F(ID1), afile('.x'): F(ID1), afile('default'): F(ID1),
      afile('dir'): D(), afile('link'): L(afile('.x'))}, plat='darwin')


# ----- references (A2)
def ref(id, desc, r, expect, fs, login=None, **kw):
    mk(id, desc, 'A2 References', op('resolve_reference', ref=r), ok({'homes': expect, 'login': login}) if isinstance(expect, list) else expect, fs=fs, **kw)


TWO = {**home(ID1, 'work', 'abc', login=LG1), **plain('personal', LG3)}
F1, F2 = A1 + '.' + O1, A1 + '.' + O2
ref('a2-ref-alias', 'any alias', 'work', ['work'], TWO, LG1)
ref('a2-ref-default', 'default is always there', 'default', ['default'], {})
ref('a2-ref-id', 'a home id gives the first name', ID1, ['abc'], TWO, LG1)
ref('a2-ref-full', 'an account', F1, ['abc'], TWO, LG1)
ref('a2-ref-short', 'an account id alone', A2, ['personal'], TWO, LG3)
ref('a2-ref-several-homes', 'every home of the account, default first, homes without a name last', F1, ['default', 'work', 'zed', ID2],
    {**plain('default', LG1), **home(ID1, 'zed', login=LG1), **plain('work', LG1), **home(ID2, login=LG1), **plain('other', LG2)}, LG1)
ref('a2-ref-short-ambiguous', 'the account id is signed in to two organizations', A1, err('REFERENCE_AMBIGUOUS', None), {**plain('work', LG1), **plain('other', LG2)})
ref('a2-ref-full-of-two', 'with the organization it is clear', F2, ['other'], {**plain('work', LG1), **plain('other', LG2)}, LG2)
ref('a2-ref-account-missing', 'nobody is signed in to it', F2, err('ACCOUNT_NOT_FOUND', None), TWO)
ref('a2-ref-account-replaced', 'settings replace the login of the only home', A2, err('ACCOUNT_NOT_FOUND', None),
    {**plain('personal', LG3), wl('.claude-personal', 'settings.json'): F(jd({'apiKeyHelper': 'x'}))})
ref('a2-ref-id-missing', 'no such home', ID2, err('ACCOUNT_NOT_FOUND', hdir(ID2)), TWO)
ref('a2-ref-id-unnamed', 'a home without a name goes by its id', ID2, [ID2], {**TWO, **home(ID2, login=LG2)}, LG2)
ref('a2-ref-id-unnamed-xdg', 'it is looked for in XDG_DATA_HOME', ID2, [ID2], home(ID2, at='/xdg/' + N + '/homes/' + ID2), env={'XDG_DATA_HOME': '/xdg'})
ref('a2-ref-id-dangling', 'an alias remains, the home is gone', ID1, err('ACCOUNT_UNAVAILABLE', hdir(ID1)), {wl('.claude-work'): L(hdir(ID1))})
ref('a2-ref-alias-dangling', 'the same by name', 'work', err('ACCOUNT_UNAVAILABLE', wl('.claude-work')), {wl('.claude-work'): L(hdir(ID1))})
ref('a2-ref-name-missing', 'no such name', 'gone', err('ACCOUNT_NOT_FOUND', wl('.claude-gone')), TWO)
ref('a2-ref-conflict', 'a name for two directories', 'work', err('ALIAS_CONFLICT', wd('.claude-work')), {**home(ID1, 'work', plat='darwin'), **plain('work', plat='darwin')}, plat='darwin')
ref('a2-ref-conflict-by-id', 'the id still works', ID1, [ID1], {**home(ID1, 'work', plat='darwin'), **plain('work', plat='darwin')}, plat='darwin')
for i, bad in (('upper-id', ID1.upper()), ('long', 'a' * 33), ('empty', ''), ('dot', '.'), ('half', A1 + '.'), ('three', F1 + '.' + O1), ('org-name', A1 + '.work'),
               ('at', '@team'), ('newline', 'work\n'), ('space', ' work')):
    ref('a2-ref-invalid-' + i, 'none of the forms', bad, err('INVALID_NAME', None), TWO)
ref('a2-ref-upper-uuid', 'ids are compared exactly', O2.upper(), err('ACCOUNT_NOT_FOUND', None), plain('work', {'accountUuid': O2, 'organizationUuid': O1}))


def hm(name, plat='linux', id=None, aliases=None, login=None, expected=None, state='ok', kind=None, dir=None):
    a = acc(name, plat, home=id, dir=dir)
    return {'id': id, 'kind': kind or ('managed' if id else 'default' if name == 'default' else 'plain'), 'name': name, 'configDir': a['configDir'],
            'aliases': [name] if aliases is None else aliases, 'login': login, 'expectedLogin': expected, 'state': state}


def homes(id, desc, fs, *expect, **kw):
    mk(id, desc, 'A2 Homes', op('homes'), ok({'homes': list(expect)}), fs=fs, **kw)


homes('a2-homes', 'every home once with its names', {**TWO, **plain('default', LG2), **home(ID2, login=LG1, spec={'login': LG2}), wl('.claude-gone'): L('/mnt/x')},
      hm('default', login=LG2), hm('abc', id=ID1, aliases=['abc', 'work'], login=LG1), hm('gone', state='dangling'), hm('personal', login=LG3),
      hm(ID2, id=ID2, aliases=[], login=LG1, expected=LG2))
homes('a2-homes-none', 'default is always listed', {}, hm('default'))
homes('a2-homes-slot', 'default is a name of the home in the slot', {**home(ID1, 'work', login=LG1), wl('.claude'): L(hdir(ID1)), wl('.claude.json'): L(hdir(ID1) + '/.claude.json')},
      hm('work', id=ID1, aliases=['default', 'work'], login=LG1))
homes('a2-homes-plain-links', 'a plain home with two names', {'/srv/w': D(), wl('.claude-work'): L('/srv/w'), wl('.claude-abc'): L('/srv/w')}, hm('default'), hm('abc', aliases=['abc', 'work']))
homes('a2-homes-darwin', 'aliases kept as files', {**home(ID1, 'work', plat='darwin'), **home(ID2, plat='darwin')}, hm('default', 'darwin'), hm('work', 'darwin', id=ID1),
      hm(ID2, 'darwin', id=ID2, aliases=[]), plat='darwin')
homes('a2-homes-other-entries', 'other things in the homes directory', {hdir('x'): D(), hdir(ID1): F('')}, hm('default'))
homes('a2-homes-bad-spec', 'an invalid spec file records no login', {**plain('work', LG1), wl('.claude-work', '.' + N + '.json'): F('{')}, hm('default'), hm('work', login=LG1))


# ----- create and aliases (A2)
def al(id, desc, o, expect, fs, efs=None, home_=ID1, plat='linux', **kw):
    mk(id, desc, 'A2 Aliases', o, ok({'home': home_, 'aliases': expect}) if isinstance(expect, list) else expect, fs=fs, expectFs=efs, plat=plat, **kw)


def ln(id=ID1, plat='linux'):
    return {'type': 'junction' if plat == 'win32' else 'symlink', 'target': hdir(id, plat)}


W1 = home(ID1, 'work')
W1D = home(ID1, 'work', plat='darwin')
LOCK = {DATA['linux'] + '/aliases.lock': None}
al('a2-alias-add', 'another name for a home', op('add_alias', ref='work', alias='job'), ['job', 'work'], W1, {wl('.claude-job'): ln(), wl('.claude-work'): ln(), **LOCK})
al('a2-alias-add-by-id', 'by home id, to a home without a name', op('add_alias', ref=ID1, alias='job'), ['job'], home(ID1), {wl('.claude-job'): ln()})
al('a2-alias-add-win32', 'a junction on Windows', op('add_alias', ref='work', alias='job'), ['job', 'work'], home(ID1, 'work', plat='win32'),
   {ww('.claude-job'): ln(plat='win32')}, plat='win32')
al('a2-alias-add-darwin', 'a file on macOS, and no link', op('add_alias', ref='work', alias='job'), ['job', 'work'], W1D,
   {afile('job'): {'type': 'file', 'content': ID1 + '\n', 'mode': '0600'}, wd('.claude-job'): None}, plat='darwin')
al('a2-alias-add-darwin-link', 'with a link when asked for', op('add_alias', ref='work', alias='job', link=True), ['job', 'work'], W1D,
   {afile('job'): {'type': 'file', 'content': ID1 + '\n'}, wd('.claude-job'): ln(plat='darwin')}, plat='darwin')
al('a2-alias-add-darwin-link-later', 'a link for an alias the home has', op('add_alias', ref='work', alias='work', link=True), ['work'], W1D,
   {wd('.claude-work'): ln(plat='darwin')}, plat='darwin')
al('a2-alias-add-darwin-link-twice', 'the link is there already', op('add_alias', ref='work', alias='work', link=True), err('ACCOUNT_EXISTS', wd('.claude-work')),
   home(ID1, 'work', plat='darwin', links=('work',)), {wd('.claude-work'): ln(plat='darwin')}, plat='darwin')
al('a2-alias-add-darwin-taken-file', 'the name has a file', op('add_alias', ref='work', alias='job'), err('ACCOUNT_EXISTS', afile('job')), {**W1D, **home(ID2, 'job', plat='darwin')},
   {afile('job'): {'content': ID2 + '\n'}}, plat='darwin')
al('a2-alias-add-darwin-taken-dir', 'the name has a directory', op('add_alias', ref='work', alias='job'), err('ACCOUNT_EXISTS', wd('.claude-job')), {**W1D, **plain('job', plat='darwin')},
   {afile('job'): None}, plat='darwin')
al('a2-alias-add-linux-link-option', 'the option changes nothing on Linux', op('add_alias', ref='work', alias='work', link=True), err('ACCOUNT_EXISTS', wl('.claude-work')), W1, {**LOCK})
al('a2-alias-add-plain', 'a plain home has one name', op('add_alias', ref='personal', alias='job'), err('HOME_NOT_MANAGED', None), plain('personal'), {wl('.claude-job'): None})
al('a2-alias-add-default', 'nor has default another', op('add_alias', ref='default', alias='job'), err('HOME_NOT_MANAGED', None), {})
al('a2-alias-add-default-slot', 'through the slot it means the home there', op('add_alias', ref='default', alias='job'), ['job', 'work'],
   {**W1, wl('.claude'): L(hdir(ID1)), wl('.claude.json'): L(hdir(ID1) + '/.claude.json')}, {wl('.claude-job'): ln()})
al('a2-alias-add-taken', 'the name is a directory', op('add_alias', ref='work', alias='personal'), err('ACCOUNT_EXISTS', wl('.claude-personal')), {**W1, **plain('personal')},
   {wl('.claude-personal'): {'type': 'dir'}})
al('a2-alias-add-taken-dangling', 'or a link to nothing', op('add_alias', ref='work', alias='job'), err('ACCOUNT_EXISTS', wl('.claude-job')), {**W1, wl('.claude-job'): L('/x')})
al('a2-alias-add-invalid', 'an invalid name', op('add_alias', ref='work', alias='Job'), err('INVALID_NAME', None), W1)
al('a2-alias-add-id-as-name', 'an id is not a name', op('add_alias', ref='work', alias=ID2), err('INVALID_NAME', None), W1)
al('a2-alias-add-reserved', 'a reserved name', op('add_alias', ref='work', alias='default'), err('RESERVED_NAME', None), W1)
al('a2-alias-add-missing', 'the home comes first', op('add_alias', ref='gone', alias='Job'), err('ACCOUNT_NOT_FOUND', wl('.claude-gone')), W1)
al('a2-alias-add-lock-busy', 'another change is running', op('add_alias', ref='work', alias='job'), err('LOCK_BUSY', DATA['linux'] + '/aliases.lock'), {**W1, DATA['linux'] + '/aliases.lock': D()},
   {wl('.claude-job'): None, DATA['linux'] + '/aliases.lock': {'type': 'dir'}})

al('a2-alias-rename', 'the new link, then not the old', op('rename_alias', alias='work', to='job'), ['job'], W1, {wl('.claude-job'): ln(), wl('.claude-work'): None, hdir(ID1): {'type': 'dir'}, **LOCK})
al('a2-alias-rename-one-of-two', 'the others stay', op('rename_alias', alias='work', to='job'), ['abc', 'job'], home(ID1, 'work', 'abc'), {wl('.claude-abc'): ln(), wl('.claude-work'): None})
al('a2-alias-rename-win32', 'junctions', op('rename_alias', alias='work', to='job'), ['job'], home(ID1, 'work', plat='win32'), {ww('.claude-job'): ln(plat='win32'), ww('.claude-work'): None}, plat='win32')
al('a2-alias-rename-darwin', 'only the file on macOS', op('rename_alias', alias='work', to='job'), ['job'], W1D, {afile('job'): {'content': ID1 + '\n'}, afile('work'): None, wd('.claude-job'): None}, plat='darwin')
al('a2-alias-rename-darwin-link', 'the link too when there is one', op('rename_alias', alias='work', to='job'), ['job'], home(ID1, 'work', plat='darwin', links=('work',)),
   {afile('job'): {'content': ID1 + '\n'}, afile('work'): None, wd('.claude-job'): ln(plat='darwin'), wd('.claude-work'): None}, plat='darwin')
al('a2-alias-rename-plain', 'the name of a plain home is its directory', op('rename_alias', alias='personal', to='job'), err('HOME_NOT_MANAGED', None), plain('personal'), {wl('.claude-personal'): {'type': 'dir'}})
al('a2-alias-rename-default', 'default keeps its name', op('rename_alias', alias='default', to='job'), err('HOME_NOT_MANAGED', None), {**W1, wl('.claude'): L(hdir(ID1))})
al('a2-alias-rename-by-id', 'a rename takes the alias', op('rename_alias', alias=ID1, to='job'), err('INVALID_NAME', None), W1)
al('a2-alias-rename-taken', 'the new name is in use', op('rename_alias', alias='work', to='abc'), err('ACCOUNT_EXISTS', wl('.claude-abc')), home(ID1, 'work', 'abc'), {wl('.claude-work'): ln()})
al('a2-alias-rename-same', 'to itself', op('rename_alias', alias='work', to='work'), err('ACCOUNT_EXISTS', wl('.claude-work')), W1, {wl('.claude-work'): ln()})
al('a2-alias-rename-slot', 'the slot goes straight to the home and does not notice', op('rename_alias', alias='work', to='job'), ['job'],
   {**W1, wl('.claude'): L(hdir(ID1)), wl('.claude.json'): L(hdir(ID1) + '/.claude.json')}, {wl('.claude'): ln(), wl('.claude-work'): None})
al('a2-alias-rename-slot-through', 'a slot that goes through the alias', op('rename_alias', alias='work', to='job'), err('SLOT_STATE', wl('.claude')),
   {**W1, wl('.claude'): L(wl('.claude-work')), wl('.claude.json'): L(wl('.claude-work', '.claude.json'))}, {wl('.claude-work'): ln(), wl('.claude-job'): None})

al('a2-alias-remove', 'one of two', op('remove_alias', alias='work'), ['abc'], home(ID1, 'work', 'abc'), {wl('.claude-work'): None, wl('.claude-abc'): ln(), hdir(ID1): {'type': 'dir'}, **LOCK})
al('a2-alias-remove-last', 'the last name stays', op('remove_alias', alias='work'), err('LAST_ALIAS', None), W1, {wl('.claude-work'): ln(), **LOCK})
al('a2-alias-remove-dangling', 'a name whose home is gone', op('remove_alias', alias='work'), [], {wl('.claude-work'): L(hdir(ID1))}, {wl('.claude-work'): None})
al('a2-alias-remove-darwin', 'the file and the link', op('remove_alias', alias='work'), ['abc'], home(ID1, 'work', 'abc', plat='darwin', links=('work',)),
   {afile('work'): None, wd('.claude-work'): None}, plat='darwin')
al('a2-alias-remove-darwin-link', 'only the link', op('remove_alias', alias='work', link=True), ['work'], home(ID1, 'work', plat='darwin', links=('work',)),
   {afile('work'): {'type': 'file'}, wd('.claude-work'): None}, plat='darwin')
al('a2-alias-remove-plain', 'never a directory', op('remove_alias', alias='personal'), err('HOME_NOT_MANAGED', None), plain('personal'), {wl('.claude-personal'): {'type': 'dir'}})
al('a2-alias-remove-conflict', 'nor a name for two directories', op('remove_alias', alias='work'), err('ALIAS_CONFLICT', wd('.claude-work')), {**W1D, **plain('work', plat='darwin')},
   {wd('.claude-work'): {'type': 'dir'}, afile('work'): {'type': 'file'}}, plat='darwin')
al('a2-alias-remove-missing', 'no such name', op('remove_alias', alias='gone'), err('ACCOUNT_NOT_FOUND', wl('.claude-gone')), W1)
al('a2-alias-remove-slot-through', 'the slot needs it', op('remove_alias', alias='work'), err('SLOT_STATE', wl('.claude')),
   {**home(ID1, 'work', 'abc'), wl('.claude'): L(wl('.claude-work'))}, {wl('.claude-work'): ln()})

CHAIN = {**W1, wl('.claude-p'): L(wl('.claude-work'))}
al('a2-alias-remove-through', 'another name links to it', op('remove_alias', alias='work'), err('ALIAS_IN_USE', wl('.claude-p')), CHAIN, {wl('.claude-work'): ln()})
al('a2-alias-rename-through', 'the same for a rename', op('rename_alias', alias='work', to='job'), err('ALIAS_IN_USE', wl('.claude-p')), CHAIN, {wl('.claude-work'): ln(), wl('.claude-job'): None})
al('a2-alias-remove-indirect', 'the name that links to another can go', op('remove_alias', alias='p'), ['work'], CHAIN, {wl('.claude-p'): None, wl('.claude-work'): ln()})
al('a2-alias-rename-indirect', 'its new link goes straight to the home', op('rename_alias', alias='p', to='q'), ['q', 'work'], CHAIN, {wl('.claude-p'): None, wl('.claude-q'): ln()})
al('a2-alias-remove-through-relative', 'a relative link counts too', op('remove_alias', alias='work'), err('ALIAS_IN_USE', wl('.claude-p')), {**W1, wl('.claude-p'): L('.claude-work')}, {wl('.claude-work'): ln()})

# the slot holds a home that has no name
NS = {**home(ID1, login=LG1), wl('.claude'): L(hdir(ID1)), wl('.claude.json'): L(hdir(ID1) + '/.claude.json')}
homes('a2-homes-slot-nameless', 'a home in the slot is listed once', NS, hm('default', id=ID1, dir=wl('.claude'), login=LG1))
ref('a2-ref-slot-nameless', 'and an account finds it once', F1, ['default'], NS, LG1)
al('a2-alias-add-slot-nameless', 'it can be given a name', op('add_alias', ref='default', alias='job'), ['job'], NS, {wl('.claude-job'): ln()})

mk('a2-create-xdg', 'the home is made in XDG_DATA_HOME', 'A2 Create', op('create', name='work'), ok({'name': 'work', 'home': HID, 'configDir': '/xdg/' + N + '/homes/' + HID}),
   fs={'/xdg': D()}, env={'XDG_DATA_HOME': '/xdg'}, expectFs={'/xdg/' + N: {'type': 'dir', 'mode': '0700'}, '/xdg/' + N + '/homes': {'type': 'dir', 'mode': '0700'},
   wl('.claude-work'): {'type': 'symlink', 'target': '/xdg/' + N + '/homes/' + HID}})
mk('a2-create-xdg-missing', 'a missing data directory outside home is not made', 'A2 Create', op('create', name='work'), err('IO_ERROR'), env={'XDG_DATA_HOME': '/gone/xdg'}, expectFs={wl('.claude-work'): None})
mk('a2-create-exists-alias-file', 'an alias file has the name', 'A2 Create', op('create', name='work'), err('ACCOUNT_EXISTS', afile('work')), fs=W1D, plat='darwin')


# ----- the login a home is meant for (A3)
def cl(id, desc, r, expect, fs, efs=None, **kw):
    mk(id, desc, 'A3', op('confirm_login', ref=r), ok({'login': expect}) if 'accountUuid' in expect else expect, fs=fs, expectFs=efs, **kw)


SF = '.' + N + '.json'
cl('a3-confirm-login', 'the current login is recorded', 'work', LG1, plain('work', LG1), {wl('.claude-work', SF): {'contentJson': {'version': 1, 'login': LG1}}})
cl('a3-confirm-login-by-id', 'by home id, the rest of the file kept', ID1, LG2, home(ID1, 'work', login=LG2, spec={'login': LG1, 'x': 1}),
   {hdir(ID1) + '/' + SF: {'contentJson': {'version': 1, 'login': LG2, 'x': 1}}})
cl('a3-confirm-login-none', 'nobody is signed in', 'work', err('LOGIN_UNKNOWN', wl('.claude-work', '.claude.json')), plain('work'), {wl('.claude-work', SF): None})
cl('a3-confirm-login-several', 'one home is needed', F1, err('REFERENCE_AMBIGUOUS', None), {**plain('work', LG1), **plain('abc', LG1)})
for i, v, good in (('ok', LG1, True), ('extra', {**LG1, 'x': 1}, True), ('null', None, False), ('text', F1, False), ('partial', {'accountUuid': A1}, False), ('bad-id', {**LG1, 'accountUuid': '../x'}, False)):
    mk('a3-login-key-' + i, 'the recorded login', 'A3', op('spec_file', name='work'), ok({'version': 1, 'login': v}) if good else err('SPEC_FILE_INVALID', wl('.claude-work', SF)),
       fs=plain('work', spec={'login': v}))


# ----- resolve with homes (A4)
def launch4(w, name, id):
    if not id:
        return launch(w, name)
    return {'set': {'CLAUDE_CONFIG_DIR': hdir(id, w.plat)}, 'unset': ['CLAUDE_CODE_MULTI_ACCOUNT', 'CLAUDE_CODE_MULTI_ACCOUNT_SOURCE', 'CLAUDE_SECURESTORAGE_CONFIG_DIR']}


def res(id, desc, fs, name, source, home_=None, plat='linux', env=None, cwd=None, over=None, sec='A4'):
    w = W(plat)
    o = {'home': home_}
    if home_:
        o.update(configDir=hdir(home_, plat), globalConfig=hdir(home_, plat) + w.sep + '.claude.json', launchEnv=launch4(w, name, home_))
    e = rr(w, name, source, **{**o, **(over or {})})
    mk(id, desc, sec, op('resolve'), ok(e), fs=fs, plat=plat, env=env, cwd=cwd)


def rerr(id, desc, fs, code, path=UNSET, plat='linux', env=None, cwd=None):
    mk(id, desc, 'A4', op('resolve'), err(code, path), fs=fs, plat=plat, env=env, cwd=cwd)


P = wl('proj')
MK = P + '/.' + N
CD = 'CLAUDE_CONFIG_DIR'
CM = 'CLAUDE_CODE_MULTI_ACCOUNT'
NC = ['NON_CANONICAL_CONFIG_DIR']


def at(target):
    return {P: D(), MK: F(target + '\n')}


MF = {'matchedPath': MK}
res('a4-home-config-dir', 'the path of a managed home is canonical', W1, 'work', 'config-dir', ID1, env={CD: hdir(ID1)})
res('a4-home-config-dir-aliases', 'it goes by the first name', home(ID1, 'work', 'abc'), 'abc', 'config-dir', ID1, env={CD: hdir(ID1)})
res('a4-home-config-dir-unnamed', 'or by its id', home(ID1), ID1, 'config-dir', ID1, env={CD: hdir(ID1)})
res('a4-home-config-dir-slash', 'a trailing separator is another text', W1, 'work', 'config-dir', ID1, env={CD: hdir(ID1) + '/'},
    over={'configDir': hdir(ID1) + '/', 'canonical': False, 'reason': 'not-normalized', 'warnings': NC})
res('a4-home-config-dir-unnamed-slash', 'also without a name', home(ID1), ID1, 'config-dir', ID1, env={CD: hdir(ID1) + '/'},
    over={'configDir': hdir(ID1) + '/', 'canonical': False, 'reason': 'not-normalized', 'warnings': NC})
AP = {'configDir': wl('.claude-work'), 'canonical': False, 'reason': 'alias-path', 'warnings': NC, 'globalConfig': wl('.claude-work', '.claude.json')}
res('a4-home-alias-path', 'started through the link', W1, 'work', 'config-dir', ID1, env={CD: wl('.claude-work')}, over=AP)
res('a4-home-alias-path-named', 'a 0.3 tool also sets the name', W1, 'work', 'config-dir', ID1, env={CD: wl('.claude-work'), CM: 'work'}, over=AP)
res('a4-home-alias-path-second', 'the link says which alias', home(ID1, 'work', 'abc'), 'work', 'config-dir', ID1, env={CD: wl('.claude-work')}, over={**AP, 'aliasOf': 'abc'})
res('a4-home-alias-path-darwin', 'on macOS that is another login', home(ID1, 'work', plat='darwin', links=('work',)), 'work', 'config-dir', ID1, plat='darwin',
    env={CD: wd('.claude-Work')}, over={**AP, 'configDir': wd('.claude-Work'), 'globalConfig': wd('.claude-Work', '.claude.json')})
res('a4-home-config-dir-gone', 'a managed path without a directory', {}, None, 'config-dir', env={CD: hdir(ID1)},
    over={'configDir': hdir(ID1), 'canonical': False, 'reason': 'foreign', 'warnings': NC, 'exists': False, 'launchEnv': None, 'globalConfig': hdir(ID1) + '/.claude.json'})
res('a4-home-both-id', 'the variable may hold a home id', W1, 'work', 'config-dir', ID1, env={CD: hdir(ID1), CM: ID1})
res('a4-home-both-account', 'or an account, also one with several homes', {**home(ID1, 'work', login=LG1), **plain('abc', LG1)}, 'work', 'config-dir', ID1, env={CD: hdir(ID1), CM: F1})
rerr('a4-home-both-conflict', 'they name different homes', {**W1, **home(ID2, 'abc')}, 'ENV_CONFLICT', None, env={CD: hdir(ID1), CM: ID2})
rerr('a4-home-both-dangling', 'both name a home that is gone', {wl('.claude-work'): L(hdir(ID1))}, 'ACCOUNT_UNAVAILABLE', wl('.claude-work'), env={CD: hdir(ID1), CM: 'work'})
res('a4-home-env', 'only the variable, with an id', W1, 'work', 'env', ID1, env={CM: ID1})
res('a4-home-marker-id', 'a marker with a home id', {**W1, **at(ID1)}, 'work', 'marker-file', ID1, cwd=P, over={**MF, 'candidates': [ID1]})
res('a4-home-marker-alias', 'a marker with an alias', {**W1, **at('work')}, 'work', 'marker-file', ID1, cwd=P, over=MF)
res('a4-home-marker-account', 'a marker with an account', {**plain('work', LG1), **at(F1)}, 'work', 'marker-file', cwd=P, over={**MF, 'candidates': [F1]})
res('a4-home-marker-list', 'a list of references', {**W1, **plain('abc', LG1), **at(ID1 + ', ' + A1 + ', ' + ID2)}, 'work', 'marker-file', ID1, cwd=P,
    over={**MF, 'candidates': [ID1, A1, ID2], 'warnings': ['CANDIDATE_UNAVAILABLE']})
rerr('a4-home-marker-ambiguous', 'a marker needs one home', {**plain('work', LG1), **plain('abc', LG1), **at(F1)}, 'REFERENCE_AMBIGUOUS', MK, cwd=P)
rerr('a4-home-marker-account-missing', 'the account is not here', at(F1), 'ACCOUNT_NOT_FOUND', MK, cwd=P)
rerr('a4-home-marker-id-missing', 'the home is not here', at(ID1), 'ACCOUNT_NOT_FOUND', MK, cwd=P)
rerr('a4-home-marker-bad', 'not a reference', {**W1, **at('h.xyz')}, 'MARKER_INVALID', MK, cwd=P)
res('a4-home-claim', 'claims are those of the home', {**home(ID1, 'work', 'abc', spec={'directories': [P]}), P: D()}, 'abc', 'claim', ID1, cwd=P, over={'matchedPath': P})
res('a4-home-claim-unnamed', 'a home without a name claims nothing', {**home(ID1, spec={'directories': [P]}), P: D()}, 'default', 'default', cwd=P)
res('a4-home-slot', 'default while the slot holds a managed home', {**W1, wl('.claude'): L(hdir(ID1))}, 'default', 'default',
    over={'home': ID1, 'aliasOf': 'work'})

# the login it is meant for
OTHER = {'warnings': ['LOGIN_MISMATCH']}
res('a4-login-same', 'the login that is meant', {**plain('work', LG1, spec={'login': LG1}), **at('work')}, 'work', 'marker-file', cwd=P, over=MF)
rerr('a4-login-marker', 'a marker does not start another account', {**plain('work', LG2, spec={'login': LG1}), **at('work')}, 'LOGIN_MISMATCH', wl('.claude-work', SF), cwd=P)
rerr('a4-login-claim', 'nor does a claim', {**plain('work', LG2, spec={'login': LG1, 'directories': [P]}), P: D()}, 'LOGIN_MISMATCH', wl('.claude-work', SF), cwd=P)
res('a4-login-env', 'the variable gives a warning', plain('work', LG2, spec={'login': LG1}), 'work', 'env', env={CM: 'work'}, over=OTHER)
res('a4-login-config-dir', 'so does CLAUDE_CONFIG_DIR', plain('work', LG2, spec={'login': LG1}), 'work', 'config-dir', env={CD: wl('.claude-work')}, over=OTHER)
res('a4-login-default', 'and default when nothing chose it', plain('default', LG2, spec={'login': LG1}), 'default', 'default', over=OTHER)
res('a4-login-signed-out', 'nobody is signed in', {**plain('work', spec={'login': LG1}), **at('work')}, 'work', 'marker-file', cwd=P, over=MF)
res('a4-login-unreadable', 'who is signed in is not known', {**plain('work', spec={'login': LG1}), wl('.claude-work', '.claude.json'): F('{'), **at('work')}, 'work', 'marker-file', cwd=P,
    over={**MF, 'warnings': ['LOGIN_UNKNOWN']})
res('a4-login-replaced', 'settings replace the login', {**plain('work', LG2, spec={'login': LG1}), wl('.claude-work', 'settings.json'): F(jd({'apiKeyHelper': 'x'})), **at('work')}, 'work',
    'marker-file', cwd=P, over={**MF, 'overriddenBy': ['apiKeyHelper']})
res('a4-login-list-later', 'a later entry gets a warning', {**plain('work'), **plain('abc', LG2, spec={'login': LG1}), **at('work, abc')}, 'work', 'marker-file', cwd=P,
    over={**MF, **OTHER, 'candidates': ['work', 'abc']})


# ----- the other operations take references
def o(id, desc, sec, op_, expect, fs, efs=None, **kw):
    mk(id, desc, sec, op_, expect if 'error' in expect else ok(expect), fs=fs, expectFs=efs, **kw)


o('b1-home-env', 'the path says which home', 'B1', op('env', name='work'), {**launch4(wl, 'work', ID1), 'overriddenBy': []}, W1)
o('b1-home-env-id', 'by id, also when it is not there', 'B1', op('env', name=ID1), {**launch4(wl, ID1, ID1), 'overriddenBy': []}, {})
o('b1-home-env-account', 'an account must be there', 'B1', op('env', name=F1), err('ACCOUNT_NOT_FOUND', None), {})
o('b1-home-env-darwin', 'never through the link', 'B1', op('env', name='work'), {**launch4(wd, 'work', ID1), 'overriddenBy': []}, home(ID1, 'work', plat='darwin', links=('work',)), plat='darwin')
import hashlib as _h
o('b1-home-keychain', 'the keychain item is that of the path of the home', 'B1', op('credential_locations', name='work'),
  {'locations': [{'keychain': {'service': 'Claude Code-credentials-' + _h.sha256(hdir(ID1, 'darwin').encode()).hexdigest()[:8], 'account': 'p'}}, {'file': hdir(ID1, 'darwin') + '/.credentials.json'}]},
  W1D, plat='darwin', env={'USER': 'p'})


def sel(name, id=None, login=None):
    a = acc(name, home=id)
    return {'name': name, 'home': id, 'configDir': a['configDir'], 'globalConfig': wl('.claude.json') if name == 'default' else a['configDir'] + '/.claude.json', 'login': login}


o('b1-home-select-all', 'homes with a name', 'B1', op('select_accounts'), {'accounts': [sel('default'), sel('abc', ID1, LG1), sel('personal', login=LG3)]}, {**TWO, **home(ID2)})
o('b1-home-select-refs', 'an account means all its homes', 'B1', op('select_accounts', names=[F1, ID2, 'work']), {'accounts': [sel('abc', ID1, LG1), sel('zed', login=LG1), sel(ID2, ID2)]},
  {**TWO, **plain('zed', LG1), **home(ID2)})

UN = '2026-12-20T12:00:00Z'
SHARE = {**home(ID1, 'work', login=LG1), **plain('abc', LG1)}
LF = wl('.local', 'state', N, 'limits', F1 + '.json')
LIM = {'window': 'five_hour', 'model': None, 'until': '2026-12-20T17:00:00Z'}
LDOC = {'version': 1, **LG1, 'limits': [LIM]}
o('b5-home-available-account', 'limits are those of the account, however many homes it has', 'B5', op('available', name=F1), {'available': False}, {**SHARE, LF: F(jd(LDOC))}, now=UN)
o('b5-home-available-id', 'by home id', 'B5', op('available', name=ID1), {'available': False}, {**SHARE, LF: F(jd(LDOC))}, now=UN)
o('b5-home-mark-account', 'recorded for the account', 'B5', op('mark_limited', name=A1, entry=LIM), {'limits': [{**LIM, 'updatedAt': UN}]}, SHARE, {LF: {'contentJson': {**LDOC, 'limits': [{**LIM, 'updatedAt': UN}]}}}, now=UN)
o('b2-home-login-several', 'one home is needed', 'B2', op('login', name=F1), err('REFERENCE_AMBIGUOUS', None), SHARE)
o('b2-home-login-id', 'by home id', 'B2', op('login', name=ID1), LG1, SHARE)


def cache(ms, pct):
    return {'fetchedAtMs': ms, 'accountUuid': A1, 'utilization': {'five_hour': {'utilization': pct, 'resets_at': None}}}


T0 = 1797768000000  # the time in UN
for i, a, b, want in (('fresher', T0 - 1000, T0 - 2000, 'a'), ('second', T0 - 5000, T0 - 2000, 'b'), ('not-stale', T0 + 9000, T0 - 2000, 'b')):
    ca, cb = cache(a, 10), cache(b, 20)
    d = ca if want == 'a' else cb
    ms = d['fetchedAtMs']
    o('b2-home-usage-' + i, 'the freshest cache of the homes', 'B2', op('usage', name=F1),
      {'source': 'claude-code', 'fetchedAt': '2026-12-20T11:59:%02d.000Z' % (60 - (T0 - ms) // 1000), 'data': d, 'windows': {'five_hour': {'utilization': d['utilization']['five_hour']['utilization'], 'resetsAt': None}},
       'limits': [], 'stale': False},
      {wl('.claude-a', '.claude.json'): gconf(LG1, cachedUsageUtilization=ca), wl('.claude-b', '.claude.json'): gconf(LG1, cachedUsageUtilization=cb)}, now=UN)

o('b6-home-pick-from', 'references in a list, given back as they are', 'B6', op('pick_from', candidates=[ID2, F2, ID1]), {'account': ID1}, W1, now=UN)
o('b6-home-pick-from-other-login', 'a home where someone else is signed in is skipped', 'B6', op('pick_from', candidates=['work', 'abc']), {'account': 'abc'},
  {**plain('work', LG2, spec={'login': LG1}), **plain('abc')}, now=UN)
o('b6-home-next-from', 'current is matched by home', 'B6', op('next_from', candidates=['work', ID2], current=ID1), {'account': ID2}, {**W1, **home(ID2)}, now=UN)
o('b6-home-pick-other-login', 'also a member of a pool', 'B6', op('pick', pool='team'), {'account': 'work'},
  {**plain('abc', LG2, spec={'pool': 'team', 'login': LG1}), **plain('work', spec={'pool': 'team'})}, now=UN)
o('b6-home-next-id', 'current by id', 'B6', op('next', pool='team', current=ID1), {'account': 'zed'},
  {**home(ID1, 'work', spec={'pool': 'team'}), **plain('abc', spec={'pool': 'team'}), **plain('zed', spec={'pool': 'team'})}, now=UN)

o('b6-home-next-alias', 'current by a name that is not the first', 'B6', op('next', pool='team', current='work'), {'account': 'zed'},
  {**home(ID1, 'work', 'job', spec={'pool': 'team'}), **plain('abc', spec={'pool': 'team'}), **plain('zed', spec={'pool': 'team'})}, now=UN)

# the slot
SL = {wl('.claude'): L(hdir(ID1)), wl('.claude.json'): L(hdir(ID1) + '/.claude.json')}
o('b7-home-slot', 'straight to a managed home', 'B7', op('slot'), {'state': 'managed', 'name': 'work', 'home': ID1}, {**W1, **SL})
o('b7-home-slot-unnamed', 'which has no name', 'B7', op('slot'), {'state': 'managed', 'name': ID1, 'home': ID1}, {hdir(ID1): D(), **SL})
o('b7-home-slot-through', 'through an alias, as 0.3 tools make it', 'B7', op('slot'), {'state': 'managed', 'name': 'work', 'home': ID1},
  {**W1, wl('.claude'): L(wl('.claude-work')), wl('.claude.json'): L(wl('.claude-work', '.claude.json'))})
o('b7-home-slot-mixed', 'the two links must go the same way', 'B7', op('slot'), {'state': 'broken', 'name': None, 'home': None}, {**W1, **SL, wl('.claude.json'): L(wl('.claude-work', '.claude.json'))})
o('b7-home-slot-gone', 'the home is gone', 'B7', op('slot'), {'state': 'broken', 'name': None, 'home': None}, SL)
TO2 = {wl('.claude'): {'target': hdir(ID2)}, wl('.claude.json'): {'target': hdir(ID2) + '/.claude.json'}}
for i, r in (('alias', 'abc'), ('id', ID2), ('account', F2)):
    o('b7-home-activate-' + i, 'the links go straight to the home', 'B7', op('activate', name=r), {'state': 'managed', 'name': 'abc', 'home': ID2}, {**W1, **SL, **home(ID2, 'abc', login=LG2)}, TO2)
o('b7-home-activate-plain', 'from a managed home to a plain one', 'B7', op('activate', name='abc'), {'state': 'managed', 'name': 'abc', 'home': None}, {**W1, **SL, **plain('abc')},
  {wl('.claude'): {'target': wl('.claude-abc')}, wl('.claude.json'): {'target': wl('.claude-abc', '.claude.json')}})
o('b7-home-activate-win32', 'junctions', 'B7', op('activate', name='abc'), {'state': 'managed', 'name': 'abc', 'home': ID2},
  {**home(ID1, 'work', plat='win32'), **home(ID2, 'abc', plat='win32'), ww('.claude'): J(hdir(ID1, 'win32')), ww('.claude.json'): L(ww.j(hdir(ID1, 'win32'), '.claude.json'))},
  {ww('.claude'): {'type': 'junction', 'target': hdir(ID2, 'win32')}}, plat='win32')

# sessions
SID = '4f1c2b9e-0d7a-4c55-9a51-6c2f6f0f3b10'
TJ = '/projects/-w/' + SID + '.jsonl'
LINE = jd({'type': 'session-owner', **LG1, 'cwd': '/w'}) + '\n'
HP = wl('.local', 'state', N, 'hops')
SW = {**home(ID1, 'work', 'abc', login=LG1), hdir(ID1) + TJ: F(LINE), **plain('zed', LG3)}
FR = {'account': 'abc', 'sessionId': SID, **LG1, 'home': ID1}
TOZ = {'account': 'zed', 'sessionId': SID, **LG3}
HOP = {'version': 1, 'via': 'switch', 'at': NOW, 'from': FR, 'to': TOZ}
FL = '20261006T120000Z-1.json'
PLAN = {'cwd': '/w', 'args': ['--resume', SID, '--allow-account-switch']}
o('b4-home-locate', 'the entry says which home', 'B4', op('locate_session', id=SID),
  {'entries': [{'account': 'abc', 'home': ID1, 'slug': '-w', 'transcriptPath': hdir(ID1) + TJ, 'mtime': '2026-10-06T12:00:00.000Z', 'cwd': '/w', 'status': 'none', 'owner': LG1, 'orgsSeen': [O1]}]}, SW)
o('b4-home-sessions-all', 'also in the list of a directory', 'B4', op('sessions_for_all', cwd='/w'), {'sessions': [{'account': 'abc', 'home': ID1, 'id': SID, 'mtime': '2026-10-06T12:00:00.000Z'}]}, SW)
for i, r in (('id', ID1), ('alias', 'work'), ('account', F1)):
    o('b8-home-move-' + i, 'the record keeps the home', 'B8', op('move_session', ref=r + ':' + SID, to='zed'),
      {'hop': HOP, 'copied': [TJ[1:]], 'skipped': [], 'resume': PLAN}, SW, {HP + '/' + FL: {'contentJson': HOP}, wl('.claude-zed') + TJ: {'content': LINE}})
o('b8-home-move-account-several', 'the home that holds the session', 'B8', op('move_session', ref=F1 + ':' + SID, to='zed'),
  {'hop': HOP, 'copied': [TJ[1:]], 'skipped': [], 'resume': PLAN}, {**SW, **plain('aaa', LG1)}, {HP + '/' + FL: {'contentJson': HOP}})
o('b8-home-move-account-none', 'no home of the account holds it', 'B8', op('plan_move', ref=F1 + ':nope', to='zed'), err('SESSION_NOT_FOUND', None), {**SW, **plain('aaa', LG1)})
o('b8-home-move-account-both', 'two of them hold it', 'B8', op('plan_move', ref=F1 + ':' + SID, to='zed'), err('REFERENCE_AMBIGUOUS', None),
  {**SW, **plain('aaa', LG1), wl('.claude-aaa') + TJ: F(LINE)})
o('b8-home-move-same', 'two names of one home', 'B8', op('plan_move', ref='work:' + SID, to=ID1), err('SAME_ACCOUNT', None), SW)
o('b4-home-handover', 'handover by references', 'B4', op('handover_session', id=SID, **{'from': ID1, 'to': LG3['accountUuid']}), {'copied': [TJ[1:]], 'skipped': []}, SW, {wl('.claude-zed') + TJ: {'content': LINE}})
REC = {HP + '/' + FL: F(jd({**HOP, 'from': {**FR, 'account': 'oldname'}}))}
for i, r in (('id', ID1), ('alias', 'work'), ('target', 'zed'), ('account', F1)):
    o('b8-home-hops-' + i, 'found after a rename', 'B8', op('hops_of', ref=r + ':' + SID), {'hops': [{**HOP, 'from': {**FR, 'account': 'oldname'}, 'file': FL}]}, {**SW, **REC})
o('b8-home-hops-old-name', 'a name that is gone finds nothing', 'B8', op('hops_of', ref='oldname:' + SID), {'hops': []}, {**SW, **REC})
OLD = {HP + '/' + FL: F(jd({**HOP, 'from': {k: v for k, v in {**FR, 'account': 'work'}.items() if k != 'home'}}))}
o('b8-home-hops-by-name', 'a record without a home goes by name', 'B8', op('hops_of', ref=ID1 + ':' + SID), {'hops': [{**HOP, 'from': {k: v for k, v in {**FR, 'account': 'work'}.items() if k != 'home'}, 'file': FL}]}, {**SW, **OLD})
o('b8-home-ancestors', 'lineage survives a rename', 'B8', op('ancestors', ref='zed:' + SID),
  {'entries': [{'account': 'abc', 'sessionId': SID, 'via': None, 'found': True}, {'account': 'zed', 'sessionId': SID, 'via': 'switch', 'found': True}]},
  {**SW, **REC, wl('.claude-zed') + TJ: F(LINE)})
for i, r in (('id', ID1), ('full', F1), ('short', A1)):
    mk('a6-home-' + i, 'every form of a reference', 'A6', op('parse_session_ref', ref=r + ':' + SID), ok({'account': r, 'sessionId': SID}))
    mk('a6-home-format-' + i, 'and back', 'A6', op('format_session_ref', account=r, sessionId=SID), ok({'ref': r + ':' + SID}))
mk('a6-home-bad', 'not a reference', 'A6', op('parse_session_ref', ref='h.x:' + SID), err('INVALID_SESSION_REF', None))
o('a3-home-claim', 'claiming by id writes in the home', 'A3', op('claim', name=ID1, dir='/w'), {'directories': ['/w']}, W1, {hdir(ID1) + '/' + SF: {'contentJson': {'version': 1, 'directories': ['/w']}}})
