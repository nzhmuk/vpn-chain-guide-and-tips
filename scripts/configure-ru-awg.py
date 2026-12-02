#!/usr/bin/env python3
"""configure-ru-awg.py - connects AmneziaWG on the RU server to the exit server through Xray.

Usage:  python3 configure-ru-awg.py 'BRIDGE_LINK' [--container NAME] [--force]

Run as root on the RU server, after:
  - setup-server.sh ru         (system update, firewall, BBR, Xray),
  - AmneziaWG installed on this server with the AmneziaVPN app,
  - configure-exit.sh on the exit server (it prints BRIDGE_LINK). Keep the single quotes.

What it does:
  1. Finds the AmneziaWG container, its UDP port and its Docker networks.
  2. Writes the Xray config: a TPROXY inbound on 127.0.0.1:12345 for the phones' traffic,
     Russian sites out directly, everything else to the exit server (from BRIDGE_LINK).
     The new config is tested before it replaces the old one; the old one is backed up.
  3. Installs /usr/local/sbin/awg-tproxy and the awg-tproxy service, which send the
     AmneziaWG container's traffic into Xray.
  4. Firewall: allows the AmneziaWG UDP port and the container's networks, and lets
     TPROXY-marked packets through ufw.
  5. Checks that everything is in place.

Safe to run again: with a new bridge link, or after reinstalling AmneziaWG in the app.

  --container NAME   the AmneziaWG container (default: found automatically, amnezia-awg*)
  --force            replace a config that has a VLESS inbound for phones (Plan B)

Rollback (phones go straight out through the RU IP, without the exit server):
  systemctl stop awg-tproxy
"""
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import parse_qs, unquote, urlparse

XRAY = os.environ.get("XRAY", "xray")
CFG_DIR = os.environ.get("CFG_DIR", "/usr/local/etc/xray")
CFG = os.path.join(CFG_DIR, "config.json")
NEW = os.path.join(CFG_DIR, "config.new.json")
TPROXY_PORT, MARK, TABLE = 12345, 1, 100
AWG_SCRIPT = "/usr/local/sbin/awg-tproxy"
UNIT = "/etc/systemd/system/awg-tproxy.service"
UFW_BEFORE = "/etc/ufw/before.rules"
UFW_MARK_RULE = "-A ufw-before-input -m mark --mark 0x%x -j ACCEPT" % MARK
UFW_ANCHOR = "-A ufw-before-input -i lo -j ACCEPT"

DIRECT_DOMAINS = [
    "domain:ru", "domain:su", "domain:xn--p1ai",
    "domain:vk.com", "domain:vk.me", "domain:userapi.com", "domain:vkuser.net", "domain:mycdn.me",
    "domain:okcdn.ru",
    "domain:yandex.net", "domain:yandex.com", "domain:yastatic.net",
    "domain:avito.st", "domain:wbstatic.net", "domain:wbbasket.ru",
    "domain:2gis.com", "domain:2gis.ru",
    "full:cp.cloudflare.com",
]


def die(msg):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(1)


def step(msg):
    print("\n==> " + msg)


def run(cmd, check=False):
    """Runs a command; returns (exit code, stdout + stderr)."""
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    except FileNotFoundError:
        if check:
            die("%s is not installed" % cmd[0])
        return 127, ""
    if check and p.returncode != 0:
        die("%s failed:\n%s" % (" ".join(cmd), p.stdout.strip()))
    return p.returncode, p.stdout


# ---------------------------------------------------------------- inputs

def parse_bridge(link):
    if not link.startswith("vless://"):
        die("the argument must be the vless:// bridge link from configure-exit.sh (in single quotes)")
    u = urlparse(link)
    q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
    for k in ("security", "sni", "pbk", "sid"):
        if k not in q or (k != "sid" and not q[k]):
            die("bridge link has no '%s' - copy the whole line from configure-exit.sh, inside single quotes" % k)
    if not u.username or not u.hostname:
        die("bridge link has no user ID or address - copy the whole line from configure-exit.sh")
    return {
        "id": u.username, "host": u.hostname, "port": u.port or 443,
        "sni": q["sni"], "pbk": q["pbk"], "sid": q["sid"], "fp": q.get("fp") or "chrome",
        "type": q.get("type") or "tcp", "flow": q.get("flow", ""),
        "path": unquote(q.get("path") or "/"), "mode": q.get("mode") or "auto",
    }


def find_container(name):
    rc, out = run(["docker", "ps", "--format", "{{.Names}}"])
    if rc == 127:
        die("Docker is not installed: install AmneziaWG on this server with the AmneziaVPN app first")
    names = out.split()
    if name:
        if name not in names:
            die("container %s is not running (running: %s)" % (name, ", ".join(names) or "none"))
        return name
    awg = [n for n in names if n.startswith("amnezia-awg")]
    if not awg:
        die("no AmneziaWG container (amnezia-awg*) is running: install AmneziaWG with the AmneziaVPN app first")
    if len(awg) > 1:
        die("several AmneziaWG containers: %s - choose one with --container NAME" % ", ".join(awg))
    return awg[0]


def container_networks(container):
    """[(host interface, container subnet)] for each Docker network of the container."""
    _, out = run(["docker", "inspect", "-f", "{{json .NetworkSettings.Networks}}", container], check=True)
    nets = json.loads(out)
    _, addrs = run(["ip", "-o", "-4", "addr", "show"], check=True)
    host = []  # (iface, interface address)
    for line in addrs.splitlines():
        m = re.match(r"\d+:\s+(\S+)\s+inet\s+(\S+)", line)
        if m:
            host.append((m.group(1), ipaddress.IPv4Interface(m.group(2))))
    pairs = []
    for name, n in nets.items():
        if not n.get("IPAddress"):
            continue
        subnet = ipaddress.IPv4Network("%s/%s" % (n["IPAddress"], n.get("IPPrefixLen") or 32), strict=False)
        iface = next((i for i, a in host if str(a.ip) == n.get("Gateway")), None) or \
            next((i for i, a in host if a.network == subnet), None)
        if not iface:
            die("can't find the host interface for Docker network %s (%s)" % (name, subnet))
        pairs.append((iface, str(subnet)))
    if not pairs:
        die("the container %s has no IPv4 Docker networks" % container)
    return pairs


def awg_port(container):
    _, out = run(["docker", "port", container], check=True)
    ports = sorted({line.rsplit(":", 1)[-1].strip() for line in out.splitlines() if "/udp" in line})
    if not ports:
        die("the container %s publishes no UDP port: is it the AmneziaWG container?" % container)
    return ports[0]


# ---------------------------------------------------------------- Xray

def xray_config(b):
    stream = {
        "network": b["type"], "security": "reality",
        "realitySettings": {"serverName": b["sni"], "fingerprint": b["fp"],
                            "publicKey": b["pbk"], "shortId": b["sid"]},
    }
    if b["type"] == "xhttp":
        stream["xhttpSettings"] = {"path": b["path"], "mode": b["mode"]}
    return {
        "log": {"loglevel": "warning", "access": "none"},
        "dns": {"servers": ["https://1.1.1.1/dns-query", "https://8.8.8.8/dns-query"], "queryStrategy": "UseIPv4"},
        "inbounds": [{
            # 127.0.0.1, not 0.0.0.0: with 0.0.0.0 Go opens a dual-stack [::] socket and TPROXY doesn't deliver to it
            "tag": "phones", "listen": "127.0.0.1", "port": TPROXY_PORT, "protocol": "dokodemo-door",
            "settings": {"network": "tcp,udp", "followRedirect": True},
            "streamSettings": {"sockopt": {"tproxy": "tproxy"}},
            "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"], "routeOnly": True},
        }],
        "outbounds": [
            {"tag": "to-exit", "protocol": "vless",
             "settings": {"vnext": [{"address": b["host"], "port": b["port"],
                                     "users": [{"id": b["id"], "flow": b["flow"], "encryption": "none"}]}]},
             "streamSettings": stream},
            {"tag": "direct", "protocol": "freedom", "streamSettings": {"sockopt": {"domainStrategy": "UseIPv4"}}},
            {"tag": "block", "protocol": "blackhole"},
        ],
        "routing": {"domainStrategy": "IPIfNonMatch", "rules": [
            {"type": "field", "outboundTag": "direct", "domain": DIRECT_DOMAINS},
            {"type": "field", "outboundTag": "direct", "ip": ["geoip:ru", "geoip:private"]},
            {"type": "field", "outboundTag": "to-exit", "network": "tcp,udp"},
        ]},
    }


def set_perms(path):
    """Same owner and mode as the Xray installer uses (root:xray, 640)."""
    try:
        import grp
        gid = grp.getgrnam("xray").gr_gid
        os.chown(path, 0, gid)
        os.chmod(path, 0o640)
    except (ImportError, KeyError):
        os.chmod(path, 0o644)


def write_xray(b, force):
    if os.path.exists(CFG):
        try:
            old = json.load(open(CFG))
        except ValueError:
            old = {}
        vless_phones = [i for i in old.get("inbounds", []) if i.get("tag") == "phones" and i.get("protocol") == "vless"]
        if vless_phones and not force:
            die("this config has a VLESS inbound for phones (Plan B): replacing it cuts off the VLESS keys. "
                "Add --force if that is what you want")
    with open(NEW, "w") as f:
        json.dump(xray_config(b), f, indent=2)
    set_perms(NEW)
    rc, out = run([XRAY, "run", "-test", "-config", NEW])
    if rc != 0:
        os.remove(NEW)
        die("the new Xray config failed the test - the current config was not changed:\n" + out.strip())
    if os.path.exists(CFG):
        shutil.copy2(CFG, "%s.bak.%s" % (CFG, time.strftime("%Y%m%d-%H%M%S")))
    os.replace(NEW, CFG)
    run(["systemctl", "enable", "xray"])
    run(["systemctl", "restart", "xray"])
    if run(["systemctl", "is-active", "--quiet", "xray"])[0] != 0:
        die("Xray did not start: journalctl -u xray -e --no-pager")


# ---------------------------------------------------------------- TPROXY

def tproxy_script(pairs):
    jumps_del = "\n".join(
        "  while iptables -t mangle -D PREROUTING -i %s -s %s -j AWG_XRAY 2>/dev/null; do :; done" % p for p in pairs)
    jumps_add = "\n".join("  iptables -t mangle -A PREROUTING -i %s -s %s -j AWG_XRAY" % p for p in pairs)
    return """#!/bin/sh
# Written by configure-ru-awg.py: AmneziaWG container traffic -> Xray TPROXY 127.0.0.1:{port}
P={port}; M={mark}; T={table}
down() {{
{jumps_del}
  iptables -t mangle -F AWG_XRAY 2>/dev/null; iptables -t mangle -X AWG_XRAY 2>/dev/null
  while ip rule del fwmark $M table $T 2>/dev/null; do :; done; ip route flush table $T 2>/dev/null
}}
up() {{
  # Docker sets this to 1; then TPROXY runs at bridge level and the socket assignment is lost
  sysctl -qw net.bridge.bridge-nf-call-iptables=0
  down
  ip rule add fwmark $M table $T
  ip route add local 0.0.0.0/0 dev lo table $T
  iptables -t mangle -N AWG_XRAY
  # replies (e.g. AmneziaWG's own UDP to the phones) and private destinations are left alone
  iptables -t mangle -A AWG_XRAY -m conntrack --ctdir REPLY -j RETURN
  iptables -t mangle -A AWG_XRAY -d 10.0.0.0/8,100.64.0.0/10,127.0.0.0/8,169.254.0.0/16,172.16.0.0/12,192.168.0.0/16,224.0.0.0/3 -j RETURN
  iptables -t mangle -A AWG_XRAY -p tcp -j TPROXY --on-ip 127.0.0.1 --on-port $P --tproxy-mark $M
  iptables -t mangle -A AWG_XRAY -p udp -j TPROXY --on-ip 127.0.0.1 --on-port $P --tproxy-mark $M
{jumps_add}
}}
case "$1" in up) up;; down) down;; *) echo "usage: $0 up|down"; exit 1;; esac
""".format(port=TPROXY_PORT, mark=MARK, table=TABLE, jumps_del=jumps_del, jumps_add=jumps_add)


UNIT_TEXT = """[Unit]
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
"""


def install_tproxy(pairs):
    first = not os.path.exists(UNIT)
    # remove the old rules with the OLD script: the subnets may have changed
    if run(["systemctl", "is-active", "--quiet", "awg-tproxy"])[0] == 0:
        run(["systemctl", "stop", "awg-tproxy"])
    elif os.path.exists(AWG_SCRIPT):
        run([AWG_SCRIPT, "down"])
    with open(AWG_SCRIPT, "w") as f:
        f.write(tproxy_script(pairs))
    os.chmod(AWG_SCRIPT, 0o755)
    with open(UNIT, "w") as f:
        f.write(UNIT_TEXT)
    run(["systemctl", "daemon-reload"], check=True)
    run(["systemctl", "enable", "awg-tproxy"])
    return first


# ---------------------------------------------------------------- firewall

def configure_ufw(port, pairs):
    rc, status = run(["ufw", "status"])
    if rc == 127:
        die("ufw is not installed: run setup-server.sh ru first")
    if "Status: active" not in status:
        die("ufw is off: run setup-server.sh ru first (it turns the firewall on safely)")
    run(["ufw", "allow", "%s/udp" % port, "comment", "AmneziaWG"], check=True)
    for iface, _ in pairs:
        run(["ufw", "allow", "in", "on", iface, "comment", "AWG -> Xray tproxy"], check=True)
    # TPROXY'd packets keep their original destination; ufw-not-local would drop them
    rules = open(UFW_BEFORE).read()
    if UFW_MARK_RULE not in rules:
        if UFW_ANCHOR not in rules:
            die("can't find '%s' in %s: add '%s' before ufw's loopback rule by hand"
                % (UFW_ANCHOR, UFW_BEFORE, UFW_MARK_RULE))
        shutil.copy2(UFW_BEFORE, UFW_BEFORE + ".bak-awg")
        with open(UFW_BEFORE, "w") as f:
            f.write(rules.replace(UFW_ANCHOR, UFW_MARK_RULE + "\n" + UFW_ANCHOR, 1))
    run(["ufw", "reload"], check=True)


# ---------------------------------------------------------------- checks

def checks(pairs):
    fails = 0

    def report(ok, text, fix=""):
        nonlocal fails
        print(("  OK    " if ok else "  FAIL  ") + text + ("" if ok or not fix else " - " + fix))
        fails += 0 if ok else 1

    for svc in ("docker", "xray", "awg-tproxy"):
        report(run(["systemctl", "is-active", "--quiet", svc])[0] == 0, "%s is running" % svc,
               "journalctl -u %s -e --no-pager" % svc)
    report("Status: active" in run(["ufw", "status"])[1], "ufw is on")
    try:
        bridge = open("/proc/sys/net/bridge/bridge-nf-call-iptables").read().strip()
    except OSError:
        bridge = "0"
    report(bridge == "0", "net.bridge.bridge-nf-call-iptables = 0", "systemctl restart awg-tproxy")
    jumps = run(["iptables", "-t", "mangle", "-S", "PREROUTING"])[1].count("AWG_XRAY")
    report(jumps == len(pairs), "TPROXY rules for %d container network(s)" % len(pairs), "systemctl restart awg-tproxy")
    report("mark 0x1" in run(["iptables", "-S", "ufw-before-input"])[1], "ufw lets TPROXY-marked packets through",
           "check %s, then ufw reload" % UFW_BEFORE)
    report("fwmark 0x1 lookup %d" % TABLE in run(["ip", "rule"])[1], "routing rule for TPROXY",
           "systemctl restart awg-tproxy")
    ss = run(["ss", "-lntup"])[1]
    listening = [l for l in ss.splitlines() if "127.0.0.1:%d" % TPROXY_PORT in l]
    report(any(l.startswith("tcp") for l in listening) and any(l.startswith("udp") for l in listening),
           "Xray listens on 127.0.0.1:%d (TCP and UDP)" % TPROXY_PORT, "journalctl -u xray -e --no-pager")
    return fails


# ---------------------------------------------------------------- main

def main():
    args = sys.argv[1:]
    if not args or any(a in ("-h", "--help") for a in args):
        print(__doc__.strip())
        return 1
    force = "--force" in args
    container = None
    if "--container" in args:
        i = args.index("--container")
        if i + 1 >= len(args):
            die("--container needs a name")
        container = args[i + 1]
        del args[i:i + 2]
    links = [a for a in args if a != "--force"]
    if len(links) != 1:
        die("usage: python3 configure-ru-awg.py 'BRIDGE_LINK' [--container NAME] [--force]")
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        die("run as root")
    if not shutil.which(XRAY):
        die("Xray is not installed: run setup-server.sh ru first")
    bridge = parse_bridge(links[0])

    step("AmneziaWG")
    container = find_container(container)
    port = awg_port(container)
    pairs = container_networks(container)
    print("Container %s, UDP port %s, networks: %s" % (container, port, ", ".join("%s %s" % p for p in pairs)))

    step("Xray: phones' traffic -> exit server %s:%s (%s)" % (bridge["host"], bridge["port"], bridge["type"]))
    write_xray(bridge, force)
    print("Config written and tested, Xray restarted.")

    step("TPROXY: AmneziaWG container -> Xray")
    first = install_tproxy(pairs)
    print("Installed %s and the awg-tproxy service." % AWG_SCRIPT)

    step("Firewall")
    configure_ufw(port, pairs)
    print("Allowed %s/udp and %s; TPROXY-marked packets accepted." % (port, ", ".join(i for i, _ in pairs)))

    if first:
        step("Restarting Docker (first run: AmneziaWG connections drop for a few seconds)")
        run(["systemctl", "restart", "docker"])
        time.sleep(3)
    run(["systemctl", "restart", "awg-tproxy"])

    step("Check")
    fails = checks(pairs)
    print()
    if fails:
        print("Result: %d problem(s) - see the FAIL lines. Rollback if phones lose internet: systemctl stop awg-tproxy" % fails)
        return 1
    print("Result: everything is in place.")
    print("Next: connect a phone with an AmneziaWG key and open ifconfig.me (must show the exit server's IP)")
    print("and yandex.ru/internet (must show this server's IP).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
