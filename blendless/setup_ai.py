"""Connect blendless to AI tools on this computer.

    python -m blendless setup            # every AI tool that is installed
    python -m blendless setup --only claude-code,codex
    python -m blendless setup --dry-run  # show what would change
    python -m blendless setup --remove   # undo
    python -m blendless init [folder]    # tell the agents of ONE project about blendless (AGENTS.md / CLAUDE.md)

What gets registered: the MCP server  `<this python> -m blendless.mcp`  (live 3D workspace with images),
and for Claude Code also the `blendless` skill. Existing config files are backed up as *.bak first.
"""
import json
import os
import shutil
import subprocess
import sys

NAME = 'blendless'
HOME = os.path.expanduser('~')


def _server():
    return {'command': sys.executable, 'args': ['-m', 'blendless.mcp']}


def _appdata():
    return os.environ.get('APPDATA') or os.path.join(HOME, 'AppData', 'Roaming')


def _claude_desktop_cfg():
    if sys.platform == 'win32':
        return os.path.join(_appdata(), 'Claude', 'claude_desktop_config.json')
    if sys.platform == 'darwin':
        return os.path.join(HOME, 'Library', 'Application Support', 'Claude', 'claude_desktop_config.json')
    return os.path.join(HOME, '.config', 'Claude', 'claude_desktop_config.json')


JSON_TARGETS = {
    # name: (config file, key holding the servers)
    'claude-desktop': (_claude_desktop_cfg(), 'mcpServers'),
    'cursor': (os.path.join(HOME, '.cursor', 'mcp.json'), 'mcpServers'),
    'gemini': (os.path.join(HOME, '.gemini', 'settings.json'), 'mcpServers'),
    'windsurf': (os.path.join(HOME, '.codeium', 'windsurf', 'mcp_config.json'), 'mcpServers'),
}
CODEX_CFG = os.path.join(HOME, '.codex', 'config.toml')
SKILL_DST = os.path.join(HOME, '.claude', 'skills', 'blendless', 'SKILL.md')
ALL = ['claude-code', 'claude-desktop', 'codex', 'cursor', 'gemini', 'windsurf']


def _backup(path):
    if os.path.exists(path):
        shutil.copy2(path, path + '.bak')


def _json_target(path, key, remove, dry):
    if not os.path.isdir(os.path.dirname(path)):
        return 'skipped (not installed)'
    data = {}
    if os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as fh:
                txt = fh.read().strip()
            data = json.loads(txt) if txt else {}
        except ValueError:
            return 'skipped: %s is not valid JSON, edit it by hand' % path
    servers = data.setdefault(key, {})
    if remove:
        if NAME not in servers:
            return 'nothing to remove'
        servers.pop(NAME)
    else:
        if servers.get(NAME) == _server():
            return 'already set up'
        servers[NAME] = _server()
    if dry:
        return 'would write %s' % path
    _backup(path)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    return ('removed from ' if remove else 'added to ') + path


def _codex(remove, dry):
    if not os.path.isdir(os.path.dirname(CODEX_CFG)) and not shutil.which('codex'):
        return 'skipped (not installed)'
    txt = open(CODEX_CFG, encoding='utf-8').read() if os.path.exists(CODEX_CFG) else ''
    header = '[mcp_servers.%s]' % NAME
    lines = txt.splitlines()
    if header in lines:  # drop the old block
        i = lines.index(header)
        j = i + 1
        while j < len(lines) and not lines[j].startswith('['):
            j += 1
        lines = lines[:i] + lines[j:]
    elif remove:
        return 'nothing to remove'
    if not remove:
        s = _server()
        lines += ['', header, "command = '%s'" % s['command'], 'args = ["-m", "blendless.mcp"]']
    if dry:
        return 'would write %s' % CODEX_CFG
    os.makedirs(os.path.dirname(CODEX_CFG), exist_ok=True)
    _backup(CODEX_CFG)
    with open(CODEX_CFG, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines).strip() + '\n')
    return ('removed from ' if remove else 'added to ') + CODEX_CFG


def _claude_code(remove, dry):
    exe = shutil.which('claude')
    out = []
    if exe:
        if dry:
            out.append('would run: claude mcp add --scope user blendless -- %s -m blendless.mcp' % sys.executable)
        else:
            subprocess.run([exe, 'mcp', 'remove', '--scope', 'user', NAME], capture_output=True)
            if not remove:
                r = subprocess.run([exe, 'mcp', 'add', '--scope', 'user', NAME, '--', sys.executable, '-m', 'blendless.mcp'],
                                   capture_output=True, text=True)
                out.append('MCP registered (user scope)' if r.returncode == 0 else 'claude mcp add failed: %s' % (r.stderr or r.stdout).strip()[:200])
            else:
                out.append('MCP removed')
    else:
        out.append('claude CLI not found - MCP not registered (install Claude Code, then run setup again)')
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'skill', 'SKILL.md')
    if remove:
        if os.path.exists(SKILL_DST) and not dry:
            os.remove(SKILL_DST)
        out.append('skill removed')
    elif os.path.isdir(os.path.join(HOME, '.claude')) or exe:
        if not dry:
            os.makedirs(os.path.dirname(SKILL_DST), exist_ok=True)
            shutil.copy2(src, SKILL_DST)
        out.append(('would copy' if dry else 'skill copied to') + ' ' + SKILL_DST)
    return '; '.join(out)


def setup(only=None, remove=False, dry=False):
    targets = only or ALL
    res = {}
    for t in targets:
        try:
            if t == 'claude-code':
                res[t] = _claude_code(remove, dry)
            elif t == 'codex':
                res[t] = _codex(remove, dry)
            elif t in JSON_TARGETS:
                res[t] = _json_target(JSON_TARGETS[t][0], JSON_TARGETS[t][1], remove, dry)
            else:
                res[t] = 'unknown target (use: %s)' % ', '.join(ALL)
        except Exception as e:  # keep going with the other tools
            res[t] = 'error: %s' % e
    return res


POINTER = ('\n## 3D models: blendless\n'
           'This project can build, import, texture, animate and export 3D models with the `blendless` library '
           '(no Blender). Full guide: `BLENDLESS.md` or `python -m blendless docs`. If the `blendless` MCP tools '
           '(run_code, view, load_model, compare, export) are available, use them: every call returns a picture. '
           'Always look at the rendered image before saying a model is done.\n')


def init_project(folder='.'):
    """Write BLENDLESS.md (full guide) into a project and point its AGENTS.md / CLAUDE.md at it."""
    from . import guide
    folder = os.path.abspath(folder)
    os.makedirs(folder, exist_ok=True)
    done = []
    with open(os.path.join(folder, 'BLENDLESS.md'), 'w', encoding='utf-8') as fh:
        fh.write(guide())
    done.append('BLENDLESS.md')
    for fn in ('AGENTS.md', 'CLAUDE.md'):
        p = os.path.join(folder, fn)
        txt = open(p, encoding='utf-8').read() if os.path.exists(p) else ''
        if 'blendless' not in txt:
            with open(p, 'a', encoding='utf-8') as fh:
                fh.write(POINTER)
            done.append(fn)
    return folder, done


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog='blendless setup')
    ap.add_argument('--only', help='comma list: ' + ','.join(ALL))
    ap.add_argument('--remove', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args(argv)
    res = setup(a.only.split(',') if a.only else None, a.remove, a.dry_run)
    print('blendless MCP server: %s -m blendless.mcp' % sys.executable)
    for k, v in res.items():
        print('  %-15s %s' % (k, v))
    if not a.remove:
        print('Restart the AI apps (or start a new session) to load the "blendless" tools.')
