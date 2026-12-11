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
