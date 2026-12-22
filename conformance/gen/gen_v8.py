"""Handover and move: one folder under two spellings, and the swap (spec v0.5)."""
from gen_lib import *
from gen_v4 import *
from gen_v5 import *
from gen_v6 import *
from gen_v4 import o
from gen_v2 import ho
from gen_v3 import FF, fp, move_case, SRC, TGT, tfile, trn, cfgdir, plan_of, gcfg
from gen_v7 import OW, SHUT, at_p, CLAIMS_HOME, TWO_USED, walk, by
from gen_b import A, B, BASE, SID, src_files, cpok

EARLIER = set(CASES)
ONE, TWO_LINES = '1\n', '1\n2\n'


# ----- one project folder under two spellings (B4)
def spelled(id, desc, x, dst, args=OW, src=None, efs=None, plat='darwin', name='handover_session', mine='-Dev', **kw):
    """src and dst are what the homes hold below projects, by path with /; efs is what the destination holds afterwards."""
    w = W(plat)

    def below(account, files):
        root = w('.claude-' + account)
        return {w.j(root, 'projects', *p.split('/')) if p else w.j(root, 'projects'): e for p, e in files.items()}

    src = {mine + '/' + SID + '.jsonl': F(TWO_LINES)} if src is None else src
    fs = {w.j(w('.claude-' + n), '.claude.json'): F('{}') for n in 'ab'}
    fs.update({**below('a', src), **below('b', dst)})
    a = {'id': SID, 'from': 'a', 'to': 'b', **args} if name == 'handover_session' else {'ref': 'a:' + SID, 'to': 'b', **args}
    kept = {p: {'content': e['content']} for p, e in below('a', src).items() if e['type'] == 'file' and not e.get('unreadable')}
    x = {'error': {**x['error'], 'path': w.j(w('.claude-b'), 'projects', *x['error']['path'].split('/'))}} if 'error' in x and x['error'].get('path') else x
    write = {} if name == 'plan_move' else {'expectFs': {**kept, **below('b', efs or {})}}
    mk(id, desc, 'B8' if name != 'handover_session' else 'B4', op(name, **a), x, plat=plat, fs=fs, **write, **kw)


T, T_OLD = '-Dev/' + SID + '.jsonl', '-dev/' + SID + '.jsonl'
DONE = cpok({'copied': ['projects/' + T]})
NEW_THERE = {T_OLD: {'content': TWO_LINES}}
for plat in ('darwin', 'win32'):
    spelled('b4-handover-folder-case-overwrite-' + plat, 'the new copy is not taken away under the other spelling', DONE, {T_OLD: F('old')}, efs=NEW_THERE, plat=plat)
    spelled('b4-ff-folder-case-' + plat, 'the transcripts are compared', DONE, {T_OLD: F(ONE)}, FF, efs=NEW_THERE, plat=plat)
    spelled('b4-handover-folder-case-link-' + plat, 'nothing is written through a link that has another spelling', err('DESTINATION_BLOCKED', '-Dev'),
            {'-dev': J(W(plat)('elsewhere')) if plat == 'win32' else L(W(plat)('elsewhere')), '-x': D()}, efs={'-dev': {'target': W(plat)('elsewhere')}}, plat=plat)
spelled('b4-handover-folder-case-exists', 'a session there is found', err('SESSION_EXISTS', None), {T_OLD: F('old')}, {}, efs={T_OLD: {'content': 'old'}})
spelled('b4-handover-folder-case-free', 'the folder is used as it is', DONE, {'-dev/other.jsonl': F('x')}, {}, efs={**NEW_THERE, '-dev/other.jsonl': {'content': 'x'}})
spelled('b4-handover-folder-case-file', 'a file in the place of the folder', err('DESTINATION_BLOCKED', '-Dev'), {'-dev': F('x')}, efs={'-dev': {'content': 'x'}})
spelled('b4-ff-folder-case-ahead', 'the destination has gone on', err('SESSION_DIVERGED', T), {T_OLD: F('1\n2\n3\n')}, FF, efs={T_OLD: {'content': '1\n2\n3\n'}})
spelled('b4-ff-folder-case-only-there', 'the source has the transcript in another folder', err('SESSION_EXISTS', None), {T_OLD: F(ONE), '-x/' + SID + '.jsonl': F(ONE)}, FF,
        src={'-x/' + SID + '.jsonl': F(TWO_LINES), '-Dev/' + SID + '/a': F('a')}, efs={T_OLD: {'content': ONE}})
spelled('b4-handover-folder-case-source-closed', 'a closed folder of the source is compared by what it is', err('IO_ERROR'), {T_OLD: F('newer')},
        src={'-x/' + SID + '.jsonl': F(TWO_LINES), '-Dev': D(**SHUT)}, efs={T_OLD: {'content': 'newer'}, '-x': None})
spelled('b4-handover-folder-case-destination-closed', 'and so is one of the destination', err('IO_ERROR', T), {'-dev': D(**SHUT)})
SUB = {'-x/' + SID + '.jsonl': F(TWO_LINES), '-Dev/' + SID + '/tool': F('new')}
spelled('b4-handover-folder-case-directory', 'the directory of the session', cpok({'copied': ['projects/-Dev/' + SID + '/tool', 'projects/-x/' + SID + '.jsonl']}),
        {'-x/' + SID + '.jsonl': F(ONE), '-dev/' + SID + '/tool': F('old'), '-dev/' + SID + '/gone': F('old')}, FF, src=SUB,
        efs={'-x/' + SID + '.jsonl': {'content': TWO_LINES}, '-dev/' + SID + '/tool': {'content': 'new'}, '-dev/' + SID + '/gone': None})
spelled('b8-plan-folder-case', 'an older copy is a prefix', ok(plan_of(holds='prefix', differ='unknown', crosses='unknown', cwd=None)), {T_OLD: F(ONE)}, {}, name='plan_move')
spelled('b8-plan-folder-case-ahead', 'a longer one is not', ok(plan_of(holds='diverged', differ='unknown', crosses='unknown', cwd=None)), {T_OLD: F('1\n2\n3\n')}, {}, name='plan_move')
WD = W('darwin')
move_case('b8-move-folder-case', 'and the move goes on', {**{WD('.claude-' + n, '.claude.json'): F('{}') for n in 'ab'}, WD('.claude-a', 'projects', '-Dev', SID + '.jsonl'): F(TWO_LINES),
          WD('.claude-b', 'projects', '-dev', SID + '.jsonl'): F(ONE)},
          ok({'hop': {'version': 1, 'at': '2026-10-06T12:00:00Z', 'via': 'switch', 'from': {'account': 'a', 'accountUuid': None, 'organizationUuid': None, 'sessionId': SID},
              'to': {'account': 'b', 'accountUuid': None, 'organizationUuid': None, 'sessionId': SID}}, 'copied': ['projects/' + T], 'skipped': [],
              'resume': plan_of(cwd=None)['resume']}), expectFs={WD('.claude-b', 'projects', '-dev', SID + '.jsonl'): {'content': TWO_LINES}}, plat='darwin')
# where case matters two spellings are two folders
ho('b4-handover-folder-case-sensitive', 'where case matters there are two folders', cpok({'copied': ['projects/-Dev/sess-1.jsonl']}), OW,
   fs={**BASE, at_p(A, '-Dev'): F('new'), at_p(B, '-dev'): F('old')}, expectFs={at_p(B, '-Dev'): {'content': 'new'}, at_p(B, '-dev'): None})
# two folders of the source that are one in the destination: one directory under two names (a bind mount)
BOTH = {**BASE, at_p(A, '-a'): F('a'), at_p(A, '-b'): F('b'), B + '/projects/-a': D(inode=7), B + '/projects/-b': D(inode=7)}
ho('b4-handover-two-folders-one-there', 'the destination cannot hold both', err('DESTINATION_BLOCKED', B + '/projects/-b'), fs=BOTH, expectFs={at_p(B, '-a'): None, at_p(B, '-b'): None})


# ----- the swap (B4)
NO_WRITE = D(unwritable=True)
TASKS = {A + '/tasks/sess-1/a': F('new'), B + '/tasks/sess-1/a': F('old')}
TR_NEW, TR_OLD = {A + '/projects/-p/sess-1.jsonl': F(TWO_LINES)}, {B + '/projects/-p/sess-1.jsonl': F(ONE)}
ho('b4-handover-old-copy-not-removable', 'what cannot be removed is out of the way', cpok({'copied': ['projects/-p/sess-1.jsonl', 'tasks/sess-1/a']}), FF,
   fs={**BASE, **TR_NEW, **TR_OLD, **TASKS, B + '/tasks/sess-1/m': NO_WRITE, B + '/tasks/sess-1/m/x': F('x')},
   expectFs={at_p(B, '-p'): {'content': TWO_LINES}, B + '/tasks/sess-1/a': {'content': 'new'}, B + '/tasks/sess-1/m': None})
HELD = {**BASE, **TR_NEW, **TR_OLD, B + '/file-history/sess-1/v': F('h'), B + '/projects/-p/sess-1/tool': F('t'), B + '/tasks': NO_WRITE, B + '/tasks/sess-1/a': F('old')}
HELD_FS = {at_p(B, '-p'): {'content': ONE}, B + '/file-history/sess-1/v': {'content': 'h'}, B + '/projects/-p/sess-1/tool': {'content': 't'}, B + '/tasks/sess-1/a': {'content': 'old'}}
ho('b4-handover-swap-undone', 'when one old copy cannot step aside every other goes back', err('IO_ERROR', B + '/tasks/sess-1'), OW, fs=HELD, expectFs=HELD_FS)
ho('b4-ff-swap-undone', 'also with fastForward', err('IO_ERROR', B + '/tasks/sess-1'), FF, fs=HELD, expectFs=HELD_FS)
ho('b4-handover-swap-folder-made-undone', 'a folder that was made for the copy goes too', err('IO_ERROR', B + '/tasks/sess-1'), OW,
   fs={**HELD, at_p(A, '-new'): F('n')}, expectFs={**HELD_FS, B + '/projects/-new': None})
FAR = {'/srv/t/a': F('far'), '/srv/s.jsonl': F('far')}
ho('b4-handover-old-link-steps-aside', 'an old location that is a link is taken away, and what it leads to stays', cpok({'copied': ['projects/-p/sess-1.jsonl', 'tasks/sess-1/a']}), OW,
   fs={**BASE, **TR_NEW, A + '/tasks/sess-1/a': F('new'), **FAR, at_p(B, '-p'): L('/srv/s.jsonl'), B + '/tasks/sess-1': L('/srv/t')},
   expectFs={at_p(B, '-p'): {'type': 'file', 'content': TWO_LINES}, B + '/tasks/sess-1/a': {'content': 'new'}, '/srv/t/a': {'content': 'far'}, '/srv/s.jsonl': {'content': 'far'}})
# what an interrupted swap leaves behind
LEFT = {B + '/projects/-p/sess-1.old.9.abc': D(), B + '/tasks/sess-1.old.9.abc': D(), B + '/projects/-p/sess-1.jsonl.old.9.abc': F('old'), B + '/projects/-p/sess-1.old.9.abc/tool': F('t'), B + '/tasks/sess-1.old.9.abc/a': F('old'), B + '/projects/-p/sess-1.jsonl.tmp.9.abc': F('part')}
LEFT_FS = {p: {'content': e['content']} for p, e in LEFT.items() if e['type'] == 'file'}
ho('b4-handover-after-interrupted', 'what an interrupted handover left is no location of the session', cpok({'copied': ['projects/-p/sess-1.jsonl']}), fs={**BASE, **TR_NEW, **LEFT},
   expectFs={at_p(B, '-p'): {'content': TWO_LINES}, **LEFT_FS})
mk('b4-locate-after-interrupted', 'nor a session to find', 'B4', op('locate_session', id=SID, accounts=['b']), ok({'entries': []}), fs={**BASE, **LEFT})
mk('b4-sessions-for-after-interrupted', 'nor one of the project', 'B4', op('sessions_for', name='b', cwd='/p'), ok({'sessions': []}), fs={**BASE, **LEFT})
mk('b4-sessions-for-all-after-interrupted', 'in any account', 'B4', op('sessions_for_all', cwd='/p'), ok({'sessions': []}), fs={**BASE, **LEFT, B + '/.claude.json': F('{}')})

# ----- never behind a link of the destination
BEHIND = {'/srv/far/' + SID + '.jsonl': F('far'), '/srv/far/' + SID + '/tool': F('far')}
BEHIND_FS = {p: {'content': 'far'} for p in BEHIND}
ho('b4-handover-behind-linked-folder', 'a session behind a linked project folder is not taken away', cpok({'copied': ['projects/-x/sess-1.jsonl']}), OW,
   fs={**BASE, at_p(A, '-x'): F('1'), A + '/projects/-l': D(), B + '/projects/-l': L('/srv/far'), **BEHIND}, expectFs={at_p(B, '-x'): {'content': '1'}, **BEHIND_FS})
ho('b4-handover-behind-linked-projects', 'nor behind linked projects', cpok({'copied': ['tasks/sess-1/a']}), OW,
   fs={**BASE, A + '/tasks/sess-1/a': F('1'), A + '/projects/far': D(), B + '/projects': L('/srv'), **BEHIND}, expectFs={B + '/tasks/sess-1/a': {'content': '1'}, **BEHIND_FS})

# ----- planMove says what would stop the move (B8)
def seen(id, desc, extra, processes=None, **k):
    fp('b8-plan-' + id, desc, {**SRC, **TGT, cfgdir('b'): D(), **extra}, plan_of(**k), **({'processes': processes} if processes else {}))


def rec_at(account, pid=200, **k):
    return cfgdir(account) + '/sessions/%d.json' % pid, k


UNREAD = lambda n: {cfgdir(n) + '/sessions/200.json': F('{}', **SHUT)}
RUNS = {cfgdir('a') + '/sessions/7.json': F(jd({'sessionId': SID, 'procStart': 'T1', 'pidDomain': 'host-1'}))}
DEAD = {cfgdir('a') + '/sessions/8.json': F(jd({'sessionId': SID, 'procStart': 'T1', 'pidDomain': 'host-1'}))}
seen('source-record-closed', 'a record that cannot be read may be of this session', UNREAD('a'), status='unknown')
seen('source-record-closed-live', 'a live one is still live', {**UNREAD('a'), **RUNS}, {'7': {'procStart': 'T1', 'pidDomain': 'host-1'}}, status='live')
seen('source-record-closed-dead', 'a dead one is not known to be the only one', {**UNREAD('a'), **DEAD}, status='unknown')
seen('source-sessions-closed', 'the list cannot be read', {cfgdir('a') + '/sessions': D(**SHUT)}, status='unknown')
seen('target-record-closed', 'the same in the target', UNREAD('b'), tstatus='unknown')
seen('target-sessions-closed', 'and its list', {cfgdir('b') + '/sessions': D(**SHUT)}, tstatus='unknown')

# ----- aliases and the marker file that cannot be looked at
OTHER = {**home(ID1, 'work', 'job'), wl('.claude-zed'): F('', denied=True)}
for verb, a in (('remove', op('remove_alias', alias='job')), ('rename', op('rename_alias', alias='job', to='new'))):
    al('a2-alias-%s-other-unknown' % verb, 'another name may go through this one', a, err('IO_ERROR', wl('.claude-zed')), OTHER, {wl('.claude-job'): {'target': hdir(ID1)}, wl('.claude-new'): None})
    al('a2-alias-%s-slot-unknown' % verb, 'and so may ~/.claude', a, err('IO_ERROR', wl('.claude')), {**home(ID1, 'work', 'job'), wl('.claude'): F('', denied=True)},
       {wl('.claude-job'): {'target': hdir(ID1)}, wl('.claude-new'): None})
MARKER_AT = wl('.' + N)
listed('marker-closed', 'a marker file that cannot be looked at is no account', {**plain('work', LG1), MARKER_AT: F('work', denied=True)}, acc('work', hasG=True))
listed('marker-link-closed', 'nor is a link that cannot be followed', {**plain('work', LG1), MARKER_AT: L('/root/m'), '/root': D(**SHUT)}, acc('work', hasG=True))
listed('marker-directory-closed', 'a directory of that name is one', {**plain('work', LG1), MARKER_AT: D(**SHUT)}, {**acc('code-multi-account', state='unreadable'), 'warnings': ['RESERVED_NAME']}, acc('work', hasG=True))
detect('marker-closed', 'and it does not make the list incomplete', {**plain('work', LG1), MARKER_AT: F('work', denied=True)}, [entry('work', LG1)], None)

# ----- rules that no case held
WORK_IN = entry('work', LG1, aliases=['default', 'work'])
detect('follows-not-other-directory', 'a link to a .claude in another place is an account of its own', {**PLAIN_SLOT, '/srv/.claude/.claude.json': gconf(LG3), wl('.claude-far'): L('/srv/.claude')},
       [entry('far', LG3, key='/srv/.claude'), WORK_IN], WORK_IN)
detect('follows-not-other-case', 'where case matters ~/.Claude is another entry', {**PLAIN_SLOT, wl('.Claude'): D(), wl('.Claude', '.claude.json'): gconf(LG3), wl('.claude-far'): L(wl('.Claude'))},
       [entry('far', LG3, key=wl('.Claude')), WORK_IN], WORK_IN)
ho('b4-handover-sessions-file', 'sessions that is a file holds no records', cpok({'copied': ['projects/-p/sess-1.jsonl']}), fs={**BASE, **TR_NEW, A + '/sessions': F('')})
walk('marker-path-below-file', 'a working directory that is a file has no marker', by('work', 'claim', wl()), {**CLAIMS_HOME, CW: F('')}, cwd=CW)
walk('marker-link-loop-in-repo', 'a loop in a repository is no marker to ignore', by('default', 'default', None), {**DEF, **TWO_USED, MARK: L(MARK), CW + '/.git': D()}, cwd=CW)
listed('own-config-inside', 'a file inside is not the global config of default', {wl('.claude'): L('/mnt/c'), '/mnt/c/.claude.json': gconf(LG1), **CUR}, acc('default'), acc('current', aliasOf='default', dir=wl('.claude')))

for id, c in CASES.items():
    if id not in EARLIER and c['op']['name'] == 'detect' and 'result' in c['expect']:
        c['expect'] = ok({**c['expect']['result'], 'default': without_variable(c)})
