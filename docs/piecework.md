# 月底计件单 · 水口任务（48 宗 / 96 笔登记）

水口测绘队月底从宗地名册开计件单：一项任务 **48 宗**，甲队登记每宗四个界点
（持原测手簿，登记在甲幅 `SK-FU-A`），乙队在另一幅（乙幅 `SK-FU-B`）补录同一宗
的八个界点（补全折角）。两队交卷后照名册逐笔点数，48 宗点成 **96 笔登记**；
但每宗只发 **一个整工分**，归属后计件单恰有 **48 条**逐宗计分线。

实现位于 [`domain/piecework.py`](../domain/piecework.py)，表结构见
[`domain/migrations/060_piecework.sql`](../domain/migrations/060_piecework.sql)，
标准数据描述见 [`fixtures/piecework.json`](../fixtures/piecework.json)，
契约测试见 [`tests/test_piecework.py`](../tests/test_piecework.py)。

## 归属规则（签单时点）

对每一宗，在整单同一个时点快照内取该宗的两笔登记：

| 签单时点状态 | 领分资格 | 计件单领分队 / 幅号 |
|---|---|---|
| 甲、乙两份记录都有效 | 甲队、乙队**都有**资格（`eligible_teams=["jia","yi"]`） | 默认甲队（原测手簿优先序 `prefer=["jia","yi"]`）；签单请求可用 `lines`/`claimants` 逐宗指定任一有效队，且队名与该队登记幅号必须逐宗对上 |
| 仅一份有效（另一份随图幅撤回） | 余下那队 | 余下那队及其登记幅号 |
| 两份都随幅撤回 | 无 | 该宗不占分，写入 `pw_order_exclusions`，`total_points` 相应减少 |

每条线的 `claimant_team` / `claimant_team_name` / `claimant_sheet_no` /
`claimant_reg_ref` 与 `eligible`（签时全部有效记录）一起冻结在
`pw_order_lines`；订单头记录 `snapshot_version`（名册状态版本）与
`snapshot_digest`（整单归属摘要）。

## 20 次试算与 12 毫秒 SLO

`evaluate(records)` 是无数据库依赖的纯函数，一次调用完成“点算 → 全部归属”。
`run_trial()` 拿标准 96 笔登记连做 20 次并逐次计时，契约为
**至少 19 次 ≤ 12 毫秒**（本机实测每次约 0.2–0.4 ms）。

```sh
python3 -m domain.piecework            # 完整 JSON 报告（含 20 次耗时）
python3 -m domain.piecework --quiet     # 一行结论，SLO 失败时退出码 1
python3 bench_piecework.py             # 人类可读逐次计时
python3 bench_piecework.py --json      # 同一份 JSON 报告
```

也可经命令分发调用（结果同 `run_trial`）：

```sh
python3 -m app call piecework-trial --body '{"runs": 20, "limit_ms": 12}'
```

## 命令

先安装标准名册（同时安装原有五个示例实体）：

```sh
python3 -m app --database /tmp/pw.sqlite3 seed
```

| 命令 | 角色 | 主输入 | 结果 |
|---|---|---|---|
| `piece-order`（别名 `piece`、`sign-piece-order`） | operator/admin | `order_no`（原单号，也接受 `ref`）、可选 `task_ref`、`lines`、`claimants`、`prefer`、`signer` | 冻结的原单与 48 条归属线 |
| `inspect-piece-order`（`inspect-piece`） | 全部 | `ref` 或 `order_no` | 签时冻结的领分队与幅号 |
| `history-piece-order` | operator/admin | `ref`、`limit` | 原单版本摘要 |
| `list-piece-order` | 全部 | `after`、`limit` | 原单分页 |
| `piecework-roster`（`roster-piece-order`） | 全部 | `task_ref`、可选 `lines`/`prefer` | 按**当前**名册状态的实时试算（撤幅后反映余队） |
| `piecework-trial`（`piece-trial`、`piecework-benchmark`） | 全部 | `runs`、`limit_ms` | 20 次试算 SLO 报告 |
| `withdraw-piece-sheet`（`withdraw-piece`） | admin | `ref`、`expected_revision`、`reason` | 图幅撤回（其上 48 笔随幅失效），状态版本 +1 |
| `list-piece-sheet` | 全部 | `task_ref` | 两幅状态与各自登记数 |

示例：

```sh
# 签单（不逐宗指定时按默认优先序归属）
python3 -m app --database /tmp/pw.sqlite3 call piece-order \
  --role operator --body '{"order_no":"pw-order-2026-001"}'

# 断线后拿同一原单号重试：返回同一原单，orders/lines/ledger 均不增加
python3 -m app --database /tmp/pw.sqlite3 call piece-order \
  --role operator --body '{"order_no":"pw-order-2026-001"}'

# 管理员撤回甲幅（甲队 48 笔随幅撤回）
python3 -m app --database /tmp/pw.sqlite3 call withdraw-piece-sheet \
  --role admin --body '{"ref":"pw-sheet-jia","expected_revision":1,"reason":"随甲图幅撤回"}'

# 日后查原单：仍是签时的甲队 / SK-FU-A（快照版本 0）
python3 -m app --database /tmp/pw.sqlite3 call inspect-piece-order \
  --role viewer --body '{"ref":"pw-order-2026-001"}'

# 当前名册试算：已变为余下的乙队 / SK-FU-B
python3 -m app --database /tmp/pw.sqlite3 call piecework-roster --body '{}'
```

HTTP 路径相同：`POST /session` 取令牌后 `POST /commands/piece-order`，
重试只需重发同一 `order_no` 请求体（传输层 `Idempotency-Key` 对本命令不参与，
业务幂等以原单号为准）。

## 并发、幂等与历史

* **整单同一时点**：`piece-order` 经 `runtime.storage.transaction` 以
  `BEGIN IMMEDIATE` 开启写事务，在同一事务内一次性读取 96 笔登记与两幅状态、
  完成归属并写入原单/线/台账；`withdraw-piece-sheet` 同样以写事务更新图幅与
  `pw_state.version`。SQLite 写锁把签单与撤幅串行化，因此每一单只能对应
  两个连贯世界之一（撤幅前：甲/乙双有效、默认甲；撤甲幅后：仅乙），
  不会出现逐宗混用两个时点。`tests/test_piecework.py` 的 10 轮屏障竞争与
  额外压力脚本以线性一致方式逐线核对这一点。
* **原单号幂等**：`pw_orders.order_no` 为主键。重试命中已签原单时，先比对
  请求语义摘要 `body_digest`：相同则原样返回冻结原单（不插入任何线/台账）；
  不同则 `409 order_conflict`。`pw_work_ledger` 上的
  `UNIQUE(order_no, parcel_no)` 是数据库层的防重复记工兜底。
  8/24 线程同时重试同一原单号时，库里始终只有 1 张单、48 条线、48 行台账。
* **签时历史不可变**：归属线写入后不再随撤幅更新；撤回图幅只改变当前名册
  视图（`piecework-roster`），`inspect-piece-order` 永远返回签单时点冻结的
  领分队名与幅号、`snapshot_version` 与 `snapshot_digest`。

## 作为库使用

```python
from domain.piecework import build_registrations, evaluate, run_trial

records = build_registrations()          # 96 笔标准登记
report = evaluate(records)               # 点算 + 48 宗全部归属
print(report["total_points"])            # 48
trial = run_trial()                      # 20 次计时与 SLO 判定
assert trial["passed"] and trial["fast_runs"] >= 19
```

`domain.piece` 与 `domain.piece_order` 是同一实现的短名/实体名重导出模块。
