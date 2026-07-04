"""SQLite persistence - the demo DB for inbound leads and qualified outbound
records. Stdlib only, file lives at data/revops.db.
"""
from __future__ import annotations

import json
import sqlite3
from typing import List, Optional

from .config import DB_PATH
from .models import Enrichment, Lead, LeadResult, Qualification
from .seed_data import leads_seed


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(reset: bool = False) -> None:
    conn = _connect()
    try:
        if reset:
            conn.executescript("DROP TABLE IF EXISTS leads; DROP TABLE IF EXISTS results;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY,
                name TEXT, email TEXT, company TEXT, title TEXT,
                message TEXT, source TEXT, created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS results (
                lead_id INTEGER PRIMARY KEY,
                status TEXT,
                tier TEXT,
                score INTEGER,
                qualified INTEGER,
                enrichment_attempts INTEGER,
                model_used TEXT,
                used_fallback INTEGER,
                latency_ms INTEGER,
                reason TEXT,
                recommended_action TEXT,
                enrichment_json TEXT,
                error TEXT
            );
            """
        )
        # seed leads if empty
        n = conn.execute("SELECT COUNT(*) AS c FROM leads").fetchone()["c"]
        if n == 0:
            for row in leads_seed():
                conn.execute(
                    "INSERT INTO leads (id,name,email,company,title,message,source,created_at)"
                    " VALUES (:id,:name,:email,:company,:title,:message,:source,:created_at)",
                    row,
                )
        conn.commit()
    finally:
        conn.close()


def reset_db() -> None:
    init_db(reset=True)


def get_leads() -> List[Lead]:
    conn = _connect()
    try:
        rows = conn.execute("SELECT * FROM leads ORDER BY id").fetchall()
        return [Lead(**dict(r)) for r in rows]
    finally:
        conn.close()


def clear_results() -> None:
    conn = _connect()
    try:
        conn.execute("DELETE FROM results")
        conn.commit()
    finally:
        conn.close()


def save_result(res: LeadResult) -> None:
    q = res.qualification
    conn = _connect()
    try:
        conn.execute(
            """
            INSERT INTO results
              (lead_id,status,tier,score,qualified,enrichment_attempts,model_used,
               used_fallback,latency_ms,reason,recommended_action,enrichment_json,error)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(lead_id) DO UPDATE SET
              status=excluded.status, tier=excluded.tier, score=excluded.score,
              qualified=excluded.qualified, enrichment_attempts=excluded.enrichment_attempts,
              model_used=excluded.model_used, used_fallback=excluded.used_fallback,
              latency_ms=excluded.latency_ms, reason=excluded.reason,
              recommended_action=excluded.recommended_action,
              enrichment_json=excluded.enrichment_json, error=excluded.error
            """,
            (
                res.lead.id,
                res.status,
                q.tier if q else None,
                q.score if q else None,
                int(q.qualified) if q else 0,
                res.enrichment_attempts,
                res.model_used,
                int(res.used_fallback),
                res.latency_ms,
                q.reason if q else None,
                q.recommended_action if q else None,
                res.enrichment.model_dump_json() if res.enrichment else None,
                res.error,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_results() -> List[LeadResult]:
    """Reconstruct stored results joined with their leads (outbound records)."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT l.*, r.status, r.tier, r.score, r.qualified, r.enrichment_attempts,"
            " r.model_used, r.used_fallback, r.latency_ms, r.reason, r.recommended_action,"
            " r.enrichment_json, r.error"
            " FROM leads l JOIN results r ON r.lead_id = l.id ORDER BY l.id"
        ).fetchall()
    finally:
        conn.close()

    out: List[LeadResult] = []
    for r in rows:
        d = dict(r)
        lead = Lead(id=d["id"], name=d["name"], email=d["email"], company=d["company"],
                    title=d["title"], message=d["message"], source=d["source"],
                    created_at=d["created_at"])
        enrichment = Enrichment(**json.loads(d["enrichment_json"])) if d["enrichment_json"] else None
        qualification = None
        if d["tier"] is not None:
            qualification = Qualification(
                tier=d["tier"], score=d["score"], qualified=bool(d["qualified"]),
                reason=d["reason"] or "", recommended_action=d["recommended_action"] or "")
        out.append(LeadResult(
            lead=lead, enrichment=enrichment, qualification=qualification,
            status=d["status"], enrichment_attempts=d["enrichment_attempts"],
            model_used=d["model_used"], used_fallback=bool(d["used_fallback"]),
            latency_ms=d["latency_ms"], error=d["error"]))
    return out
