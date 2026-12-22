"""Prepare the separately licensed Linux runtime, without creating or starting a live bridge."""
import argparse
import platform
import shutil
import subprocess
import sys
from pathlib import Path

UPSTREAM = 'https://github.com/cd233ljx/wechat-dot-bridge.git'
REVISION = '3a7595d17dae95afadbda5cbc22573fff96727a9'


def run(*args, cwd=None):
    subprocess.run(args, cwd=cwd, check=True)


def git_output(directory, *args):
    return subprocess.check_output(['git', '-C', str(directory), *args], text=True).strip()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dir', type=Path, default=Path('bridge-runtime'), help='new isolated directory for upstream; no existing installation')
    p.add_argument('--fetch', action='store_true', help='download the pinned, MIT-licensed upstream source only')
    p.add_argument('--test', action='store_true', help='with an explicit choice, install locked dependencies and run upstream fixture tests')
    args = p.parse_args()
    print(f'Host: {platform.system()} / Python {platform.python_version()}')
    print('Pinned source:', UPSTREAM, REVISION)
    print('Production target: persistent Linux server with systemd; this script does not start a service.')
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
