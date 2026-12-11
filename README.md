# 界折 · 地籍测绘分幅索引

地籍边界测绘分幅 → 可追溯坐标格、且排除撤测的分幅命中

## 工作台命令

| 操作 | HTTP / CLI 命令 | 主输入 | 结果字段 |
|---|---|---|---|
| 测绘任务 | `survey` | region, scale | rank, score |
| 分幅 | `sheet` | grid, survey_key, area | rank, score |
| 地块边界 | `parcel` | parcel_no, sheet_key, vertices | rank, score |
| 撤测变更单 | `change` | parcel_key, reason, approved | rank, score |
| 发布快照 | `snapshot` | change_key, generation, active | rank, score |

首次启动需要 Python 3.11.2，无需安装依赖。数据库默认写到 `data/service.sqlite3`。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app commands --role operator
python3 -m app call inspect-snapshot --body '{"ref": "snap-18"}' 
python3 -m unittest
pytest -q
docker compose up -d --build --wait
```

HTTP 的 `POST /session` 接收 `role` 与 `password`，业务指令由 `POST /commands/<命令>` 执行。观测、操作、管理角色的本地开发密码依次为 `viewer-demo`、`operator-demo`、`admin-demo`。

每个业务命令都有 `inspect-`、`history-`、`withdraw-` 和 `list-` 对应入口。首次登记使用 0 版；更新携带 `expected_revision`。查询会逐层核对发布或撤回记录。只有管理角色可撤回记录，历史读取限于操作和管理角色。

运行说明见 [HTTP 命令](docs/http.md)、[持久化](docs/persistence.md)、[业务操作](docs/workflow.md)。采用 MIT 许可证。


## 在线接口

按分幅编号区间查找已发布的地籍边界。搜索将网格覆盖范围与检索区间做交叠排序，并在旧代请求上继续执行最新已批准的撤测遮罩。

```sh
python3 -m app call search-grid-cells --body '{"survey": "survey-qing-1", "first_cell": 18, "last_cell": 19, "generation": 2}'
```

确认数据的在线传播时，查询 `inspect-snapshot` 可读取持久化回执。

## 月底计件单（水口任务）

48 宗任务由甲、乙两队各登记一笔（甲每宗 4 个界点在甲幅、乙在另一幅补录 8 个界点），
照名册点成 96 笔登记；每宗只发一个整工分，归属后为 48 条逐宗计分线。双份有效时
两队都有领分资格，单上领分队名与该队登记幅号逐宗对上；一份随图幅撤回则余队领分。

```sh
python3 -m domain.piecework --quiet        # 96 笔登记连做 20 次试算，≥19 次 ≤12ms
python3 bench_piecework.py                # 逐次计时与 PASS/FAIL
python3 -m app seed                       # 安装标准 48 宗 / 96 笔名册
python3 -m app call piece-order --role operator \
  --body '{"order_no":"pw-order-001"}'    # 签单；同原单号重试不重复记工
```

签单与撤幅在同一 SQLite 写事务内按同一时点快照整单归属；原单行冻结签时的领分队与
幅号，日后撤幅不改变原单。命令、并发与幂等细节见 [计件单说明](docs/piecework.md)，
契约测试见 `tests/test_piecework.py`（`pytest -q` 共 61 项）。
