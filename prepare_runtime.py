"""Prepare the separately licensed Linux runtime, without creating or starting a live bridge."""
import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

UPSTREAM = 'https://github.com/cd233ljx/wechat-dot-bridge.git'
REVISION = '3a7595d17dae95afadbda5cbc22573fff96727a9'


def run(*args, cwd=None):
    subprocess.run(args, cwd=cwd, check=True)


def git_output(directory, *args):
    return subprocess.check_output(['git', '-C', str(directory), *args], text=True).strip()


def unix_socket_available():
    """Test the local worker feature in a disposable private directory only."""
    try:
        with tempfile.TemporaryDirectory(prefix="wgb-", dir="/tmp") as directory:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
                listener.bind(str(Path(directory) / "probe.sock"))
                listener.listen(1)
        return True
    except (OSError, AttributeError):
        return False


def user_service_available(host):
    """Query the existing user service manager; never start or enable anything."""
    commands = {
        "Darwin": ["launchctl", "print", f"gui/{os.getuid()}"],
        "Linux": ["systemctl", "--user", "show", "--property=Version", "--value"],
    }
    if host not in commands:
        return False
    try:
        return subprocess.run(commands[host], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=5, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def host_preflight():
    """Return only coarse capabilities, not paths, environment, account IDs or logs."""
    host = platform.system()
    checks = {
        "supported_os": host in ("Linux", "Darwin"),
        "python_supported": sys.version_info >= (3, 11),
        "git_available": shutil.which("git") is not None,
        "uv_available": shutil.which("uv") is not None,
        "unix_socket_available": unix_socket_available(),
        "user_service_available": user_service_available(host),
    }
    return {"phase": "host_preflight", "checks": checks,
            "host_ready_to_prepare": all(checks.values()),
            "persistent_host_verified": False,
            "live_connection_verified": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dir', type=Path, default=Path('bridge-runtime'), help='new isolated directory for upstream; no existing installation')
    p.add_argument('--fetch', action='store_true', help='download the pinned, MIT-licensed upstream source only')
    p.add_argument('--test', action='store_true', help='with an explicit choice, install locked dependencies and run upstream fixture tests')
    p.add_argument('--host-check', action='store_true',
                   help='check host prerequisites before fetching or configuring; no service or account access')
    args = p.parse_args()
    if args.host_check:
        if args.fetch or args.test:
            p.error('--host-check is separate from --fetch or --test.')
        report = host_preflight()
        print(json.dumps(report))
        return 0 if report["host_ready_to_prepare"] else 2
    print(f'Host: {platform.system()} / Python {platform.python_version()}')
    print('Pinned source:', UPSTREAM, REVISION)
    print('Production target: persistent Linux/systemd or experimental macOS/launchd host; this script does not start a service.')
    if not (args.fetch or args.test):
        print('No changes made. Review RUNTIME.md, then use --fetch and optionally --test.')
        return 0
    if not shutil.which('git') or (args.test and not shutil.which('uv')):
        p.error('Install git, and uv for --test, from their official distributions before proceeding.')
    if sys.version_info < (3, 11):
        p.error('Python 3.11 or newer is required.')
    target = args.dir.absolute()
    if target.is_symlink():
        p.error('Refusing symbolic-link destination.')
    if not target.exists():
        if not args.fetch:
            p.error('First fetch the reviewed pinned source with --fetch.')
        run('git', 'clone', '--no-checkout', UPSTREAM, str(target))
        run('git', '-C', str(target), 'checkout', '--detach', REVISION)
    else:
        if not (target / '.git').is_dir():
            p.error('Destination exists but is not a fresh Git checkout.')
        if git_output(target, 'remote', 'get-url', 'origin') != UPSTREAM or git_output(target, 'rev-parse', 'HEAD') != REVISION:
            p.error('Refusing a different remote or revision; choose a new directory.')
        if git_output(target, 'status', '--porcelain', '--untracked-files=all'):
            p.error('Refusing a modified checkout; use a clean isolated directory.')
    if git_output(target, 'rev-parse', 'HEAD') != REVISION:
        p.error('Revision verification failed.')
    print('Verified pinned source. Read its LICENSE, NOTICE.txt, docs/INSTALL.md and docs/DOT_SETUP.md.')
    if args.test:
        run('uv', 'sync', '--locked', '--all-extras', cwd=target)
        run('uv', 'run', '--locked', '--all-extras', 'python', '-m', 'unittest', 'discover', '-s', 'tests', '-q', cwd=target)
        print('Fixture tests passed. No live WeChat or OpenAI account was bound.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as error:
        print(f'Preparation failed: command exit {error.returncode}; no live bridge started.', file=sys.stderr)
        sys.exit(1)
