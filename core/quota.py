"""Member-scoped quota reports. Unknown and local are never numeric balances."""
import json
import math
import time

UNITS = {"percent", "credits", "tokens", "requests", "unknown", "local"}
MAX_AGE = 900


def initialize(db):
    db.execute("""create table if not exists quota_reports(
        member text primary key, unit text not null, remaining real, sampled real not null)""")


def report(db, member, unit, remaining=None):
    if not isinstance(unit, str) or unit not in UNITS:
        raise ValueError("Invalid quota unit")
    if unit in {"unknown", "local"}:
        if remaining is not None:
            raise ValueError("Unexpected balance")
    elif (type(remaining) not in (float, int) or not 0 <= remaining <= 1e308
          or not math.isfinite(remaining) or unit == "percent" and remaining > 100):
        raise ValueError("Invalid remaining quota")
    with db:
        db.execute("insert or replace into quota_reports values(?,?,?,?)",
                   (member, unit, remaining, time.time()))
    return read(db, member, {})


def usage(root):
    try:
        data = json.loads((root / "quota.json").read_text())
        if isinstance(data, dict) and isinstance(data.get("usage"), dict):
            return data["usage"]
    except (OSError, ValueError):
        pass
    return {}


def read(db, member, metrics):
    now = time.time()
    row = db.execute("select unit,remaining,sampled from quota_reports where member=?",
                     (member,)).fetchone()
    if row and 0 <= now - row[2] <= MAX_AGE:
        return dict(unit=row[0], remaining=row[1], sampled=row[2], source="member")
    if member == "ollama" or member.startswith("ollama:"):
        return dict(unit="local", remaining=None, source="local")
    windows = metrics.get("windowsMinutes") if isinstance(metrics, dict) else None
    active = {}
    for key, value in (windows.items() if isinstance(windows, dict) else ()):
        if not isinstance(value, dict):
            continue
        used, reset, sample = (value.get(k) for k in ("usedPercent", "resets", "sample"))
        if (all(type(v) in (float, int) for v in (used, reset, sample))
                and 0 <= used <= 100 and reset > now and 0 <= now - sample <= MAX_AGE):
            active[key] = dict(remaining=100-used, resets=reset, sampled=sample)
    if active:
        return dict(unit="percent", remaining=min(v["remaining"] for v in active.values()),
                    windowsMinutes=active, source="metrics")
    return dict(unit="unknown", remaining=None, source="expired" if row else "missing")
