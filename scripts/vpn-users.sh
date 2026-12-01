#!/usr/bin/env bash
# vpn-users.sh - manage VPN users on the RU server.
#
#   bash vpn-users.sh add NAME       add a user and print their key + QR code
#   bash vpn-users.sh remove NAME    remove a user (their key stops working at once)
#   bash vpn-users.sh list           list users
#   bash vpn-users.sh link NAME      print a user's key + QR code again
#   bash vpn-users.sh links          print all keys
#   bash vpn-users.sh stats          traffic per user since the last Xray restart
#   bash vpn-users.sh online         active connections right now
#
# NAME: latin letters, digits, - or _ (for example: alice, bob, phone3).
# Works with a config made by configure-ru.sh or written by hand
# (the inbound for phones must have the tag "phones").

set -euo pipefail

XRAY="${XRAY:-xray}"
CFG_DIR="${CFG_DIR:-/usr/local/etc/xray}"
CFG="$CFG_DIR/config.json"
NEW="$CFG_DIR/config.new.json"

die() { echo "ERROR: $*" >&2; exit 1; }

CMD="${1:-}"; NAME="${2:-}"
[[ -f "$CFG" ]] || die "$CFG not found - run configure-ru.sh first"

need_name() {
  [[ "$NAME" =~ ^[A-Za-z0-9_-]+$ ]] || die "give a name: latin letters, digits, - or _ (e.g. alice)"
}

public_ip() {
  local ip
  ip="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1); exit}}')"
  if [[ -z "$ip" || "$ip" =~ ^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.|100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.) ]]; then
    ip="$(curl -4fsS --max-time 10 https://api.ipify.org || true)"
  fi
  echo "$ip"
}

# python helper: reads/edits the "phones" inbound (of $PY_CFG, default: the live config)
py() {
  python3 - "${PY_CFG:-$CFG}" "$@" <<'PY'
import json, sys, uuid
cfg, cmd, *args = sys.argv[1:]
c = json.load(open(cfg))
ib = next((i for i in c.get("inbounds", []) if i.get("tag") == "phones"), None)
if ib is None:
    sys.exit("ERROR: no inbound with tag 'phones' in the config")
clients = ib["settings"]["clients"]
r = ib["streamSettings"]["realitySettings"]

def save():
    with open(cfg, "w") as f:
        json.dump(c, f, indent=2)

if cmd == "info":
    # first non-empty short ID; "-" if there is none (keeps the fields from shifting)
    sid = next((s for s in r.get("shortIds", []) if s), "-")
    print(ib.get("port", 443), r["serverNames"][0], r["privateKey"], sid)
elif cmd == "list":
    for cl in clients:
        print(cl.get("email", "?"))
elif cmd == "uuid":
    for cl in clients:
        if cl.get("email") == args[0]:
            print(cl["id"]); break
    else:
        sys.exit(f"ERROR: no user '{args[0]}' (see: bash vpn-users.sh list)")
elif cmd == "add":
    if any(cl.get("email") == args[0] for cl in clients):
        sys.exit(f"ERROR: user '{args[0]}' already exists (show the key: bash vpn-users.sh link {args[0]})")
    clients.append({"id": str(uuid.uuid4()), "flow": "xtls-rprx-vision", "email": args[0]})
    save()
elif cmd == "remove":
    new = [cl for cl in clients if cl.get("email") != args[0]]
    if len(new) == len(clients):
        sys.exit(f"ERROR: no user '{args[0]}'")
    ib["settings"]["clients"] = new
    save()
PY
}

# Edit a copy of the config, test it, and only then replace the live one.
# If anything fails, the copy is deleted and the live config is not touched.
edit_config() {
  trap 'rm -f "$NEW"' EXIT
  cp -p "$CFG" "$NEW"
  PY_CFG="$NEW" py "$@"
  "$XRAY" run -test -config "$NEW" >/dev/null || die "new config failed the test - the current config was not changed"
  cp -p "$CFG" "$CFG.bak.$(date +%Y%m%d-%H%M%S)"
  mv -f "$NEW" "$CFG"
}

restart_xray() {
  if [[ -z "${NO_RESTART:-}" ]]; then
    systemctl restart xray
    systemctl is-active --quiet xray || die "Xray did not start: journalctl -u xray -e --no-pager"
  fi
}

print_link() {
  local name="$1" id port sni priv sid pbk ip link
  id="$(py uuid "$name")"
  read -r port sni priv sid < <(py info)
  [[ "$sid" == "-" ]] && sid=""
  pbk="$("$XRAY" x25519 -i "$priv" | awk -F': ' '/PublicKey|^Password/{print $2; exit}')"
  ip="${RU_IP:-$(public_ip)}"
  link="vless://$id@$ip:$port?encryption=none&flow=xtls-rprx-vision&security=reality&sni=$sni&fp=chrome&pbk=$pbk&sid=$sid&type=tcp&headerType=none#$name"
  echo
  echo "=== $name ==="
  echo "$link"
  if [[ -z "${NO_QR:-}" ]] && command -v qrencode >/dev/null; then
    qrencode -t ansiutf8 "$link"
  fi
}

case "$CMD" in
  add)
    need_name
    edit_config add "$NAME"
    restart_xray
    echo "Added user '$NAME'. Send this key via Telegram, WhatsApp or Signal (not MAX):"
    print_link "$NAME"
    ;;
  remove)
    need_name
    edit_config remove "$NAME"
    restart_xray
    echo "Removed user '$NAME'. Their key no longer works."
    ;;
  list)
    py list
    ;;
  link)
    need_name
    print_link "$NAME"
    ;;
  links)
    for n in $(py list); do print_link "$n"; done
    ;;
  stats)
    if ! out="$("$XRAY" api statsquery --server=127.0.0.1:10085 2>/dev/null)"; then
      die "statistics are off in this config - run configure-ru.sh once to turn them on"
    fi
    python3 -c '
import json, sys
rows = {}
for s in json.loads(sys.argv[1]).get("stat", []):
    p = s["name"].split(">>>")
    if p[0] == "user":
        rows.setdefault(p[1], {})[p[3]] = int(s.get("value", 0))
print("%-15s %13s %13s" % ("USER", "DOWNLOADED", "UPLOADED"))
for u, v in sorted(rows.items()):
    print("%-15s %10.1f MB %10.1f MB" % (u, v.get("downlink", 0) / 1e6, v.get("uplink", 0) / 1e6))
if not rows:
    print("(no traffic yet since the last restart)")
' "$out"
    ;;
  online)
    echo "Active connections to port 443 (one person usually has several):"
    ss -tn state established '( sport = :443 )' | awk 'NR>1{split($4,a,":"); print "  " a[1]}' | sort | uniq -c | sort -rn
    ;;
  *)
    sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'
    exit 1
    ;;
esac
