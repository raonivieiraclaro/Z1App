#!/usr/bin/env bash
set -euo pipefail
id="${1:-z1-blogger-$(openssl rand -hex 5)}"
echo "Projeto: $id"
if gcloud projects describe "$id" >/dev/null 2>&1; then
  [[ "$(gcloud projects describe "$id" --format='value(name)')" == 'Z1 Blogger Automacao' ]] || exit 1
else
  gcloud projects create "$id" --name='Z1 Blogger Automacao'
fi
gcloud services enable serviceusage.googleapis.com blogger.googleapis.com --project="$id"
gcloud services list --enabled --project="$id" --format='value(config.name)' | grep -Fx blogger.googleapis.com
echo "https://console.cloud.google.com/auth/overview?project=$id"
echo "https://console.cloud.google.com/auth/clients?project=$id"
