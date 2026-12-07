#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Run a shell command on OW4 through its LuCI/ubus endpoint.

The caller must expose OW4's LuCI on http://127.0.0.1:18080 (SSH tunnel via
OW1, because OW4's SSH currently closes during KEX).
"""

import argparse
import json
import re
import sys

import requests


def login(base, password):
    s = requests.Session()
    s.headers["User-Agent"] = "rtc-fleet-ow4/1.0"
    s.get(base + "/cgi-bin/luci/", timeout=10, allow_redirects=False)
    s.post(base + "/cgi-bin/luci/",
           data={"luci_username": "root", "luci_password": password},
           timeout=10, allow_redirects=False)
    r = s.get(base + "/cgi-bin/luci/", timeout=10)
    m = re.search(r'"sessionid"\s*:\s*"([0-9a-f]{32})"', r.text)
    if not m:
        raise SystemExit("LuCI login failed or no session id")
    return s, m.group(1)


def ubus_call(s, base, sid, obj, method, params):
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "call",
        "params": [sid, obj, method, params],
    }
    r = s.post(base + "/ubus", json=payload, timeout=60)
    return r.json()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--password", default="12345678")
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("command", nargs="+")
    args = ap.parse_args()
    base = f"http://{args.host}:{args.port}"
    s, sid = login(base, args.password)
    cmd = " ".join(args.command)
    reply = ubus_call(s, base, sid, "sys", "exec",
                      {"command": cmd, "timeout": args.timeout})
    print(json.dumps(reply, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
