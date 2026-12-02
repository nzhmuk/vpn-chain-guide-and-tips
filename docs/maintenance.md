# Maintenance

**English** | [Русский](maintenance.ru.md) · [← Back to README](../README.md)

## Contents

- [Users](#users)
- [Change the exit camouflage site](#change-the-exit-camouflage-site)
- [Updates](#updates)
- [Backups](#backups)
- [Replace a blocked RU server](#replace-a-blocked-ru-server)
- [Monitoring](#monitoring)

## Users

Users are AmneziaWG keys, managed in the AmneziaVPN app:

| Task | In the app |
| --- | --- |
| Add a user | The server → **Share** → AmneziaWG → enter a name → send the `vpn://` key |
| Remove a user or a leaked key | The server → users list → revoke the key |

Send keys through Telegram, WhatsApp or Signal, not MAX. To see who is connected: `bash awg-monitor.sh` on the RU server.

## Change the exit camouflage site

When `python3 diagnose.py` shows `FAIL` for it. Use your backup site, or choose a new one as in [Setup, Step 5](setup.md#step-5-choose-the-exit-camouflage-site).

```bash
bash configure-exit.sh NEW_SNI                  # exit server: prints a new bridge link
python3 configure-ru-awg.py 'NEW_BRIDGE_LINK'   # RU server
```

Phone keys stay the same.

<details>
<summary>▸ Manual steps</summary>

The site appears in three places. Exit server: `dest` and `serverNames` of the `from-ru` inbound. RU server: `serverName` of the `to-exit` outbound.

```bash
# exit server
jq '(.inbounds[]|select(.tag=="from-ru")|.streamSettings.realitySettings) |= (.dest="NEW_SNI:443" | .serverNames=["NEW_SNI"])' \
  /usr/local/etc/xray/config.json > /tmp/c.json && xray run -test -config /tmp/c.json && \
  mv /tmp/c.json /usr/local/etc/xray/config.json && systemctl restart xray
# RU server
jq '(.outbounds[]|select(.tag=="to-exit")|.streamSettings.realitySettings.serverName) = "NEW_SNI"' \
  /usr/local/etc/xray/config.json > /tmp/c.json && xray run -test -config /tmp/c.json && \
  mv /tmp/c.json /usr/local/etc/xray/config.json && systemctl restart xray
```
</details>

## Updates

Security updates install automatically every day. Once a month, on both servers:

```bash
apt update && apt full-upgrade -y
bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
systemctl restart xray
```

The second line updates Xray; the config stays. If a kernel update asks for a reboot: `reboot`, everything starts by itself. Afterwards check that a phone still connects, or run `python3 diagnose.py`.

If you reinstall or update AmneziaWG in the app, its port and networks can change: run `python3 configure-ru-awg.py 'BRIDGE_LINK'` again.

## Backups

Only the exit server holds something you can't recreate: its keys. If they're lost, you need a new bridge link (one command on each server); phone keys aren't affected. Back them up from your computer after setting up the exit server:

```bash
scp vpn-exit:/usr/local/etc/xray/vpn-exit.env ~/vpn-exit.env
```

Keep it in a password manager or an encrypted folder, **never** in this repository. To restore: copy it back to `/usr/local/etc/xray/vpn-exit.env` and run `bash configure-exit.sh EXIT_SNI`.

The RU server needs no backup: its Xray config is rebuilt from the bridge link, and AmneziaWG keys are tied to its IP anyway.

## Replace a blocked RU server

The exit server stays. Everyone gets a new key, because the IP inside the keys changes.

1. Order the new server and do [Setup Steps 1–3](setup.md) for it (in `~/.ssh/config`, change `HostName` of `vpn-ru`).
2. On the exit server, swap the firewall rule:

   ```bash
   ufw delete allow from OLD_RU_IP to any port 443 proto tcp
   ufw allow from NEW_RU_IP to any port 443 proto tcp
   ```

3. Do [Setup Steps 7–9](setup.md#step-7-install-amneziawg-on-the-ru-server). Show the bridge link with `bash configure-exit.sh EXIT_SNI` on the exit server.
4. Send everyone their new key, then delete the old server at the provider.

## Monitoring

| Command | Where | Shows |
| --- | --- | --- |
| `bash awg-monitor.sh` | RU server | Users, online status, traffic per user, live speed |
| `python3 diagnose.py` | Both | Overall health |
| `vnstat -d` / `vnstat -m` | Both | Total traffic per day / month |
| `nload` | Both | Live speed, `q` to quit |

Which sites people visit is not recorded: Xray's access log is off. `python3 diagnose.py watch` records it for a few minutes when you need to troubleshoot, then deletes it.
