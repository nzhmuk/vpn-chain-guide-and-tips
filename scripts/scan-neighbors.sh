#!/usr/bin/env bash
# scan-neighbors.sh - finds camouflage sites (SNI) hosted next to a server.
#
# Run on YOUR OWN computer (Mac or Linux), NOT on the servers: scanning from a VPS
# can get it flagged. Use your home network, not an office network.
#
# Usage:  bash scripts/scan-neighbors.sh SERVER_IP NAME
# Example:
#   bash scripts/scan-neighbors.sh 203.0.113.10 ru
#   bash scripts/scan-neighbors.sh 198.51.100.20 exit
#
# Scans the 256 addresses around SERVER_IP (takes a few minutes), saves all results
# to scan-NAME.csv and prints the usable candidates. Then check your favourites on the
# server with check-sni.sh.

set -euo pipefail

IP="${1:-}"; NAME="${2:-scan}"
[[ "$IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "usage: bash scripts/scan-neighbors.sh SERVER_IP NAME"; exit 1; }

SCANNER="$(command -v RealiTLScanner || true)"
[[ -z "$SCANNER" && -x "$HOME/go/bin/RealiTLScanner" ]] && SCANNER="$HOME/go/bin/RealiTLScanner"
if [[ -z "$SCANNER" ]]; then
  if ! command -v go >/dev/null; then
    echo "Go is not installed. Install it first:"
    echo "  Mac:   brew install go"
    echo "  Linux: sudo apt install golang-go"
    exit 1
  fi
  echo "Installing RealiTLScanner..."
  go install github.com/xtls/RealiTLScanner@latest
  SCANNER="$HOME/go/bin/RealiTLScanner"
fi

OUT="scan-$NAME.csv"
echo "Scanning ${IP%.*}.0/24 - this takes a few minutes..."
"$SCANNER" -addr "$IP/24" -thread 20 -timeout 5 -out "$OUT" >/dev/null 2>&1 || true
[[ -s "$OUT" ]] || { echo "No results - check your internet connection and try again."; exit 1; }

# Skip: wildcards, bare IPs, hosting panels/defaults, internal tools, big brands
SKIP='^\*|^[0-9.]+$|fvds|firstvds|vultr|bitrix|parking|_default|default|kubernetes|openlitespeed|litespeed|sslip\.io|nip\.io|localhost|cloudwaysapps|wpmudev|gridpane|hestia|fastpanel|plesk|cpanel|^admin|admin\.|^gitlab|^mx\.|^mail\.|^dev-|^dev\.|^test|^api\.|\.3cx\.|yandex|vk\.com|google|yahoo|microsoft|apple|amazon|cloudflare'

echo
echo "Candidates (best first: X25519MLKEM768 = matches modern Chrome a bit better):"
printf '%-16s %-34s %s\n' IP SITE CURVE
export SKIP
awk -F',' -v me="$IP" 'NR>1 && $1!=me && $3=="TLS 1.3" && $4=="h2" && tolower($9) !~ ENVIRON["SKIP"] {print $1","$9","$5}' "$OUT" \
  | sort -t',' -k3,3r -k2,2 \
  | awk -F',' '!seen[$2]++ {printf "%-16s %-34s %s\n", $1, $2, $3}'
echo
echo "All results: $OUT"
echo "Next: on the server, run   bash check-sni.sh SITE1 SITE2 ...   with 3-4 sites from this list."
