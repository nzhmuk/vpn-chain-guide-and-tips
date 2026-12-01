# Scripts

**English** | [Русский](scripts.ru.md) · [← Back to README](../README.md)

What each script in [`scripts/`](../scripts) does, its options and the files it changes. For the order to run them in, see [Setup](setup.md).

## Contents

| Script | Where it runs | Purpose |
| --- | --- | --- |
| [setup-server.sh](#setup-serversh) | Both servers | System update, firewall, BBR, installs Xray |
| [scan-neighbors.sh / .ps1](#scan-neighborssh--scan-neighborsps1) | Your computer | Finds camouflage sites next to a server |
| [check-sni.sh](#check-snish) | Both servers | Tests candidate camouflage sites |
| [configure-exit.sh](#configure-exitsh) | Exit server | Writes its config, prints the bridge link |
| [configure-ru.sh](#configure-rush) | RU server | Writes its config from the bridge link |
| [vpn-users.sh](#vpn-userssh) | RU server | Users, keys, traffic |
| [Settings for advanced use](#settings-for-advanced-use) | | Environment variables the scripts understand |

**Common to the scripts that change the Xray config** (`configure-exit.sh`, `configure-ru.sh`, `vpn-users.sh add`/`remove`):

- They write the new config to `config.new.json`, test it with `xray run -test`, and only then replace `config.json`. If the test fails, the current config is not changed.
- Before replacing, they save the old config as `config.json.bak.YYYYMMDD-HHMMSS` in the same folder.
- Then they restart Xray and check that it is running.

All config files live in `/usr/local/etc/xray/`.

## setup-server.sh

**Where:** both servers, as root, once after creating the server.

```bash
bash setup-server.sh ru             # on the RU server
bash setup-server.sh exit RU_IP     # on the exit server
```

| Argument | Meaning |
| --- | --- |
| `ru` / `exit` | Which server this is |
| `RU_IP` | Exit server only: the RU server's IP. Only this IP may connect to port 443 |

**What it does:**

1. Updates the system and installs tools: `curl`, `ufw`, `chrony`, `qrencode`, `python3`, `vnstat`, `nload` and others.
2. Turns on automatic daily security updates.
3. Turns on BBR (faster TCP over long distances).
4. Firewall (ufw): allows SSH first, then port 443 (from anywhere on the RU server, only from `RU_IP` on the exit server), then blocks all other incoming traffic. The SSH port is read from the SSH server's config, so a non-standard port works.
5. Installs Xray with the official installer.

**Changes:** `/etc/apt/apt.conf.d/20auto-upgrades`, `/etc/sysctl.d/99-bbr.conf`, ufw rules, Xray in `/usr/local/bin/xray`.

**Safe to run again:** yes.

## scan-neighbors.sh / scan-neighbors.ps1

**Where:** your own computer, from the repository folder. **Not** on the servers: scanning from a VPS can get it flagged. Use your home network, not an office one.

```bash
bash scripts/scan-neighbors.sh SERVER_IP NAME                                     # Mac / Linux
powershell -ExecutionPolicy Bypass -File scripts\scan-neighbors.ps1 SERVER_IP NAME # Windows
```

| Argument | Meaning |
| --- | --- |
| `SERVER_IP` | The server to find neighbors for |
| `NAME` | Label for the results file, e.g. `ru` or `exit` |

**What it does:**

1. Installs [RealiTLScanner](https://github.com/XTLS/RealiTLScanner) with Go if it isn't installed yet (needs Go).
2. Scans the 256 addresses around `SERVER_IP` (the /24 network). Takes a few minutes.
3. Saves all results to `scan-NAME.csv` in the current folder. These files are in `.gitignore`.
4. Prints usable candidates: TLS 1.3 + HTTP/2, without wildcards, hosting panels, test sites and big brands. Sites with `X25519MLKEM768` come first.

**Next:** test 3–4 candidates on the server with [check-sni.sh](#check-snish).

## check-sni.sh

**Where:** both servers.

```bash
bash check-sni.sh site1 site2 ...
```

**What it does:** for each site, connects twice from this server (the first connection warms up DNS) and prints:

| Column | Meaning |
| --- | --- |
| `HTTP` | `h2` if the site speaks HTTP/2 over TLS 1.3 |
| `TCP_MS` | Time to open a TCP connection to the site, in ms. Lower is better |
| `IP` | The site's address |
| `VERDICT` | See below |

| Verdict | Meaning |
| --- | --- |
| `GOOD (same network)` | TLS 1.3 + HTTP/2, and the site is in the same /24 network as this server. Best disguise |
| `OK` | TLS 1.3 + HTTP/2, but hosted elsewhere. Works, weaker disguise |
| `FAIL` | No TLS 1.3, no HTTP/2, certificate error or unreachable. Don't use |

Also run the exit server's choice on the RU server: it must not show `FAIL` there.

**Changes:** nothing.

## configure-exit.sh

**Where:** exit server, as root.

```bash
bash configure-exit.sh EXIT_SNI [--xhttp] [--new-keys]
```

| Argument | Meaning |
| --- | --- |
| `EXIT_SNI` | The exit server's camouflage site |
| `--xhttp` | Use the XHTTP transport for the RU → exit link instead of TCP. Try it if foreign sites start loading and then hang. Run `configure-ru.sh` again afterwards |
| `--new-keys` | Throw away the saved keys and generate new ones. Run `configure-ru.sh` again afterwards |

**What it does:**

1. Takes the keys from `vpn-exit.env`. If that file doesn't exist, it reuses the keys from an existing hand-made config (inbound tag `from-ru`), or else generates new ones.
2. Writes the config: one inbound on port 443 for the RU server only, VLESS + REALITY with this camouflage site. Torrents and private addresses are blocked.
3. Tests the config, replaces the old one and restarts Xray (see [Common](#contents)).
4. Prints the **bridge link** (`vless://...#bridge`): everything the RU server needs to connect here.

**Changes:** `config.json`, `vpn-exit.env` (the keys, readable by root only).

**Safe to run again:** yes. Keys stay the same, so the bridge link stays the same too, unless you change the transport or use `--new-keys`. Running it again is also the way to show the bridge link again.

## configure-ru.sh

**Where:** RU server, as root.

```bash
bash configure-ru.sh RU_SNI 'BRIDGE_LINK'
```

| Argument | Meaning |
| --- | --- |
| `RU_SNI` | The RU server's camouflage site |
| `BRIDGE_LINK` | The line printed by `configure-exit.sh`. **Keep the single quotes**: the link contains `&`, which the shell would otherwise treat as a command separator |

**What it does:**

1. Reuses the RU keys and all users from the existing config (inbound tag `phones`), or generates new keys on a fresh server.
2. Writes the config:
   - inbound on port 443 for phones, VLESS + REALITY with this camouflage site;
   - Russian sites (`.ru`, `.su`, `.рф`, Russian IPs, VK, Yandex, Avito, Wildberries image servers) go out directly;
   - everything else goes to the exit server using the bridge link;
   - torrents and private addresses are blocked;
   - per-user traffic counting is on (for `vpn-users.sh stats`).
3. Tests the config, replaces the old one and restarts Xray (see [Common](#contents)).

**Changes:** `config.json`.

**Safe to run again:** yes. Users and keys are kept, so the keys people already have keep working. Exception: if you change `RU_SNI`, everyone needs a new key (`bash vpn-users.sh links`). The script reminds you.

## vpn-users.sh

**Where:** RU server.

| Command | What it does |
| --- | --- |
| `bash vpn-users.sh add NAME` | Adds a user and prints their key and QR code |
| `bash vpn-users.sh remove NAME` | Removes a user. Their key stops working at once |
| `bash vpn-users.sh list` | Lists users |
| `bash vpn-users.sh link NAME` | Prints a user's key and QR code again |
| `bash vpn-users.sh links` | Prints all keys |
| `bash vpn-users.sh stats` | Traffic per user since the last Xray restart |
| `bash vpn-users.sh online` | Active connections right now, by IP (one person usually has several) |

`NAME`: Latin letters, digits, `-` or `_`, for example `alice`, `bob`, `phone3`.

- `add` and `remove` restart Xray. Everyone connected reconnects automatically, and `stats` starts from zero.
- Works with a config made by `configure-ru.sh` or written by hand, as long as the inbound for phones has the tag `phones`.

**Changes:** `config.json` (`add`, `remove`). The other commands only read.

## Settings for advanced use

Environment variables, set before the command, for example `RU_IP=203.0.113.10 bash vpn-users.sh links`. You don't need them for a normal setup.

| Variable | Scripts | Meaning |
| --- | --- | --- |
| `EXIT_IP` | `configure-exit.sh` | The exit server's public IP, if it isn't detected correctly (for example behind NAT) |
| `RU_IP` | `vpn-users.sh` | The RU server's public IP to put into keys, if it isn't detected correctly |
| `NO_QR=1` | `vpn-users.sh` | Don't print QR codes |
| `NO_RESTART=1` | configure scripts, `vpn-users.sh` | Write and test the config, but don't restart Xray |
| `XRAY` | configure scripts, `vpn-users.sh` | Path to the `xray` binary (default: `xray`) |
| `CFG_DIR` | configure scripts, `vpn-users.sh` | Config folder (default: `/usr/local/etc/xray`) |
| `NO_ROOT_CHECK=1` | configure scripts | Skip the root check (for testing) |
