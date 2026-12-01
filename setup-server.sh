#!/usr/bin/env bash
# setup-server.sh - prepares a fresh Debian 13 / Ubuntu 24.04 server and installs Xray.
#
# Run as root on each server:
#   RU server (Moscow):       bash setup-server.sh ru
#   Exit server (Amsterdam):  bash setup-server.sh exit RU_IP
#
# What it does: system update, tools, automatic security updates, BBR,
# firewall (SSH first, then 443, then block the rest), Xray install.
# Safe to run again.

set -euo pipefail

ROLE="${1:-}"
RU_IP="${2:-}"

die() { echo "ERROR: $*" >&2; exit 1; }
step() { echo; echo "==> $*"; }

[[ $EUID -eq 0 ]] || die "run as root"
case "$ROLE" in
  ru) ;;
  exit) [[ "$RU_IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "usage: bash setup-server.sh exit RU_IP" ;;
  *) die "usage: bash setup-server.sh ru   OR   bash setup-server.sh exit RU_IP" ;;
esac

export DEBIAN_FRONTEND=noninteractive

step "Updating the system"
apt-get update -q
apt-get full-upgrade -y -q
apt-get install -y -q curl unzip ufw chrony qrencode openssl python3 netcat-openbsd \
  vnstat nload unattended-upgrades

step "Turning on automatic security updates"
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

step "Turning on BBR (faster TCP over long distances)"
cat > /etc/sysctl.d/99-bbr.conf <<'EOF'
net.core.default_qdisc=fq
net.ipv4.tcp_congestion_control=bbr
EOF
sysctl --system >/dev/null

step "Configuring the firewall"
SSH_PORT="$(sshd -T 2>/dev/null | awk '/^port /{print $2; exit}')"
SSH_PORT="${SSH_PORT:-22}"
echo "SSH port: $SSH_PORT"
ufw allow "${SSH_PORT}/tcp" >/dev/null                      # 1. SSH first
if [[ "$ROLE" == ru ]]; then
  ufw allow 443/tcp >/dev/null                               # 2. phones connect from anywhere
else
  ufw allow from "$RU_IP" to any port 443 proto tcp >/dev/null  # 2. only the RU server
fi
ufw default deny incoming >/dev/null                         # 3. then block the rest
ufw default allow outgoing >/dev/null
ufw --force enable >/dev/null

step "Installing Xray"
bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
systemctl enable xray >/dev/null 2>&1 || true

step "Done"
echo "Xray:      $(xray version | head -1)"
echo "TCP:       $(sysctl -n net.ipv4.tcp_congestion_control)"
echo "Firewall:"
ufw status | sed 's/^/  /'
echo
echo "Next: test a NEW SSH login in a second terminal before closing this one."
