#!/bin/sh
# Picks the HTTPS config when the certificate exists, else HTTP-only (docs/spec.md, TLS bootstrap).
set -eu

cert="/etc/letsencrypt/live/${PUBLIC_HOST:-none}/fullchain.pem"
if [ -n "${PUBLIC_HOST:-}" ] && [ -f "$cert" ]; then
    template=https
else
    template=http
fi
echo "compass-nginx: using the ${template} config"

# Substitute only PUBLIC_HOST, so nginx's own $variables are left alone.
envsubst '${PUBLIC_HOST}' < "/etc/nginx/compass/${template}.conf.template" \
    > /etc/nginx/conf.d/compass.conf

# Reload every 12 h to pick up a certificate renewed by certbot.
( while sleep 43200; do nginx -s reload; done ) &

exec nginx -g 'daemon off;'
