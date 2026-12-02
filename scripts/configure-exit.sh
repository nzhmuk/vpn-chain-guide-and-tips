#!/usr/bin/env bash
# configure-exit.sh - writes the Xray config on the EXIT server (the one abroad).
#
# Usage:  bash configure-exit.sh EXIT_SNI [--xhttp] [--new-keys]
# Example: bash configure-exit.sh www.example.com
#
# It generates keys once, writes /usr/local/etc/xray/config.json, tests it,
# restarts Xray and prints a BRIDGE LINK. Copy that link: configure-ru.sh needs it.
#
#   --xhttp     use the XHTTP transport for the RU -> exit link (try this if foreign
#               sites start loading and then hang). Run configure-ru.sh again afterwards.
#   --new-keys  throw away the saved keys and generate new ones.
#
# Running it again keeps the same keys, so the RU server keeps working.
# If the new config fails the test, the current config is left untouched.

set -euo pipefail

XRAY="${XRAY:-xray}"
CFG_DIR="${CFG_DIR:-/usr/local/etc/xray}"
CFG="$CFG_DIR/config.json"
NEW="$CFG_DIR/config.new.json"
STATE="$CFG_DIR/vpn-exit.env"

die() { echo "ERROR: $*" >&2; exit 1; }

SNI=""; TRANSPORT="tcp"; NEW_KEYS=0
for a in "$@"; do
  case "$a" in
    --xhttp) TRANSPORT="xhttp" ;;
    --new-keys) NEW_KEYS=1 ;;
    -*) die "unknown option $a" ;;
    *) SNI="$a" ;;
  esac
done
[[ -n "$SNI" ]] || die "usage: bash configure-exit.sh EXIT_SNI [--xhttp] [--new-keys]"
[[ -z "${NO_ROOT_CHECK:-}" && $EUID -ne 0 ]] && die "run as root"

public_ip() {
  local ip
  ip="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1); exit}}')"
  if [[ -z "$ip" || "$ip" =~ ^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.|100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.) ]]; then
    ip="$(curl -4fsS --max-time 10 https://api.ipify.org || true)"
  fi
  echo "$ip"
}

pubkey_of() { "$XRAY" x25519 -i "$1" | awk -F': ' '/PublicKey|^Password/{print $2; exit}'; }

# Same owner and mode as the Xray installer uses (root:xray, 640)
set_perms() {
  if getent group xray >/dev/null 2>&1; then chown 0:xray "$1"; chmod 640 "$1"; else chmod 644 "$1"; fi
}

# Keys from an existing hand-written config (so a manual setup keeps working).
# Prints "-" for the short ID if the config has only an empty one.
existing_keys() {
  [[ -f "$CFG" ]] || return 1
  python3 - "$CFG" <<'PY' 2>/dev/null
import json, sys
c = json.load(open(sys.argv[1]))
for ib in c.get("inbounds", []):
    if ib.get("tag") == "from-ru":
        r = ib["streamSettings"]["realitySettings"]
        sid = next((s for s in r.get("shortIds", []) if s), "-")
        print(r["privateKey"], sid, ib["settings"]["clients"][0]["id"])
        sys.exit(0)
sys.exit(1)
PY
}

# Load saved keys, reuse keys from an existing config, or create new ones
if [[ -f "$STATE" && $NEW_KEYS -eq 0 ]]; then
  # shellcheck disable=SC1090
  source "$STATE"
  # state files written by older versions used NL_* names
  EXIT_PRIVATE="${EXIT_PRIVATE:-${NL_PRIVATE:-}}"
  EXIT_PUBLIC="${EXIT_PUBLIC:-${NL_PUBLIC:-}}"
  EXIT_SHORTID="${EXIT_SHORTID:-${NL_SHORTID:-}}"
  XHTTP_PATH="${XHTTP_PATH:-/$(openssl rand -hex 6)}"
elif [[ $NEW_KEYS -eq 0 ]] && EX="$(existing_keys)"; then
  read -r EXIT_PRIVATE EXIT_SHORTID UUID_BRIDGE <<<"$EX"
  [[ "$EXIT_SHORTID" == "-" ]] && EXIT_SHORTID=""
  EXIT_PUBLIC="$(pubkey_of "$EXIT_PRIVATE")"
  XHTTP_PATH="/$(openssl rand -hex 6)"
  echo "Reusing the keys from the existing config."
else
  KEYS="$("$XRAY" x25519)"
  EXIT_PRIVATE="$(awk -F': ' '/^PrivateKey/{print $2}' <<<"$KEYS")"
  EXIT_PUBLIC="$(awk -F': ' '/PublicKey|^Password/{print $2; exit}' <<<"$KEYS")"
  EXIT_SHORTID=""
  UUID_BRIDGE="$("$XRAY" uuid)"
  XHTTP_PATH="/$(openssl rand -hex 6)"
fi
# Only the RU server connects here and it gets a fresh bridge link, so an
# empty short ID can safely be replaced with a real one.
[[ -n "$EXIT_SHORTID" ]] || EXIT_SHORTID="$(openssl rand -hex 8)"
[[ -n "$EXIT_PRIVATE" && -n "$EXIT_PUBLIC" && -n "$UUID_BRIDGE" ]] || die "could not read or generate the keys (check: $XRAY x25519)"

EXIT_IP="${EXIT_IP:-$(public_ip)}"
[[ -n "$EXIT_IP" ]] || die "could not detect this server's public IP; run with EXIT_IP=x.x.x.x bash configure-exit.sh ..."

mkdir -p "$CFG_DIR"
umask 077
cat > "$STATE" <<EOF
EXIT_PRIVATE=$EXIT_PRIVATE
EXIT_PUBLIC=$EXIT_PUBLIC
EXIT_SHORTID=$EXIT_SHORTID
UUID_BRIDGE=$UUID_BRIDGE
XHTTP_PATH=$XHTTP_PATH
EOF

trap 'rm -f "$NEW"' EXIT
python3 - "$NEW" "$SNI" "$TRANSPORT" "$EXIT_PRIVATE" "$EXIT_SHORTID" "$UUID_BRIDGE" "$XHTTP_PATH" <<'PY'
import json, sys
out, sni, transport, priv, sid, uuid, path = sys.argv[1:]
stream = {
    "network": transport,
    "security": "reality",
    "realitySettings": {
        "dest": f"{sni}:443",
        "serverNames": [sni],
        "privateKey": priv,
        "shortIds": [sid],
    },
}
if transport == "xhttp":
    stream["xhttpSettings"] = {"path": path, "mode": "auto"}
config = {
    # access "none": without it Xray writes every connection to the system journal
    "log": {"loglevel": "warning", "access": "none"},
    "inbounds": [{
        "tag": "from-ru",
        "listen": "0.0.0.0",
        "port": 443,
        "protocol": "vless",
        "settings": {
            "clients": [{"id": uuid, "flow": "xtls-rprx-vision" if transport == "tcp" else "", "email": "ru-bridge"}],
            "decryption": "none",
        },
        "streamSettings": stream,
        "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"], "routeOnly": True},
    }],
    "outbounds": [
        {"tag": "direct", "protocol": "freedom"},
        {"tag": "block", "protocol": "blackhole"},
    ],
    "routing": {"rules": [
        {"type": "field", "ip": ["geoip:private"], "outboundTag": "block"},
        {"type": "field", "protocol": ["bittorrent"], "outboundTag": "block"},
    ]},
}
with open(out, "w") as f:
    json.dump(config, f, indent=2)
PY
set_perms "$NEW"

# Test the new config first; only replace the live one if it passes
"$XRAY" run -test -config "$NEW" >/dev/null || die "new config failed the test - the current config was not changed"
[[ -f "$CFG" ]] && cp -p "$CFG" "$CFG.bak.$(date +%Y%m%d-%H%M%S)"
mv -f "$NEW" "$CFG"

if [[ -z "${NO_RESTART:-}" ]]; then
  systemctl enable xray >/dev/null 2>&1 || true
  systemctl restart xray
  systemctl is-active --quiet xray || die "Xray did not start: journalctl -u xray -e --no-pager"
fi

if [[ "$TRANSPORT" == "xhttp" ]]; then
  ENC_PATH="$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=""))' "$XHTTP_PATH")"
  PARAMS="type=xhttp&path=$ENC_PATH&mode=auto"
else
  PARAMS="type=tcp&flow=xtls-rprx-vision"
fi
BRIDGE="vless://$UUID_BRIDGE@$EXIT_IP:443?encryption=none&security=reality&sni=$SNI&fp=chrome&pbk=$EXIT_PUBLIC&sid=$EXIT_SHORTID&$PARAMS#bridge"

echo "Exit server configured: $EXIT_IP, camouflage site $SNI, transport $TRANSPORT. Xray is running."
echo
echo "BRIDGE LINK (copy the whole line, you need it for configure-ru.sh on the RU server):"
echo
echo "$BRIDGE"
