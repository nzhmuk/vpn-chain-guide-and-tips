# Troubleshooting

**English** | [Русский](troubleshooting.ru.md) · [← Back to README](../README.md)

Find your symptom below. Within each section, the causes are listed from most to least likely: check them in order.

## Contents

- [First checks](#first-checks)
- [Phone can't connect](#phone-cant-connect)
- [Russian sites work, foreign sites don't](#russian-sites-work-foreign-sites-dont)
- [Foreign sites start loading, then hang](#foreign-sites-start-loading-then-hang)
- [YouTube doesn't work, other sites do](#youtube-doesnt-work-other-sites-do)
- [Wrong IP in the test](#wrong-ip-in-the-test)
- [Everything is slow](#everything-is-slow)
- [Worked for days, then stopped](#worked-for-days-then-stopped)
- [SSH problems](#ssh-problems)
- [Setup and scan problems](#setup-and-scan-problems)
- [Script error messages](#script-error-messages)
- [Roll back to a previous config](#roll-back-to-a-previous-config)
- [See where traffic goes](#see-where-traffic-goes)

## First checks

On the server where the problem is, run the automatic check. It changes nothing and takes a few seconds:

```bash
python3 diagnose.py
```

It checks Xray, the config, the firewall, the camouflage sites, the link to the exit server and recent errors, and marks each line `OK`, `WARN` or `FAIL`. Start with the `FAIL` lines: each one says what to do. On the RU server, `python3 diagnose.py all` also tests the whole chain and its speed. All commands: [diagnose.py](scripts.md#diagnosepy).

The same by hand:

```bash
systemctl status xray --no-pager      # should say "active (running)"
journalctl -u xray -e --no-pager      # the latest Xray messages, errors at the end
ufw status                            # firewall rules
```

## Phone can't connect

AmneziaVPN doesn't connect at all, or connects but nothing loads.

1. **Xray isn't running on the RU server.** Run the [first checks](#first-checks) on the RU server. If Xray failed to start, the error is at the end of `journalctl`.
2. **Port 443 is closed.** `ufw status` on the RU server must show `443/tcp ALLOW Anywhere`. If not: `ufw allow 443/tcp`.
3. **The key is outdated or damaged.** Show it again with `bash vpn-users.sh link NAME`, delete the old connection in Amnezia and import the key again. Keys change when the RU camouflage site or the RU server changes.
4. **The camouflage site is gone.** On the RU server: `python3 diagnose.py check RU_SNI`. If `FAIL`, [change the camouflage site](maintenance.md#change-a-camouflage-site).
5. **The RU server's IP is blocked.** Try a different network (home Wi-Fi instead of mobile data, or another operator). If it works elsewhere, the IP is blocked on that network: [replace the RU server](maintenance.md#replace-a-blocked-ru-server).

## Russian sites work, foreign sites don't

The phone reaches the RU server, but the RU → exit link doesn't work.

1. **Xray isn't running on the exit server.** Run the [first checks](#first-checks) on the exit server.
2. **The exit firewall doesn't allow the RU server.** `ufw status` on the exit server must show `443/tcp ALLOW RU_IP`. After replacing the RU server, this rule must be updated: see [Replace a blocked RU server](maintenance.md#replace-a-blocked-ru-server).
3. **The bridge link on the RU server is outdated**, for example after `--new-keys` or `--xhttp`. On the exit server run `bash configure-exit.sh EXIT_SNI` (with the same options as before), then on the RU server `bash configure-ru.sh RU_SNI 'NEW_BRIDGE_LINK'`.
4. **The exit server's IP got blocked in Russia.** Repeat the test from [Setup, Step 4](setup.md#step-4-check-the-exit-server-is-reachable-from-russia). Stop Xray on the exit server for the test (`systemctl stop xray`) and start it again afterwards (`systemctl start xray`). If the IP is blocked, create a new exit server and run Steps 3, 6 and 7 for it. Phone keys stay the same.

## Foreign sites start loading, then hang

Pages start opening, then stop. Large downloads break off after a few KB. This usually means DPI is cutting the RU → exit link. Switch it to the XHTTP transport:

```bash
bash configure-exit.sh EXIT_SNI --xhttp          # exit server: prints a new bridge link
bash configure-ru.sh RU_SNI 'NEW_BRIDGE_LINK'    # RU server
```

Phone keys stay the same. If it doesn't help, the exit provider may be throttled in Russia: try an exit server at a different provider.

## YouTube doesn't work, other sites do

YouTube is throttled in Russia, so any YouTube traffic that leaves the RU server directly instead of going through the exit server is slow or broken. Check on the RU server, in this order:

1. **The chain itself.** `python3 diagnose.py chain`. The YouTube lines must answer and show `via exit`. If they `FAIL`, see [Russian sites work, foreign sites don't](#russian-sites-work-foreign-sites-dont).
2. **The route of the video servers.** `python3 diagnose.py route youtube.com googlevideo.com ytimg.com`. Everything must be `via exit` in both columns. If `BY IP` shows `direct`, the video servers' addresses are Russian (Google caches inside Russian networks) and go out directly, where they are throttled. The `geoip:ru` rule in the RU config sends them there.
3. **The speed.** `python3 diagnose.py speed`. Below 10 Mbit/s through the chain, videos stutter: see [Everything is slow](#everything-is-slow).
4. **What the phones really do.** `python3 diagnose.py watch 30`, and ask someone to watch a video in the meantime. This restarts Xray twice. The summary says whether the phones send YouTube through the exit server, directly, or not through the VPN at all (then it's a phone setting: check that split tunneling by sites is off in Amnezia).

## Wrong IP in the test

| Site | Shows | Cause and fix |
| --- | --- | --- |
| `ifconfig.me` | The phone's own IP | The VPN isn't connected, or the browser is in the "without VPN" list in Amnezia |
| `yandex.ru/internet` | The phone's own IP | Split tunneling **by sites** is on in Amnezia: turn it off (only split tunneling **by apps** should be on) |
| `yandex.ru/internet` | `EXIT_IP` | The RU server sends Russian sites to the exit server. Check that the config was made by `configure-ru.sh`, and [see where traffic goes](#see-where-traffic-goes) |
| `2ip.ru` | `EXIT_IP` | Not a problem: this site appears to detect the IP through a foreign server. Don't use it as a test |

## Everything is slow

1. **You're testing from outside Russia.** The traffic then crosses the border twice. Users in Russia will see better speeds.
2. **The RU → exit link or the exit provider is slow.** Run `python3 diagnose.py speed` on the RU server and then on the exit server. Fast on the exit server but slow through the chain: the link between them is the problem (try `configure-exit.sh --xhttp`, or another exit provider). Slow on the exit server too: the exit provider is slow.
3. **DNS lookups on the RU server.** To decide whether a site is Russian, the RU server looks up its IP. These lookups go to Cloudflare / Google DNS **through the exit server**, which adds a delay to every new site. You can turn the lookups off:

   ```bash
   sed -i 's/"IPIfNonMatch"/"AsIs"/' /usr/local/etc/xray/config.json && systemctl restart xray
   ```

   **Trade-off:** after this, only sites with Russian domains (`.ru`, `.su`, `.рф` and the listed services) go out directly. A Russian site on a `.com` domain will go through the exit server and see a foreign IP. Running `configure-ru.sh` again undoes this change.
4. **The server is overloaded.** Check live speed with `nload` and CPU with `top` on both servers. 1 vCPU is enough for a family, not for dozens of active users.

## Worked for days, then stopped

1. **The camouflage site is gone or changed.** `python3 diagnose.py check SNI` on the server. If `FAIL`, switch to your backup site: [change a camouflage site](maintenance.md#change-a-camouflage-site).
2. **The RU server's IP got blocked.** See [Phone can't connect](#phone-cant-connect), point 5.
3. **The provider shut down the server.** Check the provider's control panel and email.
4. **An update broke Xray.** The [first checks](#first-checks) will show the error. If the config is the problem, [roll back to a previous config](#roll-back-to-a-previous-config).

## SSH problems

| Symptom | Fix |
| --- | --- |
| SSH asks for a password, or says "Too many authentication failures" | The `vpn-ru` / `vpn-exit` blocks must be at the very top of `~/.ssh/config`, above `Include` and `Host *` ([Setup, Step 2.3](setup.md#step-2-ssh-access-with-your-own-key)) |
| `sshd -T` still prints `passwordauthentication yes` after Step 2.5 | Another file turns passwords on. Find it: `grep -ri passwordauthentication /etc/ssh/sshd_config /etc/ssh/sshd_config.d/`. Delete that line or change it to `no`, then `systemctl restart ssh` |
| "REMOTE HOST IDENTIFICATION HAS CHANGED" | Normal after recreating a server with the same IP. On your computer: `ssh-keygen -R RU_IP` (or `EXIT_IP`), then log in again |
| Locked out after the firewall setup | Provider's web console, log in as root, `ufw disable`. Then check the SSH port and run `setup-server.sh` again |
| Lost the private key | Provider's web console, add a new public key to `/root/.ssh/authorized_keys` |

## Setup and scan problems

| Symptom | Fix |
| --- | --- |
| `python3: command not found` / Windows opens the Microsoft Store | Install Python: `brew install python`, `sudo apt install python3`, `winget install Python.Python.3.12`. On Windows, open a new PowerShell window afterwards and use `py` |
| `this Python has no TLS 1.3 support` | The Python that came with the system is too old (common on older Macs). Install a current one: `brew install python`, then run `python3` again |
| Scan: "Answered with TLS: 0" | Check your internet connection. Some home providers block scanning: try another network (for example, a phone hotspot) |
| Scan: no candidates | The data center has few suitable sites. Look through `scan-NAME.csv` yourself for `TLSv1.3` + `h2` rows, or accept an `OK` site in `diagnose.py check` |
| `diagnose.py check`: every site `FAIL` | Check the server can reach the internet: `curl -I https://www.debian.org`. If that works, the candidates really don't fit; the reason is after `FAIL:` |
| `setup-server.sh` stops on an `apt` error | Usually a temporary mirror problem. Wait a minute and run it again |

## Script error messages

| Message | Meaning and fix |
| --- | --- |
| `run as root` | Log in as root (`ssh vpn-ru`), or prefix the command with `sudo` |
| `new config failed the test - the current config was not changed` | The new config was rejected by Xray. Nothing changed and the VPN keeps working. The reason is in the line above the message. Often an old Xray: update it ([Maintenance](maintenance.md#updates)) |
| `Xray did not start` | The config passed the test, but Xray didn't start. See `journalctl -u xray -e --no-pager`. Often port 443 is used by another program: `ss -tlnp 'sport = :443'` |
| `could not detect this server's public IP` | Give it yourself: `EXIT_IP=x.x.x.x bash configure-exit.sh EXIT_SNI` |
| `could not read or generate the keys` | `xray x25519` doesn't work: Xray isn't installed or is too old. Run `setup-server.sh` again |
| `the second argument must be the vless:// bridge link` | Copy the bridge link from `configure-exit.sh` output again, starting with `vless://` |
| `bridge link has no 'security'` (or `'pbk'`, `'sni'`, `'sid'`) | The link is cut off. Most often the single quotes are missing, so the shell cut the link at the first `&`. Put the whole link inside `'...'` |
| `config.json not found - run configure-ru.sh first` | `vpn-users.sh` runs before the RU server is configured: do [Setup, Step 7](setup.md#step-7-configure-the-ru-server) first |
| `no inbound with tag 'phones'` | The config wasn't made by `configure-ru.sh`. Run `configure-ru.sh` (it keeps users from a hand-made config if the inbound has the tag `phones`) |
| `user 'NAME' already exists` / `no user 'NAME'` | Check the names with `bash vpn-users.sh list` |
| `statistics are off in this config` | The config is older or hand-made. Run `configure-ru.sh` once: it keeps the users and turns statistics on |

## Roll back to a previous config

Every script keeps the replaced config as `config.json.bak.DATE-TIME`. To go back:

```bash
cd /usr/local/etc/xray
ls -lt config.json.bak.*                              # newest first
cp config.json.bak.YYYYMMDD-HHMMSS config.json        # choose one from the list
xray run -test -config config.json && systemctl restart xray
```

## See where traffic goes

On the RU server, temporarily. Turn on the access log:

```bash
python3 -c 'import json;p="/usr/local/etc/xray/config.json";c=json.load(open(p));c["log"]["access"]="/var/log/xray/access.log";json.dump(c,open(p,"w"),indent=2)' && systemctl restart xray
tail -f /var/log/xray/access.log
```

Each line shows a site and `[phones -> direct]` (out from Russia) or `[phones -> to-exit]` (through the exit server). Press Ctrl+C to stop, then **turn the log off** again: it records which sites people visit.

```bash
python3 -c 'import json;p="/usr/local/etc/xray/config.json";c=json.load(open(p));c["log"].pop("access",None);json.dump(c,open(p,"w"),indent=2)' && systemctl restart xray
```
