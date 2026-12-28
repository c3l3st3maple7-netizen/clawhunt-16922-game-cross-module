# 里程碑拆解与依赖图 · #16922

## 依赖图（Mermaid）

```mermaid
graph TD
  M1["M1 环境与表结构骨架<br/>check_env.py + validate_structure.py"]
  M2["M2 玩家与队伍登记<br/>pytest -k 'register or create_party or init_db or schema or constants or scalar'"]
  M3["M3 邀请时限与入队<br/>pytest -k 'invite'"]
  M4["M4 就绪与开本校验<br/>pytest -k 'ready or start_run'"]
  M5["M5 副本结算、掉落与离队<br/>pytest -k 'complete_run or loot or kick or leave_party or summary or end_to_end'"]
  M6["M6 判分测试、变异、审计与文档<br/>sh scripts/run.sh"]
  M1 --> M2
  M2 --> M3
  M3 --> M4
  M4 --> M5
  M4 --> M6
  M5 --> M6
```

## 里程碑与检查点

| 里程碑 | 依赖 | 检查点 | 检查命令 | 估算（分钟） |
|---|---|---|---|---|
| M1 环境与表结构骨架 | — | Python ≥ 3.12、SQLite ≥ 3.35、任务包文件齐全；task.yaml / instruction.md / validate_structure.py 通过；`init_db` 幂等建 9 表 + 7 索引，列序、默认值与 CHECK 约束与 DDL 一致 | `python3 environment/check_env.py && python3 scripts/validate_structure.py` | 90 |
| M2 玩家与队伍登记 | M1 | 常量 / 异常 / 签名逐字一致；`register_player` 的 `ValueError` / `DuplicatePlayer` 与初始 1/0/0/0；`create_party` 顺序 UnknownPlayer→InvalidDungeon→InvalidPartySize→DuplicateParty、队长自动 LEADER / FORMING；bool/NaN/Inf/空白/非 str 校验；17 条裸 SQL CHECK 违反全部 `IntegrityError` | `python3 -m pytest tests/test_outputs.py -k 'register or create_party or init_db or schema or constants or scalar' -q` | 90 |
| M3 邀请时限与入队 | M2 | `invite_member` 顺序与 `expires_at=now+60`；`accept_invite` 等号可接受、`now>expires_at` 置 `EXPIRED` 抛 `InviteExpired` 后再 `InvalidInvite`；`PartyFull` 不写脏数据；`EXPIRED` 后可重新邀请重置窗口；条件更新竞态守卫（`rowcount 0` → `InvalidInvite` 回滚） | `python3 -m pytest tests/test_outputs.py -k 'invite' -q` | 90 |
| M4 就绪与开本校验 | M3 | `set_ready` 返回 `{'ready','total'}` 且幂等；`start_run` 顺序 UnknownParty→InvalidDifficulty→PartyStateError→NotEnoughMembers→NotAllReady→DuplicateRun；run `IN_PROGRESS` + `run_members` 快照 + 队伍 `IN_RUN`；条件更新竞态守卫与 SAVEPOINT 回滚 | `python3 -m pytest tests/test_outputs.py -k 'ready or start_run' -q` | 90 |
| M5 副本结算、掉落与离队 | M4 | `complete_run` 的 HEROIC 20000bp / NORMAL 10000bp、`duration<=par` 含等号 20% 加成与 `+50` 舍入、`xp_each`、`gold_each` 整除、`while` 逐级升级、队长 rep+2 / 队员 +1、`ready` 清零；`add_loot` / `claim_loot` 唯一认领与库存累加；`kick_member` / `leave_party` 队长移交与 `DISBANDED`；`player_summary` / `party_summary` 口径；触发器 ABORT 全量回滚 | `python3 -m pytest tests/test_outputs.py -k 'complete_run or loot or kick or leave_party or summary or end_to_end' -q` | 90 |
| M6 判分测试、变异、审计与文档 | M4, M5 | 空提交失败、参考解 49 条全通过、116 个语义变异体全部被杀（kill_rate 1.0）、ruff/mypy 0、模型试做 completed/passed、反作弊审计 ≥7 项 pass、里程碑遥测 6/6 exit 0 | `sh scripts/run.sh` | 150 |

依赖边（6 条）：M1→M2, M2→M3, M3→M4, M4→M5, M4→M6, M5→M6（与 `milestones.json` 的 `edges` 一致）。

## 遥测记录

`scripts/run_milestones.py` 按拓扑序回放每个里程碑的检查命令，并写出 `docs/run-telemetry.jsonl`；
每行包含 `milestone_id, timestamp, started_at, finished_at, wait_ms, tokens_in, tokens_out, agent_turns`
（另附 `check`, `exit_code`, `duration_ms`, `mode`）。回放为确定性 shell / pytest 工作，不调用 LLM，
因此 token 与 turn 计数为 0；`wait_ms` 记录检查前的外部等待（回放无等待，为 0）；
`started_at` / `finished_at` / `timestamp` 为真实 UTC 时间戳，`duration_ms` 为实测耗时。
