#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Combine off/on rows from separate matrix summaries into one four-group file."""

import argparse
import json


def load(path):
    return json.load(open(path, encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--off", required=True)
    ap.add_argument("--l2-on", required=True)
    ap.add_argument("--tcp-on", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    off = load(args.off)
    l2 = load(args.l2_on)
    tcp = load(args.tcp_on)
    rows = []
    for kind in ("l2", "tcp"):
        for r in off:
            if r.get("kind") == kind and "_off" in r.get("label", ""):
                rows.append(r)
        src = l2 if kind == "l2" else tcp
        for r in src:
            if r.get("kind") == kind and "_on" in r.get("label", ""):
                rows.append(r)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=2)
    print("wrote", args.out, "rows", len(rows))


if __name__ == "__main__":
    main()
