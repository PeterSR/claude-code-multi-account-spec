"""A spec file that cannot be read does not switch off the check of the login, and settings count as Claude Code counts them (spec v0.5)."""
from gen_lib import *
from gen_v5 import *
import gen_v4 as h4
from gen_b import CLEARED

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

# ----- the env object of settings.json: a value counts as the text that Claude Code makes of it (A4 overriddenBy)
SETW = wl('.claude-work', 'settings.json')
FLAG, KEY_, HELP = 'CLAUDE_CODE_USE_BEDROCK', 'ANTHROPIC_API_KEY', 'apiKeyHelper'


def settings(id, desc, text, over, env=None, clear=False):
    """text is that of the file. What applies is the same for env, which also has the variables of the process."""
    change = go_dir(wl('.claude-work'), 'work')
    if clear:
        change = {**change, 'unset': sorted(change['unset'] + CLEARED)}
    mk('b1-env-settings-' + id, desc, 'B1', op('env', name='work', **({'clearAuthOverrides': True} if clear else {})), ok({**change, 'overriddenBy': over}),
       fs={**plain('work', LG1), SETW: text if isinstance(text, dict) else F(text)}, env=env)


for i, v, over in (('one', '1', [KEY_, FLAG]), ('one-float', '1.0', [KEY_, FLAG]), ('one-exponent', '10e-1', [KEY_, FLAG]), ('zero', '0', [KEY_]), ('exponent', '1e3', [KEY_]), ('fraction', '0.5', [KEY_]),
                   ('huge', '1e400', [KEY_]), ('true', 'true', [KEY_, FLAG]), ('false', 'false', [KEY_]), ('null', 'null', [KEY_]), ('empty', '""', []), ('space', '" "', []), ('list-empty', '[]', []),
                   ('object', '{}', [KEY_]), ('list-one', '[1]', [KEY_, FLAG]), ('list-true', '["", true]', [KEY_]), ('list-null', '[null]', []), ('list-space', '[" "]', []), ('list-nulls', '[null, null]', [KEY_]),
                   ('list-nested', '[[["yes"]]]', [KEY_, FLAG]), ('list-nested-empty', '[[]]', [])):
    settings('value-' + i, 'the value ' + v + ' for a key and for a switch', '{"env": {"' + KEY_ + '": ' + v + ', "' + FLAG + '": ' + v + '}}', over)
K1 = '"env": {"' + KEY_ + '": "k"}'
settings('wins', 'the settings come after the environment: what they switch off is off', jd({'env': {FLAG: 0, KEY_: ''}}), [], env={FLAG: '1', KEY_: 'k'})
settings('wins-null', 'null is no way to take one away', jd({'env': {FLAG: None, KEY_: None}}), [KEY_], env={FLAG: '1', KEY_: 'k'})
settings('wins-one', 'the others stay as they are', jd({'env': {FLAG: '0'}}), [KEY_], env={FLAG: '1', KEY_: 'k'})
settings('clear', 'a number stays when the environment is cleared', jd({'env': {FLAG: 1}}), [FLAG], env={KEY_: 'k'}, clear=True)
# a file that Claude Code does not use, and one that it does
for i, v in (('number', '1'), ('null', 'null'), ('false', 'false'), ('list', '["get-key"]')):
    settings('helper-' + i, 'with an apiKeyHelper that is no string Claude Code ignores the whole file', '{"apiKeyHelper": ' + v + ', ' + K1 + '}', [])
settings('helper-empty', 'an empty one is a string', '{"apiKeyHelper": "", ' + K1 + '}', [KEY_])
settings('helper-space', 'and a space is not empty', '{"apiKeyHelper": " "}', [HELP])
for i, v in (('null', 'null'), ('list', '[]'), ('string', '"x"')):
    settings('env-' + i, 'the same for env that is no object', '{"apiKeyHelper": "get-key", "env": ' + v + '}', [])
settings('byte-order-mark', 'a byte order mark does no harm', '\ufeff{' + K1 + '}', [KEY_])
settings('byte-order-mark-twice', 'two of them do', '\ufeff\ufeff{' + K1 + '}', [])
settings('utf-16', 'as Windows PowerShell writes it', FB(('\ufeff{' + K1 + '}').encode('utf-16-le')), [KEY_])
settings('invalid-utf-8', 'a byte that is not UTF-8', FB(b'{"x": "caf\xe9", ' + K1.encode() + b'}'), [KEY_])

# ----- what depends on it
NUM = F(jd({'env': {KEY_: 123}}))
OFF = F(jd({'apiKeyHelper': 1, 'env': {KEY_: 'k'}}))
MEANT = {**plain('work', LG2, spec={'login': LG1}), **h4.at('work')}
h4.res('a4-login-replaced-by-number', 'a number replaces the login, so the login is not compared', {**MEANT, SETW: NUM}, 'work', 'marker-file', cwd=P4, over={**MK4, 'overriddenBy': [KEY_]})
h4.rerr('a4-login-settings-ignored', 'settings that Claude Code ignores replace nothing', {**MEANT, SETW: OFF}, 'LOGIN_MISMATCH', SFW, cwd=P4)
h4.rerr('a4-login-settings-env-ignored', 'nor when env is what is wrong', {**MEANT, SETW: F(jd({'apiKeyHelper': 'x', 'env': None}))}, 'LOGIN_MISMATCH', SFW, cwd=P4)
start('settings-number', 'the caller is told', 'work', 'env', GO_WORK, {**DOCS, SETW: NUM}, env=env(name='work'), over=[KEY_])
start('settings-switched-off', 'or not, when the settings switch it off', 'work', 'env', GO_WORK, {**DOCS, SETW: F(jd({'env': {KEY_: ''}}))}, env=env(name='work', ANTHROPIC_API_KEY='k'))
h4.ref('a2-ref-account-replaced-by-number', 'the only home with this login uses a key', h4.A2, err('ACCOUNT_NOT_FOUND', None), {**plain('personal', LG3), wl('.claude-personal', 'settings.json'): NUM})
h4.ref('a2-ref-account-settings-ignored', 'and this one uses the login', h4.A2, ['personal'], {**plain('personal', LG3), wl('.claude-personal', 'settings.json'): OFF}, LG3)
import gen_v3 as h3
for i, s, own in (('number', NUM, True), ('ignored', OFF, False)):
    h3.lmark('b5-login-replaced-' + i, 'the limit is ' + ('not the login\'s' if own else 'that of the login'), {**h3.lf('work'), h3.SET: s},
             expectFs={h3.OWN: {'contentJson': {'version': 1, 'limits': [h3.LS]}}, h3.LFILE: None} if own else {h3.LFILE: {'contentJson': h3.ldoc(h3.LS)}, h3.OWN: None})
WORK_KEY_ = {**BOTH[1], 'overriddenBy': [KEY_]}
detect('settings-number', 'what the account shows', {**DOCS, SETW: NUM}, SEEN(BOTH[0], [BOTH[0], WORK_KEY_]))

# CLAUDE_CONFIG_DIR in it
for i, v in (('number', 5), ('true', True), ('null', None), ('object', {})):
    detect('redirected-' + i, 'sessions go to a directory with such a name where Claude Code starts, which is no path to give', {**DOCS, SETW: F(jd({'env': {'CLAUDE_CONFIG_DIR': v}}))},
           SEEN(BOTH[0], warnings=['CONFIG_DIR_REDIRECTED']))
detect('redirected-list-empty', 'an empty list is empty', {**DOCS, SETW: F(jd({'env': {'CLAUDE_CONFIG_DIR': []}}))}, SEEN(BOTH[0]))
detect('redirected-settings-ignored', 'nor in settings that Claude Code ignores', {**DOCS, SETW: F(jd({'apiKeyHelper': 1, 'env': {'CLAUDE_CONFIG_DIR': '/srv/s'}}))}, SEEN(BOTH[0]))

# ----- the other providers (A1). They come after CLAUDE_CODE_USE_FOUNDRY
AWS, MANTLE, GCLOUD = 'CLAUDE_CODE_USE_ANTHROPIC_AWS', 'CLAUDE_CODE_USE_MANTLE', 'CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD'
for i, k in (('aws', AWS), ('mantle', MANTLE), ('google-cloud', GCLOUD)):
    settings('provider-' + i, 'this provider replaces the login', jd({'env': {k: 1}}), [k])
    settings('provider-' + i + '-variable', 'also from the environment', '{}', [k], env={k: ' Yes '})
    settings('provider-' + i + '-off', 'when it is on', jd({'env': {k: '0'}}), [], env={k: '1'})
EVERY = {k: '1' for k in (GCLOUD, 'ANTHROPIC_PROFILE', MANTLE, AWS, 'CLAUDE_CODE_USE_FOUNDRY')}
settings('providers-order', 'the fixed order', '{}', ['CLAUDE_CODE_USE_FOUNDRY', AWS, MANTLE, GCLOUD, 'ANTHROPIC_PROFILE'], env=EVERY)
settings('providers-clear', 'they are cleared like the others', '{}', [], env=EVERY, clear=True)
settings('gateway', 'a gateway needs a token as well, and that is what replaces the login', jd({'env': {'CLAUDE_CODE_USE_GATEWAY': '1'}}), [], env={'ANTHROPIC_BASE_URL': 'https://gw.example'})
AWS_ON = F(jd({'env': {AWS: '1'}}))
h4.res('a4-login-replaced-by-provider', 'the login is not compared', {**MEANT, SETW: AWS_ON}, 'work', 'marker-file', cwd=P4, over={**MK4, 'overriddenBy': [AWS]})
start('provider', 'the caller is told', 'work', 'env', GO_WORK, {**DOCS, SETW: AWS_ON}, env=env(name='work'), over=[AWS])
h3.lmark('b5-login-replaced-provider', 'the limit is not the login\'s', {**h3.lf('work'), h3.SET: AWS_ON},
         expectFs={h3.OWN: {'contentJson': {'version': 1, 'limits': [h3.LS]}}, h3.LFILE: None})

# ----- blanks: what trim() of JavaScript takes away, and only that (A4)
TOKEN, AUTH, PROFILE = 'CLAUDE_CODE_OAUTH_TOKEN', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_PROFILE'
BLANKS = '\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
for i, c, blank in (('ascii', '\t\n\v\f\r ', True), ('no-break-space', '\u00a0', True), ('byte-order-mark', '\ufeff', True), ('unicode-spaces', BLANKS[7:-1], True), ('separators', '\x1c\x1d\x1e\x1f', False),
                    ('next-line', '\u0085', False), ('zero-width-space', '\u200b', False), ('mongolian-separator', '\u180e', False)):
    vals = {TOKEN: c, KEY_: c, AUTH: c, FLAG: c + '1' + c, PROFILE: c}
    over = [FLAG] if blank else [TOKEN, KEY_, AUTH, PROFILE]
    why = 'is a blank' if blank else 'is no blank, though some languages say so'
    settings('trim-' + i, why, jd({'env': vals}), over)
    settings('trim-' + i + '-variable', why + ', the same from the environment', '{}', over, env=vals)
settings('trim-wins', 'a blank in the settings takes the key of the environment away', jd({'env': {KEY_: ' '}}), [], env={KEY_: 'k'})
settings('helper-no-break-space', 'the helper is not trimmed', jd({'apiKeyHelper': '\u00a0\ufeff'}), [HELP])
h4.rerr('a4-login-blank-token', 'a blank token replaces nothing, so the login is compared', {**MEANT, SETW: F(jd({'env': {TOKEN: ' '}}))}, 'LOGIN_MISMATCH', SFW, cwd=P4)
h3.lmark('b5-login-replaced-blank', 'the limit is that of the login', {**h3.lf('work'), h3.SET: F(jd({'env': {AUTH: ' '}}))}, expectFs={h3.LFILE: {'contentJson': h3.ldoc(h3.LS)}, h3.OWN: None})

# ----- CLAUDE_SECURESTORAGE_CONFIG_DIR in the settings: the credentials of another directory (A1, A4)
SECURE = 'CLAUDE_SECURESTORAGE_CONFIG_DIR'
OWN_ = wl('.claude-work')
stored_at = lambda v: jd({'env': {SECURE: v}})
for i, v, over in (('other', '/srv/s', [SECURE]), ('default', wl('.claude'), [SECURE]), ('empty', '', [SECURE]), ('relative', 'work', [SECURE]), ('null', None, [SECURE]), ('list-empty', [], [SECURE]),
                   ('own', OWN_, []), ('own-slash', OWN_ + '/', []), ('blank', ' ', [])):
    settings('credentials-' + i, 'the credentials are those of ' + ('another directory' if over else 'the account'), stored_at(v), over)
settings('credentials-wins', 'the settings go before the environment here too', stored_at(OWN_), [], env={SECURE: '/srv/s'})
settings('credentials-blank-variable', 'a blank does not', stored_at(' '), [SECURE], env={SECURE: '/srv/s'})
settings('credentials-clear', 'no change to the environment takes it away', stored_at('/srv/s'), [SECURE], env={SECURE: '/srv/x'}, clear=True)
mk('b1-env-settings-credentials-empty-of-default', 'empty means ~/.claude, which is that of default', 'B1', op('env', name='default'), ok({**go_plain(), 'overriddenBy': []}),
   fs={**DEF, wl('.claude', 'settings.json'): F(stored_at(''))})
STORED = F(stored_at('/srv/s'))
h4.res('a4-login-replaced-by-credentials', 'the login is not compared', {**MEANT, SETW: STORED}, 'work', 'marker-file', cwd=P4, over={**MK4, 'overriddenBy': [SECURE]})
h4.rerr('a4-login-credentials-own', 'with its own credentials it is', {**MEANT, SETW: F(stored_at(OWN_))}, 'LOGIN_MISMATCH', SFW, cwd=P4)
start('credentials', 'it is still there after the change', 'work', 'env', GO_WORK, {**DOCS, SETW: STORED}, env=env(name='work', CLAUDE_SECURESTORAGE_CONFIG_DIR='/x'), over=[SECURE])
start('credentials-config-dir', 'also when nothing changes', 'work', 'config-dir', NONE, {**DOCS, SETW: STORED}, env=env(dir=OWN_), over=[SECURE])
start('credentials-pool', 'and for a member of a pool', 'work', 'marker-file', GO_WORK, {**POOL, SETW: STORED}, ['work', 'job'], over=[SECURE], cwd=CW)
detect('settings-credentials', 'what the account shows', {**DOCS, SETW: STORED}, SEEN(BOTH[0], [BOTH[0], {**BOTH[1], 'overriddenBy': [SECURE]}]))
h4.ref('a2-ref-account-replaced-by-credentials', 'the only home with this login uses others', h4.A2, err('ACCOUNT_NOT_FOUND', None), {**plain('personal', LG3), wl('.claude-personal', 'settings.json'): STORED})
h3.lmark('b5-login-replaced-credentials', 'the limit is not the login\'s', {**h3.lf('work'), h3.SET: STORED},
         expectFs={h3.OWN: {'contentJson': {'version': 1, 'limits': [h3.LS]}}, h3.LFILE: None})
