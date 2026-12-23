"""One unscanned QR request in isolated state: no poll, bind, tunnel or reply."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

from prepare_runtime import UPSTREAM, REVISION, git_output

# Only fixed, classified reasons can be printed; never echo server output.
SAFE_ERRORS = {"dns_rejected", "operation_failed", "already_running",
               "invalid_login_response", "login_already_bound", "qr_render_failed",
               "network_error", "http_error", "tls_error", "timeout"}


class ProbeFailure(Exception):
    pass


def call_json(command, source, env, stage, run=subprocess.run):
    try:
        result = run(command, cwd=source, env=env, capture_output=True,
                     text=True, timeout=45, check=False)
    except subprocess.TimeoutExpired:
        raise ProbeFailure(stage + ":timeout") from None
    except (OSError, UnicodeError):
        raise ProbeFailure(stage + ":operation_failed") from None
    if result.returncode:
        try:
            reason = json.loads(result.stderr).get("error")
        except (ValueError, AttributeError):
            reason = None
        raise ProbeFailure(stage + ":" + (reason if isinstance(reason, str) and reason in SAFE_ERRORS else "operation_failed"))
    try:
        data = json.loads(result.stdout)
        if not isinstance(data, dict):
            raise ValueError()
        return data
    except ValueError:
        raise ProbeFailure(stage + ":invalid_response") from None


def probe(source, run=subprocess.run):
    """Run exactly status, login-start (once), and local rendering."""
    py = source / ".venv/bin/python"
    if not py.is_file():
        raise ProbeFailure("runtime_missing")
    # All mutable data is confined to a fresh private temporary directory.
    with tempfile.TemporaryDirectory(prefix="wechat-qr-probe-") as folder:
        root = Path(folder)
        state = root / "state"
        state.mkdir(mode=0o700)
        home = root / "home"
        home.mkdir(mode=0o700)
        # No inherited API keys, proxy credentials or owner HOME configuration.
        env = dict(PATH=os.defpath, HOME=str(home), TMPDIR=str(root),
                   XDG_CONFIG_HOME=str(home), XDG_DATA_HOME=str(home),
                   PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
        base = [str(py), "-B", "-m", "wechat_dot_bridge", "--state-dir", str(state)]
        before = call_json([*base, "status"], source, env, "fresh_state", run)
        if before.get("bound") is not False or before.get("enabled") is not False:
            raise ProbeFailure("fresh_state:not_unbound")
        login = call_json([*base, "login-start"], source, env, "login_start", run)
        if login.get("status") != "wait" or login.get("bound") is not False or login.get("enabled") is not False:
            raise ProbeFailure("login_start:unexpected_state")
        png = state / "qr.png"
        call_json([str(py), "-B", str(source / "scripts/render_login_qr.py"),
                   "--state-dir", str(state), "--output", str(png)], source, env, "render", run)
        try:
            info = png.lstat()
            if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 1024**2:
                raise ProbeFailure("render:invalid_png")
            with png.open("rb") as f:
                if f.read(8) != b"\x89PNG\r\n\x1a\n":
                    raise ProbeFailure("render:invalid_png")
        except OSError:
            raise ProbeFailure("render:invalid_png") from None
        after = call_json([*base, "status"], source, env, "post_state", run)
        if after.get("bound") is not False or after.get("enabled") is not False:
            raise ProbeFailure("post_state:not_unbound")
    # Only after cleanup do we report success. Do not infer phone acceptance.
    return {"qr_requested": True, "qr_rendered_privately": True,
            "bound": False, "scanned": False, "state_removed": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, required=True)
    parser.add_argument("--request-unscanned-qr", action="store_true", required=True)
    args = parser.parse_args(argv)
    source = args.upstream_dir.absolute()
    os.umask(0o077)
    try:
        if (source.is_symlink() or git_output(source, "remote", "get-url", "origin") != UPSTREAM
                or git_output(source, "rev-parse", "HEAD") != REVISION
                or git_output(source, "status", "--porcelain", "--untracked-files=all")):
            raise ProbeFailure("unverified_runtime")
        result = probe(source)
    except ProbeFailure as exc:
        print(json.dumps({"qr_requested_and_rendered": False, "stage": str(exc)}))
        return 2
    except (OSError, subprocess.SubprocessError, ValueError):
        print(json.dumps({"qr_requested_and_rendered": False, "stage": "preflight_failed"}))
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
