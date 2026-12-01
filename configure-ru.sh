#!/usr/bin/env bash
# configure-ru.sh - writes the Xray config on the RU server (e.g. Moscow).
#
# Usage:  bash configure-ru.sh RU_SNI 'BRIDGE_LINK'
# Example: bash configure-ru.sh www.example.ru 'vless://...#bridge'
#
# BRIDGE_LINK is the line printed by configure-exit.sh. Keep the single quotes.
#
# Phones connect here. Russian sites go out directly from this server,
# everything else goes to the exit server. Users are added with vpn-users.sh.
#
# Running it again is safe: existing users and keys are kept, so the keys
# you already sent to people keep working (unless you change RU_SNI).

set -euo pipefail

XRAY="${XRAY:-xray}"
CFG_DIR="${CFG_DIR:-/usr/local/etc/xray}"
CFG="$CFG_DIR/config.json"

die() { echo "ERROR: $*" >&2; exit 1; }

[[ $# -eq 2 ]] || die "usage: bash configure-ru.sh RU_SNI 'BRIDGE_LINK'"
SNI="$1"; BRIDGE="$2"
[[ "$BRIDGE" == vless://* ]] || die "the second argument must be the vless:// bridge link from configure-exit.sh"
[[ -z "${NO_ROOT_CHECK:-}" && $EUID -ne 0 ]] && die "run as root"

pubkey_of() { "$XRAY" x25519 -i "$1" | awk -F': ' '/PublicKey|^Password/{print $2; exit}'; }

# Reuse keys and users from an existing config, if there is one
RU_PRIVATE=""; RU_SHORTID=""; OLD_SNI=""
if [[ -f "$CFG" ]]; then
  read -r RU_PRIVATE RU_SHORTID OLD_SNI < <(python3 - "$CFG" <<'PY' 2>/dev/null || true
import json, sys
c = json.load(open(sys.argv[1]))
for ib in c.get("inbounds", []):
    if ib.get("tag") == "phones":
        r = ib["streamSettings"]["realitySettings"]
        print(r["privateKey"], r["shortIds"][0], r["serverNames"][0])
PY
  )
fi
if [[ -z "$RU_PRIVATE" ]]; then
  KEYS="$("$XRAY" x25519)"
  RU_PRIVATE="$(awk -F': ' '/^PrivateKey/{print $2}' <<<"$KEYS")"
  RU_SHORTID="$(openssl rand -hex 8)"
else
  echo "Reusing the keys and users from the existing config."
  if [[ -n "$OLD_SNI" && "$OLD_SNI" != "$SNI" ]]; then
    echo "NOTE: camouflage site changes from $OLD_SNI to $SNI - send everyone new keys (bash vpn-users.sh links)."
  fi
fi

[[ -f "$CFG" ]] && cp "$CFG" "$CFG.bak.$(date +%Y%m%d-%H%M%S)"
mkdir -p "$CFG_DIR"

python3 - "$CFG" "$SNI" "$BRIDGE" "$RU_PRIVATE" "$RU_SHORTID" <<'PY'
import json, os, sys
from urllib.parse import urlparse, parse_qs, unquote

cfg, sni, bridge, priv, sid = sys.argv[1:]

u = urlparse(bridge)
q = {k: v[0] for k, v in parse_qs(u.query).items()}
for k in ("security", "sni", "pbk", "sid"):
    if k not in q:
        sys.exit(f"ERROR: bridge link has no '{k}' - copy the whole line from configure-exit.sh")
transport = q.get("type", "tcp")
flow = q.get("flow", "")

# keep existing users
clients = []
if os.path.exists(cfg):
    try:
        old = json.load(open(cfg))
        for ib in old.get("inbounds", []):
            if ib.get("tag") == "phones":
                clients = ib["settings"]["clients"]
    except Exception:
        pass

stream_out = {
    "network": transport,
    "security": "reality",
    "realitySettings": {
        "serverName": q["sni"],
        "fingerprint": q.get("fp", "chrome"),
        "publicKey": q["pbk"],
        "shortId": q["sid"],
        "spiderX": "/",
    },
}
if transport == "xhttp":
    stream_out["xhttpSettings"] = {"path": unquote(q.get("path", "/")), "mode": q.get("mode", "auto")}

direct_domains = [
    "domain:ru", "domain:su", "domain:xn--p1ai",
    "domain:vk.com", "domain:vk.me", "domain:userapi.com", "domain:vkuser.net",
    "domain:vkuseraudio.net", "domain:vkuservideo.net", "domain:mycdn.me",
    "domain:yandex.net", "domain:yandex.com", "domain:yastatic.net", "domain:yandexcloud.net",
    "domain:avito.st", "domain:wbstatic.net", "domain:2gis.com",
]

config = {
    "log": {"loglevel": "warning"},
    "dns": {
        "servers": ["https://1.1.1.1/dns-query", "https://8.8.8.8/dns-query"],
        "queryStrategy": "UseIPv4",
    },
    "stats": {},
    "api": {"tag": "api", "listen": "127.0.0.1:10085", "services": ["StatsService"]},
    "policy": {"levels": {"0": {"statsUserUplink": True, "statsUserDownlink": True}}},
    "inbounds": [{
        "tag": "phones",
        "listen": "0.0.0.0",
        "port": 443,
        "protocol": "vless",
        "settings": {"clients": clients, "decryption": "none"},
        "streamSettings": {
            "network": "tcp",
            "security": "reality",
            "realitySettings": {
                "dest": f"{sni}:443",
                "serverNames": [sni],
                "privateKey": priv,
                "shortIds": [sid],
            },
        },
        "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"], "routeOnly": True},
    }],
    "outbounds": [
        {
            "tag": "to-exit",
            "protocol": "vless",
            "settings": {"vnext": [{
                "address": u.hostname,
                "port": u.port or 443,
                "users": [{"id": u.username, "encryption": "none", "flow": flow}],
            }]},
            "streamSettings": stream_out,
        },
        {"tag": "direct", "protocol": "freedom"},
        {"tag": "block", "protocol": "blackhole"},
    ],
    "routing": {
        "domainStrategy": "IPIfNonMatch",
        "rules": [
            {"type": "field", "ip": ["geoip:private"], "outboundTag": "block"},
            {"type": "field", "protocol": ["bittorrent"], "outboundTag": "block"},
            {"type": "field", "domain": direct_domains, "outboundTag": "direct"},
            {"type": "field", "ip": ["geoip:ru"], "outboundTag": "direct"},
            {"type": "field", "network": "tcp,udp", "outboundTag": "to-exit"},
        ],
    },
}
with open(cfg, "w") as f:
    json.dump(config, f, indent=2)
print(f"Users kept: {', '.join(c.get('email', '?') for c in clients) or 'none yet'}")
PY
chmod 644 "$CFG"

"$XRAY" run -test -config "$CFG" >/dev/null || die "config test failed (backup kept next to $CFG)"
if [[ -z "${NO_RESTART:-}" ]]; then
  systemctl enable xray >/dev/null 2>&1 || true
  systemctl restart xray
  systemctl is-active --quiet xray || die "Xray did not start: journalctl -u xray -e --no-pager"
fi

echo "RU server configured: camouflage site $SNI, exit server $(python3 -c 'import sys;from urllib.parse import urlparse;print(urlparse(sys.argv[1]).hostname)' "$BRIDGE"). Xray is running."
echo "RU public key: $(pubkey_of "$RU_PRIVATE")"
echo
echo "Next: add users with   bash vpn-users.sh add NAME"
