#!/usr/bin/env python3
"""diagnose.py - finds out why the VPN doesn't work, and finds camouflage sites.

On a server, as root:
  python3 diagnose.py                  same as "status"
  python3 diagnose.py status           read-only overview: Xray, config, firewall,
                                       camouflage sites, link to the exit server, recent errors
  python3 diagnose.py chain            tests the whole chain from the RU server: exit IP,
                                       Google, YouTube, Russian sites, and which way each goes
  python3 diagnose.py route SITE...    which way each site goes: via the exit, or direct
  python3 diagnose.py speed            download speed: direct, and through the chain
  python3 diagnose.py all              status + chain + speed
  python3 diagnose.py watch MINUTES [PATTERN] [--yes]
                                       records the users' real traffic for MINUTES and
                                       summarizes it (default PATTERN: YouTube). RU server only
  python3 diagnose.py check SITE...    tests candidate camouflage sites from this server

On your own computer (from home, not from an office network, not on the servers):
  python3 diagnose.py scan SERVER_IP [NAME]
                                       finds camouflage sites hosted next to a server

chain, route and speed don't touch the running Xray: they start a second, temporary Xray
with the same routing on 127.0.0.1 and stop it afterwards. Users notice nothing.
watch is the only command that changes the live config (it turns on the access log): it
restarts Xray twice, puts the config back even if interrupted, and deletes the log.

Exit code: 0 = no problems found, 1 = problems found (lines marked FAIL).
Needs only Python 3.7+ (standard library). Server commands also use curl and xray.
"""
import concurrent.futures
import csv
import ipaddress
import json
import os
import re
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request

XRAY = os.environ.get("XRAY", "xray")
CFG_DIR = os.environ.get("CFG_DIR", "/usr/local/etc/xray")
CFG = os.path.join(CFG_DIR, "config.json")
NEW = os.path.join(CFG_DIR, "config.new.json")
TEST_PORT = int(os.environ.get("TEST_PORT", "10808"))
WATCH_LOG = os.environ.get("WATCH_LOG", "/var/log/xray/diagnose-access.log")
DEFAULT_PATTERN = r"youtube|googlevideo|ytimg|ggpht"
PORT = 443

SCAN_TIMEOUT, SCAN_THREADS, CHECK_TIMEOUT = 4, 32, 8

# Certificates to skip in scan results: wildcards, bare IPs, hosting panels and defaults,
# internal tools, mail/dev/test hosts, big brands (copied by many VPN users).
SKIP = re.compile(
    r"^\*|^[0-9.]+$|fvds|firstvds|vultr|bitrix|parking|default|kubernetes|litespeed|"
    r"sslip\.io|nip\.io|localhost|cloudwaysapps|wpmudev|gridpane|hestia|fastpanel|plesk|"
    r"cpanel|^admin|admin\.|^gitlab|^mx\.|^mail\.|^dev-|^dev\.|^test|^api\.|\.3cx\.|"
    r"yandex|vk\.com|google|yahoo|microsoft|apple|amazon|cloudflare|invalid|example",
    re.I,
)


# ================================================================ output

class Report:
    fails = 0
    warns = 0

    @staticmethod
    def hdr(text):
        print("\n== " + text)

    @classmethod
    def ok(cls, text):
        print("  OK    " + text)

    @classmethod
    def bad(cls, text):
        print("  FAIL  " + text)
        cls.fails += 1

    @classmethod
    def warn(cls, text):
        print("  WARN  " + text)
        cls.warns += 1

    @staticmethod
    def info(text):
        print("        " + text)

    @classmethod
    def summary(cls):
        print()
        if cls.fails:
            print("Result: %d problem(s) found (FAIL lines above), %d warning(s)." % (cls.fails, cls.warns))
        elif cls.warns:
            print("Result: no problems, %d warning(s) (WARN lines above)." % cls.warns)
        else:
            print("Result: no problems found.")
        return 1 if cls.fails else 0


R = Report


def die(msg):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(1)


def run(cmd, timeout=60):
    """Runs a command; returns (exit code, stdout + stderr). 127 if the program is missing."""
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=timeout)
        return p.returncode, p.stdout
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""


def have(prog):
    return shutil.which(prog) is not None


def tcp_ok(host, port, timeout=6):
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return True
    except OSError:
        return False


def resolve4(name):
    try:
        return socket.getaddrinfo(name, PORT, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
    except OSError:
        return ""


def require_tls13():
    if not getattr(ssl, "HAS_TLSv1_3", False):
        die("this Python has no TLS 1.3 support (%s). Install a newer Python: "
            "Mac: brew install python, Windows: winget install Python.Python.3.12" % ssl.OPENSSL_VERSION)


# ================================================================ camouflage sites

def check_site(site, connect_ip=None):
    """Tests SITE as a camouflage site: TLS 1.3, HTTP/2, valid certificate.
    Connects to connect_ip if given (to test what answers at that address), else to SITE's IP.
    Returns (ip, tcp_ms or None, problem or "")."""
    ip = connect_ip or resolve4(site)
    if not ip:
        return "-", None, "name not found"
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.set_alpn_protocols(["h2", "http/1.1"])
    best, alpn = None, ""
    for _ in range(2):  # twice, keep the faster TCP time
        try:
            t0 = time.perf_counter()
            raw = socket.create_connection((ip, PORT), timeout=CHECK_TIMEOUT)
            ms = (time.perf_counter() - t0) * 1000
            best = ms if best is None else min(best, ms)
            with ctx.wrap_socket(raw, server_hostname=site) as tls:
                alpn = tls.selected_alpn_protocol() or ""
        except ssl.SSLCertVerificationError:
            return ip, best, "certificate is not valid for this name"
        except ssl.SSLError as e:
            return ip, best, "no TLS 1.3" if "VERSION" in str(e).upper() else "TLS error"
        except OSError:
            return ip, best, "unreachable from here"
    if alpn != "h2":
        return ip, best, "no HTTP/2"
    return ip, best, ""


def my_public_ip():
    """This machine's public IPv4: the source address of the default route, or ipify behind NAT."""
    ip = ""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("1.1.1.1", 53))
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        pass
    if not ip or ipaddress.IPv4Address(ip).is_private or \
            ipaddress.IPv4Address(ip) in ipaddress.IPv4Network("100.64.0.0/10"):
        try:
            ip = urllib.request.urlopen("https://api.ipify.org", timeout=10).read().decode().strip()
        except Exception:
            pass
    return ip


def cmd_check(args):
    if not args:
        die("usage: python3 diagnose.py check SITE [SITE...]")
    require_tls13()
    me = my_public_ip()
    my_net = me.rsplit(".", 1)[0] if me else ""
    print("This machine: %s\n" % (me or "unknown"))
    print("%-34s %-16s %-8s %s" % ("SITE", "IP", "TCP_MS", "VERDICT"))
    good = 0
    for site in args:
        site = re.sub(r"^https?://", "", site).split("/")[0].lower()
        ip, ms, problem = check_site(site)
        if problem:
            verdict = "FAIL: " + problem
        elif my_net and ip.rsplit(".", 1)[0] == my_net:
            verdict, good = "GOOD (same network)", good + 1
        else:
            verdict, good = "OK", good + 1
        print("%-34s %-16s %-8s %s" % (site, ip, "%.1f" % ms if ms is not None else "-", verdict))
    print("\nChoose the GOOD site with the lowest TCP_MS, and keep a second one as a backup.")
    return 0 if good else 1


# ---------------------------------------------------------------- scan

def _tlv(b, i):
    """One DER element at offset i: (tag, value_start, value_end)."""
    tag, n = b[i], b[i + 1]
    i += 2
    if n & 0x80:
        k = n & 0x7F
        n = int.from_bytes(b[i:i + k], "big")
        i += k
    return tag, i, i + n


def _children(b, start, end):
    i = start
    while i < end:
        tag, vs, ve = _tlv(b, i)
        yield tag, vs, ve
        i = ve


def cert_names(der):
    """(subject CN, [DNS names], issuer CN) from a DER certificate, without extra libraries."""
    try:
        _, s, _ = _tlv(der, 0)                     # Certificate
        _, ts, te = _tlv(der, s)                   # TBSCertificate
        parts = list(_children(der, ts, te))
        if parts[0][0] == 0xA0:                    # optional [0] version
            parts = parts[1:]
        # serial, signature algorithm, issuer, validity, subject, public key, [extensions]

        def cn(part):
            for _, ss, se in _children(der, part[1], part[2]):          # SET
                for _, a_s, a_e in _children(der, ss, se):              # SEQUENCE
                    kids = list(_children(der, a_s, a_e))
                    if der[kids[0][1]:kids[0][2]] == b"\x55\x04\x03":   # 2.5.4.3 commonName
                        return der[kids[1][1]:kids[1][2]].decode("utf-8", "replace")
            return ""

        sans = []
        for tag, vs, _ in parts[5:]:
            if tag != 0xA3:                        # [3] extensions
                continue
            _, xs, xe = _tlv(der, vs)
            for _, es, ee in _children(der, xs, xe):
                kids = list(_children(der, es, ee))
                if der[kids[0][1]:kids[0][2]] == b"\x55\x1d\x11":       # 2.5.29.17 subjectAltName
                    _, gs, ge = _tlv(der, kids[-1][1])
                    for t, ns, ne in _children(der, gs, ge):
                        if t == 0x82:              # dNSName
                            sans.append(der[ns:ne].decode("ascii", "replace"))
        return cn(parts[4]), sans, cn(parts[2])
    except Exception:
        return "", [], ""


def pick_domain(cn, sans):
    """The name to use as SNI: the certificate's CN, or its first non-wildcard name."""
    for name in [cn] + sans:
        if name and not name.startswith("*") and "." in name:
            return name.lower()
    return (cn or (sans[0] if sans else "")).lower()


def probe(ip):
    """TLS handshake without SNI, like a scanner. Returns a result dict or None."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.set_alpn_protocols(["h2", "http/1.1"])
    try:
        with socket.create_connection((ip, PORT), timeout=SCAN_TIMEOUT) as raw:
            with ctx.wrap_socket(raw) as tls:
                der = tls.getpeercert(binary_form=True) or b""
                version, alpn = tls.version() or "", tls.selected_alpn_protocol() or ""
    except (OSError, ssl.SSLError, ValueError):
        return None
    cn, sans, issuer = cert_names(der)
    return {"ip": ip, "tls": version, "alpn": alpn, "domain": pick_domain(cn, sans),
            "names": " ".join(sans[:10]), "issuer": issuer}


def cmd_scan(args):
    if not args or len(args) > 2:
        die("usage: python3 diagnose.py scan SERVER_IP [NAME]")
    try:
        server = ipaddress.IPv4Address(args[0])
    except ValueError:
        die("not an IPv4 address: " + args[0])
    name = args[1] if len(args) > 1 else str(server)
    require_tls13()
    net = ipaddress.IPv4Network(str(server) + "/24", strict=False)
    targets = [str(ip) for ip in net if ip != server]
    print("Scanning %s (%d addresses, about a minute)..." % (net, len(targets)), file=sys.stderr)

    results, done = [], 0
    with concurrent.futures.ThreadPoolExecutor(SCAN_THREADS) as pool:
        for r in pool.map(probe, targets):
            done += 1
            if done % 32 == 0 or done == len(targets):
                print("  %d/%d" % (done, len(targets)), end="\r", file=sys.stderr, flush=True)
            if r:
                results.append(r)
    print(file=sys.stderr)

    out = "scan-%s.csv" % re.sub(r"[^A-Za-z0-9_.-]", "_", name)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["ip", "tls", "alpn", "domain", "names", "issuer"])
        w.writeheader()
        w.writerows(results)

    seen, cands = set(), []
    for r in sorted(results, key=lambda r: ipaddress.IPv4Address(r["ip"])):
        d = r["domain"]
        if r["tls"] == "TLSv1.3" and r["alpn"] == "h2" and d and d not in seen and not SKIP.search(d):
            seen.add(d)
            cands.append(r)

    print("Answered with TLS: %d of %d addresses. All results: %s\n" % (len(results), len(targets), out))
    if not cands:
        print("No candidates (TLS 1.3 + HTTP/2, not a panel or a big brand) in this network.")
        print("Look through %s yourself, or accept an \"OK\" site from another network in 'check'." % out)
        return 1
    print("Candidates (TLS 1.3 + HTTP/2):")
    print("  %-16s %-40s %s" % ("IP", "SITE", "CERTIFICATE ISSUER"))
    for r in cands:
        print("  %-16s %-40s %s" % (r["ip"], r["domain"], r["issuer"][:30]))
    print("\nNext: copy 3-4 of these sites and test them ON THE SERVER:")
    print("  python3 diagnose.py check " + " ".join(r["domain"] for r in cands[:4]))
    return 0


# ================================================================ server config

class Config:
    """What the diagnostics need to know from config.json."""

    def __init__(self, path):
        if not os.path.exists(path):
            die(path + " not found - is this one of the VPN servers?")
        if not os.access(path, os.R_OK):
            die("can't read %s - run as root" % path)
        self.error = ""
        try:
            with open(path) as f:
                c = json.load(f)
        except ValueError as e:
            self.error, c = str(e), {}
        self.raw = c
        ibs = {i.get("tag"): i for i in c.get("inbounds", [])}
        self.role = "ru" if "phones" in ibs else "exit" if "from-ru" in ibs else "unknown"
        # how phones reach the RU server: AmneziaWG (TPROXY into Xray) or VLESS (Plan B)
        proto = ibs.get("phones", {}).get("protocol", "")
        self.entry = "awg" if proto == "dokodemo-door" else "vless" if proto == "vless" else ""
        ib = ibs.get("phones") or ibs.get("from-ru") or {}
        rs = ib.get("streamSettings", {}).get("realitySettings", {})
        self.sni = (rs.get("serverNames") or [""])[0]
        self.users = [cl.get("email", "?") for cl in ib.get("settings", {}).get("clients", [])]
        outs = c.get("outbounds", [])
        self.outbounds = [o.get("tag", "?") for o in outs]
        ex = next((o for o in outs if o.get("protocol") == "vless"), None) or {}
        vnext = (ex.get("settings", {}).get("vnext") or [{}])[0]
        ss = ex.get("streamSettings", {})
        self.exit_tag = ex.get("tag", "")
        self.exit_addr = str(vnext.get("address", ""))
        self.exit_port = int(vnext.get("port", 443) or 443)
        self.exit_sni = ss.get("realitySettings", {}).get("serverName", "")
        self.exit_net = ss.get("network", "tcp")
        # Xray's access log: missing or "" = every connection goes to the system journal,
        # "none" = off, anything else = a file
        log = c.get("log", {})
        self.access_set = "access" in log
        self.access = log.get("access", "")


def require_root():
    if hasattr(os, "geteuid") and os.geteuid() != 0 and not os.environ.get("NO_ROOT_CHECK"):
        die("run as root")


# ================================================================ status

def awg_status():
    """AmneziaWG on the RU server: container, TPROXY into Xray, keys with recent handshakes.
    Returns the AmneziaWG UDP port (or None)."""
    R.hdr("AmneziaWG")
    names = run(["docker", "ps", "--format", "{{.Names}}"])[1].split()
    container = next((n for n in names if n.startswith("amnezia-awg")), None)
    if not container:
        R.bad("No AmneziaWG container (amnezia-awg*) is running: docker ps -a; "
              "if it's gone, install AmneziaWG again in the AmneziaVPN app, then run configure-ru-awg.py")
        return None
    R.ok("Container %s is running" % container)
    ports = sorted({l.rsplit(":", 1)[-1].strip() for l in run(["docker", "port", container])[1].splitlines()
                    if "/udp" in l})
    port = ports[0] if ports else None
    R.info("UDP port: %s" % (port or "? (no published UDP port)"))

    if run(["systemctl", "is-active", "--quiet", "awg-tproxy"])[0] == 0:
        R.ok("awg-tproxy is running (AmneziaWG traffic goes into Xray)")
    else:
        R.bad("awg-tproxy is not running: phones go out directly from Russia. systemctl restart awg-tproxy")
    try:
        bridge = open("/proc/sys/net/bridge/bridge-nf-call-iptables").read().strip()
    except OSError:
        bridge = "0"
    if bridge == "0":
        R.ok("net.bridge.bridge-nf-call-iptables = 0")
    else:
        R.bad("net.bridge.bridge-nf-call-iptables = %s (Docker set it back): systemctl restart awg-tproxy" % bridge)
    jumps = run(["iptables", "-t", "mangle", "-S", "PREROUTING"])[1].count("AWG_XRAY")
    if jumps:
        R.ok("TPROXY rules in place (%d container network(s))" % jumps)
    else:
        R.bad("No TPROXY rules: systemctl restart awg-tproxy")
    if "mark 0x1" in run(["iptables", "-S", "ufw-before-input"])[1]:
        R.ok("ufw lets TPROXY-marked packets through")
    else:
        R.bad("ufw drops TPROXY-marked packets: run configure-ru-awg.py again")
    if "fwmark 0x1 lookup" not in run(["ip", "rule"])[1]:
        R.bad("The routing rule for TPROXY is missing: systemctl restart awg-tproxy")

    show = run(["docker", "exec", container, "awg", "show"])[1]
    peers = show.count("peer:")
    handshakes = re.findall(r"latest handshake: (.+)", show)
    recent = [h for h in handshakes if not re.search(r"hour|day|week", h)]
    R.info("Keys: %d, connected in the last hour: %d" % (peers, len(recent)))
    return port


def cmd_status(cfg):
    R.hdr("Xray")
    if have("systemctl"):
        if run(["systemctl", "is-active", "--quiet", "xray"])[0] == 0:
            R.ok("Xray is running")
        else:
            R.bad("Xray is not running: systemctl status xray --no-pager")
        if run(["systemctl", "is-enabled", "--quiet", "xray"])[0] != 0:
            R.warn("Xray won't start after a reboot: systemctl enable xray")
    if not have(XRAY):
        R.bad("xray is not installed: run setup-server.sh")
        return
    version = run([XRAY, "version"])[1].splitlines()
    R.info("Version: " + (version[0] if version else "?"))
    if cfg.error:
        R.bad("config.json is not valid JSON: " + cfg.error)
        return
    if run([XRAY, "run", "-test", "-config", CFG])[0] == 0:
        R.ok("The config passes the test")
    else:
        R.bad("The config fails the test, see: %s run -test -config %s" % (XRAY, CFG))
    configure_cmd = {"awg": "configure-ru-awg.py", "vless": "configure-ru.sh"}.get(cfg.entry, "configure-exit.sh")
    if have("ss"):
        if cfg.entry == "awg":
            lines = [l for l in run(["ss", "-lntup"])[1].splitlines() if "127.0.0.1:12345" in l]
            if any(l.startswith("tcp") for l in lines) and any(l.startswith("udp") for l in lines):
                R.ok("Xray listens on 127.0.0.1:12345 (TCP and UDP) for the AmneziaWG traffic")
            else:
                R.bad("Xray doesn't listen on 127.0.0.1:12345 (TCP and UDP): run configure-ru-awg.py again")
        elif "xray" in run(["ss", "-tlnp", "sport = :443"])[1]:
            R.ok("Xray listens on port 443")
        else:
            R.bad("Xray doesn't listen on port 443: ss -tlnp 'sport = :443'")

    R.hdr("Config")
    if cfg.role == "ru":
        if cfg.entry == "awg":
            R.info('Role: RU server, phones connect with AmneziaWG (inbound "phones" = TPROXY)')
            R.info("Users: managed in the AmneziaVPN app (one AmneziaWG key per person)")
        else:
            R.info('Role: RU server, phones connect with VLESS + REALITY (Plan B, inbound "phones")')
            if cfg.users:
                R.info("Users: " + ", ".join(cfg.users))
            else:
                R.warn("No users yet: bash vpn-users.sh add NAME")
        if cfg.exit_tag:
            R.info('Exit server: %s:%d (outbound "%s", transport %s, camouflage site %s)'
                   % (cfg.exit_addr, cfg.exit_port, cfg.exit_tag, cfg.exit_net, cfg.exit_sni))
        else:
            R.bad("No VLESS outbound to the exit server in the config: run %s" % configure_cmd)
    elif cfg.role == "exit":
        R.info('Role: exit server (inbound "from-ru")')
    else:
        R.warn('Unknown role: no inbound tagged "phones" (RU server) or "from-ru" (exit server)')
    R.info("Outbounds: " + ", ".join(cfg.outbounds))
    if cfg.access == "none":
        R.ok("The access log is off: which sites people visit is not recorded")
    elif not cfg.access:
        R.warn("Xray writes every connection (which sites people visit) to the system journal. "
               "Run %s again: it turns this off" % configure_cmd)
    else:
        R.warn("The access log is on (%s). It records which sites people visit: turn it off when done" % cfg.access)

    awg_port = awg_status() if cfg.entry == "awg" else None

    if have("ufw"):
        R.hdr("Firewall")
        st = run(["ufw", "status"])[1]
        if "Status: active" not in st:
            R.warn("ufw is off: everything is open")
        elif cfg.entry == "awg":
            R.ok("ufw is on")
            if awg_port and re.search(r"^%s/udp\s+ALLOW" % awg_port, st, re.M):
                R.ok("The AmneziaWG port %s/udp is allowed" % awg_port)
            elif awg_port:
                R.warn("The AmneziaWG port %s/udp is not in ufw: run configure-ru-awg.py again" % awg_port)
        else:
            R.ok("ufw is on")
            rules = [l for l in st.splitlines()
                     if re.match(r"^443(/tcp)?\s", l) and "ALLOW" in l and "(v6)" not in l]
            sources = " ".join(l.split()[-1] for l in rules)
            if not rules:
                R.bad("Port 443 is not allowed: phones / the RU server can't connect")
            elif cfg.role == "ru" and "Anywhere" not in sources:
                R.bad("Port 443 is only allowed from %s: phones can't connect (ufw allow 443/tcp)" % sources)
            else:
                R.ok("Port 443 is allowed from: " + sources)
            if cfg.role == "exit":
                R.info("This must be the RU server's IP. After replacing the RU server, update the rule.")

    R.hdr("Camouflage sites")
    sites = [(cfg.sni, "this server's")] if cfg.sni else []
    if cfg.role == "ru" and cfg.exit_sni:
        sites.append((cfg.exit_sni, "the exit server's, checked from here"))
    for site, what in sites:
        _, _, problem = check_site(site)
        if problem:
            R.bad("%s (%s): %s - choose another one (python3 diagnose.py check SITE)" % (site, what, problem))
        else:
            R.ok("%s (%s) answers with TLS 1.3 + HTTP/2 and a valid certificate" % (site, what))

    if cfg.role == "ru" and cfg.exit_addr:
        R.hdr("Link to the exit server")
        if not tcp_ok(cfg.exit_addr, cfg.exit_port):
            R.bad("Can't connect to %s:%d: the exit server is down, its firewall doesn't allow this server, "
                  "or its IP is blocked in Russia" % (cfg.exit_addr, cfg.exit_port))
        else:
            R.ok("TCP connection to %s:%d works" % (cfg.exit_addr, cfg.exit_port))
            if cfg.exit_sni:
                # Without the REALITY key, the exit server forwards us to its camouflage site:
                # a valid certificate for that site proves its Xray and REALITY are up.
                ip = cfg.exit_addr if re.match(r"^[0-9.]+$", cfg.exit_addr) else resolve4(cfg.exit_addr)
                _, _, problem = check_site(cfg.exit_sni, connect_ip=ip)
                if problem:
                    R.bad("TCP works, but the exit server doesn't answer as %s (%s): its Xray is down "
                          "or its camouflage site is broken" % (cfg.exit_sni, problem))
                else:
                    R.ok("The exit server answers as %s: its Xray and REALITY work" % cfg.exit_sni)

    if have("journalctl"):
        R.hdr("Xray messages in the last hour")
        out = run(["journalctl", "-u", "xray", "--since", "-1h", "--no-pager", "-o", "cat"])[1]
        lines = [l for l in out.splitlines() if re.search(r"error|fail|reject|warn", l, re.I) and "GFW" not in l]
        if not lines:
            R.ok("No warnings or errors")
        else:
            R.warn("%d warning/error lines. The last 5:" % len(lines))
            for l in lines[-5:]:
                R.info(l[:200])

    R.hdr("System")
    try:
        cc = open("/proc/sys/net/ipv4/tcp_congestion_control").read().strip()
    except OSError:
        cc = ""
    if cc == "bbr":
        R.ok("BBR is on")
    else:
        R.warn("TCP congestion control is %s, not bbr: run setup-server.sh again" % (cc or "unknown"))
    if have("timedatectl"):
        if run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"])[1].strip() == "yes":
            R.ok("The clock is synchronized")
        else:
            R.warn("The clock is not synchronized: systemctl restart chrony")
    du = shutil.disk_usage("/")
    used = round(du.used * 100 / du.total)
    if used >= 90:
        R.bad("The disk is %d%% full" % used)
    mem = ""
    try:
        m = re.search(r"MemAvailable:\s+(\d+)", open("/proc/meminfo").read())
        mem = "%d MB" % (int(m.group(1)) // 1024) if m else ""
    except OSError:
        pass
    load = " ".join("%.2f" % x for x in os.getloadavg()) if hasattr(os, "getloadavg") else "?"
    R.info("Load: %s   Memory available: %s   Disk used: %d%%" % (load, mem or "?", used))


# ================================================================ test Xray

class TestXray:
    """A second Xray on 127.0.0.1 with the live outbounds, routing and DNS.
    Its SOCKS inbound has the tag "phones", so it is routed exactly like the phones."""

    def __init__(self, cfg):
        if cfg.role != "ru":
            die("this command works only on the RU server")
        if not cfg.exit_tag:
            die("no outbound to the exit server in the config")
        self.cfg = cfg
        self.port = next((p for p in range(TEST_PORT, TEST_PORT + 21) if not tcp_ok("127.0.0.1", p, 1)), None)
        if self.port is None:
            die("no free local port between %d and %d" % (TEST_PORT, TEST_PORT + 20))
        self.dir = tempfile.mkdtemp(prefix="xray-diagnose.")
        self.log = os.path.join(self.dir, "access.log")
        self.proc = None
        c = cfg.raw
        phones = next((i for i in c.get("inbounds", []) if i.get("tag") == "phones"), {})
        routing = dict(c.get("routing", {}))
        # the API has no inbound in the copy: drop its rules and outbound
        routing["rules"] = [r for r in routing.get("rules", [])
                            if r.get("outboundTag") != "api" and "api" not in (r.get("inboundTag") or [])]
        test = {
            "log": {"loglevel": "warning", "access": self.log},
            "inbounds": [{"tag": "phones", "listen": "127.0.0.1", "port": self.port, "protocol": "socks",
                          "settings": {"udp": True},
                          "sniffing": phones.get("sniffing") or
                          {"enabled": True, "destOverride": ["http", "tls", "quic"], "routeOnly": True}}],
            "outbounds": [o for o in c.get("outbounds", []) if o.get("tag") != "api"],
            "routing": routing,
        }
        if "dns" in c:
            test["dns"] = c["dns"]
        self.config = os.path.join(self.dir, "config.json")
        with open(self.config, "w") as f:
            json.dump(test, f, indent=2)

    def __enter__(self):
        rc, out = run([XRAY, "run", "-test", "-config", self.config])
        if rc != 0:
            self.__exit__()
            print(out, file=sys.stderr)
            die("could not build the test copy of the config")
        self.out = open(os.path.join(self.dir, "xray.out"), "w")
        self.proc = subprocess.Popen([XRAY, "run", "-config", self.config], stdout=self.out, stderr=subprocess.STDOUT)
        for _ in range(40):
            if tcp_ok("127.0.0.1", self.port, 1):
                return self
            time.sleep(0.25)
        self.__exit__()
        die("the test Xray didn't start")

    def __exit__(self, *exc):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if getattr(self, "out", None):
            self.out.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def curl(self, url, by_ip=None, timeout=15, fmt=None):
        """curl through the test Xray. by_ip: connect to this address (resolved here) instead of
        letting the server look the name up. Returns curl's -w output ("" on failure)."""
        host = re.sub(r"^https?://", "", url).split("/")[0]
        cmd = ["curl", "-so", os.devnull, "--max-time", str(timeout)]
        if by_ip:
            cmd += ["--socks5", "127.0.0.1:%d" % self.port, "--resolve", "%s:443:%s" % (host, by_ip)]
        else:
            cmd += ["--socks5-hostname", "127.0.0.1:%d" % self.port]
        if fmt:
            cmd += ["-w", fmt]
        return run(cmd + [url], timeout + 5)[1].strip()

    def body(self, url, timeout=15):
        return run(["curl", "-s", "--max-time", str(timeout), "--socks5-hostname",
                    "127.0.0.1:%d" % self.port, url], timeout + 5)[1]

    def route_of(self, target):
        """Which outbound the test Xray chose for "host" or "ip", from its access log."""
        time.sleep(0.3)
        try:
            text = open(self.log, errors="replace").read()
        except OSError:
            return "?"
        hits = re.findall(r"tcp:%s:\d+\s+\[[^\]]*?\s(?:->|>>)\s([^\]\s]+)" % re.escape(target), text)
        return hits[-1] if hits else "?"

    def describe(self, route):
        return {self.cfg.exit_tag: "via exit", "direct": "direct", "block": "blocked"}.get(route, route)


# ================================================================ chain / route / speed

CHAIN_SITES = [
    ("https://www.google.com/generate_204", "exit"),
    ("https://www.youtube.com/", "exit"),
    ("https://redirector.googlevideo.com/report_mapping?di=no", "exit"),
    ("https://ya.ru/", "direct"),
    ("https://www.gosuslugi.ru/", "direct"),
]


def cmd_chain(cfg, tx):
    R.hdr("Whole chain: this server -> exit server -> internet")
    R.info("(a temporary Xray with the live routing on 127.0.0.1:%d; the running Xray is not touched)" % tx.port)
    ip = tx.body("https://api.ipify.org").strip()
    if not re.match(r"^[0-9.]+$", ip):
        R.bad("No answer through the chain: the link to the exit server doesn't work. Run: python3 diagnose.py status")
        return
    if ip == cfg.exit_addr:
        R.ok("Sites see the exit server's IP: " + ip)
    else:
        R.warn("Sites see %s, not the exit server's address %s (fine if the exit server uses another outgoing IP)"
               % (ip, cfg.exit_addr))

    print("\n  %-6s %-40s %-6s %-7s %s" % ("", "SITE", "HTTP", "TIME", "ROUTE"))
    for url, want in CHAIN_SITES:
        host = re.sub(r"^https://", "", url).split("/")[0]
        res = tx.curl(url, fmt="%{http_code} %{time_total}").split()
        code, secs = (res + ["000", "0"])[:2]
        route = tx.route_of(host)
        right = (route == cfg.exit_tag) if want == "exit" else (route == "direct")
        if code == "000":
            mark = "FAIL"
            R.fails += 1
        elif not right:
            mark = "WARN"
            R.warns += 1
        else:
            mark = "OK"
        print("  %-6s %-40s %-6s %-7s %s" % (mark, host, code, "%.1fs" % float(secs or 0),
                                              "%s (expected: %s)" % (tx.describe(route), want)))
    cache = tx.body("https://redirector.googlevideo.com/report_mapping?di=no").strip().splitlines()
    print()
    if cache:
        R.info("YouTube video cache for this chain: " + cache[0][:120])
    R.info("FAIL = no answer. WARN = answered, but went the wrong way (see: python3 diagnose.py route SITE).")


def cmd_route(cfg, tx, sites):
    R.hdr("Which way each site goes (live routing, from this server)")
    print("  %-34s %-10s %-10s %s" % ("SITE", "BY NAME", "BY IP", "IP (this server's DNS)"))
    for d in sites:
        d = re.sub(r"^\w+://", "", d).split("/")[0]
        tx.curl("https://" + d, timeout=8)
        by_name = tx.describe(tx.route_of(d))
        ip = resolve4(d)
        by_ip = "-"
        if ip:
            tx.curl("https://" + d, by_ip=ip, timeout=8)
            by_ip = tx.describe(tx.route_of(ip))
        print("  %-34s %-10s %-10s %s" % (d, by_name, by_ip, ip or "-"))
    print()
    R.info("BY NAME: the server looks the site up itself. BY IP: the connection goes to the address this")
    R.info("server's DNS returns, the way a phone connects to an address. If BY IP says \"direct\" for a")
    R.info("foreign site, its address is Russian (e.g. a Google cache inside a Russian network), so it goes")
    R.info("out from Russia without the exit server.")


SPEED_URL = "https://speed.cloudflare.com/__down?bytes=25000000"


def mbits(curl_out):
    try:
        return float(curl_out) * 8 / 1e6
    except ValueError:
        return 0.0


def cmd_speed(cfg, tx):
    R.hdr("Download speed (25 MB from Cloudflare, up to 40 s each)")
    direct = mbits(run(["curl", "-so", os.devnull, "--max-time", "40", "-w", "%{speed_download}", SPEED_URL], 45)[1])
    R.info("Direct from this server: %.1f Mbit/s" % direct)
    if tx is None:
        return
    chain = mbits(tx.curl(SPEED_URL, timeout=40, fmt="%{speed_download}"))
    R.info("Through the chain:       %.1f Mbit/s" % chain)
    if chain < 10:
        R.warn("The chain is slower than 10 Mbit/s: video will stutter. Run 'python3 diagnose.py speed' on the exit server.")
        R.info("Fast there = the RU -> exit link is the bottleneck (try configure-exit.sh --xhttp, or another exit provider).")
        R.info("Slow there too = the exit provider is slow.")
    else:
        R.ok("The chain is fast enough for video")


# ================================================================ watch

def set_access_log(value):
    """Sets the live log.access (a file path to turn it on, "none" to turn it off): write a copy,
    test it, back up the live config, replace it, restart Xray. Puts the old one back if Xray fails."""
    st = os.stat(CFG)
    with open(CFG) as f:
        c = json.load(f)
    c.setdefault("log", {})["access"] = value
    shutil.copy2(CFG, NEW)                      # same mode as the live config
    with open(NEW, "w") as f:
        json.dump(c, f, indent=2)
    os.chown(NEW, st.st_uid, st.st_gid)
    if run([XRAY, "run", "-test", "-config", NEW])[0] != 0:
        os.remove(NEW)
        return False
    bak = "%s.bak.%s" % (CFG, time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(CFG, bak)
    os.chown(bak, st.st_uid, st.st_gid)
    os.replace(NEW, CFG)
    if os.environ.get("NO_RESTART"):
        return True
    run(["systemctl", "restart", "xray"])
    if run(["systemctl", "is-active", "--quiet", "xray"])[0] != 0:
        shutil.copy2(bak, CFG)
        run(["systemctl", "restart", "xray"])
        return False
    return True


def cmd_watch(cfg, args, assume_yes):
    if not args or not args[0].isdigit() or not 1 <= int(args[0]) <= 240 or len(args) > 2:
        die("usage: python3 diagnose.py watch MINUTES [PATTERN] [--yes]   (MINUTES: 1-240)")
    minutes, pattern = int(args[0]), (args[1] if len(args) > 1 else DEFAULT_PATTERN)
    try:
        regex = re.compile(pattern, re.I)
    except re.error:
        die("PATTERN is not a valid regular expression: " + pattern)
    if cfg.role != "ru":
        die("watch works only on the RU server")
    if cfg.access not in ("", "none"):
        die("the access log is already on (%s): turn it off first" % cfg.access)

    print("This records which sites ALL users visit for %d min, prints a summary and deletes the record." % minutes)
    print("Xray restarts twice (now and at the end): everyone's connection drops for a few seconds.")
    if not assume_yes:
        if not sys.stdin.isatty():
            die("not running in a terminal: add --yes to confirm")
        if not input("Continue? [y/N] ").strip().lower().startswith("y"):
            die("cancelled")

    os.makedirs(os.path.dirname(WATCH_LOG), exist_ok=True)
    open(WATCH_LOG, "w").close()
    os.chmod(WATCH_LOG, 0o640)
    user = run(["systemctl", "show", "-p", "User", "--value", "xray"])[1].strip()
    if user:
        try:
            shutil.chown(WATCH_LOG, user)
        except (LookupError, OSError):
            pass

    if not set_access_log(WATCH_LOG):
        os.remove(WATCH_LOG)
        die("could not turn the access log on; the config was not changed")
    try:
        print("\nRecording. Ask someone to use what you're checking now (pattern: %s)." % pattern)
        print("Ctrl+C stops early; everything is still put back and summarized.")
        try:
            for left in range(minutes, 0, -1):
                print("\r  %3d min left " % left, end="", flush=True)
                time.sleep(60)
        except KeyboardInterrupt:
            print("\n  stopped early")
        print()
    finally:
        # always "none", even if the setting was missing before: missing means
        # "write every connection to the system journal"
        if set_access_log("none"):
            print("Access log turned off again (log.access = none), Xray restarted.")
        else:
            print('ERROR: could not turn the access log off. Set "access": "none" in "log" in %s and restart Xray.'
                  % CFG, file=sys.stderr)
    try:
        summarize_watch(open(WATCH_LOG, errors="replace").read().splitlines(), regex, pattern, minutes)
    finally:
        os.remove(WATCH_LOG)


def summarize_watch(lines, regex, pattern, minutes):
    route_re = re.compile(r"(?:->|>>)\s([^\]\s]+)\]")
    R.hdr("What the phones did (up to %d min)" % minutes)
    accepted = [l for l in lines if "accepted" in l]
    R.info("Connections in total: %d" % len(accepted))
    users = {}
    for l in accepted:
        m = re.search(r"email: (\S+)", l)
        if m:
            users[m.group(1)] = users.get(m.group(1), 0) + 1
    for u, n in sorted(users.items(), key=lambda x: -x[1]):
        R.info("  %6d  %s" % (n, u))

    hits = [l for l in accepted if regex.search(l)]
    print()
    R.info('Lines matching "%s": %d' % (pattern, len(hits)))
    routes = {}
    for l in hits:
        m = route_re.search(l)
        routes[m.group(1) if m else "?"] = routes.get(m.group(1) if m else "?", 0) + 1
    if hits:
        R.info("By route:")
        for r, n in sorted(routes.items(), key=lambda x: -x[1]):
            R.info("  %6d  %s" % (n, r))
    direct = [l for l in hits if (route_re.search(l) or [None, ""])[1] == "direct"]
    if direct:
        R.info("Examples of what went direct (without the users' addresses):")
        for ex in sorted({l.split("accepted ", 1)[-1] for l in direct})[:5]:
            R.info("  " + ex)
    print()
    if not accepted:
        R.bad("No connections at all: the phones are not connected to the VPN")
    elif not hits:
        R.warn("No matching traffic: nobody used it, or the phones send it outside the VPN (an Amnezia setting)")
    elif direct:
        R.bad("Part of it goes out directly from Russia, where it is throttled: a routing problem on the server. "
              "Check with: python3 diagnose.py route SITE")
    else:
        R.ok("All of it goes through the exit server: routing is right. If it's still slow: python3 diagnose.py speed")


# ================================================================ main

def main():
    argv = sys.argv[1:]
    assume_yes = any(a in ("-y", "--yes") for a in argv)
    argv = [a for a in argv if a not in ("-y", "--yes")]
    if any(a in ("-h", "--help", "help") for a in argv):
        print(__doc__.strip())
        return 1
    cmd, args = (argv[0], argv[1:]) if argv else ("status", [])

    # commands that don't need the server config
    if cmd == "scan":
        return cmd_scan(args)
    if cmd == "check":
        return cmd_check(args)
    if cmd not in ("status", "chain", "route", "speed", "all", "watch"):
        print(__doc__.strip())
        return 1

    require_root()
    if not have("curl"):
        die("curl is needed: apt install curl")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(130))
    cfg = Config(CFG)
    if cfg.error and cmd != "status":
        die("config.json is not valid JSON (%s). Run: python3 diagnose.py status" % cfg.error)

    if cmd == "status":
        cmd_status(cfg)
    elif cmd == "watch":
        cmd_watch(cfg, args, assume_yes)
    elif cmd == "route" and not args:
        die("usage: python3 diagnose.py route SITE [SITE...]   e.g. route youtube.com googlevideo.com")
    elif cmd == "speed" and cfg.role != "ru":
        cmd_speed(cfg, None)
    elif cmd == "all" and cfg.role != "ru":
        cmd_status(cfg)
        cmd_speed(cfg, None)
    else:
        with TestXray(cfg) as tx:
            if cmd == "chain":
                cmd_chain(cfg, tx)
            elif cmd == "route":
                cmd_route(cfg, tx, args)
            elif cmd == "speed":
                cmd_speed(cfg, tx)
            elif cmd == "all":
                cmd_status(cfg)
                cmd_chain(cfg, tx)
                cmd_speed(cfg, tx)
    return R.summary()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
