#!/usr/bin/env bash
# Project-specific macOS lifecycle adapter; no binding, no automatic restart of a loaded service.
set -euo pipefail
LABEL="com.wechat-dot-bridge"
SERVICE="gui/$(id -u)/${LABEL}"
PLIST="${BRIDGE_PLIST:-$HOME/Library/LaunchAgents/${LABEL}.plist}"
CONFIG_DIR="${BRIDGE_CONFIG_DIR:-$HOME/.config/wechat-dot-bridge}"
STATE_DIR="${BRIDGE_STATE_DIR:-$HOME/.local/share/wechat-dot-bridge}"
KEY_FILE="${BRIDGE_KEY_FILE:-$CONFIG_DIR/tunnel-runtime-key}"
WRAPPER="${BRIDGE_WRAPPER:-$HOME/.local/bin/wechat-dot-bridge}"
SOURCE_DIR="${BRIDGE_SOURCE_DIR:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/bridge-runtime}"

if [[ "$(uname -s)" != Darwin ]]; then
  echo "macOS only; Linux uses systemd (see RUNTIME.md)" >&2
  exit 2
fi

start() {
  if launchctl print "$SERVICE" >/dev/null 2>&1; then
    echo "Already loaded; will not forcibly restart."
  else
    launchctl bootstrap "gui/$(id -u)" "$PLIST"
  fi
  # kickstart without -k does not kill a running service.
  launchctl kickstart "$SERVICE"
}
stop() {
  if launchctl print "$SERVICE" >/dev/null 2>&1; then
    launchctl bootout "$SERVICE"
  else
    echo "Not loaded"
  fi
}
status() {
  local output
  if ! output="$(launchctl print "$SERVICE" 2>/dev/null)"; then
    echo "Not loaded" >&2
    return 1
  fi
  printf '%s\n' "$output" | grep -E 'state =|pid =|last exit code' || :
  cd -- "$SOURCE_DIR"
  "${SOURCE_DIR}/.venv/bin/python" scripts/check_runtime.py --key-file "$KEY_FILE" \
    --state-dir "$STATE_DIR" --config "$CONFIG_DIR/bridge.json" --command "$WRAPPER"
}

case "${1:-status}" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) status ;;
  *) echo "Usage: $0 {start|stop|restart|status}" >&2; exit 1 ;;
esac
