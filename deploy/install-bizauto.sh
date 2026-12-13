#!/usr/bin/env bash
# AI Business Automation pilot: installs the free self-hosted n8n (Docker, reachable ONLY from this server) and the
# headless browser that records its screen. Idempotent. Costs nothing.
#   sudo bash /root/glivarao-src/deploy/install-bizauto.sh
set -euo pipefail
APP=/opt/glivarao/app
DATA=/opt/glivarao/n8n
SECRETS=$APP/secrets/n8n_owner.json
NAME=glivarao-n8n
IMAGE="${N8N_IMAGE:-docker.n8n.io/n8nio/n8n:2}"   # stays on n8n 2.x (3.x changed defaults on 2026-12-01)
PY="sudo -u glivarao $APP/.venv/bin/python"

echo "==> docker"
command -v docker >/dev/null || { apt-get update -q && apt-get install -y -q docker.io; }
systemctl enable --now docker >/dev/null 2>&1 || true

echo "==> n8n container (127.0.0.1:5678 only, never public)"
mkdir -p "$DATA" && chown -R 1000:1000 "$DATA"
if ! docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  docker run -d --name "$NAME" --restart unless-stopped -p 127.0.0.1:5678:5678 \
    -v "$DATA":/home/node/.n8n \
    -e N8N_SECURE_COOKIE=false -e GENERIC_TIMEZONE=America/New_York -e TZ=America/New_York \
    -e N8N_DIAGNOSTICS_ENABLED=false -e N8N_PERSONALIZATION_ENABLED=false \
    -e N8N_VERSION_NOTIFICATIONS_ENABLED=false -e N8N_HIRING_BANNER_ENABLED=false \
    -e N8N_TEMPLATES_ENABLED=false "$IMAGE" >/dev/null
fi
docker start "$NAME" >/dev/null
echo -n "   waiting for n8n"
for i in $(seq 1 90); do
  curl -fs http://127.0.0.1:5678/healthz >/dev/null 2>&1 && break
  echo -n "."; sleep 2
done
echo
curl -fs http://127.0.0.1:5678/healthz >/dev/null || { echo "n8n did not start: docker logs $NAME | tail -30"; exit 1; }
echo "   n8n version: $(docker exec "$NAME" n8n --version 2>/dev/null || echo '?')"

echo "==> n8n owner account (random password, kept in secrets/, owner-only)"
if [ ! -s "$SECRETS" ]; then
  PASS="Glv$(openssl rand -hex 10)9A"
  EMAIL="demo-owner@example.com"
  CODE=$(curl -s -o /tmp/n8n_setup.out -w '%{http_code}' -X POST http://127.0.0.1:5678/rest/owner/setup \
    -H 'Content-Type: application/json' \
    -d "{\"email\":\"$EMAIL\",\"firstName\":\"Demo\",\"lastName\":\"Owner\",\"password\":\"$PASS\"}")
  if [ "$CODE" != "200" ]; then
    echo "   owner setup answered HTTP $CODE (it may already exist): $(head -c 200 /tmp/n8n_setup.out)"
  fi
  umask 077
  printf '{"email":"%s","password":"%s"}\n' "$EMAIL" "$PASS" > "$SECRETS"
  chown glivarao:glivarao "$SECRETS"; chmod 600 "$SECRETS"
  rm -f /tmp/n8n_setup.out
fi

echo "==> demo workflow + OpenRouter credential (the key is stored inside n8n, never shown on screen)"
TMP=$(mktemp -d); chown glivarao "$TMP"
cd "$APP"
$PY -m glivarao bizauto-n8n-files --out "$TMP"
docker cp "$TMP/credentials.json" "$NAME":/tmp/credentials.json
docker cp "$TMP/workflow.json" "$NAME":/tmp/workflow.json
docker exec -u 0 "$NAME" chown node /tmp/credentials.json /tmp/workflow.json
docker exec -u node "$NAME" n8n import:credentials --input=/tmp/credentials.json
docker exec -u node "$NAME" n8n import:workflow --input=/tmp/workflow.json
docker exec -u 0 "$NAME" rm -f /tmp/credentials.json /tmp/workflow.json
rm -rf "$TMP"

echo "==> headless browser for screen recording (Playwright + Chromium)"
sudo -u glivarao "$APP/.venv/bin/pip" install -q playwright
"$APP/.venv/bin/python" -m playwright install-deps chromium >/dev/null
sudo -u glivarao HOME=/opt/glivarao "$APP/.venv/bin/python" -m playwright install chromium >/dev/null
command -v tesseract >/dev/null || apt-get install -y -q tesseract-ocr >/dev/null || true

echo "OK: n8n runs at 127.0.0.1:5678 (server only). Next: record the demo:"
echo "  cd $APP && sudo -u glivarao .venv/bin/python -m glivarao bizauto-record"
