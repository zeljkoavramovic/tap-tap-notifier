/**
 * OpenCode Sound Notification Plugin
 *
 * Plays tap-tap-tap.wav (must sit next to this file) when the agent needs user attention:
 *   - session.idle (main session only, not background tasks)
 *   - tool.execute.before for "question" tool
 *   - permission.asked
 *
 * All cross-platform audio logic lives in play_sound.py (same folder), which uses
 * the host OS's native player: winsound on Windows, afplay on macOS,
 * pw-play/paplay/aplay on Linux.
 *
 * This file just launches Python with that script. It tries `python`, then
 * `python3` (macOS/Linux), then the Windows `py` launcher. If none is on PATH,
 * playback is skipped silently (best-effort notification, never blocks the agent).
 */

import { execFile } from "node:child_process";
import path from "node:path";

const DIR = import.meta.dirname;
const WAV = path.join(DIR, "tap-tap-tap.wav");
const PY_SCRIPT = path.join(DIR, "play_sound.py");
const EXEC_OPTS = { timeout: 5000, windowsHide: true };
const backgroundSessions = new Set();

function playSound() {
  const args = [PY_SCRIPT, WAV];

  execFile("python", args, EXEC_OPTS, (err) => {
    if (!err || err.code !== "ENOENT") return; // launched, or failed for a non-Python reason
    // `python` not on PATH: try `python3` (macOS/Linux), then the Windows `py` launcher.
    execFile("python3", args, EXEC_OPTS, (err2) => {
      if (!err2 || err2.code !== "ENOENT") return;
      execFile("py", args, EXEC_OPTS, () => {});
    });
  });
}

export const PlaySoundPlugin = async ({ project, client, $, directory, worktree }) => {
  return {
    event: async ({ event }) => {
      // Track background task sessions (have parentID); skip their idle events.
      if (event.type === "session.updated" && event.properties?.info?.parentID) {
        backgroundSessions.add(event.properties.info.id);
        return;
      }

      // Main session idle: agent finished, waiting for user.
      if (event.type === "session.idle") {
        if (!backgroundSessions.has(event.properties?.sessionID)) {
          playSound();
        }
        return;
      }

      // Permission prompt: agent needs user approval.
      if (event.type === "permission.asked") {
        playSound();
        return;
      }
    },

    "tool.execute.before": async (input, output) => {
      // Question tool: agent asks user to choose.
      if (input.tool === "question") {
        playSound();
      }
    },
  };
};
