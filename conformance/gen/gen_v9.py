"""Labels, where the transcripts are, what replaces a login, the account of a file and all sessions (spec v0.5)."""
from gen_lib import *
from gen_v4 import *
from gen_v5 import *
from gen_v6 import *
from gen_v2 import ho, h36
from gen_v3 import fp, move_case, tfile, trn, cfgdir, gcfg, jl
from gen_b import A, B, BASE, SID, cpok

EARLIER = set(CASES)


# ----- a second reading of the paths of a case (FORMAT.md 3.4), to work out the new fields of every result
class Gone(Exception):
    pass


class View:
    def __init__(self, c):
        self.c, self.w = c, W(c['platform'])
        self.nodes = {}
        for p, e in c['fs'].items():
            parts = self.parts(p)
            for i in range(1, len(parts)):
                self.nodes.setdefault(self.spelling(parts[:i]), (parts[:i], {'type': 'dir'}))
            self.nodes[self.spelling(parts)] = (parts, e)

    def parts(self, p):
        """The components with the root first, normalised lexically."""
        if self.w.win:
            p = p.replace('/', '\\')
            root, rest = p[:3], p[3:].split('\\')
        else:
            root, rest = '/', p.split('/')
        out = [root]
        for x in rest:
            if x == '..':
                out = out[:-1] or [root]
                out = out if out[0] == root else [root]
            elif x not in ('', '.'):
                out.append(x)
        return out

    def text(self, parts):
        return parts[0] + self.w.sep.join(parts[1:])

    def spelling(self, parts):
        p = self.text(parts)
        return re.sub('[A-Z]', lambda m: m.group().lower(), p) if self.c['caseInsensitive'] else p

    def real(self, p):
        """realpath, as (components, entry). Raises Gone with True when nothing is there, else with False."""
        todo, done, hops = self.parts(p), [], 0
        while todo:
            here, node = done + todo[:1], None
            if done:
                node = self.nodes.get(self.spelling(done), (0, {'type': 'dir'}))[1]
                if node.get('unreadable') or node.get('unsearchable'):
                    raise Gone(False)
                if self.spelling(here) not in self.nodes:
                    raise Gone(True)
            here, e = self.nodes.get(self.spelling(here), (here, {'type': 'dir'}))
            if e.get('denied') or 'target' in e and e.get('unreadable'):
                raise Gone(False)
            if 'target' in e:
                hops += 1
                if hops > 40:
                    raise Gone(False)
                t = e['target']
                todo = (self.parts(t) if (t[1:2] == ':' if self.w.win else t[:1] == '/') else self.parts(self.text(done + [t]))) + todo[1:]
                done = []
                continue
            if e['type'] != 'dir' and len(todo) > 1:
                raise Gone(True)
            done, todo = here, todo[1:]
        return done, self.nodes.get(self.spelling(done), (0, {'type': 'dir'}))[1]

    def key(self, p, hops=None):
        hops = [0] if hops is None else hops
        parts = self.parts(p)
        try:
            return self.text(self.real(p)[0])
        except Gone as g:
            missing = g.args[0]
        if len(parts) == 1:
            return self.text(parts)
        up = self.key(self.text(parts[:-1]), hops)
        q = self.text(self.parts(up) + parts[-1:])
        e = self.nodes.get(self.spelling(self.parts(q)), (0, {}))[1]
        if missing and 'target' in e and hops[0] < 40:
            hops[0] += 1
            t = e['target']
            return self.key(t if (t[1:2] == ':' if self.w.win else t[:1] == '/') else self.text(self.parts(up) + [t]), hops)
        return q

    def label(self, name, dir):
        if name:
            return name
        d, h = self.parts(dir), self.parts(self.c['home'])
        if self.spelling(d[:len(h)]) == self.spelling(h):
            return self.w.sep.join(['~'] + d[len(h):])
        return self.text(d)

    def overridden(self, dir):
        env, s = self.c['env'], {}
        try:
            e = self.real(self.w.j(dir, 'settings.json'))[1]
            if e['type'] == 'file' and not e.get('unreadable'):
                s = json.loads(e['content'])
        except (Gone, ValueError):
            pass
        s = s if isinstance(s, dict) else {}
        own = {k: v for k, v in s['env'].items() if isinstance(v, str)} if isinstance(s.get('env'), dict) else {}
        out = []
        for k in ('CLAUDE_CODE_OAUTH_TOKEN', 'ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'CLAUDE_CODE_USE_BEDROCK', 'CLAUDE_CODE_USE_VERTEX', 'CLAUDE_CODE_USE_FOUNDRY',
                  'CLAUDE_CODE_USE_ANTHROPIC_AWS', 'CLAUDE_CODE_USE_MANTLE', 'CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD', 'ANTHROPIC_PROFILE'):
            if any(v.strip().lower() in ('1', 'true', 'yes', 'on') if '_USE_' in k else v for v in (env.get(k, ''), own.get(k, ''))):
                out.append(k)
        if env.get('CLAUDE_CODE_CUSTOM_OAUTH_URL'):
            out.append('CLAUDE_CODE_CUSTOM_OAUTH_URL')
        return out + ['apiKeyHelper'] * (isinstance(s.get('apiKeyHelper'), str) and s['apiKeyHelper'] != '')

    def slug(self, cwd):
        k = self.key(cwd)
        s = ''.join(('-' if not re.match('[A-Za-z0-9]', ch) else ch) * (2 if ord(ch) > 0xffff else 1) for ch in k)
        return s if len(s) <= 200 else s[:200] + '-' + h36(k)


def described(c, a, label=None):
    v = View(c)
    return {**a, 'label': label or v.label(a['name'], a['configDir']), 'projectsDir': v.key(v.w.j(a['configDir'], 'projects')),
            'overriddenBy': None if c['op']['args'].get('logins') is False else v.overridden(a['configDir'])}


def with_new_fields(c):
    n, x, v = c['op']['name'], c['expect'].get('result'), View(c)
    if x is None:
        return
    if n == 'detect':
        accounts = [described(c, a) for a in x['accounts']]
        closed = [{**a, 'label': v.label(a['name'], a['configDir'])} for a in x['unavailable']]

        def entry_label(a):
            same = [e for e in accounts if e['key'] == a['key']] or [e for e in closed if e['key'] == a['key'] and e['name'] == a['name']]
            return same[0]['label'] if same else None
        c['expect'] = ok({**x, 'accounts': accounts, 'unavailable': closed, **{k: x[k] and described(c, x[k], entry_label(x[k])) for k in ('current', 'default')}})
    elif n == 'select_accounts':
        c['expect'] = ok({'accounts': [described(c, a) for a in x['accounts']]})
    elif n == 'account_at' and 'label' not in x:
        c['expect'] = ok(described(c, x))
    elif n == 'sessions_for_all':
        slug = v.slug(c['op']['args']['cwd'])
        c['expect'] = ok({'sessions': [{**s, 'slug': slug, 'transcriptPath': v.w.j(s['configDir'], 'projects', slug, s['id'] + '.jsonl')} for s in x['sessions']]})


# ----- label (A2)
CA, CB = '/a/client', '/b/client'
mine = lambda d, login=None: {wl('.claude.json') if d == wl() else d + '/.claude.json': gconf(login)}
detect('label-same-last-part', 'two directories with the same last part of their paths have different labels, also from an account of that name',
       {**DEF, **plain('client', LG2), **mine(CA, LG3)}, [E, entry('client', LG2), entry(None, LG3, dir=CA)], entry(None, LG3, dir=CA), env={'CLAUDE_CONFIG_DIR': CA})
detect('label-home-itself', 'the home directory itself is ~', {wl('.claude.json'): gconf(LG1)},
       [entry('default', LG1), entry(None, LG1, dir=wl())], entry(None, LG1, dir=wl()), env={'CLAUDE_CONFIG_DIR': wl()})
detect('label-not-the-home', 'a directory whose name begins like that of the home directory is not below it', {**DEF, **mine('/home/peter', LG2)},
       [E, entry(None, LG2, dir='/home/peter')], entry(None, LG2, dir='/home/peter'), env={'CLAUDE_CONFIG_DIR': '/home/peter'})
detect('label-other-spelling', 'this account has the label of its entry, not of the value', {**DEF, **mine(wl('.claude-clientA'), LG2), '/srv/l': L(wl('.claude-clientA'))},
       [E, entry(None, LG2, dir=wl('.claude-clientA'))], entry(None, LG2, dir='/srv/l', key=wl('.claude-clientA')), env={'CLAUDE_CONFIG_DIR': '/srv/l'})
detect('label-unavailable', 'an entry that cannot be looked into has one', {**DEF, wl('.claude-clientA'): D(unreadable=True), wl('.claude-work'): L('/mnt/work')}, [E],
       unavailable=[gone('work', 'dangling', key='/mnt/work'), gone(None, 'unreadable', dir=wl('.claude-clientA'))])
detect('label-current-unavailable', 'and this account that of its entry there', {**DEF, wl('.claude-clientA'): D(unreadable=True), '/srv/l': L(wl('.claude-clientA'))}, [E],
       entry(None, dir='/srv/l', key=wl('.claude-clientA')), unavailable=[gone(None, 'unreadable', dir=wl('.claude-clientA'))], env={'CLAUDE_CONFIG_DIR': '/srv/l'})
detect('label-win32', 'with the separator of Windows', {ww('.claude.json'): gconf(LG1), ww('.claude'): D(), ww('.claude-clientA'): D(), ww('.claude-clientA', '.claude.json'): gconf(LG2)},
       [entry('default', LG1, 'win32'), entry(None, LG2, 'win32', dir=ww('.claude-clientA'))], plat='win32')
account_at('label-other-case', 'the home directory in another spelling, where case does not matter', 'c:\\USERS\\p\\cc', entry(None, plat='win32', dir='c:\\USERS\\p\\cc', key='C:\\Users\\p\\cc'), {ww('.claude.json'): F('{}')}, plat='win32')
account_at('label-not-normalised', 'the label is normalised and the directory is not', wl('x') + '//../cc/', entry(None, dir=wl('x') + '//../cc/', globalConfig=wl('cc', '.claude.json'), key=wl('cc')), DEF)
account_at('label-link', 'no link is followed', wl('l'), entry(None, LG2, dir=wl('l'), key='/srv/cc'), {**DEF, wl('l'): L('/srv/cc'), **mine('/srv/cc', LG2)})
account_at('label-case-matters', 'where case matters another spelling of the home directory is another directory', '/home/P/cc', entry(None, dir='/home/P/cc'), DEF)

# ----- projectsDir (A2)
SHARED = {**plain('p1', LG1), **plain('p2', LG2), wl('.claude-p1', 'projects'): L('/shared/projects'), wl('.claude-p2', 'projects'): L('/shared/projects'), '/shared/projects': D()}
P1, P2 = entry('p1', LG1), entry('p2', LG2)
detect('projects-dir-shared', 'two accounts can have the same one', SHARED, [P1, P2], None)
detect('projects-dir-default-link', 'below what ~/.claude leads to', {**LINKED, wl('.claude-work', 'projects'): D()}, [LW], {**LW, 'configDir': wl('.claude')})
detect('projects-dir-dangling', 'a link that leads nowhere is followed as far as it goes', {**plain('work', LG1), wl('.claude-work', 'projects'): L('/mnt/gone/projects')}, [entry('work', LG1)], None)
detect('projects-dir-other-case', 'spelled as stored', {wd('.claude.json'): gconf(LG1), wd('.claude', 'Projects'): D()}, [entry('default', LG1, 'darwin')], plat='darwin')

# ----- overriddenBy (A2)
KEY = {'ANTHROPIC_API_KEY': 'sk-1'}
HELPER = {wl('.claude-work', 'settings.json'): F(jd({'apiKeyHelper': 'get-key', 'env': {'ANTHROPIC_AUTH_TOKEN': 'x', 'CLAUDE_CODE_USE_VERTEX': '0'}}))}
detect('overridden-environment', 'an API key in the environment replaces every login', DOCS, [E, entry('work', LG2)], env=KEY)
detect('overridden-settings', 'one in the settings only that of the account', {**DOCS, **HELPER}, [E, entry('work', LG2)], env={'CLAUDE_CODE_USE_BEDROCK': 'yes'})
detect('overridden-custom-oauth', 'another place to sign in', {wl('.claude-custom-oauth.json'): gconf(LG1), wl('.claude'): D()}, [entry('default', LG1, globalConfig=wl('.claude-custom-oauth.json'))],
       env={'CLAUDE_CODE_CUSTOM_OAUTH_URL': 'https://x'})
detect('overridden-secure-storage', 'the variable for another place of the login goes with launchEnv', DOCS, [E, entry('work', LG2)], env={'CLAUDE_SECURESTORAGE_CONFIG_DIR': '/srv/s'})
detect('overridden-no-logins', 'without logins it is not known', {**DOCS, **HELPER}, [entry('default'), entry('work')], args={'logins': False}, env=KEY)
mk('b1-select-accounts-overridden', 'what replaces a login is known here too', 'B1 selectAccounts', op('select_accounts'), ok({'accounts': [E, entry('work', LG2)]}), fs={**DOCS, **HELPER}, env=KEY)
mk('b1-select-accounts-overridden-no-logins', 'but not without logins', 'B1 selectAccounts', op('select_accounts', logins=False), ok({'accounts': [entry('default'), entry('work')]}), fs={**DOCS, **HELPER}, env=KEY)
account_at('overridden-listed', 'the settings of a listed account', wl('.claude-work'), entry('work', LG2), {**DOCS, **HELPER})
account_at('overridden-custom', 'and of one that is not listed', '/srv/cc', entry(None, dir='/srv/cc'), {**DEF, '/srv/cc/settings.json': F(jd({'apiKeyHelper': 'get-key'}))})
account_at('overridden-default', 'and of default', wl('.claude'), E, {**DEF, wl('.claude', 'settings.json'): F(jd({'env': {'ANTHROPIC_API_KEY': 'x'}}))})
account_at('overridden-no-logins', 'not known without logins', wl('.claude-work'), entry('work'), {**DOCS, **HELPER}, {'logins': False}, env=KEY)


# ----- accountOfFile (A2)
def of(id, desc, path, x, fs, args=None, both=True, **kw):
    """The same with an earlier result of detect."""
    for more, a, d in (('', {}, desc), ('-detected', {'detected': True}, desc + ', with an earlier result of detect'))[:2 if both else 1]:
        mk('a2-account-of-file-' + id + more, d, 'A2 accountOfFile', op('account_of_file', path=path, **a, **(args or {})), x if x and 'error' in x else ok({'account': x}), fs=fs, **kw)


ON_P2, ON_HOME = {'CLAUDE_CONFIG_DIR': wl('.claude-p2')}, {'CLAUDE_CONFIG_DIR': wl()}
HOME_CONF = {wl('.claude.json'): gconf(LG1)}
FILES = {**SHARED, **HOME_CONF, wl('.claude'): L(wl('.claude-work')), **plain('work', LG3), wl('.claude-clientA', '.claude.json'): gconf(LG2), wl('.claude-old'): D(), '/srv/p1': L(wl('.claude-p1')),
         '/shared/projects/-p/s.jsonl': F(''), wl('else', 'projects', '-p', 'e.jsonl'): F('')}
WORK_OWN = entry('work', LG3, aliases=ALIASES)
AT_HOME = entry(None, LG1, dir=wl())
OLD = entry('old')
S1 = '/projects/-p/a.jsonl'
WHERE = (('', 'nothing set', {}), ('-on-p2', 'this runs on p2', ON_P2), ('-on-home', 'this runs on the home directory', ON_HOME))
for tail, when, e in WHERE:
    each = lambda id, desc, path, x: of(id + tail, desc + ': ' + when, path, x, FILES, env=e)
    each('through-default', 'a transcript below ~/.claude belongs to the account that is there now', wl('.claude') + S1, WORK_OWN)
    each('folder', 'a folder of an account', wl('.claude-work', 'projects', '-p'), WORK_OWN)
    each('other-file', 'any file of an account', wl('.claude-clientA', 'history.jsonl'), entry(None, LG2, dir=wl('.claude-clientA')))
    each('linked-projects', 'a shared transcript by the path of one account', wl('.claude-p1', 'projects', '-p', 's.jsonl'), P1)
    each('shared', 'by its real path', '/shared/projects/-p/s.jsonl', P2 if e is ON_P2 else P1)
    each('not-listed', 'the form of the path says where the directory is', wl('else', 'projects', '-p', 'e.jsonl'), entry(None, dir=wl('else')))
    each('subagent', 'also of a subagent', wl('else', 'projects', '-p', 'e', 'subagents', 'agent-1.jsonl'), entry(None, dir=wl('else')))
    each('subagent-deeper', 'at any depth', wl('else', 'projects', '-p', 'e', 'subagents', 'w', 'agent-1.jsonl'), entry(None, dir=wl('else')))
    each('last-projects', 'the last projects that fits, not the first', wl('else', 'projects', '-p', 'e', 'subagents', 'projects', '-q', 'f.jsonl'), entry(None, dir=wl('else', 'projects', '-p', 'e', 'subagents')))
    each('gone', 'a file that is gone, of an account that is not listed', wl('.claude-old', 'projects', '-p', 'gone.jsonl'), OLD)
    each('nested', 'the last projects in the path', wl('projects', '-foo', '.claude-old', 'projects', '-p', 'gone.jsonl'), entry(None, dir=wl('projects', '-foo', '.claude-old')))
    each('folder-not-listed', 'any folder can have such a path', wl('else', 'projects', '-p'), AT_HOME if e is ON_HOME else None)
    each('other', 'a file of no account', wl('notes.jsonl'), AT_HOME if e is ON_HOME else None)
    each('link-to-account', 'a path through a link to an account', '/srv/p1/history.jsonl', P1)
of('link-to-file', 'a file outside that is a link to one of an account', '/srv/link', WORK_OWN, {**FILES, '/srv/link': L(wl('.claude-work', 'history.jsonl')), wl('.claude-work', 'history.jsonl'): F('')})
of('link-to-not-listed', 'the form of the path as written counts, not of where it leads', '/srv/link', None, {**FILES, '/srv/link': L(wl('else', 'projects', '-p', 'e.jsonl'))})
of('link-to-form-in-account', 'a path to a directory of its own inside an account', '/srv/x' + S1, entry(None, dir='/srv/x', key=wl('.claude-work', 'x')), {**FILES, '/srv/x': L(wl('.claude-work', 'x')), wl('.claude-work', 'x') + S1: F('')})
of('shared-nested', 'of two shared directories the deeper one', '/shared/projects/-q/projects/-p/a.txt', P2,
   {**plain('p1', LG1), **plain('p2', LG2), wl('.claude-p1', 'projects'): L('/shared/projects'), wl('.claude-p2', 'projects'): L('/shared/projects/-q/projects'), '/shared/projects/-q/projects/-p': D()})
of('shared-own-below', 'a directory of its own below shared projects', '/shared/projects/-q/cc' + S1, entry(None, dir='/shared/projects/-q/cc'), FILES)
of('shared-any-file', 'any file in shared projects', '/shared/projects/-p/memory/notes.md', P1, FILES)
of('unavailable', 'an account whose drive is missing', wl('.claude-far') + S1, entry('far', key='/mnt/far', launchEnv=go_dir(wl('.claude-far'))), {**DEF, wl('.claude-far'): L('/mnt/far')})
of('unavailable-target', 'by the path on the drive too', '/mnt/far/history.jsonl', entry('far', key='/mnt/far', launchEnv=go_dir(wl('.claude-far'))), {**DEF, wl('.claude-far'): L('/mnt/far')})
of('not-normalised', 'any spelling of the path', wl('x') + '/..//.claude-work/./history.jsonl', WORK_OWN, FILES)
of('directory-itself', 'the directory of an account', wl('.claude-work'), WORK_OWN, FILES)
of('nothing-used', 'where Claude Code has not been used', '/srv/cc' + S1, entry(None, dir='/srv/cc'), {'/srv/cc' + S1: F('')}, both=False)
of('no-logins', 'without the login', wl('.claude-work') + S1, entry('work'), {**DOCS, **HELPER}, {'logins': False}, env=KEY)
of('overridden', 'with what replaces it', wl('.claude-work') + S1, entry('work', LG2), {**DOCS, **HELPER})
of('relative', 'a relative path', 'projects/-p/a.jsonl', err('INVALID_ENTRY', None), DEF)
for id, path in (('slug', '/srv/cc/projects/p/a.jsonl'), ('id', '/srv/cc/projects/-p/a.b.jsonl'), ('suffix', '/srv/cc/projects/-p/a.json'), ('deeper', '/srv/cc/projects/-p/a/b.jsonl'),
                 ('subagents', '/srv/cc/projects/-p/a/Subagents/b.jsonl'), ('subagents-itself', '/srv/cc/projects/-p/a/subagents.jsonl'), ('projects', '/srv/cc/Projects/-p/a.jsonl')):
    of('no-form-' + id, 'not the form of a transcript', path, None, DEF, both=False)
WC = 'D:\\cc'
of('win32', 'split at both separators, with a folder name of Windows', 'D:/cc\\projects/C--src-r\\a.jsonl', entry(None, plat='win32', dir=WC), {ww('.claude.json'): F('{}'), ww('.claude'): D()}, plat='win32')
of('win32-other-case', 'the directory of an account in another spelling', 'c:\\users\\P\\.CLAUDE-work\\history.jsonl', entry('work', LG2, 'win32'), {ww('.claude-work'): D(), ww('.claude-work', '.claude.json'): gconf(LG2)}, plat='win32')
of('win32-junction', 'projects shared by a junction', 'D:\\p\\C--x\\a.txt', entry('work', LG2, 'win32'), {ww('.claude-work', '.claude.json'): gconf(LG2), ww('.claude-work', 'projects'): J('D:\\p'), 'D:\\p': D()}, plat='win32')


# ----- links to projects and cwd (B4)
T1, T2, T3 = '2026-10-01T10:00:00.000Z', '2026-10-02T10:00:00.000Z', '2026-10-03T10:00:00.000Z'
f = lambda t: F('x\n', mtime=t)
WHERE_CWD = {'/real/proj': D(), '/l': L('/real/proj'), '/up': L('/real')}
PROJ = wl('.claude-work', 'projects', '-real-proj', 's1.jsonl')
IS = {'account': 'work', 'home': None, 'configDir': wl('.claude-work'), 'id': 's1', 'mtime': T1}


def cwds(id, desc, cwd, fs, slug=None, **kw):
    """In one account and in all."""
    found = slug is None or slug
    mk('b4-sessions-for-cwd-' + id, desc, 'B4', op('sessions_for', name='work', cwd=cwd), ok({'sessions': [{'id': 's1', 'mtime': T1}] if found else []}), fs=fs, **kw)
    mk('b4-sessions-for-all-cwd-' + id, desc + ', in every account', 'B4', op('sessions_for_all', cwd=cwd), ok({'sessions': [{**IS, 'configDir': W(kw.get('plat', 'linux'))('.claude-work')}] if found else []}), fs=fs, **kw)


CW_FS = {**plain('work', LG1), **WHERE_CWD, PROJ: f(T1)}
cwds('link', 'the folder is named after the real path', '/l', CW_FS)
cwds('below-link', 'also below a link', '/up/proj', CW_FS)
cwds('gone-below-link', 'also when the directory is gone', '/up/gone', {**plain('work', LG1), '/up': L('/real'), '/real': D(), wl('.claude-work', 'projects', '-real-gone', 's1.jsonl'): f(T1)})
cwds('trailing-separator', 'in any spelling', '/real/x/..//proj/', CW_FS)
cwds('moved', 'sessions from before a move are under the old name', '/old', {**CW_FS, '/old': L('/moved'), '/moved': D(), wl('.claude-work', 'projects', '-old', 's0.jsonl'): f(T1)}, slug=False)
cwds('stored-spelling', 'a name as it is stored', '/users/P/PROJ', {**plain('work', LG1, 'darwin'), wd('Proj'): D(), wd('.claude-work', 'projects', '-Users-p-Proj', 's1.jsonl'): f(T1)}, plat='darwin')
cwds('win32-junction', 'a junction is followed', 'C:\\l', {ww('.claude-work', '.claude.json'): F('{}'), 'C:\\l': J('D:\\src'), 'D:\\src': D(), ww('.claude-work', 'projects', 'D--src', 's1.jsonl'): f(T1)}, plat='win32')
for id, cwd in (('relative', 'proj'), ('empty', '')):
    x = err('INVALID_ENTRY', cwd or None)
    mk('b4-sessions-for-cwd-' + id, 'no absolute path: an error before that of the account', 'B4', op('sessions_for', name='nope', cwd=cwd), x, fs=CW_FS)
    mk('b4-sessions-for-all-cwd-' + id, 'no absolute path', 'B4', op('sessions_for_all', cwd=cwd), x, fs={wl(): D(unlistable=True)})
mk('b4-sessions-for-cwd-win32-relative', 'a path without a drive is not absolute', 'B4', op('sessions_for', name='work', cwd='\\src'), err('INVALID_ENTRY', '\\src'), fs={ww('.claude-work'): D()}, plat='win32')


# ----- allSessions (B4)
def se(account, slug, id, mtime, dir=None, home=None, plat='linux'):
    w = W(plat)
    dir = dir or w('.claude' if account == 'default' else '.claude-' + account)
    return {'account': account, 'home': home, 'configDir': dir, 'slug': slug, 'id': id, 'transcriptPath': w.j(dir, 'projects', slug, id + '.jsonl'), 'mtime': mtime}


def every(id, desc, fs, sessions, unread=(), **kw):
    mk('b4-all-sessions-' + id, desc, 'B4', op('all_sessions'), ok({'sessions': sessions, 'unread': list(unread)}), fs=fs, **kw)


def t(account, slug, id, mtime=T1, plat='linux'):
    w = W(plat)
    return {w('.claude' if account == 'default' else '.claude-' + account, 'projects', slug, id + '.jsonl'): f(mtime)}


AB = {**plain('a', LG1), **plain('b', LG2)}
CLIENT_A = wl('.claude-clientA')
every('all', 'every project of every account, newest first',
      {**AB, **DEF, **t('a', '-x', 's1', T1), **t('a', '-y', 's2', T3), **t('b', '-x', 's3', T2), **t('default', '-z', 's4', T2), **home(ID1, login=LG3), hdir(ID1) + '/projects/-x/s5.jsonl': f(T1),
       CLIENT_A + '/.claude.json': gconf(LG3), CLIENT_A + '/projects/-x/s6.jsonl': f(T1)},
      [se('a', '-y', 's2', T3), se('b', '-x', 's3', T2), se('default', '-z', 's4', T2), se('a', '-x', 's1', T1), se(ID1, '-x', 's5', T1, hdir(ID1), ID1), se(None, '-x', 's6', T1, CLIENT_A)])
every('ties', 'with one time by account, folder and id', {**AB, **t('b', '-a', 'a'), **t('a', '-b', 'a'), **t('a', '-a', 'z'), **t('a', '-a', 'b')},
      [se('a', '-a', 'b', T1), se('a', '-a', 'z', T1), se('a', '-b', 'a', T1), se('b', '-a', 'a', T1)])
every('copy', 'a copy in another account is another file', {**AB, **t('a', '-x', 's1'), **t('b', '-x', 's1')}, [se('a', '-x', 's1', T1), se('b', '-x', 's1', T1)])
SH = {**AB, wl('.claude-a', 'projects'): L('/sh'), wl('.claude-b', 'projects'): L('/sh'), '/sh/-x/s1.jsonl': f(T1)}
every('shared', 'shared projects are listed once, for the first account', SH, [se('a', '-x', 's1', T1)])
every('shared-current', 'or for the one that this runs on', SH, [se('b', '-x', 's1', T1)], env={'CLAUDE_CONFIG_DIR': wl('.claude-b')})
ONE = {**AB, **t('a', '-x', 's1'), wl('.claude-b', 'projects', '-x'): L(wl('.claude-a', 'projects', '-x')), **t('b', '-y', 's2')}
every('shared-folder', 'one shared folder', ONE, [se('a', '-x', 's1', T1), se('b', '-y', 's2', T1)])
every('shared-folder-current', 'for the account that this runs on, also when it has the link', ONE, [se('b', '-x', 's1', T1), se('b', '-y', 's2', T1)], env={'CLAUDE_CONFIG_DIR': wl('.claude-b')})
every('same-inode', 'one directory by two paths', {**AB, wl('.claude-a', 'projects', '-x'): D(inode=9), wl('.claude-b', 'projects', '-x'): D(inode=9), **t('a', '-x', 's1'), **t('b', '-x', 's1')}, [se('a', '-x', 's1', T1)])
every('folder-before-link', 'in one account the folder goes before a link to it', {**plain('a', LG1), **t('a', '-z', 's1'), wl('.claude-a', 'projects', '-b'): L(wl('.claude-a', 'projects', '-z')), wl('.claude-a', 'projects', '-c'): L('/far'),
      wl('.claude-a', 'projects', '-d'): L('/far'), '/far/s2.jsonl': f(T1)}, [se('a', '-c', 's2', T1), se('a', '-z', 's1', T1)])
mk('b4-sessions-for-all-shared', 'a folder that accounts share is listed once', 'B4', op('sessions_for_all', cwd='/x'), ok({'sessions': [se('a', '-x', 's1', T1)]}), fs=SH)
mk('b4-sessions-for-all-shared-current', 'for the account that this runs on', 'B4', op('sessions_for_all', cwd='/x'), ok({'sessions': [se('b', '-x', 's1', T1)]}), fs=SH, env={'CLAUDE_CONFIG_DIR': wl('.claude-b')})
every('what-is-no-session', 'links to transcripts, other files, subagents and folders without transcripts',
      {**plain('a', LG1), **t('a', '-x', 's1'), wl('.claude-a', 'projects', '-x', 'l.jsonl'): L('/far.jsonl'), '/far.jsonl': F(''), wl('.claude-a', 'projects', '-x', 'a.b.jsonl'): F(''), wl('.claude-a', 'projects', '-x', 'd.jsonl'): D(),
       wl('.claude-a', 'projects', '-x', 's1', 'subagents', 'agent-1.jsonl'): F(''), wl('.claude-a', 'projects', '-m', 'memory', 'm.md'): F(''), wl('.claude-a', 'projects', 'f.jsonl'): F(''), wl('.claude-a', 'projects', '-f'): L('/far.jsonl')},
      [se('a', '-x', 's1', T1)])
every('nothing-used', 'where Claude Code has not been used', {}, [])
every('no-projects', 'no projects, or a file in its place, holds nothing', {**AB, wl('.claude-b', 'projects'): F('')}, [])
every('unread-home', 'the home directory cannot be listed', {**DEF, **t('default', '-x', 's1'), wl(): D(unlistable=True)}, [se('default', '-x', 's1', T1)], [wl()])
every('unread-homes', 'nor that of the managed homes', {**DEF, wl('.local', 'share', N, 'homes'): D(unreadable=True)}, [], [wl('.local', 'share', N, 'homes')])
every('unread-config-dir-missing', 'the directory that this should run on is not there', DEF, [], ['/srv/gone'], env={'CLAUDE_CONFIG_DIR': '/srv/gone'})
every('unread-accounts', 'accounts that cannot be looked into', {**DEF, wl('.claude-far'): L('/mnt/far'), wl('.claude-shut'): D(unreadable=True)}, [],
      [wl('.claude-far'), wl('.claude-shut')])
SHUT_DIR = lambda *p: wl('.claude-a', 'projects', *p)
every('unread-projects', 'a projects that cannot be listed', {**AB, SHUT_DIR(): D(unreadable=True), **t('b', '-x', 's1')}, [se('b', '-x', 's1', T1)], [SHUT_DIR()])
every('unread-projects-link', 'or that leads nowhere', {**AB, SHUT_DIR(): L('/mnt/p'), wl('.claude-b', 'projects'): L(wl('.claude-b', 'projects'))}, [], [SHUT_DIR(), wl('.claude-b', 'projects')])
every('unread-projects-link-closed', 'or into a closed directory', {**AB, SHUT_DIR(): L('/root/p'), '/root': D(unreadable=True)}, [], [SHUT_DIR()])
every('unread-projects-shared', 'one that two accounts share is named once', {**AB, SHUT_DIR(): L('/sh'), wl('.claude-b', 'projects'): L('/sh'), '/sh': D(unlistable=True)}, [], [SHUT_DIR()])
every('unread-folders', 'project folders that cannot be read, and links that lead nowhere', {**AB, **t('a', '-x', 's1'), SHUT_DIR('-shut'): D(unreadable=True), SHUT_DIR('-far'): L('/mnt/p'), SHUT_DIR('-no'): F('', denied=True)}, [se('a', '-x', 's1', T1)],
      [SHUT_DIR('-far'), SHUT_DIR('-no'), SHUT_DIR('-shut')])
every('unread-transcripts', 'transcripts that cannot be looked at', {**AB, **t('a', '-x', 's1'), SHUT_DIR('-x', 's2.jsonl'): F('', denied=True), SHUT_DIR('-x', 'notes.txt'): F('', denied=True), SHUT_DIR('-y', 's3.jsonl'): F('', unreadable=True, mtime=T1)},
      [se('a', '-x', 's1', T1), se('a', '-y', 's3', T1)], [SHUT_DIR('-x', 's2.jsonl')])
every('unread-folder-unsearchable', 'every transcript in a folder that can only be listed', {**plain('a', LG1), SHUT_DIR('-x'): D(unsearchable=True), **t('a', '-x', 's1'), **t('a', '-x', 's2')}, [], [SHUT_DIR('-x', 's1.jsonl'), SHUT_DIR('-x', 's2.jsonl')])
every('win32', 'on Windows, with a junction', {ww('.claude-work', '.claude.json'): F('{}'), ww('.claude-work', 'projects'): J('D:\\p'), 'D:\\p\\C--src\\s1.jsonl': f(T1)}, [se('work', 'C--src', 's1', T1, plat='win32')], plat='win32')

# ----- a session that is only reachable through a link is not moved (B4 step 4)
NOW_T = '2026-10-06T12:00:00.000Z'
FAR = {'/far/projects/-p/' + SID + '.jsonl': F(jl({'cwd': '/p'}))}
LA, LB = {A + '/projects': L('/far/projects')}, {B + '/projects': L('/far/projects')}
KEEP = {'/far/projects/-p/' + SID + '.jsonl': {'content': jl({'cwd': '/p'})}}
at_link = err('SOURCE_BLOCKED', A + '/projects')
ho('b4-handover-source-linked-projects', 'the session is behind a link of the source', at_link, fs={**BASE, **FAR, **LA}, expectFs={**KEEP, B + '/projects': None})
ho('b4-handover-both-linked', 'both accounts reach it: nothing to move', at_link, {'overwrite': True}, fs={**BASE, **FAR, **LA, **LB}, expectFs=KEEP)
ho('b4-handover-destination-linked-to-source', 'only the destination has the link', err('DESTINATION_BLOCKED', B + '/projects'), {'overwrite': True}, fs={**BASE, A + '/projects/-p/' + SID + '.jsonl': F('1\n'), B + '/projects': L(A + '/projects')},
   expectFs={A + '/projects/-p/' + SID + '.jsonl': {'content': '1\n'}})
ho('b4-handover-source-linked-second-folder', 'a transcript beside the link is moved as ever', cpok({'copied': ['projects/-q/' + SID + '.jsonl'], 'skipped': ['projects/-p']}),
   fs={**BASE, **FAR, A + '/projects/-p': L('/far/projects/-p'), A + '/projects/-q/' + SID + '.jsonl': F('1\n')}, expectFs=KEEP)
ho('b4-handover-source-linked-other-session', 'a link without the session is no reason', err('SESSION_NOT_FOUND', None), fs={**BASE, '/far/projects/-p/other.jsonl': F(''), **LA}, expectFs={B + '/projects': None})
ho('b4-handover-source-linked-link', 'a transcript that is itself a link is not found', err('SESSION_NOT_FOUND', None), fs={**BASE, **LA, '/far/projects/-p/' + SID + '.jsonl': L('/t.jsonl'), '/t.jsonl': F('')}, expectFs={B + '/projects': None})
ho('b4-handover-source-linked-first-folder', 'of two folders the first is named', err('SOURCE_BLOCKED', A + '/projects/-a'), fs={**BASE, **FAR, A + '/projects/-b': L('/far/projects/-p'), A + '/projects/-a': L('/far/projects/-p')}, expectFs=KEEP)
ho('b4-handover-source-linked-before-live', 'before it is asked whether it runs', at_link, fs={**BASE, **FAR, **LA, A + '/sessions/7.json': F(jd({'sessionId': SID, 'procStart': 'T1', 'pidDomain': 'host-1'}))},
   processes={'7': {'procStart': 'T1', 'pidDomain': 'host-1'}}, expectFs=KEEP)
fp('b8-plan-source-linked', 'the plan says the same', {**BASE, **FAR, **LA}, at_link)
fp('b8-plan-source-linked-folder', 'for a folder', {**BASE, **FAR, A + '/projects/-p': L('/far/projects/-p')}, err('SOURCE_BLOCKED', A + '/projects/-p'))
fp('b8-plan-both-linked', 'and when both accounts reach it', {**BASE, **FAR, **LA, **LB}, at_link)
move_case('b8-move-source-linked', 'and nothing is moved or recorded', {**BASE, **FAR, **LA}, at_link, expectFs={**KEEP, B + '/projects': None, wl('.local'): None})
TWO_HOMES = {**home(ID1, 'one', login=LG1), **home(ID2, 'two', login=LG1), **plain('b', LG2)}
fp('b8-plan-source-linked-several-homes', 'an account with two homes, one of which has the session behind a link', {**TWO_HOMES, **FAR, hdir(ID2) + '/projects': L('/far/projects')},
   err('SOURCE_BLOCKED', hdir(ID2) + '/projects'), ref=F1 + ':' + SID)
mk('b8-plan-source-linked-other-home', 'the home that has it without a link is the one', 'B8', op('plan_move', ref=F1 + ':' + SID, to='b'),
   ok({'sourceStatus': 'none', 'targetStatus': 'none', 'targetHolds': 'none', 'loginsDiffer': 'unknown', 'crossesOrg': 'unknown', 'resume': {'cwd': '/p', 'args': ['--resume', SID, '--allow-account-switch']}}),
   fs={**TWO_HOMES, hdir(ID1) + '/projects': L(hdir(ID2) + '/projects'), hdir(ID2) + '/projects/-p/' + SID + '.jsonl': F(jl({'cwd': '/p'}))})
mk('b8-ancestors-linked', 'nothing behind a link is an ancestor', 'B8', op('ancestors', ref='a:' + SID), ok({'entries': [{'account': 'a', 'sessionId': SID, 'via': None, 'found': False}]}), fs={**BASE, **FAR, **LA})
BY = lambda n, dir: {'account': n, 'home': None, 'configDir': dir, 'slug': '-p', 'transcriptPath': dir + '/projects/-p/' + SID + '.jsonl', 'mtime': NOW_T, 'cwd': '/p', 'status': 'none', 'owner': None, 'orgsSeen': []}
mk('b4-locate-shared', 'a session that two accounts share is found in both', 'B4', op('locate_session', id=SID), ok({'entries': [BY('a', A), BY('b', B)]}),
   fs={**FAR, **LA, **LB, A + '/.claude.json': F('{}'), B + '/.claude.json': F('{}')})
mk('b4-locate-linked-dangling', 'a link that leads nowhere holds nothing', 'B4', op('locate_session', id=SID), ok({'entries': []}), fs={**LA, A + '/.claude.json': F('{}')})

for id, c in CASES.items():
    n, x = c['op']['name'], c['expect'].get('result')
    if id not in EARLIER and x is not None:
        if n == 'detect':
            c['expect'] = ok({**x, 'default': without_variable(c)})
        elif n == 'account_at':
            c['expect'] = ok({**x, 'state': state_of(c, x['configDir'])})
        elif n == 'account_of_file' and x['account']:
            a = described(c, x['account'])
            c['expect'] = ok({'account': {**a, 'state': state_of(c, a['configDir'])}})
    if id not in EARLIER and n == 'sessions_for_all' and x and x['sessions'] and 'slug' in x['sessions'][0]:
        continue
    with_new_fields(c)
