# Troubleshooting

**English** | [Русский](troubleshooting.ru.md) · [← Back to README](../README.md)

Find your symptom below. Causes are listed from most to least likely: check them in order.

## Contents

- [First checks](#first-checks)
- [Phone can't connect](#phone-cant-connect)
- [Connected, but nothing loads](#connected-but-nothing-loads)
- [Russian sites work, foreign sites don't](#russian-sites-work-foreign-sites-dont)
- [Foreign sites start loading, then hang](#foreign-sites-start-loading-then-hang)
- [YouTube doesn't work, other sites do](#youtube-doesnt-work-other-sites-do)
- [Wrong IP in the test](#wrong-ip-in-the-test)
- [Everything is slow](#everything-is-slow)
- [Who is connected](#who-is-connected)
- [SSH problems](#ssh-problems)
- [Script error messages](#script-error-messages)
- [Roll back](#roll-back)

## First checks

On the RU server (and, for exit problems, on the exit server). Changes nothing, takes a few seconds:

```bash
python3 diagnose.py
```

Start with the `FAIL` lines: each says what to do. `python3 diagnose.py all` also tests the whole chain and its speed. By hand: `systemctl status xray awg-tproxy --no-pager`, `journalctl -u xray -e --no-pager`.

## Phone can't connect

The app doesn't connect, or `awg-monitor.sh` shows the user as `offline` with no recent handshake.

1. **AmneziaWG isn't running.** `python3 diagnose.py` shows whether the container runs. `docker ps -a` lists it even when stopped. If it's gone, install AmneziaWG again in the app, then run `configure-ru-awg.py` again.
2. **The UDP port is closed.** `diagnose.py` checks ufw. Also check the firewall in the provider's control panel, if it has one.
3. **The key is outdated.** Share a new key from the app and import it again.
4. **AmneziaWG is blocked on that network.** Try another network (Wi-Fi instead of mobile data, another operator). If it's blocked everywhere, switch to [Plan B](../plan-b/README.md).
5. **The RU server's IP is blocked.** [Replace the RU server](maintenance.md#replace-a-blocked-ru-server).

## Connected, but nothing loads

The phone has a handshake, but no site opens: the traffic gets lost between AmneziaWG and Xray.

1. Run `python3 diagnose.py`. Most causes show up in its "AmneziaWG" section, each with a fix.
2. If it shows nothing, find where the packets stop. Run this on the RU server and reload a page on the phone during the 25 seconds:

   ```bash
   iptables -t mangle -Z AWG_XRAY
   iptables -t mangle -I INPUT 1 -m mark --mark 1 -m comment --comment dbg
   nstat -n; echo "reload a page on the phone"; sleep 25
   iptables -t mangle -L AWG_XRAY -v -n | grep TPROXY      # 1. caught by TPROXY?
   iptables -t mangle -L INPUT -v -n | grep dbg            # 2. delivered locally?
   nstat | grep -E 'UdpNoPorts|ListenDrops'                # 3. socket lookup failed?
   iptables -t mangle -D INPUT -m mark --mark 1 -m comment --comment dbg
   ```

| What you see | Cause | Fix |
| --- | --- | --- |
| TPROXY counters stay 0 | The container's networks changed (AmneziaWG reinstalled) | `python3 configure-ru-awg.py 'BRIDGE_LINK'` |
| Counted in INPUT, `UdpNoPorts` grows | Docker set `bridge-nf-call-iptables` back to 1 | `systemctl restart awg-tproxy` |
| Works only with ufw off | The TPROXY rule in `/etc/ufw/before.rules` is missing | Run `configure-ru-awg.py` again |
| Xray gets the traffic, sites fail | The link to the exit server | [Russian sites work, foreign sites don't](#russian-sites-work-foreign-sites-dont) |

To see what Xray does, temporarily set `"loglevel": "debug"` in `/usr/local/etc/xray/config.json`, run `systemctl restart xray` and `journalctl -u xray -f`. Set it back to `warning` afterwards.

## Russian sites work, foreign sites don't

The RU server works, the link to the exit server doesn't. `python3 diagnose.py` on the RU server checks the link ("Link to the exit server").

1. **Xray isn't running on the exit server.** Run `python3 diagnose.py` there.
2. **The exit firewall doesn't allow the RU server.** `ufw status` on the exit server must show `443/tcp ALLOW RU_IP`. After replacing the RU server, update the rule ([Maintenance](maintenance.md#replace-a-blocked-ru-server)).
3. **The bridge link is outdated** (after `--new-keys` or `--xhttp`). Exit server: `bash configure-exit.sh EXIT_SNI` (same options as before). RU server: `python3 configure-ru-awg.py 'NEW_BRIDGE_LINK'`.
4. **The exit server's IP got blocked in Russia.** Repeat [Setup, Step 4](setup.md#step-4-check-the-exit-server-is-reachable-from-russia), with Xray stopped on the exit server for the test (`systemctl stop xray`, then `systemctl start xray`). If it's blocked, create a new exit server (Setup Steps 3–6), then run `configure-ru-awg.py` with its bridge link. Phone keys stay the same.
5. **The camouflage site is gone.** `python3 diagnose.py check EXIT_SNI`. If `FAIL`, [change it](maintenance.md#change-the-exit-camouflage-site).

## Foreign sites start loading, then hang

Usually DPI cutting the RU → exit link. Switch it to XHTTP:

```bash
bash configure-exit.sh EXIT_SNI --xhttp               # exit server: prints a new bridge link
python3 configure-ru-awg.py 'NEW_BRIDGE_LINK'         # RU server
```

Phone keys stay the same. If it doesn't help, try an exit server at another provider.

## YouTube doesn't work, other sites do

YouTube is throttled in Russia, so any YouTube traffic that leaves the RU server directly is slow or broken. On the RU server:

1. `python3 diagnose.py chain`: the YouTube rows must answer and say `via exit`.
2. `python3 diagnose.py route youtube.com googlevideo.com ytimg.com`: `via exit` in both columns. `direct` in `BY IP` means Google caches inside Russia; the `geoip:ru` rule sends them out directly.
3. `python3 diagnose.py speed`: below 10 Mbit/s through the chain, videos stutter.
4. `python3 diagnose.py watch 30`, while someone watches a video. Restarts Xray twice. The summary shows whether YouTube goes through the exit server, directly, or not through the VPN at all.

## Wrong IP in the test

| Site | Shows | Cause and fix |
| --- | --- | --- |
| `ifconfig.me` | The phone's own IP | VPN off, or the browser is in the "without VPN" list |
| `ifconfig.me` | `RU_IP` | The chain is off: `systemctl restart awg-tproxy` on the RU server, then `python3 diagnose.py` |
| `yandex.ru/internet` | The phone's own IP | Split tunneling **by sites** is on in Amnezia: turn it off |
| `yandex.ru/internet` | `EXIT_IP` | Russian sites go to the exit server: check with `python3 diagnose.py route yandex.ru` |

## Everything is slow

1. **You're testing from outside Russia.** The traffic crosses the border twice; users in Russia get better speeds.
2. **The RU → exit link or the exit provider.** `python3 diagnose.py speed` on both servers. Fast on the exit server but slow through the chain: the link is the problem (try `--xhttp`, or another exit provider). Slow on the exit server too: the exit provider is slow.
3. **DNS lookups.** To decide whether a site is Russian, the RU server looks up its IP through the exit server. To skip this: `sed -i 's/"IPIfNonMatch"/"AsIs"/' /usr/local/etc/xray/config.json && systemctl restart xray`. Trade-off: a Russian site on a `.com` domain then goes through the exit server. `configure-ru-awg.py` undoes it.
4. **The server is overloaded.** `nload` and `top` on both servers.

## Who is connected

On the RU server:

```bash
bash awg-monitor.sh
```

The list shows each key's name, `● online` / `○ offline`, time since the last handshake, total traffic and the phone's address. Enter a number to watch one user live, `a` for all. A phone that is connected but idle can show `offline`: handshakes happen only when there is traffic.

## SSH problems

| Symptom | Fix |
| --- | --- |
| Asks for a password, or "Too many authentication failures" | The `vpn-ru` / `vpn-exit` blocks must be at the very top of `~/.ssh/config` ([Setup, Step 2](setup.md#step-2-ssh-access)) |
| `sshd -T` still prints `passwordauthentication yes` | Another file turns it on: `grep -ri passwordauthentication /etc/ssh/sshd_config /etc/ssh/sshd_config.d/`. Fix that line, then `systemctl restart ssh` |
| "REMOTE HOST IDENTIFICATION HAS CHANGED" | Normal after recreating a server with the same IP: `ssh-keygen -R RU_IP` (or `EXIT_IP`) |
| Locked out | Provider's web console, log in as root, `ufw disable`, fix, `ufw enable` |

## Script error messages

| Message | Fix |
| --- | --- |
| `run as root` | Log in as root (`ssh vpn-ru`) |
| `bridge link has no '...'` | The link is cut off, usually because the single quotes are missing. Copy the whole line from `configure-exit.sh` into `'...'` |
| `no AmneziaWG container (amnezia-awg*) is running` | Install AmneziaWG with the app ([Setup, Step 7](setup.md#step-7-install-amneziawg-on-the-ru-server)), or name it: `--container NAME` |
| `Xray is not installed` / `ufw is off` | Run `bash setup-server.sh ru` first |
| `the new Xray config failed the test` / `new config failed the test` | Nothing changed. The reason is printed with the message. Often an old Xray: [update it](maintenance.md#updates) |
| `Xray did not start` | `journalctl -u xray -e --no-pager` |
| `this config has a VLESS inbound for phones (Plan B)` | This server runs Plan B. `--force` replaces it and cuts off the VLESS keys |
| `could not detect this server's public IP` | `EXIT_IP=x.x.x.x bash configure-exit.sh EXIT_SNI` |
| `this command works only on the RU server` | `chain`, `route` and `watch` run on the RU server |

## Roll back

- **Switch the chain off:** `systemctl stop awg-tproxy` on the RU server. Phones go out directly through the RU IP, without the exit server. `systemctl start awg-tproxy` switches it back on.
- **Previous Xray config:** every script keeps the replaced config as `config.json.bak.DATE-TIME`:

  ```bash
  cd /usr/local/etc/xray && ls -lt config.json.bak.*
  cp config.json.bak.YYYYMMDD-HHMMSS config.json && xray run -test -config config.json && systemctl restart xray
  ```
