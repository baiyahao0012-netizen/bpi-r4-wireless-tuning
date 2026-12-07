#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bootstrap a fresh OpenWrt/LuCI box that has no root password set.

Fresh OpenWrt images often allow the LuCI login even when no root password is
set (the web UI shows "No password set!"). SSH password auth then fails because
there is no password hash. This script:

  1. logs into LuCI at http://HOST/cgi-bin/luci/
  2. reads the LuCI session id from the authenticated page
  3. calls luci.setPassword('root', NEW_PASSWORD) over ubus
  4. tests SSH password auth

After this, `fleet.py apply owX --at HOST --password NEW_PASSWORD` works.

Example:
  python fleet/bootstrap_luci.py --host 192.168.1.1 --new-password 12345678
  python fleet/bootstrap_luci.py --host 192.168.1.1 --current-password oldpass --new-password 12345678
"""

import argparse
import re
import sys
import time

try:
    import requests
except Exception as exc:
    print("requests is required: python -m pip install requests", file=sys.stderr)
    raise SystemExit(2)

try:
    import paramiko
except Exception:
    paramiko = None


def main():
    ap = argparse.ArgumentParser(description="Set a fresh OpenWrt root password via LuCI")
    ap.add_argument("--host", required=True, help="router IP/hostname, e.g. 192.168.1.1")
    ap.add_argument("--port", type=int, default=80)
    ap.add_argument("--current-password", default="12345678",
                    help="current LuCI password (fresh boxes often accept anything)")
    ap.add_argument("--new-password", default="12345678")
    ap.add_argument("--ssh-user", default="root")
    ap.add_argument("--no-ssh-test", action="store_true")
    args = ap.parse_args()

    base = f"http://{args.host}" if args.port == 80 else f"http://{args.host}:{args.port}"
    s = requests.Session()
    s.headers["User-Agent"] = "rtc-fleet-bootstrap/1.0"

    print(f"[bootstrap] LuCI {base}/cgi-bin/luci/")
    try:
        s.get(base + "/cgi-bin/luci/", timeout=10, allow_redirects=False)
        r = s.post(
            base + "/cgi-bin/luci/",
            data={"luci_username": "root", "luci_password": args.current_password},
            timeout=10,
            allow_redirects=False,
        )
    except Exception as exc:
        print(f"[bootstrap] HTTP error: {exc}", file=sys.stderr)
        return 2

    cookies = {c.name for c in s.cookies}
    if "sysauth_http" not in cookies and "sysauth_https" not in cookies:
        print("[bootstrap] login failed: no sysauth cookie", file=sys.stderr)
        print("[bootstrap] check --current-password / the LuCI URL", file=sys.stderr)
        return 2

    r = s.get(base + "/cgi-bin/luci/", timeout=10)
    m = re.search(r'"sessionid"\s*:\s*"([0-9a-f]{32})"', r.text)
    if not m:
        print("[bootstrap] could not parse LuCI session id", file=sys.stderr)
        return 2
    sid = m.group(1)
    print(f"[bootstrap] session {sid}")

    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "call",
        "params": [sid, "luci", "setPassword",
                   {"username": args.ssh_user, "password": args.new_password}],
    }
    r = s.post(base + "/ubus", json=payload, timeout=10)
    try:
        reply = r.json()
    except Exception:
        print(f"[bootstrap] invalid ubus reply: {r.text[:300]}", file=sys.stderr)
        return 2
    result = reply.get("result")
    if not (isinstance(result, list) and result and result[0] == 0 and
            isinstance(result[1], dict) and result[1].get("result") is True):
        print(f"[bootstrap] setPassword failed: {reply}", file=sys.stderr)
        return 2
    print(f"[bootstrap] root password set to {args.new_password!r}")

    if args.no_ssh_test:
        return 0
    if paramiko is None:
        print("[bootstrap] paramiko not installed; skip SSH test")
        return 0
    time.sleep(1)
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        c.connect(args.host, username=args.ssh_user, password=args.new_password,
                  timeout=15, banner_timeout=15, auth_timeout=15,
                  allow_agent=False, look_for_keys=False)
        i, o, e = c.exec_command("cat /etc/openwrt_release; echo ---; ubus call system board", timeout=15)
        print("[bootstrap] SSH OK")
        print(o.read().decode("utf-8", "replace").strip())
        return 0
    except Exception as exc:
        print(f"[bootstrap] SSH password auth still failed: {exc}", file=sys.stderr)
        print("[bootstrap] check /etc/config/dropbear PasswordAuth / RootPasswordAuth", file=sys.stderr)
        return 3
    finally:
        try:
            c.close()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
