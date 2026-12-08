#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"
mkdir -p .local
docker build --target frontend --build-arg APP_VERSION=v1 -t yourrepo/flask-counter:v1 app
docker build --target frontend --build-arg APP_VERSION=v2 -t yourrepo/flask-counter:v2 app
docker build --target payment -t yourrepo/payment-stub:v1 app
docker build --target broken -t yourrepo/flask-counter:v3-broken app
docker pull redis:7-alpine
docker image save yourrepo/flask-counter:v1 yourrepo/flask-counter:v2 \
  yourrepo/payment-stub:v1 yourrepo/flask-counter:v3-broken redis:7-alpine > .local/images.tar
