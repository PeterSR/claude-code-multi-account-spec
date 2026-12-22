"""Sessions behind links: counted once, never left out, and not moved past (spec v0.5)."""
from gen_lib import *
from gen_v3 import *
from gen_v9 import *

# ----- allSessions: projects directories and project folders are counted apart (B4)
A_, B_ = wl('.claude-a', 'projects'), wl('.claude-b', 'projects')
every('projects-in-projects', 'the projects of an account is a project folder of another one', {**AB, **t('a', '-p', 's-a'), **t('b', '-q', 's-b'), A_ + '/-b': L(B_)},
      [se('a', '-p', 's-a', T1), se('b', '-q', 's-b', T1)])
every('folder-as-projects', 'and the other way round', {**AB, **t('a', '-p', 's-a'), A_ + '/b/-q/s-b.jsonl': f(T1), B_: L(A_ + '/b')},
      [se('a', '-p', 's-a', T1), se('b', '-q', 's-b', T1)])

# ----- accountOfFile: a linked folder in shared projects (A2)
BIG = {**plain('p1', LG1), **plain('p2', LG2), wl('.claude-p1', 'projects'): L(wl('shared', 'projects')), wl('.claude-p2', 'projects'): L(wl('shared', 'projects')),
       wl('shared', 'projects', '-p'): L(wl('big', '-p')), wl('big', '-p', 's-1.jsonl'): F('')}
IN_SHARED = wl('shared', 'projects', '-p', 's-1.jsonl')
ALL = {'overriddenBy': [], 'state': 'ok', 'projectsDir': wl('shared', 'projects')}
P1_, P2_ = entry('p1', LG1, label='p1', **ALL), entry('p2', LG2, label='p2', **ALL)
of('shared-linked-folder', 'a project folder in shared projects that is a link', IN_SHARED, P1_, BIG)
of('shared-linked-folder-on-p2', 'for the account that this runs on', IN_SHARED, P2_, BIG, env=ON_P2)
of('shared-linked-folder-real-path', 'by the real path it is not known who uses the folder', wl('big', '-p', 's-1.jsonl'), None, BIG)
of('shared-linked-folder-other-shared', 'the real path goes before the path as written', IN_SHARED, {**P2_, 'projectsDir': wl('big')},
   {**plain('p1', LG1), **plain('p2', LG2), wl('.claude-p1', 'projects'): L(wl('shared', 'projects')), wl('.claude-p2', 'projects'): L(wl('big')),
    wl('shared', 'projects', '-p'): L(wl('big', '-p')), wl('big', '-p', 's-1.jsonl'): F('')})

# ----- a session of which the newest copy is behind a link (B4 step 4)
PA, PB = A + '/projects', B + '/projects'
J = SID + '.jsonl'
at = lambda path: err('SOURCE_BLOCKED', path)
OLD_NEW = {**BASE, PA + '/-p/' + J: F('1\n', mtime=T1), PA + '/-q': L('/far/-q'), '/far/-q/' + J: F('1\n2\n', mtime=T2)}
UNTOUCHED = {'/far/-q/' + J: {'content': '1\n2\n'}, PA + '/-p/' + J: {'content': '1\n'}, PB: None}


def blocked(id, desc, fs, x, expectFs):
    """By all three."""
    ho('b4-handover-source-' + id, desc, x, fs=fs, expectFs=expectFs)
    fp('b8-plan-source-' + id, desc, fs, x)
    move_case('b8-move-source-' + id, desc, fs, x, expectFs={**expectFs, wl('.local'): None})


blocked('newer-behind-link', 'the account has a newer copy behind a link: the older one is not taken for it', OLD_NEW, at(PA + '/-q'), UNTOUCHED)
blocked('newer-behind-second-link', 'the first link with a newer one is named, not one with an older one',
        {**OLD_NEW, PA + '/-a': L('/far/-a'), '/far/-a/' + J: F('', mtime='2026-09-30T10:00:00.000Z')}, at(PA + '/-q'), UNTOUCHED)
ho('b4-handover-source-newer-behind-link-target-has-it', 'the message can say that nothing needs to be moved, the code is the same', at(PA + '/-q'), {'overwrite': True},
   fs={**OLD_NEW, PB + '/-q': L('/far/-q')}, expectFs={'/far/-q/' + J: {'content': '1\n2\n'}, PB + '/-p': None})
COPIED = lambda *skipped: cpok({'copied': ['projects/-p/' + J], 'skipped': list(skipped)})
ho('b4-handover-source-older-behind-link', 'an older one behind a link is no reason', COPIED('projects/-q'),
   fs={**OLD_NEW, '/far/-q/' + J: F('', mtime='2026-09-30T10:00:00.000Z')}, expectFs={PB + '/-p/' + J: {'content': '1\n'}})
ho('b4-handover-source-equal-behind-link', 'nor one from the same time', COPIED('projects/-q'),
   fs={**OLD_NEW, '/far/-q/' + J: F('1\n', mtime=T1)}, expectFs={PB + '/-p/' + J: {'content': '1\n'}})
ho('b4-handover-source-link-to-own-folder', 'nor a link to the folder itself, as after a directory was moved', COPIED('projects/-new'),
   fs={**BASE, PA + '/-p/' + J: F('1\n', mtime=T1), PA + '/-new': L(PA + '/-p')}, expectFs={PB + '/-p/' + J: {'content': '1\n'}, PB + '/-new': None})

# ----- a folder behind a link that cannot be looked at (B4 step 4)
SHUT = {**BASE, PA + '/-p': L('/far/-p'), '/far/-p': D(unsearchable=True), '/far/-p/' + J: F('')}
blocked('closed-behind-link', 'cannot be looked at is not the same as not there', SHUT, err('IO_ERROR', PA + '/-p/' + J), {PB: None})
blocked('closed-projects-behind-link', 'also when all of projects is a link', {**BASE, PA: L('/far'), '/far': D(unlistable=True)}, err('IO_ERROR', PA), {PB: None})
blocked('behind-second-link-first-closed', 'a link that has the session goes before one that is closed',
        {**SHUT, PA + '/-q': L('/far/-q'), '/far/-q/' + J: F('')}, at(PA + '/-q'), {PB: None})
ho('b4-handover-source-beside-closed-link', 'with a transcript beside it, a closed one is only skipped', cpok({'copied': ['projects/-q/' + J], 'skipped': ['projects/-p']}),
   fs={**SHUT, PA + '/-q/' + J: F('1\n')}, expectFs={PB + '/-q/' + J: {'content': '1\n'}})
ho('b4-handover-source-behind-dangling-link', 'a link that leads nowhere has nothing', err('SESSION_NOT_FOUND', None), fs={**BASE, PA + '/-p': L('/mnt/p')}, expectFs={PB: None})

# ----- the plan gives the errors that the move would give (B8)
HERE = {**SRC, **TGT, cfgdir('a'): DIRE()}
FOLDER = PB + '/' + PSLUG
fp('b8-plan-target-linked-projects', 'the target reaches the session through a link', {**HERE, PB: L(PA)}, err('DESTINATION_BLOCKED', PB))
fp('b8-plan-target-linked-folder', 'or its project folder is one', {**HERE, FOLDER: L('/far')}, err('DESTINATION_BLOCKED', FOLDER))
fp('b8-plan-target-linked-tasks', 'or a directory that the rest of the session goes to', {**HERE, A + '/tasks/' + SID + '/t.json': F('{}'), B + '/tasks': L('/far')}, err('DESTINATION_BLOCKED', B + '/tasks'))
fp('b8-plan-target-linked-other-folder', 'a link that nothing goes to is no reason', {**HERE, PB + '/-other': L('/far')}, plan_of())
fp('b8-plan-target-linked-live', 'also while it runs', {**HERE, PB: L(PA), A + '/sessions/7.json': F(jd({'sessionId': SID, 'procStart': 'T1', 'pidDomain': 'host-1'}))},
   err('DESTINATION_BLOCKED', PB), processes={'7': {'procStart': 'T1', 'pidDomain': 'host-1'}})
fp('b8-plan-target-unpaired', 'a pair, and a transcript that the source does not have: the move would not go on', {**HERE, **tfile('b', trn()[:20]), **tfile('b', 'x\n', slug='-elsewhere')}, plan_of(holds='other'))
fp('b8-plan-target-unpaired-before-linked', 'that is said before a link', {**HERE, **tfile('b', 'x\n', slug='-elsewhere'), FOLDER: L('/far')}, plan_of(holds='other'))
fp('b8-plan-target-prefix-closed', 'an older copy that could not be replaced', {**HERE, **tfile('b', trn()[:20]), FOLDER + '/' + SID: D(unlistable=True)}, err('IO_ERROR', FOLDER + '/' + SID))
move_case('b8-move-target-linked-projects', 'and nothing is moved or recorded', {**HERE, PB: L(PA)}, err('DESTINATION_BLOCKED', PB), expectFs={wl('.local'): None})
move_case('b8-move-target-unpaired', 'the same for a transcript that the source does not have', {**HERE, **tfile('b', trn()[:20]), **tfile('b', 'x\n', slug='-elsewhere')}, err('SESSION_EXISTS', None), expectFs={wl('.local'): None})

# ----- locateSession: a file once in each account (B4)
def one(account, slug):
    return {**ent(account, slug=slug), 'home': None, 'configDir': cfgdir(account)}


AGO = '2026-10-01T10:00:00Z'
ONE_ = {PA + '/-p/' + J: F('x\n', mtime=AGO), A + '/.claude.json': F('{}')}
loc('b4-locate-folder-before-link', 'a folder goes before a link to it, and the file is found once', {**ONE_, PA + '/-new': L(PA + '/-p')}, [one('a', '-p')])
loc('b4-locate-two-links', 'of two links to one folder the first', {A + '/.claude.json': F('{}'), PA + '/-c': L('/far'), PA + '/-b': L('/far'), '/far/' + J: F('x\n', mtime=AGO)}, [one('a', '-b')])
loc('b4-locate-shared-folder-each-account', 'but each account that has the folder gives one', {**ONE_, PA + '/-new': L(PA + '/-p'), B + '/.claude.json': F('{}'), PB + '/-p': L(PA + '/-p')},
    [one('a', '-p'), one('b', '-p')])

# ----- an account with several homes: the newest copy can be behind a link in another one (A6)
import gen_v4 as h4
TJ_, WORK_F = h4.TJ, h4.F1 + ':' + h4.SID
AAA = wl('.claude-aaa')
TWO = {**plain('aaa', LG1), **plain('zed', LG3), **home(ID1, 'work', login=LG1), hdir(ID1) + TJ_: F(h4.LINE, mtime=T2)}
LINKED = {AAA + '/projects/-w': L('/far/-w')}


def several(id, desc, fs, x):
    fp('b8-plan-homes-' + id, desc, fs, x, ref=WORK_F, to='zed')


several('newer-behind-link', 'the home that has none in its folders has a newer copy behind a link', {**TWO, **LINKED, '/far/-w/' + h4.SID + '.jsonl': F(h4.LINE, mtime=T3)}, err('SOURCE_BLOCKED', AAA + '/projects/-w'))
several('only-behind-link', 'no home has it in its folders, and one that cannot be looked at does not go first',
        {**plain('zed', LG3), **plain('aaa', LG1), **LINKED, '/far/-w': D(unsearchable=True), **home(ID1, 'work', login=LG1), hdir(ID1) + '/projects/-w': L('/far2'), '/far2/' + h4.SID + '.jsonl': F(h4.LINE)},
        err('SOURCE_BLOCKED', hdir(ID1) + '/projects/-w'))
several('closed-behind-link', 'no home has it, and one cannot be looked at', {**plain('zed', LG3), **plain('aaa', LG1), **LINKED, '/far/-w': D(unsearchable=True), **home(ID1, 'work', login=LG1)},
        err('IO_ERROR', AAA + '/projects/-w/' + h4.SID + '.jsonl'))
