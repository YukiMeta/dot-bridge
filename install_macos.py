#!/usr/bin/env python3
"""Prepare a new macOS LaunchAgent and private config. Never loads a service.

Adapted from cd233ljx/wechat-dot-bridge scripts/install_local.py (MIT;
copyright cd233, see UPSTREAM-MIT.txt). Project-specific changes follow LICENSE.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import re
import shlex
import subprocess
import sys

from prepare_runtime import REVISION, UPSTREAM

LABEL = "com.wechat-dot-bridge"
HELPER_SHA256 = "6e3654788f8b9b36f78151512e10e0805310ae6421f9a4328ec1412e32f55597"


def audited_helpers(source_dir):
    """Load the exact MIT helper from the reviewed pinned upstream, not ambient Python paths."""
    source_dir = Path(source_dir).absolute()
    origin = subprocess.check_output(["git", "-C", str(source_dir), "remote", "get-url", "origin"], text=True).strip()
    head = subprocess.check_output(["git", "-C", str(source_dir), "rev-parse", "HEAD"], text=True).strip()
    if origin != UPSTREAM or head != REVISION:
        raise ValueError("source_revision_mismatch")
    if subprocess.check_output(["git", "-C", str(source_dir), "status", "--porcelain", "--untracked-files=all"], text=True).strip():
        raise ValueError("source_modified")
    helper = source_dir / "scripts/install_local.py"
    if helper.is_symlink() or hashlib.sha256(helper.read_bytes()).hexdigest() != HELPER_SHA256:
        raise ValueError("helper_checksum_mismatch")
    spec = importlib.util.spec_from_file_location("_pinned_bridge_install_helper", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def prepare_macos(config_dir, state_dir, bin_dir, plist_dir, source_dir,
                  tunnel_bin, tunnel_id, key_file, proxy=None, callback_proxy=None,
                  callback_dns=None, run_at_login=False):
    if not re.fullmatch(r"tunnel_[0-9a-f]{32}", tunnel_id):
        raise ValueError("invalid_tunnel_id")
    paths = [Path(p).absolute() for p in
             (config_dir, state_dir, bin_dir, plist_dir, source_dir, tunnel_bin, key_file)]
    config_dir, state_dir, bin_dir, plist_dir, source_dir, tunnel_bin, key_file = paths
    if any(".." in p.parts or any(c in str(p) for c in '\n\r"%\\') for p in paths):
        raise ValueError("unsupported_path")
    if len({config_dir, state_dir, bin_dir, plist_dir}) != 4:
        raise ValueError("conflicting_directories")
    wrapper = bin_dir / "wechat-dot-bridge"
    plist_path = plist_dir / f"{LABEL}.plist"
    bridge_config = config_dir / "bridge.json"
    tunnel_config = config_dir / "tunnel.yaml"
    targets = (wrapper, bridge_config, tunnel_config, plist_path)
    directories = {bin_dir: False, plist_dir: False, config_dir: True, state_dir: True}
    if key_file in targets or any(target == directory or target in directory.parents
                                  for target in targets for directory in directories):
        raise ValueError("conflicting_paths")
    # Never reuse pre-existing wrappers/config; an attacker or old installation
    # could otherwise supply a different program, tunnel, or data directory.
    if any(path.exists() or path.is_symlink() for path in targets):
        raise ValueError("target_exists")
    if not (source_dir / "wechat_dot_bridge/__main__.py").is_file() or not tunnel_bin.is_file():
        raise ValueError("missing_program")
    runtime_python = source_dir / ".venv/bin/python"
    if not (source_dir / "uv.lock").is_file() or not runtime_python.is_file():
        raise ValueError("locked_runtime_missing")
    for value in (proxy, callback_proxy):
        if value is not None and (not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", value)
                                  or not 1 <= int(value.rsplit(":", 1)[1]) <= 65535):
            raise ValueError("invalid_proxy")
    if callback_dns is not None and callback_dns not in {"system", "google"}:
        raise ValueError("invalid_callback_dns")

    helpers = audited_helpers(source_dir)
    key_ready = helpers.validate_secret_file(key_file, missing_ok=True)
    for path, private in directories.items():
        helpers.validate_directory(path, private)

    wrapper_text = ("#!/bin/sh\ncd " + shlex.quote(str(source_dir)) + " || exit 1\nexec "
                    + shlex.quote(str(runtime_python)) + ' -m wechat_dot_bridge "$@"\n')
    bridge_obj = {"state_dir": str(state_dir), "callback_hosts": []}
    if callback_proxy:
        bridge_obj["callback_proxy"] = callback_proxy
    if callback_dns:
        bridge_obj["callback_dns"] = callback_dns
    config_text = json.dumps(bridge_obj, indent=2) + "\n"
    command = shlex.join([str(wrapper), "--config", str(bridge_config), "serve"])
    yaml_text = ('config_version: 1\ncontrol_plane:\n  base_url: "https://api.openai.com"\n  tunnel_id: '
                 + json.dumps(tunnel_id) + "\n  api_key: " + json.dumps("file:" + str(key_file)) + "\n")
    if proxy:
        yaml_text += "  http_proxy: " + json.dumps(proxy) + "\n"
    yaml_text += ('health:\n  listen_addr: "127.0.0.1:0"\n  url_file: '
                  + json.dumps(str(state_dir / "health.url"))
                  + '\nadmin_ui:\n  open_browser: false\nlog:\n  level: warn\n  format: json\n'
                  'mcp:\n  commands:\n    - channel: main\n      command: '
                  + json.dumps(command) + "\n")
    plist_obj = {
        "Label": LABEL,
        "ProgramArguments": [str(tunnel_bin), "run", "--profile-file", str(tunnel_config)],
        "WorkingDirectory": str(source_dir), "Umask": 0o077,
        "RunAtLoad": bool(run_at_login), "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 10, "StandardOutPath": "/dev/null", "StandardErrorPath": "/dev/null",
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"},
    }
    plist_text = plistlib.dumps(plist_obj, fmt=plistlib.FMT_XML).decode("utf-8")
    created_directories, created_files = [], []
    try:
        for path, private in directories.items():
            helpers.create_directory(path, private, created_directories)
        for path, text, mode in ((wrapper, wrapper_text, 0o755), (bridge_config, config_text, 0o600),
                                 (tunnel_config, yaml_text, 0o600), (plist_path, plist_text, 0o600)):
            created_files.append((path, helpers.new_file(path, text, mode)))
    except BaseException:
        for path, identity in reversed(created_files):
            helpers.remove_created(path, identity)
        for path, identity in reversed(created_directories):
            helpers.remove_created(path, identity, directory=True)
        raise
    return {"bridge_config": str(bridge_config), "tunnel_config": str(tunnel_config),
            "plist": str(plist_path), "label": LABEL, "key_ready": key_ready,
            "run_at_login": bool(run_at_login), "loaded": False, "started": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-dir", default=str(Path.home() / ".config/wechat-dot-bridge"))
    parser.add_argument("--state-dir", default=str(Path.home() / ".local/share/wechat-dot-bridge"))
    parser.add_argument("--bin-dir", default=str(Path.home() / ".local/bin"))
    parser.add_argument("--plist-dir", default=str(Path.home() / "Library/LaunchAgents"))
    parser.add_argument("--source-dir", default=str(Path(__file__).absolute().parent / "bridge-runtime"))
    parser.add_argument("--tunnel-bin", required=True)
    parser.add_argument("--tunnel-id", required=True)
    parser.add_argument("--key-file", required=True)
    parser.add_argument("--proxy")
    parser.add_argument("--callback-proxy")
    parser.add_argument("--callback-dns", choices=["system", "google"])
    parser.add_argument("--run-at-login", action="store_true", help="opt into RunAtLoad, never loads launchd")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("macOS only; use RUNTIME.md Linux instructions on other hosts")
    os.umask(0o077)
    try:
        print(json.dumps(prepare_macos(**vars(args))))
        return 0
    except Exception:
        print(json.dumps({"error": "macos_install_failed",
                          "hint": "Check source revision, paths, file permissions, and existing installation. No existing files are overwritten."}),
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
