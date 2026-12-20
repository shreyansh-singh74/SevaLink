#!/usr/bin/env bash
# Package only public assets for an Amplify Hosting manual deployment.
set -euo pipefail
cd "$(dirname "$0")"
: "${VITE_API_BASE:?Set the API Gateway REST endpoint including /Prod}"
release=$(mktemp -d)
export VITE_API_BASE VITE_PUBLIC_SITE=true
npm run build -- --outDir "$release/site"
mkdir "$release/site/architecture"
cp ../../docs/architecture/{index.html,SevaLink-AWS.svg} "$release/site/architecture/"
(cd "$release/site" && zip -qr ../sevalink.zip .)
echo "$release/sevalink.zip"
