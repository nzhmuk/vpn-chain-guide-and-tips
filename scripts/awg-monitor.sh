#!/bin/bash
# awg-monitor.sh — pick an AmneziaWG user and watch their connection live. RU server, as root.
# Usage: bash awg-monitor.sh            (interval 3s)
#        INT=5 bash awg-monitor.sh      (custom interval)
#        C=NAME bash awg-monitor.sh     (another container name)
# In the monitor: Ctrl+C returns to the menu. In the menu: q quits.

C=${C:-amnezia-awg2}   # container name
IF=${IF:-awg0}         # interface inside the container
INT=${INT:-3}          # refresh interval, seconds
ONLINE=180             # handshake younger than this = online

hb() { awk -v b="$1" 'BEGIN{split("B KB MB GB TB",u);i=1;while(b>=1024&&i<5){b/=1024;i++};printf (i==1?"%d %s":"%.1f %s"),b,u[i]}'; }
ago() {
  local hs=$1 s
  [ "$hs" = 0 ] && { echo "never"; return; }
  s=$(( $(date +%s) - hs ))
  if   [ $s -lt 60 ];   then echo "${s}s"
  elif [ $s -lt 3600 ]; then echo "$((s/60))m $((s%60))s"
  else                       echo "$((s/3600))h $((s%3600/60))m"; fi
}
status() {
  local hs=$1
  if [ "$hs" != 0 ] && [ $(( $(date +%s) - hs )) -lt $ONLINE ]; then echo "● online  "; else echo "○ offline "; fi
}

# load users: PK[i], NAME[i]
load() {
  PK=(); NAME=()
  declare -gA N=()
  local pk name
  while IFS=$'\t' read -r pk name; do N[$pk]=$name; done < <(
    docker exec "$C" cat /opt/amnezia/awg/clientsTable 2>/dev/null |
      jq -r '.[] | [.clientId, (.userData.clientName // "?")] | @tsv'
  )
  while IFS=$'\t' read -r pk _; do
    PK+=("$pk"); NAME+=("${N[$pk]:-?}")
  done < <(docker exec "$C" awg show "$IF" dump | tail -n +2)
}

# DUMP[pk]="hs rx tx endpoint"
snapshot() {
  declare -gA DUMP=()
  local pk psk ep ips hs rx tx ka
  while IFS=$'\t' read -r pk psk ep ips hs rx tx ka; do
    DUMP[$pk]="$hs $rx $tx $ep"
  done < <(docker exec "$C" awg show "$IF" dump | tail -n +2)
}

menu() {
  clear
  echo "AmneziaWG users  ($C / $IF)   $(date +%T)"
  echo
  printf '  %-3s %-26s %-10s %-12s %-10s %s\n' "#" "NAME" "STATUS" "HANDSHAKE" "TOTAL" "FROM"
  local i hs rx tx ep
  for i in "${!PK[@]}"; do
    read -r hs rx tx ep <<< "${DUMP[${PK[$i]}]}"
    printf '  %-3s %-26.26s %s %-12s %-10s %s\n' "$((i+1))" "${NAME[$i]}" "$(status "$hs")" "$(ago "$hs")" "$(hb $((rx+tx)))" "$ep"
  done
  echo
}

monitor() {
  local sel=("$@") stop="" i pk hs rx tx ep drx dtx
  declare -A PRX=() PTX=()
  trap 'stop=1' INT
  while [ -z "$stop" ]; do
    snapshot
    clear
    echo "Live: every ${INT}s   (Ctrl+C = back to menu)   $(date +%T)"
    echo "up = from the phone, down = to the phone"
    echo
    printf '  %-26s %-10s %-12s %-12s %-12s %-10s %s\n' "NAME" "STATUS" "HANDSHAKE" "UP" "DOWN" "TOTAL" "FROM"
    for i in "${sel[@]}"; do
      pk=${PK[$i]}
      read -r hs rx tx ep <<< "${DUMP[$pk]}"
      if [ -n "${PRX[$pk]}" ]; then
        drx=$(( (rx - PRX[$pk]) / INT )); dtx=$(( (tx - PTX[$pk]) / INT ))
      else drx=0; dtx=0; fi
      PRX[$pk]=$rx; PTX[$pk]=$tx
      printf '  %-26.26s %s %-12s %-12s %-12s %-10s %s\n' "${NAME[$i]}" "$(status "$hs")" "$(ago "$hs")" \
        "$(hb $drx)/s" "$(hb $dtx)/s" "$(hb $((rx+tx)))" "$ep"
    done
    sleep "$INT" & wait $!
  done
  trap - INT
}

command -v jq >/dev/null || { echo "jq is missing: apt install -y jq"; exit 1; }
docker inspect "$C" >/dev/null 2>&1 || { echo "container $C not found"; exit 1; }

while true; do
  load; snapshot; menu
  read -r -p "Select user # (a = all, r = refresh, q = quit): " ans || exit 0
  case "$ans" in
    q|Q) exit 0 ;;
    r|R|"") continue ;;
    a|A) monitor "${!PK[@]}" ;;
    *[!0-9]*) ;;
    *) i=$((ans-1)); [ "$i" -ge 0 ] && [ "$i" -lt "${#PK[@]}" ] && monitor "$i" ;;
  esac
done
