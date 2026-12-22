"""Locks: the slot lock for what is written in ~/.claude, and taking over (spec v0.5)."""
from gen_lib import *
from gen_v4 import *
from gen_v5 import *
from gen_b import AC, AD, E1, M2, managed, stored, unmanaged

NOW_, STALE = '2026-10-06T12:00:00Z', '2026-10-06T11:59:49Z'
SLOT = wl('.claude-slot.lock')
SPEC = wl('.claude', '.claude-code-multi-account.json')
STATE = wl('.claude', '.claude-code-multi-account-state.json')
HELD, OLD_LOCK = D(mtime=NOW_), D(mtime=STALE)
BUSY = err('LOCK_BUSY', SLOT)
THERE = {'type': 'dir'}
SPECFILE = {'version': 1, 'directories': ['/srv/a']}
SIGNED_OUT = {wl('.claude'): D(), wl('.claude.json'): F('{}')}
CLAIM = op('claim', name='default', dir='/srv/b')
LGR = {'accountUuid': LG1['accountUuid'], 'organizationUuid': LG1['organizationUuid']}


def lock(id, desc, o, expect, fs, expectFs, **kw):
    mk(id, desc, 'A3', o, expect, fs=fs, expectFs=expectFs, **kw)


# ----- every writer of a file in ~/.claude
WRITERS = {
    'claim': (CLAIM, {**DEF, SPEC: F(jd(SPECFILE))}, SPEC, ok({'directories': ['/srv/a', '/srv/b']})),
    'unclaim': (op('unclaim', name='default', dir='/srv/a'), {**DEF, SPEC: F(jd(SPECFILE))}, SPEC, ok({'directories': []})),
    'update-spec-file': (op('update_spec_file', name='default', patch={'label': 'L'}), {**DEF, SPEC: F(jd(SPECFILE))}, SPEC, ok({**SPECFILE, 'label': 'L'})),
    'confirm-login': (op('confirm_login', ref='default'), {**DEF, SPEC: F(jd(SPECFILE))}, SPEC, ok({'login': LGR})),
    'mark-limited': (op('mark_limited', name='default', entry=E1), {**SIGNED_OUT, STATE: F(jd({'version': 1, 'limits': []}))}, STATE, ok({'limits': [stored(E1)]})),
    'clear-limited': (op('clear_limited', name='default', window='x', model=None), {**SIGNED_OUT, STATE: F(jd({'version': 1, 'limits': []}))}, STATE, ok({'limits': []})),
}
for id, (o, fs, file, done) in WRITERS.items():
    lock('a3-slot-lock-' + id, 'the slot is being switched, so ~/.claude can become another directory', o, BUSY, {**fs, SLOT: HELD},
         {SLOT: THERE, file: {'content': fs[file]['content']}, file + '.lock': None})
    lock('a3-slot-lock-' + id + '-stale', 'a slot lock that somebody left behind', o, done, {**fs, SLOT: OLD_LOCK}, {SLOT: None, SLOT + '.takeover': None, file + '.lock': None})
lock('a3-slot-lock-file-lock-busy', 'the slot lock is released when that of the file cannot be had', CLAIM, err('LOCK_BUSY', SPEC + '.lock'),
     {**DEF, SPEC + '.lock': HELD}, {SLOT: None, SPEC + '.lock': THERE, SPEC: None})
lock('a3-slot-lock-no-directory', '~/.claude is not made while the slot is being switched', CLAIM, BUSY, {wl('.claude.json'): gconf(LG1), SLOT: HELD}, {wl('.claude'): None, SLOT: THERE})
IN_SLOT = managed(wl)
W_SPEC = wl('.claude-work', '.claude-code-multi-account.json')
lock('a3-slot-lock-same-directory', 'the account that is in the slot, by its own name: the same directory', op('claim', name='work', dir='/srv/b'), BUSY,
     {**IN_SLOT, SLOT: HELD}, {SLOT: THERE, W_SPEC: None})
lock('a3-slot-lock-link-to-it', 'a name that is a link to ~/.claude', op('claim', name='x', dir='/srv/b'), BUSY,
     {**DEF, wl('.claude'): D(), wl('.claude-x'): L(wl('.claude')), SLOT: HELD}, {SLOT: THERE, SPEC: None})
lock('a3-slot-lock-other-account', 'another account does not need it', op('claim', name='b', dir='/srv/b'), ok({'directories': ['/srv/b']}),
     {**DEF, **plain('b', LG2), SLOT: HELD}, {SLOT: THERE, wl('.claude-b', '.claude-code-multi-account.json'): {'type': 'file'}})
lock('a3-slot-lock-limits-of-a-login', 'nor does the file of a login, which is not in ~/.claude', op('mark_limited', name='default', entry=E1), ok({'limits': [stored(E1)]}),
     {**DEF, SLOT: HELD}, {SLOT: THERE, STATE: None})
lock('a3-slot-lock-nothing-to-clear', 'nor one that has nothing to write', op('clear_limited', name='default', window='x', model=None), ok({'limits': []}),
     {**SIGNED_OUT, SLOT: HELD}, {SLOT: THERE, STATE: None})
lock('a3-slot-lock-win32', 'on Windows', op('claim', name='default', dir='D:\\b'), err('LOCK_BUSY', ww('.claude-slot.lock')),
     {ww('.claude'): D(), ww('.claude.json'): gconf(LG1), ww('.claude-slot.lock'): HELD}, {ww('.claude-slot.lock'): THERE}, plat='win32')

# ----- taking over
B_SPEC = wl('.claude-b', '.claude-code-multi-account.json')
B_LOCK, CLAIM_B = B_SPEC + '.lock', op('claim', name='b', dir='/srv/b')
TAKE = B_LOCK + '.takeover'
for id, desc, expect, fs, after in [
    ('stale', 'a stale lock is taken over and nothing is left', ok({'directories': ['/srv/b']}), {B_LOCK: OLD_LOCK}, {B_LOCK: None, TAKE: None}),
    ('busy', 'somebody else is taking it over', err('LOCK_BUSY', B_LOCK), {B_LOCK: OLD_LOCK, TAKE: HELD}, {B_LOCK: THERE, TAKE: THERE, B_SPEC: None}),
    ('left-behind', 'a takeover that was killed is cleared away for the next try', err('LOCK_BUSY', B_LOCK), {B_LOCK: OLD_LOCK, TAKE: OLD_LOCK}, {B_LOCK: THERE, TAKE: None, B_SPEC: None}),
    ('exactly-10s', 'the age of a takeover is judged like that of a lock', err('LOCK_BUSY', B_LOCK), {B_LOCK: OLD_LOCK, TAKE: D(mtime='2026-10-06T11:59:50Z')}, {B_LOCK: THERE, TAKE: THERE}),
    ('fresh-lock', 'a lock that is not stale is not taken over', err('LOCK_BUSY', B_LOCK), {B_LOCK: HELD, TAKE: OLD_LOCK}, {B_LOCK: THERE, TAKE: THERE}),
    ('no-lock', 'without a lock what is left of a takeover does not matter', ok({'directories': ['/srv/b']}), {TAKE: HELD}, {B_LOCK: None, TAKE: THERE}),
]:
    lock('a3-takeover-' + id, desc, CLAIM_B, expect, {**plain('b', LG2), **fs}, after)

# ----- a first look that fails while somebody holds the slot lock
HALF = {**M2, wl('.claude.json'): L(wl('.claude-personal', '.claude.json'))}
for id, desc, o, fs, expect, late in [
    ('activate', 'the slot looks broken in the middle of a switch', AC('personal'), HALF, BUSY, err('SLOT_STATE', None)),
    ('activate-name', 'whatever the error is', AC('nope'), M2, BUSY, err('ACCOUNT_NOT_FOUND', wl('.claude-nope'))),
    ('adopt', 'somebody else may be adopting', AD(), managed(wl), BUSY, err('SLOT_STATE', None)),
]:
    mk('b7-first-look-' + id, desc, 'B7', o, expect, fs={**fs, SLOT: HELD}, expectFs={SLOT: THERE})
    mk('b7-first-look-' + id + '-stale', desc + ', with a lock that was left behind', 'B7', o, late, fs={**fs, SLOT: OLD_LOCK}, expectFs={SLOT: None})
for id, desc, o, expect in [('activate-invalid-name', 'an error that is the same at any moment does not wait', AC('Bad'), err('INVALID_NAME', None)),
                            ('adopt-reserved-name', 'nor for a new name', AD('profiles'), err('RESERVED_NAME', None))]:
    mk('b7-first-look-' + id, desc, 'B7', o, expect, fs={**M2, SLOT: HELD}, expectFs={SLOT: THERE})
for id, o, fs, expect in [('activate', AC('nope'), M2, err('ACCOUNT_NOT_FOUND', wl('.claude-nope'))), ('adopt', AD(), managed(wl), err('SLOT_STATE', None))]:
    mk('b7-first-look-' + id + '-unwritable', 'without a lock the error of the first look counts', 'B7', o, expect, fs={**fs, wl.h: D(unwritable=True)}, expectFs={SLOT: None})

# ----- a home directory that is not writable (A3)
SEALED = {wl.h: D(unwritable=True), wl('.claude'): D()}
for id, (o, fs, file, done) in WRITERS.items():
    lock('a3-slot-lock-' + id + '-home-unwritable', 'only ~/.claude can be written, as in a container', o, done, {**fs, **SEALED}, {SLOT: None, file + '.lock': None})
lock('a3-slot-lock-home-unwritable-stale', 'a slot lock that was left there cannot be taken over', CLAIM, ok({'directories': ['/srv/b']}), {**DEF, **SEALED, SLOT: OLD_LOCK}, {SLOT: THERE, SPEC + '.lock': None})
lock('a3-slot-lock-home-unwritable-held', 'a slot lock that somebody holds counts there too', CLAIM, BUSY, {**DEF, **SEALED, SLOT: HELD}, {SLOT: THERE, SPEC: None})
lock('a3-slot-lock-home-unwritable-file-busy', 'and so does the lock of the file', CLAIM, err('LOCK_BUSY', SPEC + '.lock'), {**DEF, **SEALED, SPEC + '.lock': HELD}, {SPEC: None, SPEC + '.lock': THERE})
LINKED_SEALED = {**IN_SLOT, wl.h: D(unwritable=True)}
for id in ('claim', 'confirm-login', 'mark-limited'):
    lock('a3-slot-lock-' + id + '-home-unwritable-linked', '~/.claude is a link that somebody else can be able to switch', WRITERS[id][0], err('IO_ERROR', SLOT),
         {**LINKED_SEALED, **({wl('.claude-work', '.claude.json'): gconf(LG1)} if id == 'confirm-login' else {})}, {SLOT: None, W_SPEC: None})
lock('a3-slot-lock-home-unwritable-linked-follower', 'a name that follows it means the account by its own name', op('claim', name='cur', dir='/srv/b'), ok({'directories': ['/srv/b']}),
     {**LINKED_SEALED, wl('.claude-cur'): L(wl('.claude'))}, {SLOT: None, W_SPEC: {'type': 'file'}})
lock('a3-slot-lock-home-unwritable-linked-follower-only', 'and default when the account has no other name', op('claim', name='cur', dir='/srv/b'), err('IO_ERROR', SLOT),
     {wl('.claude'): L('/srv/cc'), wl('.claude-cur'): L(wl('.claude')), '/srv/cc/.claude.json': gconf(LG1), wl.h: D(unwritable=True)}, {SLOT: None, '/srv/cc/.claude-code-multi-account.json': None})
lock('a3-slot-lock-home-unwritable-linked-own-name', 'the account in the slot by its own name, which does not go through the link', op('claim', name='work', dir='/srv/b'), ok({'directories': ['/srv/b']}),
     LINKED_SEALED, {SLOT: None, W_SPEC: {'type': 'file'}, W_SPEC + '.lock': None})
for id, o in [('adopt', AD()), ('activate', AC('work'))]:
    mk('b7-' + id + '-home-unwritable', 'the slot is not changed without its lock', 'B7', o, err('IO_ERROR', SLOT), fs={**(unmanaged(wl) if id == 'adopt' else M2), wl.h: D(unwritable=True)}, expectFs={SLOT: None})
mk('b7-adopt-claude-is-home', '~/.claude leads to the home directory, and the slot lock is taken once', 'B7', AD(), err('SLOT_STATE', None), fs={wl('.claude'): L(wl.h), wl('.claude.json'): F('{}')}, expectFs={SLOT: None})
