#!/usr/bin/env python3
"""Rebuild data.json: ^NDX / ^GSPC / ^VIX from Yahoo Finance + CNN Fear & Greed
(whit3rabbit/fear-greed-data). Fails without touching data.json if data looks wrong."""
import csv, io, json, sys, time, urllib.request
from bisect import bisect_left
from datetime import date, timedelta
import yfinance as yf

CNN_URL = "https://raw.githubusercontent.com/whit3rabbit/fear-greed-data/main/fear-greed.csv"
CHART_START = date(2006, 11, 28)   # chart window ~20 years; stats use full history
OUT = "data.json"

def load_cnn():
    raw = urllib.request.urlopen(CNN_URL, timeout=30).read().decode()
    return {r["Date"]: round(float(r["Fear Greed"]), 1) for r in csv.DictReader(io.StringIO(raw))}

def events(dates, vals, hit, cooldown):
    """First crossing into the zone; one event per wave (cooldown in days)."""
    out, last, prev = [], None, False
    for i, (d, v) in enumerate(zip(dates, vals)):
        h = v is not None and hit(v)
        if h and not prev and (last is None or (d - last).days > cooldown):
            out.append(i); last = d
        prev = h
    return out

def fwd(dates, px, i):
    target = dates[i] + timedelta(days=365)
    if target > dates[-1]:
        return None
    return px[bisect_left(dates, target)] / px[i] - 1

def mdd(dates, px, i):
    """Worst drawdown vs the buy price during the following year."""
    target = dates[i] + timedelta(days=365)
    if target > dates[-1]:
        return None
    return min(px[i:bisect_left(dates, target) + 1]) / px[i] - 1

def main():
    for attempt in range(3):
        df = yf.download(["^NDX", "^GSPC", "^VIX"], start="1996-01-01", auto_adjust=False,
                         progress=False, threads=False)["Close"].dropna()
        if len(df) >= 5000:
            break
        time.sleep(15)
    dates = [d.date() for d in df.index]
    if len(df) < 5000 or (date.today() - dates[-1]).days > 10:
        sys.exit(f"Yahoo data looks wrong: {len(df)} rows")
    cnn = load_cnn()
    cnn_last = max(cnn)
    S = {"ndx": df["^NDX"].tolist(), "spx": df["^GSPC"].tolist(), "vix": df["^VIX"].tolist(),
         "cnn": [cnn.get(d.isoformat()) for d in dates]}

    rules = [("VIX>30", "vix", lambda v: v > 30, 90), ("VIX>40", "vix", lambda v: v > 40, 90),
             ("VIX>50", "vix", lambda v: v > 50, 90), ("VIX>60", "vix", lambda v: v > 60, 90),
             ("VIX>80", "vix", lambda v: v > 80, 90), ("CNN<10", "cnn", lambda v: v < 10, 45),
             ("CNN<15", "cnn", lambda v: v < 15, 45),
             ("CNN<20", "cnn", lambda v: v < 20, 45), ("CNN<25", "cnn", lambda v: v < 25, 45)]
    rows = []
    for name, key, hit, cd in rules:
        idx = events(dates, S[key], hit, cd)
        row = {"k": name, "n": 0, "ev": []}
        for k in ("spx", "ndx"):
            r = [x for x in (fwd(dates, S[k], i) for i in idx) if x is not None]
            row[k] = round(sum(r) / len(r) * 100, 1) if r else None
            row[k + "_win"] = round(sum(x > 0 for x in r) / len(r) * 100) if r else None
            row[k + "_min"] = round(min(r) * 100, 1) if r else None
            m = [x for x in (mdd(dates, S[k], i) for i in idx) if x is not None]
            row[k + "_dd"] = round(sum(m) / len(m) * 100, 1) if m else None
            row[k + "_ddmin"] = round(min(m) * 100, 1) if m else None
            row["n"] = max(row["n"], len(r))
        for i in idx:  # every buy date with its one-year result
            a, b = fwd(dates, S["spx"], i), fwd(dates, S["ndx"], i)
            if a is not None and b is not None:
                row["ev"].append([dates[i].isoformat(), round(a * 100, 1), round(b * 100, 1)])
        rows.append(row)

    s0 = next(i for i, d in enumerate(dates) if d >= date(dates[-1].year - 20, dates[-1].month, dates[-1].day))
    yrs = (dates[-1] - dates[s0]).days / 365.25
    base = {k: round(((S[k][-1] / S[k][s0]) ** (1 / yrs) - 1) * 100, 1) for k in ("spx", "ndx")}

    c0 = next(i for i, d in enumerate(dates) if d >= CHART_START)
    rnd = lambda a: [None if v is None else round(v, 2) for v in a[c0:]]
    out = {"meta": {"updated": dates[-1].isoformat(), "cnn_last": cnn_last,
                    "cnn_stale": (dates[-1] - date.fromisoformat(cnn_last)).days > 5},
           "d": [d.isoformat() for d in dates[c0:]],
           "ndx": rnd(S["ndx"]), "spx": rnd(S["spx"]), "vix": rnd(S["vix"]), "cnn": rnd(S["cnn"]),
           "stats": {"base": base, "rows": rows}}
    json.dump(out, open(OUT, "w"), separators=(",", ":"))
    print("ok", dates[-1], len(out["d"]), "rows; CNN last", cnn_last)

if __name__ == "__main__":
    main()
