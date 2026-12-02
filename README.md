# VPN chain: Russia → abroad

**English** | [Русский](README.ru.md)

A two-server VPN for people in Russia, with scripts that automate the setup.

Phones connect to a server in Russia (**RU server**) with **AmneziaWG** in the AmneziaVPN app. The RU server sends Russian sites straight out and everything else through **Xray** (VLESS + REALITY) to a second server abroad (**exit server**).

- AmneziaWG is WireGuard with obfuscation: harder for DPI to recognize.
- The RU → exit link looks like an ordinary HTTPS visit to a normal website.
- Banks, Gosuslugi and other Russian sites see a Russian IP.
- Apps that report VPN use (for example the MAX messenger) are excluded from the VPN on the phone.
- If the RU server gets blocked, you replace only that server. The exit server stays hidden and unchanged.

```mermaid
flowchart LR
    subgraph Phone
        A[AmneziaVPN]
        M[MAX app]
    end
    A -- "AmneziaWG (UDP)" --> RU[RU server]
    RU -- direct --> RUS[Russian sites]
    RU -- "VLESS + REALITY (everything else)" --> EX[Exit server<br/>never exposed]
    EX --> F[Foreign sites]
    M -. "without VPN" .-> MS[MAX servers]
```

## Documentation

| Page | Read it when |
| --- | --- |
| [Setup](docs/setup.md) | You are building the VPN from scratch (10 steps, about an hour) |
| [Scripts](docs/scripts.md) | You want to know what a script does, its options and the files it changes |
| [Troubleshooting](docs/troubleshooting.md) | Something doesn't work, or a script prints an error |
| [Maintenance](docs/maintenance.md) | Users, updates, backups, replacing a blocked server, monitoring |
| [Protection against MAX](docs/max-protection.md) | What MAX can and can't see, and how to check |
| [Plan B](plan-b/README.md) | AmneziaWG is blocked: phones connect with VLESS + REALITY instead |

## Quick start

The short version of [Setup](docs/setup.md). Follow the full guide the first time: each step says what you should see.

| # | Where | What |
| --- | --- | --- |
| 1 | Provider panels | Order two Debian 13 servers: one in Russia, one abroad |
| 2 | Your computer | SSH key and aliases, password login off |
| 3 | Both servers | `bash setup-server.sh exit RU_IP` / `bash setup-server.sh ru` |
| 4 | Both servers | Check the exit server is reachable from Russia |
| 5 | Your computer, then servers | `diagnose.py scan`, then `diagnose.py check`: pick the exit camouflage site |
| 6 | Exit server | `bash configure-exit.sh EXIT_SNI`: prints the bridge link |
| 7 | AmneziaVPN app | Install AmneziaWG on the RU server |
| 8 | RU server | `python3 configure-ru-awg.py 'BRIDGE_LINK'` |
| 9 | App, phones | One key per person; exclude MAX from the VPN |
| 10 | Phone | `ifconfig.me` shows the exit IP, `yandex.ru/internet` shows the RU IP |

## Repository layout

```text
README.md              this page
docs/                  setup, scripts, troubleshooting, maintenance, MAX protection
scripts/
  setup-server.sh      both servers: system update, firewall, BBR, installs Xray
  configure-exit.sh    exit server: writes its config, prints the bridge link
  configure-ru-awg.py  RU server: connects AmneziaWG to the exit server through Xray
  awg-monitor.sh       RU server: lists AmneziaWG users, watches their traffic live
  diagnose.py          both servers: finds out why the VPN doesn't work, tests camouflage
                       sites (check); your computer: finds camouflage sites (scan)
plan-b/                fallback: phones connect with VLESS + REALITY instead of AmneziaWG
```

## Sources

- [Xray-core](https://github.com/XTLS/Xray-core) and [Xray documentation](https://xtls.github.io)
- [AmneziaVPN documentation](https://docs.amnezia.org)
- [AmneziaVPN: split tunneling](https://docs.amnezia.org/documentation/instructions/vpn-split-tunneling)
