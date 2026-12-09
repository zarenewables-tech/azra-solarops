#!/usr/bin/env bash
# Read-only checks of a running pilot deployment from the outside (ADR 0021).
#
#   ./infra/deployment/smoke-test.sh solarops.example.com
#
# Safe to run any time: it changes nothing. CI runs it against a local deployment with
# AZRA_SMOKE_INSECURE=1 (Caddy's internal certificate for "localhost").
set -euo pipefail

domain=${1:?usage: smoke-test.sh <domain>}
curl_opts=(--fail --silent --show-error --max-time 15)
if [[ "${AZRA_SMOKE_INSECURE:-}" == "1" ]]; then
  curl_opts+=(--insecure)
fi
base="https://$domain"

echo "-- HTTPS answers and the API is ready (database, Redis, ClamAV)"
ready=$(curl "${curl_opts[@]}" "$base/api/v1/health/ready")
echo "$ready"
python3 -c "import json,sys; r=json.loads(sys.argv[1]); assert r['status']=='ok', r; \
names={c['name'] for c in r['checks']}; assert {'postgres','redis','clamav'} <= names, names" "$ready"

echo "-- Plain HTTP redirects to HTTPS"
code=$(curl --silent --output /dev/null --write-out '%{http_code}' --max-time 15 "http://$domain/")
[[ "$code" == "301" || "$code" == "308" ]] || { echo "expected a redirect, got $code"; exit 1; }

echo "-- Security headers on the app and the API"
for path in / /api/v1/health; do
  headers=$(curl "${curl_opts[@]}" --output /dev/null --dump-header - "$base$path")
  for h in strict-transport-security content-security-policy x-content-type-options \
    x-frame-options referrer-policy permissions-policy; do
    echo "$headers" | grep -qi "^$h:" || { echo "missing $h on $path"; exit 1; }
  done
  if echo "$headers" | grep -qi '^server:'; then
    echo "server header present on $path"; exit 1
  fi
done

echo "-- API documentation is switched off"
probe_opts=(--silent --max-time 15)
[[ "${AZRA_SMOKE_INSECURE:-}" == "1" ]] && probe_opts+=(--insecure)
code=$(curl "${probe_opts[@]}" --output /dev/null --write-out '%{http_code}' "$base/api/docs")
[[ "$code" == "404" ]] || { echo "expected /api/docs to be 404, got $code"; exit 1; }

echo "Smoke test passed for $domain"
