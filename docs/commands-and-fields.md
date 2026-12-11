# 请求字段和参照关系

- `survey` 读取 region, scale，关联 无外部记录。示例请求 `{"ref": "survey-qing-1", "region": "南圩", "scale": 5000}`。
- `sheet` 读取 grid, survey_key, area，关联 surveys。示例请求 `{"ref": "grid-18", "grid": "G18", "survey_key": "survey-qing-1", "area": 240, "surveys": "survey-qing-1"}`。
- `parcel` 读取 parcel_no, sheet_key, vertices，关联 sheets。示例请求 `{"ref": "parcel-77", "parcel_no": "Q-77", "sheet_key": "grid-18", "vertices": 6, "sheets": "grid-18"}`。
- `change` 读取 parcel_key, reason, approved，关联 parcels。示例请求 `{"ref": "change-77", "parcel_key": "parcel-77", "reason": "道路改线", "approved": true, "parcels": "parcel-77"}`。
- `snapshot` 读取 change_key, generation, active，关联 changes。示例请求 `{"ref": "snap-18", "change_key": "change-77", "generation": 2, "active": true, "changes": "change-77"}`。

## 月底计件单（水口 48 宗 / 96 笔登记）

详见 [piecework.md](piecework.md)。标准名册由 `seed` 安装：两幅 `pw-sheet-jia`
（甲队 `SK-FU-A`，每宗 4 界点）与 `pw-sheet-yi`（乙队 `SK-FU-B`，每宗 8 界点），
各 48 笔 `pw_registrations`。

- `piece-order`（别名 `piece`、`sign-piece-order`）读取 `order_no`（原单号，
  亦接受 `ref`）、可选 `task_ref`（默认 `task-shuikou-48`）、`lines`
  （`[{"parcel_no":"SK-001","team":"yi","sheet_no":"SK-FU-B"}]`）、
  `claimants`、`prefer`、`signer`；返回冻结原单与 48 条归属线。同一原单号
  重试返回原单且不重复记工，请求内容不同返回 `409 order_conflict`。
  示例 `{"order_no":"pw-order-001"}`。
- `inspect-piece-order` / `history-piece-order` / `list-piece-order` 分别按
  `ref`（或 `order_no`）查冻结原单、版本摘要与分页列表。
- `piecework-roster` 按当前名册状态实时试算；`piecework-trial` 对标准 96 笔
  登记做 20 次计时（契约：至少 19 次 ≤ 12ms），接受 `runs`、`limit_ms`。
- `withdraw-piece-sheet` 读取 `ref`、`expected_revision`、`reason`（仅 admin），
  撤幅后该幅 48 笔随幅失效并推进 `pw_state.version`；`list-piece-sheet` 查两幅状态。
