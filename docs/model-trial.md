# 模型试做记录 · #16922

- **目的**：交付前验证 `instruction.md` 足以让模型从零实现任务并通过判分（AC5）。
- **试做模型**：`claude`（任务作者同系列模型；在隔离目录 `.trial-16922/` 中仅依据 `instruction.md` 与 `starter/` 桩重新实现，不参考 `solution/` 代码）。
- **试做时间**：2026-12-28T10:45:00Z（UTC）。
- **环境**：Python 3.12.16 · sqlite3 3.46.1 · 无网络（pytest 夹具禁用 socket）。
- **输入**：`instruction.md`（21,535 字符 / 346 行）+ `starter/app/*`（192 字节桩）；估算 `tokens_in = ceil(chars/4) = 5384`。
- **产出**：`.trial-16922/app/game_party_workflow.py`（676 行，23,606 字符）；估算 `tokens_out = ceil(chars/4) = 5902`。
- **判分（全量）**：`HARBOR_WORKDIR=.trial-16922 python3 -m pytest tests/test_outputs.py` → **`49 passed`**（墙钟 0.16 s，见 `docs/audit_record.json`）。
- **结论**：`instruction.md` 中列出的 7 组常量（含 `DUNGEONS` 三个副本的 5 个数值）、25 个异常（均直接继承 `Exception`）、14 个函数签名与参数名、9 张表 DDL 列序/主键/默认值/CHECK + 7 个索引、每个接口的判定顺序 1→n、`complete_run` 的逐字公式与边界（`int(now-started_at)` 截断、`duration <= par_sec` 含等号、`(base_gold*mult+5000)//10000`、`(total_gold*120+50)//100` 的 `+50` 舍入、`xp_each`、`gold_each` 整除丢弃余数、`while xp >= level*100` 多级升级、队长 rep+2 / 队员 +1）、邀请 60 秒等号边界、`run_members` 参战快照语义（退队/被踢仍可认领与计通关数、新成员不可认领）、`kick_member` / `leave_party` 顺序与并列规则、SAVEPOINT 回滚语义，足以复现全部判分行为；无需查看参考解。
- **试做中暴露的题面要点（已在正式规格中写明）**：
  1. `bool` 是 `int` 子类（`True == 1`），规格明确要求用 `isinstance(value, bool)` 显式拒绝 `now` / `qty` / `size_limit` 的 `bool`；
  2. `size_limit` 类型/范围错误抛 `InvalidPartySize`（域异常）而不是 `ValueError`，与其它参数形态校验区分；
  3. `claim_loot` 的参战归属以 `start_run` 时的 `run_members` 快照为准，而非当前 `party_members`；
  4. `levels_gained` 与 `members` 的排序规则（`player_id` 升序；`joined_at` 升序后并列按 `player_id` 升序 BINARY）。
- **局限**：不是第三方盲测模型；token 为字符数估算（未接真实分词器）。
