# Harbor 任务环境 · #16922 游戏队伍与副本全链路跨模块演进：组队邀请时限、就绪检查、副本结算、英雄倍率升级与掉落分配

- 类型：跨模块功能演进 · 领域：游戏后端 · 难度：expert · 超长程（Ultra Long Horizon）
- 环境：Python 3.12 + SQLite 单文件，无网络，无第三方依赖
- 入口：`scripts/run.sh`（版本 → 结构校验 → 空提交必失败 → 参考解注入 → 变异测试 → 参考解 pytest → ruff → mypy）

## 验收标准对照（客户 AC 1→6）

| # | 客户验收标准 | 交付物 | 证据 |
|---|---|---|---|
| 1 | 一个 Harbor 任务环境「游戏后端·跨模块功能演进」：任务说明、环境、参考解、判分测试齐全，环境可稳定复现 | `instruction.md`（346 行 / 21,535 字符逐字规格）、`task.yaml`、`environment/`、`starter/`、`solution/`、`tests/test_outputs.py`、`scripts/` | `python3 environment/check_env.py` → `"ok": true`；`sh scripts/run.sh` → `ALL GATES PASSED`（`docs/test-results.txt`） |
| 2 | 参考解通过判分，空提交不通过 | `solution/app/game_party_workflow.py`（665 行参考解）+ `solution/solve.sh`；`starter/` 192 字节 `NotImplementedError` 桩 | `docs/test-results.txt`：空提交 exit=1（35 failed, 14 passed）；参考解 49 passed（0.16 s） |
| 3 | 测试经变异测试验证并附结果 | `scripts/mutation_check.py`（116 个语义变异体）→ `docs/mutation_report.json`（每个变异体含 label / description / module / failed_tests） | 116/116 killed，kill_rate 1.0 |
| 4 | 附里程碑拆解、依赖图、各里程碑检查点 | `milestones.json`（M1~M6 + 6 条显式 edges + checkpoint / check / est_minutes + 遥测 8 字段）、`docs/dag.md`（Mermaid + 检查点表）、`scripts/run_milestones.py` → `docs/run-telemetry.jsonl` | 6/6 exit 0；`test_milestones_dag`、`test_telemetry_records` 通过 |
| 5 | 交付前完成一次模型试做与反作弊审计并附记录 | `docs/audit_record.json`（model_trial completed/passed、anti_cheat 8 项 pass）、`docs/model-trial.md`、`docs/anti-cheat-audit.md`；隔离目录 `.trial-16922/` 仅据 `instruction.md` + starter 重写（676 行 / 23,606 字符），gitignore 排除 | 试做 49 passed（墙钟 0.16 s，tokens 估 in 5384 / out 5902）；反作弊 8/8 |
| 6 | 附来源与授权说明 | `docs/SOURCES.md`（原创 / AI 训练与评测授权 / 无外部素材 / 许可）、`docs/PROVENANCE.md`（17 项加固）、`LICENSE`（worldwide, perpetual, AI training and evaluation, modify, redistribute） | `test_sources_license`、`test_instruction_documents_public_api`、`validate_structure.py` 复核通过 |

## 目录

- `task.yaml`：Harbor 任务定义
- `instruction.md`：任务说明（给被评测模型；逐字规格：常量、25 异常、14 函数签名、9 表 DDL + 7 索引、逐函数判定顺序、公式与边界、SAVEPOINT 原子性）
- `milestones.json`：里程碑拆解、子任务依赖 DAG、每里程碑检查点、时间戳/等待时长/token 记录字段
- `starter/`：空提交骨架（未实现桩）
- `solution/solve.sh` + `solution/app/game_party_workflow.py`：参考解
- `tests/test_outputs.py`：判分测试（49 条 = 17 包级 + 32 行为/边界/回滚/竞态/隔离/端到端）
- `scripts/run.sh`：一键复现 gates（100755）
- `scripts/validate_structure.py`：结构校验 + 反作弊静态不变量
- `scripts/mutation_check.py`：变异测试（116 个变异体，写入 `docs/mutation_report.json`）
- `scripts/run_milestones.py`：里程碑遥测回放（写入 `docs/run-telemetry.jsonl`）
- `environment/`：运行时说明、开发依赖、`check_env.py` 自检
- `docs/`：`SOURCES.md`、`PROVENANCE.md`、`audit_record.json`、`model-trial.md`、`anti-cheat-audit.md`、`dag.md`、`mutation_report.json`、`run-telemetry.jsonl`、`test-results.txt`
- `.github/workflows/ci.yml`：Python 3.12 CI（check_env → run.sh → run_milestones.py）

## 复现

```sh
sh scripts/run.sh
# 期望最后一行：ALL GATES PASSED
```
