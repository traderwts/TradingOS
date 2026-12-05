from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

from trading_os.paths import DATA_DIR

DB_PATH = DATA_DIR / "trading_os.sqlite"
PENDING = "待填写"

# en | zh | author
MASTER_QUOTES = [
    ("The market is never wrong — opinions often are.", "市场永远没错，错的往往是看法。", "Jesse Livermore"),
    ("Markets can remain irrational longer than you can remain solvent.", "市场保持非理性的时间，可能比你保持偿付能力更久。", "Keynes"),
    ("Rule No.1: Never lose money. Rule No.2: Never forget rule No.1.", "第一条：永不亏钱。第二条：永不忘记第一条。", "Warren Buffett"),
    ("It's not whether you're right or wrong, but how much you make when right and lose when wrong.", "重要的不是对错，而是对的时候赚多少、错的时候亏多少。", "Stanley Druckenmiller"),
    ("The big money is not in the buying and selling, but in the waiting.", "大钱不在买卖里，而在等待里。", "Jesse Livermore"),
    ("Risk comes from not knowing what you're doing.", "风险来自于你不知道自己在做什么。", "Warren Buffett"),
    ("Cut your losses short and let your winners run.", "截断亏损，让利润奔跑。", "Trading maxim"),
    ("The four most dangerous words in investing: 'This time is different.'", "投资中最危险的四个字：这次不一样。", "John Templeton"),
    ("Be fearful when others are greedy, and greedy when others are fearful.", "别人贪婪时恐惧，别人恐惧时贪婪。", "Warren Buffett"),
    ("Amateurs want to be right. Professionals want to make money.", "业余者想证明自己对，专业者只想赚钱。", "Trading maxim"),
    ("The goal of a successful trader is to make the best trades. Money is secondary.", "成功交易者的目标是做出最好的交易，钱是结果。", "Alexander Elder"),
    ("Hope is a very unreliable emotion in trading.", "希望在交易里是极不可靠的情绪。", "Mark Douglas"),
    ("Plan the trade and trade the plan.", "计划你的交易，交易你的计划。", "Trading maxim"),
    ("If you don't know who you are, the market is an expensive place to find out.", "若你还不了解自己，市场是个很贵的地方。", "George Goodman"),
    ("The trend is your friend until it ends.", "趋势是朋友，直到它结束。", "Ed Seykota"),
    ("There is a time to go long, a time to go short, and a time to go fishing.", "有时做多，有时做空，有时去钓鱼。", "Jesse Livermore"),
    ("Don't focus on making money; focus on protecting what you have.", "别盯着赚钱，先盯着保住现有的。", "Paul Tudor Jones"),
    ("The elements of good trading are: cutting losses, cutting losses, and cutting losses.", "好交易的要素是：止损、止损、还是止损。", "Ed Seykota"),
    ("Only when the tide goes out do you discover who's been swimming naked.", "潮水退去，才知道谁在裸泳。", "Warren Buffett"),
    ("The stock market is a device for transferring money from the impatient to the patient.", "股市是把钱从急躁者转移到耐心者手里的机器。", "Warren Buffett"),
    ("Trade what you see, not what you think.", "交易你看见的，而不是你以为的。", "Trading maxim"),
    ("I'm only rich because I know when I'm wrong.", "我之所以富有，是因为我知道自己何时错了。", "George Soros"),
    ("A loss never bothers me after I take it. Being wrong — not taking the loss — that is what does the damage.", "认亏之后我不难受；难受的是错了却不认亏。", "Jesse Livermore"),
    ("It was never my thinking that made the big money for me. It always was my sitting.", "让我赚大钱的从不是思考，而是持有与等待。", "Jesse Livermore"),
    ("It takes courage to be a pig when you have tremendous conviction.", "当你有极强信念时，要有勇气重仓。", "Stanley Druckenmiller"),
    ("空仓也是仓位。没有优势时，不做是最好的交易。", "Empty position is still a position.", "纪律"),
    ("保住本金永远排第一；利润是本金活下来之后的事。", "Survival first; profits come after.", "风控"),
    ("情绪不是信号，规则才是。", "Emotion is not a signal — rules are.", "心态"),
    ("少做、做对、做透。", "Trade less, trade right, trade deep.", "纪律"),
    ("预测让人兴奋，纪律让人赚钱。", "Prediction excites; discipline pays.", "心态"),
]


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS quotes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                zh TEXT DEFAULT '',
                category TEXT DEFAULT '',
                favorite INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS status_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                market TEXT NOT NULL,
                psychology TEXT NOT NULL,
                plan TEXT NOT NULL,
                risk TEXT NOT NULL,
                note TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS kv (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        # migrate zh column if old db
        cols = [r[1] for r in conn.execute("PRAGMA table_info(quotes)").fetchall()]
        if "zh" not in cols:
            conn.execute("ALTER TABLE quotes ADD COLUMN zh TEXT DEFAULT ''")
        # refresh quote pool when incomplete / missing zh
        zh_ok = conn.execute(
            "SELECT COUNT(*) AS c FROM quotes WHERE zh IS NOT NULL AND TRIM(zh) != ''"
        ).fetchone()["c"]
        ver_row = conn.execute("SELECT value FROM kv WHERE key='quotes_ver'").fetchone()
        ver = ver_row["value"] if ver_row else ""
        if ver != "2" or zh_ok < 15:
            conn.execute("DELETE FROM quotes")
            now = datetime.now().isoformat(timespec="seconds")
            conn.executemany(
                "INSERT INTO quotes(text, zh, category, favorite, created_at) VALUES(?,?,?,?,?)",
                [(en, zh, author, 1, now) for en, zh, author in MASTER_QUOTES],
            )
            conn.execute(
                "INSERT INTO kv(key, value) VALUES('quotes_ver','2') "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value"
            )
            for k in ("quote_hour", "quote_text", "quote_zh", "quote_author"):
                conn.execute("DELETE FROM kv WHERE key=?", (k,))


def get_kv(key: str, default: str = "") -> str:
    with connect() as conn:
        row = conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_kv(key: str, value: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO kv(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def tip_text() -> str:
    return get_kv("self_tip", "今天先把风险写清楚，再谈仓位。")


def save_tip(text: str) -> None:
    set_kv("self_tip", text.strip()[:120])


def quote_hour_key() -> str:
    return datetime.now().strftime("%Y-%m-%d-%H")


def random_quote_row() -> dict[str, str]:
    with connect() as conn:
        row = conn.execute(
            "SELECT text, zh, category FROM quotes ORDER BY RANDOM() LIMIT 1"
        ).fetchone()
    if not row:
        en, zh, author = MASTER_QUOTES[0]
        return {"text": en, "zh": zh, "category": author}
    return {"text": row["text"], "zh": row["zh"] or "", "category": row["category"] or ""}


def quote_for_hour() -> dict[str, str]:
    key = quote_hour_key()
    if get_kv("quote_hour") == key and get_kv("quote_text"):
        return {
            "text": get_kv("quote_text"),
            "zh": get_kv("quote_zh"),
            "category": get_kv("quote_author"),
        }
    q = random_quote_row()
    set_kv("quote_hour", key)
    set_kv("quote_text", q["text"])
    set_kv("quote_zh", q["zh"])
    set_kv("quote_author", q["category"])
    return q


def random_quote() -> str:
    return random_quote_row()["text"]


def list_quotes() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, text, zh, category, favorite, created_at FROM quotes ORDER BY id"
        ).fetchall()
    return [dict(r) for r in rows]


def add_quote(text: str, category: str = "", favorite: bool = False, zh: str = "") -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO quotes(text, zh, category, favorite, created_at) VALUES(?,?,?,?,?)",
            (
                text.strip(),
                zh.strip(),
                category.strip(),
                1 if favorite else 0,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )


def update_quote(qid: int, text: str, category: str, favorite: bool, zh: str = "") -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE quotes SET text=?, zh=?, category=?, favorite=? WHERE id=?",
            (text.strip(), zh.strip(), category.strip(), 1 if favorite else 0, qid),
        )


def delete_quote(qid: int) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM quotes WHERE id=?", (qid,))


def _row_in_period(row: dict[str, Any] | None, start: datetime) -> bool:
    if not row:
        return False
    try:
        ts = datetime.fromisoformat(row["ts"])
    except ValueError:
        return False
    return ts >= start


def save_status(
    market: str,
    psychology: str,
    plan: str,
    risk: str,
    note: str = "",
    *,
    force_new: bool = False,
) -> dict[str, Any]:
    """One live status row per trading day (08:00 boundary). Edits update that row."""
    ts = datetime.now().isoformat(timespec="seconds")
    start = period_start()
    with connect() as conn:
        if not force_new:
            row = conn.execute(
                "SELECT id, ts, note FROM status_log ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row:
                try:
                    row_ts = datetime.fromisoformat(row["ts"])
                except ValueError:
                    row_ts = datetime.min
                if row_ts >= start:
                    conn.execute(
                        "UPDATE status_log SET ts=?, market=?, psychology=?, plan=?, risk=?, note=? WHERE id=?",
                        (ts, market, psychology, plan, risk, note, row["id"]),
                    )
                    return {
                        "id": row["id"],
                        "ts": ts,
                        "market": market,
                        "psychology": psychology,
                        "plan": plan,
                        "risk": risk,
                        "note": note,
                    }
        cur = conn.execute(
            "INSERT INTO status_log(ts, market, psychology, plan, risk, note) VALUES(?,?,?,?,?,?)",
            (ts, market, psychology, plan, risk, note),
        )
        rid = cur.lastrowid
    return {
        "id": rid,
        "ts": ts,
        "market": market,
        "psychology": psychology,
        "plan": plan,
        "risk": risk,
        "note": note,
    }


def latest_status() -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT id, ts, market, psychology, plan, risk, note FROM status_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


def period_start(now: datetime | None = None) -> datetime:
    """Trading-day boundary at 08:00 — clears yesterday and starts a new blank day."""
    now = now or datetime.now()
    eight = now.replace(hour=8, minute=0, second=0, microsecond=0)
    if now >= eight:
        return eight
    return eight - timedelta(days=1)


def ensure_status_period() -> dict[str, Any]:
    """
    One record per day (08:00 cut).
    Yesterday's row stays as history; today gets a single 待填写 row if missing.
    """
    start = period_start()
    latest = latest_status()
    if _row_in_period(latest, start):
        return latest  # type: ignore[return-value]
    # new day: keep yesterday untouched, create today's only row
    return save_status(
        PENDING,
        PENDING,
        PENDING,
        PENDING,
        note=f"早八新建@{start.date().isoformat()}",
        force_new=True,
    )


def list_status(limit: int = 100) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, ts, market, psychology, plan, risk, note FROM status_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def _mode(values: list[str]) -> str | None:
    """众数；忽略「待填写」。并列时取最近一次出现的值。"""
    cleaned = [v for v in values if v and v != PENDING]
    if not cleaned:
        return None
    counts: dict[str, int] = {}
    for v in cleaned:
        counts[v] = counts.get(v, 0) + 1
    best_n = max(counts.values())
    candidates = {k for k, n in counts.items() if n == best_n}
    for v in reversed(cleaned):
        if v in candidates:
            return v
    return cleaned[-1]


def month_status_modes(month_key: str | None = None) -> dict[str, Any]:
    """本月情绪 / 风险 / 市场环境的众数（出现最多的状态）。"""
    now = datetime.now()
    mk = month_key or f"{now.year:04d}-{now.month:02d}"
    rows = list_status(400)
    psych, risk, market = [], [], []
    for r in rows:
        ts = r.get("ts") or ""
        if not ts.startswith(mk):
            continue
        psych.append(r.get("psychology") or "")
        risk.append(r.get("risk") or "")
        market.append(r.get("market") or "")
    return {
        "month_key": mk,
        "psychology": _mode(psych),
        "risk": _mode(risk),
        "market": _mode(market),
        "days": max(len(psych), len(risk), len(market)),
    }


def export_status_json(path: Path) -> Path:
    rows = list_status(10_000)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def export_status_csv(path: Path) -> Path:
    import csv

    rows = list_status(10_000)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["id", "ts", "market", "psychology", "plan", "risk", "note"],
        )
        w.writeheader()
        w.writerows(rows)
    return path
