"""Names that follow ~/.claude, and what a program that shows many accounts needs (spec v0.5)."""
import ntpath
import posixpath
from gen_lib import *
from gen_v4 import *
from gen_v5 import *
from gen_v4 import o

# ----- a name that follows ~/.claude (A2)
CUR = {wl('.claude-current'): L(wl('.claude'))}
CD, CDW = ['current', 'default'], ['current', 'default', 'work']
FOLLOWS = {**PLAIN_SLOT, **CUR}
FW = entry('work', LG1, aliases=CDW)
detect('follows-slot', 'a name that goes through ~/.claude is only one more name', FOLLOWS, [FW])
detect('follows-relative', 'by a relative link', {**PLAIN_SLOT, wl('.claude-current'): L('.claude')}, [FW])
detect('follows-relative-up', 'also one that goes up first', {**PLAIN_SLOT, wl('.claude-current'): L('../p/./.claude/')}, [FW])
detect('follows-chain', 'through another such name', {**FOLLOWS, wl('.claude-a'): L(wl('.claude-current'))}, [{**FW, 'aliases': ['a', *CDW]}])
detect('follows-chain-elsewhere', 'or through a link somewhere else', {**PLAIN_SLOT, '/srv/l': L(wl('.claude')), wl('.claude-current'): L('/srv/l')}, [FW])
detect('follows-parent-link', 'the entry counts and not how the link spells it', {**PLAIN_SLOT, '/srv/h': L(wl()), wl('.claude-current'): L('/srv/h/.claude')}, [FW])
detect('follows-home-link', 'a home directory with two spellings', {'/data/p': D(), '/home/q': L('/data/p'), '/data/p/.claude': L('/home/q/.claude-work'), '/data/p/.claude-work/.claude.json': gconf(LG1),
       '/data/p/.claude.json': L('/home/q/.claude-work/.claude.json'), '/data/p/.claude-current': L('/data/p/.claude')},
       [entry('work', LG1, dir='/home/q/.claude-work', key='/data/p/.claude-work', aliases=CDW)], home='/home/q', nohome=True)
FHOME = {**SLOTTED, **CUR}
FWH = entry('work', LG1, id=ID1, aliases=CDW)
detect('follows-slot-home', 'a managed home in the slot', FHOME, [FWH])
detect('follows-slot-home-two-names', 'its first other name represents it', {**FHOME, wl('.claude-zed'): L(hdir(ID1))}, [{**FWH, 'aliases': [*CDW, 'zed']}])
FONLY = {**home(ID1, login=LG1), **SLOT, **CUR}
detect('follows-slot-home-only-name', 'without another name it is default, started by its own path', FONLY, [entry('default', LG1, id=ID1, aliases=CD)])
FHAND = {**home(ID1, login=LG2), wl('.claude'): L(hdir(ID1)), wl('.claude.json'): gconf(LG1), **CUR}
FHD = entry('default', LG1, id=ID1, dir=wl('.claude'), key=hdir(ID1), aliases=CD, globalConfig=wl('.claude.json'), launchEnv=go_plain())
detect('follows-hand-linked-home', 'linked by hand it is started as plain claude', FHAND, [FHD])
detect('follows-hand-linked-home-named', 'and with another name by its path', {**FHAND, wl('.claude-work'): L(hdir(ID1))}, [entry('work', LG2, id=ID1, aliases=CDW)],
       {**FHD, 'name': 'work', 'aliases': CDW})
FOUT = {'/srv/dot': D(), wl('.claude'): L('/srv/dot'), wl('.claude.json'): gconf(LG1), **CUR}
FD = entry('default', LG1, aliases=CD, key='/srv/dot')
detect('follows-outside', 'a directory elsewhere has only default', FOUT, [FD])
detect('follows-outside-own-config', 'also with a global config of its own', {**FOUT, '/srv/dot/.claude.json': gconf(LG2)}, [FD])
detect('follows-linked', 'an account that only plain claude has used', {**LINKED, **CUR}, [{**LW, 'aliases': CDW}], {**LW, 'aliases': CDW, 'configDir': wl('.claude')})
detect('follows-not-sub', 'a directory below ~/.claude is another one', {**PLAIN_SLOT, wl('.claude-work', 'sub', '.claude.json'): gconf(LG2), wl('.claude-current'): L(wl('.claude', 'sub'))},
       [entry('current', LG2, key=wl('.claude-work', 'sub')), entry('work', LG1, aliases=ALIASES)], entry('work', LG1, aliases=ALIASES))
detect('follows-not-directory', 'when ~/.claude is a directory no name follows it', {**DEF, **CUR},
       [entry('current', LG1, aliases=CD, key=wl('.claude'), globalConfig=wl('.claude.json'), launchEnv=go_plain())],
       entry('current', LG1, aliases=CD, configDir=wl('.claude'), key=wl('.claude'), globalConfig=wl('.claude.json'), launchEnv=go_plain()))
detect('follows-not-same-target', 'nor does a link that leads to the same directory by itself', {**PLAIN_SLOT, wl('.claude-current'): L(wl('.claude-work'))},
       [entry('current', LG1, key=wl('.claude-work'), aliases=CDW)], entry('current', LG1, key=wl('.claude-work'), aliases=CDW))
detect('follows-win32', 'a junction', {**plain('work', LG1, 'win32'), ww('.claude'): J(ww('.claude-work')), ww('.claude.json'): L(ww('.claude-work', '.claude.json')), ww('.claude-current'): J(ww('.CLAUDE'))},
       [entry('work', LG1, 'win32', aliases=CDW)], plat='win32')
detect('follows-darwin', 'on macOS', {**plain('work', LG1, 'darwin'), wd('.claude'): L(wd('.claude-work')), wd('.claude-current'): L(wd('.claude'))}, [entry('work', LG1, 'darwin', aliases=CDW)],
       entry('work', None, 'darwin', aliases=CDW, configDir=wd('.claude'), globalConfig=wd('.claude.json'), launchEnv=go_plain()), plat='darwin')
detect('follows-darwin-alias-file', 'an alias file of the same name is still another entry', {**home(ID1, 'current', plat='darwin', login=LG1), **plain('work', LG2, 'darwin'), wd('.claude'): L(wd('.claude-work')),
       wd('.claude-current'): L(wd('.claude'))}, [entry('work', LG2, 'darwin', aliases=ALIASES), entry(ID1, LG1, 'darwin', id=ID1)],
       entry('work', None, 'darwin', aliases=ALIASES, configDir=wd('.claude'), globalConfig=wd('.claude.json'), launchEnv=go_plain()), unavailable=[gone('current', 'conflict', 'darwin', key=wd('.claude-work'))], plat='darwin')
detect('follows-config-dir', 'CLAUDE_CONFIG_DIR with the name is the real account', FOLLOWS, [FW],
       {**FW, 'configDir': wl('.claude-current'), 'globalConfig': wl('.claude-current', '.claude.json'), 'launchEnv': go_dir(wl('.claude-current'), 'work')}, env=env(dir=wl('.claude-current')))
FCLOSED = {wl('.claude-work'): D(unreadable=True), wl('.claude'): L(wl('.claude-work')), wl('.claude.json'): gconf(LG1), **CUR}
WORK_KEY = {'key': wl('.claude-work')}
FGONE = [gone('default', 'unreadable', **WORK_KEY), gone('current', 'unreadable', **WORK_KEY), gone('work', 'unreadable')]
detect('follows-closed', 'when it cannot be looked into the name is listed with its state', FCLOSED, [], entry('default', LG1, key=wl('.claude-work'), aliases=CD), unavailable=FGONE)
detect('follows-dangling', 'and when it leads nowhere', {wl('.claude'): L('/mnt/c'), wl('.claude.json'): gconf(LG1), **CUR}, [], entry('default', LG1, key='/mnt/c', aliases=CD),
       unavailable=[gone('default', 'dangling', key='/mnt/c'), gone('current', 'dangling', key='/mnt/c')])
detect('follows-loop', '~/.claude goes through the name itself', {wl('.claude'): L(wl('.claude-current')), wl('.claude.json'): gconf(LG1), **CUR}, [], entry('default', LG1, aliases=CD),
       unavailable=[gone('default', 'dangling'), gone('current', 'dangling')])


def listed(id, desc, fs, *accs, **kw):
    mk('a2-discover-follows-' + id, desc, 'A2 Discovery', op('discover'), ok({'accounts': list(accs), 'conflicts': [], 'warnings': []}), fs=fs, **kw)


def fa(name, of, **k):
    return acc(name, aliasOf=of, hasG=True, **k)


listed('slot', 'listed as a name of the account that is active', FOLLOWS, fa('default', 'work'), fa('current', 'work', dir=wl('.claude-work')), fa('work', None))
listed('slot-home', 'with its managed home', FHOME, fa('default', 'work', home=ID1, dir=wl('.claude')), fa('current', 'work', home=ID1), fa('work', None, home=ID1))
listed('outside', 'with no other name it is one of default', FOUT, fa('default', None), fa('current', 'default', dir=wl('.claude')))
listed('closed', 'with its own state', FCLOSED, acc('default', state='unreadable'), acc('current', state='unreadable'), acc('work', state='unreadable'))
homes('a2-homes-follows-slot', 'one home with every name', FOLLOWS, hm('work', aliases=CDW, login=LG1))
homes('a2-homes-follows-only-name', 'a managed home in the slot without another name', FONLY, {**hm('default', id=ID1, aliases=CD, login=LG1, kind='managed'), 'configDir': wl('.claude')})
homes('a2-homes-follows-outside', 'a directory elsewhere', FOUT, hm('default', aliases=CD, login=LG1))

# the name as a reference
ref('a2-ref-follows', 'it means the account that is active', 'current', ['work'], FOLLOWS, LG1)
ref('a2-ref-follows-default', 'which is default when it has no other name', 'current', ['default'], FOUT, LG1)
ref('a2-ref-follows-closed', 'unless that cannot be looked into', 'current', err('ACCOUNT_UNAVAILABLE', wl('.claude-current')), FCLOSED)
select('follows', 'by the name', FOLLOWS, ['current', 'work', 'default'], [FW])
select('follows-all', 'and all of them', {**FOLLOWS, **plain('job', LG2)}, None, [entry('job', LG2), FW])


def env_of(id, desc, name, change, fs, **kw):
    mk('b1-env-' + id, desc, 'B1 env', op('env', name=name), ok({**change, 'overriddenBy': []}), fs=fs, **kw)


env_of('follows', 'started by the path of the account that is active', 'current', GO_WORK, FOLLOWS)
env_of('follows-home', 'or of its home', 'current', go_dir(hdir(ID1)), FHOME)
env_of('follows-only-name', 'the same as env of default', 'current', go_plain(), FONLY)
env_of('follows-outside', 'as plain claude', 'current', go_plain(), FOUT)
env_of('follows-closed', 'also when it cannot be looked into', 'current', go_plain(), FCLOSED)
start('follows', 'by the name', 'work', 'env', GO_WORK, FOLLOWS, env=env(name='current'))
start('follows-only-name', 'a managed home without another name by its own path', 'default', 'env', go_dir(hdir(ID1)), FONLY, env=env(name='current'))
start('follows-marker', 'a marker with the name means what is active', 'work', 'marker-file', GO_WORK, {**FOLLOWS, **marker('current')}, ['current'], cwd=CW)
FSPEC = {**FOLLOWS, wl('.claude-work', '.' + N + '.json'): F(spec(directories=['~/proj'], pool='team'))}
start('follows-claim', 'a claim belongs to the account', 'work', 'claim', GO_WORK, {**FSPEC, CW: D()}, cwd=CW)
start('follows-pool', 'and so does a pool', 'work', 'marker-file', GO_WORK, {**FSPEC, **marker('@team')}, cwd=CW)
start('follows-nothing', 'nothing decides', 'work', 'default', GO_WORK, FOLLOWS, ['default'])
start('follows-closed', 'one warning for ~/.claude and one for the account, and its spec file cannot be read', 'default', 'default', NONE, FCLOSED,
      warnings=[{'code': 'ACCOUNT_UNAVAILABLE', 'state': 'unreadable'}] * 2 + ['LOGIN_UNKNOWN'])
mk('b6-members-follows', 'the pool has the account once', 'B6', op('pool_members', pool='team'), ok({'members': ['work']}), fs=FSPEC)


def fmap(id, desc, account, fs, **kw):
    mk('a4-map-' + id, desc, 'A4 step 1', op('map_config_dir', value=wl('.claude-current')), ok({'account': account, 'canonical': False, 'reason': 'resolved-target' if account else 'foreign', 'warnings': ['NON_CANONICAL_CONFIG_DIR']}), fs=fs, **kw)


fmap('follows', 'the path of such a name is not canonical', 'work', FOLLOWS)
fmap('follows-outside', 'and can be default', 'default', FOUT)
fmap('follows-closed', 'nothing when it cannot be looked into', None, FCLOSED)
res('follows-name', 'the account has its real name', FOLLOWS, {'account': 'work', 'configDir': wl('.claude-work'), 'source': 'env', 'candidates': ['work'], 'applied': True, 'globalConfig': wl('.claude-work', '.claude.json'),
    'launchEnv': GO_WORK}, env=env(name='current'))
res('follows-both', 'the variables agree', FOLLOWS, {'account': 'work', 'configDir': wl('.claude-current'), 'canonical': False, 'reason': 'resolved-target', 'source': 'config-dir', 'candidates': ['work'],
    'globalConfig': wl('.claude-current', '.claude.json'), 'launchEnv': GO_WORK, 'warnings': ['NON_CANONICAL_CONFIG_DIR']}, env=env(name='current', dir=wl('.claude-current')))
mk('b1-cred-follows-darwin', 'the keychain item of the account and not of the name', 'B1', op('credential_locations', name='current'),
   ok({'locations': [{'keychain': {'service': 'Claude Code-credentials-' + hashlib.sha256(wd('.claude-work').encode()).hexdigest()[:8], 'account': 'user'}}, {'file': wd('.claude-work', '.credentials.json')}]}),
   fs={**plain('work', LG1, 'darwin'), wd('.claude'): L(wd('.claude-work')), wd('.claude-current'): L(wd('.claude'))}, plat='darwin', env={'USER': 'user'})

# accountAt
account_at('follows', 'the path of such a name', wl('.claude-current'), FW, FOLLOWS)
account_at('follows-closed', 'a directory that cannot be looked into has its own name', wl('.claude-work'), entry('work', aliases=CDW, launchEnv=go_dir(wl('.claude-work'))), FCLOSED)
account_at('follows-closed-default', 'else default', '/srv/dot', FD, {**FOUT, '/srv/dot': D(unreadable=True)})

# the slot
o('b7-follows-slot', 'the slot has the real name', 'B7', op('slot'), {'state': 'managed', 'name': 'work', 'home': ID1}, FHOME)
o('b7-follows-slot-only-name', 'or the id', 'B7', op('slot'), {'state': 'managed', 'name': ID1, 'home': ID1}, FONLY)
o('b7-follows-activate', 'to activate what is active changes nothing', 'B7', op('activate', name='current'), {'state': 'managed', 'name': 'work', 'home': None}, FOLLOWS,
  {wl('.claude'): {'target': wl('.claude-work')}, wl('.claude.json'): {'target': wl('.claude-work', '.claude.json')}, wl('.claude-current'): {'target': wl('.claude')}})
o('b7-follows-activate-only-name', 'also a home without another name', 'B7', op('activate', name='current'), {'state': 'managed', 'name': ID1, 'home': ID1}, FONLY,
  {wl('.claude'): {'target': hdir(ID1)}, wl('.claude.json'): {'target': hdir(ID1) + '/.claude.json'}, wl('.claude-current'): {'target': wl('.claude')}})
o('b7-follows-activate-other', 'the name goes with the switch', 'B7', op('activate', name='work'), {'state': 'managed', 'name': 'work', 'home': None}, {**FONLY, **plain('work', LG2)},
  {wl('.claude'): {'target': wl('.claude-work')}, wl('.claude-current'): {'target': wl('.claude')}})

# names
TAKEN = {wl('.claude-current'): {'target': wl('.claude')}, wl('.claude-work'): {'target': hdir(ID1)}}
o('a2-alias-follows-rename', 'the name is not one of the home', 'A2 Aliases', op('rename_alias', alias='current', to='zed'), err('HOME_NOT_MANAGED', None), FHOME, {**TAKEN, wl('.claude-zed'): None})
o('a2-alias-follows-remove', 'nor can it be removed', 'A2 Aliases', op('remove_alias', alias='current'), err('HOME_NOT_MANAGED', None), FHOME, TAKEN)
o('a2-alias-follows-rename-closed', 'whatever its state', 'A2 Aliases', op('rename_alias', alias='current', to='zed'), err('HOME_NOT_MANAGED', None), FCLOSED, {wl('.claude-zed'): None})
o('a2-alias-follows-remove-closed', 'the same for removing it', 'A2 Aliases', op('remove_alias', alias='current'), err('HOME_NOT_MANAGED', None), FCLOSED, {wl('.claude-current'): {'target': wl('.claude')}})
o('a2-alias-follows-last', 'it does not count as another name', 'A2 Aliases', op('remove_alias', alias='work'), err('LAST_ALIAS', None), FHOME, TAKEN)
o('a2-alias-follows-add', 'a name for the home that is active', 'A2 Aliases', op('add_alias', ref='current', alias='zed'), {'home': ID1, 'aliases': ['work', 'zed']}, FHOME, {wl('.claude-zed'): {'target': hdir(ID1)}})
o('a2-alias-follows-add-taken', 'the name is in use', 'A2 Aliases', op('add_alias', ref='work', alias='current'), err('ACCOUNT_EXISTS', wl('.claude-current')), FHOME, TAKEN)
o('b1-create-follows-taken', 'also for a new account', 'B1', op('create', name='current'), err('ACCOUNT_EXISTS', wl('.claude-current')), FHOME, TAKEN)

# records of hops
SID4 = TOZ['sessionId']
FSW = {**FHOME, hdir(ID1) + TJ: F(LINE), **plain('zed', LG3)}
FHOP = {**HOP, 'from': {**FR, 'account': 'work'}}
o('b8-follows-move', 'the record has the real name', 'B8', op('move_session', ref='current:' + SID4, to='zed'), {'hop': FHOP, 'copied': [TJ[1:]], 'skipped': [], 'resume': PLAN}, FSW, {HP + '/' + FL: {'contentJson': FHOP}})
FOLD = {HP + '/' + FL: F(jd({**HOP, 'from': {k: v for k, v in {**FR, 'account': 'current'}.items() if k != 'home'}}))}
o('b8-follows-old-record', 'an old record with the name is not taken for what is active now', 'B8', op('hops_of', ref='work:' + SID4), {'hops': []}, {**FOLLOWS, wl('.claude-work') + TJ: F(LINE), **plain('zed', LG3), **FOLD})
o('b8-follows-old-record-home', 'also not for a managed home', 'B8', op('hops_of', ref='current:' + SID4), {'hops': []}, {**FSW, **FOLD})

# the home directory is not a directory
detect('home-is-file', 'nothing can be known where the home directory is a file', {wl(): F('')}, err('IO_ERROR', wl()), nohome=True)


# ----- asked for by the audits of the other libraries
SLOT_UNNAMED = {**home(ID1, login=LG1), **SLOT}
res('env-id-slot-home-without-name', 'the home in the slot by its id is an alias of default', SLOT_UNNAMED, {'account': ID1, 'home': ID1, 'configDir': hdir(ID1), 'source': 'env', 'aliasOf': 'default', 'candidates': [ID1],
    'globalConfig': hdir(ID1) + '/.claude.json', 'launchEnv': go_dir(hdir(ID1))}, env=env(name=ID1))
mk('b6-next-from-slot-home-without-name', 'the id is the account that is current, so the first is all there is', 'B6', op('next_from', candidates=['default', ID1], current='default'), ok({'account': 'default'}), fs=SLOT_UNNAMED)
LIVE = F(jd({'pid': 7, 'sessionId': SID, 'procStart': 'T1', 'pidDomain': 'host-1'}))
RUNS = {'processes': {'7': {'procStart': 'T1', 'pidDomain': 'host-1'}}}
mk('b7-adopt-default-unsearchable', 'a directory whose files cannot be reached is not moved', 'B7', op('adopt', name='work'), err('IO_ERROR', wl('.claude', '.claude.json')),
   fs={wl('.claude'): D(unsearchable=True), wl('.claude', '.claude.json'): gconf(LG1), wl('.claude', 'sessions', '7.json'): LIVE}, expectFs={wl('.claude'): {'type': 'dir'}, wl('.claude-work'): None, wl('.claude.json'): None}, **RUNS)
mk('b7-activate-slot-unsearchable', 'nor is a slot switched whose account cannot be reached', 'B7', op('activate', name='job'), err('SLOT_STATE', None),
   fs={wl('.claude-work'): D(unsearchable=True), wl('.claude-work', '.claude.json'): gconf(LG1), wl('.claude-work', 'sessions', '7.json'): LIVE, wl('.claude'): L(wl('.claude-work')),
       wl('.claude.json'): L(wl('.claude-work', '.claude.json')), **plain('job', LG2)},
   expectFs={wl('.claude'): {'target': wl('.claude-work')}, wl('.claude.json'): {'target': wl('.claude-work', '.claude.json')}}, **RUNS)
mk('b7-activate-target-unsearchable', 'nor is it switched to such an account', 'B7', op('activate', name='work'), err('ACCOUNT_UNAVAILABLE', wl('.claude-work')),
   fs={wl('.claude-work'): D(unsearchable=True), wl('.claude-work', '.claude.json'): gconf(LG1), wl('.claude'): L(wl('.claude-job')), wl('.claude.json'): L(wl('.claude-job', '.claude.json')), **plain('job', LG2)},
   expectFs={wl('.claude'): {'target': wl('.claude-job')}, wl('.claude.json'): {'target': wl('.claude-job', '.claude.json')}})
res('marker-list-home-unlistable', 'a later name that cannot be looked for is only a warning', {**DEF, **UNLISTED, '/srv/proj/.' + N: F('default,work\n')}, {'source': 'marker-file', 'matchedPath': '/srv/proj/.' + N,
    'candidates': ['default', 'work'], 'warnings': ['CANDIDATE_UNAVAILABLE']}, cwd='/srv/proj')
detect('config-dir-same-inode', 'the same directory under another path, by device and inode: it has the key of the entry', {**DEF, wl('.claude-work'): D(inode=7), '/srv/cc': D(inode=7), wl('.claude-work', '.claude.json'): gconf(LG2)},
       [E, entry('work', LG2)], entry('work', LG2, configDir='/srv/cc', globalConfig='/srv/cc/.claude.json', launchEnv=go_dir('/srv/cc')), env=env(dir='/srv/cc'))


# ----- sessions of every account that detect finds (B4)
def tr(dir, content='', **k):
    return {dir + '/projects/-home-p/' + SID + '.jsonl': F(content, **k)}


def hit(account, dir, id=None, **k):
    return {'account': account, 'home': id, 'status': 'none', 'mtime': '2026-10-06T12:00:00.000Z', 'transcriptPath': dir + '/projects/-home-p/' + SID + '.jsonl', 'slug': '-home-p', 'cwd': None,
            'owner': None, 'orgsSeen': [], **k}


def locate(id, desc, fs, x, accounts=None, scan=None, **kw):
    mk('b4-locate-' + id, desc, 'B4', op('locate_session', id=SID, **({} if accounts is None else {'accounts': accounts}), **({} if scan is None else {'scan': scan})),
       ok({'entries': x}) if isinstance(x, list) else x, fs=fs, **kw)


def everywhere(id, desc, fs, x, **kw):
    mk('b4-sessions-for-all-' + id, desc, 'B4', op('sessions_for_all', cwd='/home/p'), ok({'sessions': x}) if isinstance(x, list) else x, fs=fs, **kw)


def its(account, dir, id=None, mtime='2026-10-06T12:00:00.000Z'):
    return {'id': SID, 'mtime': mtime, 'account': account, 'home': id, 'configDir': dir}


CLIENT = wl('.claude-clientA')
MANY = {**DEF, **at('default'), **home(ID1, login=LG2), **tr(hdir(ID1)), CLIENT + '/.claude.json': gconf(LG3), **tr(CLIENT), '/srv/cc': D(), **tr('/srv/cc')}
HERE = {'env': env(dir='/srv/cc')}
locate('everywhere', 'the accounts of detect, those without a name last and by directory', MANY,
       [hit('default', wl('.claude')), hit(ID1, hdir(ID1), ID1), hit(None, CLIENT), hit(None, '/srv/cc')], **HERE)
locate('everywhere-newest', 'the newest first, also without a name', {**MANY, **tr('/srv/cc', mtime='2026-10-06T13:00:00Z')},
       [hit(None, '/srv/cc', mtime='2026-10-06T13:00:00.000Z'), hit('default', wl('.claude')), hit(ID1, hdir(ID1), ID1), hit(None, CLIENT)], **HERE)
locate('homes-unlistable', 'managed homes that cannot be listed are among them', {**DEF, **at('default'), HOMES: D(unlistable=True)}, err('IO_ERROR', HOMES))
locate('nothing-used', 'where Claude Code has not been used there is no session', {}, [])
locate('closed-account', 'an account that cannot be looked into has none', {**DEF, **at('default'), wl('.claude-work'): D(unreadable=True)}, [hit('default', wl('.claude'))])
locate('slot-home-without-name', 'the account in the slot by its own path', {**SLOT_UNNAMED, **tr(hdir(ID1))}, [hit('default', hdir(ID1), ID1)])
TALK = '\n'.join(jd(x) for x in ({'cwd': '/home/p', 'type': 'user'}, {'type': 'session-owner', **LG1}, {'type': 'credential_org', 'organizationUuid': O2})) + '\n'
READ = {'cwd': '/home/p', 'owner': LG1, 'orgsSeen': [O1, O2]}
UNREAD = {'cwd': None, 'owner': None, 'orgsSeen': None}
locate('scan', 'the transcript is read', {**DEF, **tr(wl('.claude'), TALK)}, [hit('default', wl('.claude'), **READ)], scan=True)
locate('no-scan', 'without that three fields are not known, which is not the same as empty', {**DEF, **tr(wl('.claude'), TALK)}, [hit('default', wl('.claude'), **UNREAD)], scan=False)
locate('no-scan-unreadable', 'and the transcript is not opened', {**DEF, **tr(wl('.claude'), TALK, unreadable=True)}, [hit('default', wl('.claude'), **UNREAD)], scan=False)
locate('no-scan-status', 'whether it runs is still known', {'/srv/cc/.claude.json': F('{}'), '/srv/cc/sessions/7.json': HAS['sessions/7.json'], **tr('/srv/cc', TALK)}, [hit(None, '/srv/cc', **{**UNREAD, 'status': 'live'})], scan=False,
       processes={'7': {'procStart': 'T1', 'pidDomain': 'host-1'}}, **HERE)
locate('account-object', 'in an account object', MANY, [hit(None, '/srv/cc')], [{'detect': 'current'}], **HERE)
locate('account-object-at', 'that of a directory', MANY, [hit(None, '/srv/cc')], [{'at': '/srv/cc'}])
locate('account-objects-mixed', 'beside references', MANY, [hit('default', wl('.claude')), hit(None, '/srv/cc')], [{'at': '/srv/cc'}, 'default'])
locate('account-object-twice', 'a directory once', {**DOCS, **at('work'), '/srv/w': L(wl('.claude-work'))}, [hit('work', wl('.claude-work'))], ['work', {'detect': wl('.claude-work')}, {'at': '/srv/w'}])
locate('account-object-linked', 'by the directory it has', {**LINKED, **at('work')}, [hit('work', wl('.claude'))], [{'detect': 'current'}])
locate('account-object-missing', 'a directory that is not there', DEF, [], [{'at': '/srv/gone'}])
locate('account-object-none', 'no account', plain('work', LG1), err('ACCOUNT_NOT_FOUND', None), [{'detect': 'current'}])
everywhere('everywhere', 'the same accounts as locateSession', MANY, [its('default', wl('.claude')), its(ID1, hdir(ID1), ID1), its(None, CLIENT), its(None, '/srv/cc')], **HERE)
everywhere('everywhere-newest', 'the newest first', {**MANY, **tr('/srv/cc', mtime='2026-10-06T13:00:00Z')},
           [its(None, '/srv/cc', mtime='2026-10-06T13:00:00.000Z'), its('default', wl('.claude')), its(ID1, hdir(ID1), ID1), its(None, CLIENT)], **HERE)
everywhere('homes-unlistable', 'managed homes that cannot be listed', {**DEF, HOMES: D(unlistable=True)}, err('IO_ERROR', HOMES))
everywhere('nothing-used', 'nothing has been used', {}, [])

# ----- the records of sessions (B3)
REC = {'pid': 7, 'sessionId': SID, 'procStart': 'T1', 'pidDomain': 'host-1', 'cwd': '/w', 'waitingFor': None, 'nested': {'a': [1, 'x', True]}}
RECS = {**DEF, wl('.claude', 'sessions', '7.json'): F(jd(REC)), wl('.claude', 'sessions', '8.json'): F('{}'), wl('.claude', 'sessions', '9.json'): F('[]')}
ON7 = {'processes': {'7': {'procStart': 'T1', 'pidDomain': 'host-1'}}}
S7, S8 = {'pid': 7, 'sessionId': SID, 'status': 'live'}, {'pid': 8, 'sessionId': None, 'status': 'dead'}
mk('b3-records', 'the whole record as Claude Code wrote it', 'B3', op('live_sessions', name='default', records=True), ok({'sessions': [{**S7, 'record': REC}, {**S8, 'record': {}}]}), fs=RECS, **ON7)
mk('b3-records-off', 'only when asked for', 'B3', op('live_sessions', name='default', records=False), ok({'sessions': [S7, S8]}), fs=RECS, **ON7)
given('live-sessions-records', 'the same for an account object', {'op': 'live_sessions', 'records': True}, {'sessions': [{**S7, 'record': REC}, {**S8, 'record': {}}]}, RECS, **ON7)
given('session-of-pid', 'the conversation of a process on a custom directory', {'op': 'session_of_pid', 'pid': 7}, {'sessionId': SID}, CC, env=env(dir='/srv/cc'))
given('session-of-pid-at', 'by the directory', {'op': 'session_of_pid', 'pid': 7}, {'sessionId': SID}, CC, at='/srv/cc')
given('session-of-pid-none', 'a process that has none', {'op': 'session_of_pid', 'pid': 8}, {'sessionId': None}, CC, at='/srv/cc')
given('none-session-of-pid', 'no account', {'op': 'session_of_pid', 'pid': 7}, err('ACCOUNT_NOT_FOUND', None), plain('work', LG1))

# ----- the state of a directory (accountAt)
account_at('state-default-only-config', 'plain claude can have its global config and no directory yet', wl('.claude'), E, {wl('.claude.json'): gconf(LG1)})
account_at('state-file', 'a file is no directory', '/srv/f', entry(dir='/srv/f'), {**DEF, '/srv/f': F('')})
account_at('state-dead-link', 'nor is a link that leads nowhere', '/srv/l', entry(dir='/srv/l', key='/mnt/gone'), {**DEF, '/srv/l': L('/mnt/gone')})
account_at('state-loop', 'or to itself', '/srv/l', entry(dir='/srv/l'), {**DEF, '/srv/l': L('/srv/l')})
account_at('state-closed', 'one that cannot be looked into', '/srv/cc', entry(dir='/srv/cc'), {**DEF, '/srv/cc': D(unreadable=True)})
account_at('state-behind-closed', 'or that cannot be reached', '/srv/a/cc', entry(dir='/srv/a/cc'), {**DEF, '/srv/a': D(unreadable=True)})

# ----- what plain claude uses (default of detect)
ELSE = {'/srv/cc/.claude.json': gconf(LG3)}
CUSTOM3 = entry(None, LG3, dir='/srv/cc')
OWN = {**LINKED, wl('.claude-work', '.claude.json'): gconf(LG2), **ELSE}
detect('default-linked-own-config', 'the login of plain claude, which is not the one of the account it leads to', OWN, [entry('work', LG2, aliases=ALIASES), CUSTOM3], CUSTOM3, **HERE)
detect('default-slot', 'the account in the slot', {**SLOTTED, **ELSE}, [WS, CUSTOM3], CUSTOM3, **HERE)
detect('default-unused', 'null when plain claude has not been used', {**plain('work', LG1), **ELSE}, [entry('work', LG1), CUSTOM3], CUSTOM3, **HERE)
detect('default-dangling', 'or leads nowhere', {wl('.claude'): L('/mnt/c'), **ELSE}, [CUSTOM3], CUSTOM3, unavailable=[gone('default', 'dangling', key='/mnt/c')], **HERE)
VIA = entry('default', LG2, key='/srv/dot', globalConfig='/srv/dot/.claude.json', launchEnv=go_dir('/srv/dot', 'default'))
detect('default-by-target', 'the directory that ~/.claude links to is ~/.claude', {'/srv/dot/.claude.json': gconf(LG2), wl('.claude'): L('/srv/dot'), wl('.claude.json'): gconf(LG1)}, [VIA], {**VIA, 'configDir': '/srv/dot'},
       env=env(dir='/srv/dot'))
detect('default-no-logins', 'without logins', OWN, [entry('work', aliases=ALIASES), entry(dir='/srv/cc')], entry(dir='/srv/cc'), args={'logins': False}, **HERE)

# ----- where Claude Code looks for the login of an account object (B1)


def keychain(text=None):
    return {'keychain': {'service': 'Claude Code-credentials' + ('-' + hashlib.sha256(text.encode()).hexdigest()[:8] if text else ''), 'account': 'user'}}


def cred_of(id, desc, x, fs, plat='darwin', **kw):
    given('credential-locations-' + id, desc, {'op': 'credential_locations'}, {'locations': x} if isinstance(x, list) else x, fs, plat=plat, **{**kw, 'env': {'USER': 'user', **kw.get('env', {})}})


DW = plain('work', LG1, 'darwin')
cred_of('devcontainer', 'CLAUDE_CONFIG_DIR is ~/.claude: a keychain item of its own', [keychain(wd('.claude')), {'file': wd('.claude', '.credentials.json')}], {wd('.claude', '.claude.json'): gconf(LG1)}, env=env(dir=wd('.claude')))
cred_of('default', 'plain claude', [keychain(), {'file': wd('.claude', '.credentials.json')}], plain('default', LG1, 'darwin'))
cred_of('custom', 'a directory without a name', [keychain('/srv/cc'), {'file': '/srv/cc/.credentials.json'}], {}, at='/srv/cc')
cred_of('not-normalised', 'the text of the variable counts', [keychain(wd('.claude-work') + '//'), {'file': wd('.claude-work', '.credentials.json')}], DW, env=env(dir=wd('.claude-work') + '//'))
cred_of('decomposed', 'in NFC, as Claude Code reads it', [keychain('/srv/jos\u00e9'), {'file': '/srv/jos\u00e9/.credentials.json'}], {'/srv/jose\u0301': D()}, env=env(dir='/srv/jose\u0301'))
cred_of('linked', 'an account that only plain claude has used', [keychain(), {'file': wd('.claude', '.credentials.json')}], DLINKED, at=wd('.claude-work'))
cred_of('linked-own-config', 'one with a global config of its own', [keychain(wd('.claude-work')), {'file': wd('.claude-work', '.credentials.json')}], {**DLINKED, wd('.claude-work', '.claude.json'): gconf(LG2)}, at=wd('.claude-work'))
cred_of('none', 'no account', err('ACCOUNT_NOT_FOUND', None), DW)
cred_of('linux', 'elsewhere a file', [{'file': '/srv/cc/.credentials.json'}], {'/srv/cc': D()}, 'linux', env=env(dir='/srv/cc'))
CREDMAN = F(jd({'cachedGrowthBookFeatures': {'tengu_windows_credman': True}}))
cred_of('win32', 'on Windows its global config decides', [{'credentialManager': {}}, {'file': 'D:\\cc\\.credentials.json'}], {'D:\\cc\\.claude.json': CREDMAN}, 'win32', at='D:\\cc')
cred_of('win32-other', 'and not that of another account', [{'file': 'D:\\cc\\.credentials.json'}], {'D:\\cc': D(), ww('.claude.json'): CREDMAN}, 'win32', at='D:\\cc')

# ----- keys of paths that cannot be resolved (A2)
for i, desc, dir, want, fs in (
        ('loop-of-two', 'a loop is a last component like any other', '/srv/l', '/srv/l', {'/srv/l': L('/srv/m'), '/srv/m': L('/srv/l')}),
        ('below-loop', 'and so is what is below it', '/srv/l/x', '/srv/l/x', {'/srv/l': L('/srv/l')}),
        ('dead-relative-link', 'a relative link starts where its directory really is', '/srv/d/l', '/mnt/a/gone', {'/srv/d': L('/mnt/a/b'), '/mnt/a/b/l': L('../gone')}),
        ('dots-behind-link', '.. is taken away before links are followed', '/srv/d/../x', '/srv/x', {'/srv/d': L('/mnt/a/b'), '/mnt/a/b': D(), '/mnt/a/x': D()})):
    mk('a2-key-' + i, desc, 'A2 Keys', op('config_dir_key', dir=dir), ok({'key': want}), fs=fs)


# ----- what every earlier result has got besides
def without_variable(c):
    """`default` of detect: what current would be without CLAUDE_CONFIG_DIR."""
    r, v, home = c['expect']['result'], c['env'].get('CLAUDE_CONFIG_DIR'), W(c['platform'])
    first = r['accounts'][0] if r['accounts'] else None
    if not v:
        return r['current']
    if v.endswith('.claude') and r['current'] and r['current']['launchEnv']['set'].get('CLAUDE_CONFIG_DIR') == v:
        return r['current']  # it means ~/.claude
    if first and 'default' in first['aliases']:  # what ~/.claude leads to, or the account in the slot
        return first
    return None


DEFAULTS = {
    'a2-detect-linked-config-dir': {**LW, 'configDir': wl('.claude')},
    'a2-detect-devcontainer-slot': WS,  # a managed slot, so by its own path
    'a2-detect-config-dir-closed-linked': entry('default', key=wl('.claude-work')),
    'a2-detect-home-closed-config-dir': entry('default'),
    'a2-detect-default-linked-own-config': {**LW, 'configDir': wl('.claude')},
    'a2-detect-default-no-logins': {**LW, 'configDir': wl('.claude'), 'login': None},
    'a2-detect-default-by-target': {**VIA, 'configDir': '/srv/dot'},
}


def lead(c, path):
    """Where a path leads, as far as links can be followed. Not for Windows."""
    lower = (lambda p: p.lower()) if c['caseInsensitive'] else (lambda p: p)
    entries = {lower(k): e for k, e in c['fs'].items()}
    done, parts, hops = '', path.strip('/').split('/'), 0
    while parts:
        e = entries.get(lower(done + '/' + parts[0]), {})
        if 'target' in e and hops < 40:
            hops += 1
            parts, done = posixpath.normpath(posixpath.join(done + '/', e['target'])).strip('/').split('/') + parts[1:], ''
        else:
            done, parts = done + '/' + parts[0], parts[1:]
    return done


def holds_drives(c, dir):
    """Whether drives are mounted right in a real directory: in /Volumes, /mnt, /media, or one right in /media or /run/media, all of which can be links."""
    if c['platform'] == 'win32':
        return False
    lower = (lambda p: p.lower()) if c['caseInsensitive'] else (lambda p: p)
    users = [lower(lead(c, d)) for d in ('/media', '/run/media')]
    links = [lead(c, k) for k in c['fs'] if posixpath.dirname(lower(k)) in users]
    return lower(dir) in map(lower, [lead(c, d) for d in ('/Volumes', '/mnt', '/media')] + links) or posixpath.dirname(lower(dir)) in users


def state_of(c, path, plain=False):
    """The state of a directory for accountAt: ok, gone or unreadable (A2 "Gone, or not to be read now")."""
    w, fs = W(c['platform']), c['fs']
    spelled = {k.lower(): k for k in fs} if c['caseInsensitive'] else {}
    there = {k[:i] for k in fs for i in [*(i for i, x in enumerate(k) if x == w.sep), len(k)]}  # with the parents that fs implies
    there = {k.lower() for k in there} if spelled else there
    path = ntpath.normpath(path) if w.win else posixpath.normpath(path)
    if w.win and path[:2].lower() not in {k[:2].lower() for k in fs}:
        return 'unreadable'  # no such drive
    done = ''
    parts, hops, dots = path.rstrip(w.sep).split(w.sep), 0, False
    while parts:
        p = done + (w.sep if done or not w.win else '') + parts[0] if parts[0] else done
        p = spelled.get(p.lower(), p)
        e = fs.get(p)
        if parts[0] and not (w.win and len(p) == 2):
            if e is None and (p.lower() if spelled else p) not in there:
                drive = w.win and len(done) == 2 and done.lower() not in there
                return 'unreadable' if parts[1:] or drive or dots or holds_drives(c, done) or fs.get(done, {}).get('unlistable') else 'gone'
            if e and 'target' in e:
                hops += 1
                if hops > 40:
                    return 'unreadable'
                dots = dots or not plain and re.search(r'(^|[\\/])(?!\.{1,2}[\\/])[^\\/]+[\\/]+(\.[\\/]+)*\.\.([\\/]|$)', e['target']) is not None and state_of(c, p, True) != 'ok'  # .. after a name, in a link that leads nowhere
                parts, done = link_target(w, p, e['target']).split(w.sep) + parts[1:], ''
                continue
            if e and e['type'] != 'dir':
                return 'unreadable' if parts[1:] else 'gone'
            if e and (e.get('unreadable') or e.get('unsearchable')):
                return 'unreadable'
        done, parts = p, parts[1:]
    return 'ok'


for c in CASES.values():
    n, x = c['op']['name'], c['expect'].get('result')
    if x is None:
        continue
    if n == 'detect':
        x['default'] = DEFAULTS[c['id']] if c['id'] in DEFAULTS else without_variable(c)
        for a in x['unavailable']:
            if a['state'] == 'dangling':
                a['state'] = state_of(c, a['configDir'])
    elif n == 'account_at':
        c['expect'] = ok({**x, 'state': state_of(c, x['configDir'])})
    elif n == 'locate_session':
        for a in x['entries']:
            a['configDir'] = re.split(r'[/\\]projects[/\\]', a['transcriptPath'])[0]
    elif n == 'sessions_for_all':
        for a in x['sessions']:
            if 'configDir' in a:
                continue
            w = W(c['platform'])
            a['configDir'] = hdir(a['home'], c['platform']) if a['home'] else w('.claude' if a['account'] == 'default' else '.claude-' + a['account'])
