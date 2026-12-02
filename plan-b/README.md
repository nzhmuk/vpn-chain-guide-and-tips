# Plan B: VLESS + REALITY entry

**English** | [Русский](README.ru.md) · [← Back to README](../README.md)

The fallback for when AmneziaWG is blocked: phones connect to the RU server with **VLESS + REALITY** instead of AmneziaWG. To DPI, this looks like an ordinary HTTPS visit to a normal website. The exit server is the same as in the main guide.

## When to use it

- AmneziaWG (UDP) is blocked on your users' networks, but the RU server's IP is still reachable.
- You want a second, independent way in.

Use a **separate RU server** for Plan B. On a server that runs AmneziaWG, `configure-ru.sh` refuses to run, because it would replace that setup.

## How it differs

| | Main guide | Plan B |
| --- | --- | --- |
| Phone → RU server | AmneziaWG (UDP) | VLESS + REALITY (TCP 443) |
| Camouflage sites | One (exit server) | Two (RU server and exit server) |
| RU server script | `configure-ru-awg.py` | `configure-ru.sh` |
| Users | AmneziaVPN app (Share) | `vpn-users.sh` on the RU server |
| Exit server, SSH, diagnostics | Same | Same |

## Setup from scratch

Placeholders as in the main guide, plus `RU_SNI`: the RU server's camouflage site.

1. **Servers, SSH, preparation, reachability:** [Setup Steps 1–4](../docs/setup.md). The RU server doesn't need KVM for Plan B. In Step 3.1 also copy the Plan B scripts:

   ```bash
   scp plan-b/configure-ru.sh plan-b/vpn-users.sh vpn-ru:
   ```

2. **Camouflage sites:** choose `EXIT_SNI` as in [Setup, Step 5](../docs/setup.md#step-5-choose-the-exit-camouflage-site), and `RU_SNI` the same way for the RU server (scan `RU_IP`, check on the RU server).
3. **Exit server:** [Setup, Step 6](../docs/setup.md#step-6-configure-the-exit-server). Copy the bridge link.
4. **RU server:** paste the bridge link inside single quotes:

   ```bash
   bash configure-ru.sh RU_SNI 'vless://...#bridge'
   ```

   **See:** `RU server configured ... Xray is running`.

   <details>
   <summary>▸ Manual steps (what configure-ru.sh does)</summary>

   Generate the RU server's keys (`xray x25519`: PrivateKey = `RU_PRIV`, Password = `RU_PUB`; `openssl rand -hex 8` = `RU_SID`). Take `UUID`, `EXIT_IP`, `EXIT_SNI`, `PUB`, `SID` from the bridge link. Then:

   ```bash
   RU_PRIV=...; RU_SID=...; RU_SNI=...; UUID=...; EXIT_IP=...; EXIT_SNI=...; PUB=...; SID=...
   jq -n --arg rp "$RU_PRIV" --arg rs "$RU_SID" --arg rsni "$RU_SNI" \
         --arg ip "$EXIT_IP" --arg id "$UUID" --arg sni "$EXIT_SNI" --arg pbk "$PUB" --arg sid "$SID" '{
     log: {loglevel:"warning", access:"none"},
     dns: {servers:["https://1.1.1.1/dns-query","https://8.8.8.8/dns-query"], queryStrategy:"UseIPv4"},
     stats: {}, api: {tag:"api", listen:"127.0.0.1:10085", services:["StatsService"]},
     policy: {levels:{"0":{statsUserUplink:true, statsUserDownlink:true}}},
     inbounds: [{tag:"phones", listen:"0.0.0.0", port:443, protocol:"vless",
       settings: {clients:[], decryption:"none"},
       streamSettings: {network:"tcp", security:"reality",
         realitySettings: {dest:($rsni+":443"), serverNames:[$rsni], privateKey:$rp, shortIds:[$rs]}},
       sniffing: {enabled:true, destOverride:["http","tls","quic"], routeOnly:true}}],
     outbounds: [
       {tag:"to-exit", protocol:"vless",
        settings: {vnext:[{address:$ip, port:443, users:[{id:$id, flow:"xtls-rprx-vision", encryption:"none"}]}]},
        streamSettings: {network:"tcp", security:"reality",
          realitySettings: {serverName:$sni, fingerprint:"chrome", publicKey:$pbk, shortId:$sid}}},
       {tag:"direct", protocol:"freedom"}, {tag:"block", protocol:"blackhole"}],
     routing: {domainStrategy:"IPIfNonMatch", rules:[
       {type:"field", ip:["geoip:private"], outboundTag:"block"},
       {type:"field", protocol:["bittorrent"], outboundTag:"block"},
       {type:"field", outboundTag:"direct", domain:["domain:ru","domain:su","domain:xn--p1ai",
         "domain:vk.com","domain:vk.me","domain:userapi.com","domain:vkuser.net","domain:mycdn.me",
         "domain:yandex.net","domain:yandex.com","domain:yastatic.net","domain:avito.st","domain:wbstatic.net","domain:2gis.com"]},
       {type:"field", ip:["geoip:ru"], outboundTag:"direct"},
       {type:"field", network:"tcp,udp", outboundTag:"to-exit"}]}
   }' > /usr/local/etc/xray/config.json
   xray run -test -config /usr/local/etc/xray/config.json && systemctl restart xray
   ```
   </details>

5. **Users:** one per person (Latin letters, digits, `-`, `_`):

   ```bash
   bash vpn-users.sh add alice
   ```

   **See:** a key (`vless://...#alice`) and a QR code. Send it through Telegram, WhatsApp or Signal, not MAX.

6. **Phones:** in AmneziaVPN, **+** → insert the key, then set up split tunneling as in [Setup, Step 9.2](../docs/setup.md#step-9-users-and-phones).
7. **Test:** as in [Setup, Step 10](../docs/setup.md#step-10-test). `python3 diagnose.py all` on the RU server understands Plan B too.

## Users

On the RU server:

| Task | Command |
| --- | --- |
| Add a user | `bash vpn-users.sh add NAME` |
| Remove a user or a leaked key | `bash vpn-users.sh remove NAME` |
| List users / show one key / all keys | `bash vpn-users.sh list` / `link NAME` / `links` |
| Traffic per user / who is connected | `bash vpn-users.sh stats` / `online` |

`add` and `remove` restart Xray: everyone reconnects within seconds.

<details>
<summary>▸ Manual steps (what vpn-users.sh add does)</summary>

Add a client to the `phones` inbound, restart Xray, and build the key. `RU_PUB`, `RU_SID`, `RU_SNI` as in setup step 4:

```bash
NAME=alice; ID=$(xray uuid)
jq --arg id "$ID" --arg n "$NAME" '(.inbounds[]|select(.tag=="phones")|.settings.clients) += [{id:$id, flow:"xtls-rprx-vision", email:$n}]' \
  /usr/local/etc/xray/config.json > /tmp/c.json && xray run -test -config /tmp/c.json && \
  mv /tmp/c.json /usr/local/etc/xray/config.json && systemctl restart xray
echo "vless://$ID@RU_IP:443?encryption=none&flow=xtls-rprx-vision&security=reality&sni=RU_SNI&fp=chrome&pbk=RU_PUB&sid=RU_SID&type=tcp&headerType=none#$NAME"
```

To remove a user, delete their entry from `clients` the same way (`del(...)`) and restart Xray.
</details>

## Troubleshooting

Start with `python3 diagnose.py` on the RU server. Plan B specifics:

| Symptom | Fix |
| --- | --- |
| Phone can't connect | `ufw status` must allow `443/tcp` from anywhere. Import the key again (`bash vpn-users.sh link NAME`). Check the RU camouflage site: `python3 diagnose.py check RU_SNI` |
| `RU_SNI` shows `FAIL` | `bash configure-ru.sh NEW_SNI 'BRIDGE_LINK'`, then send everyone new keys (`bash vpn-users.sh links`) |
| Foreign sites don't work or hang | Same as the main guide: [Troubleshooting](../docs/troubleshooting.md#russian-sites-work-foreign-sites-dont), but run `configure-ru.sh` instead of `configure-ru-awg.py` |

**Back up** the RU config after adding users; it holds all users and keys: `scp vpn-ru:/usr/local/etc/xray/config.json ~/vpn-ru-config.json`. On a replacement server, copy it back to `/usr/local/etc/xray/config.json` before running `configure-ru.sh`, then send everyone their new key (`links`).

## Files

| File | What it does |
| --- | --- |
| `configure-ru.sh` | Writes the RU server's Xray config: VLESS + REALITY inbound for phones, Russian sites direct, the rest to the exit server. Keeps users and keys when run again |
| `vpn-users.sh` | Adds and removes users, prints keys and QR codes, shows traffic |

The complete earlier guide, from when this was the main approach, is in the git tag `vless-entry-v1`.
