#!/usr/bin/env bash
# HTTPS for keygate with a private certificate authority.
#
#   sudo keygate/tls-setup.sh <hostname> [<ip> ...]     first run: create the CA, issue the certificate, enable HTTPS
#   sudo keygate-tls                                     later: renew the certificate if it expires within 60 days
#
# The CA is name-constrained: it can only sign certificates for the names and IPs given here, so a device that trusts
# it trusts nothing else, even if the CA key leaked. Clients trust the CA once (/etc/keygate/ca/ca.crt); renewals
# reuse it, so nothing needs re-trusting. keygate notices the new certificate file by itself; no restart.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "run with sudo" >&2; exit 1; }

CA=/etc/keygate/ca
TLS=/etc/keygate/tls
ENV=/etc/keygate/keygate.env
NAMES=$TLS/names
LEAF_DAYS=825
umask 077

if [[ $# -gt 0 ]]; then
  names=("$@")  # saved to $NAMES only once a certificate for them has been issued
else
  [[ -s $NAMES ]] || { echo "usage: $0 <hostname> [<ip> ...]" >&2; exit 1; }
  mapfile -t names < "$NAMES"
fi
install -d -m 0755 "$TLS"

san=() constraints=()
for n in "${names[@]}"; do
  if [[ $n =~ ^[0-9]+(\.[0-9]+){3}$ ]]; then
    san+=("IP:$n"); constraints+=("permitted;IP:$n/255.255.255.255")
  else
    san+=("DNS:$n"); constraints+=("permitted;DNS:$n")
  fi
done
san_list=$(IFS=,; echo "${san[*]}")
nc_list=$(IFS=,; echo "${constraints[*]}")

# 1. the CA (once)
if [[ ! -f $CA/ca.key ]]; then
  install -d -m 0755 "$CA"
  openssl ecparam -name prime256v1 -genkey -noout -out "$CA/ca.key"
  chmod 0600 "$CA/ca.key"
  openssl req -x509 -new -key "$CA/ca.key" -sha256 -days 3650 -subj "/CN=keygate private CA (${names[0]})" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -addext "nameConstraints=critical,$nc_list" \
    -addext "subjectKeyIdentifier=hash" \
    -out "$CA/ca.crt"
  chmod 0644 "$CA/ca.crt"
  echo "created CA $CA/ca.crt, valid 10 years"
fi

# 2. the server certificate (when missing, expiring within 60 days, or the names changed)
need=no
if [[ ! -f $TLS/cert.pem ]] || ! openssl x509 -in "$TLS/cert.pem" -noout -checkend $((60 * 86400)) >/dev/null; then
  need=yes
elif [[ $(openssl x509 -in "$TLS/cert.pem" -noout -ext subjectAltName | tail -n +2 | tr -d ' ') != \
        "$(echo "$san_list" | sed 's/IP:/IPAddress:/g')" ]]; then
  need=yes
fi
if [[ $need == yes ]]; then
  work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
  openssl ecparam -name prime256v1 -genkey -noout -out "$work/key.pem"
  openssl req -new -key "$work/key.pem" -subj "/CN=${names[0]}" -out "$work/req.csr"
  cat > "$work/ext.cnf" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=$san_list
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
EOF
  openssl x509 -req -in "$work/req.csr" -CA "$CA/ca.crt" -CAkey "$CA/ca.key" -CAcreateserial \
    -CAserial "$CA/ca.srl" -days $LEAF_DAYS -sha256 -extfile "$work/ext.cnf" -out "$work/leaf.pem" 2>/dev/null
  if ! err=$(openssl verify -x509_strict -purpose sslserver -CAfile "$CA/ca.crt" "$work/leaf.pem" 2>&1); then
    echo "new certificate does not verify against the CA, keeping the current one: $err" >&2
    echo "(the CA only signs the names it was created with; to change them: sudo rm -r $CA, re-run with the" \
         "new names, and give clients the new ca.crt)" >&2
    exit 1
  fi
  cat "$work/leaf.pem" "$CA/ca.crt" > "$work/cert.pem"
  # key first, then certificate: keygate reloads when either changes and must never pair the new cert with the old key
  install -m 0640 -o root -g keygate "$work/key.pem" "$TLS/key.pem.new" && mv "$TLS/key.pem.new" "$TLS/key.pem"
  install -m 0644 "$work/cert.pem" "$TLS/cert.pem.new" && mv "$TLS/cert.pem.new" "$TLS/cert.pem"
  echo "issued $TLS/cert.pem for $san_list, valid until $(openssl x509 -in "$TLS/cert.pem" -noout -enddate | cut -d= -f2)"
else
  echo "certificate valid until $(openssl x509 -in "$TLS/cert.pem" -noout -enddate | cut -d= -f2); nothing to do"
fi
printf '%s\n' "${names[@]}" > "$NAMES"
chmod 0644 "$NAMES"

# 3. first run only: install the renewal command and timer, turn HTTPS on in keygate
if [[ $# -gt 0 ]]; then
  install -m 0755 "$(readlink -f "$0")" /usr/local/sbin/keygate-tls
  cat > /etc/systemd/system/keygate-tls.service <<'EOF'
[Unit]
Description=keygate: renew the HTTPS certificate if it expires soon

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/keygate-tls
EOF
  cat > /etc/systemd/system/keygate-tls.timer <<'EOF'
[Unit]
Description=keygate: weekly HTTPS certificate check

[Timer]
OnCalendar=weekly
Persistent=true

[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload
  systemctl enable --now keygate-tls.timer >/dev/null
  for kv in "KEYGATE_TLS_CERT=$TLS/cert.pem" "KEYGATE_TLS_KEY=$TLS/key.pem" "KEYGATE_TLS_LISTEN=0.0.0.0:8443"; do
    grep -q "^${kv%%=*}=" "$ENV" || echo "$kv" >> "$ENV"
  done
  systemctl restart keygate
  sleep 1
  systemctl is-active keygate >/dev/null && echo "keygate: HTTPS on :8443 (plain HTTP stays on until KEYGATE_LISTEN= is set in $ENV)"
  echo
  echo "Clients must trust the CA. Its certificate (public, safe to copy anywhere):"
  echo "  $CA/ca.crt   sha256 $(openssl x509 -in "$CA/ca.crt" -noout -fingerprint -sha256 | cut -d= -f2)"
fi
