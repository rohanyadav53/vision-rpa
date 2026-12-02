"""SQLite store for recorded locators and the heals waiting for review."""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

SCHEMA = """
CREATE TABLE IF NOT EXISTS locators (
    key TEXT PRIMARY KEY,
    original_selector TEXT NOT NULL,
    active_selector TEXT NOT NULL,
    fingerprint TEXT,
    crop BLOB,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS heals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    run_id TEXT,
    created_at REAL NOT NULL,
    old_selector TEXT NOT NULL,
    new_selector TEXT,
    tier TEXT NOT NULL,
    score REAL,
    margin REAL,
    verified INTEGER,
    status TEXT NOT NULL,
    evidence TEXT,
    new_fingerprint TEXT,
    new_crop BLOB
);
"""

STATUSES = ("pending", "approved", "rejected")


@dataclass
class LocatorRecord:
    key: str
    original_selector: str
    active_selector: str
    fingerprint: Optional[Dict[str, Any]]
    crop: Optional[bytes]
    updated_at: float


@dataclass
class HealRecord:
    id: int
    key: str
    run_id: Optional[str]
    created_at: float
    old_selector: str
    new_selector: Optional[str]
    tier: str
    score: Optional[float]
    margin: Optional[float]
    verified: Optional[bool]
    status: str
    evidence: Dict[str, Any]


class LocatorStore:
    def __init__(self, path: Union[str, Path] = ".vrpa/locators.db"):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # -- locators -----------------------------------------------------------
    def get(self, key: str) -> Optional[LocatorRecord]:
        row = self.db.execute("SELECT * FROM locators WHERE key = ?", (key,)).fetchone()
        if not row:
            return None
        return LocatorRecord(
            key=row["key"],
            original_selector=row["original_selector"],
            active_selector=row["active_selector"],
            fingerprint=json.loads(row["fingerprint"]) if row["fingerprint"] else None,
            crop=row["crop"],
            updated_at=row["updated_at"],
        )

    def put_baseline(self, key: str, selector: str, fingerprint: Dict[str, Any], crop: Optional[bytes]) -> None:
        now = time.time()
        self.db.execute(
            """INSERT INTO locators (key, original_selector, active_selector, fingerprint, crop, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET original_selector = excluded.original_selector,
                   active_selector = excluded.active_selector, fingerprint = excluded.fingerprint,
                   crop = excluded.crop, updated_at = excluded.updated_at""",
            (key, selector, selector, json.dumps(fingerprint), crop, now, now),
        )
        self.db.commit()

    def delete(self, key: str) -> None:
        self.db.execute("DELETE FROM locators WHERE key = ?", (key,))
        self.db.commit()

    def keys(self) -> List[str]:
        return [r[0] for r in self.db.execute("SELECT key FROM locators ORDER BY key")]

    # -- heals --------------------------------------------------------------
    def record_heal(
        self,
        key: str,
        old_selector: str,
        new_selector: Optional[str],
        tier: str,
        score: Optional[float],
        margin: Optional[float],
        verified: Optional[bool],
        status: str,
        evidence: Dict[str, Any],
        new_fingerprint: Optional[Dict[str, Any]],
        new_crop: Optional[bytes],
        run_id: Optional[str] = None,
    ) -> int:
        assert status in STATUSES, status
        cur = self.db.execute(
            """INSERT INTO heals (key, run_id, created_at, old_selector, new_selector, tier, score, margin,
                                  verified, status, evidence, new_fingerprint, new_crop)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (key, run_id, time.time(), old_selector, new_selector, tier, score, margin,
             None if verified is None else int(verified), status, json.dumps(evidence),
             json.dumps(new_fingerprint) if new_fingerprint else None, new_crop),
        )
        self.db.commit()
        heal_id = int(cur.lastrowid)
        if status == "approved":
            self._apply(heal_id)
        return heal_id

    def heals(self, status: Optional[str] = None, key: Optional[str] = None) -> List[HealRecord]:
        sql = "SELECT * FROM heals WHERE 1=1"
        args: List[Any] = []
        if status:
            sql += " AND status = ?"
            args.append(status)
        if key:
            sql += " AND key = ?"
            args.append(key)
        sql += " ORDER BY id"
        return [self._heal(r) for r in self.db.execute(sql, args)]

    def get_heal(self, heal_id: int) -> Optional[HealRecord]:
        row = self.db.execute("SELECT * FROM heals WHERE id = ?", (heal_id,)).fetchone()
        return self._heal(row) if row else None

    def approve(self, heal_id: int) -> None:
        heal = self.get_heal(heal_id)
        if heal is None:
            raise KeyError(f"no heal #{heal_id}")
        if not heal.new_selector:
            raise ValueError(f"heal #{heal_id} found the element but no unique selector for it; fix the test by hand")
        self.db.execute("UPDATE heals SET status = 'approved' WHERE id = ?", (heal_id,))
        self.db.commit()
        self._apply(heal_id)

    def reject(self, heal_id: int) -> None:
        self.db.execute("UPDATE heals SET status = 'rejected' WHERE id = ?", (heal_id,))
        self.db.commit()

    def _apply(self, heal_id: int) -> None:
        row = self.db.execute("SELECT * FROM heals WHERE id = ?", (heal_id,)).fetchone()
        if not row["new_selector"]:
            return
        self.db.execute(
            """UPDATE locators SET active_selector = ?, fingerprint = COALESCE(?, fingerprint),
                   crop = COALESCE(?, crop), updated_at = ? WHERE key = ?""",
            (row["new_selector"], row["new_fingerprint"], row["new_crop"], time.time(), row["key"]),
        )
        self.db.commit()

    @staticmethod
    def _heal(row: sqlite3.Row) -> HealRecord:
        return HealRecord(
            id=row["id"], key=row["key"], run_id=row["run_id"], created_at=row["created_at"],
            old_selector=row["old_selector"], new_selector=row["new_selector"], tier=row["tier"],
            score=row["score"], margin=row["margin"],
            verified=None if row["verified"] is None else bool(row["verified"]),
            status=row["status"], evidence=json.loads(row["evidence"] or "{}"),
        )

    def copy_to(self, path: Union[str, Path]) -> "LocatorStore":
        self.db.commit()
        dest = sqlite3.connect(str(path))
        self.db.backup(dest)
        dest.close()
        return LocatorStore(path)
