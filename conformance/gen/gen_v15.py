"""What the third audit and two programs found: a move that was agreed to, a link that was changed, and a target that goes up again (spec v0.6)."""
from gen_lib import *
from gen_v5 import *
from gen_v13 import *
from gen_v14 import *
from gen_v3 import HOPS

# ----- organizationsOf after a move (B8). ~/.claude is signed in to ORG1, and the session began in ORG3
N1, N2 = '20261001T100000Z-1.json', '20261002T100000Z-1.json'
end = lambda acc, login=None, sid=SID, home=None: {'account': acc, 'sessionId': sid, 'accountUuid': login and login[0], 'organizationUuid': login and login[1], **({'home': home} if home else {})}
WAS, HERE1, THERE2 = (A1, ORG3), (A1, ORG1), (A2, ORG2)
def rec(from_, to, name=N1, text=None, **more):
    return {HOPS + '/' + name: F(text if text is not None else jd({'version': 1, 'via': 'switch', 'at': '2026-10-01T10:00:00Z', 'from': from_, 'to': to, **more}))}


FROMW = end('work', WAS)
INTO = rec(FROMW, end('default', HERE1))
Q = dict(ask=True, flag=True)
O3 = side(ORG3)
alone('hop', 'moved here with this login, so the user has agreed, though Claude Code wrote nothing of it', mine_(ORG3), True, O3, ONE, INTO, flag=True)
alone('hop-login-since', 'somebody else has signed in since', mine_(ORG3), True, O3, ONE, rec(FROMW, end('default', (A1, ORG2))), **Q)
alone('hop-person-since', 'also in the same organization: a person that nobody was asked about', mine_(ORG3), True, O3, ONE, rec(FROMW, end('default', (A2, ORG1))), **Q)
alone('hop-twice', 'the last move into this account counts', mine_(ORG3), True, O3, ONE, {**rec(FROMW, end('default', THERE2)), **rec(FROMW, end('default', HERE1), N2)}, flag=True)
alone('hop-twice-since', 'and not an earlier one', mine_(ORG3), True, O3, ONE, {**INTO, **rec(FROMW, end('default', THERE2), N2)}, **Q)
alone('hop-away-and-back', 'here, away and back', mine_(ORG3), True, O3, ONE, {**rec(end('default', WAS), end('work', THERE2)), **rec(FROMW, end('default', HERE1), N2)}, flag=True)
alone('hop-away', 'a move away says nothing about going on here', mine_(ORG3), True, O3, ONE, rec(end('default', WAS), end('work', HERE1)), **Q)
alone('hop-away-later', 'nor does it end what was agreed before', mine_(ORG3), True, O3, ONE, {**INTO, **rec(end('default', WAS), end('work', THERE2), N2)}, flag=True)
alone('hop-other-session', 'another session', mine_(ORG3), True, O3, ONE, rec(end('work', WAS, SID2), end('default', HERE1, SID2)), **Q)
alone('hop-third', 'the transcript names an organization that the record does not: it has been elsewhere since', said(ORG2, owner={'accountUuid': A1, 'organizationUuid': ORG3}), True, [O3, side(ORG2)], ONE, INTO, **Q)
alone('hop-from-unknown', 'the record does not say where it came from', mine_(ORG3), True, O3, ONE, rec(end('work'), end('default', HERE1)), **Q)
alone('hop-key', 'nobody knew the login then, nor does anybody now: it can be another one', mine_(ORG3), True, O3, None, rec(FROMW, end('default')), env=KEY_, **Q)
alone('hop-key-since', 'a key was set since', mine_(ORG3), True, O3, None, INTO, env=KEY_, **Q)
alone('hop-key-gone', 'the key is gone, and nobody was asked about the login', mine_(ORG3), True, O3, ONE, rec(FROMW, end('default')), **Q)
alone('hop-key-gone-on', 'with something in the transcript nobody is asked, and the flag is there as at the move', said(ORG1, owner={'accountUuid': A1, 'organizationUuid': ORG3}), True, [O3, ONE], None, {**rec(FROMW, end('default')), **HELP(DFLT)})
alone('hop-signed-out', 'nobody is signed in, as at the move: a refusal is the question', mine_(ORG3), 'unknown', O3, None, {**rec(FROMW, end('default')), wl('.claude.json'): F('{}')}, reason='account_unknown')
alone('hop-signed-out-since', 'and here somebody was', mine_(ORG3), 'unknown', O3, None, {**INTO, wl('.claude.json'): F('{}')}, reason='account_unknown')
alone('hop-same-org', 'a record without a login gives no flag either', said(owner={'accountUuid': A2, 'organizationUuid': ORG1}), 'unknown', ONE, None, {**rec(end('work', (A2, ORG1)), end('default')), **HELP(DFLT)})
alone('hop-more-keys', 'another tool wrote it', mine_(ORG3), True, O3, ONE, rec(FROMW, {**end('default', HERE1), 'x': 1}, tool='other'), flag=True)
for i, desc, fs in (('version', 'a later version', rec(FROMW, end('default', HERE1), version=2)), ('half', 'half written', rec(0, 0, text='{"version":1,"fr')), ('closed', 'one record cannot be read', {**INTO, HOPS + '/' + N2: F('{}', unreadable=True)}),
                    ('dir-closed', 'nor can the directory', {**INTO, HOPS: D(unreadable=True)}), ('number', 'an id that is no text', rec(FROMW, end('default', (A1, 5)))), ('ids-odd', 'or that does not fit', rec(FROMW, end('default', (A1, 'a_b'))))):
    alone('hop-odd-' + i, desc + ': asks once more', mine_(ORG3), True, O3, ONE, fs, **Q)
orgs('hop-not-for-another', 'it holds for the account that it is in only: a copy there does not make one here agreed', mine_(ORG1), True, ONE, TWO__, rec(end('default', HERE1), end('work', THERE2)))
orgs('hop-by-path', 'the account by another path', mine_(ORG3), True, O3, ONE, {**INTO, '/srv/d': L(DFLT)}, target={'at': '/srv/d'}, ask=False, resume=RES(True))
orgs('hop-custom', 'an account without a name has no records', 'x', True, O3, ONE, {'/srv/s/.claude.json': who(A1, ORG1, 'One'), **tx('/srv/s', text=mine_(ORG3)), **INTO}, ref=SID, target={'at': '/srv/s'}, ask=True, resume=RES(True), env=CFG('/srv/s'))
orgs('hop-sends-here', 'nor does it hold for an account whose settings lead to the one that it was moved to', 'x', True, O3, None,
     {**AWAY(DFLT, WORK), WORK + '/.claude.json': who(A1, ORG1, 'One'), **tx(WORK, text=mine_(ORG3)), **rec(end('default', WAS), end('work', HERE1))}, ref='work:' + SID, target=SELF, ask=True, resume=RES(True))
HOMED = {**SLOTTED, hdir(ID1) + '/.claude.json': who(A1, ORG1, 'One'), **tx(hdir(ID1), text=mine_(ORG3))}
def homed(id, desc, to, ask, name='work', **kw):
    orgs(id, desc, 'x', True, O3, ONE, {**HOMED, **rec(FROMW, to)}, ref='work:' + SID, target={'to': name}, ask=ask, resume=RES(True), **kw)
    c = CASES['b8-orgs-' + id]
    c['fs'] = {k: v for k, v in c['fs'].items() if not k.startswith((DFLT + '/', WORK + '/')) and k != wl('.claude.json') or k in HOMED}
    c['fs'].update({k: v for k, v in HOMED.items()})


homed('hop-renamed', 'a managed account is known by its id, whatever it was called', end('old', HERE1, home=ID1), False)
homed('hop-in-slot', 'also as default', end('work', HERE1, home=ID1), False, 'default')
homed('hop-other-home', 'another one had its name', end('work', HERE1, home=ID2), True)
homed('hop-no-home', 'and one without an id was not this one', end('work', HERE1), True)
plan_ = lambda id, desc, fs, ref, dest, **x: mk('b8-plan-' + id, desc, 'B8', op('plan_move', ref=ref, to=dest), ok({'sourceStatus': 'none', 'targetStatus': 'none', 'targetHolds': 'none', **x}), fs=fs)
plan_('hop', 'an earlier move does not make another one the same organization', {DFLT: D(), wl('.claude.json'): who(A1, ORG1, 'One'), WORK + '/.claude.json': who(A2, ORG2, 'Two'), **tx(DFLT, text=mine_(ORG1)), **rec(end('default', HERE1), end('work', THERE2))},
      'default:' + SID, 'work', loginsDiffer=True, crossesOrg=True, **{'reason': None, 'from': [ONE], 'to': TWO__, 'resume': RES(True)})
# names (a login of current or default that is in no other entry)
orgs('name-of-current', 'the login of the account that this process runs on', mine_(ORG3), True, side(ORG3, 'Three'), TWO__, {WORK + '/.claude.json': who(A2, ORG2, 'Two'), '/srv/d': L(DFLT), DFLT + '/.claude.json': who(A1, ORG3, 'Three')}, env=CFG(DFLT))

# ----- accountOfHook: any link can be changed, and what the variable names has to be there (B3)
MOVED_ = {**DEF, WORK: L('/data/b'), '/data/b/.claude.json': gconf(LG2), wl('.claude-old'): L('/data/a'), '/data/a/.claude.json': gconf(LG3)}
LINKED = entry('work', LG2, key='/data/b')
hook('switch-other-link', 'the link ~/.claude-work was changed under the session', {**MOVED_, **record('/data/a')}, 'switched', WORK, env=CFG(WORK, **PID_), **NOW_)
hook('switch-other-link-before', 'here it was not', {**MOVED_, **record('/data/b')}, LINKED, WORK, env=CFG(WORK, **PID_), **NOW_)
hook('switch-other-link-scrubbed', 'also without the variable', {**MOVED_, **record('/data/a')}, 'switched', WORK, env=PID_, **NOW_)
hook('custom-own-record', 'a directory without a name has a record too', {**DEF, **AT_CC, **record('/srv/cc'), DFLT + '/sessions/9.json': F(jd({'pid': 9, 'sessionId': SID, **LIVE}))}, CC, '/srv/cc', over=None, **NOW_)
AWAY_X = {**DEF, WORK: L('/data/x/../old'), '/data/x': L(OFFDISK), PERS: L('/data/old'), '/data/old/.claude.json': gconf(LG3)}
hook('disagree-closed', 'the variable names an account that cannot be looked into, and another one shares its projects', {**DOCS, PERS: D(unreadable=True), WORK + '/projects': L(PERS + '/projects')}, 'disagree', WORK, env=CFG(PERS))

# ----- a target that goes up again is no other account (A2, B4)
mk('a2-state-link-dots-other', 'the text of the target is the directory of another account, and it is not that one', 'A2 state', op('account_at', dir=WORK), ok({}), fs=AWAY_X)
CASES['a2-state-link-dots-other']['expect'] = ok({**described(CASES['a2-state-link-dots-other'], entry('work', None, key='/data/old', launchEnv=go_dir(WORK))), 'state': 'unreadable'})
state('link-dots-resolves', 'a link that can be followed is no doubt, whatever is in its target', 'gone', {'/srv/cc': L('/data/l/old'), '/data/l': L('/data/x/../real'), '/data/x': D(), '/data/real': D()}, x=entry(None, dir='/srv/cc', key='/data/real/old'))
find('last-on-dots-other', 'it last ran on an account whose drive is away, and not on the one that its link reads like', {**AWAY_X, **tx('/data/old', NEW_)}, last=WORK, expect=STOP(WORK))
find('on-dots-other', 'the same when it is bound to it', {**AWAY_X, **tx('/data/old', NEW_)}, args=on({'at': WORK}), expect=STOP(WORK))
find('on-none-and-front', 'no account at all is given too', BOTH_, sid='default:' + SID, args=on({'detect': 'current'}), env=CFG('/srv/new'), expect=err('INVALID_ENTRY', None))
