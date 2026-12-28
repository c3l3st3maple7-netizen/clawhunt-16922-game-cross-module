# 来源与授权说明 · #16922 游戏队伍与副本全链路跨模块演进：组队邀请时限、就绪检查、副本结算、英雄倍率升级与掉落分配

- **原创声明**：本 Harbor 任务环境（任务说明 `instruction.md`、环境骨架、参考解、判分测试
  `tests/test_outputs.py`、里程碑拆解与依赖图、变异测试与审计记录、文档）全部由 `maple-api` 原创编写，
  为本次交付新作，不复制任何第三方代码库、题面或数据集。
- **授权范围**：交付物授权买方用于 AI 训练与评测（含 AI 模型训练与评测场景），并允许改写加工、二次分发与
  商业使用；无附加限制。完整授权条款见仓库根目录 `LICENSE`。
- **素材来源**：无外部素材。所有 `player_id` / `party_id` / `run_id` / `loot_id` / `item`、副本数值、
  时间戳与金额均为虚构的测试夹具（fixture），在测试代码内即时生成；不含任何真实生产数据、有效凭证、
  个人隐私或无权对外交付的第三方内容。
- **依赖许可**：运行期仅使用 Python 3.12 标准库（PSF License）与 `sqlite3`（Public Domain）；判分工具
  pytest（MIT）、ruff（MIT）、mypy（MIT）、PyYAML（MIT）仅在本地开发/判分阶段使用，不随交付物分发源码，
  参考解不导入任何第三方包。
- **可追溯性**：Git 提交历史保留每一步构造记录；`docs/test-results.txt`、`docs/mutation_report.json`、
  `docs/run-telemetry.jsonl` 为可复现的实测输出（路径已脱敏，无绝对路径）；`docs/PROVENANCE.md` 逐条
  记录从 2026-12-27 初始 PoC 到 2026-12-28 加固版的原创与 QA 过程。
