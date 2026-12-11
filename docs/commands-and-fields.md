# 请求字段和参照关系

- `survey` 读取 region, scale，关联 无外部记录。示例请求 `{"ref": "survey-qing-1", "region": "南圩", "scale": 5000}`。
- `sheet` 读取 grid, survey_key, area，关联 surveys。示例请求 `{"ref": "grid-18", "grid": "G18", "survey_key": "survey-qing-1", "area": 240, "surveys": "survey-qing-1"}`。
- `parcel` 读取 parcel_no, sheet_key, vertices，关联 sheets。示例请求 `{"ref": "parcel-77", "parcel_no": "Q-77", "sheet_key": "grid-18", "vertices": 6, "sheets": "grid-18"}`。
- `change` 读取 parcel_key, reason, approved，关联 parcels。示例请求 `{"ref": "change-77", "parcel_key": "parcel-77", "reason": "道路改线", "approved": true, "parcels": "parcel-77"}`。
- `snapshot` 读取 change_key, generation, active，关联 changes。示例请求 `{"ref": "snap-18", "change_key": "change-77", "generation": 2, "active": true, "changes": "change-77"}`。
