# Setup

**English** | [Русский](setup.ru.md) · [← Back to README](../README.md)

Building the VPN from scratch: 10 steps, about an hour.

**How to read the steps:** each step says **where** to run it, gives the commands, and says what you should **see**. Paste one code block at a time. If the result doesn't match, stop and check [Troubleshooting](troubleshooting.md). Sections marked ▸ are explanations: open them if you want to know why.

**Placeholders:** `RU_IP`, `EXIT_IP` (server IPs), `RU_SNI`, `EXIT_SNI` (camouflage sites, chosen in Step 5).

## Contents

1. [Create the two servers](#step-1-create-the-two-servers)
2. [SSH access with your own key](#step-2-ssh-access-with-your-own-key)
3. [Prepare both servers](#step-3-prepare-both-servers)
4. [Check the exit server is reachable from Russia](#step-4-check-the-exit-server-is-reachable-from-russia)
5. [Choose the camouflage sites](#step-5-choose-the-camouflage-sites)
6. [Configure the exit server](#step-6-configure-the-exit-server)
7. [Configure the RU server](#step-7-configure-the-ru-server)
8. [Add users and send keys](#step-8-add-users-and-send-keys)
9. [Set up the phones](#step-9-set-up-the-phones)
10. [Test](#step-10-test)

## Step 1. Create the two servers

**Where:** your providers' control panels.

| | RU server | Exit server |
| --- | --- | --- |
| Location | Moscow or St Petersburg | Any country outside Russia, ideally in the EU |
| Provider examples | Timeweb Cloud, Selectel | Vultr, DigitalOcean, Hetzner |
| OS | Debian 13 x64 | Debian 13 x64 |
| Size | 1 vCPU, 1 GB RAM, 10 GB disk | 1 vCPU, 1 GB RAM, 10 GB disk |
| Traffic | Unmetered, or at least 1 TB/month | Unmetered, or at least 1 TB/month |

- Pick **hourly billing** if you can: if an IP turns out to be blocked in Step 4, delete the server and create a new one at almost no cost.
- A large Russian provider is more likely to stay reachable during mobile-internet "whitelist" shutdowns.
- Russian providers can shut down a server used as a VPN. Treat the RU server as replaceable.

**Write down** both public IPs: `RU_IP` and `EXIT_IP`.

## Step 2. SSH access with your own key

**Where:** your computer. After this step you log in with `ssh vpn-ru` and `ssh vpn-exit`.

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

**2.3 Add both servers to `~/.ssh/config`, at the very top of the file**, above any `Include` lines and any `Host *` block:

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

<details>
<summary>▸ Why at the top, and why <code>ControlMaster no</code></summary>

SSH uses the first value it finds for each setting. A `Host *` block placed earlier (for example from a work setup) would override these lines.

`ControlMaster no` turns off connection sharing. With sharing on, a new login silently reuses an old connection, so the key test below proves nothing, and closing one terminal can drop the others.
</details>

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

**See:** the second line prints `passwordauthentication no`. The restart may end your session; log in again and check that `ssh vpn-ru` still works without a password. If it prints `yes`, see [SSH problems](troubleshooting.md#ssh-problems).

<details>
<summary>▸ Why the file name starts with <code>00-</code></summary>

SSH reads the files in `sshd_config.d/` in alphabetical order and keeps the first value it finds. Many cloud images ship a `50-cloud-init.conf` that turns passwords **on**. A file named `99-...` would be read after it and ignored.
</details>

**2.6 Save the private key** `~/.ssh/vpn-shared` in your password manager. Without it you can only get in through the provider's web console.

## Step 3. Prepare both servers

**3.1 Copy the scripts** from your computer (run in the repository folder):

```bash
scp scripts/setup-server.sh scripts/diagnose.py scripts/configure-exit.sh vpn-exit:
scp scripts/setup-server.sh scripts/diagnose.py scripts/configure-ru.sh scripts/vpn-users.sh vpn-ru:
```

The scripts land in root's home folder on each server, so from here on they are run as `bash NAME.sh` (and `python3 diagnose.py`).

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

Each run takes a few minutes. **See** at the end: `Done`, an Xray version, `TCP: bbr`, and firewall rules for your SSH port (22) and 443.

Before closing the session, check in a second terminal that `ssh vpn-ru` / `ssh vpn-exit` still logs in. The firewall can't lock you out (SSH is allowed before anything is blocked), but if it happens anyway: provider's web console, `ufw disable`.

Details: [setup-server.sh](scripts.md#setup-serversh).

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

REALITY makes each server look like a real website, its "camouflage site" (SNI). You need two: `RU_SNI` for the RU server and `EXIT_SNI` for the exit server.

<details>
<summary>▸ What makes a good camouflage site</summary>

The best choice is a modest site hosted **in the same data center** as your server: to an observer, connections to your server then look like visits to a site that really lives there. Avoid famous sites like `www.microsoft.com`: many VPN users copy them, so they draw attention.

The site must support TLS 1.3 and HTTP/2 and have a valid certificate.
</details>

**5.1 Find candidates on your computer**, from the repository folder. Use your home network, not an office one: scanning can trigger security alerts. The scan takes about a minute per server.

Mac / Linux (Python 3 is usually already installed; if not: `brew install python` or `sudo apt install python3`):

```bash
python3 scripts/diagnose.py scan RU_IP ru
python3 scripts/diagnose.py scan EXIT_IP exit
```

Windows (needs Python: `winget install Python.Python.3.12`, then open a new PowerShell window):

```powershell
py scripts\diagnose.py scan RU_IP ru
py scripts\diagnose.py scan EXIT_IP exit
```

**See:** a list of candidate sites per server, and a ready `check` command with the first four. Pick 3–4 from each list.

**5.2 Test them on the servers.** On the RU server, the RU candidates; on the exit server, the exit candidates:

```bash
python3 diagnose.py check site1 site2 site3
```

| Verdict | Meaning |
| --- | --- |
| `GOOD (same network)` | Ideal: works and sits next to your server |
| `OK` | Works, but hosted elsewhere (weaker disguise) |
| `FAIL` | Don't use |

**5.3 Choose** the `GOOD` site with the lowest `TCP_MS` for each server, plus a backup. Then run `python3 diagnose.py check` with your exit choice **on the RU server** too: it must not show `FAIL` there, because the RU → exit connection starts in Russia.

Xray may log a warning that a `.ru` site "will increase the likelihood of your server's IP being blocked by the GFW". The GFW is China's firewall; ignore it for Russia.

Details: [diagnose.py](scripts.md#diagnosepy).

## Step 6. Configure the exit server

**Where:** exit server.

```bash
bash configure-exit.sh EXIT_SNI
```

**See:** `Exit server configured ... Xray is running` and a **bridge link** starting with `vless://` and ending with `#bridge`. Copy the whole line; you need it in Step 7. It contains a key, so don't share it.

The script generates and saves the keys itself; there is nothing to write down. Running it again keeps the same keys and prints the same link.

Details: [configure-exit.sh](scripts.md#configure-exitsh).

## Step 7. Configure the RU server

**Where:** RU server. Paste the bridge link **inside single quotes**:

```bash
bash configure-ru.sh RU_SNI 'vless://...#bridge'
```

**See:** `RU server configured ... Xray is running`.

<details>
<summary>▸ What the RU config does</summary>

- Russian sites go out directly from the RU server: `.ru`, `.su`, `.рф`, Russian IPs, plus VK, Yandex, Avito and Wildberries image servers.
- Everything else goes to the exit server.
- Torrents and private addresses are blocked.
- Per-user traffic counting is on (see [Monitoring](maintenance.md#monitoring)).
</details>

Details: [configure-ru.sh](scripts.md#configure-rush).

## Step 8. Add users and send keys

**Where:** RU server. One user per person:

```bash
bash vpn-users.sh add alice
bash vpn-users.sh add bob
```

**See:** for each user a key (`vless://...#name`) and a QR code. To show a key again later: `bash vpn-users.sh link alice`.

Test **your own key first** (Steps 9 and 10). Then send each key through Telegram, WhatsApp or Signal, **not MAX**.

Details: [vpn-users.sh](scripts.md#vpn-userssh).

## Step 9. Set up the phones

**Where:** each phone, in [AmneziaVPN](https://amnezia.org) (update it first). Menu names can differ slightly between versions.

1. Copy the key, then in AmneziaVPN tap **+** → insert key → confirm.
2. Tap connect and allow Android to create the VPN.
3. Split tunneling → **by apps** → mode **"selected apps without VPN"** → add **MAX**.
4. Split tunneling **by sites / IP addresses**: make sure it's **off**.
5. Reconnect.

Then do the checks in [Protection against MAX](max-protection.md#checks-after-setup-and-after-every-amnezia-update).

## Step 10. Test

**Where:** the phone, with the VPN connected.

| Open | Should show | If not |
| --- | --- | --- |
| `ifconfig.me` | `EXIT_IP` | [Wrong IP in the test](troubleshooting.md#wrong-ip-in-the-test) |
| `yandex.ru/internet` | `RU_IP` | [Wrong IP in the test](troubleshooting.md#wrong-ip-in-the-test) |
| YouTube | Loads | [Foreign sites don't work](troubleshooting.md#russian-sites-work-foreign-sites-dont) |
| MAX | Works | Check it's in the "without VPN" list |

Don't use `2ip.ru` as a test: it seems to get the IP from a non-Russian server, so it can show `EXIT_IP` even when routing is right.

Testing from outside Russia is noticeably slower than it will be for users in Russia, because the traffic crosses the border twice.

The server side can be checked without a phone too: `python3 diagnose.py all` on the RU server (see [diagnose.py](scripts.md#diagnosepy)).

**Done.** Next: [back up the configs](maintenance.md#backups) and keep [Maintenance](maintenance.md) at hand.
