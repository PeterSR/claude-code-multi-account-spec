"""Four calls for programs that work with sessions: findSession, organizationsOf, accountOfProcess, and gone or unreadable (spec v0.6)."""
from gen_lib import *
from gen_v5 import *
from gen_v6 import state_of
from gen_v9 import described
from gen_v3 import jl

# the tables between gen_v6 and this one
for c in CASES.values():
    x = c['expect'].get('result')
    if x and c['op']['name'] == 'account_at':
        x['state'] = state_of(c, x['configDir'])
    for a in x['unavailable'] if x and c['op']['name'] == 'detect' else []:
        if a['state'] == 'dangling':
            a['state'] = state_of(c, a['configDir'])
    for a in (x or {}).get({'discover': 'accounts', 'homes': 'homes'}.get(c['op']['name']), []):  # these say it by the same rule
        if a['state'] == 'dangling':
            a['state'] = state_of(c, a['configDir'])

WORK, PERS, DFLT = wl('.claude-work'), wl('.claude-personal'), wl('.claude')
SID, SID2 = '0b0b0b0b-0b0b-4b0b-8b0b-0b0b0b0b0b0b', '0c0c0c0c-0c0c-4c0c-8c0c-0c0c0c0c0c0c'
OLD_, MID_, NEW_ = ('2026-10-0%dT10:00:00' % n for n in (1, 2, 3))
OFFDISK = '/mnt/usb/claude'  # nothing of it is there

# ----- gone, or not to be read now (A2). What is expected is written out here
def state(id, desc, want, fs, dir='/srv/cc', x=None, plat='linux'):
    mk('a2-state-' + id, desc, 'A2 state', op('account_at', dir=dir), ok({}), fs={**plain('default', LG1, plat), **fs}, plat=plat)
    c = CASES['a2-state-' + id]
    c['expect'] = ok({**described(c, x or entry(None, plat=plat, dir=dir)), 'state': want})
    assert state_of(c, dir) == want, (id, state_of(c, dir))


state('deleted', 'nothing is there, and the directory that would hold it can be listed', 'gone', {'/srv': D()})
state('used', 'a directory', 'ok', {'/srv/cc': D()})
state('closed', 'it is there and cannot be looked into', 'unreadable', {'/srv/cc': D(unreadable=True)})
state('unsearchable', 'nor when only its entries cannot be reached', 'unreadable', {'/srv/cc': D(unsearchable=True)})
state('unlistable', 'that its entries cannot be listed does no harm', 'ok', {'/srv/cc': D(unlistable=True)})
state('parent-missing', 'the directory that would hold it is not there either, as without its drive', 'unreadable', {}, '/mnt/usb/cc')
state('parent-unlistable', 'nor can it be listed', 'unreadable', {'/srv': D(unlistable=True)})
state('parent-closed', 'nor can it be looked into', 'unreadable', {'/srv': D(unreadable=True), '/srv/cc': D()})
state('parent-file', 'nor is it a directory', 'unreadable', {'/srv': F('')})
state('mount-point-empty', 'below an empty mount point it looks deleted', 'gone', {'/mnt/usb': D()}, '/mnt/usb/cc')
state('mount-point-itself', 'and the mount point itself is an empty directory', 'ok', {'/mnt/usb': D()}, '/mnt/usb')
for i, d, plat in (('mnt', '/mnt', 'linux'), ('media', '/media', 'linux'), ('media-user', '/media/p', 'linux'), ('run-media-user', '/run/media/p', 'linux'), ('volumes', '/Volumes', 'darwin'),
                   ('mnt-darwin', '/mnt', 'darwin'), ('volumes-linux', '/Volumes', 'linux')):
    state('drive-' + i, 'a drive is mounted right there, and its mount point can go when it does', 'unreadable', {d: D()}, d + '/DISK', plat=plat)
state('drive-link', 'the same for what a link leads to', 'unreadable', {'/srv/cc': L('/run/media/p/DISK'), '/run/media/p': D()}, x=entry(None, dir='/srv/cc', key='/run/media/p/DISK'))
state('drive-link-in', 'and for a path that leads there through a link', 'unreadable', {'/srv': L('/media/p'), '/media/p': D()}, x=entry(None, dir='/srv/cc', key='/media/p/cc'))
state('drive-other-case', 'in another spelling where case does not matter', 'unreadable', {'/Volumes': D()}, '/volumes/DISK', entry(None, plat='darwin', dir='/volumes/DISK', key='/Volumes/DISK'), plat='darwin')
state('drive-other-case-linux', 'and not where it does', 'gone', {'/volumes': D()}, '/volumes/DISK')
state('drive-below', 'a directory on a drive was deleted when the drive is there', 'gone', {'/run/media/p/DISK': D()}, '/run/media/p/DISK/cc')
state('drive-below-media', 'also one level deeper than the drive of a user', 'gone', {'/media/p/DISK': D()}, '/media/p/DISK/cc')
state('drive-near', 'other directories below /run hold no drives', 'gone', {'/run/x/p': D()}, '/run/x/p/cc')
state('drive-file', 'a file there is still seen', 'gone', {'/mnt/cc': F('')}, '/mnt/cc')
state('file', 'a file has its place', 'gone', {'/srv/cc': F('')})
state('fifo', 'or anything else that is no directory', 'gone', {'/srv/cc': X()})
state('link-to-file', 'or a link to one', 'gone', {'/srv/cc': L('/srv/f'), '/srv/f': F('')}, x=entry(None, dir='/srv/cc', key='/srv/f'))
state('link-deleted', 'the directory that held the target can be listed', 'gone', {'/srv/cc': L('/data/cc'), '/data': D()}, x=entry(None, dir='/srv/cc', key='/data/cc'))
state('link-drive', 'and here it is not there', 'unreadable', {'/srv/cc': L(OFFDISK)}, x=entry(None, dir='/srv/cc', key=OFFDISK))
state('link-relative', 'a relative target is seen from the link', 'gone', {'/srv/cc': L('../data/cc'), '/data': D()}, x=entry(None, dir='/srv/cc', key='/data/cc'))
state('link-chain-deleted', 'links are followed as far as they lead', 'gone', {'/srv/cc': L('/srv/b'), '/srv/b': L('/data/cc'), '/data': D()}, x=entry(None, dir='/srv/cc', key='/data/cc'))
state('link-chain-drive', 'the last one decides', 'unreadable', {'/srv/cc': L('/srv/b'), '/srv/b': L(OFFDISK)}, x=entry(None, dir='/srv/cc', key=OFFDISK))
state('link-parent', 'a link further up is followed too', 'gone', {'/srv': L('/data'), '/data': D()}, x=entry(None, dir='/srv/cc', key='/data/cc'))
state('link-parent-drive', 'also one that leads nowhere', 'unreadable', {'/srv': L(OFFDISK)}, x=entry(None, dir='/srv/cc', key=OFFDISK + '/cc'))
state('link-unlistable', 'the target may be there', 'unreadable', {'/srv/cc': L('/data/cc'), '/data': D(unlistable=True)}, x=entry(None, dir='/srv/cc', key='/data/cc'))
state('loop', 'nobody deleted anything in a loop', 'unreadable', {'/srv/cc': L('/srv/cc')})
state('loop-two', 'nor in one of two links', 'unreadable', {'/srv/cc': L('/srv/b'), '/srv/b': L('/srv/cc')})
state('win32-deleted', 'the same on Windows', 'gone', {'D:\\x': D()}, 'D:\\x\\cc', plat='win32')
state('win32-junction-drive', 'a junction to a folder that is not there', 'unreadable', {ww('.claude-work'): J('D:\\x\\cc')}, ww('.claude-work'),
      entry('work', plat='win32', key='D:\\x\\cc', launchEnv=go_dir(ww('.claude-work'))), plat='win32')

state('win32-no-drive', 'a drive has no directory that would hold it', 'unreadable', {}, 'D:\\', entry(None, plat='win32', dir='D:\\', globalConfig='D:\\.claude.json'), plat='win32')
state('win32-mnt', 'on Windows no directory is one for drives', 'gone', {'C:\\mnt': D()}, 'C:\\mnt\\cc', plat='win32')

LEFT = lambda st, key: gone('work', st, key=key, label='work')
for i, st, key, fs in (('deleted', 'gone', '/data/work', {'/data': D()}), ('drive', 'unreadable', OFFDISK, {})):
    mk('a2-detect-state-' + i, 'an entry in unavailable has the same two states', 'A2 detect', op('detect'), ok({}), fs={**DEF, WORK: L(key), **fs})
    c = CASES['a2-detect-state-' + i]
    me = described(c, E)
    c['expect'] = ok({'accounts': [me], 'current': me, 'default': me, 'unavailable': [LEFT(st, key)], 'complete': False, 'warnings': []})


# ----- findSession (B4)
def tx(dir, when=OLD_, slug='-home-p', id=SID, text='x\n', **k):
    return {dir + '/projects/' + slug + '/' + id + '.jsonl': F(text, mtime=when + 'Z', **k)}


def at(acc, when=OLD_, slug='-home-p', id=SID, status='none', sep='/', session=None):
    """One account with the session. session changes what the entry says."""
    dir = acc['configDir']
    return {'account': acc, 'session': {'account': acc['name'], 'home': acc['home'], 'configDir': dir, 'slug': slug, 'transcriptPath': dir + sep + sep.join(('projects', slug, id + '.jsonl')),
                                        'mtime': when + '.000Z', 'cwd': None, 'status': status, 'owner': None, 'orgsSeen': None, **(session or {})}}


def coded(path, env):
    """A path in unread, with why it is there."""
    code = ('CONFIG_DIR_REDIRECTED' if path.endswith('settings.json') else 'IO_ERROR' if '/projects' in path else 'LISTING_FAILED' if path == wl()
            else 'CONFIG_DIR_MISSING' if path == (env or {}).get('CLAUDE_CONFIG_DIR') else 'ACCOUNT_UNAVAILABLE')
    return {'path': path, 'code': code}


def find(id, desc, fs, *found, sid=SID, unread=(), expect=None, last=None, args=None, status=None, **kw):
    """found: the copies in order, the first is the one to go on with. None of them: null. status: over all of them, when it is not what theirs say."""
    a = {'id': sid, **({'lastOn': last} if last else {}), **(args or {})}
    mk('b4-find-' + id, desc, 'B4 findSession', op('find_session', **a), expect or ok(None), fs=fs, **kw)
    c = CASES['b4-find-' + id]
    if found:
        full = [{**f, 'account': described(c, f['account'])} for f in found]
        theirs = {f['session']['status'] for f in full}
        c['expect'] = ok({'id': sid.split(':')[-1], **full[0], 'status': status or next(x for x in ('live', 'unknown', 'dead', 'none') if x in theirs), 'others': full[1:], 'unread': [coded(p, kw.get('env')) for p in sorted(unread)]})


TWO_X = DOCS
W2, P3 = entry('work', LG2), entry('personal', LG3)
TWO_ = {**DOCS, **plain('personal', LG3)}
# a machine with ~/.claude only
find('standard', 'one account, and nothing to set up', {**DEF, **tx(DFLT)}, at(E))
find('standard-last-on', 'with the directory that the program stored', {**DEF, **tx(DFLT)}, at(E), last=DFLT)
find('standard-none', 'no such session', {**DEF, **tx(DFLT, id=SID2)})
find('standard-new', 'before the first session', DEF)
find('standard-nothing', 'before Claude Code has been used at all', {})
find('standard-folders', 'the newest of several project folders', {**DEF, **tx(DFLT), **tx(DFLT, NEW_, '-home-p-b')}, at(E, NEW_, '-home-p-b'))
find('standard-live', 'the status is that of locateSession', {**DEF, **tx(DFLT), DFLT + '/sessions/7.json': F(jd({'pid': 7, 'sessionId': SID, 'procStart': 'T1', 'pidDomain': 'host-1'}))},
     at(E, status='live'), processes={'7': {'procStart': 'T1', 'pidDomain': 'host-1'}})
find('standard-closed-transcript', 'the transcript cannot be read, and there is still an answer', {**DEF, **tx(DFLT, unreadable=True)}, at(E))
find('standard-darwin', 'on macOS', {**plain('default', LG1, 'darwin'), **tx(wd('.claude'))}, at(entry('default', LG1, 'darwin')), plat='darwin')
find('standard-win32', 'on Windows', {**plain('default', LG1, 'win32'), ww('.claude') + '\\projects\\C--r\\' + SID + '.jsonl': F('x\n', mtime=OLD_ + 'Z')},
     at(entry('default', LG1, 'win32'), slug='C--r', sep='\\'), plat='win32')
find('standard-front', 'with the account in front', {**DEF, **tx(DFLT)}, at(E), sid='default:' + SID)
find('standard-no-logins', 'without the login', {**DEF, **tx(DFLT)}, at(entry('default')), args={'logins': False})
find('standard-config-dir', 'CLAUDE_CONFIG_DIR is a directory that has no name', {'/srv/cc/.claude.json': gconf(LG2), **tx('/srv/cc')}, at(entry(None, LG2, dir='/srv/cc')), env={'CLAUDE_CONFIG_DIR': '/srv/cc'})
# cwd: where claude --resume has to run
SAYS = lambda *lines: ''.join(l if isinstance(l, str) else jd(l) + '\n' for l in lines)
HERE_ = {'cwd': wl()}
def where_(id, desc, text, cwd, **kw):
    find('cwd-' + id, desc, {**DEF, **tx(DFLT, text=text)}, at(E, session={'cwd': cwd}), **kw)


where_('first', 'the directory of the session', SAYS({**HERE_, 'type': 'user'}), wl())
where_('later', 'it is not on the first line', SAYS({'type': 'mode'}, {'message': {'cwd': '/x'}}, {**HERE_, 'type': 'user'}, {'cwd': wl('.')}), wl())
where_('other-project', 'the first is that of another project', SAYS({'cwd': '/srv/other'}, {'cwd': 5}, HERE_), wl())
where_('after-long-line', 'a line of 65537 bytes is passed over, and reading goes on after it', SAYS({**HERE_, 'x': ''}).replace('"x": ""', '"x": "' + 'y' * (65537 - len(jd({**HERE_, 'x': ''}))) + '"').replace(wl(), '/home.p') + SAYS(HERE_), wl())
where_('long-line', 'one of 65536 bytes is read', SAYS({**HERE_, 'x': 'y' * (65536 - len(jd({**HERE_, 'x': ''})))}), wl())
where_('far', 'however far down it is', SAYS({'x': 'y' * 60000}) * 4 + SAYS(HERE_), wl())
where_('unfinished', 'a last line without a newline does not count', SAYS({'type': 'mode'}) + jd(HERE_), None)
where_('none', 'no line names it', SAYS({'type': 'mode'}), None)
where_('escaped', 'the key can be written with an escape', '{"\\u0063wd": "' + wl() + '"}\n', wl())
find('cwd-others', 'only that of the answer is read', {**TWO_X, **tx(WORK, NEW_, text=SAYS(HERE_)), **tx(DFLT, text=SAYS(HERE_))}, at(entry('work', LG2), NEW_, session={'cwd': wl()}), at(E))
find('cwd-last-on', 'also when an account is chosen that is not the newest', {**TWO_X, **tx(WORK, NEW_, text=SAYS(HERE_)), **tx(DFLT, text=SAYS({'cwd': '/home.p'}))}, at(E, session={'cwd': '/home.p'}), at(entry('work', LG2), NEW_), last=DFLT)
# several accounts: the order
BOTH_ = {**TWO_, **tx(WORK, NEW_), **tx(DFLT, OLD_)}
SAME_AGE = {**TWO_, **tx(WORK), **tx(DFLT), **tx(PERS)}
find('one-of-two', 'the only account that has it', {**TWO_, **tx(WORK)}, at(W2))
find('newest', 'the newest copy, and the other one', BOTH_, at(W2, NEW_), at(E))
find('newest-not-current', 'also when this process runs on another', {**TWO_, **tx(WORK, NEW_), **tx(PERS, OLD_)}, at(W2, NEW_), at(P3), env={'CLAUDE_CONFIG_DIR': PERS})
find('last-on', 'the account it last ran on goes before a newer copy, which is shown', BOTH_, at(E), at(W2, NEW_), last=DFLT)
find('last-on-newest', 'and can be the newest', BOTH_, at(W2, NEW_), at(E), last=WORK)
find('last-on-spelling', 'any path to it', {**BOTH_, '/srv/d': L(DFLT)}, at(E), at(W2, NEW_), last='/srv/d/')
find('last-on-inode', 'also by device and inode', {**BOTH_, DFLT: D(inode=7), '/srv/d': D(inode=7)}, at(E), at(W2, NEW_), last='/srv/d')
find('equal-current', 'of equally new ones that of this process, then default, then by name', SAME_AGE, at(W2), at(E), at(P3), env={'CLAUDE_CONFIG_DIR': WORK})
find('equal-default', 'default before the names', SAME_AGE, at(E), at(P3), at(W2))
find('equal-names', 'then by name', {**TWO_, **tx(WORK), **tx(PERS)}, at(P3), at(W2))
find('millisecond', 'a millisecond decides', {**TWO_, **tx(WORK), PERS + '/projects/-home-p/' + SID + '.jsonl': F('x\n', mtime='2026-10-01T10:00:00.001Z')},
     at(P3, session={'mtime': '2026-10-01T10:00:00.001Z'}), at(W2))
find('newer-date-older-content', 'a date says nothing about the content: without lastOn the copy is taken, and others shows the longer one',
     {**TWO_, **tx(WORK, NEW_, text='1\n'), **tx(PERS, OLD_, text='1\n2\n')}, at(W2, NEW_), at(P3))
find('shared', 'a folder that two accounts share counts for both', {**TWO_, WORK + '/projects': L('/srv/s'), PERS + '/projects': L('/srv/s'), '/srv/s/-home-p/' + SID + '.jsonl': F('x\n', mtime=OLD_ + 'Z')},
     at(W2), at(P3), last=WORK)
find('empty-copy', 'the entry of a folder without the transcript is no copy', {**TWO_, **tx(WORK), PERS + '/projects/-home-p/' + SID: D()}, at(W2))
find('link-transcript', 'nor is a transcript that is a link', {**TWO_, **tx(WORK), PERS + '/projects/-home-p/' + SID + '.jsonl': L('/srv/t')}, at(W2))
# managed homes and ~/.claude that can be switched
H1_ = WS
SLOT_ = {**SLOTTED, **tx(hdir(ID1))}
find('managed', 'a managed home', {**DEF, **home(ID1, 'work', login=LG2), **tx(hdir(ID1))}, at(entry('work', LG2, id=ID1)))
find('last-on-alias', 'by the link that names it', {**DEF, **home(ID1, 'work', login=LG2), **tx(hdir(ID1)), **tx(DFLT, NEW_)}, at(entry('work', LG2, id=ID1)), at(E, NEW_), last=WORK)
TWO_HOMES = {**SLOTTED, **home(ID2, 'personal', login=LG3), **tx(hdir(ID1), OLD_), **tx(hdir(ID2), NEW_)}
H2_ = entry('personal', LG3, id=ID2)
find('last-on-switched', 'a stored ~/.claude that is a link can have meant another account, so the newest copy is taken', TWO_HOMES, at(H2_, NEW_), at(H1_), last=DFLT)
find('last-on-switched-key', 'the directory of the account itself is meant', TWO_HOMES, at(H1_), at(H2_, NEW_), last=hdir(ID1))
# lastOn that is gone or cannot be read
STOP = lambda path: err('ACCOUNT_UNAVAILABLE', path)
AWAY_AT = lambda dir, target: {'error': {**err('CONFIG_DIR_REDIRECTED', dir + '/settings.json')['error'], 'target': target}}  # its sessions are at target
find('last-on-deleted', 'its account was deleted: the newest copy', BOTH_, at(W2, NEW_), at(E), last=wl('.claude-old'))
find('last-on-renamed', 'its account has another name now', {**DEF, **plain('job', LG2), **tx(wl('.claude-job'))}, at(entry('job', LG2)), last=WORK)
find('last-on-link-deleted', 'a link is left of it', {**BOTH_, wl('.claude-old'): L('/data/old'), '/data': D()}, at(W2, NEW_), at(E), last=wl('.claude-old'))
find('last-on-drive', 'its drive is not mounted: nothing is taken in its place', {**BOTH_, wl('.claude-usb'): L(OFFDISK)}, last=wl('.claude-usb'), expect=STOP(wl('.claude-usb')))
find('last-on-drive-not-listed', 'also for a directory without a name', BOTH_, last=OFFDISK, expect=STOP(OFFDISK))
find('last-on-drive-only', 'also when nobody else has the session', DEF, last=OFFDISK, expect=STOP(OFFDISK))
find('last-on-closed', 'or it cannot be looked into', {**BOTH_, PERS: D(unreadable=True)}, last=PERS, expect=STOP(PERS))
find('last-on-loop', 'or it is a loop', {**BOTH_, wl('.claude-l'): L(wl('.claude-l'))}, last=wl('.claude-l'), expect=STOP(wl('.claude-l')))
find('last-on-projects-closed', 'its transcripts cannot be listed', {**BOTH_, PERS + '/projects': D(unlistable=True)}, last=PERS, expect=STOP(PERS + '/projects'))
find('last-on-folder-closed', 'nor can those of one project', {**BOTH_, PERS + '/projects/-q': D(unreadable=True)}, last=PERS, expect=STOP(PERS + '/projects/-q'))
find('last-on-projects-drive', 'its projects are on a drive that is not there', {**BOTH_, PERS + '/projects': L(OFFDISK)}, last=PERS, expect=STOP(PERS + '/projects'))
find('last-on-without', 'it does not have the session any more', BOTH_, at(W2, NEW_), at(E), last=PERS)
find('last-on-closed-elsewhere', 'it has the session, so another folder of it does not matter', {**TWO_, **tx(WORK), WORK + '/projects/-q': D(unreadable=True)}, at(W2), last=WORK, unread=[WORK + '/projects/-q'])
find('last-on-custom', 'a directory that is not listed is searched too', {**BOTH_, '/srv/cc/.claude.json': gconf(LG3), **tx('/srv/cc')}, at(entry(None, LG3, dir='/srv/cc')), at(W2, NEW_), at(E), last='/srv/cc')
find('last-on-relative', 'a relative path', BOTH_, last='cc', expect=err('INVALID_ENTRY', None))
# what cannot be read elsewhere
CLOSED_P = {**DEF, **plain('work', LG2), PERS: D(unreadable=True)}
find('unread-account', 'another account cannot be read: the answer is given and names it', {**CLOSED_P, **tx(WORK)}, at(W2), unread=[PERS])
find('unread-drive', 'nor one on a drive that is not there', {**DEF, PERS: L(OFFDISK), **tx(DFLT)}, at(E), unread=[PERS])
find('unread-folder', 'nor a folder', {**TWO_, PERS + '/projects/-q': D(unreadable=True), **tx(WORK)}, at(W2), unread=[PERS + '/projects/-q'])
find('unread-deleted', 'a link that is left of a deleted account holds nothing', {**DEF, PERS: L('/data/p'), '/data': D(), **tx(DFLT)}, at(E))
find('unread-none', 'it was not found, and it may be in the one that cannot be read', CLOSED_P, expect=err('IO_ERROR', PERS))
find('unread-none-first', 'the first path', {**CLOSED_P, DFLT + '/projects': D(unlistable=True)}, expect=err('IO_ERROR', PERS))
find('unread-none-deleted', 'a deleted one does not count here either', {**DEF, PERS: L('/data/p'), '/data': D()})
find('unread-home', 'the names cannot be listed', {**DEF, **tx(DFLT), **UNLISTED}, at(E), unread=[wl()])
find('unread-home-none', 'nor can one say that there is none', {**DEF, **UNLISTED}, expect=err('IO_ERROR', wl()))
find('unread-config-dir', 'the directory that this process should run on is on a drive that is not there', {**DEF, **tx(DFLT)}, at(E), unread=[OFFDISK], env={'CLAUDE_CONFIG_DIR': OFFDISK})
find('unread-config-dir-new', 'or is not there yet', {**DEF, '/srv': D(), **tx(DFLT)}, at(E), env={'CLAUDE_CONFIG_DIR': '/srv/new'})
find('projects-file', 'projects is a file', {**TWO_, PERS + '/projects': F(''), **tx(WORK)}, at(W2))
find('folder-link-deleted', 'a link instead of a folder that leads nowhere', {**TWO_, PERS + '/projects/-q': L('/data/q'), '/data': D(), **tx(WORK)}, at(W2))
find('folder-link-drive', 'and one to a drive that is not there', {**TWO_, PERS + '/projects/-q': L(OFFDISK), **tx(WORK)}, at(W2), unread=[PERS + '/projects/-q'])
# an account in front is binding
find('front', 'the account in front, though another copy is newer', BOTH_, at(E), at(W2, NEW_), sid='default:' + SID)
find('front-last-on', 'it goes before lastOn', BOTH_, at(E), at(W2, NEW_), sid='default:' + SID, last=WORK)
find('front-last-on-drive', 'which is not looked at', BOTH_, at(E), at(W2, NEW_), sid='default:' + SID, last=OFFDISK)
find('front-last-on-relative', 'a relative one is refused all the same', BOTH_, sid='default:' + SID, last='cc', expect=err('INVALID_ENTRY', None))
find('front-last-on-relative-first', 'before the account is looked at', BOTH_, sid='nobody:' + SID, last='cc', expect=err('INVALID_ENTRY', None))
find('last-on-empty', 'an empty one is as not given', BOTH_, at(W2, NEW_), at(E), args={'lastOn': ''})
find('last-on-drive-removed', 'its drive was mounted right there and is gone with its mount point', {**BOTH_, wl('.claude-usb'): L('/run/media/p/DISK'), '/run/media/p': D()}, last=wl('.claude-usb'), expect=STOP(wl('.claude-usb')))
find('name-not-usable', 'a directory that detect does not list is not searched', {**DEF, **tx(wl('.claude-work copy')), wl('.claude-work copy', '.claude.json'): gconf(LG2)})
find('front-not-there', 'without the session there no other account is tried', BOTH_, sid='personal:' + SID, expect=err('SESSION_NOT_FOUND', None))
find('front-unknown', 'an account that does not exist', BOTH_, sid='nobody:' + SID, expect=err('ACCOUNT_NOT_FOUND', wl('.claude-nobody')))
find('front-drive', 'an account that cannot be read', {**BOTH_, wl('.claude-usb'): L(OFFDISK)}, sid='usb:' + SID, expect=STOP(wl('.claude-usb')))
find('front-folder-closed', 'the session may be in a folder there that cannot be read', {**BOTH_, PERS + '/projects/-q': D(unreadable=True)}, sid='personal:' + SID, expect=err('IO_ERROR', PERS + '/projects/-q'))
find('front-login', 'a login means the account with it', BOTH_, at(W2, NEW_), at(E), sid=F2 + ':' + SID)
SAME_LOGIN = {**DEF, **plain('work', LG2), **plain('job', LG2)}
find('front-login-one', 'of two accounts with a login the one that has the session', {**SAME_LOGIN, **tx(WORK)}, at(W2), sid=F2 + ':' + SID)
find('front-login-both', 'and when both have it nobody knows', {**SAME_LOGIN, **tx(WORK), **tx(wl('.claude-job'))}, sid=F2 + ':' + SID, expect=err('REFERENCE_AMBIGUOUS', None))
find('invalid-id', 'an id that does not fit', DEF, sid='../x', expect=err('INVALID_SESSION_ID', None))
find('invalid-ref', 'nor one with an account', DEF, sid='work:../x', expect=err('INVALID_SESSION_REF', None))
find('invalid-id-first', 'the id is checked before lastOn', DEF, sid='a/b', last='cc', expect=err('INVALID_SESSION_ID', None))


# ----- organizationsOf (B8)
ORG1, ORG2, ORG3 = O1, O2, 'dddddddd-dddd-4ddd-8ddd-dddddddddddd'
who = lambda acc, org, name=None: F(jd({'oauthAccount': {'accountUuid': acc, 'organizationUuid': org, **({} if name is None else {'organizationName': name})}}))
said = lambda *orgs, owner=None: jl({'type': 'user', 'cwd': wl()}, *({'type': 'credential_org', 'organizationUuid': o} for o in orgs), *([{'type': 'session-owner', **owner}] if owner else []))
mine_ = lambda org: said(owner={'accountUuid': A1, 'organizationUuid': org})
side = lambda uuid, name=None: {'uuid': uuid, 'name': name}


def orgs(id, desc, text, crosses, from_, to, fs=None, ref='default:' + SID, target=None, expect=None, ask=None, reason=None, resume=None, **kw):
    """text is the transcript in ~/.claude, which is signed in to ORG1 (One), as work is to ORG2 (Two). from_ is one or a list. Without a
    reason it is that the login is replaced when to is None, and that the transcript does not say it for any other "unknown"."""
    from_ = from_ if isinstance(from_, list) else [from_] if from_ else []
    reason = reason or ('account_login_replaced' if to is None else 'session_unknown' if crosses == 'unknown' else None)
    ask = crosses is not False if ask is None else ask
    base = {DFLT: D(), wl('.claude.json'): who(A1, ORG1, 'One'), WORK + '/.claude.json': who(A2, ORG2, 'Two')}
    mk('b8-orgs-' + id, desc, 'B8 organizationsOf', op('organizations_of', ref=ref, **(target or {'to': 'work'})),
       expect or ok({'ask': ask, 'crosses': crosses, 'reason': reason, 'from': from_, 'to': to, 'resume': resume}), fs={**base, **tx(DFLT, text=text), **(fs or {})}, **kw)


ONE, TWO__ = side(ORG1, 'One'), side(ORG2, 'Two')
SELF = {'to': 'default'}
SETS = lambda o: {WORK + '/settings.json': F(jd(o))}
RES = lambda flag=False, cwd=wl(): {'cwd': cwd, 'args': ['--resume', SID] + ['--allow-account-switch'] * flag}
def alone(id, *a, ask=False, flag=False, **kw):
    """The account that the session is in. flag: with --allow-account-switch."""
    orgs(id, *a, target=SELF, ask=ask, **{'resume': RES(flag), **kw})
    CASES['b8-orgs-' + id]['fs'].pop(WORK + '/.claude.json')


alone('standard', 'one account goes on with its own session', mine_(ORG1), False, ONE, ONE)
alone('standard-new-login', 'somebody has signed in to another organization since, and no login here knows the first', mine_(ORG3), True, side(ORG3), ONE, ask=True, flag=True)
alone('standard-no-name', 'a login that has no name for it', mine_(ORG1), False, side(ORG1), side(ORG1), {wl('.claude.json'): who(A1, ORG1)})
alone('standard-signed-out', 'nobody is signed in', mine_(ORG1), 'unknown', side(ORG1), None, {wl('.claude.json'): F('{}')}, reason='account_unknown')
alone('standard-api-key', 'an API key is used, and nobody knows its organization', mine_(ORG1), 'unknown', ONE, None, env={'ANTHROPIC_API_KEY': 'k'})
alone('standard-no-owner', 'the transcript names no organization', said(), 'unknown', None, ONE)
orgs('other', 'another account in another organization', mine_(ORG1), True, ONE, TWO__)
orgs('other-same', 'another account in the same one', mine_(ORG2), False, TWO__, TWO__)
orgs('same-person', 'the same person in another organization', mine_(ORG1), True, ONE, TWO__, {WORK + '/.claude.json': who(A1, ORG2, 'Two')})
orgs('earlier', 'an earlier organization differs, though the last one does not', said(ORG1, owner={'accountUuid': A2, 'organizationUuid': ORG2}), True, [ONE, TWO__], TWO__)
orgs('earlier-unknown-name', 'the first that differs is the one to name', said(ORG2, ORG3, ORG1), True, [side(ORG3), ONE, TWO__], TWO__)
orgs('owner-first', 'the last owner goes first', said(ORG3, owner={'accountUuid': A1, 'organizationUuid': ORG1}), True, [ONE, side(ORG3)], TWO__)
orgs('owner-without', 'a last owner without an organization is not known, so it is not the same', said(ORG2, owner={'accountUuid': A2}), 'unknown', TWO__, TWO__)
orgs('owner-without-differs', 'and one that differs still does', said(ORG1, owner={'accountUuid': A2}), True, ONE, TWO__)
orgs('empty-ids', 'empty ids are not the same organization', said('', owner={'accountUuid': A1, 'organizationUuid': ''}), 'unknown', None, None, {WORK + '/.claude.json': who(A2, '', 'Two')}, reason='account_unknown')
orgs('target-unknown', 'the account has no organization id', mine_(ORG1), 'unknown', ONE, None, {WORK + '/.claude.json': F(jd({'oauthAccount': {'accountUuid': A2}}))}, reason='account_unknown')
orgs('name-of-target', 'the name that the account has for it goes first', mine_(ORG2), False, side(ORG2, 'Mine'), side(ORG2, 'Mine'),
     {WORK + '/.claude.json': who(A2, ORG2, 'Mine'), wl('.claude-abc', '.claude.json'): who(A1, ORG2, 'Theirs')})
orgs('name-blank', 'a blank name is none, so that of another login', mine_(ORG2), False, TWO__, TWO__,
     {WORK + '/.claude.json': who(A2, ORG2, ' '), wl('.claude-xyz', '.claude.json'): who(A1, ORG2, 'Two')})
for i, o in (('helper', {'apiKeyHelper': 'x'}), ('key', {'env': {'ANTHROPIC_API_KEY': 'k'}}), ('redirected', {'env': {'CLAUDE_CONFIG_DIR': '/srv/s'}})):
    orgs('replaced-' + i, 'the login of the account may be replaced: never the same, and no organization to name', mine_(ORG2), 'unknown', TWO__, None, SETS(o))
    orgs('replaced-' + i + '-differs', 'what differs from the login still does', mine_(ORG1), True, ONE, None, SETS(o))
orgs('replaced-unreadable', 'nor with settings that cannot be read', mine_(ORG2), 'unknown', TWO__, None, {WORK + '/settings.json': F('{}', unreadable=True)})
orgs('transcript-closed', 'the transcript cannot be read', 'x', None, None, None, {**tx(DFLT, unreadable=True)}, expect=err('IO_ERROR', DFLT + '/projects/-home-p/' + SID + '.jsonl'))
orgs('account-unknown', 'the account does not exist', mine_(ORG1), None, None, None, target={'to': 'nobody'}, expect=err('ACCOUNT_NOT_FOUND', wl('.claude-nobody')))
orgs('custom', 'an account without a name', mine_(ORG1), True, ONE, side(ORG3, 'Three'), {'/srv/cc/.claude.json': who(A2, ORG3, 'Three')}, target={'at': '/srv/cc'})
orgs('current', 'this account', mine_(ORG1), True, ONE, TWO__, target={'detect': 'current'}, env={'CLAUDE_CONFIG_DIR': WORK})
LAST = lambda **o: jd({'type': 'session-owner', **o})
HALF_ = '{"type": "session-owner", "organ'
for i, desc, text in (('credential-without', 'a line that the content went somewhere, without where', mine_(ORG2) + SAYS({'type': 'credential_org'})),
                      ('credential-number', 'or with something that is no id', mine_(ORG2) + SAYS({'type': 'credential_org', 'organizationUuid': 5})),
                      ('credential-odd', 'or with one that does not fit', mine_(ORG2) + SAYS({'type': 'credential_org', 'organizationUuid': 'a_b'})),
                      ('earlier-owner-without', 'an earlier owner without an organization', SAYS({'type': 'session-owner', 'accountUuid': A1}) + mine_(ORG2)),
                      ('unfinished-owner', 'a last owner without a newline was not read, so nobody knows', mine_(ORG2) + LAST(accountUuid=A1, organizationUuid=ORG1)),
                      ('unfinished-credential', 'nor was this', mine_(ORG2) + jd({'type': 'credential_org', 'organizationUuid': ORG1})),
                      ('unfinished-same', 'also when it is the same one', mine_(ORG2) + LAST(accountUuid=A2, organizationUuid=ORG2))):
    orgs(i, desc, text, 'unknown', TWO__, TWO__)
orgs('unfinished-half', 'nor one that is no JSON yet', mine_(ORG2) + HALF_, 'unknown', TWO__, TWO__)
orgs('unfinished-half-other', 'one that is not about an organization says nothing', mine_(ORG2) + '{"type": "user", "mess', False, TWO__, TWO__)
orgs('unfinished-other', 'and one of another kind neither', mine_(ORG2) + jd({'type': 'user', 'organizationUuid': ORG1}), False, TWO__, TWO__)
orgs('unfinished-differs', 'one that differs before it still does', mine_(ORG1) + LAST(accountUuid=A2, organizationUuid=ORG2), True, ONE, TWO__)
orgs('unfinished-alone', 'it is the only one', LAST(accountUuid=A2, organizationUuid=ORG2), 'unknown', None, TWO__)
for i, text in (('credential-without', mine_(ORG2) + SAYS({'type': 'credential_org'})), ('unfinished', mine_(ORG2) + LAST(accountUuid=A1, organizationUuid=ORG1))):
    mk('b8-plan-crosses-' + i, 'planMove says the same, and the rest of the plan is as before', 'B8', op('plan_move', ref='default:' + SID, to='work'),
       ok({'sourceStatus': 'none', 'targetStatus': 'none', 'targetHolds': 'none', 'loginsDiffer': True, 'crossesOrg': 'unknown', 'reason': 'session_unknown', 'from': [side(ORG2)], 'to': side(ORG2),
           'resume': {'cwd': wl(), 'args': ['--resume', SID, '--allow-account-switch']}}),
       fs={DFLT: D(), wl('.claude.json'): who(A1, ORG1), WORK + '/.claude.json': who(A2, ORG2), **tx(DFLT, text=text)})
mk('b8-plan-crosses-owner-without', 'planMove says the same', 'B8', op('plan_move', ref='default:' + SID, to='work'),
   ok({'sourceStatus': 'none', 'targetStatus': 'none', 'targetHolds': 'none', 'loginsDiffer': 'unknown', 'crossesOrg': 'unknown', 'reason': 'session_unknown', 'from': [side(ORG2)], 'to': side(ORG2),
       'resume': {'cwd': wl(), 'args': ['--resume', SID, '--allow-account-switch']}}),
   fs={DFLT: D(), wl('.claude.json'): who(A1, ORG1), WORK + '/.claude.json': who(A2, ORG2), **tx(DFLT, text=said(ORG2, owner={'accountUuid': A2}))})


# ----- accountOfProcess (B3)
LIVE, HOME_ = {'procStart': 'T1', 'pidDomain': 'host-1'}, {'HOME': wl()}
record = lambda dir, sid=SID, start='T1', dom='host-1': {dir + '/sessions/7.json': F(jd({'pid': 7, 'sessionId': sid, 'procStart': start, 'pidDomain': dom}))}


# why there is no account: the reason, the account that has the record, and its session id
WHY = {'standard-neither': ('no_record',), 'not-there': ('no_process',), 'lookup-failed': ('unreadable',), 'reused': ('no_record',), 'other-domain': ('other_environment',),
       'record-invalid': ('no_record',), 'pid-zero': ('no_process',), 'pid-negative': ('no_process',), 'nothing-used': ('no_record',), 'disagree': ('switched', W2, SID),
       'two-records-no-env': ('several_records',), 'redirected': ('redirected',), 'redirected-record': ('redirected', E, SID), 'redirected-no-env': ('redirected', E, SID),
       'redirected-to-other': ('redirected', W2, SID), 'redirected-no-logins': ('redirected', entry('default'), SID), 'settings-closed': ('unreadable', E, SID),
       'settings-closed-no-env': ('unreadable', E, SID), 'relative': ('no_account',), 'gone': ('no_account',), 'closed': ('unreadable',), 'other-home': ('other_environment',),
       'switch-after': ('switched', entry('personal', LG3, id=ID2), SID), 'switch-after-no-env': ('not_certain', entry('personal', LG3, id=ID2), SID),
       'switch-no-record': ('no_record',), 'switch-two-records': ('several_records',), 'switch-by-variable': ('no_record',)}


def proc(id, desc, fs, acc, sid=SID, env=None, entry_=LIVE, own=None, args=None, pid=7, over=None, **kw):
    """env: that of the process, None when it cannot be read. own: that of the caller."""
    table = {} if entry_ is None else {'7': {**entry_, **({} if env is None else {'env': env})}}
    mk('b3-process-' + id, desc, 'B3 accountOfProcess', op('account_of_process', pid=pid, **(args or {})), ok(None), fs=fs, processes=table, env=own, **kw)
    c = CASES['b3-process-' + id]
    seen = {**c, 'env': env if env is not None else c['env']}
    last = lambda a: json.loads(fs[a['key'] + '/sessions/7.json']['content']) if a['key'] + '/sessions/7.json' in fs else None
    if acc:
        rec = last(acc)
        c['expect'] = ok({'account': {**described(seen, acc), **({} if over is None else {'overriddenBy': over})}, 'sessionId': sid,
                          'record': rec if rec and rec['procStart'] == 'T1' and rec['pidDomain'] == 'host-1' else None, 'recordedIn': None, 'reason': None})
    else:
        reason, a, sid = (*WHY[id], None, None)[:3]
        c['expect'] = ok({'account': None, 'sessionId': sid, 'record': a and last(a), 'recordedIn': a and described(seen, a), 'reason': reason})


on = lambda dir: {**HOME_, 'CLAUDE_CONFIG_DIR': dir}
proc('standard', 'one account: the record and the environment agree', {**DEF, **record(DFLT)}, E, env=HOME_)
proc('standard-no-env', 'where no environment can be read, the record is enough', {**DEF, **record(DFLT)}, E)
proc('standard-no-record', 'one that has just started has no record yet', DEF, E, None, env=HOME_)
proc('standard-neither', 'nothing is known', DEF, None)
proc('standard-other-session', 'a session id that does not fit is none', {**DEF, **record(DFLT, '../x')}, E, None, env=HOME_)
proc('standard-darwin', 'on macOS', {**plain('default', LG1, 'darwin'), **record(wd('.claude'))}, entry('default', LG1, 'darwin'), plat='darwin')
proc('standard-no-logins', 'without the login', {**DEF, **record(DFLT)}, entry('default'), env=HOME_, args={'logins': False})
proc('not-there', 'the process has ended and left its record', {**DEF, **record(DFLT)}, None, entry_=None)
proc('lookup-failed', 'it cannot be looked up', {**DEF, **record(DFLT)}, None, entry_={'pidDomain': 'host-1', 'lookupError': True})
proc('reused', 'the record is of an older process with this number', {**DEF, **record(DFLT, start='T0')}, None)
proc('reused-env', 'the environment still tells, without the old session', {**DEF, **record(DFLT, start='T0')}, E, None, env=HOME_)
proc('other-domain', 'a record from another machine or container', {**DEF, **record(DFLT, dom='host-2')}, None)
proc('record-invalid', 'a record that cannot be parsed', {**DEF, DFLT + '/sessions/7.json': F('{')}, None)
proc('pid-zero', 'no number of a process', {**DEF, **record(DFLT)}, None, pid=0)
proc('pid-negative', 'nor this', DEF, None, pid=-7)
proc('nothing-used', 'where Claude Code has not been used', {}, None)
# several accounts
proc('named', 'the account that its environment names', {**TWO_, **record(WORK)}, W2, env=on(WORK))
proc('named-no-record', 'before it has a record', TWO_, W2, None, env=on(WORK))
proc('named-no-env', 'by the record alone', {**TWO_, **record(WORK)}, W2)
proc('named-not-caller', 'the environment of the caller says nothing', {**TWO_, **record(WORK)}, W2, env=on(WORK), own={'CLAUDE_CONFIG_DIR': PERS})
proc('empty-variable', 'an empty variable is none', {**TWO_, **record(DFLT)}, E, env=on(''))
proc('disagree', 'the record is in another account than the environment names', {**TWO_, **record(WORK)}, None, env=on(PERS))
proc('two-records', 'two records: the environment decides', {**TWO_, **record(WORK), **record(PERS, SID2)}, W2, env=on(WORK))
proc('two-records-no-env', 'and without it nobody knows', {**TWO_, **record(WORK), **record(PERS, SID2)}, None)
proc('two-records-one-old', 'an old record does not count', {**TWO_, **record(WORK), **record(PERS, SID2, 'T0')}, W2)
proc('own-key', 'a key that only the process has replaces its login', TWO_, W2, None, env={**on(WORK), 'ANTHROPIC_API_KEY': 'k'})
SEC, KEY1 = 'CLAUDE_SECURESTORAGE_CONFIG_DIR', 'ANTHROPIC_API_KEY'
ELSE_ = {**TWO_, **record(WORK)}
proc('credentials-other', 'it has the credentials of another directory, as a child of Claude Code can have', ELSE_, W2, env={**on(WORK), SEC: PERS}, over=[SEC])
proc('credentials-own', 'and here its own', ELSE_, W2, env={**on(WORK), SEC: WORK + '/'}, over=[])
proc('credentials-empty', 'empty means ~/.claude', ELSE_, W2, env={**on(WORK), SEC: ''}, over=[SEC])
proc('credentials-empty-default', 'which is that of default', {**DEF, **record(DFLT)}, E, env={**HOME_, SEC: ''}, over=[])
proc('credentials-relative', 'a relative path is always another one', ELSE_, W2, env={**on(WORK), SEC: 'x'}, over=[SEC])
proc('credentials-order', 'in the order of overriddenBy', {**ELSE_, WORK + '/settings.json': F(jd({'apiKeyHelper': 'x'}))}, W2, env={**on(WORK), SEC: PERS, KEY1: 'k'}, over=[KEY1, SEC, 'apiKeyHelper'])
proc('credentials-settings', 'the settings go before the environment', {**ELSE_, WORK + '/settings.json': F(jd({'env': {SEC: WORK}}))}, W2, env={**on(WORK), SEC: PERS}, over=[])
proc('credentials-settings-other', 'here too', {**ELSE_, WORK + '/settings.json': F(jd({'env': {SEC: PERS}}))}, W2, env={**on(WORK), SEC: WORK}, over=[SEC])
proc('credentials-caller', 'that of the caller is not that of the process', ELSE_, W2, env=on(WORK), own={SEC: PERS}, over=[])
proc('credentials-no-logins', 'not looked at without logins', ELSE_, entry('work'), env={**on(WORK), SEC: PERS}, args={'logins': False})
AWAY = lambda dir, to: {dir + '/settings.json': F(jd({'env': {'CLAUDE_CONFIG_DIR': to}}))}
proc('redirected', 'the settings of the account send its sessions elsewhere', {**DEF, **AWAY(DFLT, '/srv/s')}, None, env=HOME_)
proc('redirected-record', 'also with a record', {**DEF, **record(DFLT), **AWAY(DFLT, '/srv/s')}, None, env=HOME_)
proc('redirected-no-env', 'and where no environment can be read', {**DEF, **record(DFLT), **AWAY(DFLT, '/srv/s')}, None)
proc('redirected-to-other', 'the record is in the account that they lead to', {**TWO_, **record(WORK), **AWAY(DFLT, WORK)}, None, env=HOME_)
proc('redirected-to-other-no-env', 'without the environment nothing shows that it was not started there', {**TWO_, **record(WORK), **AWAY(DFLT, WORK)}, W2)
proc('redirected-to-itself', 'settings that name the directory itself change nothing', {**TWO_, **record(WORK), **AWAY(WORK, WORK)}, W2, env=on(WORK))
proc('redirected-no-logins', 'also without logins', {**DEF, **record(DFLT), **AWAY(DFLT, '/srv/s')}, None, env=HOME_, args={'logins': False})
SHUT = F('{}', unreadable=True)
proc('settings-closed', 'the settings cannot be read, so nobody knows', {**DEF, **record(DFLT), DFLT + '/settings.json': SHUT}, None, env=HOME_)
proc('settings-closed-no-env', 'nor here', {**DEF, **record(DFLT), DFLT + '/settings.json': SHUT}, None)
proc('settings-invalid', 'settings that Claude Code does not use change nothing', {**DEF, **record(DFLT), DFLT + '/settings.json': F('{')}, E, env=HOME_)
proc('settings-closed-elsewhere', 'those of another account do not matter', {**TWO_, **record(WORK), PERS + '/settings.json': SHUT}, W2, env=on(WORK))
# without the environment the record is all there is
proc('no-env-link-now-directory', '~/.claude was a link to this account and is a directory again', {**TWO_, **record(WORK)}, W2)
proc('no-env-link-now-gone', 'or is not there', {**plain('work', LG2), **record(WORK)}, W2)
CUST = {**DEF, '/srv/cc/.claude.json': gconf(LG2)}
proc('custom', 'a directory without a name, that only the environment gives', {**CUST, **record('/srv/cc')}, entry(None, LG2, dir='/srv/cc'), env=on('/srv/cc'))
proc('relative', 'a relative path is seen from a directory that is not known', DEF, None, env=on('cc'))
proc('gone', 'the directory is not there', {**DEF, '/srv': D()}, None, env=on('/srv/cc'))
proc('closed', 'or cannot be looked into', {**DEF, WORK: D(unreadable=True)}, None, env=on(WORK))
proc('other-home', 'another home directory has another ~/.claude', {**DEF, **record(DFLT)}, None, env={'HOME': '/home/q'})
proc('no-home', 'without HOME the environment is not used', {**DEF, **record(DFLT)}, E, env={'X': '1'})
# ~/.claude is a link that can be switched
SW = {**SLOTTED, **home(ID2, 'personal', login=LG3)}
proc('switch-before', 'started as plain claude, and ~/.claude still leads to that account', {**SW, **record(hdir(ID1))}, WS, env=HOME_)
proc('switch-after', '~/.claude leads to another account now: the record is where it was, and the next message goes to the other', {**SW, **record(hdir(ID2))}, None, env=HOME_)
proc('switch-after-no-env', 'the same where no environment can be read', {**SW, **record(hdir(ID2))}, None)
proc('switch-before-no-env', 'and here they are the same', {**SW, **record(hdir(ID1))}, WS)
proc('switch-no-record', 'without a record nobody knows whether it was switched', SW, None, env=HOME_)
proc('switch-two-records', 'nor with one in each', {**SW, **record(hdir(ID1)), **record(hdir(ID2))}, None, env=HOME_)
proc('switch-own-path', 'one that was started on the directory itself does not follow', {**SW, **record(hdir(ID2))}, entry('personal', LG3, id=ID2), env=on(hdir(ID2)))
proc('switch-own-path-no-record', 'also without a record', SW, entry('personal', LG3, id=ID2), None, env=on(hdir(ID2)))
proc('switch-by-variable', 'CLAUDE_CONFIG_DIR can lead over ~/.claude too', SW, None, env=on(DFLT))


# ----- after the second audit
# directories for drives that are links themselves (A2)
for i, desc, want, dir, key, fs in (
        ('mnt', '/mnt can be a link, as on Fedora Silverblue', 'unreadable', '/mnt/usb', '/var/mnt/usb', {'/mnt': L('var/mnt'), '/var/mnt': D()}),
        ('mnt-target', 'the same directory by its own path', 'unreadable', '/var/mnt/usb', '/var/mnt/usb', {'/mnt': L('/var/mnt'), '/var/mnt': D()}),
        ('mnt-below', 'below a drive that is there it was deleted', 'gone', '/mnt/usb/cc', '/var/mnt/usb/cc', {'/mnt': L('/var/mnt'), '/var/mnt/usb': D()}),
        ('mnt-none', 'without the link that directory is like any other', 'gone', '/var/mnt/usb', '/var/mnt/usb', {'/mnt': D(), '/var/mnt': D()}),
        ('mnt-chain', 'over two links', 'unreadable', '/mnt/usb', '/srv/m/usb', {'/mnt': L('/var/mnt'), '/var/mnt': L('/srv/m'), '/srv/m': D()}),
        ('mnt-account', 'what an account leads to', 'unreadable', '/srv/cc', '/var/mnt/usb', {'/srv/cc': L('/mnt/usb'), '/mnt': L('/var/mnt'), '/var/mnt': D()}),
        ('media', '/media is a link to /run/media', 'unreadable', '/media/usb', '/run/media/usb', {'/media': L('run/media'), '/run/media': D()}),
        ('media-user', 'and holds a directory for each user', 'unreadable', '/media/p/DISK', '/run/media/p/DISK', {'/media': L('run/media'), '/run/media/p': D()}),
        ('media-other', 'here it leads elsewhere', 'unreadable', '/srv/m/p/DISK', '/srv/m/p/DISK', {'/media': L('/srv/m'), '/srv/m/p': D()}),
        ('run-media', '/run/media is the link', 'unreadable', '/run/media/p/DISK', '/srv/m/p/DISK', {'/run/media': L('/srv/m'), '/srv/m/p': D()}),
        ('run', 'or the directory above it', 'unreadable', '/var/run/media/p/DISK', '/var/run/media/p/DISK', {'/run': L('/var/run'), '/var/run/media/p': D()}),
        ('media-child', 'the directory of a user is a link', 'unreadable', '/srv/drives/DISK', '/srv/drives/DISK', {'/media/p': L('/srv/drives'), '/srv/drives': D()}),
        ('run-media-child', 'the same in /run/media', 'unreadable', '/run/media/p/DISK', '/srv/drives/DISK', {'/run/media/p': L('/srv/drives'), '/srv/drives': D()}),
        ('mnt-child', 'one in /mnt is a drive, and not a directory for them', 'gone', '/mnt/p/DISK', '/srv/drives/DISK', {'/mnt/p': L('/srv/drives'), '/srv/drives': D()})):
    state('drive-linked-' + i, desc, want, fs, dir, entry(None, dir=dir, key=key))
state('drive-linked-other-case', 'the target in another spelling where case does not matter', 'unreadable', {'/Volumes': L('/srv/v'), '/SRV/V': D()}, '/srv/v/DISK',
      entry(None, plat='darwin', dir='/srv/v/DISK', key='/SRV/V/DISK'), plat='darwin')
find('last-on-drive-linked', 'its drive was mounted in /mnt, which is a link', {**BOTH_, wl('.claude-usb'): L('/mnt/usb'), '/mnt': L('var/mnt'), '/var/mnt': D()}, last=wl('.claude-usb'), expect=STOP(wl('.claude-usb')))

# the status over every copy (B4)
RUN = {'7': LIVE}
run = lambda dir, dom='host-1', start='T1', n='7': {dir + '/sessions/' + n + '.json': F(jd({'pid': int(n), 'sessionId': SID, 'procStart': start, 'pidDomain': dom}))}
SEVEN = {'processes': RUN}
find('status-other', 'it runs in the account that has the older part, as after a switch', {**BOTH_, **run(DFLT)}, at(W2, NEW_), at(E, status='live'), status='live', **SEVEN)
find('status-other-last-on', 'also when lastOn decides', {**BOTH_, **run(WORK)}, at(E), at(W2, NEW_, status='live'), last=DFLT, status='live', **SEVEN)
find('status-other-front', 'and with the account in front', {**BOTH_, **run(WORK)}, at(E), at(W2, NEW_, status='live'), sid='default:' + SID, status='live', **SEVEN)
find('status-other-unknown', 'nobody knows whether it runs there', {**BOTH_, **run(DFLT, 'host-2')}, at(W2, NEW_), at(E, status='unknown'), status='unknown', **SEVEN)
find('status-other-dead', 'it ran there', {**BOTH_, **run(DFLT, start='T0')}, at(W2, NEW_), at(E, status='dead'), status='dead', **SEVEN)
find('status-live-first', 'live goes before unknown', {**BOTH_, **run(DFLT), **run(WORK, 'host-2')}, at(W2, NEW_, status='unknown'), at(E, status='live'), status='live', **SEVEN)
find('status-without-copy', 'a record in an account without a copy is not looked at', {**BOTH_, **run(PERS)}, at(W2, NEW_), at(E), status='none', **SEVEN)
for i, closed in (('unlistable', D(unlistable=True)), ('closed', D(unreadable=True)), ('loop', L(DFLT + '/sessions'))):
    find('status-' + i, 'the records of the account cannot be listed, so nobody knows, and the entry is that of locateSession', {**DEF, **tx(DFLT), DFLT + '/sessions': closed}, at(E), status='unknown')
find('status-unlistable-other', 'nor those of another one that has a copy', {**BOTH_, DFLT + '/sessions': D(unlistable=True)}, at(W2, NEW_), at(E), status='unknown')
find('status-unlistable-dead', 'unknown goes before dead', {**BOTH_, DFLT + '/sessions': D(unlistable=True), **run(WORK, start='T0')}, at(W2, NEW_, status='dead'), at(E), status='unknown', **SEVEN)
find('status-unlistable-live', 'and live before it', {**BOTH_, DFLT + '/sessions': D(unlistable=True), **run(WORK)}, at(W2, NEW_, status='live'), at(E), status='live', **SEVEN)
find('status-unlistable-elsewhere', 'an account without a copy does not matter', {**BOTH_, PERS + '/sessions': D(unlistable=True)}, at(W2, NEW_), at(E), status='none')
find('status-record-closed', 'a record that cannot be read can be that of this session', {**DEF, **tx(DFLT), DFLT + '/sessions/7.json': F('{}', unreadable=True)}, at(E), status='unknown')
find('status-record-invalid', 'one that is no JSON is none', {**DEF, **tx(DFLT), DFLT + '/sessions/7.json': F('{')}, at(E), status='none')
find('status-sessions-file', 'nor is there one where sessions is a file', {**DEF, **tx(DFLT), DFLT + '/sessions': F('')}, at(E), status='none')

# an account whose settings send its sessions elsewhere (A1, B4)
SET_ = lambda dir: dir + '/settings.json'
S_ = entry(None, LG3, dir='/srv/s')
AT_S = {'/srv/s/.claude.json': gconf(LG3), **tx('/srv/s')}
find('away-standard', 'one account whose sessions are in a directory that nobody looks in', {**DEF, **AWAY(DFLT, '/srv/s'), **AT_S}, expect=AWAY_AT(DFLT, '/srv/s'))
find('away-standard-old-copy', 'a copy from before is not the answer, since claude does not look there', {**DEF, **AWAY(DFLT, '/srv/s'), **tx(DFLT)}, expect=AWAY_AT(DFLT, '/srv/s'))
find('away-standard-last-on', 'the directory itself as lastOn', {**DEF, **AWAY(DFLT, '/srv/s'), **AT_S, **tx(DFLT, NEW_)}, at(S_), last='/srv/s')
find('away-standard-inside', 'or where this process runs on it', {**DEF, **AWAY(DFLT, '/srv/s'), **AT_S, **tx(DFLT, NEW_)}, at(S_), env={'CLAUDE_CONFIG_DIR': '/srv/s'})
find('away-standard-inside-none', 'then everything was looked at', {**DEF, **AWAY(DFLT, '/srv/s'), **AT_S}, sid=SID2, env={'CLAUDE_CONFIG_DIR': '/srv/s'})
find('away-newest', 'it is passed over with the newest copy, and named', {**BOTH_, **AWAY(WORK, '/srv/s')}, at(E), unread=[SET_(WORK)])
find('away-to-other', 'it leads to another account, which is looked in anyway', {**BOTH_, **AWAY(WORK, DFLT)}, at(E))
find('away-to-other-spelling', 'by whatever path', {**BOTH_, **AWAY(WORK, '/srv/d/'), '/srv/d': L(DFLT)}, at(E))
find('away-to-other-inode', 'also by device and inode', {**BOTH_, **AWAY(WORK, '/srv/d'), DFLT: D(inode=7), '/srv/d': D(inode=7)}, at(E))
find('away-to-other-none', 'then nothing is left to look at', {**TWO_, **AWAY(WORK, DFLT)})
find('away-chain', 'that account sends its sessions on, and is not looked in either', {**TWO_, **AWAY(WORK, DFLT), **AWAY(DFLT, PERS), **tx(DFLT, NEW_), **tx(PERS)}, at(P3), unread=[SET_(WORK)])
find('away-to-closed', 'it leads to one that cannot be read', {**DEF, **plain('work', LG2), **AWAY(WORK, PERS), PERS: D(unreadable=True), **tx(DFLT)}, at(E), unread=[SET_(WORK), PERS])
find('away-to-itself', 'it leads to itself, so nowhere else', {**BOTH_, **AWAY(WORK, WORK + '/')}, at(W2, NEW_), at(E))
for i, desc, to in (('relative', 'a relative path is another directory in each working directory', 'cc'), ('blank', 'so is a blank', ' '), ('number', 'and what is no text', 5), ('null', 'null is the text null', None)):
    find('away-' + i, desc, {**BOTH_, **AWAY(WORK, to)}, at(E), unread=[SET_(WORK)])
find('away-empty', 'an empty value is none', {**BOTH_, **AWAY(WORK, '')}, at(W2, NEW_), at(E))
find('away-invalid', 'nor do settings count that Claude Code does not use', {**BOTH_, SET_(WORK): F('{')}, at(W2, NEW_), at(E))
find('away-settings-closed', 'and Claude Code cannot read these either', {**BOTH_, SET_(WORK): F('{}', unreadable=True)}, at(W2, NEW_), at(E))
find('away-folder-closed', 'what cannot be read in it is not named, since nothing in it counts', {**BOTH_, **AWAY(WORK, '/srv/s'), WORK + '/projects/-q': D(unreadable=True)}, at(E), unread=[SET_(WORK)])
find('away-no-logins', 'also without logins', {**DEF, **plain('work', LG2), **tx(WORK, NEW_), **tx(DFLT), **AWAY(WORK, '/srv/s')}, at(entry('default')), unread=[SET_(WORK)], args={'logins': False})
find('away-last-on', 'as lastOn it stops', {**BOTH_, **AWAY(WORK, '/srv/s')}, last=WORK, expect=AWAY_AT(WORK, '/srv/s'))
find('away-last-on-to-other', 'also when the other directory is looked in', {**BOTH_, **AWAY(WORK, DFLT)}, last=WORK, expect=AWAY_AT(WORK, DFLT))
find('away-last-on-without', 'also when it has no copy', {**TWO_, **tx(DFLT), **AWAY(WORK, '/srv/s')}, last=WORK, expect=AWAY_AT(WORK, '/srv/s'))
find('away-last-on-custom', 'also one that is not listed', {**BOTH_, **AT_S, **AWAY('/srv/s', '/srv/t')}, last='/srv/s', expect=AWAY_AT('/srv/s', '/srv/t'))
find('away-last-on-switched', 'a stored ~/.claude that is a link says nothing, so it does not stop', {**TWO_HOMES, **AWAY(hdir(ID1), '/srv/s')}, at(H2_, NEW_), last=DFLT, unread=[SET_(hdir(ID1))])
find('away-front', 'and in front too', {**BOTH_, **AWAY(WORK, '/srv/s')}, sid='work:' + SID, expect=AWAY_AT(WORK, '/srv/s'))
find('away-front-to-other', 'wherever it leads', {**BOTH_, **AWAY(WORK, DFLT)}, sid='work:' + SID, expect=AWAY_AT(WORK, DFLT))
find('away-front-other', 'with another account in front it is only named', {**BOTH_, **AWAY(WORK, '/srv/s')}, at(E), sid='default:' + SID, unread=[SET_(WORK)])
find('away-front-login', 'of two accounts with a login the other one', {**SAME_LOGIN, **tx(WORK), **tx(wl('.claude-job')), **AWAY(WORK, '/srv/s')}, at(entry('job', LG2)), sid=F2 + ':' + SID, unread=[SET_(WORK)])
find('away-front-login-none', 'when that one does not have it', {**SAME_LOGIN, **tx(WORK), **AWAY(WORK, '/srv/s')}, sid=F2 + ':' + SID, expect=AWAY_AT(WORK, '/srv/s'))
find('away-front-login-closed', 'also when something in the other one cannot be read', {**SAME_LOGIN, **tx(WORK), **AWAY(WORK, '/srv/s'), wl('.claude-job') + '/projects': D(unlistable=True)}, sid=F2 + ':' + SID, expect=AWAY_AT(WORK, '/srv/s'))

# links in place of projects and of project folders (B4)
NOTDIR = {'/data/file': F('')}
find('projects-link-file', 'projects is a link to a file, so nothing is there', {**TWO_, PERS + '/projects': L('/data/file'), **NOTDIR, **tx(WORK)}, at(W2))
find('projects-link-file-none', 'and nothing is left to look at', {**TWO_, PERS + '/projects': L('/data/file'), **NOTDIR})
find('projects-link-fifo', 'the same for anything else that is no directory', {**TWO_, PERS + '/projects': L('/data/f'), '/data/f': X(), **tx(WORK)}, at(W2))
find('projects-link-deleted', 'or to what was deleted', {**TWO_, PERS + '/projects': L('/data/q'), '/data': D(), **tx(WORK)}, at(W2))
find('projects-link-through-file', 'a link through a file leads nowhere, and nobody saw that nothing is there', {**TWO_, PERS + '/projects': L('/data/file/sub'), **NOTDIR, **tx(WORK)}, at(W2), unread=[PERS + '/projects'])
find('folder-link-file', 'a link to a file in place of a folder', {**TWO_, PERS + '/projects/-q': L('/data/file'), **NOTDIR, **tx(WORK)}, at(W2))
find('folder-link-through-file', 'and one through a file', {**TWO_, PERS + '/projects/-q': L('/data/file/sub'), **NOTDIR, **tx(WORK)}, at(W2), unread=[PERS + '/projects/-q'])
find('folder-link-through-file-none', 'the session can be there', {**TWO_, PERS + '/projects/-q': L('/data/file/sub'), **NOTDIR}, expect=err('IO_ERROR', PERS + '/projects/-q'))
find('folder-link-through-file-last-on', 'so lastOn stops', {**BOTH_, PERS + '/projects/-q': L('/data/file/sub'), **NOTDIR}, last=PERS, expect=STOP(PERS + '/projects/-q'))
find('folder-link-loop', 'as with a loop', {**TWO_, PERS + '/projects/-q': L(PERS + '/projects/-q'), **tx(WORK)}, at(W2), unread=[PERS + '/projects/-q'])

# lines about an organization that are no JSON (B8)
NEXT = SAYS({'type': 'user', 'cwd': wl()})
for i, desc, text in (('half-continued', 'half a line, which a later process went on with', HALF_ + NEXT),
                      ('half-credential', 'the same of the other kind', '{"type": "credential_org", "organizationUuid": "' + NEXT),
                      ('half-in-half', 'the later line is the one about an organization', '{"type": "us' + SAYS({'type': 'credential_org', 'organizationUuid': ORG1})),
                      ('half-ended', 'or it only got a newline', HALF_ + '\n' + NEXT)):
    orgs(i, desc, mine_(ORG2) + text, 'unknown', TWO__, TWO__)
orgs('half-differs', 'one that differs still does', mine_(ORG1) + HALF_ + NEXT, True, ONE, TWO__)
orgs('half-only', 'it is the only one', HALF_ + NEXT, 'unknown', None, TWO__)
orgs('half-other', 'a broken line without either word says nothing', mine_(ORG2) + '{"type": "us' + NEXT, False, TWO__, TWO__)
orgs('half-in-text', 'nor does a whole line that only mentions them', mine_(ORG2) + SAYS({'type': 'user', 'message': '{"type": "session-owner" credential_org'}), False, TWO__, TWO__)
orgs('half-no-object', 'also when it is no object', mine_(ORG2) + '"session-owner"\n["credential_org"]\n', False, TWO__, TWO__)
orgs('late', 'what was said before the first line about an organization does not count', NEXT + mine_(ORG2), False, TWO__, TWO__)
mk('b8-plan-crosses-half', 'planMove says the same, and the owner is still the last whole one', 'B8', op('plan_move', ref='default:' + SID, to='work'),
   ok({'sourceStatus': 'none', 'targetStatus': 'none', 'targetHolds': 'none', 'loginsDiffer': False, 'crossesOrg': 'unknown', 'reason': 'session_unknown', 'from': [side(ORG2)], 'to': side(ORG2), 'resume': {'cwd': wl(), 'args': ['--resume', SID]}}),
   fs={DFLT: D(), wl('.claude.json'): who(A1, ORG1), WORK + '/.claude.json': who(A2, ORG2),
       **tx(DFLT, text=SAYS({'type': 'session-owner', 'accountUuid': A2, 'organizationUuid': ORG2, 'cwd': wl()}) + HALF_ + NEXT)})
