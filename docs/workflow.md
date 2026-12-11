# 业务操作路径

地籍边界测绘分幅 → 可追溯坐标格、且排除撤测的分幅命中

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| 上游登记 | `survey` | `{"rank": 1, "score": 80}` |
| surveys | `sheet` | `{"rank": 1, "score": 88}` |
| sheets | `parcel` | `{"rank": 1, "score": 93}` |
| parcels | `change` | `{"rank": 1, "score": 100}` |
| changes | `snapshot` | `{"rank": 1, "score": 96}` |

先执行 `python3 -m app demo`。示例会在临时数据库内重放当前结果、传入脏输入、撤回源记录、重新读取下游结果。`fixtures/desk.json` 可作为真实输入格式示例。

## 发布与撤单

管理员发出 `snapshot` 可按已批准变更发布一代索引。每代持有不可变地块分幅记录，从前代复制未变项，只重写新增或已修订的项。`rollback-grid-release` 提交 `survey`、`expected_generation` 和 `to_generation`，原子切换当前指针。查询时，已有批准的撤测记录仍会屏蔽历史索引中的地块。
