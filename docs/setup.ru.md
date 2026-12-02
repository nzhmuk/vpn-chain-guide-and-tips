# Установка

[English](setup.md) | **Русский** · [← Назад к README](../README.ru.md)

Сборка VPN с нуля: 10 шагов, около часа.

**Как читать шаги:** в каждом шаге сказано, **где** его выполнять, приведены команды и написано, что вы должны **увидеть**. Вставляйте по одному блоку кода за раз. Если результат не совпадает, остановитесь и загляните в [Устранение неполадок](troubleshooting.ru.md). Блоки со значком ▸ — пояснения: откройте их, если хотите знать, зачем это нужно.

**Обозначения:** `RU_IP`, `EXIT_IP` (IP-адреса серверов), `EXIT_SNI` (сайт для маскировки выходного сервера, шаг 5).

## Содержание

1. [Закажите два сервера](#шаг-1-закажите-два-сервера)
2. [Доступ по SSH](#шаг-2-доступ-по-ssh)
3. [Подготовьте оба сервера](#шаг-3-подготовьте-оба-сервера)
4. [Проверьте, что выходной сервер доступен из России](#шаг-4-проверьте-что-выходной-сервер-доступен-из-россии)
5. [Выберите сайт для маскировки выходного сервера](#шаг-5-выберите-сайт-для-маскировки-выходного-сервера)
6. [Настройте выходной сервер](#шаг-6-настройте-выходной-сервер)
7. [Установите AmneziaWG на RU-сервер](#шаг-7-установите-amneziawg-на-ru-сервер)
8. [Подключите AmneziaWG к выходному серверу](#шаг-8-подключите-amneziawg-к-выходному-серверу)
9. [Пользователи и телефоны](#шаг-9-пользователи-и-телефоны)
10. [Проверка](#шаг-10-проверка)

## Шаг 1. Закажите два сервера

**Где:** в панелях управления ваших провайдеров.

| | RU-сервер | Выходной сервер |
| --- | --- | --- |
| Расположение | Россия (Москва, Санкт-Петербург, ...) | Любая страна за пределами России, лучше в ЕС |
| ОС | Debian 13 x64 | Debian 13 x64 |
| Виртуализация | **KVM** (на OpenVZ / LXC AmneziaWG не работает) | Любая |
| Размер | 1 vCPU, 1 ГБ RAM, 10+ ГБ диска | 1 vCPU, 1 ГБ RAM, 10 ГБ диска |
| Сеть | Публичный IPv4 | Публичный IPv4, безлимит или 1+ ТБ/мес. |

- Если есть возможность, выбирайте **почасовую оплату**: если IP окажется заблокирован (шаг 4), сервер можно удалить и создать новый почти бесплатно.
- Российские провайдеры могут отключить сервер, который используется как VPN. Считайте RU-сервер расходным.

**Запишите** оба публичных IP: `RU_IP` и `EXIT_IP`.

<details>
<summary>▸ «Белые списки» мобильного интернета</summary>

При отключениях мобильного интернета в России работают только IP из белых списков, а арендовать сервер с таким IP сейчас нереально. Чтобы проверить, доступен ли IP из российского мобильного интернета прямо сейчас, выполните на телефоне или компьютере с российским мобильным интернетом и выключенным VPN: `curl -k --max-time 10 https://RU_IP`. Быстрый «connection refused» — доступен; таймаут — заблокирован.
</details>

## Шаг 2. Доступ по SSH

**Где:** ваш компьютер. После этого шага вы будете заходить командами `ssh vpn-ru` и `ssh vpn-exit`.

**2.1 Создайте ключ и скопируйте его на оба сервера** (пароль root понадобится в последний раз):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/vpn-shared -C "vpn-shared"
ssh-copy-id -i ~/.ssh/vpn-shared.pub -o IdentitiesOnly=yes root@RU_IP
ssh-copy-id -i ~/.ssh/vpn-shared.pub -o IdentitiesOnly=yes root@EXIT_IP
```

В Windows (PowerShell) вместо `ssh-copy-id`, по одному разу для каждого сервера:

```powershell
type $env:USERPROFILE\.ssh\vpn-shared.pub | ssh -o IdentitiesOnly=yes root@RU_IP "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys"
```

**2.2 Добавьте оба сервера в `~/.ssh/config`, в самое начало файла**, выше всех строк `Include` и `Host *`:

```text
Host vpn-ru
    HostName RU_IP
    User root
    IdentityFile ~/.ssh/vpn-shared
    IdentitiesOnly yes
    ControlMaster no
    ControlPath none

Host vpn-exit
    HostName EXIT_IP
    User root
    IdentityFile ~/.ssh/vpn-shared
    IdentitiesOnly yes
    ControlMaster no
    ControlPath none
```

**Увидите:** `ssh vpn-ru` и `ssh vpn-exit` пускают без пароля.

<details>
<summary>▸ Почему в начале файла и зачем <code>ControlMaster no</code></summary>

SSH берёт первое найденное значение каждой настройки, поэтому блок `Host *`, стоящий выше, перекроет эти строки. `ControlMaster no` отключает общее соединение: когда оно включено, новый вход незаметно использует старое соединение, а закрытие одного терминала может оборвать остальные.
</details>

**2.3 Отключите вход по паролю** на каждом сервере. Зайдите (`ssh vpn-ru`, затем `ssh vpn-exit`) и выполните:

```bash
echo 'PasswordAuthentication no' > /etc/ssh/sshd_config.d/00-nopass.conf
sshd -T | grep -i '^passwordauthentication'
systemctl restart ssh
```

**Увидите:** `passwordauthentication no`. Если выводится `yes`, см. [Проблемы с SSH](troubleshooting.ru.md#проблемы-с-ssh).

<details>
<summary>▸ Почему имя файла начинается с <code>00-</code></summary>

SSH читает `sshd_config.d/` по алфавиту и оставляет первое значение. Во многих облачных образах есть `50-cloud-init.conf`, который пароли **включает**; файл `99-...` был бы проигнорирован.
</details>

Сохраните закрытый ключ `~/.ssh/vpn-shared` в менеджере паролей. Без него попасть на серверы можно будет только через веб-консоль провайдера.

## Шаг 3. Подготовьте оба сервера

**3.1 Скопируйте скрипты** (ваш компьютер, в папке репозитория):

```bash
scp scripts/setup-server.sh scripts/configure-exit.sh scripts/diagnose.py vpn-exit:
scp scripts/setup-server.sh scripts/configure-ru-awg.py scripts/awg-monitor.sh scripts/diagnose.py vpn-ru:
```

**3.2 Выходной сервер** (`ssh vpn-exit`). Замените `RU_IP`: подключаться разрешат только с этого IP:

```bash
bash setup-server.sh exit RU_IP
```

**3.3 RU-сервер** (`ssh vpn-ru`):

```bash
bash setup-server.sh ru
```

Каждый запуск занимает несколько минут: обновление системы, автоматические обновления безопасности, BBR, файрвол, Xray. **Увидите** в конце: `Done`, версию Xray, `TCP: bbr` и правила файрвола. Прежде чем закрыть сессию, проверьте во втором терминале, что по-прежнему можете зайти.

<details>
<summary>▸ Вручную (что делает setup-server.sh)</summary>

На каждом сервере, от root. Если порт SSH не 22, укажите свой. Разрешите SSH **до** включения файрвола.

```bash
apt update && apt full-upgrade -y
apt install -y curl unzip ufw chrony qrencode openssl python3 netcat-openbsd jq vnstat nload unattended-upgrades
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades
printf 'net.core.default_qdisc=fq\nnet.ipv4.tcp_congestion_control=bbr\n' > /etc/sysctl.d/99-bbr.conf && sysctl --system
ufw allow 22/tcp
ufw allow from RU_IP to any port 443 proto tcp      # только на выходном сервере
ufw default deny incoming && ufw default allow outgoing && ufw --force enable
bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
```
</details>

## Шаг 4. Проверьте, что выходной сервер доступен из России

IP выходного сервера может быть уже заблокирован или замедлен в России. Выясните это до всякой настройки.

**4.1 Выходной сервер:** запустите временный тестовый сервер с файлом на 20 МБ. Оставьте его работать:

```bash
mkdir -p /tmp/t && cd /tmp/t && head -c 20M /dev/urandom > test.bin
openssl req -x509 -newkey rsa:2048 -nodes -keyout k.pem -out c.pem -days 1 -subj "/CN=t" 2>/dev/null
openssl s_server -accept 443 -cert c.pem -key k.pem -WWW
```

**4.2 RU-сервер:** замените `EXIT_IP` и выполните:

```bash
curl -k -o /dev/null --max-time 60 -w "HTTP %{http_code}, %{size_download} bytes in %{time_total}s\n" https://EXIT_IP/test.bin
```

| Вы видите | Что это значит |
| --- | --- |
| `HTTP 200, 20971520 bytes` за несколько секунд | Всё хорошо, продолжайте |
| Таймаут | IP заблокирован в России: создайте новый выходной сервер и повторите |
| Обрывается через несколько КБ | DPI режет этого провайдера: попробуйте другого |

**4.3 Выходной сервер:** нажмите Ctrl+C, затем `rm -rf /tmp/t`.

## Шаг 5. Выберите сайт для маскировки выходного сервера

REALITY выдаёт выходной сервер за настоящий сайт — его сайт для маскировки (`EXIT_SNI`). Лучший вариант — небольшой сайт **в том же дата-центре**, что и выходной сервер. Избегайте известных сайтов вроде `www.microsoft.com`: их используют очень многие VPN.

**5.1 Найдите кандидатов на своём компьютере** (папка репозитория, домашняя сеть, не офисная; около минуты):

```bash
python3 scripts/diagnose.py scan EXIT_IP exit      # Mac / Linux
py scripts\diagnose.py scan EXIT_IP exit           # Windows (Python: winget install Python.Python.3.12)
```

**Увидите:** список кандидатов и готовую команду `check`.

**5.2 Проверьте 3–4 из них** на выходном сервере, а выбранный — ещё и на RU-сервере (соединение RU → выходной сервер начинается в России):

```bash
python3 diagnose.py check site1 site2 site3
```

**Выберите** сайт с `GOOD (same network)` и наименьшим `TCP_MS`, который не показывает `FAIL` на RU-сервере. Второй оставьте запасным.

<details>
<summary>▸ Ручная проверка сайта (без diagnose.py)</summary>

На сервере. Сайт должен ответить `2` (HTTP/2 поверх TLS 1.3, действительный сертификат). Для `GOOD` первые три числа IP сайта совпадают с IP сервера:

```bash
curl -so /dev/null --tlsv1.3 --http2 -w 'HTTP/%{http_version}, connect %{time_connect}s, IP %{remote_ip}\n' https://SITE
hostname -I
```
</details>

## Шаг 6. Настройте выходной сервер

**Где:** выходной сервер.

```bash
bash configure-exit.sh EXIT_SNI
```

**Увидите:** `Exit server configured ... Xray is running` и **ссылку-мост** (`vless://...#bridge`). Скопируйте строку целиком для шага 8. В ней есть ключ: никому её не отправляйте. Повторный запуск выводит ту же ссылку.

<details>
<summary>▸ Вручную (что делает configure-exit.sh)</summary>

**6.1 Создайте ключи** и запишите значения:

```bash
xray x25519            # PrivateKey = PRIV, Password = PUB (the public key)
xray uuid              # UUID
openssl rand -hex 8    # SID
```

**6.2 Запишите конфиг** (подставьте четыре значения) и запустите Xray:

```bash
PRIV=...; UUID=...; SID=...; SNI=EXIT_SNI
jq -n --arg priv "$PRIV" --arg id "$UUID" --arg sid "$SID" --arg sni "$SNI" '{
  log: {loglevel:"warning", access:"none"},
  inbounds: [{tag:"from-ru", listen:"0.0.0.0", port:443, protocol:"vless",
    settings: {clients:[{id:$id, flow:"xtls-rprx-vision", email:"ru-bridge"}], decryption:"none"},
    streamSettings: {network:"tcp", security:"reality",
      realitySettings: {dest:($sni+":443"), serverNames:[$sni], privateKey:$priv, shortIds:[$sid]}},
    sniffing: {enabled:true, destOverride:["http","tls","quic"], routeOnly:true}}],
  outbounds: [{tag:"direct", protocol:"freedom"}, {tag:"block", protocol:"blackhole"}],
  routing: {rules:[{type:"field", ip:["geoip:private"], outboundTag:"block"},
                   {type:"field", protocol:["bittorrent"], outboundTag:"block"}]}
}' > /usr/local/etc/xray/config.json
xray run -test -config /usr/local/etc/xray/config.json && systemctl restart xray && systemctl is-active xray
```

**6.3 Ссылка-мост** — это те же значения в одной строке:

```text
vless://UUID@EXIT_IP:443?encryption=none&security=reality&sni=EXIT_SNI&fp=chrome&pbk=PUB&sid=SID&type=tcp&flow=xtls-rprx-vision#bridge
```

Позже `configure-exit.sh` может взять ручную настройку на себя: он использует ключи из этого конфига.
</details>

## Шаг 7. Установите AmneziaWG на RU-сервер

**Где:** приложение AmneziaVPN на компьютере или телефоне (сначала обновите его).

1. **+** → **Self-hosted VPN** (свой сервер) → введите `RU_IP`, пользователя `root` и **закрытый** ключ `~/.ssh/vpn-shared`. Вставьте ключ целиком, вместе со строками BEGIN/END. На Mac его копирует команда `pbcopy < ~/.ssh/vpn-shared`.
2. Выберите протокол **AmneziaWG** и дайте приложению его установить. Он работает в Docker на RU-сервере.

**Увидите:** приложение показывает сервер как подключённый. Сайты пока не проверяйте: до шага 8 телефоны выходят в интернет напрямую через IP RU-сервера.

## Шаг 8. Подключите AmneziaWG к выходному серверу

**Где:** RU-сервер. Вставьте ссылку-мост из шага 6 **в одинарных кавычках**:

```bash
python3 configure-ru-awg.py 'vless://...#bridge'
```

Скрипт находит контейнер AmneziaWG, записывает конфиг Xray, направляет трафик контейнера в Xray (служба `awg-tproxy`) и открывает порт AmneziaWG в файрволе. **Увидите:** список проверок `OK` и `Result: everything is in place.`

<details>
<summary>▸ Что RU-сервер делает с трафиком</summary>

- Российские сайты идут напрямую: `.ru`, `.su`, `.рф`, российские IP, а также серверы VK, Яндекса, Авито, Wildberries и 2ГИС.
- Всё остальное идёт на выходной сервер по VLESS + REALITY.
- Какие сайты посещают люди, не записывается (`log.access` = `none`).
- `systemctl stop awg-tproxy` выключает цепочку: телефоны тогда выходят напрямую через IP RU-сервера.
</details>

<details>
<summary>▸ Вручную (что делает configure-ru-awg.py)</summary>

**8.1 Узнайте UDP-порт и сети контейнера AmneziaWG:**

```bash
docker ps --format '{{.Names}}\t{{.Ports}}'
docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{$v.IPAddress}}/{{$v.IPPrefixLen}} gw {{$v.Gateway}}{{"\n"}}{{end}}' amnezia-awg2
ip -br a | grep -E 'docker0|amn'
```

Запишите UDP-порт (`AWG_PORT`) и для каждой сети — её подсеть и интерфейс хоста с адресом шлюза. Обычно: `bridge` = `172.17.0.0/16` на `docker0`, `amnezia-dns-net` = `172.29.172.0/24` на `amn0`.

**8.2 Конфиг Xray.** Возьмите значения из ссылки-моста: `vless://UUID@EXIT_IP:443?...sni=EXIT_SNI...pbk=PUB&sid=SID...`

```bash
UUID=...; EXIT_IP=...; EXIT_SNI=...; PUB=...; SID=...
jq -n --arg ip "$EXIT_IP" --arg id "$UUID" --arg sni "$EXIT_SNI" --arg pbk "$PUB" --arg sid "$SID" '{
  log: {loglevel:"warning", access:"none"},
  dns: {servers:["https://1.1.1.1/dns-query","https://8.8.8.8/dns-query"], queryStrategy:"UseIPv4"},
  inbounds: [{tag:"phones", listen:"127.0.0.1", port:12345, protocol:"dokodemo-door",
    settings: {network:"tcp,udp", followRedirect:true},
    streamSettings: {sockopt:{tproxy:"tproxy"}},
    sniffing: {enabled:true, destOverride:["http","tls","quic"], routeOnly:true}}],
  outbounds: [
    {tag:"to-exit", protocol:"vless",
     settings: {vnext:[{address:$ip, port:443, users:[{id:$id, flow:"xtls-rprx-vision", encryption:"none"}]}]},
     streamSettings: {network:"tcp", security:"reality",
       realitySettings: {serverName:$sni, fingerprint:"chrome", publicKey:$pbk, shortId:$sid}}},
    {tag:"direct", protocol:"freedom", streamSettings:{sockopt:{domainStrategy:"UseIPv4"}}},
    {tag:"block", protocol:"blackhole"}],
  routing: {domainStrategy:"IPIfNonMatch", rules:[
    {type:"field", outboundTag:"direct", domain:["domain:ru","domain:su","domain:xn--p1ai",
      "domain:vk.com","domain:vk.me","domain:userapi.com","domain:vkuser.net","domain:mycdn.me","domain:okcdn.ru",
      "domain:yandex.net","domain:yandex.com","domain:yastatic.net",
      "domain:avito.st","domain:wbstatic.net","domain:wbbasket.ru","domain:2gis.com","domain:2gis.ru",
      "full:cp.cloudflare.com"]},
    {type:"field", outboundTag:"direct", ip:["geoip:ru","geoip:private"]},
    {type:"field", outboundTag:"to-exit", network:"tcp,udp"}]}
}' > /usr/local/etc/xray/config.json
xray run -test -config /usr/local/etc/xray/config.json && systemctl restart xray
ss -lntup | grep 12345      # 127.0.0.1:12345, tcp and udp
```

`listen` должен быть `127.0.0.1`: с `0.0.0.0` Xray открывает IPv6-сокет, до которого TPROXY не доставляет пакеты.

**8.3 TPROXY: трафик контейнера в Xray.** Подставьте свои подсети и интерфейсы из 8.1 в `NET1/IF1/NET2/IF2`:

```bash
cat > /usr/local/sbin/awg-tproxy <<'EOF'
#!/bin/sh
P=12345; M=1; T=100
NET1=172.17.0.0/16;   IF1=docker0
NET2=172.29.172.0/24; IF2=amn0
down() {
  while iptables -t mangle -D PREROUTING -i $IF1 -s $NET1 -j AWG_XRAY 2>/dev/null; do :; done
  while iptables -t mangle -D PREROUTING -i $IF2 -s $NET2 -j AWG_XRAY 2>/dev/null; do :; done
  iptables -t mangle -F AWG_XRAY 2>/dev/null; iptables -t mangle -X AWG_XRAY 2>/dev/null
  while ip rule del fwmark $M table $T 2>/dev/null; do :; done; ip route flush table $T 2>/dev/null
}
up() {
  sysctl -qw net.bridge.bridge-nf-call-iptables=0   # Docker sets 1, then TPROXY doesn't work
  down
  ip rule add fwmark $M table $T
  ip route add local 0.0.0.0/0 dev lo table $T
  iptables -t mangle -N AWG_XRAY
  iptables -t mangle -A AWG_XRAY -m conntrack --ctdir REPLY -j RETURN
  iptables -t mangle -A AWG_XRAY -d 10.0.0.0/8,100.64.0.0/10,127.0.0.0/8,169.254.0.0/16,172.16.0.0/12,192.168.0.0/16,224.0.0.0/3 -j RETURN
  iptables -t mangle -A AWG_XRAY -p tcp -j TPROXY --on-ip 127.0.0.1 --on-port $P --tproxy-mark $M
  iptables -t mangle -A AWG_XRAY -p udp -j TPROXY --on-ip 127.0.0.1 --on-port $P --tproxy-mark $M
  iptables -t mangle -A PREROUTING -i $IF1 -s $NET1 -j AWG_XRAY
  iptables -t mangle -A PREROUTING -i $IF2 -s $NET2 -j AWG_XRAY
}
case "$1" in up) up;; down) down;; *) echo "usage: $0 up|down"; exit 1;; esac
EOF
chmod +x /usr/local/sbin/awg-tproxy

cat > /etc/systemd/system/awg-tproxy.service <<'EOF'
[Unit]
Description=AmneziaWG -> Xray TPROXY
After=network-online.target ufw.service docker.service xray.service
Wants=network-online.target
PartOf=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/awg-tproxy up
ExecStop=/usr/local/sbin/awg-tproxy down

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload && systemctl enable awg-tproxy
```

**8.4 Файрвол**, затем перезапуск Docker и службы TPROXY:

```bash
AWG_PORT=...
ufw allow $AWG_PORT/udp comment 'AmneziaWG'
ufw allow in on docker0 comment 'AWG -> Xray tproxy'
ufw allow in on amn0 comment 'AWG -> Xray tproxy'
# TPROXY'd packets keep their original destination; without this ufw drops them
grep -q 'mark --mark 0x1 -j ACCEPT' /etc/ufw/before.rules || \
  sed -i '0,/^-A ufw-before-input -i lo -j ACCEPT/s//-A ufw-before-input -m mark --mark 0x1 -j ACCEPT\n&/' /etc/ufw/before.rules
ufw reload
systemctl restart docker && sleep 3 && systemctl restart awg-tproxy
```

**8.5 Проверка:**

```bash
systemctl is-active xray awg-tproxy docker                 # active x3
sysctl net.bridge.bridge-nf-call-iptables                  # = 0
iptables -t mangle -S PREROUTING | grep -c AWG_XRAY        # number of container networks
iptables -S ufw-before-input | grep -c 'mark 0x1'          # 1
ip rule | grep 'fwmark 0x1'                                # fwmark 0x1 lookup 100
```
</details>

## Шаг 9. Пользователи и телефоны

**9.1 Один ключ на человека.** В приложении AmneziaVPN: сервер → **Поделиться** (Share) → AmneziaWG → введите имя → отправьте ключ `vpn://` через Telegram, WhatsApp или Signal, **но не через MAX**. Сначала проверьте свой ключ.

**9.2 На каждом телефоне**, в [AmneziaVPN](https://amnezia.org) (названия пунктов меню в разных версиях могут немного отличаться):

1. **+** → вставить ключ → подтвердить, затем подключиться и разрешить Android создать VPN.
2. Раздельное туннелирование → **по приложениям** → режим **«выбранные приложения без VPN»** → добавьте **MAX**.
3. Раздельное туннелирование **по сайтам / IP-адресам**: убедитесь, что оно **выключено**.

Затем выполните проверки из раздела [Защита от MAX](max-protection.ru.md).

## Шаг 10. Проверка

**10.1 На телефоне** с включённым VPN:

| Откройте | Должно показать |
| --- | --- |
| `ifconfig.me` | `EXIT_IP` |
| `yandex.ru/internet` | `RU_IP` |
| YouTube | Видео играет |
| MAX | Работает |

Если нет, см. [Тест показывает не тот IP](troubleshooting.ru.md#тест-показывает-не-тот-ip). Не используйте для проверки `2ip.ru`: он может показать `EXIT_IP`, даже когда маршрутизация правильная.

**10.2 На RU-сервере:** `python3 diagnose.py all` проверяет всё со стороны сервера.

**10.3 Необязательно:** перезагрузите RU-сервер (`reboot`) и проверьте снова, чтобы убедиться, что всё поднимается само.

**Готово.** Дальше: [сохраните ключи выходного сервера](maintenance.ru.md#резервные-копии).
