"""Reference solution for Harbor task #16922 (游戏后端 · 跨模块功能演进).

Game-backend party / dungeon workflow backed by a single SQLite database: player registry,
party lifecycle, timed invitations, ready checks, dungeon runs with rewards and level-ups,
loot claims, kick/leave leadership transfer and player/party summaries.
"""
from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

ACCEPT_WINDOW_SEC = 60
DIFFICULTIES = ("NORMAL", "HEROIC")
DUNGEONS: dict[str, dict[str, int]] = {
    "goblin_cave": {"min_players": 2, "max_players": 4, "base_gold": 203, "base_xp": 60, "par_sec": 600},
    "ice_keep": {"min_players": 3, "max_players": 5, "base_gold": 353, "base_xp": 100, "par_sec": 900},
    "dragon_lair": {"min_players": 4, "max_players": 5, "base_gold": 603, "base_xp": 180, "par_sec": 1200},
}
PARTY_STATUSES = ("FORMING", "IN_RUN", "DISBANDED")
INVITE_STATUSES = ("PENDING", "ACCEPTED", "EXPIRED")
RUN_STATUSES = ("IN_PROGRESS", "COMPLETED")
ROLES = ("LEADER", "MEMBER")

SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
    player_id TEXT PRIMARY KEY,
    name TEXT NOT NULL CHECK(length(name) > 0),
    level INTEGER NOT NULL DEFAULT 1 CHECK(level >= 1),
    xp INTEGER NOT NULL DEFAULT 0 CHECK(xp >= 0),
    gold INTEGER NOT NULL DEFAULT 0 CHECK(gold >= 0),
    reputation INTEGER NOT NULL DEFAULT 0 CHECK(reputation >= 0)
);
CREATE TABLE IF NOT EXISTS parties (
    party_id TEXT PRIMARY KEY,
    leader_id TEXT NOT NULL,
    dungeon TEXT NOT NULL CHECK(dungeon IN ('goblin_cave', 'ice_keep', 'dragon_lair')),
    size_limit INTEGER NOT NULL CHECK(size_limit >= 1),
    status TEXT NOT NULL CHECK(status IN ('FORMING', 'IN_RUN', 'DISBANDED'))
);
CREATE TABLE IF NOT EXISTS party_members (
    party_id TEXT NOT NULL,
    player_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('LEADER', 'MEMBER')),
    ready INTEGER NOT NULL DEFAULT 0 CHECK(ready IN (0, 1)),
    joined_at REAL NOT NULL,
    PRIMARY KEY (party_id, player_id)
);
CREATE TABLE IF NOT EXISTS invitations (
    party_id TEXT NOT NULL,
    player_id TEXT NOT NULL,
    invited_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('PENDING', 'ACCEPTED', 'EXPIRED')),
    PRIMARY KEY (party_id, player_id)
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    party_id TEXT NOT NULL,
    dungeon TEXT NOT NULL,
    difficulty TEXT NOT NULL CHECK(difficulty IN ('NORMAL', 'HEROIC')),
    status TEXT NOT NULL CHECK(status IN ('IN_PROGRESS', 'COMPLETED')),
    started_at REAL NOT NULL,
    ended_at REAL,
    member_count INTEGER NOT NULL CHECK(member_count >= 1),
    reward_gold_each INTEGER NOT NULL DEFAULT 0,
    reward_xp_each INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS run_members (
    run_id TEXT NOT NULL,
    player_id TEXT NOT NULL,
    PRIMARY KEY (run_id, player_id)
);
CREATE TABLE IF NOT EXISTS loot (
    loot_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    item TEXT NOT NULL CHECK(length(item) > 0),
    qty INTEGER NOT NULL CHECK(qty >= 1)
);
CREATE TABLE IF NOT EXISTS loot_claims (
    loot_id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL,
    claimed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS inventory (
    player_id TEXT NOT NULL,
    item TEXT NOT NULL,
    qty INTEGER NOT NULL DEFAULT 0 CHECK(qty >= 0),
    PRIMARY KEY (player_id, item)
);
CREATE INDEX IF NOT EXISTS idx_party_members_player ON party_members (player_id);
CREATE INDEX IF NOT EXISTS idx_invitations_player ON invitations (player_id, status);
CREATE INDEX IF NOT EXISTS idx_runs_party ON runs (party_id, status);
CREATE INDEX IF NOT EXISTS idx_run_members_player ON run_members (player_id);
CREATE INDEX IF NOT EXISTS idx_loot_run ON loot (run_id);
CREATE INDEX IF NOT EXISTS idx_loot_claims_player ON loot_claims (player_id);
CREATE INDEX IF NOT EXISTS idx_inventory_player ON inventory (player_id);
"""


class UnknownPlayer(Exception):
    pass


class DuplicatePlayer(Exception):
    pass


class UnknownParty(Exception):
    pass


class DuplicateParty(Exception):
    pass


class InvalidDungeon(Exception):
    pass


class InvalidPartySize(Exception):
    pass


class PartyStateError(Exception):
    pass


class AlreadyMember(Exception):
    pass


class PartyFull(Exception):
    pass


class DuplicateInvite(Exception):
    pass


class InviteNotFound(Exception):
    pass


class InvalidInvite(Exception):
    pass


class InviteExpired(Exception):
    pass


class UnknownMember(Exception):
    pass


class NotEnoughMembers(Exception):
    pass


class NotAllReady(Exception):
    pass


class DuplicateRun(Exception):
    pass


class UnknownRun(Exception):
    pass


class RunStateError(Exception):
    pass


class InvalidDifficulty(Exception):
    pass


class DuplicateLoot(Exception):
    pass


class UnknownLoot(Exception):
    pass


class DuplicateClaim(Exception):
    pass


class NotLeader(Exception):
    pass


class CannotKickLeader(Exception):
    pass


def _require_id(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _require_now(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("now must be a finite number")
    try:
        real = float(value)
    except OverflowError as exc:
        raise ValueError("now must be a finite number") from exc
    if not math.isfinite(real):
        raise ValueError("now must be a finite number")
    return real


def _require_qty(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("qty must be an integer >= 1")
    return int(value)


@contextmanager
def _atomic(conn: sqlite3.Connection) -> Iterator[None]:
    conn.execute("SAVEPOINT party_workflow")
    try:
        yield
        conn.execute("RELEASE SAVEPOINT party_workflow")
        conn.commit()
    except Exception:
        conn.execute("ROLLBACK TO SAVEPOINT party_workflow")
        conn.execute("RELEASE SAVEPOINT party_workflow")
        raise


def init_db(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.commit()


def _player(conn: sqlite3.Connection, player_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT player_id, name, level, xp, gold, reputation FROM players WHERE player_id = ?",
        (player_id,),
    ).fetchone()
    if row is None:
        raise UnknownPlayer(player_id)
    return row


def _party(conn: sqlite3.Connection, party_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT party_id, leader_id, dungeon, size_limit, status FROM parties WHERE party_id = ?",
        (party_id,),
    ).fetchone()
    if row is None:
        raise UnknownParty(party_id)
    return row


def _members(conn: sqlite3.Connection, party_id: str) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT party_id, player_id, role, ready, joined_at FROM party_members "
            "WHERE party_id = ? ORDER BY joined_at, player_id",
            (party_id,),
        ).fetchall()
    )


def _member(conn: sqlite3.Connection, party_id: str, player_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT party_id, player_id, role, ready, joined_at FROM party_members "
        "WHERE party_id = ? AND player_id = ?",
        (party_id, player_id),
    ).fetchone()


def _run(conn: sqlite3.Connection, run_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT run_id, party_id, dungeon, difficulty, status, started_at, ended_at, member_count, "
        "reward_gold_each, reward_xp_each FROM runs WHERE run_id = ?",
        (run_id,),
    ).fetchone()
    if row is None:
        raise UnknownRun(run_id)
    return row


def _run_participants(conn: sqlite3.Connection, run_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT player_id FROM run_members WHERE run_id = ? ORDER BY player_id", (run_id,)
    ).fetchall()
    return [str(r["player_id"]) for r in rows]


def register_player(conn: sqlite3.Connection, player_id: str, name: str, now: float) -> None:
    _require_id(player_id, "player_id")
    _require_id(name, "name")
    _require_now(now)
    if conn.execute("SELECT 1 FROM players WHERE player_id = ?", (player_id,)).fetchone() is not None:
        raise DuplicatePlayer(player_id)
    with _atomic(conn):
        conn.execute(
            "INSERT INTO players (player_id, name, level, xp, gold, reputation) VALUES (?, ?, 1, 0, 0, 0)",
            (player_id, name),
        )


def create_party(
    conn: sqlite3.Connection, party_id: str, leader_id: str, dungeon: str, size_limit: int, now: float
) -> None:
    _require_id(party_id, "party_id")
    _require_id(leader_id, "leader_id")
    now_f = _require_now(now)
    _player(conn, leader_id)
    if not isinstance(dungeon, str) or dungeon not in DUNGEONS:
        raise InvalidDungeon(dungeon)
    spec = DUNGEONS[dungeon]
    if (
        isinstance(size_limit, bool)
        or not isinstance(size_limit, int)
        or size_limit < spec["min_players"]
        or size_limit > spec["max_players"]
    ):
        raise InvalidPartySize(str(size_limit))
    if conn.execute("SELECT 1 FROM parties WHERE party_id = ?", (party_id,)).fetchone() is not None:
        raise DuplicateParty(party_id)
    with _atomic(conn):
        conn.execute(
            "INSERT INTO parties (party_id, leader_id, dungeon, size_limit, status) VALUES (?, ?, ?, ?, 'FORMING')",
            (party_id, leader_id, dungeon, size_limit),
        )
        conn.execute(
            "INSERT INTO party_members (party_id, player_id, role, ready, joined_at) VALUES (?, ?, 'LEADER', 0, ?)",
            (party_id, leader_id, now_f),
        )


def invite_member(conn: sqlite3.Connection, party_id: str, player_id: str, now: float) -> None:
    _require_id(party_id, "party_id")
    _require_id(player_id, "player_id")
    now_f = _require_now(now)
    party = _party(conn, party_id)
    _player(conn, player_id)
    if party["status"] != "FORMING":
        raise PartyStateError(str(party["status"]))
    if _member(conn, party_id, player_id) is not None:
        raise AlreadyMember(player_id)
    if len(_members(conn, party_id)) >= int(party["size_limit"]):
        raise PartyFull(party_id)
    existing = conn.execute(
        "SELECT status FROM invitations WHERE party_id = ? AND player_id = ?", (party_id, player_id)
    ).fetchone()
    if existing is not None and existing["status"] == "PENDING":
        raise DuplicateInvite(player_id)
    expires_at = now_f + ACCEPT_WINDOW_SEC
    with _atomic(conn):
        conn.execute(
            "INSERT INTO invitations (party_id, player_id, invited_at, expires_at, status) "
            "VALUES (?, ?, ?, ?, 'PENDING') "
            "ON CONFLICT(party_id, player_id) DO UPDATE SET "
            "invited_at = excluded.invited_at, expires_at = excluded.expires_at, status = 'PENDING'",
            (party_id, player_id, now_f, expires_at),
        )


def accept_invite(conn: sqlite3.Connection, party_id: str, player_id: str, now: float) -> int:
    _require_id(party_id, "party_id")
    _require_id(player_id, "player_id")
    now_f = _require_now(now)
    inv = conn.execute(
        "SELECT party_id, player_id, invited_at, expires_at, status FROM invitations "
        "WHERE party_id = ? AND player_id = ?",
        (party_id, player_id),
    ).fetchone()
    if inv is None:
        raise InviteNotFound(player_id)
    if inv["status"] != "PENDING":
        raise InvalidInvite(str(inv["status"]))
    if now_f > float(inv["expires_at"]):
        with _atomic(conn):
            conn.execute(
                "UPDATE invitations SET status = 'EXPIRED' WHERE party_id = ? AND player_id = ? AND status = 'PENDING'",
                (party_id, player_id),
            )
        raise InviteExpired(player_id)
    party = _party(conn, party_id)
    if party["status"] != "FORMING":
        raise PartyStateError(str(party["status"]))
    if len(_members(conn, party_id)) >= int(party["size_limit"]):
        raise PartyFull(party_id)
    with _atomic(conn):
        cur = conn.execute(
            "UPDATE invitations SET status = 'ACCEPTED' WHERE party_id = ? AND player_id = ? AND status = 'PENDING'",
            (party_id, player_id),
        )
        if cur.rowcount != 1:
            raise InvalidInvite("invitation is no longer pending")
        conn.execute(
            "INSERT INTO party_members (party_id, player_id, role, ready, joined_at) VALUES (?, ?, 'MEMBER', 0, ?)",
            (party_id, player_id, now_f),
        )
        count = len(_members(conn, party_id))
    return count


def set_ready(conn: sqlite3.Connection, party_id: str, player_id: str, now: float) -> dict[str, int]:
    _require_id(party_id, "party_id")
    _require_id(player_id, "player_id")
    _require_now(now)
    party = _party(conn, party_id)
    if party["status"] != "FORMING":
        raise PartyStateError(str(party["status"]))
    if _member(conn, party_id, player_id) is None:
        raise UnknownMember(player_id)
    with _atomic(conn):
        conn.execute(
            "UPDATE party_members SET ready = 1 WHERE party_id = ? AND player_id = ?", (party_id, player_id)
        )
    rows = _members(conn, party_id)
    return {"ready": sum(int(r["ready"]) for r in rows), "total": len(rows)}


def start_run(conn: sqlite3.Connection, run_id: str, party_id: str, difficulty: str, now: float) -> str:
    _require_id(run_id, "run_id")
    _require_id(party_id, "party_id")
    now_f = _require_now(now)
    party = _party(conn, party_id)
    if not isinstance(difficulty, str) or difficulty not in DIFFICULTIES:
        raise InvalidDifficulty(difficulty)
    if party["status"] != "FORMING":
        raise PartyStateError(str(party["status"]))
    rows = _members(conn, party_id)
    spec = DUNGEONS[str(party["dungeon"])]
    if len(rows) < spec["min_players"]:
        raise NotEnoughMembers(party_id)
    if any(int(r["ready"]) == 0 for r in rows):
        raise NotAllReady(party_id)
    if conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone() is not None:
        raise DuplicateRun(run_id)
    with _atomic(conn):
        conn.execute(
            "INSERT INTO runs (run_id, party_id, dungeon, difficulty, status, started_at, member_count) "
            "VALUES (?, ?, ?, ?, 'IN_PROGRESS', ?, ?)",
            (run_id, party_id, str(party["dungeon"]), difficulty, now_f, len(rows)),
        )
        for r in rows:
            conn.execute("INSERT INTO run_members (run_id, player_id) VALUES (?, ?)", (run_id, str(r["player_id"])))
        cur = conn.execute(
            "UPDATE parties SET status = 'IN_RUN' WHERE party_id = ? AND status = 'FORMING'", (party_id,)
        )
        if cur.rowcount != 1:
            raise PartyStateError("party is no longer FORMING")
    return run_id


def complete_run(conn: sqlite3.Connection, run_id: str, now: float) -> dict[str, Any]:
    _require_id(run_id, "run_id")
    now_f = _require_now(now)
    run = _run(conn, run_id)
    if run["status"] != "IN_PROGRESS":
        raise RunStateError(str(run["status"]))
    started_at = float(run["started_at"])
    if now_f < started_at:
        raise ValueError("now must not precede started_at")
    duration_sec = int(now_f - started_at)
    spec = DUNGEONS[str(run["dungeon"])]
    participants = _run_participants(conn, run_id)
    count = len(participants)
    mult_bp = 20000 if run["difficulty"] == "HEROIC" else 10000
    total_gold = (spec["base_gold"] * mult_bp + 5000) // 10000
    if duration_sec <= spec["par_sec"]:
        total_gold = (total_gold * 120 + 50) // 100
    xp_each = ((spec["base_xp"] + 10 * count) * mult_bp + 5000) // 10000
    gold_each = total_gold // count
    leader_id = str(_party(conn, str(run["party_id"]))["leader_id"])
    levels_gained: dict[str, int] = {}
    with _atomic(conn):
        for pid in participants:
            row = _player(conn, pid)
            level = int(row["level"])
            xp = int(row["xp"]) + xp_each
            gained = 0
            while xp >= level * 100:
                xp -= level * 100
                level += 1
                gained += 1
            rep_gain = 2 if pid == leader_id else 1
            conn.execute(
                "UPDATE players SET level = ?, xp = ?, gold = gold + ?, reputation = reputation + ? "
                "WHERE player_id = ?",
                (level, xp, gold_each, rep_gain, pid),
            )
            levels_gained[pid] = gained
        cur = conn.execute(
            "UPDATE runs SET status = 'COMPLETED', ended_at = ?, reward_gold_each = ?, reward_xp_each = ? "
            "WHERE run_id = ? AND status = 'IN_PROGRESS'",
            (now_f, gold_each, xp_each, run_id),
        )
        if cur.rowcount != 1:
            raise RunStateError("run is no longer IN_PROGRESS")
        conn.execute(
            "UPDATE parties SET status = 'FORMING' WHERE party_id = ? AND status = 'IN_RUN'",
            (str(run["party_id"]),),
        )
        conn.execute("UPDATE party_members SET ready = 0 WHERE party_id = ?", (str(run["party_id"]),))
    return {
        "run_id": run_id,
        "duration_sec": duration_sec,
        "total_gold": total_gold,
        "gold_each": gold_each,
        "xp_each": xp_each,
        "levels_gained": levels_gained,
    }


def add_loot(conn: sqlite3.Connection, loot_id: str, run_id: str, item: str, qty: int, now: float) -> None:
    _require_id(loot_id, "loot_id")
    _require_id(run_id, "run_id")
    _require_id(item, "item")
    _require_qty(qty)
    _require_now(now)
    run = _run(conn, run_id)
    if run["status"] != "COMPLETED":
        raise RunStateError(str(run["status"]))
    if conn.execute("SELECT 1 FROM loot WHERE loot_id = ?", (loot_id,)).fetchone() is not None:
        raise DuplicateLoot(loot_id)
    with _atomic(conn):
        conn.execute(
            "INSERT INTO loot (loot_id, run_id, item, qty) VALUES (?, ?, ?, ?)", (loot_id, run_id, item, qty)
        )


def claim_loot(conn: sqlite3.Connection, loot_id: str, player_id: str, now: float) -> dict[str, Any]:
    _require_id(loot_id, "loot_id")
    _require_id(player_id, "player_id")
    now_f = _require_now(now)
    loot = conn.execute(
        "SELECT loot_id, run_id, item, qty FROM loot WHERE loot_id = ?", (loot_id,)
    ).fetchone()
    if loot is None:
        raise UnknownLoot(loot_id)
    run = _run(conn, str(loot["run_id"]))
    if run["status"] != "COMPLETED":
        raise RunStateError(str(run["status"]))
    if player_id not in _run_participants(conn, str(loot["run_id"])):
        raise UnknownMember(player_id)
    if conn.execute("SELECT 1 FROM loot_claims WHERE loot_id = ?", (loot_id,)).fetchone() is not None:
        raise DuplicateClaim(loot_id)
    qty = int(loot["qty"])
    with _atomic(conn):
        conn.execute(
            "INSERT INTO loot_claims (loot_id, player_id, claimed_at) VALUES (?, ?, ?)",
            (loot_id, player_id, now_f),
        )
        conn.execute(
            "INSERT INTO inventory (player_id, item, qty) VALUES (?, ?, ?) "
            "ON CONFLICT(player_id, item) DO UPDATE SET qty = qty + excluded.qty",
            (player_id, str(loot["item"]), qty),
        )
    return {"loot_id": loot_id, "player_id": player_id, "item": str(loot["item"]), "qty": qty}


def kick_member(conn: sqlite3.Connection, party_id: str, leader_id: str, player_id: str, now: float) -> int:
    _require_id(party_id, "party_id")
    _require_id(leader_id, "leader_id")
    _require_id(player_id, "player_id")
    _require_now(now)
    party = _party(conn, party_id)
    if party["leader_id"] != leader_id:
        raise NotLeader(leader_id)
    if party["status"] != "FORMING":
        raise PartyStateError(str(party["status"]))
    if player_id == leader_id:
        raise CannotKickLeader(player_id)
    if _member(conn, party_id, player_id) is None:
        raise UnknownMember(player_id)
    with _atomic(conn):
        cur = conn.execute(
            "DELETE FROM party_members WHERE party_id = ? AND player_id = ?", (party_id, player_id)
        )
        if cur.rowcount != 1:
            raise UnknownMember(player_id)
    return len(_members(conn, party_id))


def leave_party(conn: sqlite3.Connection, party_id: str, player_id: str, now: float) -> str:
    _require_id(party_id, "party_id")
    _require_id(player_id, "player_id")
    _require_now(now)
    party = _party(conn, party_id)
    if party["status"] != "FORMING":
        raise PartyStateError(str(party["status"]))
    if _member(conn, party_id, player_id) is None:
        raise UnknownMember(player_id)
    new_leader = ""
    with _atomic(conn):
        conn.execute("DELETE FROM party_members WHERE party_id = ? AND player_id = ?", (party_id, player_id))
        remaining = _members(conn, party_id)
        if not remaining:
            conn.execute("UPDATE parties SET status = 'DISBANDED' WHERE party_id = ?", (party_id,))
        elif party["leader_id"] == player_id:
            new_leader = str(remaining[0]["player_id"])
            conn.execute("UPDATE parties SET leader_id = ? WHERE party_id = ?", (new_leader, party_id))
            conn.execute(
                "UPDATE party_members SET role = 'LEADER' WHERE party_id = ? AND player_id = ?",
                (party_id, new_leader),
            )
        else:
            new_leader = str(party["leader_id"])
    return new_leader


def player_summary(conn: sqlite3.Connection, player_id: str) -> dict[str, Any]:
    _require_id(player_id, "player_id")
    row = _player(conn, player_id)
    runs_completed = conn.execute(
        "SELECT COUNT(*) AS c FROM runs r JOIN run_members rm ON r.run_id = rm.run_id "
        "WHERE rm.player_id = ? AND r.status = 'COMPLETED'",
        (player_id,),
    ).fetchone()
    items = conn.execute(
        "SELECT COALESCE(SUM(qty), 0) AS q FROM inventory WHERE player_id = ?", (player_id,)
    ).fetchone()
    return {
        "player_id": player_id,
        "name": str(row["name"]),
        "level": int(row["level"]),
        "xp": int(row["xp"]),
        "gold": int(row["gold"]),
        "reputation": int(row["reputation"]),
        "runs_completed": int(runs_completed["c"]),
        "items": int(items["q"]),
    }


def party_summary(conn: sqlite3.Connection, party_id: str) -> dict[str, Any]:
    _require_id(party_id, "party_id")
    party = _party(conn, party_id)
    members = []
    for m in _members(conn, party_id):
        p = _player(conn, str(m["player_id"]))
        members.append(
            {
                "player_id": str(m["player_id"]),
                "role": str(m["role"]),
                "ready": bool(m["ready"]),
                "level": int(p["level"]),
            }
        )
    return {
        "party_id": party_id,
        "leader_id": str(party["leader_id"]),
        "dungeon": str(party["dungeon"]),
        "size_limit": int(party["size_limit"]),
        "status": str(party["status"]),
        "members": members,
    }
