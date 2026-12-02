# Обслуживание

[English](maintenance.md) | **Русский** · [← Назад к README](../README.ru.md)

## Содержание

- [Пользователи](#пользователи)
- [Смена сайта для маскировки выходного сервера](#смена-сайта-для-маскировки-выходного-сервера)
- [Обновления](#обновления)
- [Резервные копии](#резервные-копии)
- [Замена заблокированного RU-сервера](#замена-заблокированного-ru-сервера)
- [Мониторинг](#мониторинг)

## Пользователи

Пользователи — это ключи AmneziaWG, ими управляют в приложении AmneziaVPN:

| Задача | В приложении |
| --- | --- |
| Добавить пользователя | Сервер → **Поделиться** (Share) → AmneziaWG → введите имя → отправьте ключ `vpn://` |
| Удалить пользователя или утёкший ключ | Сервер → список пользователей → отзовите ключ |

Отправляйте ключи через Telegram, WhatsApp или Signal, но не через MAX. Кто подключён: `bash awg-monitor.sh` на RU-сервере.

## Смена сайта для маскировки выходного сервера

Когда `python3 diagnose.py` показывает для него `FAIL`. Возьмите запасной сайт или выберите новый, как в [Установке, шаг 5](setup.ru.md#шаг-5-выберите-сайт-для-маскировки-выходного-сервера).

```bash
bash configure-exit.sh NEW_SNI                  # выходной сервер: выведет новую ссылку-мост
python3 configure-ru-awg.py 'NEW_BRIDGE_LINK'   # RU-сервер
```

Ключи на телефонах остаются прежними.

<details>
<summary>▸ Вручную</summary>

Сайт указан в трёх местах. Выходной сервер: `dest` и `serverNames` входящего подключения `from-ru`. RU-сервер: `serverName` исходящего подключения `to-exit`.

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

## Обновления

Обновления безопасности ставятся автоматически каждый день. Раз в месяц на обоих серверах:

```bash
apt update && apt full-upgrade -y
bash -c "$(curl -fsSL https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
systemctl restart xray
```

Вторая строка обновляет Xray; конфиг сохраняется. Если после обновления ядра нужна перезагрузка: `reboot`, всё запустится само. Потом проверьте, что телефон подключается, или запустите `python3 diagnose.py`.

Если вы переустанавливаете или обновляете AmneziaWG в приложении, его порт и сети могут измениться: снова запустите `python3 configure-ru-awg.py 'BRIDGE_LINK'`.

## Резервные копии

Только на выходном сервере есть то, что нельзя создать заново: его ключи. Если они потеряны, нужна новая ссылка-мост (по одной команде на каждом сервере); ключи на телефонах это не затрагивает. Сохраните их со своего компьютера после настройки выходного сервера:

```bash
scp vpn-exit:/usr/local/etc/xray/vpn-exit.env ~/vpn-exit.env
```

Храните файл в менеджере паролей или в зашифрованной папке и **никогда** не кладите в этот репозиторий. Чтобы восстановить: скопируйте его обратно в `/usr/local/etc/xray/vpn-exit.env` и выполните `bash configure-exit.sh EXIT_SNI`.

RU-серверу резервная копия не нужна: его конфиг Xray собирается из ссылки-моста, а ключи AmneziaWG всё равно привязаны к его IP.

## Замена заблокированного RU-сервера

Выходной сервер остаётся. Все получают новые ключи, потому что IP внутри ключей меняется.

1. Закажите новый сервер и выполните для него [шаги установки 1–3](setup.ru.md) (в `~/.ssh/config` поменяйте `HostName` у `vpn-ru`).
2. На выходном сервере замените правило файрвола:

   ```bash
   ufw delete allow from OLD_RU_IP to any port 443 proto tcp
   ufw allow from NEW_RU_IP to any port 443 proto tcp
   ```

3. Выполните [шаги установки 7–9](setup.ru.md#шаг-7-установите-amneziawg-на-ru-сервер). Ссылку-мост покажет `bash configure-exit.sh EXIT_SNI` на выходном сервере.
4. Отправьте всем новые ключи, затем удалите старый сервер у провайдера.

## Мониторинг

| Команда | Где | Что показывает |
| --- | --- | --- |
| `bash awg-monitor.sh` | RU-сервер | Пользователи, кто онлайн, трафик по пользователям, скорость в реальном времени |
| `python3 diagnose.py` | Оба | Общее состояние |
| `vnstat -d` / `vnstat -m` | Оба | Общий трафик за день / месяц |
| `nload` | Оба | Скорость в реальном времени, выход — `q` |

Какие сайты посещают люди, не записывается: журнал доступа Xray выключен. `python3 diagnose.py watch` записывает его на несколько минут, когда нужно найти неполадку, и потом удаляет.
