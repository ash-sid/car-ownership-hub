#!/bin/sh
# Loads the two Accord recalls the browser tests expect into a running e2e stack.
set -e
cd "$(dirname "$0")/../../.."
compose="docker compose -f docker-compose.yml -f web/e2e/compose.e2e.yml${COMPOSE_PROJECT_NAME:+ -p $COMPOSE_PROJECT_NAME}"
$compose cp web/e2e/stack/nhtsa_recalls.txt api:/tmp/nhtsa_recalls.txt
$compose exec -T api python -m carhub.pipeline nhtsa-recalls --file /tmp/nhtsa_recalls.txt
