"""Grading tests for Harbor task #16922 (游戏后端 · 跨模块功能演进).

Package-level checks cover AC1/AC3/AC4/AC5/AC6; behavioural checks cover every public
constant, exception, table column, index, validation order, boundary and transaction rule
stated in instruction.md.
"""
from __future__ import annotations

import ast
import importlib
import inspect
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

TASK_ROOT = Path(__file__).resolve().parents[1]
WORKDIR = Path(os.environ.get("HARBOR_WORKDIR", TASK_ROOT / "solution")).resolve()
if str(WORKDIR) not in sys.path:
    sys.path.insert(0, str(WORKDIR))

gp: Any = importlib.import_module("app.game_party_workflow")

REQUIRED_FILES = (
    "task.yaml", "instruction.md", "milestones.json", "README.md", "pyproject.toml", "LICENSE",
    "starter/app/__init__.py", "starter/app/game_party_workflow.py",
    "solution/solve.sh", "solution/app/__init__.py", "solution/app/game_party_workflow.py",
    "tests/test_outputs.py", "scripts/run.sh", "scripts/validate_structure.py",
    "scripts/mutation_check.py", "scripts/run_milestones.py",
    "environment/README.md", "environment/requirements-dev.txt", "environment/check_env.py",
    "docs/SOURCES.md", "docs/PROVENANCE.md", "docs/audit_record.json", "docs/mutation_report.json",
    "docs/run-telemetry.jsonl", "docs/test-results.txt", "docs/dag.md",
    "docs/model-trial.md", "docs/anti-cheat-audit.md",
    ".github/workflows/ci.yml", ".gitignore",
)
TELEMETRY_FIELDS = ("milestone_id", "timestamp", "started_at", "finished_at",
                    "wait_ms", "tokens_in", "tokens_out", "agent_turns")
EXCEPTION_NAMES = (
    "UnknownPlayer", "DuplicatePlayer", "UnknownParty", "DuplicateParty", "InvalidDungeon",
    "InvalidPartySize", "PartyStateError", "AlreadyMember", "PartyFull", "DuplicateInvite",
    "InviteNotFound", "InvalidInvite", "InviteExpired", "UnknownMember", "NotEnoughMembers",
    "NotAllReady", "DuplicateRun", "UnknownRun", "RunStateError", "InvalidDifficulty",
    "DuplicateLoot", "UnknownLoot", "DuplicateClaim", "NotLeader", "CannotKickLeader",
)
FUNCTION_PARAMS = {
    "init_db": ["conn"],
    "register_player": ["conn", "player_id", "name", "now"],
    "create_party": ["conn", "party_id", "leader_id", "dungeon", "size_limit", "now"],
    "invite_member": ["conn", "party_id", "player_id", "now"],
    "accept_invite": ["conn", "party_id", "player_id", "now"],
    "set_ready": ["conn", "party_id", "player_id", "now"],
    "start_run": ["conn", "run_id", "party_id", "difficulty", "now"],
    "complete_run": ["conn", "run_id", "now"],
    "add_loot": ["conn", "loot_id", "run_id", "item", "qty", "now"],
    "claim_loot": ["conn", "loot_id", "player_id", "now"],
    "kick_member": ["conn", "party_id", "leader_id", "player_id", "now"],
    "leave_party": ["conn", "party_id", "player_id", "now"],
    "player_summary": ["conn", "player_id"],
    "party_summary": ["conn", "party_id"],
}
PUBLIC_SYMBOLS = (
    "ACCEPT_WINDOW_SEC", "DIFFICULTIES", "DUNGEONS", "PARTY_STATUSES", "INVITE_STATUSES",
    "RUN_STATUSES", "ROLES", "goblin_cave", "ice_keep", "dragon_lair",
    *EXCEPTION_NAMES,
    *FUNCTION_PARAMS.keys(),
    "players", "parties", "party_members", "invitations", "runs", "run_members", "loot",
    "loot_claims", "inventory",
    "player_id", "name", "level", "xp", "gold", "reputation", "party_id", "leader_id",
    "dungeon", "size_limit", "status", "role", "ready", "joined_at", "invited_at", "expires_at",
    "run_id", "difficulty", "started_at", "ended_at", "member_count", "reward_gold_each",
    "reward_xp_each", "loot_id", "item", "qty", "claimed_at",
    "FORMING", "IN_RUN", "DISBANDED", "PENDING", "ACCEPTED", "EXPIRED", "IN_PROGRESS",
    "COMPLETED", "NORMAL", "HEROIC", "LEADER", "MEMBER",
    "total_gold", "gold_each", "xp_each", "levels_gained", "runs_completed", "duration_sec",
    "(base_gold*mult+5000)//10000", "(total_gold*120+50)//100", "while xp >= level * 100",
    "isinstance(value, bool)", "math.isfinite", "SAVEPOINT", "ROLLBACK TO SAVEPOINT",
    "RELEASE SAVEPOINT", "CHECK(level >= 1)", "CHECK(reputation >= 0)",
    "CHECK(difficulty IN ('NORMAL', 'HEROIC'))", "idx_party_members_player", "idx_runs_party",
    "idx_inventory_player", "loot_claims", "run_members",
)
INSTRUCTION_PHRASES = ("Python 3.12", "HARBOR_WORKDIR", "SQLite", "sqlite3", "参数化", "幂等",
                       "无网络", "回滚", "SAVEPOINT")
FORBIDDEN_IMPORTS = {"socket", "urllib", "http", "requests", "httpx", "ftplib", "smtplib"}
NON_DETERMINISTIC_IMPORTS = {"time", "datetime", "random", "secrets", "uuid"}
FIXTURE_LITERALS = (
    "leader-1", "tank-1", "healer-1", "dps-1", "dps-2", "outsider-1", "ghost-9",
    "party-a", "party-b", "party-x", "run-a", "run-b", "run-x",
    "loot-a", "loot-b", "loot-c", "loot-x", "loot-z", "item-sword", "item-shield",
)
GATE_RUN = os.environ.get("HARBOR_GATE_RUN") == "1"
BOOTSTRAP = os.environ.get("HARBOR_TELEMETRY_BOOTSTRAP") == "1"
MUTATION_RUN = os.environ.get("HARBOR_MUTATION_RUN") == "1"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("network is disabled for this Harbor task")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)


class _ZeroRowCursor:
    rowcount = 0

    def fetchone(self) -> None:
        return None

    def fetchall(self) -> list[Any]:
        return []


class _RaceConnection:
    """Proxy connection: one targeted UPDATE reports rowcount 0 (simulates a lost race)."""

    def __init__(self, inner: sqlite3.Connection, needle: str) -> None:
        self._inner = inner
        self.needle = needle
        self.intercepted = 0

    def execute(self, sql: str, params: Any = ()) -> Any:
        if self.needle in sql:
            self.intercepted += 1
            return _ZeroRowCursor()
        return self._inner.execute(sql, params)

    def commit(self) -> None:
        self._inner.commit()

    def rollback(self) -> None:
        self._inner.rollback()


def _fresh() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    gp.init_db(conn)
    return conn


def _world(conn: sqlite3.Connection) -> None:
    for pid in ("leader-1", "tank-1", "healer-1", "dps-1", "dps-2", "outsider-1"):
        gp.register_player(conn, pid, pid, 0.0)


def _completed_run(
    conn: sqlite3.Connection,
    party_id: str = "party-a",
    run_id: str = "run-a",
    dungeon: str = "dragon_lair",
    size_limit: int = 4,
    difficulty: str = "HEROIC",
    members: tuple[str, ...] = ("tank-1", "healer-1", "dps-1"),
    start: float = 100.0,
    end: float = 1300.0,
) -> dict[str, Any]:
    gp.create_party(conn, party_id, "leader-1", dungeon, size_limit, 0.0)
    t = start
    for pid in members:
        gp.invite_member(conn, party_id, pid, t)
        gp.accept_invite(conn, party_id, pid, t + 1.0)
        t += 2.0
    for pid in ("leader-1", *members):
        gp.set_ready(conn, party_id, pid, start + 30.0)
    gp.start_run(conn, run_id, party_id, difficulty, start + 40.0)
    out: dict[str, Any] = gp.complete_run(conn, run_id, end)
    return out


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


# -- package-level checks (AC1 / AC3 / AC4 / AC5 / AC6) ----------------------
def test_task_yaml_and_layout() -> None:
    meta = yaml.safe_load((TASK_ROOT / "task.yaml").read_text(encoding="utf-8"))
    assert meta["format"] == "harbor"
    assert str(meta["id"]) == "16922"
    assert meta["grading"]["reference_must_pass"] is True
    assert meta["grading"]["empty_must_fail"] is True
    assert meta["grading"]["min_kill_rate"] == 1.0
    for rel in REQUIRED_FILES:
        if (GATE_RUN or BOOTSTRAP) and rel in ("docs/test-results.txt", "docs/mutation_report.json",
                                               "docs/run-telemetry.jsonl"):
            continue
        assert (TASK_ROOT / rel).exists(), rel
    assert (os.stat(TASK_ROOT / "scripts" / "run.sh").st_mode & 0o777) == 0o755
    assert os.access(TASK_ROOT / "solution" / "solve.sh", os.X_OK)
    assert len((TASK_ROOT / "instruction.md").read_text(encoding="utf-8")) >= 300
    assert (TASK_ROOT / "environment" / "README.md").read_text(encoding="utf-8").strip()


def test_milestones_dag() -> None:
    ms = json.loads((TASK_ROOT / "milestones.json").read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in ms["milestones"]}
    assert len(nodes) >= 5
    assert {"M1", "M6"} <= set(nodes)
    assert ms["task_id"] == "16922"
    for node in nodes.values():
        assert node["checkpoint"] and node["check"]
        assert all(dep in nodes for dep in node["depends_on"])
    derived_edges = {(dep, k) for k, v in nodes.items() for dep in v["depends_on"]}
    explicit_edges = {(e["from"], e["to"]) for e in ms["edges"]}
    assert explicit_edges == derived_edges, "edges must match depends_on"
    indeg = {k: len(v["depends_on"]) for k, v in nodes.items()}
    children: dict[str, list[str]] = {k: [] for k in nodes}
    for k, v in nodes.items():
        for dep in v["depends_on"]:
            children[dep].append(k)
    stack = [k for k, d in indeg.items() if d == 0]
    visited = 0
    while stack:
        cur = stack.pop()
        visited += 1
        for nxt in children[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                stack.append(nxt)
    assert visited == len(nodes)
    fields = " ".join(ms["telemetry"]["fields"]).lower()
    for need in ("milestone_id", "timestamp", "started_at", "finished_at", "wait_ms", "token"):
        assert need in fields, need
    assert ms["telemetry"]["log_path"] == "docs/run-telemetry.jsonl"


def test_telemetry_records() -> None:
    ms = json.loads((TASK_ROOT / "milestones.json").read_text(encoding="utf-8"))
    telemetry_path = TASK_ROOT / "docs" / "run-telemetry.jsonl"
    if (GATE_RUN or BOOTSTRAP) and not telemetry_path.exists():
        return
    lines = [json.loads(line) for line in telemetry_path.read_text(encoding="utf-8").splitlines()
             if line.strip()]
    ids = {m["id"] for m in ms["milestones"]}
    if not GATE_RUN and not BOOTSTRAP:
        assert len(lines) == len(ids)
        assert {row["milestone_id"] for row in lines} == ids
    for row in lines:
        for field in TELEMETRY_FIELDS:
            assert field in row, field
        for field in ("tokens_in", "tokens_out", "agent_turns"):
            assert isinstance(row[field], int) and row[field] >= 0
        assert isinstance(row["wait_ms"], int) and row["wait_ms"] >= 0
        assert datetime.fromisoformat(str(row["started_at"]).replace("Z", "+00:00"))
        assert datetime.fromisoformat(str(row["finished_at"]).replace("Z", "+00:00"))
        assert datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00"))
        assert isinstance(row.get("exit_code"), int)


def test_mutation_report() -> None:
    if MUTATION_RUN:
        # Inside a mutation subprocess the on-disk report describes an earlier run; the mutant
        # must be killed by behavioural tests, never by a stale report.
        return
    report = json.loads((TASK_ROOT / "docs" / "mutation_report.json").read_text(encoding="utf-8"))
    assert report["task_id"] == "16922"
    assert report["mutants"] >= 30
    assert report["killed"] == report["mutants"] and report["kill_rate"] == 1.0
    assert all(r["status"] == "killed" for r in report["results"])
    assert len({r["label"] for r in report["results"]}) == report["mutants"]
    assert all(r.get("description") and r.get("module") for r in report["results"])
    assert all(r.get("failed_tests") for r in report["results"])
    assert report.get("python", "").startswith("3.12")


def test_audit_record_schema() -> None:
    audit = json.loads((TASK_ROOT / "docs" / "audit_record.json").read_text(encoding="utf-8"))
    assert audit["task_id"] == "16922"
    trial = audit["model_trial"]
    assert trial["status"] == "completed"
    assert trial["result"] == "passed"
    assert trial["run_at"]
    assert trial["duration_sec"] > 0
    assert trial["tokens_in"] > 0 and trial["tokens_out"] > 0
    assert "passed" in trial["pytest"]
    assert trial.get("notes")
    anti = audit["anti_cheat"]
    assert anti["status"] == "passed"
    assert len(anti["checks"]) >= 5
    assert all(c["result"] == "pass" and c["method"] and c["evidence"] for c in anti["checks"])


def test_sources_license() -> None:
    text = (TASK_ROOT / "docs" / "SOURCES.md").read_text(encoding="utf-8")
    for kw in ("原创", "AI 训练", "授权", "许可", "不含任何真实生产数据"):
        assert kw in text, kw
    for stale in ("患者", "租户"):
        assert stale not in text, stale
    lic = (TASK_ROOT / "LICENSE").read_text(encoding="utf-8")
    for kw in ("AI", "training", "evaluation", "modify", "redistribute"):
        assert kw.lower() in lic.lower(), kw
    prov = (TASK_ROOT / "docs" / "PROVENANCE.md").read_text(encoding="utf-8")
    assert "16922" in prov and "原创" in prov
    for item in ("| 1 |", "| 2 |", "| 3 |", "| 4 |", "| 5 |", "| 6 |", "| 7 |", "| 8 |"):
        assert item in prov, item


def test_instruction_documents_public_api() -> None:
    text = (TASK_ROOT / "instruction.md").read_text(encoding="utf-8")
    assert len(text) >= 8000
    for sym in PUBLIC_SYMBOLS:
        assert sym in text, sym
    for phrase in INSTRUCTION_PHRASES:
        assert phrase in text, phrase


def test_environment_manifest() -> None:
    readme = (TASK_ROOT / "environment" / "README.md").read_text(encoding="utf-8")
    req = (TASK_ROOT / "environment" / "requirements-dev.txt").read_text(encoding="utf-8")
    for kw in ("3.12", "无网络", "no network"):
        assert kw in readme, kw
    for pkg in ("pytest", "ruff", "mypy", "PyYAML"):
        assert pkg.lower() in req.lower(), pkg
    ci = (TASK_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "scripts/run.sh" in ci and "3.12" in ci and "run_milestones.py" in ci


def test_environment_self_check() -> None:
    proc = subprocess.run([sys.executable, "environment/check_env.py"], cwd=TASK_ROOT,
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    info = json.loads(proc.stdout.strip().splitlines()[-1])
    assert info["ok"] is True
    assert info["python"].startswith("3.12")


def test_readme_documents_delivery() -> None:
    readme = (TASK_ROOT / "README.md").read_text(encoding="utf-8")
    assert "16922" in readme
    for n in range(1, 7):
        assert f"| {n} |" in readme, f"AC row {n} missing"
    assert "ALL GATES PASSED" in readme


def test_no_network_dependencies() -> None:
    modules = [p for p in (WORKDIR / "app").glob("*.py") if p.name != "__init__.py"]
    assert len(modules) >= 1
    for mod in modules:
        imports = _imports(mod)
        assert not imports & FORBIDDEN_IMPORTS, mod.name
        assert not imports & NON_DETERMINISTIC_IMPORTS, mod.name
        text = mod.read_text(encoding="utf-8")
        assert "tests" not in text, mod.name
        assert "HARBOR_WORKDIR" not in text, mod.name


def test_starter_is_stub() -> None:
    stub = (TASK_ROOT / "starter" / "app" / "game_party_workflow.py").read_text(encoding="utf-8")
    assert "NotImplementedError" in stub and len(stub) < 300
    for sym in ("def init_db", "def register_player", "def create_party", "class UnknownPlayer",
                "class InviteExpired", "class CannotKickLeader"):
        assert sym not in stub, sym


def test_test_results_artifact() -> None:
    if GATE_RUN or BOOTSTRAP or MUTATION_RUN:
        return
    text = (TASK_ROOT / "docs" / "test-results.txt").read_text(encoding="utf-8")
    assert "ALL GATES PASSED" in text
    assert "passed" in text
    assert "/workspace" not in text and "bounty-work" not in text
    assert "FAIL:" not in text


def test_reference_module_safety() -> None:
    path = TASK_ROOT / "solution" / "app" / "game_party_workflow.py"
    text = path.read_text(encoding="utf-8")
    for literal in FIXTURE_LITERALS:
        assert literal not in text, literal
    for marker in ("ghp_", "github_pat_", "AKIA", "-----BEGIN", "PRIVATE KEY"):
        assert marker not in text, marker
    assert "isinstance(value, bool)" in text
    assert "math.isfinite" in text
    assert "ROLLBACK TO SAVEPOINT" in text
    assert "RELEASE SAVEPOINT" in text
    assert "CREATE TABLE IF NOT EXISTS" in text
    assert "SELECT *" not in text
    assert "?" in text
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "execute" and node.args
                and isinstance(node.args[0], ast.JoinedStr)):
            raise AssertionError("solution interpolates an f-string into SQL")


# -- constants, exceptions, signatures --------------------------------------
def test_public_constants_exceptions_and_signatures() -> None:
    assert gp.ACCEPT_WINDOW_SEC == 60
    assert gp.DIFFICULTIES == ("NORMAL", "HEROIC")
    assert gp.PARTY_STATUSES == ("FORMING", "IN_RUN", "DISBANDED")
    assert gp.INVITE_STATUSES == ("PENDING", "ACCEPTED", "EXPIRED")
    assert gp.RUN_STATUSES == ("IN_PROGRESS", "COMPLETED")
    assert gp.ROLES == ("LEADER", "MEMBER")
    assert list(gp.DUNGEONS) == ["goblin_cave", "ice_keep", "dragon_lair"]
    assert gp.DUNGEONS["goblin_cave"] == {"min_players": 2, "max_players": 4, "base_gold": 203,
                                          "base_xp": 60, "par_sec": 600}
    assert list(gp.DUNGEONS["goblin_cave"]) == ["min_players", "max_players", "base_gold", "base_xp", "par_sec"]
    assert gp.DUNGEONS["ice_keep"] == {"min_players": 3, "max_players": 5, "base_gold": 353,
                                       "base_xp": 100, "par_sec": 900}
    assert gp.DUNGEONS["dragon_lair"] == {"min_players": 4, "max_players": 5, "base_gold": 603,
                                          "base_xp": 180, "par_sec": 1200}
    for name in EXCEPTION_NAMES:
        exc = getattr(gp, name)
        assert issubclass(exc, Exception), name
        assert exc.__bases__ == (Exception,), name
    for func, params in FUNCTION_PARAMS.items():
        sig = inspect.signature(getattr(gp, func))
        assert list(sig.parameters) == params, func
        assert all(p.default is inspect.Parameter.empty for p in sig.parameters.values()), func


# -- schema ------------------------------------------------------------------
def test_init_db_idempotent_and_schema() -> None:
    conn = sqlite3.connect(":memory:")
    gp.init_db(conn)
    gp.init_db(conn)  # idempotent
    players_cols = [(r[1], r[2].upper(), r[3], r[5]) for r in conn.execute("PRAGMA table_info(players)")]
    assert players_cols == [("player_id", "TEXT", 0, 1), ("name", "TEXT", 1, 0), ("level", "INTEGER", 1, 0),
                            ("xp", "INTEGER", 1, 0), ("gold", "INTEGER", 1, 0),
                            ("reputation", "INTEGER", 1, 0)]
    parties_cols = [(r[1], r[2].upper(), r[3], r[5]) for r in conn.execute("PRAGMA table_info(parties)")]
    assert parties_cols == [("party_id", "TEXT", 0, 1), ("leader_id", "TEXT", 1, 0),
                            ("dungeon", "TEXT", 1, 0), ("size_limit", "INTEGER", 1, 0),
                            ("status", "TEXT", 1, 0)]
    pm_cols = [(r[1], r[2].upper(), r[3], r[5]) for r in conn.execute("PRAGMA table_info(party_members)")]
    assert pm_cols == [("party_id", "TEXT", 1, 1), ("player_id", "TEXT", 1, 2), ("role", "TEXT", 1, 0),
                       ("ready", "INTEGER", 1, 0), ("joined_at", "REAL", 1, 0)]
    inv_cols = [(r[1], r[2].upper(), r[3], r[5]) for r in conn.execute("PRAGMA table_info(invitations)")]
    assert inv_cols == [("party_id", "TEXT", 1, 1), ("player_id", "TEXT", 1, 2),
                        ("invited_at", "REAL", 1, 0), ("expires_at", "REAL", 1, 0),
                        ("status", "TEXT", 1, 0)]
    runs_cols = [(r[1], r[2].upper(), r[3], r[5]) for r in conn.execute("PRAGMA table_info(runs)")]
    assert runs_cols == [("run_id", "TEXT", 0, 1), ("party_id", "TEXT", 1, 0), ("dungeon", "TEXT", 1, 0),
                         ("difficulty", "TEXT", 1, 0), ("status", "TEXT", 1, 0),
                         ("started_at", "REAL", 1, 0), ("ended_at", "REAL", 0, 0),
                         ("member_count", "INTEGER", 1, 0), ("reward_gold_each", "INTEGER", 1, 0),
                         ("reward_xp_each", "INTEGER", 1, 0)]
    rm_cols = [(r[1], r[2].upper(), r[3], r[5]) for r in conn.execute("PRAGMA table_info(run_members)")]
    assert rm_cols == [("run_id", "TEXT", 1, 1), ("player_id", "TEXT", 1, 2)]
    loot_cols = [(r[1], r[2].upper(), r[3], r[5]) for r in conn.execute("PRAGMA table_info(loot)")]
    assert loot_cols == [("loot_id", "TEXT", 0, 1), ("run_id", "TEXT", 1, 0), ("item", "TEXT", 1, 0),
                         ("qty", "INTEGER", 1, 0)]
    lc_cols = [(r[1], r[2].upper(), r[3], r[5]) for r in conn.execute("PRAGMA table_info(loot_claims)")]
    assert lc_cols == [("loot_id", "TEXT", 0, 1), ("player_id", "TEXT", 1, 0), ("claimed_at", "REAL", 1, 0)]
    invt_cols = [(r[1], r[2].upper(), r[3], r[5]) for r in conn.execute("PRAGMA table_info(inventory)")]
    assert invt_cols == [("player_id", "TEXT", 1, 1), ("item", "TEXT", 1, 2), ("qty", "INTEGER", 1, 0)]
    p_def = {r[1]: r[4] for r in conn.execute("PRAGMA table_info(players)")}
    assert (p_def["level"], p_def["xp"], p_def["gold"], p_def["reputation"]) == ("1", "0", "0", "0")
    pm_def = {r[1]: r[4] for r in conn.execute("PRAGMA table_info(party_members)")}
    assert pm_def["ready"] == "0"
    r_def = {r[1]: r[4] for r in conn.execute("PRAGMA table_info(runs)")}
    assert (r_def["reward_gold_each"], r_def["reward_xp_each"]) == ("0", "0")
    inv_def = {r[1]: r[4] for r in conn.execute("PRAGMA table_info(inventory)")}
    assert inv_def["qty"] == "0"
    expected_indexes = {
        "idx_party_members_player": ["player_id"],
        "idx_invitations_player": ["player_id", "status"],
        "idx_runs_party": ["party_id", "status"],
        "idx_run_members_player": ["player_id"],
        "idx_loot_run": ["run_id"],
        "idx_loot_claims_player": ["player_id"],
        "idx_inventory_player": ["player_id"],
    }
    for name, cols in expected_indexes.items():
        info = [r[2] for r in conn.execute(f"PRAGMA index_info({name})")]
        assert info == cols, name


def test_schema_check_constraints_raw_sql() -> None:
    conn = sqlite3.connect(":memory:")
    gp.init_db(conn)
    gp.register_player(conn, "leader-1", "Leader", 0.0)
    bad_statements = [
        "INSERT INTO players (player_id, name) VALUES ('ghost-9', '')",
        "INSERT INTO players (player_id, name, level) VALUES ('ghost-9', 'X', 0)",
        "INSERT INTO players (player_id, name, xp) VALUES ('ghost-9', 'X', -1)",
        "INSERT INTO players (player_id, name, gold) VALUES ('ghost-9', 'X', -1)",
        "INSERT INTO players (player_id, name, reputation) VALUES ('ghost-9', 'X', -1)",
        "INSERT INTO parties (party_id, leader_id, dungeon, size_limit, status) "
        "VALUES ('party-x', 'leader-1', 'helms_deep', 2, 'FORMING')",
        "INSERT INTO parties (party_id, leader_id, dungeon, size_limit, status) "
        "VALUES ('party-x', 'leader-1', 'goblin_cave', 0, 'FORMING')",
        "INSERT INTO parties (party_id, leader_id, dungeon, size_limit, status) "
        "VALUES ('party-x', 'leader-1', 'goblin_cave', 2, 'CLOSED')",
        "INSERT INTO party_members (party_id, player_id, role, ready, joined_at) "
        "VALUES ('party-x', 'leader-1', 'BOSS', 0, 0.0)",
        "INSERT INTO party_members (party_id, player_id, role, ready, joined_at) "
        "VALUES ('party-x', 'leader-1', 'MEMBER', 2, 0.0)",
        "INSERT INTO invitations (party_id, player_id, invited_at, expires_at, status) "
        "VALUES ('party-x', 'leader-1', 0.0, 60.0, 'CANCELLED')",
        "INSERT INTO runs (run_id, party_id, dungeon, difficulty, status, started_at, member_count) "
        "VALUES ('run-x', 'party-x', 'goblin_cave', 'MYTHIC', 'IN_PROGRESS', 0.0, 2)",
        "INSERT INTO runs (run_id, party_id, dungeon, difficulty, status, started_at, member_count) "
        "VALUES ('run-x', 'party-x', 'goblin_cave', 'NORMAL', 'PAUSED', 0.0, 2)",
        "INSERT INTO runs (run_id, party_id, dungeon, difficulty, status, started_at, member_count) "
        "VALUES ('run-x', 'party-x', 'goblin_cave', 'NORMAL', 'IN_PROGRESS', 0.0, 0)",
        "INSERT INTO loot (loot_id, run_id, item, qty) VALUES ('loot-x', 'run-x', 'item-sword', 0)",
        "INSERT INTO loot (loot_id, run_id, item, qty) VALUES ('loot-x', 'run-x', '', 1)",
        "INSERT INTO inventory (player_id, item, qty) VALUES ('leader-1', 'item-sword', -1)",
    ]
    for sql in bad_statements:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)


# -- player / party registration --------------------------------------------
def test_register_player_validation_and_defaults() -> None:
    conn = _fresh()
    with pytest.raises(ValueError):
        gp.register_player(conn, "leader-1", "", 0.0)
    with pytest.raises(ValueError):
        gp.register_player(conn, "leader-1", "   ", 0.0)
    with pytest.raises(ValueError):
        gp.register_player(conn, "leader-1", 123, 0.0)
    with pytest.raises(ValueError):
        gp.register_player(conn, "", "Leader", 0.0)
    with pytest.raises(ValueError):
        gp.register_player(conn, "   ", "Leader", 0.0)
    with pytest.raises(ValueError):
        gp.register_player(conn, None, "Leader", 0.0)
    with pytest.raises(ValueError):
        gp.register_player(conn, "leader-1", "Leader", float("nan"))
    with pytest.raises(ValueError):
        gp.register_player(conn, "leader-1", "Leader", float("inf"))
    with pytest.raises(ValueError):
        gp.register_player(conn, "leader-1", "Leader", True)
    assert conn.execute("SELECT COUNT(*) FROM players").fetchone()[0] == 0
    gp.register_player(conn, "leader-1", "  Leader  ", 0.0)
    with pytest.raises(gp.DuplicatePlayer):
        gp.register_player(conn, "leader-1", "Again", 1.0)
    with pytest.raises(ValueError):
        gp.register_player(conn, "leader-1", "", 1.0)  # shape check precedes duplicate check
    s = gp.player_summary(conn, "leader-1")
    assert list(s) == ["player_id", "name", "level", "xp", "gold", "reputation", "runs_completed", "items"]
    assert s == {"player_id": "leader-1", "name": "  Leader  ", "level": 1, "xp": 0, "gold": 0,
                 "reputation": 0, "runs_completed": 0, "items": 0}
    with pytest.raises(gp.UnknownPlayer):
        gp.player_summary(conn, "ghost-9")
    with pytest.raises(ValueError):
        gp.player_summary(conn, "  ")


def test_scalar_hygiene_bool_nan_inf_whitespace() -> None:
    conn = _fresh()
    _world(conn)
    with pytest.raises(ValueError):
        gp.create_party(conn, "  ", "leader-1", "goblin_cave", 2, 0.0)
    with pytest.raises(ValueError):
        gp.create_party(conn, "party-a", "  ", "goblin_cave", 2, 0.0)
    with pytest.raises(ValueError):
        gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, float("nan"))
    with pytest.raises(ValueError):
        gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, True)
    with pytest.raises(gp.InvalidPartySize):
        gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2.0, 0.0)
    with pytest.raises(gp.InvalidPartySize):
        gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2.5, 0.0)
    with pytest.raises(gp.InvalidPartySize):
        gp.create_party(conn, "party-a", "leader-1", "goblin_cave", "3", 0.0)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 0.0)
    for bad_now in (float("nan"), float("inf"), float("-inf"), True, "10", None):
        with pytest.raises(ValueError):
            gp.invite_member(conn, "party-a", "tank-1", bad_now)
    with pytest.raises(ValueError):
        gp.invite_member(conn, "party-a", "  ", 1.0)
    assert conn.execute("SELECT COUNT(*) FROM invitations").fetchone()[0] == 0
    gp.invite_member(conn, "party-a", "tank-1", 10.0)
    for bad_now in (float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            gp.accept_invite(conn, "party-a", "tank-1", bad_now)
    with pytest.raises(ValueError):
        gp.set_ready(conn, "party-a", "leader-1", "now")
    gp.accept_invite(conn, "party-a", "tank-1", 11.0)
    with pytest.raises(ValueError):
        gp.start_run(conn, "run-a", "party-a", "NORMAL", float("nan"))
    with pytest.raises(gp.InvalidDifficulty):
        gp.start_run(conn, "run-a", "party-a", 1, 12.0)
    gp.set_ready(conn, "party-a", "leader-1", 12.0)
    gp.set_ready(conn, "party-a", "tank-1", 12.0)
    gp.start_run(conn, "run-a", "party-a", "NORMAL", 13.0)
    for bad_now in (float("nan"), float("inf"), float("-inf"), True, "13"):
        with pytest.raises(ValueError):
            gp.complete_run(conn, "run-a", bad_now)
    assert gp.party_summary(conn, "party-a")["status"] == "IN_RUN"
    gp.complete_run(conn, "run-a", 14.0)
    with pytest.raises(ValueError):
        gp.add_loot(conn, "", "run-a", "item-sword", 1, 15.0)
    with pytest.raises(ValueError):
        gp.add_loot(conn, "loot-a", "run-a", "   ", 1, 15.0)
    with pytest.raises(ValueError):
        gp.add_loot(conn, "loot-a", "run-a", 7, 1, 15.0)
    for bad_qty in (0, -1, True, 1.5, "2"):
        with pytest.raises(ValueError):
            gp.add_loot(conn, "loot-a", "run-a", "item-sword", bad_qty, 15.0)
    with pytest.raises(ValueError):
        gp.add_loot(conn, "loot-a", "run-a", "item-sword", 1, float("nan"))
    with pytest.raises(ValueError):
        gp.add_loot(conn, "loot-a", "run-x", "", 1, 15.0)  # shape check precedes UnknownRun
    assert conn.execute("SELECT COUNT(*) FROM loot").fetchone()[0] == 0
    gp.add_loot(conn, "loot-a", "run-a", "item-sword", 1, 15.0)
    with pytest.raises(ValueError):
        gp.claim_loot(conn, "loot-a", "leader-1", float("nan"))
    with pytest.raises(ValueError):
        gp.kick_member(conn, "party-a", "leader-1", "tank-1", float("inf"))
    with pytest.raises(ValueError):
        gp.leave_party(conn, "party-a", "tank-1", True)
    with pytest.raises(ValueError):
        gp.party_summary(conn, "")


def test_create_party_validation_and_precedence() -> None:
    conn = _fresh()
    _world(conn)
    with pytest.raises(gp.UnknownPlayer):
        gp.create_party(conn, "party-a", "ghost-9", "goblin_cave", 2, 0.0)
    with pytest.raises(gp.InvalidDungeon):
        gp.create_party(conn, "party-a", "leader-1", "helms_deep", 2, 0.0)
    with pytest.raises(gp.InvalidDungeon):
        gp.create_party(conn, "party-a", "leader-1", 7, 2, 0.0)
    with pytest.raises(gp.InvalidPartySize):
        gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 1, 0.0)
    with pytest.raises(gp.InvalidPartySize):
        gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 5, 0.0)
    with pytest.raises(gp.UnknownPlayer):
        gp.create_party(conn, "party-a", "ghost-9", "helms_deep", 99, 0.0)
    with pytest.raises(gp.InvalidDungeon):
        gp.create_party(conn, "party-a", "leader-1", "helms_deep", 99, 0.0)
    for dungeon, low, high in (("ice_keep", 2, 6), ("dragon_lair", 3, 6)):
        with pytest.raises(gp.InvalidPartySize):
            gp.create_party(conn, "party-a", "leader-1", dungeon, low, 0.0)
        with pytest.raises(gp.InvalidPartySize):
            gp.create_party(conn, "party-a", "leader-1", dungeon, high, 0.0)
    gp.create_party(conn, "party-c", "leader-1", "ice_keep", 5, 0.0)
    gp.create_party(conn, "party-d", "leader-1", "dragon_lair", 5, 0.0)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 5.0)
    with pytest.raises(gp.DuplicateParty):
        gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 6.0)
    with pytest.raises(gp.InvalidDungeon):
        gp.create_party(conn, "party-a", "leader-1", "nope", 2, 6.0)
    s = gp.party_summary(conn, "party-a")
    assert list(s) == ["party_id", "leader_id", "dungeon", "size_limit", "status", "members"]
    assert s == {"party_id": "party-a", "leader_id": "leader-1", "dungeon": "goblin_cave",
                 "size_limit": 2, "status": "FORMING",
                 "members": [{"player_id": "leader-1", "role": "LEADER", "ready": False, "level": 1}]}
    row = conn.execute(
        "SELECT role, ready, joined_at FROM party_members WHERE party_id = 'party-a' AND player_id = 'leader-1'"
    ).fetchone()
    assert (row["role"], int(row["ready"]), float(row["joined_at"])) == ("LEADER", 0, 5.0)
    with pytest.raises(gp.UnknownParty):
        gp.party_summary(conn, "party-x")


# -- invitations -------------------------------------------------------------
def test_invite_member_guards_and_precedence() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 0.0)
    with pytest.raises(gp.UnknownParty):
        gp.invite_member(conn, "party-x", "tank-1", 0.0)
    with pytest.raises(gp.UnknownPlayer):
        gp.invite_member(conn, "party-a", "ghost-9", 0.0)
    with pytest.raises(gp.UnknownParty):
        gp.invite_member(conn, "party-x", "ghost-9", 0.0)
    with pytest.raises(gp.AlreadyMember):
        gp.invite_member(conn, "party-a", "leader-1", 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 10.0)
    inv = conn.execute(
        "SELECT invited_at, expires_at, status FROM invitations WHERE party_id = 'party-a' AND player_id = 'tank-1'"
    ).fetchone()
    assert (float(inv["invited_at"]), float(inv["expires_at"]), inv["status"]) == (10.0, 70.0, "PENDING")
    with pytest.raises(gp.DuplicateInvite):
        gp.invite_member(conn, "party-a", "tank-1", 11.0)
    assert gp.accept_invite(conn, "party-a", "tank-1", 12.0) == 2
    with pytest.raises(gp.PartyFull):
        gp.invite_member(conn, "party-a", "healer-1", 13.0)
    with pytest.raises(gp.AlreadyMember):
        gp.invite_member(conn, "party-a", "tank-1", 14.0)  # member check precedes full check
    assert conn.execute("SELECT COUNT(*) FROM invitations WHERE party_id = 'party-a'").fetchone()[0] == 1


def test_invite_expiry_boundary_and_reinvite() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 100.0)  # expires_at = 160.0
    with pytest.raises(gp.InviteNotFound):
        gp.accept_invite(conn, "party-a", "healer-1", 110.0)
    assert gp.accept_invite(conn, "party-a", "tank-1", 160.0) == 2  # equality is accepted
    with pytest.raises(gp.InvalidInvite):
        gp.accept_invite(conn, "party-a", "tank-1", 161.0)
    gp.create_party(conn, "party-b", "leader-1", "goblin_cave", 2, 200.0)
    gp.invite_member(conn, "party-b", "healer-1", 300.0)  # expires_at = 360.0
    with pytest.raises(gp.InviteExpired):
        gp.accept_invite(conn, "party-b", "healer-1", 360.01)
    st = conn.execute(
        "SELECT status FROM invitations WHERE party_id = 'party-b' AND player_id = 'healer-1'"
    ).fetchone()["status"]
    assert st == "EXPIRED"
    assert conn.execute("SELECT COUNT(*) FROM party_members WHERE party_id = 'party-b'").fetchone()[0] == 1
    with pytest.raises(gp.InvalidInvite):
        gp.accept_invite(conn, "party-b", "healer-1", 361.0)
    gp.invite_member(conn, "party-b", "healer-1", 400.0)
    inv = conn.execute(
        "SELECT invited_at, expires_at, status FROM invitations WHERE party_id = 'party-b' AND player_id = 'healer-1'"
    ).fetchone()
    assert (float(inv["invited_at"]), float(inv["expires_at"]), inv["status"]) == (400.0, 460.0, "PENDING")
    assert gp.accept_invite(conn, "party-b", "healer-1", 460.0) == 2


def test_accept_invite_state_full_and_expired_precedence() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 3, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 0.0)
    gp.accept_invite(conn, "party-a", "tank-1", 1.0)
    gp.invite_member(conn, "party-a", "healer-1", 10.0)  # expires_at = 70.0
    gp.set_ready(conn, "party-a", "leader-1", 12.0)
    gp.set_ready(conn, "party-a", "tank-1", 12.0)
    gp.start_run(conn, "run-a", "party-a", "NORMAL", 15.0)
    with pytest.raises(gp.PartyStateError):
        gp.accept_invite(conn, "party-a", "healer-1", 20.0)  # party is IN_RUN
    with pytest.raises(gp.InviteExpired):
        gp.accept_invite(conn, "party-a", "healer-1", 71.0)  # expiry check precedes party state
    gp.create_party(conn, "party-b", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-b", "tank-1", 0.0)
    gp.invite_member(conn, "party-b", "healer-1", 0.0)
    assert gp.accept_invite(conn, "party-b", "tank-1", 5.0) == 2
    with pytest.raises(gp.PartyFull):
        gp.accept_invite(conn, "party-b", "healer-1", 6.0)
    st = conn.execute(
        "SELECT status FROM invitations WHERE party_id = 'party-b' AND player_id = 'healer-1'"
    ).fetchone()["status"]
    assert st == "PENDING"  # a failed accept leaves the invitation untouched
    # PartyFull via invite_member: party-b is full (leaders only count once accepted members join)
    with pytest.raises(gp.PartyFull):
        gp.invite_member(conn, "party-b", "dps-1", 7.0)


def test_invite_full_and_already_member_precedence() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 0.0)
    assert gp.accept_invite(conn, "party-a", "tank-1", 1.0) == 2
    with pytest.raises(gp.PartyFull):
        gp.invite_member(conn, "party-a", "healer-1", 2.0)  # full before duplicate check
    with pytest.raises(gp.AlreadyMember):
        gp.invite_member(conn, "party-a", "tank-1", 3.0)  # member check precedes full check
    assert conn.execute("SELECT COUNT(*) FROM invitations WHERE player_id = 'healer-1'").fetchone()[0] == 0
    # non-FORMING beats AlreadyMember: invite a member while the party is IN_RUN
    gp.set_ready(conn, "party-a", "leader-1", 5.0)
    gp.set_ready(conn, "party-a", "tank-1", 5.0)
    gp.start_run(conn, "run-a", "party-a", "NORMAL", 6.0)
    with pytest.raises(gp.PartyStateError):
        gp.invite_member(conn, "party-a", "tank-1", 7.0)
    with pytest.raises(gp.PartyStateError):
        gp.invite_member(conn, "party-a", "healer-1", 7.0)


def test_accept_invite_conditional_update_race_guard() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 0.0)
    proxy = _RaceConnection(conn, "UPDATE invitations SET status = 'ACCEPTED'")
    with pytest.raises(gp.InvalidInvite):
        gp.accept_invite(proxy, "party-a", "tank-1", 10.0)
    assert proxy.intercepted == 1
    assert conn.execute("SELECT COUNT(*) FROM party_members WHERE party_id = 'party-a'").fetchone()[0] == 1
    assert not conn.in_transaction
    st = conn.execute(
        "SELECT status FROM invitations WHERE party_id = 'party-a' AND player_id = 'tank-1'"
    ).fetchone()["status"]
    assert st == "PENDING"
    assert gp.accept_invite(conn, "party-a", "tank-1", 11.0) == 2


# -- ready / start run -------------------------------------------------------
def test_set_ready_rules_and_counts() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 3, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 0.0)
    gp.accept_invite(conn, "party-a", "tank-1", 1.0)
    gp.invite_member(conn, "party-a", "healer-1", 2.0)
    gp.accept_invite(conn, "party-a", "healer-1", 3.0)
    with pytest.raises(gp.UnknownParty):
        gp.set_ready(conn, "party-x", "leader-1", 4.0)
    with pytest.raises(gp.UnknownMember):
        gp.set_ready(conn, "party-a", "outsider-1", 4.0)
    out = gp.set_ready(conn, "party-a", "tank-1", 4.0)
    assert out == {"ready": 1, "total": 3}
    assert list(out) == ["ready", "total"]
    assert gp.set_ready(conn, "party-a", "tank-1", 5.0) == {"ready": 1, "total": 3}  # idempotent
    assert gp.set_ready(conn, "party-a", "leader-1", 6.0) == {"ready": 2, "total": 3}
    gp.set_ready(conn, "party-a", "healer-1", 7.0)
    gp.start_run(conn, "run-a", "party-a", "NORMAL", 8.0)
    with pytest.raises(gp.PartyStateError):
        gp.set_ready(conn, "party-a", "leader-1", 9.0)
    with pytest.raises(gp.PartyStateError):
        gp.set_ready(conn, "party-a", "outsider-1", 9.0)  # state check precedes member check


def test_start_run_guards_and_precedence() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "ice_keep", 3, 0.0)  # min 3
    with pytest.raises(gp.UnknownParty):
        gp.start_run(conn, "run-a", "party-x", "NORMAL", 1.0)
    with pytest.raises(gp.InvalidDifficulty):
        gp.start_run(conn, "run-a", "party-a", "MYTHIC", 1.0)
    with pytest.raises(gp.InvalidDifficulty):
        gp.start_run(conn, "run-a", "party-a", "normal", 1.0)
    with pytest.raises(gp.InvalidDifficulty):
        gp.start_run(conn, "run-a", "party-a", 1, 1.0)
    with pytest.raises(gp.UnknownParty):
        gp.start_run(conn, "run-a", "party-x", "MYTHIC", 1.0)  # unknown party precedes difficulty
    gp.set_ready(conn, "party-a", "leader-1", 2.0)
    with pytest.raises(gp.NotEnoughMembers):
        gp.start_run(conn, "run-a", "party-a", "NORMAL", 2.0)
    gp.invite_member(conn, "party-a", "tank-1", 3.0)
    gp.accept_invite(conn, "party-a", "tank-1", 4.0)
    gp.invite_member(conn, "party-a", "healer-1", 3.0)
    gp.accept_invite(conn, "party-a", "healer-1", 5.0)
    with pytest.raises(gp.NotAllReady):
        gp.start_run(conn, "run-a", "party-a", "NORMAL", 6.0)
    gp.set_ready(conn, "party-a", "tank-1", 6.0)
    gp.set_ready(conn, "party-a", "healer-1", 6.0)
    assert gp.start_run(conn, "run-a", "party-a", "NORMAL", 7.0) == "run-a"
    with pytest.raises(gp.PartyStateError):
        gp.start_run(conn, "run-b", "party-a", "NORMAL", 8.0)  # party is IN_RUN
    with pytest.raises(gp.PartyStateError):
        gp.start_run(conn, "run-a", "party-a", "NORMAL", 8.5)  # state check precedes DuplicateRun
    gp.create_party(conn, "party-b", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-b", "tank-1", 0.0)
    gp.accept_invite(conn, "party-b", "tank-1", 1.0)
    gp.set_ready(conn, "party-b", "leader-1", 2.0)
    gp.set_ready(conn, "party-b", "tank-1", 2.0)
    with pytest.raises(gp.DuplicateRun):
        gp.start_run(conn, "run-a", "party-b", "NORMAL", 3.0)
    assert gp.party_summary(conn, "party-b")["status"] == "FORMING"
    assert conn.execute("SELECT COUNT(*) FROM run_members").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
    # NotAllReady precedes DuplicateRun
    gp.create_party(conn, "party-c", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-c", "tank-1", 0.0)
    gp.accept_invite(conn, "party-c", "tank-1", 1.0)
    with pytest.raises(gp.NotAllReady):
        gp.start_run(conn, "run-a", "party-c", "NORMAL", 4.0)


def test_start_run_state_snapshot() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "dragon_lair", 4, 0.0)
    for i, pid in enumerate(("tank-1", "healer-1", "dps-1")):
        gp.invite_member(conn, "party-a", pid, 1.0 + i)
        gp.accept_invite(conn, "party-a", pid, 2.0 + i)
    for pid in ("leader-1", "tank-1", "healer-1", "dps-1"):
        gp.set_ready(conn, "party-a", pid, 10.0)
    gp.start_run(conn, "run-a", "party-a", "HEROIC", 50.5)
    row = conn.execute(
        "SELECT run_id, party_id, dungeon, difficulty, status, started_at, ended_at, member_count, "
        "reward_gold_each, reward_xp_each FROM runs WHERE run_id = 'run-a'"
    ).fetchone()
    assert tuple(row) == ("run-a", "party-a", "dragon_lair", "HEROIC", "IN_PROGRESS", 50.5, None, 4, 0, 0)
    assert gp.party_summary(conn, "party-a")["status"] == "IN_RUN"
    rm = [r[0] for r in conn.execute("SELECT player_id FROM run_members WHERE run_id = 'run-a' ORDER BY player_id")]
    assert rm == ["dps-1", "healer-1", "leader-1", "tank-1"]
    assert all(m["ready"] for m in gp.party_summary(conn, "party-a")["members"])


def test_start_run_conditional_update_race_guard() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 0.0)
    gp.accept_invite(conn, "party-a", "tank-1", 1.0)
    gp.set_ready(conn, "party-a", "leader-1", 2.0)
    gp.set_ready(conn, "party-a", "tank-1", 2.0)
    proxy = _RaceConnection(conn, "UPDATE parties SET status = 'IN_RUN'")
    with pytest.raises(gp.PartyStateError):
        gp.start_run(proxy, "run-a", "party-a", "NORMAL", 10.0)
    assert proxy.intercepted == 1
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM run_members").fetchone()[0] == 0
    assert gp.party_summary(conn, "party-a")["status"] == "FORMING"
    assert not conn.in_transaction
    assert gp.start_run(conn, "run-a", "party-a", "NORMAL", 11.0) == "run-a"


# -- completion, multipliers, level ups -------------------------------------
def test_complete_run_guards() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 0.0)
    gp.accept_invite(conn, "party-a", "tank-1", 1.0)
    gp.set_ready(conn, "party-a", "leader-1", 2.0)
    gp.set_ready(conn, "party-a", "tank-1", 2.0)
    gp.start_run(conn, "run-a", "party-a", "NORMAL", 100.0)
    with pytest.raises(gp.UnknownRun):
        gp.complete_run(conn, "run-x", 100.0)
    with pytest.raises(ValueError):
        gp.complete_run(conn, "run-x", float("nan"))  # shape check precedes UnknownRun
    with pytest.raises(ValueError):
        gp.complete_run(conn, "run-a", 99.999)  # now < started_at
    out = gp.complete_run(conn, "run-a", 100.0)  # equality allowed -> duration 0, speed bonus applies
    assert list(out) == ["run_id", "duration_sec", "total_gold", "gold_each", "xp_each", "levels_gained"]
    assert out == {"run_id": "run-a", "duration_sec": 0, "total_gold": 244, "gold_each": 122,
                   "xp_each": 80, "levels_gained": {"leader-1": 0, "tank-1": 0}}
    assert list(out["levels_gained"]) == ["leader-1", "tank-1"]
    with pytest.raises(gp.RunStateError):
        gp.complete_run(conn, "run-a", 101.0)
    with pytest.raises(gp.RunStateError):
        gp.complete_run(conn, "run-a", 50.0)  # state check precedes now < started_at
    assert gp.party_summary(conn, "party-a")["status"] == "FORMING"
    assert all(not m["ready"] for m in gp.party_summary(conn, "party-a")["members"])


def test_complete_run_heroic_dragon_lair_boundary_and_second_run() -> None:
    conn = _fresh()
    _world(conn)
    out = _completed_run(conn, start=100.0, end=1300.0)  # started_at 140.0 -> duration 1160 == par? no: 1160
    assert out["duration_sec"] == 1160
    assert out["total_gold"] == 1447
    assert out["gold_each"] == 361
    assert out["xp_each"] == 440
    assert out["levels_gained"] == {"leader-1": 2, "tank-1": 2, "healer-1": 2, "dps-1": 2}
    assert list(out["levels_gained"]) == ["dps-1", "healer-1", "leader-1", "tank-1"]
    lead = gp.player_summary(conn, "leader-1")
    assert (lead["level"], lead["xp"], lead["gold"], lead["reputation"]) == (3, 140, 361, 2)
    tank = gp.player_summary(conn, "tank-1")
    assert (tank["level"], tank["xp"], tank["gold"], tank["reputation"]) == (3, 140, 361, 1)
    assert lead["runs_completed"] == 1
    run_row = conn.execute(
        "SELECT status, ended_at, reward_gold_each, reward_xp_each FROM runs WHERE run_id = 'run-a'"
    ).fetchone()
    assert tuple(run_row) == ("COMPLETED", 1300.0, 361, 440)
    assert gp.party_summary(conn, "party-a")["status"] == "FORMING"
    assert all(not m["ready"] for m in gp.party_summary(conn, "party-a")["members"])
    # second run on the same party: NORMAL, duration 1201 (1 second over par -> no bonus)
    for pid in ("leader-1", "tank-1", "healer-1", "dps-1"):
        gp.set_ready(conn, "party-a", pid, 2000.0)
    gp.start_run(conn, "run-b", "party-a", "NORMAL", 2000.0)
    out2 = gp.complete_run(conn, "run-b", 3201.0)
    assert out2["duration_sec"] == 1201
    assert out2["total_gold"] == 603
    assert out2["gold_each"] == 150
    assert out2["xp_each"] == 220
    assert out2["levels_gained"] == {"leader-1": 1, "tank-1": 1, "healer-1": 1, "dps-1": 1}
    lead = gp.player_summary(conn, "leader-1")
    assert (lead["level"], lead["xp"], lead["gold"], lead["reputation"], lead["runs_completed"]) == (
        4, 60, 511, 4, 2)
    assert gp.player_summary(conn, "tank-1")["reputation"] == 2
    # exact par boundary: dragon_lair NORMAL duration 1200 gives the 20% bonus (603 -> 723.6 -> 724)
    for pid in ("leader-1", "tank-1", "healer-1", "dps-1"):
        gp.set_ready(conn, "party-a", pid, 4000.0)
    gp.start_run(conn, "run-x", "party-a", "NORMAL", 4000.0)
    out3 = gp.complete_run(conn, "run-x", 5200.0)
    assert out3["duration_sec"] == 1200
    assert out3["total_gold"] == 724
    assert out3["gold_each"] == 181
    assert out3["xp_each"] == 220


def test_complete_run_gold_formula_rounding_and_duration_truncation() -> None:
    conn = _fresh()
    _world(conn)
    # ice_keep NORMAL, 4 members, duration == par 900: 353 -> 353*120=42360 -> (42360+50)//100 = 424
    out = _completed_run(conn, party_id="party-a", run_id="run-a", dungeon="ice_keep", size_limit=4,
                         members=("tank-1", "healer-1", "dps-1"), difficulty="NORMAL", start=10.0, end=950.0)
    assert out["duration_sec"] == 900
    assert out["total_gold"] == 424
    assert out["gold_each"] == 106
    assert out["xp_each"] == 140
    # goblin_cave NORMAL, 2 members: on-time (600) = 244 / 122; one second over = 203 / 101
    gp.create_party(conn, "party-b", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-b", "tank-1", 0.0)
    gp.accept_invite(conn, "party-b", "tank-1", 1.0)
    gp.set_ready(conn, "party-b", "leader-1", 2.0)
    gp.set_ready(conn, "party-b", "tank-1", 2.0)
    gp.start_run(conn, "run-b", "party-b", "NORMAL", 1000.0)
    out = gp.complete_run(conn, "run-b", 1600.9)  # int(600.9) = 600 -> still a bonus run
    assert out["duration_sec"] == 600
    assert out["total_gold"] == 244
    assert out["gold_each"] == 122
    assert out["xp_each"] == 80
    gp.set_ready(conn, "party-b", "leader-1", 2000.0)
    gp.set_ready(conn, "party-b", "tank-1", 2000.0)
    gp.start_run(conn, "run-b2", "party-b", "NORMAL", 2000.0)
    out = gp.complete_run(conn, "run-b2", 2601.0)  # duration 601 -> no bonus
    assert out["duration_sec"] == 601
    assert out["total_gold"] == 203
    assert out["gold_each"] == 101  # 203 // 2, remainder discarded
    gp.set_ready(conn, "party-b", "leader-1", 3000.0)
    gp.set_ready(conn, "party-b", "tank-1", 3000.0)
    gp.start_run(conn, "run-b3", "party-b", "HEROIC", 3000.0)
    out = gp.complete_run(conn, "run-b3", 3600.0)  # HEROIC 2 members on-time: 406 -> 487, gold 243, xp 160
    assert out["duration_sec"] == 600
    assert out["total_gold"] == 487
    assert out["gold_each"] == 243
    assert out["xp_each"] == 160


def test_complete_run_level_up_boundaries() -> None:
    conn = _fresh()
    _world(conn)
    # goblin_cave NORMAL 4 members on-time: xp_each = 60 + 40 = 100 -> exact level-up boundary
    out = _completed_run(conn, party_id="party-a", run_id="run-a", dungeon="goblin_cave", size_limit=4,
                         members=("tank-1", "healer-1", "dps-1"), difficulty="NORMAL", start=10.0, end=650.0)
    assert out["xp_each"] == 100
    assert out["levels_gained"] == {"leader-1": 1, "tank-1": 1, "healer-1": 1, "dps-1": 1}
    s = gp.player_summary(conn, "leader-1")
    assert (s["level"], s["xp"]) == (2, 0)
    assert out["total_gold"] == 244 and out["gold_each"] == 61
    # ice_keep HEROIC 3 members on-time: xp_each = (100 + 30) * 2 = 260
    out2 = _completed_run(conn, party_id="party-b", run_id="run-b", dungeon="ice_keep", size_limit=3,
                          members=("dps-2", "outsider-1"), difficulty="HEROIC", start=100.0, end=1000.0)
    assert out2["xp_each"] == 260
    assert out2["levels_gained"] == {"leader-1": 1, "dps-2": 1, "outsider-1": 1}
    assert out2["total_gold"] == 847
    assert out2["gold_each"] == 282  # 847 // 3
    # outsider-1 was fresh (level 1, xp 0): 260 -> level 2, xp 160, one level gained
    s = gp.player_summary(conn, "outsider-1")
    assert (s["level"], s["xp"]) == (2, 160)
    # leader-1 was level 2 with xp 0 after party-a: 260 -> level 3, xp 60
    s = gp.player_summary(conn, "leader-1")
    assert (s["level"], s["xp"]) == (3, 60)
    assert s["gold"] == 61 + 282
    assert s["reputation"] == 2 + 2


def test_complete_run_rolls_back_on_midway_error() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "dragon_lair", 4, 0.0)
    for i, pid in enumerate(("tank-1", "healer-1", "dps-1")):
        gp.invite_member(conn, "party-a", pid, 1.0 + i)
        gp.accept_invite(conn, "party-a", pid, 2.0 + i)
    for pid in ("leader-1", "tank-1", "healer-1", "dps-1"):
        gp.set_ready(conn, "party-a", pid, 10.0)
    gp.start_run(conn, "run-a", "party-a", "HEROIC", 140.0)
    conn.execute(
        "CREATE TRIGGER fail_player BEFORE UPDATE ON players WHEN NEW.player_id = 'healer-1' "
        "BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        gp.complete_run(conn, "run-a", 1300.0)
    # zero partial writes: dps-1 is processed before healer-1 and must be rolled back too
    for pid in ("leader-1", "tank-1", "healer-1", "dps-1"):
        s = gp.player_summary(conn, pid)
        assert (s["level"], s["xp"], s["gold"], s["reputation"]) == (1, 0, 0, 0)
    run_row = conn.execute("SELECT status, ended_at, reward_gold_each, reward_xp_each FROM runs WHERE run_id = 'run-a'").fetchone()
    assert tuple(run_row) == ("IN_PROGRESS", None, 0, 0)
    assert gp.party_summary(conn, "party-a")["status"] == "IN_RUN"
    assert all(m["ready"] for m in gp.party_summary(conn, "party-a")["members"])
    assert not conn.in_transaction
    conn.execute("DROP TRIGGER fail_player")
    out = gp.complete_run(conn, "run-a", 1300.0)
    assert out["total_gold"] == 1447 and out["gold_each"] == 361
    assert gp.player_summary(conn, "leader-1")["gold"] == 361
    assert gp.party_summary(conn, "party-a")["status"] == "FORMING"


def test_complete_run_conditional_race_guard() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 0.0)
    gp.accept_invite(conn, "party-a", "tank-1", 1.0)
    gp.set_ready(conn, "party-a", "leader-1", 2.0)
    gp.set_ready(conn, "party-a", "tank-1", 2.0)
    gp.start_run(conn, "run-a", "party-a", "NORMAL", 100.0)
    proxy = _RaceConnection(conn, "UPDATE runs SET status = 'COMPLETED'")
    with pytest.raises(gp.RunStateError):
        gp.complete_run(proxy, "run-a", 200.0)
    assert proxy.intercepted == 1
    for pid in ("leader-1", "tank-1"):
        s = gp.player_summary(conn, pid)
        assert (s["level"], s["xp"], s["gold"], s["reputation"]) == (1, 0, 0, 0)
    assert gp.party_summary(conn, "party-a")["status"] == "IN_RUN"
    assert all(m["ready"] for m in gp.party_summary(conn, "party-a")["members"])
    assert not conn.in_transaction
    out = gp.complete_run(conn, "run-a", 200.0)
    assert out["gold_each"] == 122


# -- loot --------------------------------------------------------------------
def test_add_loot_guards_and_validation() -> None:
    conn = _fresh()
    _world(conn)
    _completed_run(conn)
    gp.create_party(conn, "party-b", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-b", "tank-1", 0.0)
    gp.accept_invite(conn, "party-b", "tank-1", 1.0)
    gp.set_ready(conn, "party-b", "leader-1", 2.0)
    gp.set_ready(conn, "party-b", "tank-1", 2.0)
    gp.start_run(conn, "run-b", "party-b", "NORMAL", 2000.0)
    with pytest.raises(gp.UnknownRun):
        gp.add_loot(conn, "loot-a", "run-x", "item-sword", 1, 2000.0)
    with pytest.raises(gp.RunStateError):
        gp.add_loot(conn, "loot-a", "run-b", "item-sword", 1, 2000.0)
    assert conn.execute("SELECT COUNT(*) FROM loot").fetchone()[0] == 0
    gp.add_loot(conn, "loot-a", "run-a", "  item-sword  ", 2, 2000.0)
    row = conn.execute("SELECT loot_id, run_id, item, qty FROM loot WHERE loot_id = 'loot-a'").fetchone()
    assert tuple(row) == ("loot-a", "run-a", "  item-sword  ", 2)
    with pytest.raises(gp.DuplicateLoot):
        gp.add_loot(conn, "loot-a", "run-a", "item-sword", 1, 2001.0)
    with pytest.raises(gp.RunStateError):
        gp.add_loot(conn, "loot-a", "run-b", "item-sword", 1, 2001.0)  # state check precedes duplicate


def test_loot_claims_inventory_and_isolation() -> None:
    conn = _fresh()
    _world(conn)
    _completed_run(conn)
    gp.add_loot(conn, "loot-a", "run-a", "item-sword", 2, 2000.0)
    gp.add_loot(conn, "loot-b", "run-a", "item-sword", 3, 2000.0)
    gp.add_loot(conn, "loot-c", "run-a", "item-shield", 1, 2000.0)
    with pytest.raises(gp.UnknownLoot):
        gp.claim_loot(conn, "loot-x", "leader-1", 2001.0)
    with pytest.raises(gp.UnknownMember):
        gp.claim_loot(conn, "loot-a", "outsider-1", 2001.0)
    out = gp.claim_loot(conn, "loot-a", "tank-1", 2002.0)
    assert list(out) == ["loot_id", "player_id", "item", "qty"]
    assert out == {"loot_id": "loot-a", "player_id": "tank-1", "item": "item-sword", "qty": 2}
    with pytest.raises(gp.DuplicateClaim):
        gp.claim_loot(conn, "loot-a", "leader-1", 2003.0)
    with pytest.raises(gp.DuplicateClaim):
        gp.claim_loot(conn, "loot-a", "tank-1", 2003.0)
    assert gp.player_summary(conn, "tank-1")["items"] == 2
    assert gp.player_summary(conn, "leader-1")["items"] == 0
    gp.claim_loot(conn, "loot-b", "tank-1", 2004.0)
    assert gp.player_summary(conn, "tank-1")["items"] == 5
    assert conn.execute("SELECT qty FROM inventory WHERE player_id = 'tank-1' AND item = 'item-sword'").fetchone()[0] == 5
    gp.claim_loot(conn, "loot-c", "tank-1", 2005.0)
    assert gp.player_summary(conn, "tank-1")["items"] == 6
    assert conn.execute(
        "SELECT claimed_at FROM loot_claims WHERE loot_id = 'loot-a'"
    ).fetchone()[0] == 2002.0
    with pytest.raises(gp.DuplicateClaim):
        gp.claim_loot(conn, "loot-c", "leader-1", 2006.0)
    assert gp.player_summary(conn, "leader-1")["items"] == 0


def test_claim_loot_run_state_error_precedence() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-b", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-b", "tank-1", 0.0)
    gp.accept_invite(conn, "party-b", "tank-1", 1.0)
    gp.set_ready(conn, "party-b", "leader-1", 2.0)
    gp.set_ready(conn, "party-b", "tank-1", 2.0)
    gp.start_run(conn, "run-b", "party-b", "NORMAL", 100.0)
    conn.execute("INSERT INTO loot (loot_id, run_id, item, qty) VALUES ('loot-z', 'run-b', 'item-sword', 1)")
    with pytest.raises(gp.RunStateError):
        gp.claim_loot(conn, "loot-z", "outsider-1", 101.0)  # run state precedes membership
    with pytest.raises(gp.UnknownLoot):
        gp.claim_loot(conn, "loot-x", "outsider-1", 101.0)


def test_loot_claim_after_leave_and_newcomer_denied() -> None:
    conn = _fresh()
    _world(conn)
    _completed_run(conn)
    gp.add_loot(conn, "loot-a", "run-a", "item-sword", 2, 2000.0)
    assert gp.leave_party(conn, "party-a", "dps-1", 2001.0) == "leader-1"
    gp.invite_member(conn, "party-a", "outsider-1", 2002.0)
    assert gp.accept_invite(conn, "party-a", "outsider-1", 2003.0) == 4
    with pytest.raises(gp.UnknownMember):
        gp.claim_loot(conn, "loot-a", "outsider-1", 2004.0)
    out = gp.claim_loot(conn, "loot-a", "dps-1", 2005.0)
    assert out["qty"] == 2
    assert gp.player_summary(conn, "dps-1")["runs_completed"] == 1
    assert gp.player_summary(conn, "dps-1")["items"] == 2
    assert gp.player_summary(conn, "outsider-1")["runs_completed"] == 0


# -- kick / leave / transfer -------------------------------------------------
def test_kick_member_guards_and_precedence() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "dragon_lair", 4, 0.0)
    for i, pid in enumerate(("tank-1", "healer-1", "dps-1")):
        gp.invite_member(conn, "party-a", pid, float(i))
        gp.accept_invite(conn, "party-a", pid, float(i) + 1.0)
    with pytest.raises(gp.UnknownParty):
        gp.kick_member(conn, "party-x", "leader-1", "tank-1", 10.0)
    with pytest.raises(gp.NotLeader):
        gp.kick_member(conn, "party-a", "tank-1", "healer-1", 10.0)
    with pytest.raises(gp.NotLeader):
        gp.kick_member(conn, "party-a", "ghost-9", "tank-1", 10.0)
    with pytest.raises(gp.CannotKickLeader):
        gp.kick_member(conn, "party-a", "leader-1", "leader-1", 10.0)
    with pytest.raises(gp.UnknownMember):
        gp.kick_member(conn, "party-a", "leader-1", "outsider-1", 10.0)
    assert gp.kick_member(conn, "party-a", "leader-1", "healer-1", 11.0) == 3
    with pytest.raises(gp.UnknownMember):
        gp.kick_member(conn, "party-a", "leader-1", "healer-1", 12.0)
    assert [m["player_id"] for m in gp.party_summary(conn, "party-a")["members"]] == [
        "leader-1", "tank-1", "dps-1"]
    gp.invite_member(conn, "party-a", "healer-1", 13.0)
    assert gp.accept_invite(conn, "party-a", "healer-1", 14.0) == 4
    for pid in ("leader-1", "tank-1", "dps-1", "healer-1"):
        gp.set_ready(conn, "party-a", pid, 20.0)
    gp.start_run(conn, "run-a", "party-a", "NORMAL", 30.0)
    with pytest.raises(gp.NotLeader):
        gp.kick_member(conn, "party-a", "tank-1", "healer-1", 31.0)  # leader check precedes state
    with pytest.raises(gp.PartyStateError):
        gp.kick_member(conn, "party-a", "leader-1", "leader-1", 31.0)  # state check precedes CannotKickLeader
    with pytest.raises(gp.PartyStateError):
        gp.kick_member(conn, "party-a", "leader-1", "tank-1", 31.0)


def test_kick_member_conditional_delete_race_guard() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 3, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 0.0)
    gp.accept_invite(conn, "party-a", "tank-1", 1.0)
    proxy = _RaceConnection(conn, "DELETE FROM party_members WHERE party_id = ? AND player_id = ?")
    with pytest.raises(gp.UnknownMember):
        gp.kick_member(proxy, "party-a", "leader-1", "tank-1", 10.0)
    assert proxy.intercepted == 1
    assert gp.party_summary(conn, "party-a")["members"][1]["player_id"] == "tank-1"
    assert not conn.in_transaction
    assert gp.kick_member(conn, "party-a", "leader-1", "tank-1", 11.0) == 1


def test_leave_party_leadership_transfer_and_disband() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "dragon_lair", 4, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 10.0)
    gp.accept_invite(conn, "party-a", "tank-1", 11.0)
    gp.invite_member(conn, "party-a", "healer-1", 12.0)
    gp.accept_invite(conn, "party-a", "healer-1", 13.0)
    gp.invite_member(conn, "party-a", "dps-1", 14.0)
    gp.accept_invite(conn, "party-a", "dps-1", 15.0)
    with pytest.raises(gp.UnknownParty):
        gp.leave_party(conn, "party-x", "leader-1", 16.0)
    with pytest.raises(gp.UnknownMember):
        gp.leave_party(conn, "party-a", "outsider-1", 16.0)
    assert gp.leave_party(conn, "party-a", "dps-1", 17.0) == "leader-1"
    assert gp.leave_party(conn, "party-a", "leader-1", 18.0) == "tank-1"
    s = gp.party_summary(conn, "party-a")
    assert s["leader_id"] == "tank-1"
    assert s["members"] == [
        {"player_id": "tank-1", "role": "LEADER", "ready": False, "level": 1},
        {"player_id": "healer-1", "role": "MEMBER", "ready": False, "level": 1},
    ]
    # a pending invitation for the eventual disbanded party is blocked by PartyStateError
    gp.invite_member(conn, "party-a", "outsider-1", 18.5)
    assert gp.kick_member(conn, "party-a", "tank-1", "healer-1", 19.0) == 1
    assert gp.leave_party(conn, "party-a", "tank-1", 20.0) == ""
    s = gp.party_summary(conn, "party-a")
    assert s["status"] == "DISBANDED" and s["members"] == [] and s["leader_id"] == "tank-1"
    with pytest.raises(gp.PartyStateError):
        gp.leave_party(conn, "party-a", "tank-1", 21.0)
    with pytest.raises(gp.PartyStateError):
        gp.accept_invite(conn, "party-a", "outsider-1", 21.0)
    with pytest.raises(gp.PartyStateError):
        gp.invite_member(conn, "party-a", "outsider-1", 21.0)
    with pytest.raises(gp.PartyStateError):
        gp.set_ready(conn, "party-a", "tank-1", 21.0)
    with pytest.raises(gp.PartyStateError):
        gp.start_run(conn, "run-a", "party-a", "NORMAL", 21.0)
    # leave during IN_RUN -> PartyStateError; after completion the party is FORMING again
    gp.create_party(conn, "party-b", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-b", "tank-1", 0.0)
    gp.accept_invite(conn, "party-b", "tank-1", 1.0)
    gp.set_ready(conn, "party-b", "leader-1", 2.0)
    gp.set_ready(conn, "party-b", "tank-1", 2.0)
    gp.start_run(conn, "run-b", "party-b", "NORMAL", 30.0)
    with pytest.raises(gp.PartyStateError):
        gp.leave_party(conn, "party-b", "tank-1", 31.0)
    gp.complete_run(conn, "run-b", 32.0)
    assert gp.leave_party(conn, "party-b", "leader-1", 33.0) == "tank-1"


def test_leave_party_tie_break_by_player_id() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 4, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 0.0)
    gp.invite_member(conn, "party-a", "healer-1", 0.0)
    gp.accept_invite(conn, "party-a", "healer-1", 5.0)
    gp.accept_invite(conn, "party-a", "tank-1", 5.0)
    assert gp.leave_party(conn, "party-a", "leader-1", 6.0) == "healer-1"
    s = gp.party_summary(conn, "party-a")
    assert [m["player_id"] for m in s["members"]] == ["healer-1", "tank-1"]
    assert s["members"][0]["role"] == "LEADER" and s["members"][1]["role"] == "MEMBER"


def test_leave_party_rolls_back_on_midway_error() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 3, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 0.0)
    gp.accept_invite(conn, "party-a", "tank-1", 1.0)
    gp.invite_member(conn, "party-a", "healer-1", 2.0)
    gp.accept_invite(conn, "party-a", "healer-1", 3.0)
    conn.execute(
        "CREATE TRIGGER fail_leader BEFORE UPDATE OF leader_id ON parties WHEN NEW.party_id = 'party-a' "
        "BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        gp.leave_party(conn, "party-a", "leader-1", 10.0)
    s = gp.party_summary(conn, "party-a")
    assert s["leader_id"] == "leader-1"
    assert [(m["player_id"], m["role"]) for m in s["members"]] == [
        ("leader-1", "LEADER"), ("tank-1", "MEMBER"), ("healer-1", "MEMBER")]
    assert not conn.in_transaction
    conn.execute("DROP TRIGGER fail_leader")
    assert gp.leave_party(conn, "party-a", "leader-1", 11.0) == "tank-1"
    assert gp.party_summary(conn, "party-a")["leader_id"] == "tank-1"


def test_create_party_accept_invite_and_start_run_roll_back_on_midway_error() -> None:
    conn = _fresh()
    _world(conn)
    conn.execute(
        "CREATE TRIGGER fail_member BEFORE INSERT ON party_members WHEN NEW.party_id = 'party-a' "
        "BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 0.0)
    assert conn.execute("SELECT COUNT(*) FROM parties WHERE party_id = 'party-a'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM party_members WHERE party_id = 'party-a'").fetchone()[0] == 0
    assert not conn.in_transaction
    conn.execute("DROP TRIGGER fail_member")
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-a", "tank-1", 1.0)
    conn.execute(
        "CREATE TRIGGER fail_member2 BEFORE INSERT ON party_members WHEN NEW.player_id = 'tank-1' "
        "BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        gp.accept_invite(conn, "party-a", "tank-1", 2.0)
    st = conn.execute(
        "SELECT status FROM invitations WHERE party_id = 'party-a' AND player_id = 'tank-1'"
    ).fetchone()["status"]
    assert st == "PENDING"
    assert conn.execute("SELECT COUNT(*) FROM party_members WHERE party_id = 'party-a'").fetchone()[0] == 1
    assert not conn.in_transaction
    conn.execute("DROP TRIGGER fail_member2")
    assert gp.accept_invite(conn, "party-a", "tank-1", 3.0) == 2
    gp.set_ready(conn, "party-a", "leader-1", 4.0)
    gp.set_ready(conn, "party-a", "tank-1", 4.0)
    conn.execute(
        "CREATE TRIGGER fail_party BEFORE UPDATE OF status ON parties WHEN NEW.status = 'IN_RUN' "
        "BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        gp.start_run(conn, "run-a", "party-a", "NORMAL", 5.0)
    assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM run_members").fetchone()[0] == 0
    assert gp.party_summary(conn, "party-a")["status"] == "FORMING"
    assert not conn.in_transaction
    conn.execute("DROP TRIGGER fail_party")
    assert gp.start_run(conn, "run-a", "party-a", "NORMAL", 6.0) == "run-a"


def test_player_summary_and_party_summary_details() -> None:
    conn = _fresh()
    _world(conn)
    _completed_run(conn)  # 4 members dragon HEROIC: all reach level 3
    s = gp.player_summary(conn, "tank-1")
    assert s == {"player_id": "tank-1", "name": "tank-1", "level": 3, "xp": 140, "gold": 361,
                 "reputation": 1, "runs_completed": 1, "items": 0}
    p = gp.party_summary(conn, "party-a")
    assert list(p) == ["party_id", "leader_id", "dungeon", "size_limit", "status", "members"]
    assert p["status"] == "FORMING"
    assert p["members"] == [
        {"player_id": "leader-1", "role": "LEADER", "ready": False, "level": 3},
        {"player_id": "tank-1", "role": "MEMBER", "ready": False, "level": 3},
        {"player_id": "healer-1", "role": "MEMBER", "ready": False, "level": 3},
        {"player_id": "dps-1", "role": "MEMBER", "ready": False, "level": 3},
    ]
    gp.set_ready(conn, "party-a", "tank-1", 2000.0)
    p = gp.party_summary(conn, "party-a")
    assert [m["ready"] for m in p["members"]] == [False, True, False, False]
    # IN_PROGRESS runs are not counted in runs_completed
    for pid in ("leader-1", "tank-1", "healer-1", "dps-1"):
        gp.set_ready(conn, "party-a", pid, 2001.0)
    gp.start_run(conn, "run-b", "party-a", "NORMAL", 2002.0)
    assert gp.player_summary(conn, "leader-1")["runs_completed"] == 1
    gp.complete_run(conn, "run-b", 2003.0)
    assert gp.player_summary(conn, "leader-1")["runs_completed"] == 2
    assert gp.player_summary(conn, "outsider-1")["runs_completed"] == 0


def test_multi_connection_isolation() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "game.db")
        c1 = sqlite3.connect(path)
        gp.init_db(c1)
        c2 = sqlite3.connect(path)
        gp.init_db(c2)
        gp.register_player(c1, "leader-1", "Leader", 0.0)
        gp.register_player(c1, "tank-1", "Tank", 0.0)
        gp.create_party(c1, "party-a", "leader-1", "goblin_cave", 2, 0.0)
        gp.invite_member(c1, "party-a", "tank-1", 10.0)
        row = c2.execute(
            "SELECT status, expires_at FROM invitations WHERE party_id = 'party-a' AND player_id = 'tank-1'"
        ).fetchone()
        assert (row["status"], float(row["expires_at"])) == ("PENDING", 70.0)
        assert gp.accept_invite(c2, "party-a", "tank-1", 20.0) == 2
        assert gp.party_summary(c1, "party-a")["members"][1]["player_id"] == "tank-1"
        with pytest.raises(gp.DuplicateParty):
            gp.create_party(c1, "party-a", "leader-1", "goblin_cave", 2, 30.0)
        assert gp.party_summary(c2, "party-a")["status"] == "FORMING"
        gp.set_ready(c1, "party-a", "leader-1", 31.0)
        gp.set_ready(c1, "party-a", "tank-1", 31.0)
        assert gp.start_run(c2, "run-a", "party-a", "NORMAL", 32.0) == "run-a"
        assert gp.party_summary(c1, "party-a")["status"] == "IN_RUN"
        c1.close()
        c2.close()


def test_multiple_parties_are_isolated() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "goblin_cave", 3, 0.0)
    gp.create_party(conn, "party-b", "tank-1", "goblin_cave", 2, 0.0)
    gp.invite_member(conn, "party-a", "dps-1", 0.0)
    gp.invite_member(conn, "party-b", "dps-1", 0.0)
    assert gp.accept_invite(conn, "party-a", "dps-1", 1.0) == 2
    st_b = conn.execute(
        "SELECT status FROM invitations WHERE party_id = 'party-b' AND player_id = 'dps-1'"
    ).fetchone()["status"]
    assert st_b == "PENDING"
    assert gp.invite_member(conn, "party-a", "dps-2", 2.0) is None
    gp.accept_invite(conn, "party-a", "dps-2", 3.0)
    out = gp.set_ready(conn, "party-a", "dps-1", 4.0)
    assert out == {"ready": 1, "total": 3}
    assert gp.party_summary(conn, "party-b")["members"] == [
        {"player_id": "tank-1", "role": "LEADER", "ready": False, "level": 1}]
    # a player may belong to several parties at once
    assert gp.accept_invite(conn, "party-b", "dps-1", 5.0) == 2
    assert gp.party_summary(conn, "party-b")["members"][1]["player_id"] == "dps-1"
    assert gp.party_summary(conn, "party-b")["members"][1]["ready"] is False
    assert gp.party_summary(conn, "party-a")["members"][1]["player_id"] == "dps-1"
    gp.set_ready(conn, "party-a", "leader-1", 6.0)
    gp.set_ready(conn, "party-a", "dps-2", 6.0)
    gp.start_run(conn, "run-a", "party-a", "NORMAL", 7.0)
    assert gp.party_summary(conn, "party-b")["status"] == "FORMING"
    assert gp.party_summary(conn, "party-a")["status"] == "IN_RUN"
    assert gp.player_summary(conn, "dps-1")["level"] == 1


def test_end_to_end_full_workflow() -> None:
    conn = _fresh()
    _world(conn)
    gp.create_party(conn, "party-a", "leader-1", "dragon_lair", 5, 0.0)
    for i, pid in enumerate(("tank-1", "healer-1", "dps-1", "dps-2")):
        gp.invite_member(conn, "party-a", pid, 10.0 + i)
        gp.accept_invite(conn, "party-a", pid, 11.0 + i)
    for pid in ("leader-1", "tank-1", "healer-1", "dps-1", "dps-2"):
        assert gp.set_ready(conn, "party-a", pid, 20.0)["total"] == 5
    gp.start_run(conn, "run-a", "party-a", "HEROIC", 100.0)
    out = gp.complete_run(conn, "run-a", 1100.0)  # duration 1000 <= 1200 -> bonus
    assert out["total_gold"] == 1447
    assert out["gold_each"] == 289  # 1447 // 5
    assert out["xp_each"] == 460
    assert out["levels_gained"] == {"leader-1": 2, "tank-1": 2, "healer-1": 2, "dps-1": 2, "dps-2": 2}
    gp.add_loot(conn, "loot-a", "run-a", "item-sword", 2, 1200.0)
    gp.add_loot(conn, "loot-b", "run-a", "item-shield", 1, 1200.0)
    gp.claim_loot(conn, "loot-a", "dps-1", 1210.0)
    gp.claim_loot(conn, "loot-b", "dps-2", 1211.0)
    assert gp.leave_party(conn, "party-a", "dps-1", 1220.0) == "leader-1"
    assert gp.leave_party(conn, "party-a", "leader-1", 1221.0) == "tank-1"
    assert gp.kick_member(conn, "party-a", "tank-1", "healer-1", 1222.0) == 2
    s = gp.party_summary(conn, "party-a")
    assert s["leader_id"] == "tank-1" and s["status"] == "FORMING"
    assert [(m["player_id"], m["role"], m["ready"], m["level"]) for m in s["members"]] == [
        ("tank-1", "LEADER", False, 3), ("dps-2", "MEMBER", False, 3)]
    p = gp.player_summary(conn, "dps-1")
    assert (p["level"], p["xp"], p["gold"], p["reputation"], p["runs_completed"], p["items"]) == (
        3, 160, 289, 1, 1, 2)
    p = gp.player_summary(conn, "dps-2")
    assert (p["level"], p["xp"], p["gold"], p["reputation"], p["runs_completed"], p["items"]) == (
        3, 160, 289, 1, 1, 1)
    p = gp.player_summary(conn, "leader-1")
    assert (p["level"], p["xp"], p["gold"], p["reputation"], p["runs_completed"], p["items"]) == (
        3, 160, 289, 2, 1, 0)
    p = gp.player_summary(conn, "tank-1")
    assert (p["level"], p["xp"], p["gold"], p["reputation"]) == (3, 160, 289, 1)
    p = gp.player_summary(conn, "healer-1")
    assert (p["level"], p["xp"], p["gold"], p["reputation"], p["items"]) == (3, 160, 289, 1, 0)
    with pytest.raises(gp.NotEnoughMembers):
        gp.start_run(conn, "run-b", "party-a", "NORMAL", 1300.0)
