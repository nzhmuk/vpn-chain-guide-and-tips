#!/usr/bin/env bash
# check-sni.sh - checks candidate camouflage sites (SNI) for REALITY from THIS server.
#
# Usage:  bash check-sni.sh site1 site2 ...
# Example (RU server):    bash check-sni.sh site-a.ru site-b.ru
# Example (exit server):  bash check-sni.sh site-c.com site-d.com
#
# Also run the exit server's choice on the RU server: it must show OK or GOOD there too,
# because the RU -> exit connection starts in Russia.
#
# Verdicts:
#   GOOD  TLS 1.3 + HTTP/2, and the site sits in the same /24 network as this server (best disguise)
#   OK    TLS 1.3 + HTTP/2, but hosted elsewhere (works, weaker disguise)
#   FAIL  no TLS 1.3 / no HTTP/2 / certificate error / unreachable - don't use

set -uo pipefail

[[ $# -gt 0 ]] || { echo "usage: bash check-sni.sh site1 [site2 ...]"; exit 1; }

MY_IP="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src"){print $(i+1); exit}}')"
MY_NET="${MY_IP%.*}"
echo "This server: ${MY_IP:-unknown}"
echo
printf '%-26s %-6s %-9s %-16s %s\n' SITE HTTP TCP_MS IP VERDICT

for d in "$@"; do
  d="${d#https://}"; d="${d%%/*}"
  # first request warms up DNS, second one is measured
  curl -so /dev/null --tlsv1.3 --http2 --max-time 8 "https://$d" 2>/dev/null
  out="$(curl -so /dev/null --tlsv1.3 --http2 --max-time 8 \
    -w '%{http_version} %{time_namelookup} %{time_connect} %{remote_ip}' "https://$d" 2>/dev/null)"
  rc=$?
  read -r ver dns con ip <<<"$out"
  if [[ $rc -ne 0 || "$ver" != "2" ]]; then
    printf '%-26s %-6s %-9s %-16s %s\n' "$d" "${ver:--}" "-" "${ip:--}" "FAIL"
    continue
  fi
  tcp_ms="$(awk -v a="$con" -v b="$dns" 'BEGIN{printf "%.1f", (a-b)*1000}')"
  if [[ -n "$MY_NET" && "${ip%.*}" == "$MY_NET" ]]; then verdict="GOOD (same network)"; else verdict="OK"; fi
  printf '%-26s %-6s %-9s %-16s %s\n' "$d" "h2" "$tcp_ms" "$ip" "$verdict"
done
