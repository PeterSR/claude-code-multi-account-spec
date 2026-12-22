"""What cannot be looked at: before something is changed, and on the way up from the working directory (spec v0.5)."""
from gen_lib import *
from gen_v4 import *
from gen_v5 import *
from gen_v6 import *
from gen_v4 import o
from gen_v2 import ho, unmanaged
from gen_v3 import FF, TX, ad_x, ac_x, fp, move_case, STAY, NOT_ADOPTED, SRC, TGT, tfile, trn, tpath, cfgdir, plan_of, move_ok, HOP_AB
from gen_b import A, B, BASE, SID, FULL_COPIED, src_files, cpok

EARLIER = set(CASES)
SHUT = {'unreadable': True}
OW = {'overwrite': True}


# ----- handover, planMove and moveSession (B4)
def at_p(root, slug, tail='.jsonl'):
    return root + '/projects/' + slug + '/' + SID + tail


TASK = {A + '/tasks/sess-1/t.json': F('{}')}
OLD = {B + TX: F('old')}
OLD_KEPT = {B + TX: {'content': 'old'}, B + '/tasks': None}
ho('b4-handover-source-projects-closed-overwrite', 'the transcript in the destination is not taken away when that in the source is not known', err('IO_ERROR', A + '/projects'), OW,
   fs={**BASE, **TASK, **OLD, A + '/projects': D(**SHUT)}, expectFs=OLD_KEPT)
ho('b4-handover-source-projects-unlistable', 'also when only the list is missing', err('IO_ERROR', A + '/projects'), OW,
   fs={**BASE, **TASK, **OLD, A + '/projects': D(unlistable=True), at_p(A, '-s'): F('1')}, expectFs=OLD_KEPT)
ho('b4-handover-source-projects-unsearchable', 'or the folders in it cannot be told from links', err('IO_ERROR', A + '/projects/-s'), OW,
   fs={**BASE, **TASK, **OLD, A + '/projects': D(unsearchable=True), at_p(A, '-s'): F('1')}, expectFs=OLD_KEPT)
ho('b4-handover-source-folder-closed-tasks-only', 'the session may be in the closed folder, so it is not copied without its transcript', err('IO_ERROR', A + TX),
   fs={**BASE, **TASK, A + '/projects/-home-p-x': D(**SHUT)}, expectFs={B + '/tasks': None})
ho('b4-handover-source-folder-closed-alone', 'nor is it said not to be there', err('IO_ERROR', A + TX), fs={**BASE, A + '/projects/-home-p-x': D(**SHUT)})
TWO_FOLDERS = {**BASE, at_p(A, '-a'): F('1'), A + '/projects/-b': D(**SHUT)}
ho('b4-handover-source-folder-closed-would-delete', 'the destination has a transcript that would go without being compared', err('IO_ERROR', at_p(A, '-b')), OW,
   fs={**TWO_FOLDERS, at_p(B, '-b'): F('newer')}, expectFs={at_p(B, '-b'): {'content': 'newer'}, B + '/projects/-a': None})
ho('b4-handover-source-folder-closed-would-delete-directory', 'or only the directory of the session', err('IO_ERROR', at_p(A, '-b')), OW,
   fs={**TWO_FOLDERS, at_p(B, '-b', '/subagents/a.jsonl'): F('newer')}, expectFs={at_p(B, '-b', '/subagents/a.jsonl'): {'content': 'newer'}, B + '/projects/-a': None})
ho('b4-handover-source-folder-closed-unrelated', 'a closed folder that changes nothing is skipped', cpok({'copied': ['projects/-a/sess-1.jsonl'], 'skipped': ['projects/-b']}), fs=TWO_FOLDERS)
ho('b4-handover-folder-closed-on-both-sides', 'nothing is written there or taken away', cpok({'copied': ['projects/-a/sess-1.jsonl'], 'skipped': ['projects/-b']}), OW,
   fs={**TWO_FOLDERS, B + '/projects/-b': D(**SHUT)}, expectFs={at_p(B, '-a'): {'content': '1'}, B + '/projects/-b': {'type': 'dir'}})
ho('b4-handover-source-tasks-closed', 'the other places of a session must be known', err('IO_ERROR', A + '/tasks/sess-1'), fs={**BASE, at_p(A, '-a'): F('1'), A + '/tasks': D(**SHUT)},
   expectFs={B + '/projects': None})
ho('b4-handover-source-before-destination', 'the source is looked at first', err('IO_ERROR', A + '/tasks/sess-1'),
   fs={**BASE, at_p(A, '-a'): F('1'), A + '/tasks': D(**SHUT), B + '/projects': D(**SHUT)})
ho('b4-handover-destination-projects-unlistable', 'the session may be under another folder there', err('IO_ERROR', B + '/projects'),
   fs={**BASE, at_p(A, '-a'): F('1'), B + '/projects': D(unlistable=True), at_p(B, '-z'): F('2')}, expectFs={B + '/projects/-a': None})
ho('b4-handover-destination-folder-closed-needed', 'the transcript would be written into a closed folder', err('IO_ERROR', at_p(B, '-a')), OW,
   fs={**BASE, at_p(A, '-a'): F('1'), B + '/projects/-a': D(**SHUT)})
ho('b4-handover-destination-folder-closed-unrelated', 'another closed folder does not matter', cpok({'copied': ['projects/-a/sess-1.jsonl']}),
   fs={**BASE, at_p(A, '-a'): F('1'), B + '/projects/-z': D(**SHUT)})
ho('b4-handover-destination-tasks-closed', 'nor may the other places there be unknown', err('IO_ERROR', B + '/tasks/sess-1'),
   fs={**BASE, at_p(A, '-a'): F('1'), B + '/tasks': D(**SHUT)}, expectFs={B + '/projects': None})
ho('b4-handover-linked-parent-closed', 'a parent that is a link is not looked behind', cpok({'copied': ['projects/-a/sess-1.jsonl'], 'skipped': ['tasks']}),
   fs={**BASE, at_p(A, '-a'): F('1'), '/srv/t': D(**SHUT), A + '/tasks': L('/srv/t'), B + '/tasks': L('/srv/t')})
ho('b4-handover-destination-closed-inside', 'what cannot be taken away whole is left whole', err('IO_ERROR', B + '/tasks/sess-1/sub'), OW,
   fs={**BASE, **src_files(), B + '/tasks/sess-1/a.json': F('old'), B + '/tasks/sess-1/sub': D(**SHUT)}, expectFs={B + '/tasks/sess-1/a.json': {'content': 'old'}, B + '/projects': None})
ho('b4-handover-destination-closed-inside-exists', 'without overwrite nothing is taken away', err('SESSION_EXISTS', None), fs={**BASE, **src_files(), B + '/tasks/sess-1/sub': D(**SHUT)})
ho('b4-ff-source-file-history-closed', 'the copy in the destination is kept', err('IO_ERROR', A + '/file-history/sess-1'), FF,
   fs={**BASE, A + TX: F('line1\nline2\n'), A + '/file-history': D(**SHUT), B + TX: F('line1\n'), B + '/file-history/sess-1/v1': F('h')},
   expectFs={B + TX: {'content': 'line1\n'}, B + '/file-history/sess-1/v1': {'content': 'h'}})

# a loop is not a missing directory (A3)
LOOP_D, LOOPED = wl('.claude'), {wl('.claude'): L(wl('.claude'))}
LOOP_AT = err('IO_ERROR', LOOP_D + '/projects')
mk('b4-handover-source-loop', 'a loop of links is not a directory without the session', 'B4', op('handover_session', id=SID, **{'from': 'default', 'to': 'b'}), LOOP_AT, fs={**BASE, **LOOPED})
mk('b4-handover-destination-loop', 'nor one that is free', 'B4', op('handover_session', id=SID, **{'from': 'a', 'to': 'default'}), LOOP_AT, fs={**BASE, **src_files(), **LOOPED}, expectFs={LOOP_D: {'target': LOOP_D}})
mk('b8-plan-source-loop', 'the same for planMove', 'B8', op('plan_move', ref='default:' + SID, to='b'), LOOP_AT, fs={**TGT, **LOOPED})
mk('b8-move-source-loop', 'and moveSession', 'B8', op('move_session', ref='default:' + SID, to='b'), LOOP_AT, fs={**TGT, **LOOPED}, expectFs={cfgdir('b') + '/projects': None})
ho('b4-handover-session-record-loop', 'nor is a record that is a loop no record', err('SESSION_LIVE', None), fs={**BASE, **src_files(), A + '/sessions/200.json': L(A + '/sessions/200.json')}, expectFs={B + '/projects': None})

# ----- sessions before something is changed (B3)
SHUT_RECORD = {A + '/sessions/200.json': F('{}', **SHUT)}
ho('b4-handover-session-record-closed', 'a record that cannot be read may be of this session', err('SESSION_LIVE', None), fs={**BASE, **src_files(), **SHUT_RECORD}, expectFs={B + '/projects': None})
ho('b4-handover-session-record-closed-force', 'force lets it through', cpok({'copied': FULL_COPIED}), {'force': True}, fs={**BASE, **src_files(), **SHUT_RECORD})
ho('b4-handover-session-record-no-record', 'a directory, a link to nothing and other names are no records', cpok({'copied': FULL_COPIED}),
   fs={**BASE, **src_files(), A + '/sessions/200.json': D(), A + '/sessions/201.json': L('/mnt/x'), A + '/sessions/0202.json': F('', **SHUT)})
ho('b4-handover-sessions-closed', 'the list of sessions must be known, also with force', err('IO_ERROR', A + '/sessions'), {'force': True},
   fs={**BASE, **src_files(), A + '/sessions': D(**SHUT)}, expectFs={B + '/projects': None})
ho('b4-ff-target-sessions-closed', 'in the destination too, when its copy is replaced', err('IO_ERROR', B + '/sessions'), FF,
   fs={**BASE, A + TX: F('line1\nline2\n'), B + TX: F('line1\n'), B + '/sessions': D(**SHUT)}, expectFs={B + TX: {'content': 'line1\n'}})
ho('b4-handover-target-sessions-closed', 'and only then', cpok({'copied': FULL_COPIED}), fs={**BASE, **src_files(), B + '/sessions': D(**SHUT)})
mk('b3-closed-record', 'to list the sessions a record that cannot be read is no record', 'B3', op('live_sessions', name='a'), ok({'sessions': []}), fs={**BASE, **SHUT_RECORD})

DSC, WSC = '/home/p/.claude/sessions', '/home/p/.claude-work/sessions'
ad_x('b7-adopt-sessions-closed', 'a live session may be there', err('IO_ERROR', DSC), {'force': True}, {DSC: D(**SHUT)}, {}, expectFs=NOT_ADOPTED)
ad_x('b7-adopt-session-record-closed', 'a record that cannot be read counts as unknown', err('SESSION_LIVE', None), {}, {DSC + '/55.json': F('', **SHUT)}, {}, expectFs=NOT_ADOPTED)
ac_x('b7-activate-sessions-closed', 'a live session may be there', err('IO_ERROR', WSC), {'force': True}, {WSC: D(**SHUT)}, {}, expectFs=STAY)
ac_x('b7-activate-session-record-closed', 'a record that cannot be read counts as unknown', err('SESSION_LIVE', None), {}, {WSC + '/300.json': F('', **SHUT)}, {}, expectFs=STAY)
ACTIVE_P = {'state': 'managed', 'name': 'personal', 'home': None}
ac_x('b7-activate-session-record-closed-force', 'force lets it through', ok(ACTIVE_P), {'force': True}, {WSC + '/300.json': F('', **SHUT)}, {})
ac_x('b7-activate-session-record-closed-exempt', 'and so does its pid', ok(ACTIVE_P), {'exemptPids': [300]}, {WSC + '/300.json': F('', **SHUT)}, {})

FOLDER_A = cfgdir('a') + '/projects/-closed'
fp('b8-plan-source-folder-closed', 'the session may be in the closed folder', {cfgdir('a'): D(), FOLDER_A: D(**SHUT), **TGT}, err('IO_ERROR', FOLDER_A + '/' + SID + '.jsonl'))
fp('b8-plan-source-folder-closed-unrelated', 'found elsewhere', {**SRC, FOLDER_A: D(**SHUT), **TGT}, plan_of())
fp('b8-plan-target-projects-closed', 'what the target holds is not known', {**SRC, **TGT, cfgdir('b') + '/projects': D(**SHUT)}, err('IO_ERROR', cfgdir('b') + '/projects'))
move_case('b8-move-source-file-history-closed', 'the older copy in the target is kept whole', {**SRC, **TGT, cfgdir('a') + '/file-history': D(**SHUT), **tfile('b', trn()[:20]), cfgdir('b') + '/file-history/sess-1/v1': F('h')},
          err('IO_ERROR', cfgdir('a') + '/file-history/sess-1'), expectFs={tpath('b'): {'content': trn()[:20]}, cfgdir('b') + '/file-history/sess-1/v1': {'content': 'h'}})
move_case('b8-move-source-folder-closed-unrelated', 'a closed folder that changes nothing is skipped', {**SRC, **TGT, FOLDER_A: D(**SHUT)}, move_ok(HOP_AB, skipped=['projects/-closed']),
          expectFs={tpath('b'): {'content': trn()}})

# ----- other operations that write (A3)
LIMITS = wl('.local', 'state', N, 'limits')
mk('b5-clear-limits-closed', 'a limit that cannot be seen is not said to be gone', 'B5', op('clear_limited', name='work', window='seven_day', model=None),
   err('IO_ERROR', LIMITS + '/' + LG1['accountUuid'] + '.' + LG1['organizationUuid'] + '.json'), fs={**plain('work', LG1), LIMITS: D(**SHUT)})
UNSEEN = {wl('.claude-new'): F('', denied=True)}
NOT_MADE = {hdir(ID1): None, wl('.local'): None}
o('b1-create-entry-unknown', 'whether the name is free is not known', 'B1', op('create', name='new'), err('IO_ERROR', wl('.claude-new')), {**DEF, **UNSEEN}, NOT_MADE)
o('b7-adopt-entry-unknown', 'the same for adopt', 'B7', op('adopt', name='new'), err('IO_ERROR', wl('.claude-new')), {**DEF, **UNSEEN}, {**NOT_MADE, wl('.claude'): {'type': 'dir'}})
al('a2-alias-add-entry-unknown', 'and for a new alias', op('add_alias', ref='work', alias='new'), err('IO_ERROR', wl('.claude-new')), {**home(ID1, 'work'), **UNSEEN})

# ----- a level of the walk that cannot be looked at (A4 step 2)
TWO_USED = {**plain('work', LG1), **plain('zed', LG2)}
SUB = CW + '/sub'
LEVEL = {CW + '/.' + N: F('zed\n', denied=True)}
CLOSED_CWD = {CW: D(**SHUT)}


def walk(id, desc, x, fs, cwd=SUB, **kw):
    mk('a4-' + id, desc, 'A4 Step 2', op('resolve'), x, cwd=cwd, fs=fs, **kw)


def by(name, source, matched, warnings=(), **k):
    return ok({**rr(wl, name, source, matched, warnings=list(warnings)), 'home': None, **k})


NO_CWD, NOT_KNOWN = 'CWD_UNAVAILABLE', 'MARKER_UNKNOWN'
walk('cwd-closed-two-accounts', 'whose the working directory is is not known', err(NO_CWD, None), {**TWO_USED, **CLOSED_CWD}, cwd=CW)
walk('cwd-closed-two-accounts-marker-above', 'a marker further up is not the nearest one', err(NO_CWD, None), {**TWO_USED, **CLOSED_CWD, wl('.' + N): F('work')}, cwd=CW)
walk('cwd-closed-two-accounts-below', 'a directory below the closed one', err(NO_CWD, None), {**TWO_USED, **CLOSED_CWD})
walk('cwd-closed-two-accounts-env', 'an account that is chosen by name is used', ok({**rr(wl, 'work', 'env'), 'home': None}), {**TWO_USED, **CLOSED_CWD}, cwd=CW, env=env(name='work'))
walk('cwd-closed-one-account', 'with one account there is nothing to mistake', by('default', 'default', None, [NO_CWD]), {**DEF, **CLOSED_CWD}, cwd=CW)
walk('cwd-closed-one-account-claim', 'and what is known counts', by('work', 'claim', wl(), [NO_CWD]), {**plain('work', LG1, spec={'directories': ['~/']}), **CLOSED_CWD}, cwd=CW)
fails('cwd-closed-home-unlistable', 'how many accounts there are is not known', err('IO_ERROR', wl()), {wl(): D(unlistable=True), **TWO_USED, **CLOSED_CWD}, cwd=CW)
start('cwd-closed-one-account', 'started with a warning', 'default', 'default', NONE, {**DEF, **CLOSED_CWD}, warnings=[NO_CWD], cwd=CW)
fails('cwd-closed-two-accounts', 'not started on just any account', err(NO_CWD, None), {**TWO_USED, **CLOSED_CWD}, cwd=CW)
SUB_WORK = {SUB + '/.' + N: F('work\n')}
walk('level-closed-above-marker', 'a level above the one that decides is not looked at', by('work', 'marker-file', SUB + '/.' + N), {**TWO_USED, **LEVEL, **SUB_WORK})
walk('level-closed-then-marker', 'a marker further up, with a warning', by('work', 'marker-file', wl('.' + N), [NOT_KNOWN]), {**TWO_USED, **LEVEL, wl('.' + N): F('work'), SUB: D()})
CLAIMS_HOME = {**plain('work', LG1, spec={'directories': ['~/']}), **plain('zed', LG2)}
walk('level-closed-then-claim', 'a claim further up', by('work', 'claim', wl(), [NOT_KNOWN]), {**CLAIMS_HOME, **LEVEL, SUB: D()})
walk('level-closed-then-default', 'or nothing', by('default', 'default', None, [NOT_KNOWN]), {**DEF, **TWO_USED, **LEVEL, SUB: D()})
walk('level-closed-claimed', 'a claim on the directory itself is known', by('work', 'claim', CW, [NOT_KNOWN]), {**plain('work', LG1, spec={'directories': ['~/proj']}), **plain('zed', LG2), **LEVEL, SUB: D()})
walk('level-closed-twice', 'one warning, for the nearest', by('default', 'default', None, [NOT_KNOWN]), {**DEF, **TWO_USED, **LEVEL, wl('.' + N): F('', denied=True), SUB: D()})
walk('level-closed-one-account', 'nothing to say with one account', by('default', 'default', None), {**DEF, **LEVEL, SUB: D()})
walk('level-closed-is-cwd', 'the marker of the working directory itself', err(NO_CWD, None), {**TWO_USED, **LEVEL}, cwd=CW)
start('level-closed', 'started with a warning', 'default', 'default', NONE, {**DEF, **TWO_USED, **LEVEL, SUB: D()}, warnings=[NOT_KNOWN], cwd=SUB)
FAR = {MARK: L('/root/m'), '/root': D(**SHUT)}
walk('marker-link-closed-target', 'a marker that cannot be followed is not taken for none', err('MARKER_INVALID', MARK), {**TWO_USED, **FAR}, cwd=CW)
walk('marker-link-closed-target-in-repo', 'in a repository it is ignored like any marker there', by('default', 'default', None, ['MARKER_IGNORED_IN_REPO'], ignoredMarkers=[MARK]),
     {**DEF, **TWO_USED, **FAR, CW + '/.git': D()}, cwd=CW)
walk('marker-link-loop', 'a loop leads nowhere', by('default', 'default', None), {**DEF, **TWO_USED, MARK: L(MARK)}, cwd=CW)
mk('a4-marker-parse-link-closed-target', 'the same for the file alone', 'A4 Marker parsing', op('parse_marker', path=MARK), err('MARKER_INVALID', MARK), fs=FAR)
mk('a4-marker-parse-below-closed', 'a path that cannot be reached is none', 'A4 Marker parsing', op('parse_marker', path=MARK), ok({'kind': 'none', 'name': None, 'pool': None, 'candidates': []}), fs=CLOSED_CWD)

# ----- rules about names that follow ~/.claude and about order that no case held
detect('follows-relative-elsewhere', 'a relative link starts where it is itself', {**PLAIN_SLOT, '/srv/l': L('../home/p/.claude'), wl('.claude-current'): L('/srv/l')}, [FW])
detect('follows-darwin-other-case', 'a link to .Claude leads to ~/.claude where case does not matter', {**plain('work', LG1, 'darwin'), wd('.claude'): L(wd('.claude-work')), wd('.claude-current'): L(wd('.Claude'))},
       [entry('work', LG1, 'darwin', aliases=CDW)], entry('work', None, 'darwin', aliases=CDW, configDir=wd('.claude'), globalConfig=wd('.claude.json'), launchEnv=go_plain()), plat='darwin')
listed('global-config', 'whether it has a global config is what it is for the account', {wl('.claude'): L('/mnt/c'), '/mnt/c': D(), wl('.claude.json'): gconf(LG1), **CUR},
       acc('default', hasG=True), acc('current', aliasOf='default', hasG=True, dir=wl('.claude')))
# ~/.claude is not there, as between the two steps of a switch on Windows
GAP = {**plain('work', LG1), **CUR}
LOST = gone('current', 'dangling', key=wl('.claude'))
detect('follows-missing', 'the name is still one of ~/.claude, and leads nowhere', GAP, [entry('work', LG1)], None, unavailable=[LOST])
detect('follows-missing-used', 'also when only plain claude has been used', {**GAP, wl('.claude.json'): gconf(LG2)}, [entry('default', LG2), entry('work', LG1)], unavailable=[LOST])
detect('follows-missing-chain', 'also through another name', {**GAP, wl('.claude-again'): L('.claude-current')}, [entry('work', LG1)], None,
       unavailable=[gone('again', 'dangling', key=wl('.claude')), LOST])
listed('missing', 'with its own state', GAP, acc('current', state='dangling'), acc('work', hasG=True))
ref('a2-ref-follows-missing', 'and cannot be used by name', 'current', err('ACCOUNT_UNAVAILABLE', wl('.claude-current')), GAP)
env_of('follows-missing', 'its environment is that of default', 'current', go_plain(), GAP)
account_at('follows-missing', 'and by its path it is default', wl('.claude-current'), entry('default'), GAP)
al('a2-alias-follows-missing-rename', 'it is not renamed', op('rename_alias', alias='current', to='zed'), err('HOME_NOT_MANAGED', None), GAP, {wl('.claude-zed'): None})
homes('a2-homes-follows-closed', 'with its state when ~/.claude cannot be looked into', FCLOSED, hm('default', state='unreadable', aliases=['current', 'default']), hm('current', state='unreadable'), hm('work', state='unreadable'))


def found_in(dir, slug):
    return hit(None, dir, slug=slug, transcriptPath=dir + '/projects/' + slug + '/' + SID4 + '.jsonl')


BOTH = [found_in(CLIENT, '-z'), found_in('/srv/cc', '-a')]
mk('b4-locate-config-dir-before-slug', 'two directories without a name in the order of their paths', 'B4', op('locate_session', id=SID4),
   ok({'entries': [{**x, 'configDir': d} for x, d in zip(BOTH, (CLIENT, '/srv/cc'))]}), fs={CLIENT + '/.claude.json': gconf(LG3), '/srv/cc': D(), **{x['transcriptPath']: F('') for x in BOTH}}, **HERE)
C2 = hdir(ID2, 'darwin')
account_at('conflict-last', 'a name that means two directories describes neither', C2, entry(ID2, None, 'darwin', id=ID2, aliases=['job']),
           {**home(ID1, 'job', plat='darwin', links=()), wd('.claude-job'): L(C2), C2: D(**SHUT)}, plat='darwin')

for id, c in CASES.items():
    if id not in EARLIER and c['op']['name'] in ('detect', 'account_at') and 'result' in c['expect']:
        x = c['expect']['result']
        c['expect'] = ok({**x, 'default': without_variable(c)} if c['op']['name'] == 'detect' else {**x, 'state': state_of(c, x['configDir'])})
