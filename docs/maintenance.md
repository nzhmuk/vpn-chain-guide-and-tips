# Maintenance

**English** | [Русский](maintenance.ru.md) · [← Back to README](../README.md)

Day-to-day tasks after the VPN is set up.

## Contents

- [Users](#users)
- [Change a camouflage site](#change-a-camouflage-site)
- [Updates](#updates)
- [Backups](#backups)
- [Replace a blocked RU server](#replace-a-blocked-ru-server)
- [Move a hand-made setup to the scripts](#move-a-hand-made-setup-to-the-scripts)
- [Monitoring](#monitoring)

## Users

On the RU server:

| Task | Command |
| --- | --- |
| Add a user | `bash vpn-users.sh add NAME` |
| Remove a user or a leaked key | `bash vpn-users.sh remove NAME` |
| List users | `bash vpn-users.sh list` |
| Show one key again | `bash vpn-users.sh link NAME` |
| Show all keys | `bash vpn-users.sh links` |

Send keys through Telegram, WhatsApp or Signal, not MAX. Adding or removing a user restarts Xray: everyone connected reconnects automatically within seconds.

To give someone a new key (for example, if theirs leaked): `remove NAME`, then `add NAME`.

## Change a camouflage site

Do this when `python3 diagnose.py check` (or `python3 diagnose.py`) shows `FAIL` for the current site. Use the backup site from [Setup, Step 5](setup.md#step-5-choose-the-camouflage-sites), or choose a new one the same way.

| Server | Steps | Phone keys |
| --- | --- | --- |
| RU | `bash configure-ru.sh NEW_SNI 'BRIDGE_LINK'`, then send everyone their new key: `bash vpn-users.sh links` | **Change** |
| Exit | Exit server: `bash configure-exit.sh NEW_SNI`. RU server: `bash configure-ru.sh RU_SNI 'NEW_BRIDGE_LINK'` | Stay the same |

To show the current bridge link: run `bash configure-exit.sh EXIT_SNI` on the exit server with the same site and options as before. The keys are kept, so the link is the same.

## Updates

Security updates install automatically every day. Once a month, on both servers:

```bash
apt update && apt full-upgrade -y
bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
systemctl restart xray
```

The second line updates Xray. After updating, check that a phone still connects. If the system asks for a reboot after a kernel update: `reboot`, and Xray starts by itself.

## Backups

The configs contain the private keys and all users. Back them up from your computer after every change: new users, a new camouflage site, a new server.

```bash
scp vpn-ru:/usr/local/etc/xray/config.json ~/vpn-ru-config.json
scp vpn-exit:/usr/local/etc/xray/config.json ~/vpn-exit-config.json
```

Keep them in a password manager or an encrypted folder, **never** in this repository. The repository's `.gitignore` blocks `*config.json` files as a safety net.

The servers also keep a copy of every replaced config (`/usr/local/etc/xray/config.json.bak.*`); see [Roll back to a previous config](troubleshooting.md#roll-back-to-a-previous-config). Old copies are not deleted automatically. To keep only the 10 newest:

```bash
ls -t /usr/local/etc/xray/config.json.bak.* | tail -n +11 | xargs -r rm --
```

## Replace a blocked RU server

The exit server and all users stay. Everyone gets a new key, because the IP inside the keys changes.

1. Create the new server and do [Setup Steps 1–3](setup.md) for it.
2. On the exit server, swap the firewall rule:

   ```bash
   ufw delete allow from OLD_RU_IP to any port 443 proto tcp
   ufw allow from NEW_RU_IP to any port 443 proto tcp
   ```

3. Copy your RU backup to the new server. This keeps all users:

   ```bash
   scp ~/vpn-ru-config.json vpn-ru:/usr/local/etc/xray/config.json
   ```

4. Choose a new `RU_SNI` next to the new server ([Setup, Step 5](setup.md#step-5-choose-the-camouflage-sites)).
5. Show the bridge link on the exit server (`bash configure-exit.sh EXIT_SNI`), then on the new RU server: `bash configure-ru.sh NEW_RU_SNI 'BRIDGE_LINK'`.
6. Send everyone their new key: `bash vpn-users.sh links`.
7. Delete the old server at the provider.

## Move a hand-made setup to the scripts

If you set up Xray by hand before, run `configure-exit.sh` and `configure-ru.sh` with the same camouflage sites as now. They reuse the existing keys and users, so the keys people already have keep working. Requirements:

- the phone inbound on the RU server has the tag `phones`;
- the inbound on the exit server has the tag `from-ru`.

The old configs are kept as `config.json.bak.*`.

## Monitoring

| Command | Where | Shows |
| --- | --- | --- |
| `bash vpn-users.sh stats` | RU server | Traffic per user since the last Xray restart |
| `bash vpn-users.sh online` | RU server | Who is connected now (by IP) |
| `vnstat -d` / `vnstat -m` | Both | Total traffic per day / month (counts from setup day) |
| `nload` | Both | Live speed, `q` to quit |

Which sites people visit is not recorded. The access log is only for troubleshooting: see [See where traffic goes](troubleshooting.md#see-where-traffic-goes).
