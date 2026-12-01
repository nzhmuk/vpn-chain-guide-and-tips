# Xray chain VPN: Russia → abroad

**English** | [Русский](README.ru.md)

A two-server VPN for people in Russia, built on [Xray](https://github.com/XTLS/Xray-core) (VLESS + REALITY), with scripts that automate the setup.

Phones connect only to a server in Russia (**RU server**). It sends Russian sites straight out and everything else to a second server abroad (**exit server**). Each user gets one key to paste into AmneziaVPN.

- Both links are VLESS + REALITY: to DPI they look like ordinary HTTPS visits to a normal website.
- Banks, Gosuslugi and other Russian sites see a Russian IP.
- Apps that report VPN use (for example the MAX messenger) are excluded from the VPN on the phone, so they never see either server.
- If the RU server gets blocked, you replace only that server. The exit server stays hidden and unchanged.

```mermaid
flowchart LR
    subgraph Phone
        A[AmneziaVPN]
        M[MAX app]
    end
    A -- VLESS + REALITY --> RU[RU server]
    RU -- direct --> RUS[Russian sites]
    RU -- "VLESS + REALITY (everything else)" --> EX[Exit server<br/>never exposed]
    EX --> F[Foreign sites]
    M -. "without VPN" .-> MS[MAX servers]
```

## Contents

| File | Where it runs | What it does |
| --- | --- | --- |
| `setup-server.sh` | Both servers | Updates the system, firewall, BBR, installs Xray |
| `scan-neighbors.sh` / `scan-neighbors.ps1` | Your computer (Mac, Linux / Windows) | Finds camouflage sites next to a server |
| `check-sni.sh` | Both servers | Tests candidate camouflage sites |
| `configure-exit.sh` | Exit server | Writes its config, prints a bridge link |
| `configure-ru.sh` | RU server | Writes its config from the bridge link |
| `vpn-users.sh` | RU server | Adds and removes users, prints keys, shows traffic |

**How to read the steps:** each step says **where** to run it, gives the commands, and says what you should **see**. Paste one code block at a time. If the result doesn't match, stop and check [Troubleshooting](#troubleshooting).

Placeholders: `RU_IP`, `EXIT_IP` (server IPs), `RU_SNI`, `EXIT_SNI` (camouflage sites, Step 5).

## Step 1. Create the two servers

**Where:** your providers' control panels.

| | RU server | Exit server |
| --- | --- | --- |
| Location | Moscow or St Petersburg | Any country outside Russia, ideally in the EU |
| Provider examples | Timeweb Cloud, Selectel | Vultr, DigitalOcean, Hetzner |
| OS | Debian 13 x64 | Debian 13 x64 |
| Size | 1 vCPU, 1 GB RAM, 10 GB disk | 1 vCPU, 1 GB RAM, 10 GB disk |
| Traffic | Unmetered, or at least 1 TB/month | Unmetered, or at least 1 TB/month |

- Pick **hourly billing** if you can: if an IP turns out to be blocked in Step 4, delete the server and create a new one at no cost.
- A large Russian provider is more likely to stay reachable during mobile-internet "whitelist" shutdowns.
- Russian providers can shut down a server used as a VPN. Treat the RU server as replaceable.

**Write down** both public IPs: `RU_IP` and `EXIT_IP`.

## Step 2. SSH access with your own key

**Where:** your computer. You'll then log in with `ssh vpn-ru` and `ssh vpn-exit`.

**2.1 Create a separate key** for these servers:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/vpn-shared -C "vpn-shared"
```

**2.2 Copy it to both servers.** This asks for the root password one last time:

```bash
ssh-copy-id -i ~/.ssh/vpn-shared.pub -o IdentitiesOnly=yes root@RU_IP
ssh-copy-id -i ~/.ssh/vpn-shared.pub -o IdentitiesOnly=yes root@EXIT_IP
```

On Windows (PowerShell), once per server:

```powershell
type $env:USERPROFILE\.ssh\vpn-shared.pub | ssh -o IdentitiesOnly=yes root@RU_IP "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys"
```

**2.3 Add both servers to `~/.ssh/config`, at the very top of the file**, above any `Include` lines and any `Host *` block. SSH uses the first value it finds, so a `Host *` placed earlier (for example from a work setup) would override these lines.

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

`ControlMaster no` turns off connection sharing. With sharing on, a new login silently reuses an old connection, so the key test below proves nothing, and closing one terminal can drop the others.

**2.4 Test the key:**

```bash
ssh -v vpn-ru exit 2>&1 | grep -E 'Authenticated|Permission denied'
ssh -v vpn-exit exit 2>&1 | grep -E 'Authenticated|Permission denied'
```

**See:** `Authenticated to ... using "publickey"` for both. Don't continue until you do.

**2.5 Turn off password login** on each server. Log in (`ssh vpn-ru`, then `ssh vpn-exit`) and run these lines **one at a time**:

```bash
echo 'PasswordAuthentication no' > /etc/ssh/sshd_config.d/00-nopass.conf
sshd -T | grep -i '^passwordauthentication'
systemctl restart ssh
```

The file name must start with `00-`. SSH uses the first value it finds and reads these files in alphabetical order, and many cloud images ship a `50-cloud-init.conf` that turns passwords **on**. A file named `99-...` would be ignored.

**See:** the second line prints `passwordauthentication no`. If it prints `yes`, run `grep -ri passwordauthentication /etc/ssh/sshd_config /etc/ssh/sshd_config.d/` and remove or fix the line that sets `yes`. The restart may end your session; just log in again, and check that `ssh vpn-ru` still logs in without a password.

Save `~/.ssh/vpn-shared` (the private key) in your password manager. Without it you can only get in through the provider's web console.

## Step 3. Prepare both servers

**3.1 Copy the scripts** from your computer (in the repository folder):

```bash
scp setup-server.sh check-sni.sh configure-exit.sh vpn-exit:
scp setup-server.sh check-sni.sh configure-ru.sh vpn-users.sh vpn-ru:
```

**3.2 Run the setup on the exit server.** Replace `RU_IP` with the RU server's IP; only that IP will be allowed to connect:

```bash
ssh vpn-exit
bash setup-server.sh exit RU_IP
```

**3.3 Run the setup on the RU server:**

```bash
ssh vpn-ru
bash setup-server.sh ru
```

Each run takes a few minutes. **See** at the end: `Done`, an Xray version, `TCP: bbr`, and firewall rules for your SSH port (22) and 443. Before closing the session, check in a second terminal that `ssh vpn-ru` / `ssh vpn-exit` still logs in.

The firewall opens SSH first and blocks everything else last, so you can't lock yourself out. If it happens anyway: provider's web console, `ufw disable`.

## Step 4. Check the exit server is reachable from Russia

The exit server's IP may already be blocked or throttled in Russia. Find out now, before configuring anything.

**4.1 On the exit server,** start a temporary test server with a 20 MB file. Leave it running:

```bash
mkdir -p /tmp/t && cd /tmp/t && head -c 20M /dev/urandom > test.bin
openssl req -x509 -newkey rsa:2048 -nodes -keyout k.pem -out c.pem -days 1 -subj "/CN=t" 2>/dev/null
openssl s_server -accept 443 -cert c.pem -key k.pem -WWW
```

**4.2 On the RU server,** replace `EXIT_IP` and run:

```bash
nc -vz -w 5 EXIT_IP 22
curl -k -o /dev/null --max-time 60 -w "HTTP %{http_code}, %{size_download} bytes in %{time_total}s\n" https://EXIT_IP/test.bin
```

| You see | Meaning |
| --- | --- |
| `succeeded!` and `HTTP 200, 20971520 bytes` in a few seconds | Good, continue |
| Timeouts | The IP is blocked in Russia: delete the exit server, create a new one, repeat |
| Download starts, then stops after a few KB | DPI throttles this provider: try another provider |

**4.3 Clean up on the exit server:** press Ctrl+C, then `rm -rf /tmp/t`.

## Step 5. Choose the camouflage sites

REALITY makes each server look like a real website (its "camouflage site", or SNI). The best choice is a modest site hosted **in the same data center** as your server. You need two: `RU_SNI` for the RU server and `EXIT_SNI` for the exit server. Avoid famous sites like `www.microsoft.com`: they are copied by many VPN users.

**5.1 Find candidates on your computer** (home network, not office: scanning can trigger security alerts). The scan takes a few minutes per server.

Mac / Linux (needs Go: `brew install go` or `sudo apt install golang-go`):

```bash
bash scan-neighbors.sh RU_IP ru
bash scan-neighbors.sh EXIT_IP exit
```

Windows (needs Go: `winget install GoLang.Go`, then open a new PowerShell window):

```powershell
powershell -ExecutionPolicy Bypass -File scan-neighbors.ps1 RU_IP ru
powershell -ExecutionPolicy Bypass -File scan-neighbors.ps1 EXIT_IP exit
```

**See:** a list of sites per server. Pick 3–4 from each, preferring `X25519MLKEM768`.

**5.2 Test them on the servers.** On the RU server, the RU candidates; on the exit server, the exit candidates:

```bash
bash check-sni.sh site1 site2 site3
```

| Verdict | Meaning |
| --- | --- |
| `GOOD (same network)` | Ideal: works and sits next to your server |
| `OK` | Works, but hosted elsewhere (weaker disguise) |
| `FAIL` | Don't use |

**5.3 Choose** the `GOOD` site with the lowest `TCP_MS` for each server, plus a backup. Then run `check-sni.sh` with your exit choice **on the RU server** too: it must not show `FAIL` there, because the RU → exit connection starts in Russia.

Xray may log a warning that a `.ru` site "will increase the likelihood of your server's IP being blocked by the GFW". The GFW is China's firewall; ignore it for Russia.

## Step 6. Configure the exit server

**Where:** exit server.

```bash
bash configure-exit.sh EXIT_SNI
```

**See:** `Exit server configured ... Xray is running` and a **bridge link** starting with `vless://` and ending with `#bridge`. Copy the whole line; you need it in Step 7. It contains a key, so don't share it.

The script generates and saves the keys itself; there is nothing to write down. Running it again keeps the same keys.

## Step 7. Configure the RU server

**Where:** RU server. Paste the bridge link **inside single quotes**:

```bash
bash configure-ru.sh RU_SNI 'vless://...#bridge'
```

**See:** `RU server configured ... Xray is running`.

What the config does: Russian sites (`.ru`, `.su`, `.рф`, Russian IPs, plus VK, Yandex, Avito and Wildberries image servers) go out directly from the RU server. Everything else goes to the exit server. Torrents and private addresses are blocked. Per-user traffic counting is on (see [Monitoring](#monitoring)).

## Step 8. Add users and send keys

**Where:** RU server. One user per person:

```bash
bash vpn-users.sh add alice
bash vpn-users.sh add bob
bash vpn-users.sh add phone3
```

**See:** for each user a key (`vless://...#name`) and a QR code. To show a key again later: `bash vpn-users.sh link alice`.

Test **your own key first** (Steps 9 and 10). Then send each key through Telegram, WhatsApp or Signal, **not MAX**.

## Step 9. Set up the phones

**Where:** each phone, in [AmneziaVPN](https://amnezia.org) (update it first). Menu names can differ slightly between versions.

1. Copy the key, then in AmneziaVPN tap **+** → insert key → confirm.
2. Tap connect and allow Android to create the VPN.
3. Split tunneling → **by apps** → mode **"selected apps without VPN"** → add **MAX**.
4. Split tunneling **by sites / IP addresses**: make sure it's **off**.
5. Reconnect.

## Step 10. Test

**Where:** the phone, with the VPN connected.

| Open | Should show | If not |
| --- | --- | --- |
| `ifconfig.me` | `EXIT_IP` | See [Troubleshooting](#troubleshooting) |
| `yandex.ru/internet` | `RU_IP` | Shows the phone's own IP: site-based split tunneling in Amnezia is on, turn it off |
| YouTube | Loads | See [Troubleshooting](#troubleshooting) |
| MAX | Works | Check it's in the "without VPN" list |

Don't use `2ip.ru` as a test: it seems to get the IP from a non-Russian server, so it can show `EXIT_IP` even when routing is right.

Testing from outside Russia is noticeably slower than it will be for users in Russia, because the traffic crosses the border twice.

## Protection against MAX

| What MAX may do | Protected? |
| --- | --- |
| See that a VPN is on (Android shows this to every app) | No, can't be hidden |
| Check its IP through several services to spot split routing | Yes, as long as MAX is excluded from the VPN |
| Use an open local proxy of the VPN app (`127.0.0.1`) to send traffic through your tunnel | Test it (below) |

**After setup and after every Amnezia update,** on one phone:

1. MAX is still in the "without VPN" list.
2. No open local proxy: with the VPN on, install Termux and run `pkg install nmap` then `nmap -p- 127.0.0.1`. **See:** no open ports. If 10808 or 10809 is open, turn off Amnezia's **Local Proxy** feature and scan again.

The only fully safe option is a separate phone for MAX with no VPN app. If something leaks anyway, the most MAX can learn is the RU server's IP: replace that server ([Maintenance](#maintenance)).

## Monitoring

| Command | Where | Shows |
| --- | --- | --- |
| `bash vpn-users.sh stats` | RU server | Traffic per user since the last Xray restart |
| `bash vpn-users.sh online` | RU server | Who is connected now (by IP) |
| `vnstat -d` / `vnstat -m` | Both | Total traffic per day / month (counts from setup day) |
| `nload` | Both | Live speed, `q` to quit |

Which sites people visit is not recorded. Turn on the access log only for troubleshooting (see below), then off again.

## Troubleshooting

First look on the server where the problem is: `systemctl status xray --no-pager` and `journalctl -u xray -e --no-pager`. The scripts test every new config before using it: if the test fails, the current config stays as it was. They also keep a backup of every config they replace (`/usr/local/etc/xray/config.json.bak.*`).

| Symptom | Fix |
| --- | --- |
| Phone can't connect at all | RU server: Xray running? `ufw status` shows 443? Re-import the key from `bash vpn-users.sh link NAME` |
| Russian sites work, foreign sites don't | Exit server: Xray running? `ufw status` allows `RU_IP`? Run `bash configure-exit.sh EXIT_SNI`, then `configure-ru.sh` again with the printed bridge link |
| Foreign sites start loading, then hang | DPI cuts the RU → exit link. Exit server: `bash configure-exit.sh EXIT_SNI --xhttp`, then RU server: `configure-ru.sh` with the new bridge link. Phone keys stay the same |
| Worked for days, then stopped | The camouflage site may be gone: `bash check-sni.sh SNI`. If `FAIL`, switch to your backup ([Maintenance](#maintenance)) |
| Everything feels slow | RU server: `sed -i 's/"IPIfNonMatch"/"AsIs"/' /usr/local/etc/xray/config.json && systemctl restart xray` (skips a DNS lookup per new site; reset if you run `configure-ru.sh` again) |
| SSH asks for a password or says "Too many authentication failures" | Step 2.3: the `vpn-ru` / `vpn-exit` blocks must be at the very top of `~/.ssh/config` |

**See where traffic goes** (RU server, temporarily):

```bash
python3 -c 'import json;p="/usr/local/etc/xray/config.json";c=json.load(open(p));c["log"]["access"]="/var/log/xray/access.log";json.dump(c,open(p,"w"),indent=2)' && systemctl restart xray
tail -f /var/log/xray/access.log
```

Each line shows a site and `[phones -> direct]` or `[phones -> to-exit]`. Ctrl+C to stop, then turn the log off:

```bash
python3 -c 'import json;p="/usr/local/etc/xray/config.json";c=json.load(open(p));c["log"].pop("access",None);json.dump(c,open(p,"w"),indent=2)' && systemctl restart xray
```

## Maintenance

| Task | Where | Command |
| --- | --- | --- |
| Add a user | RU | `bash vpn-users.sh add NAME` |
| Remove a user or a leaked key | RU | `bash vpn-users.sh remove NAME` |
| Show all keys | RU | `bash vpn-users.sh links` |
| Change the RU camouflage site | RU | `bash configure-ru.sh NEW_SNI 'BRIDGE_LINK'`, then send everyone new keys (`links`) |
| Change the exit camouflage site | Exit, then RU | `bash configure-exit.sh NEW_SNI`, then `configure-ru.sh` with the new bridge link. Phone keys stay the same |
| Show the bridge link again | Exit | `bash configure-exit.sh EXIT_SNI` (same site, keys are kept) |

**Monthly updates (both servers):**

```bash
apt update && apt full-upgrade -y
bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
systemctl restart xray
```

Security updates also install automatically every day. After updating Xray, check that a phone still connects.

**Backups** (from your computer, after every change; they contain private keys, so keep them in a password manager or an encrypted folder, never in this repository):

```bash
scp vpn-ru:/usr/local/etc/xray/config.json ~/vpn-ru-config.json
scp vpn-exit:/usr/local/etc/xray/config.json ~/vpn-exit-config.json
```

**Replace a blocked RU server:**

1. Create the new server and run Steps 1–3 for it. On the exit server, swap the firewall rule: `ufw delete allow from OLD_RU_IP to any port 443 proto tcp`, then `ufw allow from NEW_RU_IP to any port 443 proto tcp`.
2. Copy your RU backup to `/usr/local/etc/xray/config.json` on the new server. This keeps all users.
3. Choose a new `RU_SNI` next to the new server (Step 5), then run `configure-ru.sh` with it and the bridge link (show it with `bash configure-exit.sh EXIT_SNI` on the exit server).
4. Send everyone their new key: `bash vpn-users.sh links`. The IP inside the keys has changed.

**Moving a hand-made setup to the scripts:** run `configure-exit.sh` and `configure-ru.sh` with the same sites as now. They reuse the existing keys and users (the phone inbound must have the tag `phones`, the exit inbound the tag `from-ru`), so existing keys keep working.

## Sources

- [Xray-core](https://github.com/XTLS/Xray-core) and [Xray documentation](https://xtls.github.io)
- [RealiTLScanner](https://github.com/XTLS/RealiTLScanner)
- [AmneziaVPN: connecting via text key](https://docs.amnezia.org/documentation/instructions/connect-via-text-key)
- [AmneziaVPN: split tunneling](https://docs.amnezia.org/documentation/instructions/vpn-split-tunneling)
