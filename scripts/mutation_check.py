#!/usr/bin/env python3
"""Mutation testing for #16922: apply semantic mutants to the reference module and require every one to be killed.

Writes docs/mutation_report.json with per-mutant label, module, description, status and failing tests.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

TASK_ROOT = Path(__file__).resolve().parents[1]
MODULE = "app/game_party_workflow.py"

MUTANTS = [
    # -- constants and dungeon table -----------------------------------------
    {
        "label": "accept_window_30",
        "description": "ACCEPT_WINDOW_SEC is 30 instead of 60",
        "old": "ACCEPT_WINDOW_SEC = 60",
        "new": "ACCEPT_WINDOW_SEC = 30",
    },
    {
        "label": "difficulties_drop_heroic",
        "description": "DIFFICULTIES omits HEROIC",
        "old": 'DIFFICULTIES = ("NORMAL", "HEROIC")',
        "new": 'DIFFICULTIES = ("NORMAL",)',
    },
    {
        "label": "goblin_base_gold_200",
        "description": "goblin_cave base_gold is 200 instead of 203 (erases the +50 rounding case)",
        "old": '"base_gold": 203',
        "new": '"base_gold": 200',
    },
    {
        "label": "ice_base_gold_350",
        "description": "ice_keep base_gold is 350 instead of 353",
        "old": '"base_gold": 353',
        "new": '"base_gold": 350',
    },
    {
        "label": "dragon_base_gold_600",
        "description": "dragon_lair base_gold is 600 instead of 603",
        "old": '"base_gold": 603',
        "new": '"base_gold": 600',
    },
    {
        "label": "goblin_base_xp_63",
        "description": "goblin_cave base_xp is 63 instead of 60",
        "old": '"base_xp": 60',
        "new": '"base_xp": 63',
    },
    {
        "label": "ice_base_xp_101",
        "description": "ice_keep base_xp is 101 instead of 100",
        "old": '"base_xp": 100',
        "new": '"base_xp": 101',
    },
    {
        "label": "dragon_base_xp_181",
        "description": "dragon_lair base_xp is 181 instead of 180",
        "old": '"base_xp": 180',
        "new": '"base_xp": 181',
    },
    {
        "label": "goblin_par_601",
        "description": "goblin_cave par_sec is 601 instead of 600",
        "old": '"par_sec": 600',
        "new": '"par_sec": 601',
    },
    {
        "label": "ice_par_899",
        "description": "ice_keep par_sec is 899 instead of 900",
        "old": '"par_sec": 900',
        "new": '"par_sec": 899',
    },
    {
        "label": "dragon_par_1199",
        "description": "dragon_lair par_1200 becomes 1199 (par boundary no longer inclusive)",
        "old": '"par_sec": 1200',
        "new": '"par_sec": 1199',
    },
    {
        "label": "goblin_min_players_1",
        "description": "goblin_cave min_players is 1 instead of 2",
        "old": '"min_players": 2, "max_players": 4',
        "new": '"min_players": 1, "max_players": 4',
    },
    {
        "label": "goblin_max_players_5",
        "description": "goblin_cave max_players is 5 instead of 4",
        "old": '"min_players": 2, "max_players": 4',
        "new": '"min_players": 2, "max_players": 5',
    },
    {
        "label": "ice_min_players_2",
        "description": "ice_keep min_players is 2 instead of 3",
        "old": '"min_players": 3, "max_players": 5',
        "new": '"min_players": 2, "max_players": 5',
    },
    {
        "label": "ice_max_players_4",
        "description": "ice_keep max_players is 4 instead of 5",
        "old": '"min_players": 3, "max_players": 5',
        "new": '"min_players": 3, "max_players": 4',
    },
    {
        "label": "dragon_min_players_3",
        "description": "dragon_lair min_players is 3 instead of 4",
        "old": '"min_players": 4, "max_players": 5',
        "new": '"min_players": 3, "max_players": 5',
    },
    {
        "label": "dragon_max_players_4",
        "description": "dragon_lair max_players is 4 instead of 5",
        "old": '"min_players": 4, "max_players": 5',
        "new": '"min_players": 4, "max_players": 4',
    },
    # -- schema CHECKs, defaults and indexes ---------------------------------
    {
        "label": "schema_level_default_2",
        "description": "players.level default is 2 instead of 1",
        "old": "level INTEGER NOT NULL DEFAULT 1 CHECK(level >= 1),",
        "new": "level INTEGER NOT NULL DEFAULT 2 CHECK(level >= 1),",
    },
    {
        "label": "schema_level_check_relaxed",
        "description": "players.level CHECK allows 0",
        "old": "CHECK(level >= 1),",
        "new": "CHECK(level >= 0),",
    },
    {
        "label": "schema_reputation_check_relaxed",
        "description": "players.reputation CHECK allows negatives",
        "old": "CHECK(reputation >= 0)",
        "new": "CHECK(reputation >= -100)",
    },
    {
        "label": "schema_ready_check_relaxed",
        "description": "party_members.ready CHECK allows 2",
        "old": "CHECK(ready IN (0, 1)),",
        "new": "CHECK(ready IN (0, 1, 2)),",
    },
    {
        "label": "schema_loot_qty_check_relaxed",
        "description": "loot.qty CHECK allows 0",
        "old": "qty INTEGER NOT NULL CHECK(qty >= 1)",
        "new": "qty INTEGER NOT NULL CHECK(qty >= 0)",
    },
    {
        "label": "schema_idx_runs_party_short",
        "description": "idx_runs_party indexes only party_id (drops status column)",
        "old": "CREATE INDEX IF NOT EXISTS idx_runs_party ON runs (party_id, status);",
        "new": "CREATE INDEX IF NOT EXISTS idx_runs_party ON runs (party_id);",
    },
    {
        "label": "schema_idx_inventory_wrong_column",
        "description": "idx_inventory_player indexes qty instead of player_id",
        "old": "CREATE INDEX IF NOT EXISTS idx_inventory_player ON inventory (player_id);",
        "new": "CREATE INDEX IF NOT EXISTS idx_inventory_player ON inventory (qty);",
    },
    # -- input validation guards ---------------------------------------------
    {
        "label": "whitespace_id_allowed",
        "description": "_require_id accepts whitespace-only strings (uses 'not value' instead of 'not value.strip()')",
        "old": "if not isinstance(value, str) or not value.strip():",
        "new": "if not isinstance(value, str) or not value:",
    },
    {
        "label": "nonstr_id_attribute_error",
        "description": "_require_id drops the isinstance(str) guard (non-str ids leak AttributeError)",
        "old": "if not isinstance(value, str) or not value.strip():",
        "new": "if not value.strip():",
    },
    {
        "label": "bool_now_accepted",
        "description": "_require_now accepts bool True/False as a timestamp",
        "old": "if isinstance(value, bool) or not isinstance(value, (int, float)):",
        "new": "if not isinstance(value, (int, float)):",
    },
    {
        "label": "nan_now_accepted",
        "description": "_require_now skips the math.isfinite check (NaN/Inf accepted)",
        "old": "if not math.isfinite(real):",
        "new": "if False:",
    },
    {
        "label": "qty_bool_accepted",
        "description": "_require_qty accepts bool True as qty 1",
        "old": "if isinstance(value, bool) or not isinstance(value, int) or value < 1:",
        "new": "if not isinstance(value, int) or value < 1:",
    },
    {
        "label": "qty_float_accepted",
        "description": "_require_qty accepts float quantities such as 1.5",
        "old": "if isinstance(value, bool) or not isinstance(value, int) or value < 1:",
        "new": "if isinstance(value, bool) or value < 1:",
    },
    {
        "label": "size_limit_float_allowed",
        "description": "create_party accepts float size_limit inside the numeric range",
        "old": '        or not isinstance(size_limit, int)\n',
        "new": "        or False\n",
    },
    {
        "label": "size_limit_min_off_by_one",
        "description": "create_party rejects only one below min_players (min-1 accepted)",
        "old": '        or size_limit < spec["min_players"]\n',
        "new": '        or size_limit < spec["min_players"] - 1\n',
    },
    {
        "label": "size_limit_max_off_by_one",
        "description": "create_party accepts max_players + 1",
        "old": '        or size_limit > spec["max_players"]\n',
        "new": '        or size_limit > spec["max_players"] + 1\n',
    },
    {
        "label": "dungeon_check_dropped",
        "description": "create_party drops the InvalidDungeon vocabulary check (unknown dungeon leaks KeyError)",
        "old": "if not isinstance(dungeon, str) or dungeon not in DUNGEONS:",
        "new": "if False:",
    },
    {
        "label": "difficulty_check_dropped",
        "description": "start_run drops the InvalidDifficulty vocabulary check",
        "old": "if not isinstance(difficulty, str) or difficulty not in DIFFICULTIES:",
        "new": "if False:",
    },
    # -- register_player / create_party --------------------------------------
    {
        "label": "duplicate_player_dropped",
        "description": "register_player skips the pre-check (duplicate leaks IntegrityError)",
        "old": '    if conn.execute("SELECT 1 FROM players WHERE player_id = ?", (player_id,)).fetchone() is not None:\n'
               "        raise DuplicatePlayer(player_id)",
        "new": "    if False:\n        raise DuplicatePlayer(player_id)",
    },
    {
        "label": "register_initial_level_2",
        "description": "register_player inserts level 2 instead of level 1",
        "old": '"INSERT INTO players (player_id, name, level, xp, gold, reputation) VALUES (?, ?, 1, 0, 0, 0)",',
        "new": '"INSERT INTO players (player_id, name, level, xp, gold, reputation) VALUES (?, ?, 2, 0, 0, 0)",',
    },
    {
        "label": "register_name_trimmed",
        "description": "register_player trims the stored name (spec says store verbatim)",
        "old": "            (player_id, name),\n        )\n\n\ndef create_party(",
        "new": "            (player_id, name.strip()),\n        )\n\n\ndef create_party(",
    },
    {
        "label": "duplicate_party_dropped",
        "description": "create_party skips the pre-check (duplicate leaks IntegrityError)",
        "old": '    if conn.execute("SELECT 1 FROM parties WHERE party_id = ?", (party_id,)).fetchone() is not None:\n'
               "        raise DuplicateParty(party_id)",
        "new": "    if False:\n        raise DuplicateParty(party_id)",
    },
    {
        "label": "leader_role_member",
        "description": "create_party inserts the leader with role MEMBER",
        "old": "\"INSERT INTO party_members (party_id, player_id, role, ready, joined_at) VALUES (?, ?, 'LEADER', 0, ?)\",",
        "new": "\"INSERT INTO party_members (party_id, player_id, role, ready, joined_at) VALUES (?, ?, 'MEMBER', 0, ?)\",",
    },
    # -- invite_member -------------------------------------------------------
    {
        "label": "invite_state_check_dropped",
        "description": "invite_member accepts invitations into a non-FORMING party",
        "old": '    if party["status"] != "FORMING":\n'
               '        raise PartyStateError(str(party["status"]))\n'
               "    if _member(conn, party_id, player_id) is not None:\n"
               "        raise AlreadyMember(player_id)\n"
               '    if len(_members(conn, party_id)) >= int(party["size_limit"]):',
        "new": "    if False:\n"
               '        raise PartyStateError(str(party["status"]))\n'
               "    if _member(conn, party_id, player_id) is not None:\n"
               "        raise AlreadyMember(player_id)\n"
               '    if len(_members(conn, party_id)) >= int(party["size_limit"]):',
    },
    {
        "label": "already_member_dropped",
        "description": "invite_member skips the AlreadyMember check",
        "old": "    if _member(conn, party_id, player_id) is not None:\n        raise AlreadyMember(player_id)",
        "new": "    if False:\n        raise AlreadyMember(player_id)",
    },
    {
        "label": "invite_party_full_off_by_one",
        "description": "invite_member only rejects when members exceed size_limit (allows one extra invite)",
        "old": '    if len(_members(conn, party_id)) >= int(party["size_limit"]):\n'
               "        raise PartyFull(party_id)\n"
               "    existing = conn.execute(",
        "new": '    if len(_members(conn, party_id)) > int(party["size_limit"]):\n'
               "        raise PartyFull(party_id)\n"
               "    existing = conn.execute(",
    },
    {
        "label": "duplicate_invite_dropped",
        "description": "invite_member silently replaces a PENDING invitation instead of DuplicateInvite",
        "old": '    if existing is not None and existing["status"] == "PENDING":\n        raise DuplicateInvite(player_id)',
        "new": "    if False:\n        raise DuplicateInvite(player_id)",
    },
    {
        "label": "expires_at_plus_one",
        "description": "invite_member sets expires_at = now + ACCEPT_WINDOW_SEC + 1",
        "old": "    expires_at = now_f + ACCEPT_WINDOW_SEC\n",
        "new": "    expires_at = now_f + ACCEPT_WINDOW_SEC + 1\n",
    },
    {
        "label": "reinvite_status_accepted",
        "description": "invite_member resets a re-invitation to status ACCEPTED instead of PENDING",
        "old": "\"invited_at = excluded.invited_at, expires_at = excluded.expires_at, status = 'PENDING'\",",
        "new": "\"invited_at = excluded.invited_at, expires_at = excluded.expires_at, status = 'ACCEPTED'\",",
    },
    # -- accept_invite -------------------------------------------------------
    {
        "label": "invite_not_found_dropped",
        "description": "accept_invite skips InviteNotFound (missing row leaks TypeError)",
        "old": "    if inv is None:\n        raise InviteNotFound(player_id)",
        "new": "    if False:\n        raise InviteNotFound(player_id)",
    },
    {
        "label": "accept_status_check_dropped",
        "description": "accept_invite skips the InvalidInvite status check",
        "old": '    if inv["status"] != "PENDING":\n        raise InvalidInvite(str(inv["status"]))',
        "new": "    if False:\n        raise InvalidInvite(str(inv[\"status\"]))",
    },
    {
        "label": "expiry_boundary_strict",
        "description": "accept_invite treats now == expires_at as expired (drops the inclusive boundary)",
        "old": '    if now_f > float(inv["expires_at"]):',
        "new": '    if now_f >= float(inv["expires_at"]):',
    },
    {
        "label": "expired_marks_accepted",
        "description": "expired accept marks the invitation ACCEPTED instead of EXPIRED",
        "old": "\"UPDATE invitations SET status = 'EXPIRED' WHERE party_id = ? AND player_id = ? AND status = 'PENDING'\",",
        "new": "\"UPDATE invitations SET status = 'ACCEPTED' WHERE party_id = ? AND player_id = ? AND status = 'PENDING'\",",
    },
    {
        "label": "accept_party_state_dropped",
        "description": "accept_invite skips the PartyStateError check (accepts into an IN_RUN party)",
        "old": '    if party["status"] != "FORMING":\n'
               '        raise PartyStateError(str(party["status"]))\n'
               '    if len(_members(conn, party_id)) >= int(party["size_limit"]):\n'
               "        raise PartyFull(party_id)\n"
               "    with _atomic(conn):",
        "new": "    if False:\n"
               '        raise PartyStateError(str(party["status"]))\n'
               '    if len(_members(conn, party_id)) >= int(party["size_limit"]):\n'
               "        raise PartyFull(party_id)\n"
               "    with _atomic(conn):",
    },
    {
        "label": "accept_party_full_dropped",
        "description": "accept_invite skips the PartyFull check",
        "old": '    if len(_members(conn, party_id)) >= int(party["size_limit"]):\n'
               "        raise PartyFull(party_id)\n"
               "    with _atomic(conn):\n"
               "        cur = conn.execute(",
        "new": "    if False:\n"
               "        raise PartyFull(party_id)\n"
               "    with _atomic(conn):\n"
               "        cur = conn.execute(",
    },
    {
        "label": "accept_rowcount_guard_dropped",
        "description": "accept_invite drops the conditional-update rowcount guard",
        "old": '        if cur.rowcount != 1:\n            raise InvalidInvite("invitation is no longer pending")',
        "new": '        if False:\n            raise InvalidInvite("invitation is no longer pending")',
    },
    {
        "label": "accept_returns_count_minus_one",
        "description": "accept_invite returns member count - 1",
        "old": "        count = len(_members(conn, party_id))\n    return count",
        "new": "        count = len(_members(conn, party_id)) - 1\n    return count",
    },
    {
        "label": "accept_joined_at_zero",
        "description": "accept_invite stores joined_at = 0.0 instead of the acceptance time",
        "old": "\"INSERT INTO party_members (party_id, player_id, role, ready, joined_at) VALUES (?, ?, 'MEMBER', 0, ?)\",\n"
               "            (party_id, player_id, now_f),",
        "new": "\"INSERT INTO party_members (party_id, player_id, role, ready, joined_at) VALUES (?, ?, 'MEMBER', 0, ?)\",\n"
               "            (party_id, player_id, 0.0),",
    },
    # -- set_ready -----------------------------------------------------------
    {
        "label": "set_ready_state_dropped",
        "description": "set_ready skips the PartyStateError check",
        "old": '    if party["status"] != "FORMING":\n'
               '        raise PartyStateError(str(party["status"]))\n'
               "    if _member(conn, party_id, player_id) is None:\n"
               "        raise UnknownMember(player_id)\n"
               "    with _atomic(conn):\n"
               "        conn.execute(\n"
               '            "UPDATE party_members SET ready = 1 WHERE party_id = ? AND player_id = ?", (party_id, player_id)',
        "new": "    if False:\n"
               '        raise PartyStateError(str(party["status"]))\n'
               "    if _member(conn, party_id, player_id) is None:\n"
               "        raise UnknownMember(player_id)\n"
               "    with _atomic(conn):\n"
               "        conn.execute(\n"
               '            "UPDATE party_members SET ready = 1 WHERE party_id = ? AND player_id = ?", (party_id, player_id)',
    },
    {
        "label": "set_ready_member_check_dropped",
        "description": "set_ready skips the UnknownMember check",
        "old": "    if _member(conn, party_id, player_id) is None:\n"
               "        raise UnknownMember(player_id)\n"
               "    with _atomic(conn):\n"
               "        conn.execute(\n"
               '            "UPDATE party_members SET ready = 1 WHERE party_id = ? AND player_id = ?", (party_id, player_id)',
        "new": "    if False:\n"
               "        raise UnknownMember(player_id)\n"
               "    with _atomic(conn):\n"
               "        conn.execute(\n"
               '            "UPDATE party_members SET ready = 1 WHERE party_id = ? AND player_id = ?", (party_id, player_id)',
    },
    {
        "label": "set_ready_writes_zero",
        "description": "set_ready writes ready = 0 instead of 1",
        "old": '"UPDATE party_members SET ready = 1 WHERE party_id = ? AND player_id = ?", (party_id, player_id)',
        "new": '"UPDATE party_members SET ready = 0 WHERE party_id = ? AND player_id = ?", (party_id, player_id)',
    },
    {
        "label": "set_ready_count_wrong",
        "description": "set_ready reports ready = total members",
        "old": '    return {"ready": sum(int(r["ready"]) for r in rows), "total": len(rows)}',
        "new": '    return {"ready": len(rows), "total": len(rows)}',
    },
    # -- start_run -----------------------------------------------------------
    {
        "label": "start_run_state_dropped",
        "description": "start_run skips the PartyStateError check",
        "old": '    if party["status"] != "FORMING":\n'
               '        raise PartyStateError(str(party["status"]))\n'
               "    rows = _members(conn, party_id)",
        "new": "    if False:\n"
               '        raise PartyStateError(str(party["status"]))\n'
               "    rows = _members(conn, party_id)",
    },
    {
        "label": "start_run_min_members_dropped",
        "description": "start_run skips the NotEnoughMembers check",
        "old": '    if len(rows) < spec["min_players"]:\n        raise NotEnoughMembers(party_id)',
        "new": "    if False:\n        raise NotEnoughMembers(party_id)",
    },
    {
        "label": "start_run_ready_check_dropped",
        "description": "start_run skips the NotAllReady check",
        "old": '    if any(int(r["ready"]) == 0 for r in rows):\n        raise NotAllReady(party_id)',
        "new": "    if False:\n        raise NotAllReady(party_id)",
    },
    {
        "label": "start_run_duplicate_dropped",
        "description": "start_run skips the DuplicateRun pre-check (leaks IntegrityError)",
        "old": '    if conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone() is not None:\n'
               "        raise DuplicateRun(run_id)",
        "new": "    if False:\n        raise DuplicateRun(run_id)",
    },
    {
        "label": "start_run_status_completed",
        "description": "start_run inserts the run as COMPLETED instead of IN_PROGRESS",
        "old": "\"VALUES (?, ?, ?, ?, 'IN_PROGRESS', ?, ?)\",",
        "new": "\"VALUES (?, ?, ?, ?, 'COMPLETED', ?, ?)\",",
    },
    {
        "label": "start_run_member_count_off_by_one",
        "description": "start_run records member_count = len(rows) - 1",
        "old": '(run_id, party_id, str(party["dungeon"]), difficulty, now_f, len(rows)),',
        "new": '(run_id, party_id, str(party["dungeon"]), difficulty, now_f, len(rows) - 1),',
    },
    {
        "label": "start_run_snapshot_only_first",
        "description": "start_run snapshots only the first member into run_members",
        "old": "        for r in rows:\n"
               '            conn.execute("INSERT INTO run_members (run_id, player_id) VALUES (?, ?)", (run_id, str(r["player_id"])))',
        "new": "        for r in rows[:1]:\n"
               '            conn.execute("INSERT INTO run_members (run_id, player_id) VALUES (?, ?)", (run_id, str(r["player_id"])))',
    },
    {
        "label": "start_run_rowcount_guard_dropped",
        "description": "start_run drops the conditional-update rowcount guard",
        "old": '        if cur.rowcount != 1:\n            raise PartyStateError("party is no longer FORMING")',
        "new": '        if False:\n            raise PartyStateError("party is no longer FORMING")',
    },
    # -- complete_run --------------------------------------------------------
    {
        "label": "complete_run_state_dropped",
        "description": "complete_run skips the RunStateError check",
        "old": '    if run["status"] != "IN_PROGRESS":\n        raise RunStateError(str(run["status"]))',
        "new": "    if False:\n        raise RunStateError(str(run[\"status\"]))",
    },
    {
        "label": "complete_run_started_check_dropped",
        "description": "complete_run accepts now < started_at",
        "old": '    if now_f < started_at:\n        raise ValueError("now must not precede started_at")',
        "new": '    if False:\n        raise ValueError("now must not precede started_at")',
    },
    {
        "label": "complete_run_duration_round",
        "description": "complete_run rounds duration instead of truncating with int()",
        "old": "    duration_sec = int(now_f - started_at)",
        "new": "    duration_sec = round(now_f - started_at)",
    },
    {
        "label": "complete_run_heroic_mult_15000",
        "description": "HEROIC multiplier is 15000bp instead of 20000bp",
        "old": '    mult_bp = 20000 if run["difficulty"] == "HEROIC" else 10000',
        "new": '    mult_bp = 15000 if run["difficulty"] == "HEROIC" else 10000',
    },
    {
        "label": "complete_run_normal_mult_heroic",
        "description": "NORMAL also uses the 20000bp multiplier",
        "old": '    mult_bp = 20000 if run["difficulty"] == "HEROIC" else 10000',
        "new": "    mult_bp = 20000",
    },
    {
        "label": "complete_run_gold_scale_wrong",
        "description": "total_gold divides by 1000 instead of 10000",
        "old": '    total_gold = (spec["base_gold"] * mult_bp + 5000) // 10000',
        "new": '    total_gold = (spec["base_gold"] * mult_bp + 5000) // 1000',
    },
    {
        "label": "complete_run_par_boundary_strict",
        "description": "speed bonus requires duration < par_sec instead of <=",
        "old": '    if duration_sec <= spec["par_sec"]:',
        "new": '    if duration_sec < spec["par_sec"]:',
    },
    {
        "label": "complete_run_bonus_rounding_dropped",
        "description": "speed bonus drops the +50 half-up rounding term",
        "old": "        total_gold = (total_gold * 120 + 50) // 100",
        "new": "        total_gold = (total_gold * 120) // 100",
    },
    {
        "label": "complete_run_bonus_removed",
        "description": "speed bonus uses 100% instead of 120%",
        "old": "        total_gold = (total_gold * 120 + 50) // 100",
        "new": "        total_gold = (total_gold * 100 + 50) // 100",
    },
    {
        "label": "complete_run_xp_member_term_half",
        "description": "xp_each adds 5 * count instead of 10 * count",
        "old": '    xp_each = ((spec["base_xp"] + 10 * count) * mult_bp + 5000) // 10000',
        "new": '    xp_each = ((spec["base_xp"] + 5 * count) * mult_bp + 5000) // 10000',
    },
    {
        "label": "complete_run_gold_each_ceil",
        "description": "gold_each uses ceiling division instead of floor division",
        "old": "    gold_each = total_gold // count",
        "new": "    gold_each = (total_gold + count - 1) // count",
    },
    {
        "label": "complete_run_level_up_if_once",
        "description": "level-up loop runs at most once per run (if instead of while)",
        "old": "            while xp >= level * 100:",
        "new": "            if xp >= level * 100:",
    },
    {
        "label": "complete_run_level_up_strict",
        "description": "level-up threshold is strict (xp > level * 100 instead of >=)",
        "old": "            while xp >= level * 100:",
        "new": "            while xp > level * 100:",
    },
    {
        "label": "complete_run_level_cost_50",
        "description": "level-up costs level * 50 instead of level * 100",
        "old": "            while xp >= level * 100:",
        "new": "            while xp >= level * 50:",
    },
    {
        "label": "complete_run_xp_not_accumulated",
        "description": "complete_run replaces player xp with xp_each instead of adding",
        "old": '            xp = int(row["xp"]) + xp_each',
        "new": "            xp = xp_each",
    },
    {
        "label": "complete_run_rep_leader_flat",
        "description": "leader reputation gain is 1 instead of 2",
        "old": "            rep_gain = 2 if pid == leader_id else 1",
        "new": "            rep_gain = 1",
    },
    {
        "label": "complete_run_rep_all_two",
        "description": "every member gains 2 reputation",
        "old": "            rep_gain = 2 if pid == leader_id else 1",
        "new": "            rep_gain = 2",
    },
    {
        "label": "complete_run_gold_each_plus_one",
        "description": "every member is credited gold_each + 1",
        "old": "                (level, xp, gold_each, rep_gain, pid),",
        "new": "                (level, xp, gold_each + 1, rep_gain, pid),",
    },
    {
        "label": "complete_run_levels_gained_capped",
        "description": "levels_gained caps multi-level jumps at 1",
        "old": "            levels_gained[pid] = gained",
        "new": "            levels_gained[pid] = 1 if gained else 0",
    },
    {
        "label": "complete_run_ended_at_started",
        "description": "runs.ended_at stores started_at instead of now",
        "old": "            (now_f, gold_each, xp_each, run_id),",
        "new": "            (started_at, gold_each, xp_each, run_id),",
    },
    {
        "label": "complete_run_rowcount_guard_dropped",
        "description": "complete_run drops the conditional-update rowcount guard",
        "old": '        if cur.rowcount != 1:\n            raise RunStateError("run is no longer IN_PROGRESS")',
        "new": '        if False:\n            raise RunStateError("run is no longer IN_PROGRESS")',
    },
    {
        "label": "complete_run_party_disbanded",
        "description": "complete_run sets the party to DISBANDED instead of FORMING",
        "old": "\"UPDATE parties SET status = 'FORMING' WHERE party_id = ? AND status = 'IN_RUN'\",",
        "new": "\"UPDATE parties SET status = 'DISBANDED' WHERE party_id = ? AND status = 'IN_RUN'\",",
    },
    {
        "label": "complete_run_ready_not_reset",
        "description": "complete_run sets ready = 1 instead of clearing the ready flags",
        "old": '        conn.execute("UPDATE party_members SET ready = 0 WHERE party_id = ?", (str(run["party_id"]),))',
        "new": '        conn.execute("UPDATE party_members SET ready = 1 WHERE party_id = ?", (str(run["party_id"]),))',
    },
    # -- add_loot / claim_loot -----------------------------------------------
    {
        "label": "add_loot_state_dropped",
        "description": "add_loot allows loot on an IN_PROGRESS run",
        "old": '    if run["status"] != "COMPLETED":\n'
               '        raise RunStateError(str(run["status"]))\n'
               '    if conn.execute("SELECT 1 FROM loot WHERE loot_id = ?", (loot_id,)).fetchone() is not None:',
        "new": "    if False:\n"
               '        raise RunStateError(str(run["status"]))\n'
               '    if conn.execute("SELECT 1 FROM loot WHERE loot_id = ?", (loot_id,)).fetchone() is not None:',
    },
    {
        "label": "add_loot_duplicate_dropped",
        "description": "add_loot skips the DuplicateLoot pre-check (leaks IntegrityError)",
        "old": '    if conn.execute("SELECT 1 FROM loot WHERE loot_id = ?", (loot_id,)).fetchone() is not None:\n'
               "        raise DuplicateLoot(loot_id)",
        "new": "    if False:\n        raise DuplicateLoot(loot_id)",
    },
    {
        "label": "claim_run_state_dropped",
        "description": "claim_loot skips the RunStateError check",
        "old": '    if run["status"] != "COMPLETED":\n'
               '        raise RunStateError(str(run["status"]))\n'
               '    if player_id not in _run_participants(conn, str(loot["run_id"])):',
        "new": "    if False:\n"
               '        raise RunStateError(str(run["status"]))\n'
               '    if player_id not in _run_participants(conn, str(loot["run_id"])):',
    },
    {
        "label": "claim_member_check_dropped",
        "description": "claim_loot skips the UnknownMember check against run_members",
        "old": '    if player_id not in _run_participants(conn, str(loot["run_id"])):\n        raise UnknownMember(player_id)',
        "new": "    if False:\n        raise UnknownMember(player_id)",
    },
    {
        "label": "claim_duplicate_dropped",
        "description": "claim_loot skips the DuplicateClaim pre-check (leaks IntegrityError)",
        "old": '    if conn.execute("SELECT 1 FROM loot_claims WHERE loot_id = ?", (loot_id,)).fetchone() is not None:\n'
               "        raise DuplicateClaim(loot_id)",
        "new": "    if False:\n        raise DuplicateClaim(loot_id)",
    },
    {
        "label": "claim_inventory_overwrite",
        "description": "claim_loot overwrites inventory qty instead of accumulating",
        "old": '"ON CONFLICT(player_id, item) DO UPDATE SET qty = qty + excluded.qty",',
        "new": '"ON CONFLICT(player_id, item) DO UPDATE SET qty = excluded.qty",',
    },
    {
        "label": "claim_claimed_at_zero",
        "description": "claim_loot stores claimed_at = 0.0 instead of now",
        "old": "            (loot_id, player_id, now_f),",
        "new": "            (loot_id, player_id, 0.0),",
    },
    {
        "label": "claim_returns_qty_plus_one",
        "description": "claim_loot returns qty + 1 in its result dict",
        "old": '    return {"loot_id": loot_id, "player_id": player_id, "item": str(loot["item"]), "qty": qty}',
        "new": '    return {"loot_id": loot_id, "player_id": player_id, "item": str(loot["item"]), "qty": qty + 1}',
    },
    # -- kick_member / leave_party ------------------------------------------
    {
        "label": "kick_not_leader_dropped",
        "description": "kick_member skips the NotLeader check",
        "old": '    if party["leader_id"] != leader_id:\n        raise NotLeader(leader_id)',
        "new": "    if False:\n        raise NotLeader(leader_id)",
    },
    {
        "label": "kick_state_dropped",
        "description": "kick_member skips the PartyStateError check",
        "old": '    if party["status"] != "FORMING":\n'
               '        raise PartyStateError(str(party["status"]))\n'
               "    if player_id == leader_id:\n"
               "        raise CannotKickLeader(player_id)",
        "new": "    if False:\n"
               '        raise PartyStateError(str(party["status"]))\n'
               "    if player_id == leader_id:\n"
               "        raise CannotKickLeader(player_id)",
    },
    {
        "label": "kick_leader_allowed",
        "description": "kick_member allows the leader to kick themselves",
        "old": "    if player_id == leader_id:\n        raise CannotKickLeader(player_id)",
        "new": "    if False:\n        raise CannotKickLeader(player_id)",
    },
    {
        "label": "kick_rowcount_guard_dropped",
        "description": "kick_member drops the DELETE rowcount guard (kicking a non-member succeeds)",
        "old": "        if cur.rowcount != 1:\n            raise UnknownMember(player_id)",
        "new": "        if False:\n            raise UnknownMember(player_id)",
    },
    {
        "label": "kick_returns_count_plus_one",
        "description": "kick_member returns remaining member count + 1",
        "old": "    return len(_members(conn, party_id))\n\n\ndef leave_party(",
        "new": "    return len(_members(conn, party_id)) + 1\n\n\ndef leave_party(",
    },
    {
        "label": "leave_state_dropped",
        "description": "leave_party skips the PartyStateError check (leaving during IN_RUN succeeds)",
        "old": '    if party["status"] != "FORMING":\n'
               '        raise PartyStateError(str(party["status"]))\n'
               "    if _member(conn, party_id, player_id) is None:\n"
               "        raise UnknownMember(player_id)\n"
               '    new_leader = ""',
        "new": "    if False:\n"
               '        raise PartyStateError(str(party["status"]))\n'
               "    if _member(conn, party_id, player_id) is None:\n"
               "        raise UnknownMember(player_id)\n"
               '    new_leader = ""',
    },
    {
        "label": "leave_member_check_dropped",
        "description": "leave_party skips the UnknownMember check",
        "old": "    if _member(conn, party_id, player_id) is None:\n"
               "        raise UnknownMember(player_id)\n"
               '    new_leader = ""',
        "new": "    if False:\n"
               "        raise UnknownMember(player_id)\n"
               '    new_leader = ""',
    },
    {
        "label": "leave_disband_status_forming",
        "description": "leave_party marks an empty party FORMING instead of DISBANDED",
        "old": "            conn.execute(\"UPDATE parties SET status = 'DISBANDED' WHERE party_id = ?\", (party_id,))",
        "new": "            conn.execute(\"UPDATE parties SET status = 'FORMING' WHERE party_id = ?\", (party_id,))",
    },
    {
        "label": "leave_leader_picks_latest_member",
        "description": "leadership transfer picks the latest-joined remaining member instead of the earliest",
        "old": '            new_leader = str(remaining[0]["player_id"])',
        "new": '            new_leader = str(remaining[-1]["player_id"])',
    },
    {
        "label": "leave_new_leader_role_member",
        "description": "leadership transfer leaves the new leader's role as MEMBER",
        "old": "\"UPDATE party_members SET role = 'LEADER' WHERE party_id = ? AND player_id = ?\",",
        "new": "\"UPDATE party_members SET role = 'MEMBER' WHERE party_id = ? AND player_id = ?\",",
    },
    {
        "label": "leave_leader_id_not_updated",
        "description": "leadership transfer does not update parties.leader_id",
        "old": "            conn.execute(\"UPDATE parties SET leader_id = ? WHERE party_id = ?\", (new_leader, party_id))",
        "new": "            conn.execute(\"UPDATE parties SET leader_id = leader_id WHERE party_id = ?\", (party_id,))",
    },
    {
        "label": "leave_returns_empty_always",
        "description": "leave_party always returns the empty string",
        "old": "    return new_leader\n\n\ndef player_summary(",
        "new": '    return ""\n\n\ndef player_summary(',
    },
    # -- summaries -----------------------------------------------------------
    {
        "label": "summary_runs_completed_includes_in_progress",
        "description": "player_summary counts IN_PROGRESS runs as completed",
        "old": "\"WHERE rm.player_id = ? AND r.status = 'COMPLETED'\",",
        "new": '"WHERE rm.player_id = ?",',
    },
    {
        "label": "summary_items_uses_max",
        "description": "player_summary.items uses MAX(qty) instead of SUM(qty)",
        "old": '"SELECT COALESCE(SUM(qty), 0) AS q FROM inventory WHERE player_id = ?", (player_id,)',
        "new": '"SELECT COALESCE(MAX(qty), 0) AS q FROM inventory WHERE player_id = ?", (player_id,)',
    },
    {
        "label": "party_summary_ready_int",
        "description": "party_summary reports ready as int instead of bool",
        "old": '"ready": bool(m["ready"]),',
        "new": '"ready": int(m["ready"]),',
    },
    {
        "label": "party_members_order_desc",
        "description": "party members are ordered by joined_at DESC instead of ascending",
        "old": '"WHERE party_id = ? ORDER BY joined_at, player_id",',
        "new": '"WHERE party_id = ? ORDER BY joined_at DESC, player_id",',
    },
    {
        "label": "run_participants_order_desc",
        "description": "run_members are processed in descending player_id order",
        "old": '"SELECT player_id FROM run_members WHERE run_id = ? ORDER BY player_id", (run_id,)',
        "new": '"SELECT player_id FROM run_members WHERE run_id = ? ORDER BY player_id DESC", (run_id,)',
    },
    # -- transactions --------------------------------------------------------
    {
        "label": "rollback_becomes_release",
        "description": "_atomic releases the savepoint on error instead of rolling back (partial writes persist)",
        "old": '        conn.execute("ROLLBACK TO SAVEPOINT party_workflow")',
        "new": '        conn.execute("RELEASE SAVEPOINT party_workflow")',
    },
]

_FAILED = re.compile(r"FAILED (tests/[^\s:]+::[^\s]+)")


def main() -> int:
    workdir = Path(sys.argv[1]).resolve()
    source = (workdir / MODULE).read_text(encoding="utf-8")
    results: list[dict[str, object]] = []
    for mutant in MUTANTS:
        label = str(mutant["label"])
        old = str(mutant["old"])
        new = str(mutant["new"])
        occurrences = source.count(old)
        if occurrences != 1:
            results.append({"label": label, "module": MODULE, "description": mutant["description"],
                            "status": "invalid", "reason": f"pattern occurrences: {occurrences}"})
            continue
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "work"
            shutil.copytree(workdir, copy)
            (copy / MODULE).write_text(source.replace(old, new, 1), encoding="utf-8")
            env = dict(os.environ)
            env["HARBOR_WORKDIR"] = str(copy)
            env["HARBOR_GATE_RUN"] = "1"
            env["HARBOR_MUTATION_RUN"] = "1"
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "tests/test_outputs.py", "-p", "no:cacheprovider"],
                cwd=TASK_ROOT, env=env, capture_output=True, text=True,
            )
            killed = proc.returncode != 0
            failed = sorted(set(_FAILED.findall(proc.stdout + proc.stderr)))[:6]
            results.append({
                "label": label,
                "module": MODULE,
                "description": mutant["description"],
                "status": "killed" if killed else "survived",
                "returncode": proc.returncode,
                "failed_tests": failed,
            })
    total = len(MUTANTS)
    killed_count = sum(1 for r in results if r["status"] == "killed")
    report = {
        "task_id": "16922",
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python": platform.python_version(),
        "mutants": total,
        "killed": killed_count,
        "kill_rate": round(killed_count / total, 3),
        "results": results,
    }
    out = TASK_ROOT / "docs" / "mutation_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("task_id", "python", "mutants", "killed", "kill_rate")},
                     ensure_ascii=False))
    invalid = [f"{r['label']} ({r.get('reason')})" for r in results if r["status"] == "invalid"]
    survived = [r["label"] for r in results if r["status"] == "survived"]
    if invalid:
        print("INVALID:", invalid)
    if survived:
        print("SURVIVED:", survived)
    return 0 if killed_count == total else 1


if __name__ == "__main__":
    sys.exit(main())
