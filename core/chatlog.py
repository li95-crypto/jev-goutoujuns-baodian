# -*- coding: utf-8 -*-
"""V1.0.1：本机聊天记录库——只记「我」发出的消息，启动后后台用起草模型按周期蒸馏精炼总结。

完全离线：数据只落项目 data/chatlog.db，不上传。可用 JEV_CHATLOG_DB 覆盖路径（测试用）。
两张表：
  my_messages  我真实发出的话（OCR 识别，同会话同文本当天去重）
  summaries    按 day/week/month 周期蒸馏出的精炼总结（每个周期桶只存一条，重复启动不重写）
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

_LOCK = threading.RLock()

# 起草模型用的系统提示：把「我」说过的话提炼成精炼总结，忠于原话、不编造。
SUMMARIZE_SYSTEM = (
    "你是「我」本人的私人聊天记录整理员。下面是我最近发出的消息（按时间顺序，可能来自不同会话）。\n"
    "请把它们整理成一段精炼的中文总结，让我一眼看清这段时间我都在聊什么、关心什么、答应过什么。\n"
    "硬规则：\n"
    "- 只基于给出的原话，不编造没说过的事、不补不存在的约定；\n"
    "- 不用「首先/其次/总之」，不写作文腔，不列干巴巴的编号清单；\n"
    "- 按话题归并，同类合并成一句；重复的闲聊一句话带过；\n"
    "- 提到具体的人、时间、地点、承诺、安排要保留；\n"
    "- 直接输出总结正文，不要标题、不要解释、不要问问题。\n"
    "如果原话太少或全是「嗯/好/哈哈」这类无信息内容，就简短说明这段时间主要是简短寒暄，没有实质内容。"
)


def data_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "data"


def db_path() -> Path:
    env = (os.environ.get("JEV_CHATLOG_DB") or "").strip()
    return Path(env) if env else data_dir() / "chatlog.db"


def _connect() -> sqlite3.Connection:
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=10)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("""
        CREATE TABLE IF NOT EXISTS my_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat TEXT NOT NULL, text TEXT NOT NULL, ts TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'ocr'
        )""")
    con.execute("""
        CREATE TABLE IF NOT EXISTS summaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            period TEXT NOT NULL, bucket TEXT NOT NULL, content TEXT NOT NULL,
            model TEXT, created_at TEXT NOT NULL, msg_count INTEGER NOT NULL DEFAULT 0,
            UNIQUE(period, bucket)
        )""")
    return con


@contextmanager
def _db():
    """连接用完必须 close，否则 Windows 上数据文件/WAL 会被占用。"""
    con = _connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def _ts() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def bucket_of(period: str, now: datetime | None = None) -> str:
    """当前周期桶：day=YYYY-MM-DD；week=YYYY-Www（ISO 周）；month=YYYY-MM。"""
    now = now or datetime.now()
    if period == "week":
        year, week, _ = now.isocalendar()
        return f"{year}-W{week:02d}"
    if period == "month":
        return now.strftime("%Y-%m")
    return now.strftime("%Y-%m-%d")


def record_mine(chat: str, text: str, source: str = "ocr") -> bool:
    """记录我发出的一句话。同会话、同文本、同一天只留一条，避免 OCR 重复。"""
    text = str(text or "").strip()
    if not text:
        return False
    try:
        with _LOCK, _db() as con:
            exists = con.execute(
                "SELECT 1 FROM my_messages WHERE substr(ts,1,10)=? AND chat=? AND text=?",
                (_ts()[:10], str(chat or ""), text)).fetchone()
            if exists:
                return False
            con.execute("INSERT INTO my_messages(chat,text,ts,source) VALUES(?,?,?,?)",
                        (str(chat or ""), text, _ts(), source or "ocr"))
        return True
    except Exception:
        return False


def messages_in(period: str, bucket: str | None = None, limit: int = 400) -> list[str]:
    """取某周期桶内我说过的话；bucket 空 = 当前周期。"""
    bucket = bucket or bucket_of(period)
    try:
        with _LOCK, _db() as con:
            if period == "day":
                rows = con.execute(
                    "SELECT text FROM my_messages WHERE substr(ts,1,10)=? ORDER BY id DESC LIMIT ?",
                    (bucket, limit)).fetchall()
            elif period == "week":
                # 用 Python 侧按 ISO 周过滤（SQLite 无 isocalendar），取近期记录再筛
                rows = con.execute(
                    "SELECT text, ts FROM my_messages ORDER BY id DESC LIMIT ?", (limit * 3,)).fetchall()
                picked = [r[0] for r in rows
                          if _bucket_from_ts(period, r[1]) == bucket][:limit]
                return list(reversed(picked))
            else:  # month
                rows = con.execute(
                    "SELECT text FROM my_messages WHERE substr(ts,1,7)=? ORDER BY id DESC LIMIT ?",
                    (bucket, limit)).fetchall()
            return [r[0] for r in reversed(rows)]
    except Exception:
        return []


def _bucket_from_ts(period: str, ts: str) -> str:
    try:
        dt = datetime.fromisoformat(ts)
    except Exception:
        return ""
    return bucket_of(period, dt)


def has_summary(period: str, bucket: str | None = None) -> bool:
    bucket = bucket or bucket_of(period)
    try:
        with _LOCK, _db() as con:
            return con.execute("SELECT 1 FROM summaries WHERE period=? AND bucket=?",
                               (period, bucket)).fetchone() is not None
    except Exception:
        return False


def save_summary(period: str, content: str, model: str, msg_count: int,
                 bucket: str | None = None) -> bool:
    """每个周期桶只存一条（已存在则不覆盖），保证重复启动不会反复蒸馏。"""
    bucket = bucket or bucket_of(period)
    content = str(content or "").strip()
    if not content:
        return False
    try:
        with _LOCK, _db() as con:
            con.execute("INSERT OR IGNORE INTO summaries(period,bucket,content,model,created_at,msg_count) "
                        "VALUES(?,?,?,?,?,?)",
                        (period, bucket, content, model or "", _ts(), int(msg_count or 0)))
        return True
    except Exception:
        return False


def latest_summary(period: str | None = None) -> dict | None:
    """最近一条总结：{period, bucket, content, created_at}。"""
    try:
        with _LOCK, _db() as con:
            if period:
                row = con.execute("SELECT period,bucket,content,created_at,msg_count FROM summaries "
                                  "WHERE period=? ORDER BY id DESC LIMIT 1", (period,)).fetchone()
            else:
                row = con.execute("SELECT period,bucket,content,created_at,msg_count FROM summaries "
                                  "ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            return None
        return {"period": row[0], "bucket": row[1], "content": row[2],
                "created_at": row[3], "msg_count": row[4]}
    except Exception:
        return None


def stats() -> dict:
    try:
        with _LOCK, _db() as con:
            mine = con.execute("SELECT COUNT(*) FROM my_messages").fetchone()[0]
            sums = con.execute("SELECT COUNT(*) FROM summaries").fetchone()[0]
        return {"my_messages": mine, "summaries": sums, "db": str(db_path())}
    except Exception:
        return {"my_messages": 0, "summaries": 0, "db": str(db_path())}


def distill(period: str, chat_fn, model: str, force: bool = False) -> dict:
    """后台蒸馏：取当前周期我说的话 → 调起草模型总结 → 存库。返回处理结果字典。

    chat_fn(system, user_text) -> str：由调用方注入实际模型调用（WorkBuddy/在线来源），便于离线测试。
    """
    bucket = bucket_of(period)
    if not force and has_summary(period, bucket):
        return {"status": "exists", "bucket": bucket}
    msgs = messages_in(period, bucket)
    if not msgs:
        return {"status": "empty", "bucket": bucket}
    user_text = "\n".join(f"- {m}" for m in msgs)
    try:
        content = chat_fn(SUMMARIZE_SYSTEM, user_text)
    except Exception as exc:
        return {"status": "error", "bucket": bucket, "error": str(exc)[:160]}
    content = str(content or "").strip()
    if not content:
        return {"status": "empty_result", "bucket": bucket}
    saved = save_summary(period, content, model, len(msgs), bucket)
    return {"status": "saved" if saved else "exists", "bucket": bucket,
            "msg_count": len(msgs), "content": content}


if __name__ == "__main__":
    import argparse
    import json
    p = argparse.ArgumentParser(description="V1 本机聊天记录与蒸馏总结（纯本地）")
    p.add_argument("action", choices=("stats", "summaries", "messages", "clear"))
    p.add_argument("--period", default="day", choices=("day", "week", "month"))
    args = p.parse_args()
    if args.action == "stats":
        print(json.dumps(stats(), ensure_ascii=False, indent=2))
    elif args.action == "summaries":
        print(json.dumps(latest_summary(), ensure_ascii=False, indent=2))
    elif args.action == "messages":
        print("\n".join(messages_in(args.period)) or "（本周期暂无记录）")
    elif args.action == "clear":
        try:
            db_path().unlink(missing_ok=True)
            print("已清空本机聊天记录库")
        except Exception as e:
            print("删除失败", e)
