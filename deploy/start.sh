#!/bin/sh
set -eu
cd "$HOME/ipo"
test -f artifacts/models/direction.joblib
test -f data/processed/train_enriched.csv
test -f "$HOME/ipo-auth.env"
sudo docker network inspect ipo-private >/dev/null 2>&1 || sudo docker network create ipo-private
test -f "$HOME/ipo-runtime.env"
sudo docker run --env-file "$HOME/ipo-runtime.env" -d --restart unless-stopped --name ipo-api --network ipo-private \
  --user "$(id -u):$(id -g)" --memory=6g --pids-limit=256 --cap-drop=ALL \
  --security-opt=no-new-privileges --read-only --tmpfs /tmp:rw,size=512m \
  -v "$PWD/data:/app/data:ro" -v "$PWD/data/raw/daywise:/app/data/raw/daywise" \
  -v "$PWD/artifacts:/app/artifacts" ipo-intelligence
sudo docker run -d --restart unless-stopped --name ipo-https --network ipo-private \
  --env-file "$HOME/ipo-auth.env" -p 80:80 -p 443:443 \
  -v "$PWD/deploy/Caddyfile:/etc/caddy/Caddyfile:ro" \
  -v ipo-tls:/data -v ipo-config:/config caddy:2
