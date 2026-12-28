# 任务：游戏队伍与副本全链路跨模块演进：组队邀请时限、就绪检查、副本结算、英雄倍率升级与掉落分配

## 背景

一款 MMORPG 的组队、副本、奖励、掉落、社交各模块各自为政：邀请链接永不过期、没准备好的队友也能被拉进副本、副本打完金币算错、升级只升一级、同一件装备两个人都能拿走、队长退队后队伍没人管。团队要把这些跨模块联动做成可复现、可判分的游戏后端工程环境。

你需要实现一个 Python 模块 `app/game_party_workflow.py`，对 SQLite 单文件游戏队伍库（`players` / `parties` / `party_members` / `invitations` / `runs` / `run_members` / `loot` / `loot_claims` / `inventory`）执行玩家登记、组队、邀请与 60 秒接受时限、就绪检查、开本校验、副本结算（普通/英雄倍率、限时加成、逐级升级、声望）、掉落登记与唯一认领、踢人与退队队长移交，以及玩家/队伍汇总。所有时间戳均为 Unix 秒（float，时区无关），所有当前时间由调用方以 `now` 显式传入（实现不得读取系统时钟）。

## 目标（交付的参考解须全部满足）

1. `init_db` 建表；`register_player(player_id, name, now)`：空名抛 `ValueError`、重复抛 `DuplicatePlayer`，初始 `level=1`、`xp=0`、`gold=0`、`reputation=0`。
2. `create_party(party_id, leader_id, dungeon, size_limit, now)`：未知玩家 `UnknownPlayer`、`dungeon` 不在 `DUNGEONS`（`goblin_cave` / `ice_keep` / `dragon_lair`）抛 `InvalidDungeon`、`size_limit` 不在该副本 `min_players..max_players` 抛 `InvalidPartySize`、重复 `DuplicateParty`；队长自动入队 `role=LEADER`，`status=FORMING`。
3. `invite_member`：队伍状态非 `FORMING` 抛 `PartyStateError`、已是成员 `AlreadyMember`、满员 `PartyFull`、已有 `PENDING` 邀请 `DuplicateInvite`；写 `expires_at=now+ACCEPT_WINDOW_SEC(60)`。`accept_invite`：无邀请 `InviteNotFound`、状态非 `PENDING` 抛 `InvalidInvite`、`now > expires_at` 置 `EXPIRED` 并抛 `InviteExpired`（等号仍可接受）、满员 `PartyFull`；返回成员数。
4. `set_ready(party_id, player_id, now)`：非 `FORMING` 抛 `PartyStateError`、非成员 `UnknownMember`，置 `ready=1` 返回 `{'ready','total'}`。`start_run(run_id, party_id, difficulty, now)`：`difficulty` 不在 `NORMAL`/`HEROIC` 抛 `InvalidDifficulty`，成员数 < 副本 `min_players` 抛 `NotEnoughMembers`，有未就绪成员抛 `NotAllReady`，重复 `DuplicateRun`；置 run `IN_PROGRESS`、队伍 `IN_RUN`。
5. `complete_run(run_id, now)`：非 `IN_PROGRESS` 抛 `RunStateError`、`now < started_at` 抛 `ValueError`；`duration=int(now-started_at)`；`HEROIC` 倍率 20000bp 否则 10000bp 四舍五入：`total_gold=(base_gold*mult+5000)//10000`，若 `duration <= par_sec` 再加 20%（`(total_gold*120+50)//100`）；`xp_each=((base_xp+10*成员数)*mult+5000)//10000`；`gold_each=total_gold//成员数`；每人加 `xp` 后 `while xp >= level*100` 逐级升级并记录 `levels_gained`；队员 `reputation+1`、队长 `+2`；队伍回 `FORMING` 且 `ready` 清零。
6. `add_loot(loot_id, run_id, item, qty, now)` 仅 `COMPLETED` 可加（否则 `RunStateError`）、`qty<1` 或空 `item` 抛 `ValueError`、重复 `DuplicateLoot`；`claim_loot(loot_id, player_id, now)`：非参战队员 `UnknownMember`、重复认领 `DuplicateClaim`，写入/累加 `inventory`。`kick_member`：非队长 `NotLeader`、踢队长 `CannotKickLeader`、非成员 `UnknownMember`；`leave_party`：队长离队时最早加入的剩余成员接任，最后一人离队置 `DISBANDED`；`player_summary` / `party_summary` 返回等级、金币、声望、通关数、物品数与成员就绪状态。

## 运行环境与约定

- Python 3.12（判分与 CI 实测 3.12.16），仅使用标准库与 `sqlite3`（SQLite 单文件数据库，实测 3.46.1）；**无网络访问**，无任何第三方运行期 SDK。
- 判分命令：`HARBOR_WORKDIR=<submission> python3 -m pytest tests/test_outputs.py -v`，其中 `HARBOR_WORKDIR` 指向提交根目录，提交根目录下必须有 `app/__init__.py` 与 `app/game_party_workflow.py`。
- 所有数据库写入必须使用参数化 SQL（`?` 占位符），不得把运行期值拼进 SQL 字符串；`init_db` 的 DDL 为静态脚本。
- 金额统一用整数分（cents）；时间戳用 Unix 秒（float）；时区无关。
- 运行期配置只读环境变量，代码内不得出现任何真实凭证、真实个人数据或生产数据。
- 实现必须是确定性的：不导入 `time`、`datetime`、`random`、`secrets`、`uuid`，不访问网络（不导入 `socket`/`urllib`/`http`/`requests` 等）；所有时间均由调用方经参数 `now` 传入。
- 判分测试使用 `pytest`、`ruff`、`mypy`、`PyYAML`（`line-length = 120`，`target-version = py312`，`check_untyped_defs = true`，`no_implicit_optional = true`）。
- 判分测试用 autouse 夹具禁用 `socket.socket` / `socket.create_connection`，任何网络访问都会使测试失败。
- 异常消息文本不计分；判分只校验异常类型与数据库状态变化。除 `ValueError` 外，所有异常类**直接继承 `Exception`**（`exc.__bases__ == (Exception,)`）。
- `init_db(conn)` 必须幂等（重复调用不报错、不丢数据），并把 `conn.row_factory` 设为 `sqlite3.Row`（或等价地按列名取列）。
- 所有写操作必须包在 `SAVEPOINT` 事务里（见「事务与原子性」）。

## 公共 API（逐字精确）

### 常量

| 名称 | 值 | 含义 |
|---|---|---|
| `ACCEPT_WINDOW_SEC` | `60` | 邀请接受时限（秒） |
| `DIFFICULTIES` | `("NORMAL", "HEROIC")` | 合法副本难度（元组，按此顺序） |
| `PARTY_STATUSES` | `("FORMING", "IN_RUN", "DISBANDED")` | 队伍状态（元组，按此顺序） |
| `INVITE_STATUSES` | `("PENDING", "ACCEPTED", "EXPIRED")` | 邀请状态（元组，按此顺序） |
| `RUN_STATUSES` | `("IN_PROGRESS", "COMPLETED")` | 副本运行状态（元组，按此顺序） |
| `ROLES` | `("LEADER", "MEMBER")` | 队员角色（元组，按此顺序） |
| `DUNGEONS` | 见下方字面值 | 三个副本的数值规格表 |

常量必须以如下字面值在模块顶层导出：

```python
ACCEPT_WINDOW_SEC = 60
DIFFICULTIES = ("NORMAL", "HEROIC")
DUNGEONS: dict[str, dict[str, int]] = {
    "goblin_cave": {"min_players": 2, "max_players": 4, "base_gold": 203, "base_xp": 60, "par_sec": 600},
    "ice_keep": {"min_players": 3, "max_players": 5, "base_gold": 353, "base_xp": 100, "par_sec": 900},
    "dragon_lair": {"min_players": 4, "max_players": 5, "base_gold": 603, "base_xp": 180, "par_sec": 1200},
}
```

`DUNGEONS` 的键顺序为 `goblin_cave`、`ice_keep`、`dragon_lair`；每个副本字典的键顺序为 `min_players`、`max_players`、`base_gold`、`base_xp`、`par_sec`。注意 `base_gold` 取 203 / 353 / 603，使 20% 限时加成的 `+50` 四舍五入可被观测（如 `goblin_cave` 普通限时：`203*120=24360 → (24360+50)//100=244`，而不是 243）。

### 异常（全部直接继承 `Exception`）

| 异常 | 触发条件 |
|---|---|
| `UnknownPlayer` | 引用了不存在的 `player_id`（`create_party` 的队长、`invite_member` 的被邀请人、`player_summary`） |
| `DuplicatePlayer` | `player_id` 已存在 |
| `UnknownParty` | 引用了不存在的 `party_id` |
| `DuplicateParty` | `party_id` 已存在 |
| `InvalidDungeon` | `dungeon` 不是 `DUNGEONS` 的键（含非字符串） |
| `InvalidPartySize` | `size_limit` 不是 `int`（含 `bool`、`float`、字符串）或不在该副本 `[min_players, max_players]` 闭区间内 |
| `PartyStateError` | 队伍状态不允许该动作（不是 `FORMING`） |
| `AlreadyMember` | 被邀请人已是该队伍成员 |
| `PartyFull` | 队伍成员数已达 `size_limit` |
| `DuplicateInvite` | 该 `(party_id, player_id)` 已有 `PENDING` 邀请 |
| `InviteNotFound` | 该 `(party_id, player_id)` 没有任何邀请记录 |
| `InvalidInvite` | 邀请状态不是 `PENDING`（已 `ACCEPTED` / 已 `EXPIRED`），或条件更新时邀请不再是 `PENDING` |
| `InviteExpired` | 邀请为 `PENDING` 且 `now > expires_at`（等号仍可接受）；抛出前把状态置为 `EXPIRED` |
| `UnknownMember` | 引用了不是该队伍成员（或不是该副本参战成员）的 `player_id` |
| `NotEnoughMembers` | 开本时队伍成员数 < 副本 `min_players` |
| `NotAllReady` | 开本时存在 `ready=0` 的成员 |
| `DuplicateRun` | `run_id` 已存在（不论状态） |
| `UnknownRun` | 引用了不存在的 `run_id` |
| `RunStateError` | 副本状态不允许该动作（`complete_run` 非 `IN_PROGRESS`；`add_loot` 非 `COMPLETED`；`claim_loot` 对应副本非 `COMPLETED`） |
| `InvalidDifficulty` | `difficulty` 不是 `NORMAL` / `HEROIC`（含非字符串） |
| `DuplicateLoot` | `loot_id` 已存在 |
| `UnknownLoot` | 引用了不存在的 `loot_id` |
| `DuplicateClaim` | 该 `loot_id` 已被认领 |
| `NotLeader` | `kick_member` 的 `leader_id` 不是该队伍当前队长 |
| `CannotKickLeader` | 队长试图踢自己 |
| `ValueError`（内置） | 参数形态非法：空/空白/非字符串的 ID 或名称、`now` 不是有限实数（`bool`/`NaN`/`Inf`/非数字）、`qty` 不是 `>=1` 的整数、`complete_run` 的 `now < started_at` |

### 函数签名（参数名、顺序逐字一致，均无默认值）

```python
init_db(conn: sqlite3.Connection) -> None
register_player(conn: sqlite3.Connection, player_id: str, name: str, now: float) -> None
create_party(conn: sqlite3.Connection, party_id: str, leader_id: str, dungeon: str, size_limit: int, now: float) -> None
invite_member(conn: sqlite3.Connection, party_id: str, player_id: str, now: float) -> None
accept_invite(conn: sqlite3.Connection, party_id: str, player_id: str, now: float) -> int
set_ready(conn: sqlite3.Connection, party_id: str, player_id: str, now: float) -> dict[str, int]
start_run(conn: sqlite3.Connection, run_id: str, party_id: str, difficulty: str, now: float) -> str
complete_run(conn: sqlite3.Connection, run_id: str, now: float) -> dict[str, Any]
add_loot(conn: sqlite3.Connection, loot_id: str, run_id: str, item: str, qty: int, now: float) -> None
claim_loot(conn: sqlite3.Connection, loot_id: str, player_id: str, now: float) -> dict[str, Any]
kick_member(conn: sqlite3.Connection, party_id: str, leader_id: str, player_id: str, now: float) -> int
leave_party(conn: sqlite3.Connection, party_id: str, player_id: str, now: float) -> str
player_summary(conn: sqlite3.Connection, player_id: str) -> dict[str, Any]
party_summary(conn: sqlite3.Connection, party_id: str) -> dict[str, Any]
```

状态字符串只允许下列字面量，写入数据库时必须逐字一致：

- 队伍状态：`FORMING`、`IN_RUN`、`DISBANDED`
- 邀请状态：`PENDING`、`ACCEPTED`、`EXPIRED`
- 运行状态：`IN_PROGRESS`、`COMPLETED`
- 难度：`NORMAL`、`HEROIC`
- 角色：`LEADER`、`MEMBER`
- 副本键：`goblin_cave`、`ice_keep`、`dragon_lair`

## 表结构（`init_db(conn)` 幂等建表）

```sql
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
```

表与列序必须与上面 DDL 完全一致（`PRAGMA table_info` 的列名、类型、NOT NULL、主键位次逐列一致）；9 张表全部带 `CHECK` 约束，7 个二级索引名称与列序逐字一致。`loot_claims` 以 `loot_id` 为主键（一件掉落只能被认领一次）；`inventory` 以 `(player_id, item)` 为主键（同一物品数量累加）。

## 公共输入校验

每个公开函数都先做「参数形态校验」（不读写数据库），再做业务校验；形态校验失败一律抛内置 `ValueError`：

1. **ID / 名称 / 物品名**：必须是 `str` 且 `strip()` 后非空；否则 `ValueError`。合法值**原样存储，不做 trim**（`name="  Alice  "` 存为 `"  Alice  "`）。适用参数：`player_id`（各处）、`party_id`（各处）、`leader_id`、`run_id`、`loot_id`、`name`、`item`。
2. **`now`**：必须是有限实数——`int` 或 `float`（注意 Python 中 `bool` 是 `int` 子类，`True == 1`，必须用 `isinstance(value, bool)` 显式拒绝 `bool`；`NaN`、`Inf`、`-Inf`、字符串、`None` 同样拒绝，可用 `math.isfinite` 判定）→ 否则 `ValueError`。校验通过后按 `float(now)` 写入 `REAL` 列。所有带 `now` 的函数（含 `set_ready`、`kick_member`、`leave_party`、`add_loot`、`claim_loot` 这些不把 `now` 写库的）都必须校验 `now`。
3. **`qty`**（`add_loot`）：必须是 `int`（拒绝 `bool`、`float`、字符串）且 `>= 1` → 否则 `ValueError`。
4. **`size_limit`**（`create_party`）：必须是 `int`（拒绝 `bool`、`float`、字符串）且 `min_players <= size_limit <= max_players` → 否则 `InvalidPartySize`（**注意**：这是域异常，不是 `ValueError`）。`qty` 与 `size_limit` 都必须做 `isinstance(value, bool)` 检查，不接受 `True` 冒充 `1`。
5. **`dungeon`**（`create_party`）：非 `str` 或不在 `DUNGEONS` → `InvalidDungeon`。
6. **`difficulty`**（`start_run`）：非 `str` 或不在 `DIFFICULTIES` → `InvalidDifficulty`。

随后各函数按下文列出的**判定顺序 1→n** 依次检查，命中第一个即抛出，后续检查不再执行；失败时不得留下任何部分写入。

## 逐函数规格

### `init_db(conn)`
- 设置 `conn.row_factory = sqlite3.Row`；执行上面 DDL 脚本（全部 `IF NOT EXISTS`）；提交。重复调用幂等。

### `register_player(conn, player_id, name, now)` → `None`
判定顺序：**① 形态校验**（`player_id`、`name`、`now` → `ValueError`）→ **② `DuplicatePlayer`**（`player_id` 已存在）。
- 写入：`level=1`、`xp=0`、`gold=0`、`reputation=0`；`name` 原样存储。返回 `None`。

### `create_party(conn, party_id, leader_id, dungeon, size_limit, now)` → `None`
判定顺序：**① 形态校验**（`party_id`、`leader_id`、`now` → `ValueError`）→ **② `UnknownPlayer`**（`leader_id` 不存在）→ **③ `InvalidDungeon`** → **④ `InvalidPartySize`**（类型与范围）→ **⑤ `DuplicateParty`**。
- 写入 `parties`：`leader_id`、`dungeon`、`size_limit`、`status='FORMING'`。
- 写入 `party_members`：队长一行 `role='LEADER'`、`ready=0`、`joined_at=float(now)`。
- 返回 `None`。

### `invite_member(conn, party_id, player_id, now)` → `None`
判定顺序：**① 形态校验**（`party_id`、`player_id`、`now` → `ValueError`）→ **② `UnknownParty`** → **③ `UnknownPlayer`**（被邀请人不存在）→ **④ `PartyStateError`**（队伍非 `FORMING`）→ **⑤ `AlreadyMember`**（已是成员）→ **⑥ `PartyFull`**（成员数 `>= size_limit`）→ **⑦ `DuplicateInvite`**（该 `(party_id, player_id)` 已有 `status='PENDING'` 的邀请）。
- 写入 `invitations`：`invited_at=float(now)`、`expires_at=float(now)+ACCEPT_WINDOW_SEC`、`status='PENDING'`。若该 `(party_id, player_id)` 已有非 `PENDING` 的旧记录（`ACCEPTED` 后被踢/退队、或 `EXPIRED`），用新记录**整体替换**（`invited_at` / `expires_at` 重置，`status` 回 `PENDING`）。
- 返回 `None`。

### `accept_invite(conn, party_id, player_id, now)` → `int`
判定顺序：**① 形态校验**（`party_id`、`player_id`、`now` → `ValueError`）→ **② `InviteNotFound`**（无邀请记录）→ **③ `InvalidInvite`**（邀请状态不是 `PENDING`）→ **④ 过期分支**：若 `now > expires_at`（严格大于；**等号仍可接受**），把该邀请置为 `status='EXPIRED'` 并提交，然后抛 **`InviteExpired`**（此后再 `accept_invite` 命中 ③ `InvalidInvite`）→ **⑤ `PartyStateError`**（队伍非 `FORMING`）→ **⑥ `PartyFull`**（成员数 `>= size_limit`）→ **⑦ 条件更新守卫**：`UPDATE invitations SET status='ACCEPTED' WHERE party_id=? AND player_id=? AND status='PENDING'`，若 `rowcount != 1` 抛 `InvalidInvite` 并回滚。
- 写入：`party_members` 一行 `role='MEMBER'`、`ready=0`、`joined_at=float(now)`（接受时刻）；邀请 `status='ACCEPTED'`。
- 返回加入后的**队伍成员总数**（含队长，`int`）。

### `set_ready(conn, party_id, player_id, now)` → `dict[str, int]`
判定顺序：**① 形态校验**（`party_id`、`player_id`、`now` → `ValueError`）→ **② `UnknownParty`** → **③ `PartyStateError`**（队伍非 `FORMING`）→ **④ `UnknownMember`**（不是该队伍成员）。
- 写入：该成员 `ready=1`（重复调用幂等，仍返回相同结果）。
- 返回 `{"ready": <当前 ready=1 的成员数>, "total": <当前成员总数>}`（键序固定）。

### `start_run(conn, run_id, party_id, difficulty, now)` → `str`
判定顺序：**① 形态校验**（`run_id`、`party_id`、`now` → `ValueError`）→ **② `UnknownParty`** → **③ `InvalidDifficulty`** → **④ `PartyStateError`**（队伍非 `FORMING`）→ **⑤ `NotEnoughMembers`**（当前成员数 `<` 该副本 `min_players`）→ **⑥ `NotAllReady`**（存在 `ready=0` 的成员）→ **⑦ `DuplicateRun`**（`run_id` 已存在）。
- 写入 `runs`：`party_id`、`dungeon`（取自队伍）、`difficulty`、`status='IN_PROGRESS'`、`started_at=float(now)`、`ended_at=NULL`、`member_count=<当前成员数>`、`reward_gold_each=0`、`reward_xp_each=0`。
- 写入 `run_members`：把**当前全部成员**逐个快照进 `run_members(run_id, player_id)`（此快照是结算、通关数统计和掉落认领归属的依据，之后成员退队/被踢不影响快照）。
- 条件更新 `parties SET status='IN_RUN' WHERE party_id=? AND status='FORMING'`，`rowcount != 1` 抛 `PartyStateError` 并回滚。
- 返回 `run_id`（`str`）。

### `complete_run(conn, run_id, now)` → `dict[str, Any]`
判定顺序：**① 形态校验**（`run_id`、`now` → `ValueError`）→ **② `UnknownRun`** → **③ `RunStateError`**（`run.status != 'IN_PROGRESS'`）→ **④ `ValueError`**（`now < started_at`；等号允许，`duration=0`）。
计算（严格按公式）：
- `duration_sec = int(now - started_at)`（向零截断；如 `now-started_at = 600.9` → `600`）。
- 参战成员 = `run_members` 中该 `run_id` 的全部 `player_id`，按 `player_id` 升序（BINARY）处理；`count = len(参战成员)`。
- `mult = 20000`（`difficulty == 'HEROIC'`）否则 `10000`（单位 bp）。
- `total_gold = (base_gold * mult + 5000) // 10000`
- 若 `duration_sec <= par_sec`（含等号）：`total_gold = (total_gold * 120 + 50) // 100`
- `xp_each = ((base_xp + 10 * count) * mult + 5000) // 10000`
- `gold_each = total_gold // count`（整除向下取整；余数丢弃，不记给任何人）
- 对每个参战成员：`xp = xp + xp_each`，然后 `while xp >= level * 100: xp -= level * 100; level += 1; gained += 1`（1 级→2 级需 100，2 级→3 级需 200，依此类推；`gained` 可为 0 或多级）；`gold = gold + gold_each`；`reputation += 2`（当前队长，`parties.leader_id`）或 `+= 1`（其余参战成员；队长**不**额外再 +1）。
- 更新 `runs`：`status='COMPLETED'`、`ended_at=float(now)`、`reward_gold_each=gold_each`、`reward_xp_each=xp_each`（条件 `WHERE run_id=? AND status='IN_PROGRESS'`，`rowcount != 1` 抛 `RunStateError` 并回滚）。
- 更新 `parties`：`status='FORMING'`（`WHERE party_id=? AND status='IN_RUN'`）；更新 `party_members`：该队伍全部成员 `ready=0`。
- 返回字典（键序固定）：
  ```python
  {
      "run_id": run_id,            # str
      "duration_sec": duration_sec,# int
      "total_gold": total_gold,    # int
      "gold_each": gold_each,      # int
      "xp_each": xp_each,          # int
      "levels_gained": levels_gained,  # dict[str, int]，含全部参战成员（未升级记 0），键序 = player_id 升序
  }
  ```
- 再次调用同一 `run_id` → ③ `RunStateError`（不重复发奖）。

### `add_loot(conn, loot_id, run_id, item, qty, now)` → `None`
判定顺序：**① 形态校验**（`loot_id`、`run_id`、`item`、`qty`、`now` → `ValueError`）→ **② `UnknownRun`** → **③ `RunStateError`**（`run.status != 'COMPLETED'`）→ **④ `DuplicateLoot`**（`loot_id` 已存在）。
- 写入 `loot(loot_id, run_id, item, qty)`，`item` 原样存储。返回 `None`。

### `claim_loot(conn, loot_id, player_id, now)` → `dict[str, Any]`
判定顺序：**① 形态校验**（`loot_id`、`player_id`、`now` → `ValueError`）→ **② `UnknownLoot`** → **③ `RunStateError`**（该掉落所属 run 非 `COMPLETED`，防御性检查）→ **④ `UnknownMember`**（`player_id` 不在该 run 的 `run_members` 参战快照中；之后退队/被踢的参战成员仍可认领，后来才入队的新成员不可认领）→ **⑤ `DuplicateClaim`**（该 `loot_id` 已被认领，不论认领人是谁）。
- 写入 `loot_claims(loot_id, player_id, claimed_at=float(now))`；`inventory` 以 `(player_id, item)` 为键累加数量（不存在则插入 `qty`，存在则 `qty = qty + loot.qty`）。
- 返回 `{"loot_id": ..., "player_id": ..., "item": ..., "qty": <int，该掉落数量>}`（键序固定）。整件掉落归唯一认领人，不拆分。

### `kick_member(conn, party_id, leader_id, player_id, now)` → `int`
判定顺序：**① 形态校验**（`party_id`、`leader_id`、`player_id`、`now` → `ValueError`）→ **② `UnknownParty`** → **③ `NotLeader`**（`leader_id != parties.leader_id`）→ **④ `PartyStateError`**（队伍非 `FORMING`）→ **⑤ `CannotKickLeader`**（`player_id == leader_id`）→ **⑥ `UnknownMember`**（`player_id` 不是成员）。
- 删除该成员行（条件 `DELETE` 后 `rowcount != 1` 抛 `UnknownMember` 并回滚）。被踢成员的 `invitations` 行保留（`ACCEPTED`），可再次被邀请。
- 返回踢出后的**剩余成员数**（`int`）。

### `leave_party(conn, party_id, player_id, now)` → `str`
判定顺序：**① 形态校验**（`party_id`、`player_id`、`now` → `ValueError`）→ **② `UnknownParty`** → **③ `PartyStateError`**（队伍非 `FORMING`）→ **④ `UnknownMember`**。
- 删除该成员行；然后看剩余成员（按 `joined_at` 升序、并列按 `player_id` 升序 BINARY 排序）：
  - 没有剩余成员：`parties.status='DISBANDED'`（`leader_id` 不变），返回 `""`。
  - 离开的是队长：剩余成员中的**第一位**接任——`parties.leader_id = 新队长`，该成员 `role='LEADER'`；返回新队长 `player_id`。
  - 离开的不是队长：队长不变，返回当前队长 `player_id`。

### `player_summary(conn, player_id)` → `dict[str, Any]`
判定顺序：**① 形态校验**（`player_id` → `ValueError`）→ **② `UnknownPlayer`**。
- `runs_completed` = `runs` 中 `status='COMPLETED'` 且该玩家在 `run_members` 参战快照中的记录数（玩家之后退队/被踢仍计入；`IN_PROGRESS` 不计；同一 `run_id` 不重复计）。
- `items` = `inventory` 中该玩家全部物品的 `SUM(qty)`（无物品为 0）。
- 返回字典（键序固定）：
  ```python
  {"player_id": ..., "name": ..., "level": ..., "xp": ..., "gold": ..., "reputation": ...,
   "runs_completed": ..., "items": ...}   # 除 player_id/name 外均为 int
  ```

### `party_summary(conn, party_id)` → `dict[str, Any]`
判定顺序：**① 形态校验**（`party_id` → `ValueError`）→ **② `UnknownParty`**。
- 返回字典（键序固定）：
  ```python
  {
      "party_id": ..., "leader_id": ..., "dungeon": ..., "size_limit": <int>, "status": ...,
      "members": [
          {"player_id": ..., "role": ..., "ready": <bool>, "level": <int>}, ...
      ],
  }
  ```
- `members` 按 `joined_at` 升序、并列按 `player_id` 升序（BINARY）；`ready` 为 `bool`（`True`/`False`）；`level` 为该成员当前等级。`DISBANDED` 后 `members` 为 `[]`，`party_summary` 仍可读取。

## 事务与原子性

- 每个公开函数的**全部数据库写入**必须包在 `SAVEPOINT` 事务中：`SAVEPOINT <name>` → 写入 → `RELEASE SAVEPOINT <name>` + `commit()`。
- 写入过程中任何异常（包括 SQLite 触发器 `RAISE(ABORT, ...)` 或 `sqlite3.IntegrityError`）都必须 `ROLLBACK TO SAVEPOINT <name>` + `RELEASE SAVEPOINT <name>` 后**原样重抛**：不得留下部分写入，失败后 `conn.in_transaction` 必须为 `False`，后续用同一连接重试合法操作必须成功。
- 多语句写入必须原子化的函数：`create_party`（parties + party_members）、`accept_invite`（invitations + party_members）、`start_run`（runs + run_members + parties）、`complete_run`（players × N + runs + parties + party_members）、`claim_loot`（loot_claims + inventory）、`leave_party`（party_members + parties）、`kick_member`（party_members）。其余写函数（`register_player`、`invite_member`、`set_ready`、`add_loot`）也必须用同样的 `SAVEPOINT` 包裹。
- **不得**把 `sqlite3.IntegrityError` 捕获后翻译成 `Duplicate*` / 其他域异常：重复检测先用 `SELECT` 预检并抛对应异常；写入阶段触发的完整性/触发器错误必须原样传播。
- 关键状态迁移必须带条件与 `rowcount` 守卫：`accept_invite` 的邀请 `AND status='PENDING'`、`start_run` 的队伍 `AND status='FORMING'`、`complete_run` 的 run `AND status='IN_PROGRESS'`。

## 隔离与确定性

- 队伍之间互不影响：同一玩家可以同时是多个队伍的成员；两个队伍的邀请、就绪、副本状态互不串扰。
- 多连接（同一 SQLite 文件）下：提交后的写入对其他连接立即可见；一个连接的回滚不影响其他连接已提交的数据。
- 失败的操作不得改动任何表（例如 `PartyFull` 失败不插入邀请、`NotAllReady` 失败不建 run、`InviteExpired` 只把该邀请置 `EXPIRED` 而不加成员）。
- 所有排序都有明确并列规则（`player_id` / `party_id` 按 BINARY 升序），相同输入必得相同结果。

## 判分

```sh
HARBOR_WORKDIR=<submission> python3 -m pytest tests/test_outputs.py -v
```

判分包含：结构检查（task.yaml / 里程碑 DAG / 审计记录 / 来源授权 / LICENSE / environment / CI）、参考解全量通过、空提交必须失败、变异测试全部被杀（`kill_rate == 1.0`）、`ruff` 与 `mypy` 0。

## 交付物

- `app/game_party_workflow.py` 实现全部接口与 SQLite 表结构
- `tests/test_outputs.py` 判分测试全部通过
- `scripts/run.sh` 一键复现 gates
