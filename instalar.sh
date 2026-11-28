#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "Falta o Python 3: sudo apt install python3"; exit 1; }
command -v ffmpeg >/dev/null || { echo "Falta o ffmpeg: sudo apt install ffmpeg"; exit 1; }
command -v edge-tts >/dev/null || [ -x "$HOME/.local/bin/edge-tts" ] || { echo "Falta o edge-tts: pipx install edge-tts"; exit 1; }

mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/dublagem-udemy.service" <<EOF
[Unit]
Description=Dublagem pt-BR ao vivo (servidor local da extensão)
StartLimitIntervalSec=60
StartLimitBurst=5

[Service]
ExecStart="$PY" "$DIR/servidor.py"
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable dublagem-udemy.service
systemctl --user restart dublagem-udemy.service
sleep 1
if systemctl --user is-active --quiet dublagem-udemy.service; then
  echo "Servidor da dublagem rodando em http://127.0.0.1:47231"
  echo "Agora carregue a pasta $DIR/extensao em chrome://extensions (Carregar sem compactação)."
else
  echo "O servidor não subiu. Veja o motivo com: journalctl --user -u dublagem-udemy -n 50"
  exit 1
fi
