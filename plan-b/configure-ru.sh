#!/usr/bin/env bash
# configure-ru.sh - writes the Xray config on the RU server.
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
# If the new config fails the test, the current config is left untouched.

set -euo pipefail

XRAY="${XRAY:-xray}"
CFG_DIR="${CFG_DIR:-/usr/local/etc/xray}"
CFG="$CFG_DIR/config.json"
NEW="$CFG_DIR/config.new.json"

die() { echo "ERROR: $*" >&2; exit 1; }

[[ $# -eq 2 ]] || die "usage: bash configure-ru.sh RU_SNI 'BRIDGE_LINK'"
SNI="$1"; BRIDGE="$2"
[[ "$BRIDGE" == vless://* ]] || die "the second argument must be the vless:// bridge link from configure-exit.sh"
[[ -z "${NO_ROOT_CHECK:-}" && $EUID -ne 0 ]] && die "run as root"

# Don't overwrite an AmneziaWG setup (configure-ru-awg.py) by accident
if [[ -f "$CFG" ]] && python3 - "$CFG" <<'PY' 2>/dev/null
import json, sys
c = json.load(open(sys.argv[1]))
sys.exit(0 if any(i.get("tag") == "phones" and i.get("protocol") == "dokodemo-door" for i in c.get("inbounds", [])) else 1)
PY
then
  die "this server is set up for AmneziaWG (configure-ru-awg.py). This script would replace that config and cut off the AmneziaWG keys. Use a separate server for Plan B"
fi

pubkey_of() { "$XRAY" x25519 -i "$1" | awk -F': ' '/PublicKey|^Password/{print $2; exit}'; }

# Same owner and mode as the Xray installer uses (root:xray, 640)
set_perms() {
  if getent group xray >/dev/null 2>&1; then chown 0:xray "$1"; chmod 640 "$1"; else chmod 644 "$1"; fi
}

# Reuse keys and users from an existing config, if there is one.
# A fresh Xray install leaves "{}" here, so finding nothing is normal.
# "-" stands for "no non-empty short ID" so the fields don't shift.
RU_PRIVATE=""; RU_SHORTID=""; OLD_SNI=""
if [[ -f "$CFG" ]]; then
  read -r RU_PRIVATE RU_SHORTID OLD_SNI < <(python3 - "$CFG" <<'PY' 2>/dev/null
import json, sys
c = json.load(open(sys.argv[1]))
for ib in c.get("inbounds", []):
    if ib.get("tag") == "phones":
        r = ib["streamSettings"]["realitySettings"]
        sid = next((s for s in r.get("shortIds", []) if s), "-")
        print(r["privateKey"], sid, r["serverNames"][0])
        break
PY
  ) || true
fi
[[ "$RU_SHORTID" == "-" ]] && RU_SHORTID=""
if [[ -z "$RU_PRIVATE" ]]; then
  KEYS="$("$XRAY" x25519)"
  RU_PRIVATE="$(awk -F': ' '/^PrivateKey/{print $2}' <<<"$KEYS")"
  [[ -n "$RU_PRIVATE" ]] || die "could not generate keys (check: $XRAY x25519)"
else
  echo "Reusing the keys and users from the existing config."
  if [[ -n "$OLD_SNI" && "$OLD_SNI" != "$SNI" ]]; then
    echo "NOTE: camouflage site changes from $OLD_SNI to $SNI - send everyone new keys (bash vpn-users.sh links)."
  fi
fi
[[ -n "$RU_SHORTID" ]] || RU_SHORTID="$(openssl rand -hex 8)"

mkdir -p "$CFG_DIR"
trap 'rm -f "$NEW"' EXIT

python3 - "$CFG" "$NEW" "$SNI" "$BRIDGE" "$RU_PRIVATE" "$RU_SHORTID" <<'PY'
import json, os, sys
from urllib.parse import urlparse, parse_qs, unquote

cfg, out, sni, bridge, priv, sid = sys.argv[1:]

u = urlparse(bridge)
q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
for k in ("security", "sni", "pbk", "sid"):
    if k not in q or (k != "sid" and not q[k]):
        sys.exit(f"ERROR: bridge link has no '{k}' - copy the whole line from configure-exit.sh")
transport = q.get("type", "tcp")
flow = q.get("flow", "")

# keep existing users and every existing short ID (old phone keys may use any of them)
clients, old_sids = [], []
if os.path.exists(cfg):
    try:
        old = json.load(open(cfg))
        for ib in old.get("inbounds", []):
            if ib.get("tag") == "phones":
                clients = ib["settings"]["clients"]
                old_sids = ib["streamSettings"]["realitySettings"].get("shortIds", [])
    except Exception:
        pass
short_ids = [sid] + [s for s in old_sids if s != sid]  # the one used in new keys goes first

stream_out = {
    "network": transport,
    "security": "reality",
    "realitySettings": {
        "serverName": q["sni"],
        "fingerprint": q.get("fp") or "chrome",
        "publicKey": q["pbk"],
        "shortId": q["sid"],
        "spiderX": "/",
    },
}
if transport == "xhttp":
    stream_out["xhttpSettings"] = {"path": unquote(q.get("path") or "/"), "mode": q.get("mode") or "auto"}

direct_domains = [
    "domain:ru", "domain:su", "domain:xn--p1ai",
    "domain:vk.com", "domain:vk.me", "domain:userapi.com", "domain:vkuser.net",
    "domain:vkuseraudio.net", "domain:vkuservideo.net", "domain:mycdn.me",
    "domain:yandex.net", "domain:yandex.com", "domain:yastatic.net", "domain:yandexcloud.net",
    "domain:avito.st", "domain:wbstatic.net", "domain:2gis.com",
]

config = {
    # access "none": without it Xray writes every connection to the system journal
    "log": {"loglevel": "warning", "access": "none"},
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
                "shortIds": short_ids,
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
with open(out, "w") as f:
    json.dump(config, f, indent=2)
print(f"Users kept: {', '.join(c.get('email', '?') for c in clients) or 'none yet'}")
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

echo "RU server configured: camouflage site $SNI, exit server $(python3 -c 'import sys;from urllib.parse import urlparse;print(urlparse(sys.argv[1]).hostname)' "$BRIDGE"). Xray is running."
echo "RU public key: $(pubkey_of "$RU_PRIVATE")"
echo
echo "Next: add users with   bash vpn-users.sh add NAME"
