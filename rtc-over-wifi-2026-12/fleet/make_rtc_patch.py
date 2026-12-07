#!/usr/bin/env python3
import difflib
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
base = root / "net" / "mac80211"
files = ["ieee80211_i.h", "trace.h", "tx.c", "rx.c", "status.c"]
out = []
for f in files:
    old = (base / (f + ".rtc_bak")).read_text().splitlines(keepends=True)
    new = (base / f).read_text().splitlines(keepends=True)
    out.extend(difflib.unified_diff(
        old, new,
        fromfile="a/net/mac80211/" + f,
        tofile="b/net/mac80211/" + f,
        n=3,
    ))
dest = pathlib.Path(sys.argv[2])
dest.write_text("".join(out))
print("wrote", dest, "lines", len(out))
