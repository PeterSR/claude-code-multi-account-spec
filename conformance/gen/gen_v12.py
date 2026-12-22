"""A spec file that cannot be read does not switch off the check of the login, and settings count as Claude Code counts them (spec v0.5)."""
from gen_lib import *
from gen_v5 import *
import gen_v4 as h4

# ----- an invalid spec file of the account that was chosen (A3, A4 "The login it is meant for")
SFW = wl('.claude-work', SF)
WHO, MK4, P4 = ['LOGIN_UNKNOWN'], h4.MF, h4.P
BAD = plain('work', LG2, spec={'login': LG1, 'directories': 5})
BAD_AT = lambda target: {**BAD, **h4.at(target)}
refused = lambda id, desc, fs, path=SFW: h4.rerr('a4-login-spec-' + id, desc, fs, 'SPEC_FILE_INVALID', path, cwd=P4)

refused('invalid-marker', 'a marker does not start an account whose spec file is invalid', BAD_AT('work'))
refused('unreadable-marker', 'nor one whose spec file cannot be read', {**BAD_AT('work'), SFW: F(spec(login=LG1), unreadable=True)})
refused('dangling-marker', 'nor one where it is a link that leads nowhere', {**BAD_AT('work'), SFW: L('/mnt/spec.json')})
refused('invalid-marker-id', 'the marker names the id of a home', {**home(ID1, 'work', login=LG2, spec={'login': LG1, 'priority': 'x'}), **h4.at(ID1)}, hdir(ID1) + '/' + SF)
refused('invalid-marker-organization', 'the marker names a login', {**plain('work', LG1, spec={'priority': 'x'}), **h4.at(h4.F1)})
refused('invalid-marker-default', 'the marker names default', {**plain('default', LG2, spec={'login': LG1, 'version': 2}), **h4.at('default')}, wl('.claude', SF))
refused('invalid-marker-list', 'it is the entry of a list that applies', {**BAD_AT('work, abc'), **plain('abc')})
refused('invalid-marker-signed-out', 'also when nobody is signed in', {**plain('work', spec={'directories': 5}), **h4.at('work')})
refused('invalid-marker-replaced', 'also when the settings replace the login', {**BAD_AT('work'), wl('.claude-work', 'settings.json'): F(jd({'apiKeyHelper': 'x'}))})
h4.res('a4-login-spec-invalid-list-later', 'a later entry gets a warning', {**plain('abc'), **BAD_AT('abc, work')}, 'abc', 'marker-file', cwd=P4,
       over={**MK4, 'warnings': WHO, 'candidates': ['abc', 'work']})
h4.res('a4-login-spec-invalid-elsewhere', 'that of an account the marker does not name does not matter', {**plain('abc'), **BAD_AT('abc')}, 'abc', 'marker-file', cwd=P4, over=MK4)
h4.res('a4-login-spec-invalid-env', 'the variable gives a warning', BAD, 'work', 'env', env={h4.CM: 'work'}, over={'warnings': WHO})
h4.res('a4-login-spec-invalid-config-dir', 'so does CLAUDE_CONFIG_DIR', BAD, 'work', 'config-dir', env={h4.CD: wl('.claude-work')}, over={'warnings': WHO})
h4.res('a4-login-spec-unreadable-config-dir', 'also when it cannot be read', {**BAD, SFW: F('{}', unreadable=True)}, 'work', 'config-dir', env={h4.CD: wl('.claude-work')}, over={'warnings': WHO})
res('login-spec-invalid-default', 'and default where the claims are not read', plain('default', LG1, spec={'directories': 5}), {'warnings': ['CWD_UNAVAILABLE'] + WHO}, cwd=GONE)

BAD5 = {**DEF, **BAD}
FULL = lambda a: {**a, 'label': a['name'], 'overriddenBy': [], 'projectsDir': a['configDir'] + '/projects'}
BOTH = [FULL(E), FULL(entry('work', LG2))]
fails('spec-invalid-marker', 'nothing is started when the login cannot be checked', err('SPEC_FILE_INVALID', SFW), {**BAD5, **marker('work')}, cwd=CW)
fails('spec-invalid-pool', 'nor from a pool', err('SPEC_FILE_INVALID', SFW), {**POOL, **BAD}, cwd=CW)
start('spec-invalid-env', 'the account that the user asks for is started', 'work', 'env', GO_WORK, BAD5, env=env(name='work'), warnings=WHO)
start('spec-invalid-config-dir', 'and stays', 'work', 'config-dir', NONE, BAD5, env=env(dir=wl('.claude-work')), warnings=WHO)
SEEN = lambda current, accounts=BOTH, warnings=(): ok({'accounts': accounts, 'current': current, 'default': accounts[0], 'unavailable': [], 'complete': True, 'warnings': list(warnings)})
detect('spec-invalid', 'an account with an invalid spec file is an account', BAD5, SEEN(BOTH[0]))
detect('spec-invalid-current', 'also the one that this runs on', BAD5, SEEN(BOTH[1]), env=env(dir=wl('.claude-work')))

for op_, args in (('pick_from', {}), ('next_from', {'current': 'default'})):
    mk('b6-' + op_.replace('_', '-') + '-spec-invalid', 'a candidate with an invalid spec file is skipped', 'B6', op(op_, candidates=['work', 'abc'], **args), ok({'account': 'abc'}),
       fs={**BAD5, **plain('abc')})
h4.rerr('a4-login-spec-closed-default', 'a marker for default, which cannot be looked into', {**DEF, wl('.claude'): D(unreadable=True), **h4.at('default')}, 'SPEC_FILE_INVALID', wl('.claude', SF), cwd=P4)
mk('b6-pick-from-spec-invalid-only', 'null when there is no other', 'B6', op('pick_from', candidates=['work']), ok({'account': None}), fs=BAD5)
