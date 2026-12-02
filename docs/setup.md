# Setup

**English** | [Русский](setup.ru.md) · [← Back to README](../README.md)

Building the VPN from scratch: 10 steps, about an hour.

**How to read the steps:** each step says **where** to run it, gives the commands, and says what you should **see**. Paste one code block at a time. If the result doesn't match, stop and check [Troubleshooting](troubleshooting.md). Sections marked ▸ are explanations: open them if you want to know why.

**Placeholders:** `RU_IP`, `EXIT_IP` (server IPs), `EXIT_SNI` (the exit server's camouflage site, Step 5).

## Contents

1. [Order two servers](#step-1-order-two-servers)
2. [SSH access](#step-2-ssh-access)
3. [Prepare both servers](#step-3-prepare-both-servers)
4. [Check the exit server is reachable from Russia](#step-4-check-the-exit-server-is-reachable-from-russia)
5. [Choose the exit camouflage site](#step-5-choose-the-exit-camouflage-site)
6. [Configure the exit server](#step-6-configure-the-exit-server)
7. [Install AmneziaWG on the RU server](#step-7-install-amneziawg-on-the-ru-server)
8. [Connect AmneziaWG to the exit server](#step-8-connect-amneziawg-to-the-exit-server)
9. [Users and phones](#step-9-users-and-phones)
10. [Test](#step-10-test)

## Step 1. Order two servers

**Where:** your providers' control panels.

| | RU server | Exit server |
| --- | --- | --- |
| Location | Russia (Moscow, St Petersburg, ...) | Any country outside Russia, ideally in the EU |
| OS | Debian 13 x64 | Debian 13 x64 |
| Virtualization | **KVM** (AmneziaWG doesn't work on OpenVZ / LXC) | Any |
| Size | 1 vCPU, 1 GB RAM, 10+ GB disk | 1 vCPU, 1 GB RAM, 10 GB disk |
| Network | Public IPv4 | Public IPv4, unmetered or 1+ TB/month |

- Pick **hourly billing** if you can: if an IP turns out to be blocked (Step 4), delete the server and create a new one at almost no cost.
- Russian providers can shut down a server used as a VPN. Treat the RU server as replaceable.

**Write down** both public IPs: `RU_IP` and `EXIT_IP`.

<details>
<summary>▸ Mobile-internet "whitelists"</summary>

During mobile-internet shutdowns in Russia only whitelisted IPs work, and renting a whitelisted server IP is no longer realistic. To check whether an IP is reachable from Russian mobile data right now, run this on a phone or computer on Russian mobile data with the VPN off: `curl -k --max-time 10 https://RU_IP`. A quick "connection refused" means reachable; a timeout means blocked.
</details>

## Step 2. SSH access

**Where:** your computer. After this step you log in with `ssh vpn-ru` and `ssh vpn-exit`.

**2.1 Create a key and copy it to both servers** (the last time you need the root password):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/vpn-shared -C "vpn-shared"
ssh-copy-id -i ~/.ssh/vpn-shared.pub -o IdentitiesOnly=yes root@RU_IP
ssh-copy-id -i ~/.ssh/vpn-shared.pub -o IdentitiesOnly=yes root@EXIT_IP
```

On Windows (PowerShell), instead of `ssh-copy-id`, once per server:

```powershell
type $env:USERPROFILE\.ssh\vpn-shared.pub | ssh -o IdentitiesOnly=yes root@RU_IP "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys"
```

**2.2 Add both servers to `~/.ssh/config`, at the very top of the file**, above any `Include` and `Host *` lines:

```text
Host vpn-ru
    HostName RU_IP
    User root
    IdentityFile ~/.ssh/vpn-shared
    IdentitiesOnly yes
    ControlMaster no
    ControlPath none

Host vpn-exit
    HostName EXIT_IP
    User root
    IdentityFile ~/.ssh/vpn-shared
    IdentitiesOnly yes
    ControlMaster no
    ControlPath none
```

**See:** `ssh vpn-ru` and `ssh vpn-exit` log in without a password.

<details>
<summary>▸ Why at the top, and why <code>ControlMaster no</code></summary>

SSH uses the first value it finds for each setting, so a `Host *` block placed earlier would override these lines. `ControlMaster no` turns off connection sharing: with it on, a new login silently reuses an old connection, and closing one terminal can drop the others.
</details>

**2.3 Turn off password login** on each server. Log in (`ssh vpn-ru`, then `ssh vpn-exit`) and run:

```bash
echo 'PasswordAuthentication no' > /etc/ssh/sshd_config.d/00-nopass.conf
sshd -T | grep -i '^passwordauthentication'
systemctl restart ssh
```

**See:** `passwordauthentication no`. If it says `yes`, see [SSH problems](troubleshooting.md#ssh-problems).

<details>
<summary>▸ Why the file name starts with <code>00-</code></summary>

SSH reads `sshd_config.d/` in alphabetical order and keeps the first value. Many cloud images ship a `50-cloud-init.conf` that turns passwords **on**; a `99-...` file would be ignored.
</details>

Save the private key `~/.ssh/vpn-shared` in your password manager. Without it you can only get in through the provider's web console.

## Step 3. Prepare both servers

**3.1 Copy the scripts** (your computer, in the repository folder):

```bash
scp scripts/setup-server.sh scripts/configure-exit.sh scripts/diagnose.py vpn-exit:
scp scripts/setup-server.sh scripts/configure-ru-awg.py scripts/awg-monitor.sh scripts/diagnose.py vpn-ru:
```

**3.2 Exit server** (`ssh vpn-exit`). Replace `RU_IP`: only that IP will be allowed to connect:

```bash
bash setup-server.sh exit RU_IP
```

**3.3 RU server** (`ssh vpn-ru`):

```bash
bash setup-server.sh ru
```

Each run takes a few minutes: system update, automatic security updates, BBR, firewall, Xray. **See** at the end: `Done`, an Xray version, `TCP: bbr` and the firewall rules. Before closing the session, check in a second terminal that you can still log in.

<details>
<summary>▸ Manual steps (what setup-server.sh does)</summary>

On each server, as root. Use your SSH port if it isn't 22. Allow SSH **before** enabling the firewall.

```bash
apt update && apt full-upgrade -y
apt install -y curl unzip ufw chrony qrencode openssl python3 netcat-openbsd jq vnstat nload unattended-upgrades
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades
printf 'net.core.default_qdisc=fq\nnet.ipv4.tcp_congestion_control=bbr\n' > /etc/sysctl.d/99-bbr.conf && sysctl --system
ufw allow 22/tcp
ufw allow from RU_IP to any port 443 proto tcp      # exit server only
ufw default deny incoming && ufw default allow outgoing && ufw --force enable
bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
```
</details>

## Step 4. Check the exit server is reachable from Russia

The exit server's IP may already be blocked or throttled in Russia. Find out before configuring anything.

**4.1 Exit server:** start a temporary test server with a 20 MB file. Leave it running:

```bash
mkdir -p /tmp/t && cd /tmp/t && head -c 20M /dev/urandom > test.bin
openssl req -x509 -newkey rsa:2048 -nodes -keyout k.pem -out c.pem -days 1 -subj "/CN=t" 2>/dev/null
openssl s_server -accept 443 -cert c.pem -key k.pem -WWW
```

**4.2 RU server:** replace `EXIT_IP` and run:

```bash
curl -k -o /dev/null --max-time 60 -w "HTTP %{http_code}, %{size_download} bytes in %{time_total}s\n" https://EXIT_IP/test.bin
```

| You see | Meaning |
| --- | --- |
| `HTTP 200, 20971520 bytes` in a few seconds | Good, continue |
| Timeout | The IP is blocked in Russia: create a new exit server and repeat |
| Stops after a few KB | DPI throttles this provider: try another provider |

**4.3 Exit server:** press Ctrl+C, then `rm -rf /tmp/t`.

## Step 5. Choose the exit camouflage site

REALITY makes the exit server look like a real website, its camouflage site (`EXIT_SNI`). The best choice is a modest site in the **same data center** as the exit server. Avoid famous sites like `www.microsoft.com`: many VPN users copy them.

**5.1 Find candidates on your computer** (repository folder, home network, not an office one; about a minute):

```bash
python3 scripts/diagnose.py scan EXIT_IP exit      # Mac / Linux
py scripts\diagnose.py scan EXIT_IP exit           # Windows (Python: winget install Python.Python.3.12)
```

**See:** a list of candidates and a ready `check` command.

**5.2 Test 3–4 of them** on the exit server, and your favourite also on the RU server (the RU → exit connection starts in Russia):

```bash
python3 diagnose.py check site1 site2 site3
```

**Choose** a `GOOD (same network)` site with the lowest `TCP_MS` that doesn't `FAIL` on the RU server. Keep a second one as a backup.

<details>
<summary>▸ Manual check of a site (without diagnose.py)</summary>

On the server. The site must answer `2` (HTTP/2 over TLS 1.3, valid certificate). For `GOOD`, the first three numbers of the site's IP match the server's:

```bash
curl -so /dev/null --tlsv1.3 --http2 -w 'HTTP/%{http_version}, connect %{time_connect}s, IP %{remote_ip}\n' https://SITE
hostname -I
```
</details>

## Step 6. Configure the exit server

**Where:** exit server.

```bash
bash configure-exit.sh EXIT_SNI
```

**See:** `Exit server configured ... Xray is running` and a **bridge link** (`vless://...#bridge`). Copy the whole line for Step 8. It contains a key: don't share it. Running the script again prints the same link.

<details>
<summary>▸ Manual steps (what configure-exit.sh does)</summary>

**6.1 Generate the keys** and note the values:

```bash
xray x25519            # PrivateKey = PRIV, Password = PUB (the public key)
xray uuid              # UUID
openssl rand -hex 8    # SID
```

**6.2 Write the config** (fill in the four values) and start Xray:

```bash
PRIV=...; UUID=...; SID=...; SNI=EXIT_SNI
jq -n --arg priv "$PRIV" --arg id "$UUID" --arg sid "$SID" --arg sni "$SNI" '{
  log: {loglevel:"warning", access:"none"},
  inbounds: [{tag:"from-ru", listen:"0.0.0.0", port:443, protocol:"vless",
    settings: {clients:[{id:$id, flow:"xtls-rprx-vision", email:"ru-bridge"}], decryption:"none"},
    streamSettings: {network:"tcp", security:"reality",
      realitySettings: {dest:($sni+":443"), serverNames:[$sni], privateKey:$priv, shortIds:[$sid]}},
    sniffing: {enabled:true, destOverride:["http","tls","quic"], routeOnly:true}}],
  outbounds: [{tag:"direct", protocol:"freedom"}, {tag:"block", protocol:"blackhole"}],
  routing: {rules:[{type:"field", ip:["geoip:private"], outboundTag:"block"},
                   {type:"field", protocol:["bittorrent"], outboundTag:"block"}]}
}' > /usr/local/etc/xray/config.json
xray run -test -config /usr/local/etc/xray/config.json && systemctl restart xray && systemctl is-active xray
```

**6.3 The bridge link** is these values in one line:

```text
vless://UUID@EXIT_IP:443?encryption=none&security=reality&sni=EXIT_SNI&fp=chrome&pbk=PUB&sid=SID&type=tcp&flow=xtls-rprx-vision#bridge
```

`configure-exit.sh` can take over a manual setup later: it reuses the keys from this config.
</details>

## Step 7. Install AmneziaWG on the RU server

**Where:** the AmneziaVPN app on your computer or phone (update it first).

1. **+** → **Self-hosted VPN** → enter `RU_IP`, user `root`, and the **private** key `~/.ssh/vpn-shared`. Paste the whole key, including the BEGIN/END lines. On a Mac, `pbcopy < ~/.ssh/vpn-shared` copies it.
2. Choose the **AmneziaWG** protocol and let the app install it. It runs in Docker on the RU server.

**See:** the app shows the server as connected. Don't test sites yet: until Step 8, phones go out directly through the RU IP.

## Step 8. Connect AmneziaWG to the exit server

**Where:** RU server. Paste the bridge link from Step 6 **inside single quotes**:

```bash
python3 configure-ru-awg.py 'vless://...#bridge'
```

The script finds the AmneziaWG container, writes the Xray config, sends the container's traffic into Xray (`awg-tproxy` service) and opens the AmneziaWG port in the firewall. **See:** a list of `OK` checks and `Result: everything is in place.`

<details>
<summary>▸ What the RU server does with the traffic</summary>

- Russian sites go out directly: `.ru`, `.su`, `.рф`, Russian IPs, plus VK, Yandex, Avito, Wildberries and 2GIS servers.
- Everything else goes to the exit server over VLESS + REALITY.
- Which sites people visit is not recorded (`log.access` = `none`).
- `systemctl stop awg-tproxy` switches the chain off: phones then go out directly through the RU IP.
</details>

<details>
<summary>▸ Manual steps (what configure-ru-awg.py does)</summary>

**8.1 Find the AmneziaWG container's UDP port and networks:**

```bash
docker ps --format '{{.Names}}\t{{.Ports}}'
docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{$v.IPAddress}}/{{$v.IPPrefixLen}} gw {{$v.Gateway}}{{"\n"}}{{end}}' amnezia-awg2
ip -br a | grep -E 'docker0|amn'
```

Note the UDP port (`AWG_PORT`) and, for each network, its subnet and the host interface with the gateway address. Usually: `bridge` = `172.17.0.0/16` on `docker0`, `amnezia-dns-net` = `172.29.172.0/24` on `amn0`.

**8.2 Xray config.** Take the values from the bridge link: `vless://UUID@EXIT_IP:443?...sni=EXIT_SNI...pbk=PUB&sid=SID...`

```bash
UUID=...; EXIT_IP=...; EXIT_SNI=...; PUB=...; SID=...
jq -n --arg ip "$EXIT_IP" --arg id "$UUID" --arg sni "$EXIT_SNI" --arg pbk "$PUB" --arg sid "$SID" '{
  log: {loglevel:"warning", access:"none"},
  dns: {servers:["https://1.1.1.1/dns-query","https://8.8.8.8/dns-query"], queryStrategy:"UseIPv4"},
  inbounds: [{tag:"phones", listen:"127.0.0.1", port:12345, protocol:"dokodemo-door",
    settings: {network:"tcp,udp", followRedirect:true},
    streamSettings: {sockopt:{tproxy:"tproxy"}},
    sniffing: {enabled:true, destOverride:["http","tls","quic"], routeOnly:true}}],
  outbounds: [
    {tag:"to-exit", protocol:"vless",
     settings: {vnext:[{address:$ip, port:443, users:[{id:$id, flow:"xtls-rprx-vision", encryption:"none"}]}]},
     streamSettings: {network:"tcp", security:"reality",
       realitySettings: {serverName:$sni, fingerprint:"chrome", publicKey:$pbk, shortId:$sid}}},
    {tag:"direct", protocol:"freedom", streamSettings:{sockopt:{domainStrategy:"UseIPv4"}}},
    {tag:"block", protocol:"blackhole"}],
  routing: {domainStrategy:"IPIfNonMatch", rules:[
    {type:"field", outboundTag:"direct", domain:["domain:ru","domain:su","domain:xn--p1ai",
      "domain:vk.com","domain:vk.me","domain:userapi.com","domain:vkuser.net","domain:mycdn.me","domain:okcdn.ru",
      "domain:yandex.net","domain:yandex.com","domain:yastatic.net",
      "domain:avito.st","domain:wbstatic.net","domain:wbbasket.ru","domain:2gis.com","domain:2gis.ru",
      "full:cp.cloudflare.com"]},
    {type:"field", outboundTag:"direct", ip:["geoip:ru","geoip:private"]},
    {type:"field", outboundTag:"to-exit", network:"tcp,udp"}]}
}' > /usr/local/etc/xray/config.json
xray run -test -config /usr/local/etc/xray/config.json && systemctl restart xray
ss -lntup | grep 12345      # 127.0.0.1:12345, tcp and udp
```

`listen` must be `127.0.0.1`: with `0.0.0.0` Xray opens an IPv6 socket that TPROXY doesn't deliver to.

**8.3 TPROXY: the container's traffic into Xray.** Use your subnets and interfaces from 8.1 in `NET1/IF1/NET2/IF2`:

```bash
cat > /usr/local/sbin/awg-tproxy <<'EOF'
#!/bin/sh
P=12345; M=1; T=100
NET1=172.17.0.0/16;   IF1=docker0
NET2=172.29.172.0/24; IF2=amn0
down() {
  while iptables -t mangle -D PREROUTING -i $IF1 -s $NET1 -j AWG_XRAY 2>/dev/null; do :; done
  while iptables -t mangle -D PREROUTING -i $IF2 -s $NET2 -j AWG_XRAY 2>/dev/null; do :; done
  iptables -t mangle -F AWG_XRAY 2>/dev/null; iptables -t mangle -X AWG_XRAY 2>/dev/null
  while ip rule del fwmark $M table $T 2>/dev/null; do :; done; ip route flush table $T 2>/dev/null
}
up() {
  sysctl -qw net.bridge.bridge-nf-call-iptables=0   # Docker sets 1, then TPROXY doesn't work
  down
  ip rule add fwmark $M table $T
  ip route add local 0.0.0.0/0 dev lo table $T
  iptables -t mangle -N AWG_XRAY
  iptables -t mangle -A AWG_XRAY -m conntrack --ctdir REPLY -j RETURN
  iptables -t mangle -A AWG_XRAY -d 10.0.0.0/8,100.64.0.0/10,127.0.0.0/8,169.254.0.0/16,172.16.0.0/12,192.168.0.0/16,224.0.0.0/3 -j RETURN
  iptables -t mangle -A AWG_XRAY -p tcp -j TPROXY --on-ip 127.0.0.1 --on-port $P --tproxy-mark $M
  iptables -t mangle -A AWG_XRAY -p udp -j TPROXY --on-ip 127.0.0.1 --on-port $P --tproxy-mark $M
  iptables -t mangle -A PREROUTING -i $IF1 -s $NET1 -j AWG_XRAY
  iptables -t mangle -A PREROUTING -i $IF2 -s $NET2 -j AWG_XRAY
}
case "$1" in up) up;; down) down;; *) echo "usage: $0 up|down"; exit 1;; esac
EOF
chmod +x /usr/local/sbin/awg-tproxy

cat > /etc/systemd/system/awg-tproxy.service <<'EOF'
[Unit]
Description=AmneziaWG -> Xray TPROXY
After=network-online.target ufw.service docker.service xray.service
Wants=network-online.target
PartOf=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/awg-tproxy up
ExecStop=/usr/local/sbin/awg-tproxy down

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload && systemctl enable awg-tproxy
```

**8.4 Firewall**, then restart Docker and the TPROXY service:

```bash
AWG_PORT=...
ufw allow $AWG_PORT/udp comment 'AmneziaWG'
ufw allow in on docker0 comment 'AWG -> Xray tproxy'
ufw allow in on amn0 comment 'AWG -> Xray tproxy'
# TPROXY'd packets keep their original destination; without this ufw drops them
grep -q 'mark --mark 0x1 -j ACCEPT' /etc/ufw/before.rules || \
  sed -i '0,/^-A ufw-before-input -i lo -j ACCEPT/s//-A ufw-before-input -m mark --mark 0x1 -j ACCEPT\n&/' /etc/ufw/before.rules
ufw reload
systemctl restart docker && sleep 3 && systemctl restart awg-tproxy
```

**8.5 Check:**

```bash
systemctl is-active xray awg-tproxy docker                 # active x3
sysctl net.bridge.bridge-nf-call-iptables                  # = 0
iptables -t mangle -S PREROUTING | grep -c AWG_XRAY        # number of container networks
iptables -S ufw-before-input | grep -c 'mark 0x1'          # 1
ip rule | grep 'fwmark 0x1'                                # fwmark 0x1 lookup 100
```
</details>

## Step 9. Users and phones

**9.1 One key per person.** In the AmneziaVPN app: the server → **Share** → AmneziaWG → enter a name → send the `vpn://` key through Telegram, WhatsApp or Signal, **not MAX**. Test your own key first.

**9.2 On each phone**, in [AmneziaVPN](https://amnezia.org) (menu names can differ slightly between versions):

1. **+** → insert the key → confirm, then connect and allow Android to create the VPN.
2. Split tunneling → **by apps** → mode **"selected apps without VPN"** → add **MAX**.
3. Split tunneling **by sites / IP addresses**: make sure it's **off**.

Then do the checks in [Protection against MAX](max-protection.md).

## Step 10. Test

**10.1 On a phone** with the VPN connected:

| Open | Should show |
| --- | --- |
| `ifconfig.me` | `EXIT_IP` |
| `yandex.ru/internet` | `RU_IP` |
| YouTube | Plays |
| MAX | Works |

If not, see [Wrong IP in the test](troubleshooting.md#wrong-ip-in-the-test). Don't use `2ip.ru` as a test: it can show `EXIT_IP` even when routing is right.

**10.2 On the RU server:** `python3 diagnose.py all` checks everything from the server side.

**10.3 Optional:** `reboot` the RU server and test again, to confirm everything comes back by itself.

**Done.** Next: [back up the exit server's keys](maintenance.md#backups).
