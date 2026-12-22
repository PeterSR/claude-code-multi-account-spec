"""Names that follow ~/.claude, and what a program that shows many accounts needs (spec v0.5)."""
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
start('follows-closed', 'one warning for ~/.claude and one for the account', 'default', 'default', NONE, FCLOSED, warnings=['ACCOUNT_UNAVAILABLE', 'ACCOUNT_UNAVAILABLE'])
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
