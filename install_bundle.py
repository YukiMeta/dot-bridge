#!/usr/bin/env python3
"""Prepare one private Tunnel + MCP runtime for a fresh Linux or macOS host.

No service loading, QR login, account access, key printing, or existing files
modified. Uses audited upstream MIT filesystem helpers (see UPSTREAM-MIT.txt).
"""
import argparse
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shlex
import stat
import sys

from install_macos import audited_helpers
from vault_runtime import TOOLS

NAME = "wechat-gpt-bridge"
LABEL = "com.wechat-gpt-bridge"
PROJECT = Path(__file__).absolute().parent
UPSTREAM_TOOL_COUNT = 11  # reviewed pinned runtime


def _check_fresh_file(path, expected, mode):
    """Read only a regular owned config/wrapper; never execute it or print contents."""
    try:
        before = path.lstat()
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid()
                or before.st_nlink != 1 or stat.S_IMODE(before.st_mode) != mode):
            return False
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(f.fileno())
            if (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_nlink) != (before.st_dev, before.st_ino, before.st_mode, before.st_uid, before.st_nlink):
                return False
            data = expected.encode("utf-8")
            return info.st_size == len(data) and f.read(len(data)+1) == data
    except OSError:
        return False


def prepare_bundle(config_dir, state_dir, vault_dir, bin_dir, service_dir, source_dir,
                   tunnel_bin, tunnel_id, key_file, host_os, proxy=None,
                   callback_proxy=None, callback_dns=None, run_at_login=False, check_only=False):
    if host_os not in ("Linux", "Darwin") or (run_at_login and host_os != "Darwin"):
        raise ValueError("unsupported_host")
    if not re.fullmatch(r"tunnel_[0-9a-f]{32}", tunnel_id):
        raise ValueError("invalid_tunnel_id")
    config, state, vault, bins, services, source, tunnel, key = [Path(p).expanduser().absolute() for p in (config_dir,state_dir,vault_dir,bin_dir,service_dir,source_dir,tunnel_bin,key_file)]
    paths = [config,state,vault,bins,services,source,tunnel,key,PROJECT]
    if any(".." in p.parts or any(c in str(p) for c in '\n\r"%\\') for p in paths):
        raise ValueError("unsupported_path")
    # Independent trees: no archive, production state, config, or source overlap.
    protected = (config,state,vault,source,bins,services)
    for n,left in enumerate(protected):
        for right in protected[n+1:]:
            if left == right or left in right.parents or right in left.parents:
                raise ValueError("conflicting_directories")
    for private in (config,state,vault):
        if private == PROJECT or private in PROJECT.parents or PROJECT in private.parents:
            raise ValueError("private_directory_overlaps_source")
    # Existing state or archives are deliberately not migrated by this installer.
    if not check_only and any(p.exists() or p.is_symlink() for p in (state,vault)):
        raise ValueError("existing_state_or_archive")
    wrapper = bins / NAME
    bridge_config = config / "bridge.json"
    profile = config / "tunnel.yaml"
    service = services / (f"{LABEL}.plist" if host_os == "Darwin" else f"{NAME}.service")
    targets = (wrapper, bridge_config, profile, service)
    if key in targets or (not check_only and any(p.exists() or p.is_symlink() for p in targets)):
        raise ValueError("target_exists")
    if key == vault or vault in key.parents or key == state or state in key.parents:
        raise ValueError("key_overlaps_archive_or_state")
    if not tunnel.is_file() or not os.access(tunnel,os.X_OK) or not (source / '.venv/bin/python').is_file():
        raise ValueError("missing_program")
    if not (source / 'uv.lock').is_file() or not (PROJECT / 'vault_runtime.py').is_file():
        raise ValueError("missing_runtime")
    for value in (proxy,callback_proxy):
        if value is not None and (not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}",value) or not 1<=int(value.rsplit(':',1)[1])<=65535):
            raise ValueError("invalid_proxy")
    if callback_dns not in (None,"system","google"):
        raise ValueError("invalid_callback_dns")
    helpers=audited_helpers(source)
    key_ready=helpers.validate_secret_file(key,missing_ok=True)
    dirs={bins:False,services:False,config:True,state:True,vault:True}
    for p,private in dirs.items(): helpers.validate_directory(p,private)
    py=source / '.venv/bin/python'
    # Wrapper remains the familiar upstream CLI for status, login and resume.
    # Only the service command invokes our combined SDK.
    wrapper_text='#!/bin/sh\ncd '+shlex.quote(str(source))+' || exit 1\nexec '+shlex.quote(str(py))+' -B -m wechat_dot_bridge "$@"\n'
    bridge={"state_dir":str(state),"callback_hosts":[]}
    if callback_proxy: bridge["callback_proxy"]=callback_proxy
    if callback_dns: bridge["callback_dns"]=callback_dns
    command=shlex.join([str(py),'-B',str(PROJECT/'vault_runtime.py'),'--upstream-dir',str(source),'--config',str(bridge_config),'--vault-dir',str(vault),'--enable-vault'])
    # YAML only has one main channel; key is a local file reference, not its value.
    yaml='config_version: 1\ncontrol_plane:\n  base_url: "https://api.openai.com"\n  tunnel_id: '+json.dumps(tunnel_id)+'\n  api_key: '+json.dumps('file:'+str(key))+'\n'
    if proxy: yaml+='  http_proxy: '+json.dumps(proxy)+'\n'
    yaml+='health:\n  listen_addr: "127.0.0.1:0"\n  url_file: '+json.dumps(str(state/'health.url'))+'\nadmin_ui:\n  open_browser: false\nlog:\n  level: warn\n  format: json\nmcp:\n  commands:\n    - channel: main\n      command: '+json.dumps(command)+'\n'
    if host_os=='Darwin':
        service_text=plistlib.dumps({"Label":LABEL,"ProgramArguments":[str(tunnel),'run','--profile-file',str(profile)],"WorkingDirectory":str(source),"RunAtLoad":bool(run_at_login),"KeepAlive":{"SuccessfulExit":False},"ThrottleInterval":10,"Umask":0o077,"StandardOutPath":"/dev/null","StandardErrorPath":"/dev/null","EnvironmentVariables":{"PATH":"/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"}}).decode()
    else:
        service_text='[Unit]\nDescription=Private WeChat GPT Bridge and Vault\nAfter=network-online.target\nWants=network-online.target\n[Service]\nType=simple\nExecStart="'+str(tunnel)+'" run --profile-file "'+str(profile)+'"\nWorkingDirectory="'+str(source)+'"\nUMask=0077\nRestart=on-failure\nRestartSec=10\nKillMode=control-group\nTimeoutStopSec=45\nNoNewPrivileges=true\nPrivateTmp=true\nStandardOutput=null\nStandardError=null\n[Install]\nWantedBy=default.target\n'
    specs = ((wrapper,wrapper_text,0o755),(bridge_config,json.dumps(bridge,indent=2)+'\n',0o600),
             (profile,yaml,0o600),(service,service_text,0o600))
    expected_tools = UPSTREAM_TOOL_COUNT + len(TOOLS)
    if check_only:
        # Pre-start only: no database, account, runtime process, or live service inspection.
        # No directory or file creation, key contents, paths, IDs or QR in report.
        checks = {"empty_state":state.is_dir() and not any(state.iterdir()),
                  "empty_archive":vault.is_dir() and not any(vault.iterdir()),
                  "key_ready":key_ready}
        for name,(path,body,mode) in zip(("wrapper","bridge_config","tunnel_profile","service"),specs):
            checks[name] = _check_fresh_file(path,body,mode)
        return {"phase":"fresh_pre_start_only","ready_for_start":all(checks.values()),
                "checks":checks,"mcp_channels":1,"expected_tools":expected_tools,
                "live_connection_verified":False}
    created_dirs,created_files=[],[]
    try:
        for path,private in dirs.items(): helpers.create_directory(path,private,created_dirs)
        for path,body,mode in specs:
            created_files.append((path,helpers.new_file(path,body,mode)))
    except BaseException:
        for path,identity in reversed(created_files): helpers.remove_created(path,identity)
        for path,identity in reversed(created_dirs): helpers.remove_created(path,identity,directory=True)
        raise
    return {"bridge_config":str(bridge_config),"tunnel_config":str(profile),"service":str(service),"wrapper":str(wrapper),"vault_directory":str(vault),"host_os":host_os,"key_ready":key_ready,"mcp_channels":1,"expected_tools":expected_tools,"started":False,"bound":False}


def main():
    host=platform.system()
    p=argparse.ArgumentParser(description=__doc__)
    home=Path.home()
    p.add_argument('--config-dir',default=home/'.config'/NAME)
    p.add_argument('--state-dir',default=home/'.local/share'/NAME)
    p.add_argument('--vault-dir',required=True,help='owner-selected private persistent archive directory')
    p.add_argument('--bin-dir',default=home/'.local/bin')
    p.add_argument('--service-dir',default=home/('Library/LaunchAgents' if host=='Darwin' else '.config/systemd/user'))
    p.add_argument('--source-dir',default=PROJECT/'bridge-runtime')
    p.add_argument('--tunnel-bin',required=True)
    p.add_argument('--tunnel-id',required=True)
    p.add_argument('--key-file',required=True)
    p.add_argument('--proxy'); p.add_argument('--callback-proxy'); p.add_argument('--callback-dns',choices=['system','google'])
    p.add_argument('--run-at-login',action='store_true')
    p.add_argument('--check-only',action='store_true',help='validate a fresh generated bundle using the same arguments; never start or repair')
    p.add_argument('--enable-vault',action='store_true',required=True,help='explicit opt-in to archive tools; each save still requires consent')
    args=vars(p.parse_args());args.pop('enable_vault');os.umask(0o077)
    try:
        result=prepare_bundle(**args,host_os=host)
        print(json.dumps(result))
        return 2 if args["check_only"] and not result["ready_for_start"] else 0
    except Exception:
        print(json.dumps({"error":"bundle_install_failed","hint":"Check private directory separation, pinned dependencies, tunnel executable, permissions and pre-existing installation. No service started."}),file=sys.stderr)
        return 2


if __name__=='__main__': raise SystemExit(main())
