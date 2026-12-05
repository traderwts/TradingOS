"""Compute position size & month P&L from hengji.json for the nav footer."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any


def _net_flow(flows: list | None) -> float:
    total = 0.0
    for f in flows or []:
        amt = float(f.get("amount") or 0)
        kind = f.get("kind") or ""
        total += -amt if kind in ("withdraw", "otherOut") else amt
    return total


def _series(records: list[dict]) -> list[dict]:
    days = sorted(records, key=lambda r: r.get("date") or "")
    out: list[dict] = []
    prev = None
    for r in days:
        bal = float(r.get("balance") or 0)
        flow = _net_flow(r.get("flows"))
        if prev is None:
            out.append({"date": r["date"], "balance": bal, "flow": flow, "pnl": None, "ret": None})
        else:
            pnl = bal - prev - flow
            out.append(
                {
                    "date": r["date"],
                    "balance": bal,
                    "flow": flow,
                    "pnl": pnl,
                    "ret": (pnl / prev) if prev else None,
                }
            )
        prev = bal
    return out


def _book(fills: list | None) -> tuple[float, float | None]:
    qty = 0.0
    avg = 0.0
    for f in fills or []:
        q = abs(float(f.get("qty") or 0))
        price = float(f.get("price") or 0)
        if not q or not price:
            continue
        signed = q if f.get("side") == "buy" else -q
        if qty == 0 or (qty > 0) == (signed > 0):
            nxt = qty + signed
            avg = (abs(qty) * avg + q * price) / abs(nxt) if nxt else 0
            qty = nxt
        else:
            closing = min(abs(qty), q)
            qty += signed
            if qty == 0:
                avg = 0
            elif (qty > 0) == (signed > 0):
                avg = price
    return qty, (avg if qty else None)


def compute_nav_stats(json_path: str | Path) -> dict[str, Any]:
    """Return {total, position, ratio, month_pnl, month_ret, month_key}."""
    empty = {
        "total": 0.0,
        "position": 0.0,
        "ratio": None,
        "month_pnl": None,
        "month_ret": None,
        "month_key": date.today().strftime("%Y-%m"),
    }
    path = Path(json_path)
    if not path.exists():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return empty
    if not isinstance(data, dict):
        return empty

    accounts = data.get("accounts") or []
    strategies = data.get("strategies") or []
    records = data.get("records") or []
    if not isinstance(accounts, list):
        return empty

    total = 0.0
    for a in accounts:
        aid = a.get("id")
        series = _series([r for r in records if r.get("accountId") == aid])
        if series:
            total += float(series[-1]["balance"])

    position = 0.0
    for s in strategies:
        if s.get("status") == "closed":
            continue
        qty, _avg = _book(s.get("fills"))
        if not qty:
            continue
        mark = s.get("lastClose")
        if mark is None or not isinstance(mark, (int, float)):
            continue
        position += abs(qty) * float(mark)

    mk = empty["month_key"]
    month_pnl = 0.0
    start_sum = 0.0
    has = False
    for a in accounts:
        aid = a.get("id")
        series = _series([r for r in records if r.get("accountId") == aid])
        in_month = [p for p in series if (p.get("date") or "").startswith(mk)]
        if not in_month:
            continue
        with_pnl = [p for p in in_month if p.get("pnl") is not None]
        if with_pnl:
            has = True
            month_pnl += sum(float(p["pnl"]) for p in with_pnl)
        first = in_month[0]
        idx = next((i for i, p in enumerate(series) if p["date"] == first["date"]), 0)
        if idx > 0:
            start_sum += float(series[idx - 1]["balance"])
        else:
            start_sum += float(first["balance"]) - float(first.get("flow") or 0) - float(
                first.get("pnl") or 0
            )

    ratio = (position / total) if total > 0 else None
    month_ret = (month_pnl / start_sum) if has and start_sum else None
    return {
        "total": total,
        "position": position,
        "ratio": ratio,
        "month_pnl": month_pnl if has else None,
        "month_ret": month_ret,
        "month_key": mk,
    }
