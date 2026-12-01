#!/bin/bash
# Follow the service log on the Pi. Press Ctrl+C to stop watching
# (the program on the Pi keeps running).
set -euo pipefail
cd "$(dirname "$0")"

# The Pi's login (PI=user@host) lives in pi.conf, which is not in git.
[ -f pi.conf ] || { echo "No pi.conf. Copy pi.conf.example to pi.conf and edit it."; exit 1; }
source ./pi.conf
ssh -t "$PI" 'journalctl -u nowplaying -f'
