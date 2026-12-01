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

## Documentation

| Page | Read it when |
| --- | --- |
| [Setup](docs/setup.md) | You are building the VPN for the first time (10 steps, about an hour) |
| [Scripts](docs/scripts.md) | You want to know exactly what a script does, its options and the files it changes |
| [Troubleshooting](docs/troubleshooting.md) | Something doesn't work, or a script prints an error |
| [Maintenance](docs/maintenance.md) | Adding users, updates, backups, replacing a blocked server, monitoring |
| [Protection against MAX](docs/max-protection.md) | You want to know what MAX can and can't see, and how to check |

## Quick start

The short version of [Setup](docs/setup.md). Follow the full guide the first time: each step there says what you should see.

| # | Where | What |
| --- | --- | --- |
| 1 | Provider panels | Create two Debian 13 servers: one in Russia, one abroad |
| 2 | Your computer | Create an SSH key, copy it to both servers, turn off password login |
| 3 | Both servers | `bash setup-server.sh exit RU_IP` / `bash setup-server.sh ru` |
| 4 | Both servers | Check the exit server is reachable from Russia |
| 5 | Your computer, then servers | `scripts/scan-neighbors.sh`, then `check-sni.sh`: pick the camouflage sites |
| 6 | Exit server | `bash configure-exit.sh EXIT_SNI`: prints the bridge link |
| 7 | RU server | `bash configure-ru.sh RU_SNI 'BRIDGE_LINK'` |
| 8 | RU server | `bash vpn-users.sh add NAME`: prints a key per user |
| 9 | Phones | Import the key into AmneziaVPN, exclude MAX from the VPN |
| 10 | Phone | Check `ifconfig.me` shows the exit IP and `yandex.ru/internet` shows the RU IP |

## Repository layout

```text
README.md            this page
docs/                setup guide, script reference, troubleshooting, maintenance
scripts/
  setup-server.sh    both servers: system update, firewall, BBR, installs Xray
  scan-neighbors.sh  your computer (Mac / Linux): finds camouflage sites next to a server
  scan-neighbors.ps1 your computer (Windows): the same
  check-sni.sh       both servers: tests candidate camouflage sites
  configure-exit.sh  exit server: writes its config, prints the bridge link
  configure-ru.sh    RU server: writes its config from the bridge link
  vpn-users.sh       RU server: adds and removes users, prints keys, shows traffic
```

## Sources

- [Xray-core](https://github.com/XTLS/Xray-core) and [Xray documentation](https://xtls.github.io)
- [RealiTLScanner](https://github.com/XTLS/RealiTLScanner)
- [AmneziaVPN: connecting via text key](https://docs.amnezia.org/documentation/instructions/connect-via-text-key)
- [AmneziaVPN: split tunneling](https://docs.amnezia.org/documentation/instructions/vpn-split-tunneling)
