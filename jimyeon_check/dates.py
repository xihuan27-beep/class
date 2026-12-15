"""게시 예정일 전후의 추모·민감일을 내부 캘린더(YAML)에서 찾는다.

AI 모델은 학습 시점 이후의 참사·선거 일정을 모를 수 있으므로,
민감일은 모델 지식이 아니라 팀이 관리하는 캘린더를 기준으로 프롬프트에 넣는다.
"""
import datetime as dt

import yaml


def load_calendar(path):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or []


def _as_date(s):
    return s if isinstance(s, dt.date) else dt.date.fromisoformat(str(s))


def nearby(post_dates, calendar, window_days=7):
    """게시 기간(가장 이른 날~가장 늦은 날) 전후 window_days 안의 민감일.
    'MM-DD'는 매년 반복, 'YYYY-MM-DD'는 그 날만."""
    if not post_dates:
        return []
    ds = sorted(_as_date(p) for p in post_dates)
    first, last = ds[0], ds[-1]
    lo, hi = first - dt.timedelta(days=window_days), last + dt.timedelta(days=window_days)
    hits = {}
    for ev in calendar:
        raw = str(ev["date"])
        if len(raw) == 5:  # MM-DD
            cands = [dt.date(y, int(raw[:2]), int(raw[3:])) for y in range(lo.year, hi.year + 1)]
        else:
            cands = [_as_date(raw)]
        for d in cands:
            if not lo <= d <= hi:
                continue
            if first <= d <= last:
                when = "게시 기간 중"
            elif d < first:
                when = f"{'게시일' if first == last else '게시 시작'} {(first - d).days}일 전"
            else:
                when = f"{'게시일' if first == last else '게시 종료'} {(d - last).days}일 후"
            hits[(d, ev["name"])] = {"date": d.isoformat(), "name": ev["name"],
                                     "note": when + (f" · {ev['note']}" if ev.get("note") else "")}
    return [hits[k] for k in sorted(hits)]
