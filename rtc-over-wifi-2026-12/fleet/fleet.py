#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tiny SSH fleet controller for the three-OpenWrt RTC-over-MAC testbed.

Why this exists:
  * The laptop is wired to OW3 only, but all three br-lan interfaces are in
    one transparent L2 domain, so 192.168.240.11/.12/.13 are directly reachable.
  * OpenWrt dropbear often has no sftp-server, so files are uploaded with
    `ssh host "cat > /tmp/file"` instead of sftp/scp.
  * Initial provisioning happens at 192.168.1.1 one box at a time; after the
    role script changes br-lan, the tool waits for the final address.

Usage examples:
  python fleet.py init-key
  python fleet.py discover --host ow1 --at 192.168.1.1 --password 12345678
  python fleet.py apply ow1 --at 192.168.1.1 --password 12345678 --reboot
  python fleet.py status
  python fleet.py verify
  python fleet.py exec --all --cmd "uci show wireless"
  python fleet.py capture ow2 --seconds 30
"""

import argparse
import json
import os
import shlex
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    import paramiko
except Exception as exc:  # pragma: no cover
    print("paramiko is required: python -m pip install paramiko", file=sys.stderr)
    raise SystemExit(2) from exc

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_INV = os.path.join(HERE, "inventory.json")
EXAMPLE_INV = os.path.join(HERE, "inventory.example.json")
CONFIG_DIR = os.path.join(HERE, "configs")
CAPTURE_DIR = os.path.join(HERE, "captures")
DEFAULT_KEY = os.path.join(os.path.expanduser("~"), ".ssh", "id_ed25519_rtc_fleet")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def eprint(*args):
    print(*args, file=sys.stderr)


def load_inventory(path):
    if not os.path.exists(path):
        if os.path.exists(EXAMPLE_INV):
            eprint(f"[fleet] {path} not found; using {EXAMPLE_INV}")
            path = EXAMPLE_INV
        else:
            raise SystemExit(f"inventory not found: {path}")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def wait_port(ip, port=22, timeout=120.0, interval=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((ip, port), timeout=2.0):
                return True
        except OSError:
            time.sleep(interval)
    return False


class Fleet:
    def __init__(self, inv):
        self.inv = inv
        self.hosts = inv.get("hosts", {})
        self.key = os.path.expanduser(inv.get("ssh_key") or DEFAULT_KEY)
        self.password = inv.get("default_password") or os.environ.get("OW_PASSWORD") or ""
        self.timeout = float(inv.get("timeout", 20))

    def names(self, requested=None):
        if requested:
            return list(requested)
        # Default fleet operations target the OpenWrt nodes, not the Orin.
        ow = [n for n, h in self.hosts.items() if str(h.get("role", "")).startswith("ow")]
        return ow or list(self.hosts.keys())

    def host(self, name):
        if name not in self.hosts:
            raise SystemExit(f"unknown host '{name}' (have: {', '.join(self.hosts)})")
        return self.hosts[name]

    def connect(self, name, ip=None, password=None, port=None, use_via=True):
        h = self.host(name)
        target = ip or h.get("ip")
        if not target:
            raise SystemExit(f"host '{name}' has no ip")
        port = int(port or h.get("port", 22))
        user = h.get("user", "root")
        pw = password
        if pw is None:
            pw = h.get("password")
        if pw is None:
            pw = self.password
        key_path = h.get("key") or self.key
        key_path = os.path.expanduser(key_path) if key_path else ""

        sock = None
        via = h.get("via") if use_via else None
        if via:
            if via == name:
                raise SystemExit(f"host '{name}' cannot use itself as via")
            jump = self.connect(via)
            jt = jump.get_transport()
            sock = jt.open_channel("direct-tcpip", (target, port), ("127.0.0.1", 0))

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs = dict(
            hostname=target,
            port=port,
            username=user,
            timeout=self.timeout,
            banner_timeout=self.timeout,
            auth_timeout=self.timeout,
            allow_agent=False,
            look_for_keys=False,
        )
        if key_path and os.path.exists(key_path):
            kwargs["key_filename"] = key_path
        if pw is not None:
            kwargs["password"] = pw
        if sock is not None:
            kwargs["sock"] = sock
        try:
            client.connect(**kwargs)
        except Exception:
            client.close()
            raise
        return client

    @staticmethod
    def run(client, cmd, timeout=None, get_pty=False):
        timeout = timeout or 30
        stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout, get_pty=get_pty)
        out = stdout.read()
        err = stderr.read()
        rc = stdout.channel.recv_exit_status()
        return rc, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")

    @staticmethod
    def run_bytes(client, cmd, timeout=None):
        timeout = timeout or 60
        stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout)
        data = stdout.read()
        _ = stderr.read()
        rc = stdout.channel.recv_exit_status()
        return rc, data

    @staticmethod
    def put(client, local, remote):
        with open(local, "rb") as fh:
            data = fh.read()
        cmd = "cat > %s" % shlex.quote(remote)
        stdin, stdout, stderr = client.exec_command(cmd, timeout=60)
        stdin.write(data)
        stdin.flush()
        try:
            stdin.channel.shutdown_write()
        except Exception:
            pass
        rc = stdout.channel.recv_exit_status()
        err = stderr.read().decode("utf-8", "replace")
        if rc != 0:
            raise RuntimeError(f"upload {local} -> {remote} failed rc={rc}: {err}")
        return len(data)

    # ------------------------------------------------------------------ commands

    def cmd_status(self, args):
        script = r'''
host=$(uci -q get system.@system[0].hostname)
release=$(sed -n "s/^DISTRIB_DESCRIPTION='\(.*\)'/\1/p" /etc/openwrt_release 2>/dev/null | head -1)
kernel=$(uname -r)
uptime=$(cut -d. -f1 /proc/uptime 2>/dev/null)
lan=$(uci -q get network.lan.ipaddr)
brlan=$(ip -4 -o addr show br-lan 2>/dev/null | awk '{print $4}')
radios=$(uci show wireless 2>/dev/null | grep -c '=wifi-device')
ifaces=$(iw dev 2>/dev/null | awk '/Interface/{printf "%s ", $2}')
echo "host=$host"
echo "release=$release"
echo "kernel=$kernel"
echo "uptime=$uptime"
echo "lan=$lan"
echo "brlan=$brlan"
echo "radios=$radios"
echo "ifaces=$ifaces"
'''
        names = self.names(args.host or None)
        rows = []

        def one(name):
            c = self.connect(name)
            try:
                rc, out, err = self.run(c, script, timeout=25)
                if rc != 0:
                    raise RuntimeError(err.strip() or f"rc={rc}")
                data = {}
                for line in out.splitlines():
                    if "=" in line:
                        k, v = line.split("=", 1)
                        data[k.strip()] = v.strip()
                data["_name"] = name
                data["_ip"] = self.hosts[name].get("ip", "")
                return data
            finally:
                c.close()

        with ThreadPoolExecutor(max_workers=max(1, len(names))) as ex:
            futs = {ex.submit(one, n): n for n in names}
            for fut in as_completed(futs):
                name = futs[fut]
                try:
                    rows.append(fut.result())
                except Exception as exc:
                    rows.append({"_name": name, "_ip": self.hosts[name].get("ip", ""), "error": str(exc)})

        order = {n: i for i, n in enumerate(names)}
        rows.sort(key=lambda r: order.get(r["_name"], 99))
        print(f"{'host':8} {'ip':16} {'hostname':12} {'lan':16} {'radios':6} {'uptime':8} release")
        print("-" * 110)
        for r in rows:
            if "error" in r:
                print(f"{r['_name']:8} {r['_ip']:16} {'ERROR':12} {r['error']}")
                continue
            up = r.get("uptime", "")
            try:
                up = f"{int(up)//3600}h"
            except Exception:
                pass
            print(f"{r['_name']:8} {r['_ip']:16} {r.get('host',''):12} {r.get('brlan', r.get('lan','')):16} {r.get('radios',''):6} {up:8} {r.get('release','')}")
            if r.get("ifaces"):
                print(f"{'':8} {'':16} ifaces: {r['ifaces']}")
        return 0

    def cmd_exec(self, args):
        names = self.names(args.host or None) if not args.all else self.names()
        rc_all = 0
        for name in names:
            c = None
            try:
                c = self.connect(name)
                rc, out, err = self.run(c, args.cmd, timeout=args.timeout)
                print(f"===== {name} ({self.hosts[name].get('ip')}) rc={rc} =====")
                if out:
                    print(out.rstrip())
                if err:
                    print("[stderr] " + err.rstrip())
                rc_all = rc_all or (1 if rc != 0 else 0)
            except Exception as exc:
                print(f"===== {name} ERROR =====")
                print(exc)
                rc_all = 1
            finally:
                if c:
                    c.close()
        return rc_all

    def cmd_push(self, args):
        c = self.connect(args.host)
        try:
            n = self.put(c, args.local, args.remote)
            print(f"[{args.host}] uploaded {n} bytes -> {args.remote}")
        finally:
            c.close()
        return 0

    def cmd_apply(self, args):
        name = args.host
        h = self.host(name)
        role = h.get("role") or name
        cfg = args.config or os.path.join(CONFIG_DIR, f"{role}.sh")
        lib = os.path.join(CONFIG_DIR, "lib.sh")
        pub = self.key + ".pub"
        if not os.path.exists(cfg):
            raise SystemExit(f"config not found: {cfg}")
        if not os.path.exists(pub):
            raise SystemExit(f"public key not found: {pub}\nrun: python fleet.py init-key")

        at = args.at or h.get("ip")
        pw = args.password
        print(f"[{name}] connecting to {at} ...")
        c = self.connect(name, ip=at, password=pw, use_via=(at == h.get("ip")))
        try:
            self.put(c, lib, "/tmp/rtc_lib.sh")
            self.put(c, cfg, "/tmp/rtc_apply.sh")
            self.put(c, pub, "/tmp/rtc_fleet.pub")
            rc, out, err = self.run(c, "chmod +x /tmp/rtc_apply.sh; ls -l /tmp/rtc_apply.sh /tmp/rtc_lib.sh /tmp/rtc_fleet.pub", timeout=15)
            print(out.rstrip())
            if rc != 0:
                raise RuntimeError(err)
            # OpenWrt/BusyBox may not ship nohup; setsid is available on the
            # BPI-R4 image. Fall back to a detached subshell.
            cmd = (
                "if command -v setsid >/dev/null 2>&1; then "
                "setsid sh /tmp/rtc_apply.sh >/tmp/rtc_apply.log 2>&1 </dev/null & "
                "else ( sh /tmp/rtc_apply.sh >/tmp/rtc_apply.log 2>&1 </dev/null & ); fi; "
                "echo started"
            )
            rc, out, err = self.run(c, cmd, timeout=10)
            print(f"[{name}] {out.strip()}")
        finally:
            c.close()

        final_ip = h["ip"]
        print(f"[{name}] waiting for {final_ip}:22 (up to {args.wait}s) ...")
        time.sleep(args.settle)
        if not wait_port(final_ip, timeout=args.wait):
            # Try to fetch the log from the old address for diagnosis.
            try:
                c2 = self.connect(name, ip=at, password=pw)
                rc, out, err = self.run(c2, "tail -n 80 /tmp/rtc_apply.log 2>/dev/null", timeout=15)
                print(out.rstrip())
                c2.close()
            except Exception:
                pass
            raise SystemExit(f"[{name}] did not come up at {final_ip}:22")

        c = self.connect(name, ip=final_ip, password=pw)
        try:
            rc, out, err = self.run(c, "tail -n 100 /tmp/rtc_apply.log 2>/dev/null", timeout=15)
            if out.strip():
                print(f"----- {name} apply log -----")
                print(out.rstrip())
                print("----------------------------")
            if args.reboot:
                print(f"[{name}] rebooting ...")
                try:
                    self.run(c, "reboot", timeout=3)
                except Exception:
                    pass
                c.close()
                c = None
                time.sleep(5)
                if not wait_port(final_ip, timeout=args.wait):
                    raise SystemExit(f"[{name}] did not return after reboot at {final_ip}:22")
                print(f"[{name}] back online at {final_ip}")
        finally:
            if c:
                c.close()
        return 0

    def cmd_reboot(self, args):
        names = self.names(args.host or None) if not args.all else self.names()
        rc_all = 0
        for name in names:
            ip = self.hosts[name].get("ip")
            try:
                c = self.connect(name)
                try:
                    self.run(c, "sync; reboot", timeout=3)
                except Exception:
                    pass
                c.close()
                print(f"[{name}] reboot sent; waiting for {ip}:22 ...")
                time.sleep(4)
                if wait_port(ip, timeout=args.wait):
                    print(f"[{name}] back online")
                else:
                    print(f"[{name}] NOT back within {args.wait}s")
                    rc_all = 1
            except Exception as exc:
                print(f"[{name}] ERROR: {exc}")
                rc_all = 1
        return rc_all

    def cmd_verify(self, args):
        names = self.names(args.host or None)
        rc_all = 0
        for name in names:
            c = None
            try:
                c = self.connect(name)
                script = r'''
echo "### host=$(uci -q get system.@system[0].hostname) ip=$(uci -q get network.lan.ipaddr)"
echo "--- ip -4 addr br-lan ---"
ip -4 addr show br-lan 2>&1
echo "--- iw dev ---"
iw dev 2>&1
echo "--- bridge link ---"
bridge link show 2>&1
echo "--- bridge fdb (head 40) ---"
bridge fdb show 2>/dev/null | grep -v '00:00:00:00:00:00' | head -40
echo "--- wireless uci ---"
uci show wireless 2>/dev/null | grep -E 'wifi-iface|ssid=|mode=|wds=|network=|channel=|htmode='
echo "--- sta links ---"
for i in $(iw dev 2>/dev/null | awk '/Interface/{print $2}'); do
    echo "[$i]"
    iw dev "$i" link 2>&1
done
case "$(uci -q get system.@system[0].hostname)" in
  rtc-ow3)
    for t in 192.168.240.11 192.168.240.20 192.168.240.10; do
        echo "--- ping $t from ow3 ---"
        ping -c 2 -W 2 "$t" 2>&1
    done
    ;;
  rtc-ow1)
    for t in 192.168.240.20 192.168.240.10; do
        echo "--- ping $t from ow1 ---"
        ping -c 2 -W 2 "$t" 2>&1
    done
    ;;
esac
'''
                rc, out, err = self.run(c, script, timeout=60)
                print(f"===================== {name} =====================")
                print(out.rstrip())
                if err.strip():
                    print("[stderr] " + err.rstrip())
                if rc != 0:
                    rc_all = 1
            except Exception as exc:
                print(f"===================== {name} ERROR =====================")
                print(exc)
                rc_all = 1
            finally:
                if c:
                    c.close()
        return rc_all

    def cmd_capture(self, args):
        name = args.host
        h = self.host(name)
        iface = args.iface or "br-lan"
        filt = args.filter or "ether proto 0x88b5 or ether proto 0x88b6 or ether proto 0x88b8"
        seconds = int(args.seconds)
        remote = "/tmp/rtc_capture.pcap"
        c = self.connect(name)
        try:
            rc, out, err = self.run(c, "command -v tcpdump || true", timeout=10)
            if not out.strip():
                print(f"[{name}] tcpdump not installed. Install it first: opkg update && opkg install tcpdump")
                return 1
            script = f'''
rm -f {remote} /tmp/rtc_tcpdump.log /tmp/rtc_tcpdump.pid
tcpdump -i {shlex.quote(iface)} -e -n -U -w {remote} {shlex.quote(filt)} >/tmp/rtc_tcpdump.log 2>&1 &
echo $! > /tmp/rtc_tcpdump.pid
sleep {seconds}
kill "$(cat /tmp/rtc_tcpdump.pid)" 2>/dev/null || true
sleep 1
ls -l {remote} 2>&1
echo "--- tcpdump log ---"
tail -n 20 /tmp/rtc_tcpdump.log 2>&1
'''
            rc, out, err = self.run(c, script, timeout=seconds + 20)
            print(out.rstrip())
            rc2, data = self.run_bytes(c, f"cat {remote} 2>/dev/null", timeout=60)
            if rc2 != 0 or not data:
                print(f"[{name}] no capture data")
                return 1
            os.makedirs(CAPTURE_DIR, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            out_path = args.out or os.path.join(CAPTURE_DIR, f"{name}_{stamp}.pcap")
            with open(out_path, "wb") as fh:
                fh.write(data)
            print(f"[{name}] saved {len(data)} bytes -> {out_path}")
        finally:
            c.close()
        return 0

    def cmd_quiet(self, args):
        names = self.names(args.host or None) if not args.all else self.names()
        on = args.state == "on"
        script_on = r'''
for s in uhttpd firewall dnsmasq odhcpd; do /etc/init.d/$s stop 2>/dev/null || true; done
for i in $(iw dev 2>/dev/null | awk '/Interface/{print $2}'); do iw dev "$i" set power_save off 2>/dev/null || true; done
for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do [ -w "$g" ] && echo performance > "$g"; done
echo quiet-on
'''
        script_off = r'''
/etc/init.d/uhttpd start 2>/dev/null || true
for i in $(iw dev 2>/dev/null | awk '/Interface/{print $2}'); do iw dev "$i" set power_save off 2>/dev/null || true; done
echo quiet-off
'''
        rc_all = 0
        for name in names:
            c = None
            try:
                c = self.connect(name)
                rc, out, err = self.run(c, script_on if on else script_off, timeout=20)
                print(f"[{name}] {out.strip() or err.strip()}")
                if rc != 0:
                    rc_all = 1
            except Exception as exc:
                print(f"[{name}] ERROR: {exc}")
                rc_all = 1
            finally:
                if c:
                    c.close()
        return rc_all

    def cmd_sync_time(self, args):
        utc = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
        names = self.names(args.host or None) if not args.all else self.names()
        rc_all = 0
        for name in names:
            c = None
            try:
                c = self.connect(name)
                rc, out, err = self.run(c, f"date -u -s '{utc}'; hwclock -w 2>/dev/null || true; date", timeout=15)
                print(f"[{name}] {out.strip() or err.strip()}")
                if rc != 0:
                    rc_all = 1
            except Exception as exc:
                print(f"[{name}] ERROR: {exc}")
                rc_all = 1
            finally:
                if c:
                    c.close()
        return rc_all

    def cmd_discover(self, args):
        names = self.names(args.host or None) if not args.all else self.names()
        os.makedirs(CAPTURE_DIR, exist_ok=True)
        for name in names:
            c = None
            try:
                target = args.at if len(names) == 1 else ""
                c = self.connect(name, ip=target or None, password=args.password,
                                 use_via=(not target or target == self.hosts[name].get("ip")))
                script = r'''
echo "### ubus system board"
ubus call system board 2>&1
echo "### /etc/openwrt_release"
cat /etc/openwrt_release 2>&1
echo "### uci wireless"
uci show wireless 2>&1
echo "### uci network"
uci show network 2>&1
echo "### iw dev"
iw dev 2>&1
echo "### iw phy"
iw phy 2>&1
echo "### ip -d link"
ip -d link 2>&1
echo "### bridge link"
bridge link show 2>&1
echo "### /sys/class/net"
ls -l /sys/class/net 2>&1
'''
                rc, out, err = self.run(c, script, timeout=60)
                stamp = time.strftime("%Y%m%d-%H%M%S")
                path = os.path.join(CAPTURE_DIR, f"discover_{name}_{stamp}.txt")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(out)
                    if err:
                        fh.write("\n### stderr\n" + err)
                print(f"===================== {name} =====================")
                # Print the board/release section only; full dump is in the file.
                lines = out.splitlines()
                shown = 0
                for line in lines:
                    print(line)
                    shown += 1
                    if shown >= 45:
                        break
                print(f"... full output -> {path}")
            except Exception as exc:
                print(f"===================== {name} ERROR =====================")
                print(exc)
            finally:
                if c:
                    c.close()
        return 0


def cmd_init_key(args):
    path = os.path.expanduser(args.path or DEFAULT_KEY)
    if os.path.exists(path):
        print(f"[fleet] key exists: {path}")
    else:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        subprocess.check_call(["ssh-keygen", "-t", "ed25519", "-f", path, "-N", "", "-C", "rtc-fleet"])
    pub = path + ".pub"
    print(f"[fleet] public key: {pub}")
    with open(pub, "r", encoding="utf-8") as fh:
        print(fh.read().strip())
    print("[fleet] put this path in inventory.json -> ssh_key")
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="RTC-over-MAC OpenWrt SSH fleet controller")
    p.add_argument("--inventory", default=DEFAULT_INV, help="inventory JSON path")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init-key", help="generate the fleet ed25519 key")
    s.add_argument("--path", default="")
    s.set_defaults(func=lambda f, a: cmd_init_key(a))

    s = sub.add_parser("status", help="show hostname/release/lan/radios")
    s.add_argument("--host", action="append", default=[])
    s.set_defaults(func=Fleet.cmd_status)

    s = sub.add_parser("exec", help="run a shell command on hosts")
    s.add_argument("--host", action="append", default=[])
    s.add_argument("--all", action="store_true")
    s.add_argument("--cmd", required=True)
    s.add_argument("--timeout", type=int, default=60)
    s.set_defaults(func=Fleet.cmd_exec)

    s = sub.add_parser("push", help="upload a file via ssh cat")
    s.add_argument("host")
    s.add_argument("local")
    s.add_argument("remote")
    s.set_defaults(func=Fleet.cmd_push)

    s = sub.add_parser("apply", help="upload and apply a role config")
    s.add_argument("host")
    s.add_argument("--at", default="", help="bootstrap IP (default: inventory ip)")
    s.add_argument("--password", default=None)
    s.add_argument("--config", default="", help="override role script path")
    s.add_argument("--reboot", action="store_true")
    s.add_argument("--wait", type=int, default=120)
    s.add_argument("--settle", type=int, default=6)
    s.set_defaults(func=Fleet.cmd_apply)

    s = sub.add_parser("reboot", help="reboot hosts and wait for ssh")
    s.add_argument("--host", action="append", default=[])
    s.add_argument("--all", action="store_true")
    s.add_argument("--wait", type=int, default=120)
    s.set_defaults(func=Fleet.cmd_reboot)

    s = sub.add_parser("verify", help="dump bridge/iw/fdb and ping across the chain")
    s.add_argument("--host", action="append", default=[])
    s.set_defaults(func=Fleet.cmd_verify)

    s = sub.add_parser("capture", help="tcpdump on one host and download pcap")
    s.add_argument("host")
    s.add_argument("--iface", default="br-lan")
    s.add_argument("--filter", default="")
    s.add_argument("--seconds", type=int, default=30)
    s.add_argument("--out", default="")
    s.set_defaults(func=Fleet.cmd_capture)

    s = sub.add_parser("quiet", help="stop background services during a run")
    s.add_argument("state", choices=["on", "off"])
    s.add_argument("--host", action="append", default=[])
    s.add_argument("--all", action="store_true")
    s.set_defaults(func=Fleet.cmd_quiet)

    s = sub.add_parser("sync-time", help="set all clocks from the laptop UTC")
    s.add_argument("--host", action="append", default=[])
    s.add_argument("--all", action="store_true")
    s.set_defaults(func=Fleet.cmd_sync_time)

    s = sub.add_parser("discover", help="dump board/radios/ports; save full output")
    s.add_argument("--host", action="append", default=[])
    s.add_argument("--all", action="store_true")
    s.add_argument("--at", default="")
    s.add_argument("--password", default=None)
    s.set_defaults(func=Fleet.cmd_discover)

    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "init-key":
        return cmd_init_key(args)
    inv = load_inventory(args.inventory)
    fleet = Fleet(inv)
    try:
        return args.func(fleet, args) or 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        eprint(f"[fleet] ERROR: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
