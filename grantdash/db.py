from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def ensure_db(db_path: str) -> None:
    db_file = Path(db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    init_needed = not db_file.exists() or db_file.stat().st_size == 0
    conn = connect(db_path)
    try:
        if init_needed:
            _init_schema(conn)
        else:
            _init_schema(conn)
        _migrate_schema(conn)
    finally:
        conn.close()


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS calls (
          id TEXT PRIMARY KEY,
          source TEXT NOT NULL,
          title TEXT NOT NULL,
          summary TEXT,
          url TEXT,
          status TEXT,
          opened_on TEXT,
          deadline_on TEXT,
          deadline_text TEXT,
          max_funding_eur REAL,
          geography TEXT,
          funder TEXT,
          programme TEXT,
          raw_json TEXT,
          first_seen_at TEXT,
          last_seen_at TEXT,
          updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS calls_source_idx ON calls(source);
        CREATE INDEX IF NOT EXISTS calls_deadline_idx ON calls(deadline_on);
        CREATE INDEX IF NOT EXISTS calls_updated_idx ON calls(updated_at);

        CREATE VIRTUAL TABLE IF NOT EXISTS calls_fts
        USING fts5(title, summary, content='calls', content_rowid='rowid');

        CREATE TRIGGER IF NOT EXISTS calls_ai AFTER INSERT ON calls BEGIN
          INSERT INTO calls_fts(rowid, title, summary)
          VALUES (new.rowid, new.title, COALESCE(new.summary, ''));
        END;

        CREATE TRIGGER IF NOT EXISTS calls_ad AFTER DELETE ON calls BEGIN
          INSERT INTO calls_fts(calls_fts, rowid, title, summary)
          VALUES ('delete', old.rowid, old.title, COALESCE(old.summary, ''));
        END;

        CREATE TRIGGER IF NOT EXISTS calls_au AFTER UPDATE ON calls BEGIN
          INSERT INTO calls_fts(calls_fts, rowid, title, summary)
          VALUES ('delete', old.rowid, old.title, COALESCE(old.summary, ''));
          INSERT INTO calls_fts(rowid, title, summary)
          VALUES (new.rowid, new.title, COALESCE(new.summary, ''));
        END;

        CREATE TABLE IF NOT EXISTS profiles (
          id TEXT PRIMARY KEY,
          name TEXT,
          cv_text TEXT NOT NULL,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS call_embeddings (
          call_id TEXT PRIMARY KEY,
          model TEXT NOT NULL,
          vector_json TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _migrate_schema(conn: sqlite3.Connection) -> None:
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(calls)").fetchall()}

    # Older DBs may not have these columns yet.
    if "first_seen_at" not in cols:
        conn.execute("ALTER TABLE calls ADD COLUMN first_seen_at TEXT;")
    if "last_seen_at" not in cols:
        conn.execute("ALTER TABLE calls ADD COLUMN last_seen_at TEXT;")
    conn.commit()

    # Migrate older DBs that predate profiles/call_embeddings tables.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS profiles (
          id TEXT PRIMARY KEY,
          name TEXT,
          cv_text TEXT NOT NULL,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS call_embeddings (
          call_id TEXT PRIMARY KEY,
          model TEXT NOT NULL,
          vector_json TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


def upsert_calls(db_path: str, calls: list[dict]) -> int:
    if not calls:
        return 0
    conn = connect(db_path)
    try:
        cur = conn.cursor()
        cur.executemany(
            """
            INSERT INTO calls (
              id, source, title, summary, url, status, opened_on, deadline_on,
              deadline_text, max_funding_eur, geography, funder, programme,
              raw_json, first_seen_at, last_seen_at, updated_at
            ) VALUES (
              :id, :source, :title, :summary, :url, :status, :opened_on, :deadline_on,
              :deadline_text, :max_funding_eur, :geography, :funder, :programme,
              :raw_json, :first_seen_at, :last_seen_at, :updated_at
            )
            ON CONFLICT(id) DO UPDATE SET
              title=excluded.title,
              summary=excluded.summary,
              url=excluded.url,
              status=excluded.status,
              opened_on=excluded.opened_on,
              deadline_on=excluded.deadline_on,
              deadline_text=excluded.deadline_text,
              max_funding_eur=excluded.max_funding_eur,
              geography=excluded.geography,
              funder=excluded.funder,
              programme=excluded.programme,
              raw_json=excluded.raw_json,
              first_seen_at=COALESCE(first_seen_at, excluded.first_seen_at),
              last_seen_at=excluded.last_seen_at,
              updated_at=excluded.updated_at
            """,
            calls,
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def search_calls(
    db_path: str,
    q: str,
    sources: list[str] | None,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[int, list[dict]]:
    conn = connect(db_path)
    try:
        where = []
        params: dict[str, object] = {
            "limit": limit,
            "offset": offset,
        }

        if sources:
            placeholders = ",".join([f":src{i}" for i in range(len(sources))])
            where.append(f"calls.source IN ({placeholders})")
            for i, src in enumerate(sources):
                params[f"src{i}"] = src

        if status:
            where.append("calls.status = :status")
            params["status"] = status

        if q.strip():
            params["q"] = _fts_query(q)
            where_sql = " AND ".join(where)
            if where_sql:
                where_sql = " AND " + where_sql

            total = conn.execute(
                f"""
                SELECT COUNT(*) AS n
                FROM calls_fts
                JOIN calls ON calls_fts.rowid = calls.rowid
                WHERE calls_fts MATCH :q
                {where_sql}
                """,
                params,
            ).fetchone()["n"]

            rows = conn.execute(
                f"""
                SELECT
                  calls.*,
                  bm25(calls_fts) AS rank
                FROM calls_fts
                JOIN calls ON calls_fts.rowid = calls.rowid
                WHERE calls_fts MATCH :q
                {where_sql}
                ORDER BY rank, COALESCE(calls.deadline_on, '9999-12-31') ASC
                LIMIT :limit OFFSET :offset
                """,
                params,
            ).fetchall()
        else:
            where_sql = ""
            if where:
                where_sql = "WHERE " + " AND ".join(where)

            total = conn.execute(
                f"SELECT COUNT(*) AS n FROM calls {where_sql}",
                params,
            ).fetchone()["n"]
            rows = conn.execute(
                f"""
                SELECT calls.*
                FROM calls
                {where_sql}
                ORDER BY COALESCE(calls.deadline_on, '9999-12-31') ASC, calls.updated_at DESC
                LIMIT :limit OFFSET :offset
                """,
                params,
            ).fetchall()

        return int(total), [dict(r) for r in rows]
    finally:
        conn.close()


def _fts_query(user_input: str) -> str:
    tokens = []
    current = []
    for ch in user_input:
        if ch.isalnum() or ch in ("_", "-", "."):
            current.append(ch)
        else:
            if current:
                tokens.append("".join(current))
                current = []
    if current:
        tokens.append("".join(current))

    if not tokens:
        return "*"
    return " AND ".join([f'"{t}"' for t in tokens])


def upsert_profile(db_path: str, *, profile_id: str, name: str | None, cv_text: str, now_iso: str) -> None:
    conn = connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO profiles (id, name, cv_text, created_at, updated_at)
            VALUES (:id, :name, :cv_text, :created_at, :updated_at)
            ON CONFLICT(id) DO UPDATE SET
              name=excluded.name,
              cv_text=excluded.cv_text,
              updated_at=excluded.updated_at
            """,
            {
                "id": profile_id,
                "name": name,
                "cv_text": cv_text,
                "created_at": now_iso,
                "updated_at": now_iso,
            },
        )
        conn.commit()
    finally:
        conn.close()


def get_profile(db_path: str, *, profile_id: str) -> dict | None:
    conn = connect(db_path)
    try:
        row = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_profiles(db_path: str, *, limit: int = 50) -> list[dict]:
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT id, name, updated_at FROM profiles ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_candidate_calls(
    db_path: str,
    *,
    sources: list[str] | None,
    status: str | None,
    limit: int,
) -> list[dict]:
    conn = connect(db_path)
    try:
        where = []
        params: dict[str, object] = {"limit": limit}
        if sources:
            placeholders = ",".join([f":src{i}" for i in range(len(sources))])
            where.append(f"source IN ({placeholders})")
            for i, src in enumerate(sources):
                params[f"src{i}"] = src
        if status:
            where.append("status = :status")
            params["status"] = status
        else:
            where.append("(status IS NULL OR status IN ('open','forthcoming'))")

        where_sql = "WHERE " + " AND ".join(where) if where else ""
        rows = conn.execute(
            f"""
            SELECT *
            FROM calls
            {where_sql}
            ORDER BY
              CASE status WHEN 'open' THEN 0 WHEN 'forthcoming' THEN 1 ELSE 2 END,
              COALESCE(deadline_on, '9999-12-31') ASC,
              updated_at DESC
            LIMIT :limit
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_call_embeddings(db_path: str, *, model: str, call_ids: list[str]) -> dict[str, list[float]]:
    if not call_ids:
        return {}
    conn = connect(db_path)
    try:
        placeholders = ",".join(["?"] * len(call_ids))
        rows = conn.execute(
            f"SELECT call_id, vector_json FROM call_embeddings WHERE model = ? AND call_id IN ({placeholders})",
            (model, *call_ids),
        ).fetchall()
        out: dict[str, list[float]] = {}
        for r in rows:
            try:
                out[str(r["call_id"])] = [float(x) for x in json.loads(r["vector_json"])]
            except Exception:
                continue
        return out
    finally:
        conn.close()


def upsert_call_embeddings(db_path: str, *, model: str, vectors: dict[str, list[float]], now_iso: str) -> None:
    if not vectors:
        return
    conn = connect(db_path)
    try:
        conn.executemany(
            """
            INSERT INTO call_embeddings (call_id, model, vector_json, updated_at)
            VALUES (:call_id, :model, :vector_json, :updated_at)
            ON CONFLICT(call_id) DO UPDATE SET
              model=excluded.model,
              vector_json=excluded.vector_json,
              updated_at=excluded.updated_at
            """,
            [
                {
                    "call_id": call_id,
                    "model": model,
                    "vector_json": json.dumps(vec, ensure_ascii=False),
                    "updated_at": now_iso,
                }
                for call_id, vec in vectors.items()
            ],
        )
        conn.commit()
    finally:
        conn.close()
