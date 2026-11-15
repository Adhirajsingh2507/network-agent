#!/usr/bin/env bash
# Install the daily timer + API service as systemd --user units. Safe to re-run.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UNITS="$HOME/.config/systemd/user"
EXE="$ROOT/.venv/bin/network-agent"
# systemd has a minimal PATH; claude, git and google-chrome must be findable.
RUN_PATH="$(dirname "$(command -v claude)"):$(dirname "$(command -v git)"):$(dirname "$(command -v google-chrome)"):/usr/local/bin:/usr/bin:/bin"

[ -x "$EXE" ] || { echo "Missing $EXE. Run: uv venv .venv && uv pip install --python .venv/bin/python -e ."; exit 1; }
[ -f "$ROOT/.env" ] || { echo "Missing $ROOT/.env (copy .env.example)"; exit 1; }
mkdir -p "$UNITS"

cat > "$UNITS/network-agent-run.service" <<EOF
[Unit]
Description=network-agent daily outreach run
After=network-online.target

[Service]
Type=oneshot
WorkingDirectory=$ROOT
Environment=PATH=$RUN_PATH
ExecStart=$EXE run
TimeoutStartSec=75min
EOF

cat > "$UNITS/network-agent-run.timer" <<EOF
[Unit]
Description=network-agent daily run at 09:00 (catches up after the laptop was off or asleep)

[Timer]
OnCalendar=*-*-* 09:00:00
Persistent=true
RandomizedDelaySec=2min

[Install]
WantedBy=timers.target
EOF

cat > "$UNITS/network-agent-api.service" <<EOF
[Unit]
Description=network-agent API for the Android app (localhost; exposed via tailscale serve)
After=network-online.target

[Service]
WorkingDirectory=$ROOT
Environment=PATH=$RUN_PATH
ExecStart=$EXE serve --host 127.0.0.1 --port 8787
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now network-agent-run.timer network-agent-api.service
loginctl enable-linger "$USER" 2>/dev/null || echo "note: could not enable linger (services run only while you are logged in)"

if command -v tailscale >/dev/null; then
  tailscale serve --bg --https=443 http://127.0.0.1:8787 && tailscale serve status
else
  echo "Tailscale not installed yet: see README step 5."
fi
systemctl --user list-timers network-agent-run.timer --no-pager
echo "Installed. Logs: journalctl --user -u network-agent-run -u network-agent-api -f"
