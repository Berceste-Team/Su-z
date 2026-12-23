#!/usr/bin/env bash
# Run once on the UNO Q, after deploy.sh, as the user who owns the App.
# Starts the App at boot and runs app.keepalive every 2 minutes. Can be run again.
#   Look:   journalctl --user -u suiz-keepalive.service
#   Remove: systemctl --user disable --now suiz-keepalive.timer
#           arduino-app-cli properties set default none
set -euo pipefail

app_dir="$HOME/ArduinoApps/suiz"
if [[ ! -f "$app_dir/python/app/keepalive.py" ]]; then
    echo "$app_dir/python/app/keepalive.py is missing; run scripts/deploy.sh first." >&2
    exit 1
fi
cli="$(command -v arduino-app-cli)"
python="$(command -v python3)"
user="$(id -un)"
units="$HOME/.config/systemd/user"
mkdir -p "$units"

cat > "$units/suiz-keepalive.service" <<UNIT
[Unit]
Description=Restart the SuIz App if no reading arrives

[Service]
Type=oneshot
WorkingDirectory=$app_dir/python
ExecStart=$python -m app.keepalive --app-dir $app_dir --cli $cli
TimeoutStartSec=10min
UNIT

cat > "$units/suiz-keepalive.timer" <<UNIT
[Unit]
Description=Check the SuIz App every 2 minutes

[Timer]
OnActiveSec=1min
OnUnitActiveSec=2min

[Install]
WantedBy=timers.target
UNIT

"$cli" properties set default user:suiz
systemctl --user daemon-reload
systemctl --user enable --now suiz-keepalive.timer

# Without lingering, user timers run only while someone is logged in. Needed even
# if it is already on: "app start" turns it on and "app stop" off again, unless
# someone else enabled it since.
if ! loginctl enable-linger "$user" || [[ "$(loginctl show-user "$user" --property=Linger --value)" != yes ]]; then
    echo "The timer stops at logout. Run once: sudo loginctl enable-linger $user" >&2
    exit 1
fi
# One check now, so that a missing database or permission shows here.
if ! systemctl --user start suiz-keepalive.service; then
    echo "The check failed: journalctl --user -u suiz-keepalive.service" >&2
    exit 1
fi
echo "Keepalive installed: the App starts at boot and is checked every 2 minutes."
