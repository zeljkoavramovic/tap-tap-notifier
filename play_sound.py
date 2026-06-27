#!/usr/bin/env python3
"""Cross-platform WAV player for tap-tap-notifier.

Usage:
    python play_sound.py <wav>

The <wav> argument is REQUIRED. If given as a bare filename (no directory
component), it is resolved relative to THIS script's directory -- so callers
can pass just "ding-ding.wav" / "knock-knock-knock-knock.wav" / "tap-tap-tap.wav" without an absolute path,
and it resolves next to wherever this script lives.

Plays via the host OS's native audio path:
    - Windows: winsound (Python stdlib, Win32 PlaySound)
    - macOS:   afplay (built-in CLI player)
    - Linux:   pw-play (PipeWire) -> paplay (PulseAudio) -> aplay (ALSA),
               first available wins

Per-platform mechanics:
    - Windows: winsound plays synchronously in-process, so this script blocks
      until the clip finishes (otherwise the interpreter would exit and cut the
      sound off).
    - macOS / Linux: the OS player is spawned with subprocess.Popen and this
      script exits at once; the child keeps playing after we exit.

Any trailing arguments are ignored -- Codex appends a JSON payload as the last
arg, which we don't need. Meant to run as a short-lived child process whose
lifetime the caller does not wait on, so the agent is never blocked.
"""

import os
import shutil
import subprocess
import sys


def play_windows(wav):
    # winsound is a Python stdlib module on Windows that calls the Win32
    # PlaySound API directly. Synchronous playback (the default, no SND_ASYNC
    # flag) blocks until the clip finishes -- required because this script runs
    # as a short-lived child process (with SND_ASYNC the interpreter would exit
    # before the driver started output, cutting the sound off).
    import winsound

    winsound.PlaySound(wav, winsound.SND_FILENAME)


def play_macos(wav):
    # afplay ships with macOS. Popen is non-blocking: the child keeps playing
    # after this script exits. start_new_session detaches the child from this
    # script's session so a SIGHUP (e.g. controlling terminal closed) can't
    # cut playback short.
    subprocess.Popen(["afplay", wav], start_new_session=True)


def play_linux(wav):
    # Try PipeWire, then PulseAudio, then ALSA. Use whichever the system has.
    # start_new_session=True detaches the child (same rationale as play_macos).
    for cmd in ("pw-play", "paplay", "aplay"):
        if shutil.which(cmd):
            try:
                subprocess.Popen([cmd, wav], start_new_session=True)
                return
            except OSError:
                # Found in PATH but failed to launch; try the next one.
                continue


def main(argv):
    # wav is always argv[1]. Ignore anything after it (Codex appends a JSON
    # payload as the final argument, which we don't need).
    if len(argv) < 2:
        sys.stderr.write("usage: play_sound.py <wav>\n")
        return 2
    wav = argv[1]

    # Bare filename (no directory component) -> resolve next to THIS script.
    if os.path.dirname(wav) == "":
        wav = os.path.join(os.path.dirname(os.path.abspath(__file__)), wav)

    if not os.path.isfile(wav):
        sys.stderr.write("play_sound.py: wav not found: %s\n" % wav)
        return 2

    if sys.platform == "win32":
        play_windows(wav)
    elif sys.platform == "darwin":
        play_macos(wav)
    else:
        # Any other POSIX-ish platform: try the Linux chain.
        play_linux(wav)

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
