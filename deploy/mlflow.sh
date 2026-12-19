#!/bin/sh
# Private tracking service. No application secrets, public port or artifact uploads.
set -eu
sudo docker network inspect ipo-private >/dev/null 2>&1 || sudo docker network create ipo-private
install -d -m 700 "$HOME/ipo-mlflow"
sudo docker run -d --name ipo-mlflow --restart unless-stopped --network ipo-private \
  -p 127.0.0.1:5000:5000 --user "$(id -u):$(id -g)" --memory=1g --cpus=0.75 \
  --cap-drop ALL --security-opt=no-new-privileges --read-only --tmpfs /tmp:rw,size=192m \
  -e HOME=/tmp -e MLFLOW_DISABLE_TELEMETRY=true -e OPENBLAS_NUM_THREADS=1 \
  -e MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false \
  -v "$HOME/ipo-mlflow:/tracking" -w /tracking \
  ghcr.io/mlflow/mlflow:v3.18.2@sha256:fd627a926b12cc242fa12617b5709dfe3b272a842b85ede1d7117a3edd4ee5e7 \
  mlflow server --host 0.0.0.0 --port 5000 --workers 1 --no-serve-artifacts \
  --backend-store-uri sqlite:////tracking/mlflow.db --default-artifact-root /tracking/artifacts \
  --allowed-hosts 'ipo-mlflow:5000,localhost:*,127.0.0.1:*'
