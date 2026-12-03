#!/bin/bash
# Copy the program files to the Pi, restart the service, show the last log lines.
# Only the files named in FILES are copied, so config.json and settings.json
# on the Pi are never touched.
set -euo pipefail
cd "$(dirname "$0")"

# The Pi's login (PI=user@host) lives in pi.conf, which is not in git.
[ -f pi.conf ] || { echo "No pi.conf. Copy pi.conf.example to pi.conf and edit it."; exit 1; }
source ./pi.conf
PYTHON=(nowplaying.py spotify_auth.py test_panel.py)
FILES=("${PYTHON[@]}" fund_dog.json)

# A syntax error would leave the service restarting forever, so stop here instead.
python3 -m py_compile "${PYTHON[@]}"
python3 -m json.tool fund_dog.json > /dev/null

# nowplaying/ is the folder of that name in the Pi user's home.
scp "${FILES[@]}" "$PI:nowplaying/"
# -t gives sudo a terminal in case it asks for a password. The sleep lets the
# program start so its first log lines show up.
ssh -t "$PI" 'sudo systemctl restart nowplaying && sleep 3 && journalctl -u nowplaying -n 20 --no-pager'
