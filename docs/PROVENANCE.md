# 来源、原创与 QA 溯源记录 · #16922

- **任务**：Harbor 任务环境 · #16922 游戏队伍与副本全链路跨模块演进：组队邀请时限、就绪检查、副本结算、英雄倍率升级与掉落分配
- **来源类型**：原创（original work）。`maple-api` 于 2026-12-27 依客户发布的 Harbor 格式需求（任务说明、可稳定复现环境、参考解、判分测试、里程碑拆解 + 依赖图 + 检查点、时间戳/等待时长/token 记录、模型试做与反作弊审计、来源与授权说明）从零编写初始 PoC；2026-12-28 进行 Gate D 对抗性 QA 与全面加固。
- **无外部素材**：未引入任何第三方代码、题面、数据集或真实生产数据；全部夹具为合成数据。
- **授权**：见 `LICENSE` 与 `SOURCES.md`（授权 AI 模型训练与评测、允许改写加工与二次分发）。

## 1. 初始 PoC（2026-12-27，`bids-20261227/16922`，只读保留）

初始版本已具备 8 表 SQLite 结构、14 个公开函数、25 个异常与 11 条判分测试，但 `instruction.md` 只有
30 行 / 3.9 KB 的概要（`DUNGEONS` 数值、异常清单、判定顺序、返回键序、事务语义、边界规则全部缺失）、
测试 263 行、变异体 3 个、`audit_record.json` 为 pending、无 `environment/`、`LICENSE`、DAG 文档、模型试做、
反作弊审计、遥测与 CI。

## 2. Gate D 对抗性 QA 发现并修复的实际缺陷（2026-12-28，`poc-16922`）

| # | 缺陷（实测） | 修复 | 覆盖 |
|---|---|---|---|
| 1 | `instruction.md` 仅 30 行概要：缺少函数签名、常量字面值（`DUNGEONS` 数值）、25 个异常的作用域、9 表列序/默认值/CHECK/索引、每个接口的判定顺序、公式与边界、事务语义 | 重写为 346 行 / 21,535 字符的逐字规格；判分测试校验 110+ 公共符号、SQL 片段与 9 条关键短语 | `test_instruction_documents_public_api` |
| 2 | **`bool` 被当成 int/float 放行**：`register_player(..., now=True)`、`add_loot(..., qty=True)` 因 `True == 1` 成功写入；`create_party(..., size_limit=2.0)` / `2.5`（float）在数值范围内被接受并写入 `INTEGER` 列 | 所有数值入口 `isinstance(value, bool)` 显式拒绝；`size_limit` / `qty` 强制 `int`（非 bool） | `test_scalar_hygiene_bool_nan_inf_whitespace` 等 + 变异体 `bool_now_accepted`、`qty_bool_accepted`、`qty_float_accepted`、`size_limit_float_allowed` |
| 3 | **`NaN` / `Inf` 绕过**：`invite_member(..., now=NaN)` 写入 `expires_at=NaN`，`accept_invite` 的 `now > NaN` 恒为 False 使邀请永不过期；`complete_run(..., now=Inf)` 在 `int()` 抛 `OverflowError` 泄漏 | `_require_now` 用 `math.isfinite` 全量校验，非有限数一律 `ValueError` | 标量卫生矩阵 + 变异体 `nan_now_accepted` |
| 4 | **空白 / 非 str ID 与名称未校验**：`register_player("", ...)`、`register_player("  ", ...)`、`create_party(party_id=" ")` 成功；`invite_member(..., player_id="  ")` 写入空名邀请；`register_player(None, "x")` 触发 SQLite `TEXT PRIMARY KEY` 允许 NULL 的怪癖；`register_player(id, 123)` 抛 `AttributeError` | `_require_id`：必须 `str` 且 `strip()` 非空 → `ValueError`；合法值**原样存储不 trim**（`name` / `item` 不再被 strip） | `test_register_player_validation_and_defaults`、`test_scalar_hygiene_*` + 变异体 `whitespace_id_allowed`、`nonstr_id_attribute_error`、`register_name_trimmed` |
| 5 | **多语句写入无原子性**：`create_party`（parties + party_members）、`accept_invite`（invitations + party_members）、`start_run`（runs + run_members + parties）、`complete_run`（players × N + runs + parties + party_members）、`claim_loot`（loot_claims + inventory）、`leave_party`（party_members + parties）均无 `try/except`；中途 SQLite 触发器 `RAISE(ABORT)` 后，前面已执行的写入仍悬在未提交事务等下一次 `commit()` 落盘 | 统一 `_atomic` 上下文：`SAVEPOINT` → 写入 → `RELEASE SAVEPOINT` + `conn.commit()`；异常路径 `ROLLBACK TO SAVEPOINT` + `RELEASE SAVEPOINT` 后原样重抛，`conn.in_transaction == False` | 4 条触发器 ABORT 回滚测试（complete_run / leave_party / create_party+accept_invite+start_run）+ 变异体 `rollback_becomes_release` |
| 6 | **通关数与掉落认领依赖当前成员表**：`player_summary.runs_completed` 用 `runs JOIN party_members` 统计，`claim_loot` 用 `party_members` 判队员——参战成员副本结束后**退队或被踢就丢失通关数、无法认领掉落**，而后来入队的新成员反而能认领旧掉落 | 新增 `run_members(run_id, player_id)` 参战快照表（`start_run` 写入）；`runs_completed`、`claim_loot` 全部改读 `run_members`；9 表 DDL 与规格同步 | `test_loot_claim_after_leave_and_newcomer_denied`、`test_end_to_end_full_workflow`、`test_complete_run_rolls_back_on_midway_error`（快照也回滚） |
| 7 | **关键状态迁移无条件更新 / 无 `rowcount` 守卫**：`accept_invite` 的 `UPDATE invitations ... 'ACCEPTED'`、`start_run` 的 `UPDATE parties ... 'IN_RUN'`、`complete_run` 的 `UPDATE runs ... 'COMPLETED'`、`kick_member` 的 `DELETE`、`leave_party` 的 `DELETE` 均不带 `AND status=...` 与 `rowcount` 检查，竞态下会重复加人 / 重复发奖 | 全部改为条件更新 + `rowcount != 1` 抛对应域异常并回滚 | 3 条代理连接竞态测试（`_RaceConnection` 返回 `rowcount=0`）+ 变异体 `accept_rowcount_guard_dropped`、`start_run_rowcount_guard_dropped`、`complete_run_rowcount_guard_dropped`、`kick_rowcount_guard_dropped` |
| 8 | **判定顺序未定义且不可测**：各函数多个异常同时成立时先抛哪个无规格（如 `invite_member` 的 `PartyStateError` 与 `AlreadyMember`、`start_run` 的 `InvalidDifficulty` 与 `PartyStateError`、`claim_loot` 的 `RunStateError` 与 `UnknownMember`） | 规格逐函数固定「① 形态校验 → ②…→ n」顺序，并成对测试（`UnknownParty` 先于 `InvalidDungeon`、`PartyStateError` 先于 `AlreadyMember` / `NotEnoughMembers`、`NotAllReady` 先于 `DuplicateRun`、`InviteExpired` 先于 `PartyStateError`、`PartyStateError` 先于 `CannotKickLeader`、`RunStateError` 先于 `UnknownMember`、`RunStateError` 先于 `now < started_at`） | `test_*_precedence`、`test_complete_run_guards` 等 |
| 9 | **公式舍入不可观测**：原 `DUNGEONS` 的 `base_gold` 取 200/350/600（均为 5 的倍数），20% 限时加成的 `+50` 舍入项对任何输入都不改变结果（等价变异存活）；`duration=int(now-started_at)` 截断与四舍五入无法区分 | `base_gold` 改为 203/353/603（`203*120=24360 → 244` vs `243`；`353*120=42360 → 424` vs `423`）；新增 `now=1600.9` 截断边界测试；规格写明 `DUNGEONS` 字面值与「等号含于加成」 | `test_complete_run_gold_formula_rounding_and_duration_truncation` + 变异体 `complete_run_bonus_rounding_dropped`、`complete_run_duration_round`、`goblin_base_gold_200` 等 |
| 10 | **表结构无 CHECK、无二级索引**：裸 SQL 可写入 `level=0`、负 `xp/gold/reputation`、`dungeon='helms_deep'`、`size_limit=0`、`status='CLOSED'`、`role='BOSS'`、`ready=2`、`invitation.status='CANCELLED'`、`difficulty='MYTHIC'`、`run.status='PAUSED'`、`member_count=0`、`loot.qty=0`、`inventory.qty=-1` | 9 表全部加 CHECK；新增 7 个二级索引 `idx_party_members_player`、`idx_invitations_player`、`idx_runs_party`、`idx_run_members_player`、`idx_loot_run`、`idx_loot_claims_player`、`idx_inventory_player` | `test_init_db_idempotent_and_schema`、`test_schema_check_constraints_raw_sql`（17 条裸 SQL 违反）+ 变异体 `schema_*` |
| 11 | **`REGISTER` 以上的重复异常翻译缺失预检**：`complete_run` 无 `ended_at / reward_*` 落库校验；`runs` 记录无 `reward_gold_each / reward_xp_each` 检查；`claim_loot` 返回 `qty` 未校验 | 规格固定返回键序与全部列值并逐项断言（`ended_at=now`、`reward_gold_each=gold_each`、`reward_xp_each=xp_each`、`claimed_at=now`、`joined_at=接受时刻`、`invited_at=邀请时刻`） | `test_complete_run_heroic_*`、`test_loot_claims_inventory_and_isolation` + 变异体 `complete_run_ended_at_started`、`claim_claimed_at_zero`、`accept_joined_at_zero` |
| 12 | **升级 / 声望 / 金币分配边界未测**：`while xp >= level*100` 的多级跳与等号边界、`gold_each=total_gold//count` 余数丢弃、队长 `+2`（不叠加 `+1`）、`levels_gained` 含 0 与键序均无测试 | 规格写明公式与口径；测试覆盖 `xp_each=100` 恰好升 1 级、`xp_each=440` 连升 2 级并余 140、`gold_each=1447//5=289` 余数丢弃、队长 rep=2 队员 rep=1、`levels_gained` 键序为 `player_id` 升序 | `test_complete_run_heroic_dragon_lair_boundary_and_second_run`、`test_complete_run_level_up_boundaries`、`test_end_to_end_full_workflow` + 变异体 `complete_run_level_up_*`、`complete_run_rep_*`、`complete_run_gold_each_ceil` |
| 13 | **隔离性未验证**：无多连接文件库测试、无多队伍串扰测试（同一玩家在两个队伍的 ready / 邀请互不影响） | 新增 SQLite 文件双连接测试与同玩家双队伍隔离测试 | `test_multi_connection_isolation`、`test_multiple_parties_are_isolated` |
| 14 | **失败操作残留未验证**：`PartyFull` 失败是否写入邀请、`InviteExpired` 是否只置 `EXPIRED` 不加成员、`NotAllReady` / `DuplicateRun` 失败是否建 run、`UnknownMember` 失败的认领 | 逐项断言失败后表计数与状态不变 | `test_invite_member_guards_and_precedence`、`test_accept_invite_state_full_and_expired_precedence`、`test_start_run_guards_and_precedence`、`test_claim_loot_run_state_error_precedence` |
| 15 | **`leave_party` / `kick_member` 边界未固定**：队长移交的并列规则（`joined_at` 相同按 `player_id` 升序）、最后一人离队返回 `""` 且 `DISBANDED`、`DISBANDED` 后各操作的异常、`IN_RUN` 期间离队异常 | 规格逐条固定并测试（含 `joined_at` 并列 tie-break 测试） | `test_leave_party_leadership_transfer_and_disband`、`test_leave_party_tie_break_by_player_id`、`test_kick_member_guards_and_precedence` + 变异体 `leave_*`、`kick_*` |
| 16 | **测试与变异覆盖不足**：11 条测试、3 个变异体、无包级结构校验、无空提交门禁 | 测试扩到 **49 条**（17 条包级 + 32 条行为/边界/回滚/竞态/隔离/端到端）；变异体 **116 个**，覆盖常量、DUNGEONS、CHECK/索引、校验守卫、判定顺序、条件更新、公式、状态机、回滚、汇总，全部 killed；空提交失败门禁 | `docs/mutation_report.json`、`scripts/run.sh` 第 2/7 步 |
| 17 | **交付文档缺口**：`audit_record.json` 为 pending，无环境清单、LICENSE、里程碑依赖图、模型试做、反作弊审计、遥测回放、CI、README AC 对照 | 全部补齐：`environment/`、`LICENSE`、`docs/dag.md`、`docs/model-trial.md`、`docs/anti-cheat-audit.md`、`docs/run-telemetry.jsonl`、`.github/workflows/ci.yml`、README AC 1→6 对照表 | 包级测试 + CI |

补充说明（与初始 PoC 的兼容性）：

- 初始 PoC 已确立的公开 API（14 个函数签名、25 个异常类、8 张表名、`DUNGEONS` 三个副本键、`ACCEPT_WINDOW_SEC=60`、
  `DIFFICULTIES=("NORMAL","HEROIC")`、`levels_gained` / `runs_completed` / `items` 等返回键）全部保留；
- 仅做了三处**有意的规格增补**并在 `instruction.md` 中写明：(a) 新增第 9 张表 `run_members`（参战快照，见缺陷 6）；
  (b) `DUNGEONS.base_gold` 由 200/350/600 调整为 203/353/603 使 `+50` 舍入可观测（见缺陷 9）；
  (c) `loot_claims` 的列名固定为 `claimed_at`（初始参考解用 `at`，规格从未公开，本次统一命名）；
  (d) 全部 ID / 名称 / 物品名改为「原样存储不 trim」（初始参考解对 `name` / `item` 做了 `strip()`，行为与规格不一致）。

## 3. 结论

- 所有夹具为合成数据，无任何真实凭证/个人数据；参考解仅导入 `math`、`sqlite3`、`collections.abc`、
  `contextlib`、`typing`。
- 判分测试 49 条在参考解上全通过、空提交失败；116/116 语义变异体被行为测试杀死；ruff / mypy 0；
  模型试做与反作弊审计记录见 `docs/model-trial.md`、`docs/anti-cheat-audit.md`、`docs/audit_record.json`。
