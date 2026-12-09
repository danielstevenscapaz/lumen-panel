#!/bin/bash
# Lumen Panel theme hook: set device lighting to the Omarchy theme's colours.
# Install with: make hook   (or: omarchy hook install theme-set <this file>)
#   theme-set.d runs it after every theme change (theme name as $1)
#   post-boot.d can call it with no arguments right after login
#   --foreground applies now and reports what it did
set -u

FOREGROUND=0
for arg in "$@"; do
  case $arg in --foreground) FOREGROUND=1 ;; esac
done

export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path:${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bus}"
PANEL="${HOME}/.local/bin/lumen-panel"

wait_for_daemon() {
  # The openrazer daemon starts with the session; right after boot it may
  # still be coming up. Wait quietly rather than failing.
  for _ in $(seq 1 60); do
    gdbus call --session --dest org.razer --object-path /org/razer \
      --method razer.daemon.version >/dev/null 2>&1 && return 0
    sleep 1
  done
}

if (( FOREGROUND )); then
  wait_for_daemon
  exec "$PANEL" --apply-theme
else
  ( wait_for_daemon; exec "$PANEL" --apply-theme ) >/dev/null 2>&1 &
fi
