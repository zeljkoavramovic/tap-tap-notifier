#!/usr/bin/env python3
"""Unified installer for tap-tap-notifier.

Wires a sound notification into every supported AI coding agent found on this
machine: Codex, Claude Code, and OpenCode. Cross-platform (Windows / macOS /
Linux), stdlib only, Python 3.6+.

Two modes, same script:
  LOCAL  : run from the repo root  ->  copies sibling asset files.
  REMOTE : pipe from the web, e.g.
             python -c "import urllib.request;exec(urllib.request.urlopen('<REPO_BASE>/install.py').read())"
           ->  downloads assets from REPO_BASE.

Per agent (only if its user dir is detected):
  Codex        ~/.codex/                     play_sound.py + knock-knock-knock-knock.wav; `notify` line in config.toml
  Claude Code  ~/.claude/                    play_sound.py + ding-ding.wav; Stop / PreToolUse / PermissionRequest hooks in settings.json
  OpenCode     ~/.config/opencode/plugins/   play_sound.py + tap-tap-tap.wav + play-sound.js  (auto-loaded, no config)

Restart to activate: Codex / OpenCode need a restart; Claude Code picks up hooks
on the next turn (hot-reload).

Requires Python 3.6+. The version guard below uses only universal syntax
(no f-strings / 3.6+-only constructs) so a pre-3.6 interpreter still gets a
clean error message instead of a SyntaxError before the guard can run.
"""

import sys

# --- Python version guard ----------------------------------------------------
if sys.version_info < (3, 6):
    sys.stderr.write(
        "ERROR: tap-tap-notifier requires Python 3.6+. "
        "You have Python %d.%d.%d.\n" % sys.version_info[:3]
    )
    sys.exit(1)

import json
import os
import re
import shutil
import urllib.request

# Raw URL of the repo root on GitHub (directory holding install.py + assets).
REPO_BASE = "https://raw.githubusercontent.com/zeljkoavramovic/tap-tap-notifier/main"

# Per-agent sound choice.
CODEX_WAV = "knock-knock-knock-knock.wav"
CLAUDE_WAV = "ding-ding.wav"
OPENCODE_WAV = "tap-tap-tap.wav"

# Claude Code hooks: (event, matcher_or_None). All three play the sound.
CLAUDE_HOOKS = [
    ("Stop", None),                       # agent finished a turn
    ("PreToolUse", "AskUserQuestion"),    # agent asks the user a question
    ("PermissionRequest", "Bash|PowerShell"),  # permission prompt for shell tools
]


def _src_dir():
    """Local repo root if the asset files sit next to this script, else None
    (signals REMOTE mode). __file__ is undefined when piped via
    `python -c "exec(...)"` -> NameError -> None -> remote."""
    try:
        d = os.path.dirname(os.path.abspath(__file__))
    except NameError:
        return None
    if d and os.path.isfile(os.path.join(d, "play_sound.py")) and \
       os.path.isfile(os.path.join(d, CODEX_WAV)):
        return d
    return None


def _toml_path(p):
    """Forward-slash form -- valid in TOML and accepted by Python's subprocess
    on every OS; avoids backslash-escaping headaches."""
    return p.replace(os.sep, "/")


def _detect_python():
    """Return a stable interpreter NAME (python3 / python / py) to bake into the
    agent configs, rather than an absolute path. A name resolves via PATH at
    agent runtime, so the configs survive a Python upgrade that deletes the old
    binary (an absolute path would go stale). Prefers the candidate matching
    this running interpreter; play_sound.py is stdlib-only, so any Python 3.6+
    on PATH runs it."""
    real = os.path.realpath(sys.executable)
    for name in ("python3", "python", "py"):
        path = shutil.which(name)
        if path and os.path.realpath(path) == real:
            return name
    # Launched via an absolute/venv path with no standard name on PATH pointing
    # here: fall back to the first standard candidate that exists (any works for
    # stdlib-only playback), else the interpreter's own basename.
    for name in ("python3", "python", "py"):
        if shutil.which(name):
            return name
    return os.path.basename(sys.executable)


# Interpreter name baked into agent configs (python3 / python / py). A name, not
# an absolute path, so the configs don't break when the user upgrades Python.
PY = _detect_python()


def _place(name, dest, src):
    """Copy from local sibling if available, else download from REPO_BASE."""
    if src:
        shutil.copy2(os.path.join(src, name), dest)
        return
    base = os.environ.get("TAP_TAP_REPO_BASE", REPO_BASE).rstrip("/")
    url = base + "/" + name
    try:
        with urllib.request.urlopen(url) as r:  # HTTPS, stdlib
            data = r.read()
    except Exception as e:
        sys.exit("ERROR downloading %s: %s" % (url, e))
    if not data:
        sys.exit("ERROR: empty download for %s" % url)
    with open(dest, "wb") as f:  # binary-safe for both .py and .wav
        f.write(data)


# --------------------------- Codex ---------------------------
def _codex_home():
    return os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")


def install_codex(src):
    home = _codex_home()
    if not os.path.isdir(home):
        return ("skip", "Codex", "(no ~/.codex)")
    _place("play_sound.py", os.path.join(home, "play_sound.py"), src)
    _place(CODEX_WAV, os.path.join(home, CODEX_WAV), src)
    notify = 'notify = [ "%s", "%s", "%s" ]' % (
        _toml_path(PY), _toml_path(os.path.join(home, "play_sound.py")), CODEX_WAV)
    cfg = os.path.join(home, "config.toml")
    text = open(cfg, encoding="utf-8").read() if os.path.isfile(cfg) else ""
    if re.search(r"^[ \t]*notify = [^\n\r]*", text, re.MULTILINE):
        text, _ = re.subn(r"^[ \t]*notify = [^\n\r]*", notify, text, count=1, flags=re.MULTILINE)
        action = "notify updated"
    else:
        text = (text.rstrip("\r\n") + "\n\n" + notify + "\n") if text else (notify + "\n")
        action = "notify added"
    with open(cfg, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return ("install", "Codex", home + "  (" + action + ")")


# --------------------------- Claude Code ---------------------------
def _claude_home():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def _claude_hook_args():
    # runpy in-process; resolves the config dir via $CLAUDE_CONFIG_DIR (portable,
    # no hardcoded user path). sys.argv is set so the require-arg play_sound.py
    # receives the wav filename, which it resolves next to itself.
    script = (
        "import os,runpy,sys; "
        "cfg=os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude'); "
        "sys.argv=['play_sound.py','%s']; "
        "runpy.run_path(os.path.join(cfg,'play_sound.py'), run_name='__main__')"
    ) % CLAUDE_WAV
    return ["-c", script]


def _is_sound_hook(h):
    """True if this hook entry is one of OUR play_sound.py sound hooks."""
    return any("play_sound.py" in str(x) for x in (h.get("args") or []))


def install_claude(src):
    home = _claude_home()
    if not os.path.isdir(home):
        return ("skip", "Claude Code", "(no ~/.claude)")
    _place("play_sound.py", os.path.join(home, "play_sound.py"), src)
    _place(CLAUDE_WAV, os.path.join(home, CLAUDE_WAV), src)
    cfg = os.path.join(home, "settings.json")
    data = json.load(open(cfg, encoding="utf-8")) if os.path.isfile(cfg) else {}
    hooks = data.setdefault("hooks", {})
    args = _claude_hook_args()
    for event, matcher in CLAUDE_HOOKS:
        arr = hooks.setdefault(event, [])
        # find existing matcher group (absent matcher key == "" here)
        group = None
        for g in arr:
            if g.get("matcher", "") == (matcher or ""):
                group = g
                break
        if group is None:
            group = {"hooks": []} if matcher is None else {"matcher": matcher, "hooks": []}
            arr.append(group)
        # Replace the first existing sound hook IN PLACE (preserves order and
        # any non-sound hooks in the same group, e.g. a graphify auto-allow).
        # Drop any duplicate sound hooks. Append if none existed.
        new_hooks = []
        replaced = False
        for h in group.get("hooks", []):
            if _is_sound_hook(h):
                if not replaced:
                    new_hooks.append({"type": "command", "command": PY,
                                      "args": list(args), "timeout": 5})
                    replaced = True
            else:
                new_hooks.append(h)
        if not replaced:
            new_hooks.append({"type": "command", "command": PY,
                              "args": list(args), "timeout": 5})
        group["hooks"] = new_hooks
    # atomic write with JSON validation
    tmp = cfg + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    json.load(open(tmp, encoding="utf-8"))  # validates parse
    os.replace(tmp, cfg)
    return ("install", "Claude Code", home + "  (hooks: Stop, PreToolUse, PermissionRequest)")


# --------------------------- OpenCode ---------------------------
def _opencode_home():
    oc = os.environ.get("OPENCODE_CONFIG_DIR")
    if oc:
        return oc
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = xdg if xdg else os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "opencode")


def install_opencode(src):
    home = _opencode_home()
    if not os.path.isdir(home):
        return ("skip", "OpenCode", "(no ~/.config/opencode)")
    plugins = os.path.join(home, "plugins")
    os.makedirs(plugins, exist_ok=True)
    for f in ("play_sound.py", OPENCODE_WAV, "play-sound.js"):
        _place(f, os.path.join(plugins, f), src)
    return ("install", "OpenCode", plugins)


# --------------------------- main ---------------------------
def main():
    src = _src_dir()
    if len(sys.argv) > 1:  # explicit local source dir overrides
        src = os.path.abspath(sys.argv[1])
    print("tap-tap-notifier installer  (mode: %s)" % ("LOCAL" if src else "REMOTE"))
    print("")
    results = [install_codex(src), install_claude(src), install_opencode(src)]
    for status, name, info in results:
        print("  [%-7s] %-12s %s" % (status, name, info))
    print("")
    installed = [r[1] for r in results if r[0] == "install"]
    if not installed:
        print("No supported agents were detected on this machine.")
        print("Install Codex / Claude Code / OpenCode first, then re-run.")
        return 0
    print("Restart to activate:")
    if "Codex" in installed:
        print("  - Codex        (restart the Codex app)")
    if "OpenCode" in installed:
        print("  - OpenCode     (restart opencode)")
    if "Claude Code" in installed:
        print("  - Claude Code  (start a new turn -- hooks hot-reload)")
        print("    note: anthropics/claude-code#26770 -- on Claude Code Desktop")
        print("    (Windows), Stop hooks in settings.json may not fire; if silent,")
        print("    the workaround is a plugin-based Stop hook.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
