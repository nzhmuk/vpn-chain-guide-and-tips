# Scripts

**English** | [Русский](scripts.ru.md) · [← Back to README](../README.md)

What each script in [`scripts/`](../scripts) does. For the order to run them in, see [Setup](setup.md). Plan B's scripts are described in [Plan B](../plan-b/README.md).

## Contents

| Script | Where | Purpose |
| --- | --- | --- |
| [setup-server.sh](#setup-serversh) | Both servers | System update, firewall, BBR, installs Xray |
| [configure-exit.sh](#configure-exitsh) | Exit server | Writes its config, prints the bridge link |
| [configure-ru-awg.py](#configure-ru-awgpy) | RU server | Connects AmneziaWG to the exit server through Xray |
| [awg-monitor.sh](#awg-monitorsh) | RU server | Lists AmneziaWG users, watches their traffic live |
| [diagnose.py](#diagnosepy) | Both servers; your computer for `scan` | Finds out why the VPN doesn't work; finds and tests camouflage sites |
| [Settings for advanced use](#settings-for-advanced-use) | | Environment variables |

**Scripts that change the Xray config** (`configure-exit.sh`, `configure-ru-awg.py`) write the new config to `config.new.json`, test it, back up the old one as `config.json.bak.DATE-TIME`, and only then replace it and restart Xray. If the test fails, nothing changes. Config files live in `/usr/local/etc/xray/`. All of them are safe to run again.

## setup-server.sh

**Where:** both servers, as root, once after ordering the server.

```bash
bash setup-server.sh ru             # RU server
bash setup-server.sh exit RU_IP     # exit server: only RU_IP may connect to port 443
```

1. Updates the system, installs tools (`curl`, `jq`, `ufw`, `chrony`, `python3`, `vnstat`, `nload` and others) and automatic daily security updates.
2. Turns on BBR (faster TCP over long distances).
3. Firewall: allows SSH (its real port), then port 443 (from anywhere on the RU server, only from `RU_IP` on the exit server), then blocks everything else. On the RU server port 443 is used only by [Plan B](../plan-b/README.md).
4. Installs Xray with the official installer.

## configure-exit.sh

**Where:** exit server, as root.

```bash
bash configure-exit.sh EXIT_SNI [--xhttp] [--new-keys]
```

| Option | Meaning |
| --- | --- |
| `--xhttp` | XHTTP transport for the RU → exit link instead of TCP. Try it if foreign sites start loading and then hang |
| `--new-keys` | Throw away the saved keys and generate new ones |

Writes a VLESS + REALITY inbound on port 443 for the RU server only, and prints the **bridge link**: everything the RU server needs to connect. The keys are saved in `vpn-exit.env` and reused, so running it again prints the same link. After `--xhttp` or `--new-keys`, run `configure-ru-awg.py` again with the new link.

## configure-ru-awg.py

**Where:** RU server, as root, after AmneziaWG is installed with the app ([Setup, Step 7](setup.md#step-7-install-amneziawg-on-the-ru-server)).

```bash
python3 configure-ru-awg.py 'BRIDGE_LINK' [--container NAME] [--force]
```

| Option | Meaning |
| --- | --- |
| `BRIDGE_LINK` | The line from `configure-exit.sh`. **Keep the single quotes**: it contains `&` |
| `--container NAME` | The AmneziaWG container, if it isn't found automatically (`amnezia-awg*`) |
| `--force` | Replace a Plan B config (VLESS inbound for phones) |

1. Finds the AmneziaWG container, its UDP port and its Docker networks.
2. Writes the Xray config: a TPROXY inbound on `127.0.0.1:12345`, Russian sites out directly, everything else to the exit server. The access log is off.
3. Installs `/usr/local/sbin/awg-tproxy` and the `awg-tproxy` service: they send the container's traffic into Xray, and come back after a reboot or a Docker restart.
4. Firewall: allows the AmneziaWG port and the container's networks, and lets TPROXY-marked packets through ufw (`/etc/ufw/before.rules`).
5. Checks everything and prints `OK` / `FAIL` lines.

On the first run it restarts Docker: AmneziaWG connections drop for a few seconds. Run it again after reinstalling AmneziaWG in the app (the port and networks can change) or with a new bridge link.

## awg-monitor.sh

**Where:** RU server, as root.

```bash
bash awg-monitor.sh                 # refresh every 3 s
INT=5 bash awg-monitor.sh           # every 5 s
```

Shows every AmneziaWG key with its name (as entered in the app), `● online` / `○ offline` (a handshake in the last 3 minutes), the time since the last handshake, total traffic and the phone's address. Enter a number to watch one user live (upload and download per second), `a` for all, `q` to quit. Ctrl+C goes back to the list. Reads only; needs `jq`.

## diagnose.py

All diagnostics in one Python script. Needs only Python 3.7+ (already on the servers); on the servers it also uses `curl` and `xray`. `python3 diagnose.py --help` lists all commands.

### Checks of the VPN

**Where:** both servers, as root. `chain`, `route` and `watch` work on the RU server only.

| Command | What it does | Changes anything? |
| --- | --- | --- |
| `python3 diagnose.py` | Overview: Xray, AmneziaWG and `awg-tproxy`, config, firewall, link to the exit server, errors in the last hour, BBR, clock, disk | No |
| `python3 diagnose.py chain` | Tests the whole chain: which IP sites see, whether Google, YouTube, its video servers, `ya.ru` and Gosuslugi answer, and which way each goes | No |
| `python3 diagnose.py route SITE...` | Which way each site goes: `via exit`, `direct` or `blocked` | No |
| `python3 diagnose.py speed` | Download speed directly and through the chain | No |
| `python3 diagnose.py all` | `status` + `chain` + `speed` | No |
| `python3 diagnose.py watch MINUTES [PATTERN]` | Records the phones' real traffic for `MINUTES` and summarizes which way it went (default `PATTERN`: YouTube) | **Yes**, temporarily |

- `chain`, `route` and `speed` start a second, temporary Xray on `127.0.0.1` with the live routing and stop it afterwards. Users notice nothing.
- `route` has two columns. `BY NAME`: the server looks the site up itself. `BY IP`: the connection goes to the address this server's DNS returns, the way a phone does. `direct` in `BY IP` for a foreign site means its address is in Russia, so it bypasses the exit server.
- `watch` asks first, turns the access log on, restarts Xray, waits, then turns the log off (`none`) and restarts Xray again, even after Ctrl+C. It prints a summary and deletes the log.

Every check prints `OK`, `WARN` or `FAIL`, and a summary line. Exit code 1 if anything failed.

### check: test camouflage sites

**Where:** a server. Doesn't need root.

```bash
python3 diagnose.py check SITE [SITE...]
```

| Verdict | Meaning |
| --- | --- |
| `GOOD (same network)` | TLS 1.3 + HTTP/2, valid certificate, same /24 network as this server. Best disguise |
| `OK` | TLS 1.3 + HTTP/2, valid certificate, hosted elsewhere. Weaker disguise |
| `FAIL: reason` | Don't use |

`TCP_MS` is the time to open a connection to the site, the faster of two tries. Lower is better.

### scan: find camouflage sites

**Where:** your computer, from the repository folder and your home network. **Not** on the servers: scanning from a VPS can get it flagged.

```bash
python3 scripts/diagnose.py scan SERVER_IP [NAME]     # Mac / Linux
py scripts\diagnose.py scan SERVER_IP [NAME]          # Windows
```

Connects to the 256 addresses around `SERVER_IP`, reads their certificates, saves everything to `scan-NAME.csv` (ignored by git) and prints candidates with TLS 1.3 + HTTP/2, without panels, wildcards and big brands. Ends with a ready `check` command.

## Settings for advanced use

Environment variables, set before the command, for example `EXIT_IP=198.51.100.20 bash configure-exit.sh EXIT_SNI`. Not needed for a normal setup.

| Variable | Scripts | Meaning |
| --- | --- | --- |
| `EXIT_IP` | `configure-exit.sh` | The exit server's public IP, if it isn't detected correctly (e.g. behind NAT) |
| `C`, `IF`, `INT` | `awg-monitor.sh` | Container name (`amnezia-awg2`), interface (`awg0`), refresh interval in seconds (`3`) |
| `XRAY`, `CFG_DIR` | `configure-*`, `diagnose.py` | Path to `xray` (`xray`), config folder (`/usr/local/etc/xray`) |
| `TEST_PORT` | `diagnose.py` | First local port for the temporary Xray (`10808`) |
| `WATCH_LOG` | `diagnose.py watch` | Temporary access log (`/var/log/xray/diagnose-access.log`) |
| `NO_RESTART=1` | `configure-exit.sh`, `diagnose.py watch` | Write and test the config, but don't restart Xray |
| `NO_ROOT_CHECK=1` | `configure-exit.sh`, `diagnose.py` | Skip the root check |
