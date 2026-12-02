# План Б: вход через VLESS + REALITY

[English](README.md) | **Русский** · [← Назад к README](../README.ru.md)

Запасной вариант на случай, если AmneziaWG заблокируют: телефоны подключаются к RU-серверу по **VLESS + REALITY** вместо AmneziaWG. Для DPI это выглядит как обычный HTTPS-заход на обычный сайт. Выходной сервер — тот же, что и в основной инструкции.

## Когда использовать

- AmneziaWG (UDP) заблокирован в сетях ваших пользователей, но IP RU-сервера ещё доступен.
- Вам нужен второй, независимый вход.

Для плана Б используйте **отдельный RU-сервер**. На сервере с AmneziaWG `configure-ru.sh` откажется работать, потому что заменил бы ту настройку.

## Чем отличается

| | Основная инструкция | План Б |
| --- | --- | --- |
| Телефон → RU-сервер | AmneziaWG (UDP) | VLESS + REALITY (TCP 443) |
| Сайты для маскировки | Один (выходной сервер) | Два (RU-сервер и выходной сервер) |
| Скрипт для RU-сервера | `configure-ru-awg.py` | `configure-ru.sh` |
| Пользователи | Приложение AmneziaVPN (Поделиться) | `vpn-users.sh` на RU-сервере |
| Выходной сервер, SSH, диагностика | Те же | Те же |

## Установка с нуля

Обозначения как в основной инструкции, плюс `RU_SNI` — сайт для маскировки RU-сервера.

1. **Серверы, SSH, подготовка, доступность:** [шаги установки 1–4](../docs/setup.ru.md). Для плана Б RU-серверу не нужен KVM. На шаге 3.1 скопируйте ещё и скрипты плана Б:

   ```bash
   scp plan-b/configure-ru.sh plan-b/vpn-users.sh vpn-ru:
   ```

2. **Сайты для маскировки:** выберите `EXIT_SNI`, как в [Установке, шаг 5](../docs/setup.ru.md#шаг-5-выберите-сайт-для-маскировки-выходного-сервера), и так же `RU_SNI` для RU-сервера (сканируйте `RU_IP`, проверяйте на RU-сервере).
3. **Выходной сервер:** [Установка, шаг 6](../docs/setup.ru.md#шаг-6-настройте-выходной-сервер). Скопируйте ссылку-мост.
4. **RU-сервер:** вставьте ссылку-мост в одинарных кавычках:

   ```bash
   bash configure-ru.sh RU_SNI 'vless://...#bridge'
   ```

   **Увидите:** `RU server configured ... Xray is running`.

   <details>
   <summary>▸ Вручную (что делает configure-ru.sh)</summary>

   Создайте ключи RU-сервера (`xray x25519`: PrivateKey = `RU_PRIV`, Password = `RU_PUB`; `openssl rand -hex 8` = `RU_SID`). `UUID`, `EXIT_IP`, `EXIT_SNI`, `PUB`, `SID` возьмите из ссылки-моста. Затем:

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

5. **Пользователи:** по одному на человека (латинские буквы, цифры, `-`, `_`):

   ```bash
   bash vpn-users.sh add alice
   ```

   **Увидите:** ключ (`vless://...#alice`) и QR-код. Отправьте его через Telegram, WhatsApp или Signal, но не через MAX.

6. **Телефоны:** в AmneziaVPN **+** → вставить ключ, затем настройте раздельное туннелирование, как в [Установке, шаг 9.2](../docs/setup.ru.md#шаг-9-пользователи-и-телефоны).
7. **Проверка:** как в [Установке, шаг 10](../docs/setup.ru.md#шаг-10-проверка). `python3 diagnose.py all` на RU-сервере понимает и план Б.

## Пользователи

На RU-сервере:

| Задача | Команда |
| --- | --- |
| Добавить пользователя | `bash vpn-users.sh add NAME` |
| Удалить пользователя или утёкший ключ | `bash vpn-users.sh remove NAME` |
| Список / один ключ / все ключи | `bash vpn-users.sh list` / `link NAME` / `links` |
| Трафик по пользователям / кто подключён | `bash vpn-users.sh stats` / `online` |

`add` и `remove` перезапускают Xray: все переподключатся за несколько секунд.

<details>
<summary>▸ Вручную (что делает vpn-users.sh add)</summary>

Добавьте клиента во входящее подключение `phones`, перезапустите Xray и соберите ключ. `RU_PUB`, `RU_SID`, `RU_SNI` — как в шаге 4 установки:

```bash
NAME=alice; ID=$(xray uuid)
jq --arg id "$ID" --arg n "$NAME" '(.inbounds[]|select(.tag=="phones")|.settings.clients) += [{id:$id, flow:"xtls-rprx-vision", email:$n}]' \
  /usr/local/etc/xray/config.json > /tmp/c.json && xray run -test -config /tmp/c.json && \
  mv /tmp/c.json /usr/local/etc/xray/config.json && systemctl restart xray
echo "vless://$ID@RU_IP:443?encryption=none&flow=xtls-rprx-vision&security=reality&sni=RU_SNI&fp=chrome&pbk=RU_PUB&sid=RU_SID&type=tcp&headerType=none#$NAME"
```

Чтобы удалить пользователя, так же уберите его запись из `clients` (`del(...)`) и перезапустите Xray.
</details>

## Неполадки

Начните с `python3 diagnose.py` на RU-сервере. Особенности плана Б:

| Симптом | Что делать |
| --- | --- |
| Телефон не подключается | `ufw status` должен разрешать `443/tcp` для всех. Импортируйте ключ заново (`bash vpn-users.sh link NAME`). Проверьте сайт для маскировки RU-сервера: `python3 diagnose.py check RU_SNI` |
| `RU_SNI` показывает `FAIL` | `bash configure-ru.sh NEW_SNI 'BRIDGE_LINK'`, затем отправьте всем новые ключи (`bash vpn-users.sh links`) |
| Зарубежные сайты не работают или зависают | Как в основной инструкции: [Устранение неполадок](../docs/troubleshooting.ru.md#российские-сайты-работают-зарубежные-нет), только вместо `configure-ru-awg.py` запускайте `configure-ru.sh` |

**Сохраняйте** конфиг RU-сервера после добавления пользователей; в нём все пользователи и ключи: `scp vpn-ru:/usr/local/etc/xray/config.json ~/vpn-ru-config.json`. На новом сервере скопируйте его обратно в `/usr/local/etc/xray/config.json` до запуска `configure-ru.sh`, затем отправьте всем новые ключи (`links`).

## Файлы

| Файл | Что делает |
| --- | --- |
| `configure-ru.sh` | Записывает конфиг Xray RU-сервера: входящее VLESS + REALITY для телефонов, российские сайты напрямую, остальное на выходной сервер. При повторном запуске сохраняет пользователей и ключи |
| `vpn-users.sh` | Добавляет и удаляет пользователей, выводит ключи и QR-коды, показывает трафик |

Полная прежняя инструкция, из того времени, когда это был основной вариант, лежит в git-теге `vless-entry-v1`.
