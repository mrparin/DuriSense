#!/bin/sh
# Chooses the certificate of the web page: Let's Encrypt when DURISENSE_ACME_EMAIL is set, else the files in
# the folder `certificates`, else one made here, which browsers warn about.
set -eu
out=/etc/nginx/certificate
own=/certificates
state=/var/lib/nginx-certificates
mkdir -p "$out" "$state"
: > "$out/issuer.conf"

use_files() { printf 'ssl_certificate %s;\nssl_certificate_key %s;\n' "$1" "$2" > "$out/certificate.conf"; }

if [ -n "${DURISENSE_ACME_EMAIL:-}" ]; then
    echo "$0: certificate from ${DURISENSE_ACME_URL}"
    mkdir -p "$state/acme"
    chown -R nginx:nginx "$state/acme"
    cat > "$out/issuer.conf" <<CONF
acme_issuer durisense {
    uri ${DURISENSE_ACME_URL};
    contact mailto:${DURISENSE_ACME_EMAIL};
    state_path $state/acme;
    accept_terms_of_service;
}
CONF
    cat > "$out/certificate.conf" <<'CONF'
acme_certificate durisense;
ssl_certificate $acme_certificate;
ssl_certificate_key $acme_certificate_key;
ssl_certificate_cache max=2;
CONF
elif [ -s "$own/fullchain.pem" ] && [ -s "$own/privkey.pem" ]; then
    echo "$0: certificate from the folder certificates"
    use_files "$own/fullchain.pem" "$own/privkey.pem"
else
    echo "$0: no certificate yet, using one that browsers warn about"
    names=
    for name in $DURISENSE_DOMAIN ${DURISENSE_OTHER_NAMES:-}; do names="$names,DNS:$name"; done
    if ! openssl x509 -checkend 2592000 -noout -in "$state/own.crt" > /dev/null 2>&1 || [ "$(cat "$state/own.names")" != "$names" ]; then
        openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 825 -subj "/CN=$DURISENSE_DOMAIN" \
            -addext "subjectAltName=${names#,}" -keyout "$state/own.key" -out "$state/own.crt" 2> /dev/null
        echo "$names" > "$state/own.names"
    fi
    use_files "$state/own.crt" "$state/own.key"
fi
