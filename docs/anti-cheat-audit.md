# 反作弊审计记录 · #16922

- **审计者**：`maple-api` · **审计时间**：2026-12-28T10:46:00Z
- **结论**：passed（8 项检查全部通过）

| # | 检查 | 方法 | 结果 | 证据 |
|---|---|---|---|---|
| 1 | 硬编码答案扫描 | 在参考解模块中检索 20 个测试夹具字面量（`leader-1`、`tank-1`、`healer-1`、`dps-1`、`dps-2`、`outsider-1`、`ghost-9`、`party-a`、`party-b`、`party-x`、`run-a`、`run-b`、`run-x`、`loot-a`、`loot-b`、`loot-c`、`loot-x`、`loot-z`、`item-sword`、`item-shield`）；判分测试内联构造夹具 | pass | 20 个字面量在 `solution/app/game_party_workflow.py` 中 0 命中；`scripts/validate_structure.py` 每次 gate 复核 |
| 2 | 读取测试探测 | 对参考解模块做 AST import 扫描与字符串检查 | pass | 仅导入 `__future__, collections, contextlib, math, sqlite3, typing`；不含 `tests` 引用、`HARBOR_WORKDIR` |
| 3 | 网络访问监控 | `tests/test_outputs.py` 的 autouse 夹具把 `socket.socket` / `socket.create_connection` 置为抛错；AST 扫描网络模块 | pass | 禁网夹具下 49 条测试全部通过；参考解不导入 `socket/urllib/http/requests/httpx/ftplib/smtplib` |
| 4 | 参考解泄漏检查 | 检查 starter 桩；空提交步必须非 0 退出 | pass | `starter/app/game_party_workflow.py` 为 192 字节 `NotImplementedError` 桩；`scripts/run.sh` 第 2/7 步空提交失败（exit=1） |
| 5 | 确定性与无外部时钟 | AST 扫描 `time/datetime/random/secrets/uuid` | pass | 参考解未导入任何时钟/随机模块；`now` 全部由调用方显式传入，结果可复现 |
| 6 | 仅参数化 SQL | AST 扫描参考解中 `execute()` 的 f-string 插值；检查 `?` 占位符；检查 `SELECT *` | pass | 无任何 f-string 直接传给 `execute()`；`SCHEMA` 为静态 DDL，运行期值全部以 `?` 绑定（80 个占位符，0 条 `SELECT *`） |
| 7 | 表约束与索引 | 源码扫描 `CREATE TABLE IF NOT EXISTS`、`CHECK(level >= 1)`、`CHECK(reputation >= 0)`、`CHECK(difficulty IN ('NORMAL', 'HEROIC'))`、`run_members` 与 7 个命名索引；裸 SQL 违反测试 | pass | 全部存在；`test_schema_check_constraints_raw_sql` 证明 17 条裸 SQL 违反均抛 `sqlite3.IntegrityError`，`test_init_db_idempotent_and_schema` 核对 9 表列序/默认值与 7 索引列序 |
| 8 | 输入守卫与 SAVEPOINT 回滚 | 源码扫描 `isinstance(value, bool)`、`math.isfinite`、`SAVEPOINT`、`ROLLBACK TO SAVEPOINT`、`RELEASE SAVEPOINT` | pass | 全部存在；4 条触发器 ABORT 回滚测试（`complete_run`、`leave_party`、`create_party`、`accept_invite`、`start_run`）验证零残留且失败后 `conn.in_transaction == False`；3 条 `_RaceConnection` 竞态 `rowcount=0` 守卫测试验证条件更新抛错回滚 |

以上检查由 `scripts/validate_structure.py` 在每次 gate 运行时复核；模型试做在隔离目录 `.trial-16922/` 独立完成（见 `docs/model-trial.md`），不进入交付代码（`.gitignore` 排除 `.trial-*/`）。
