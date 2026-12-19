"""Deterministic availability / conflict logic. No LLM involved."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


def parse_iso(s: str) -> datetime:
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat()


def merge_busy(intervals):
    out = []
    for s, e in sorted(intervals, key=lambda x: x[0]):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def is_free(busy, start: datetime, end: datetime, buffer_min: int = 0) -> bool:
    b = timedelta(minutes=buffer_min)
    return all(end + b <= s or start >= e + b for s, e in busy)


def in_working_hours(start: datetime, end: datetime, tz: str, work_start=9, work_end=18) -> bool:
    z = ZoneInfo(tz)
    ls, le = start.astimezone(z), end.astimezone(z)
    return ls.weekday() < 5 and ls.date() == le.date() and ls.time() >= time(work_start) and le.time() <= time(work_end)


def generate_slots(busy, tz: str, duration: int, start_from: datetime, days: int = 10, work_start=9, work_end=18,
                   step=30, buffer_min=0, limit=5, exclude=None, per_day=2):
    zone = ZoneInfo(tz)
    exclude = set(exclude or [])
    t0 = start_from.astimezone(zone)
    out = []
    for d in range(days + 1):
        day = (t0 + timedelta(days=d)).date()
        if day.weekday() >= 5:
            continue
        cur = datetime.combine(day, time(work_start), zone)
        eod = datetime.combine(day, time(work_end), zone)
        n = 0
        while cur + timedelta(minutes=duration) <= eod and n < per_day:
            s, e = cur.astimezone(timezone.utc), (cur + timedelta(minutes=duration)).astimezone(timezone.utc)
            if cur >= t0 and iso(s) not in exclude and is_free(busy, s, e, buffer_min):
                out.append({"start": iso(s), "end": iso(e)})
                n += 1
                cur += timedelta(minutes=max(step, 180))  # spread picks across the day
            else:
                cur += timedelta(minutes=step)
        if len(out) >= limit:
            break
    return out[:limit]


def label(iso_str: str, tz: str) -> str:
    d = parse_iso(iso_str).astimezone(ZoneInfo(tz))
    return d.strftime("%a, %d %b %Y, %I:%M %p") + f" ({tz})"
