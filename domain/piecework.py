"""水口测绘队 · 月底计件单（48 宗 / 96 笔登记 / 每宗一个整工分）。

业务约定（来自任务名册）：

* 一项任务 48 宗。甲队登记每宗的 4 个界点（持原测手簿），登记在甲幅；
  乙队在另一幅（乙幅）补录同一宗的 8 个界点（补全折角）。两队交卷后照名册
  逐笔点数，48 宗点成 96 笔登记（``REGISTRATION_COUNT``）。
* 每宗只发一个整工分：点算得到 96 件登记，归属后只产出 48 条逐宗计分线。
* 两份记录都有效时，按约两队都有领分资格（``eligible`` 同时含甲、乙）；
  计件单每宗一行，行上的领分队名与其登记幅号逐宗对上。
* 一份记录随图幅撤回时，该队在签单时点失去资格，余下那队领分。
* 签单与撤幅并发时，整单在一个 SQLite 写事务内读取同一时点的名册状态并冻结
  归属（``snapshot_version`` + ``snapshot_digest``）。
* 以原单号为业务幂等键：断线后用同一原单号重试返回原单，不重复记工；
  原单行内冻结签时的领分队与幅号，日后撤幅不改变原单。

``evaluate`` 是无数据库依赖的热路径：拿 96 笔登记完成“点算 → 全部归属”，
20 次连做的试算 SLO（至少 19 次 ≤ 12 毫秒）由 ``run_trial`` 度量。
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from hashlib import sha256
import json
import time
from typing import Any, Iterable, Sequence

from domain.contract import require_text
from runtime.errors import BusinessError

# ---------------------------------------------------------------------------
# 任务常量：与题面数字一一对应
# ---------------------------------------------------------------------------

PARCEL_COUNT = 48
REGISTRATIONS_PER_PARCEL = 2
REGISTRATION_COUNT = PARCEL_COUNT * REGISTRATIONS_PER_PARCEL  # 96

TRIAL_RUNS = 20
TRIAL_LIMIT_MS = 12.0
TRIAL_FAST_REQUIRED = 19

TASK_REF = "task-shuikou-48"
ROSTER_PREFIX = "SK-"

TEAM_JIA = "jia"
TEAM_YI = "yi"

#: 甲队：原测手簿、每宗四个界点、甲幅；乙队：补全折角、每宗八个界点、另一幅。
TEAMS: tuple[dict[str, Any], ...] = (
    {
        "team": TEAM_JIA,
        "team_name": "甲队",
        "sheet_ref": "pw-sheet-jia",
        "sheet_no": "SK-FU-A",
        "vertices": 4,
        "basis": "原测手簿",
        "title": "甲队原测手簿幅",
    },
    {
        "team": TEAM_YI,
        "team_name": "乙队",
        "sheet_ref": "pw-sheet-yi",
        "sheet_no": "SK-FU-B",
        "vertices": 8,
        "basis": "补全折角",
        "title": "乙队折角补录幅（另一幅）",
    },
)
TEAM_BY_ID: dict[str, dict[str, Any]] = {spec["team"]: spec for spec in TEAMS}
TEAM_ORDER: tuple[str, ...] = tuple(spec["team"] for spec in TEAMS)

#: 双份有效且签单未逐宗指定领分队时的默认优先序：
#: 甲队持原测手簿为默认领分方；甲幅撤回则乙队按“余下那队领分”接住。
DEFAULT_PREFER: tuple[str, ...] = TEAM_ORDER


# ---------------------------------------------------------------------------
# 数据模型与标准名册
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Registration:
    """一笔队-宗登记（96 笔之一）。``withdrawn`` 表示该笔随其图幅撤回。"""

    reg_id: str
    task_ref: str
    parcel_no: str
    team: str
    team_name: str
    sheet_ref: str
    sheet_no: str
    vertices: int
    withdrawn: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_roster(parcel_count: int = PARCEL_COUNT, *, prefix: str = ROSTER_PREFIX) -> list[str]:
    """照宗地名册生成有序宗号：SK-001 … SK-048。"""
    if type(parcel_count) is not int or parcel_count <= 0:
        raise BusinessError("parcel_count expects a positive integer", 400, code="invalid_field")
    return [f"{prefix}{index:03d}" for index in range(1, parcel_count + 1)]


def build_registrations(
    task_ref: str = TASK_REF,
    parcel_count: int = PARCEL_COUNT,
    *,
    withdrawn_sheets: Iterable[str] = (),
) -> list[Registration]:
    """构造题面的标准 96 笔登记（48 宗 × 甲/乙两队）。

    ``withdrawn_sheets`` 可传入已撤回图幅的 ``sheet_ref`` 或 ``sheet_no``，
    对应队的 48 笔登记会被标记为随幅撤回。
    """
    withdrawn = set(withdrawn_sheets)
    roster = build_roster(parcel_count)
    records: list[Registration] = []
    for index, parcel_no in enumerate(roster, start=1):
        for spec in TEAMS:
            is_withdrawn = spec["sheet_ref"] in withdrawn or spec["sheet_no"] in withdrawn
            records.append(
                Registration(
                    reg_id=f"pw-reg-{spec['team']}-{index:03d}",
                    task_ref=task_ref,
                    parcel_no=parcel_no,
                    team=spec["team"],
                    team_name=spec["team_name"],
                    sheet_ref=spec["sheet_ref"],
                    sheet_no=spec["sheet_no"],
                    vertices=spec["vertices"],
                    withdrawn=is_withdrawn,
                )
            )
    return records


# 模块级标准数据集，方便试算直接取用（“拿这 96 笔登记”）。
CANONICAL_ROSTER: list[str] = build_roster()
CANONICAL_RECORDS: list[Registration] = build_registrations()

# 常见命名别名，便于不同调用习惯的入口复用同一标准数据。
build_records = build_registrations
make_registrations = build_registrations
sample_registrations = build_registrations
demo_registrations = build_registrations
canonical_records = build_registrations


def canonical_task() -> dict[str, Any]:
    """标准任务的完整可序列化描述（名册 + 两队幅号 + 96 笔登记）。"""
    return {
        "task_ref": TASK_REF,
        "title": "水口测绘队月底计件任务",
        "parcel_count": PARCEL_COUNT,
        "registration_count": REGISTRATION_COUNT,
        "points_per_parcel": 1,
        "roster": list(CANONICAL_ROSTER),
        "teams": [dict(spec) for spec in TEAMS],
        "registrations": [record.to_dict() for record in CANONICAL_RECORDS],
    }


def mark_withdrawn(records: Sequence[Registration], withdrawn_sheets: Iterable[str]) -> list[Registration]:
    """返回把指定图幅上的登记标记为撤回后的新列表（纯函数，不改原数据）。"""
    withdrawn = set(withdrawn_sheets)
    return [
        Registration(
            **{
                **record.to_dict(),
                "withdrawn": record.withdrawn
                or record.sheet_ref in withdrawn
                or record.sheet_no in withdrawn,
            }
        )
        for record in records
    ]


def coerce_registration(value: Registration | dict[str, Any]) -> Registration:
    if isinstance(value, Registration):
        return value
    if not isinstance(value, dict):
        raise BusinessError("registrations must be Registration objects or objects", 400, code="invalid_field")
    try:
        return Registration(
            reg_id=str(value["reg_id"]),
            task_ref=str(value.get("task_ref", TASK_REF)),
            parcel_no=str(value["parcel_no"]),
            team=str(value["team"]),
            team_name=str(value.get("team_name") or TEAM_BY_ID.get(str(value["team"]), {}).get("team_name", str(value["team"]))),
            sheet_ref=str(value.get("sheet_ref", "")),
            sheet_no=str(value["sheet_no"]),
            vertices=int(value["vertices"]),
            withdrawn=bool(value.get("withdrawn", False)),
        )
    except KeyError as error:
        raise BusinessError(f"registration missing field {error}", 400, code="invalid_field") from None


# ---------------------------------------------------------------------------
# 点算：照名册逐笔点数
# ---------------------------------------------------------------------------


def tally(records: Sequence[Registration | dict[str, Any]], roster: Sequence[str] | None = None) -> dict[str, Any]:
    """把登记逐笔点到宗号上：96 件 / 48 宗，并给出来名册核对结果。"""
    items = [coerce_registration(record) for record in records]
    if roster is None:
        seen: list[str] = []
        for record in items:
            if record.parcel_no not in seen:
                seen.append(record.parcel_no)
        roster_order = seen
    else:
        roster_order = list(roster)

    by_parcel: dict[str, list[Registration]] = {parcel: [] for parcel in roster_order}
    extra_parcels: list[str] = []
    for record in items:
        bucket = by_parcel.get(record.parcel_no)
        if bucket is None:
            extra_parcels.append(record.parcel_no)
        else:
            bucket.append(record)

    by_team = {team_id: 0 for team_id in TEAM_ORDER}
    vertices_by_team = {team_id: 0 for team_id in TEAM_ORDER}
    withdrawn_by_team = {team_id: 0 for team_id in TEAM_ORDER}
    for record in items:
        if record.team in by_team:
            by_team[record.team] += 1
            vertices_by_team[record.team] += record.vertices
            if record.withdrawn:
                withdrawn_by_team[record.team] += 1

    pieces_by_parcel = {parcel: len(bucket) for parcel, bucket in by_parcel.items()}
    missing_parcels = [parcel for parcel in roster_order if not by_parcel[parcel]]
    incomplete_parcels = [
        parcel
        for parcel, bucket in by_parcel.items()
        if len({record.team for record in bucket}) < REGISTRATIONS_PER_PARCEL
    ]
    return {
        "task_ref": items[0].task_ref if items else TASK_REF,
        "registrations": len(items),
        "roster_parcels": len(roster_order),
        "parcels": len(roster_order),
        "pieces_by_parcel": pieces_by_parcel,
        "by_team": by_team,
        "vertices_by_team": vertices_by_team,
        "withdrawn_by_team": withdrawn_by_team,
        "missing_parcels": missing_parcels,
        "extra_parcels": sorted(set(extra_parcels)),
        "incomplete_parcels": incomplete_parcels,
        "complete": (
            not missing_parcels
            and not extra_parcels
            and not incomplete_parcels
            and (roster is not None or len(items) == REGISTRATION_COUNT)
        ),
    }


# ---------------------------------------------------------------------------
# 归属：同一时点的逐宗资格与领分线
# ---------------------------------------------------------------------------


def _choice(value: Any) -> dict[str, str | None]:
    if isinstance(value, str):
        return {"team": value, "sheet_no": None}
    if isinstance(value, dict):
        team = value.get("team") or value.get("team_id") or value.get("claimant_team")
        sheet = value.get("sheet_no") or value.get("claimant_sheet_no") or value.get("sheet")
        if not team:
            raise BusinessError("claim line requires a team", 400, code="invalid_field")
        return {"team": str(team), "sheet_no": str(sheet) if sheet else None}
    raise BusinessError("claim line must be a team id or an object", 400, code="invalid_field")


def normalize_claimants(body: dict[str, Any]) -> dict[str, dict[str, str | None]]:
    """从签单请求中提取逐宗指定领分队（``lines`` 或 ``claimants``）。"""
    claimants: dict[str, dict[str, str | None]] = {}
    raw_map = body.get("claimants")
    if isinstance(raw_map, dict):
        for parcel_no, choice in raw_map.items():
            claimants[str(parcel_no)] = _choice(choice)
    lines = body.get("lines")
    if isinstance(lines, list):
        for item in lines:
            if not isinstance(item, dict):
                raise BusinessError("piece order lines must be objects", 400, code="invalid_field")
            parcel_no = item.get("parcel_no") or item.get("parcel")
            if not isinstance(parcel_no, str) or not parcel_no:
                raise BusinessError("piece order line requires parcel_no", 400, code="invalid_field")
            claimants[parcel_no] = _choice(item)
    elif lines is not None:
        raise BusinessError("piece order lines must be a list", 400, code="invalid_field")
    return claimants


def normalize_prefer(value: Any) -> tuple[str, ...]:
    if value is None:
        return DEFAULT_PREFER
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)) or not value:
        raise BusinessError("prefer must be a non-empty list of team ids", 400, code="invalid_field")
    prefer = tuple(str(team) for team in value)
    unknown = [team for team in prefer if team not in TEAM_BY_ID]
    if unknown:
        raise BusinessError(f"unknown team in prefer: {unknown}", 400, code="invalid_field")
    return prefer


def _eligibility(record: Registration) -> dict[str, Any]:
    return {
        "team": record.team,
        "team_name": record.team_name,
        "sheet_ref": record.sheet_ref,
        "sheet_no": record.sheet_no,
        "reg_id": record.reg_id,
        "vertices": record.vertices,
        "basis": TEAM_BY_ID.get(record.team, {}).get("basis", ""),
    }


def _line_digest(line: dict[str, Any]) -> str:
    material = json.dumps(
        {
            "parcel_no": line["parcel_no"],
            "claimant_team": line["claimant_team"],
            "claimant_sheet_no": line["claimant_sheet_no"],
            "claimant_reg_ref": line["claimant_reg_ref"],
            "eligible_teams": line["eligible_teams"],
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256(material.encode("utf-8")).hexdigest()


def evaluate(
    records: Sequence[Registration | dict[str, Any]],
    roster: Sequence[str] | None = None,
    claimants: dict[str, Any] | None = None,
    prefer: Sequence[str] | None = None,
) -> dict[str, Any]:
    """点算并给出全部 48 宗的归属（试算热路径，纯内存、无 IO）。

    返回的每条 ``lines`` 对应计件单上的一分线：``points`` 恒为 1，
    ``claimant_*`` 是实际领分队与其登记幅号，``eligible`` 是签单时点
    全部有效记录对应的领分资格（双有效时含两队）。
    """
    items = [coerce_registration(record) for record in records]
    tally_report = tally(items, roster)
    roster_order = list(roster) if roster is not None else [
        parcel for parcel in tally_report["pieces_by_parcel"]
    ]
    preference = normalize_prefer(list(prefer) if prefer is not None else None)
    rank = {team: index for index, team in enumerate(preference)}
    choices = claimants or {}

    lines: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    digest_material: list[str] = []
    eligible_both = 0

    for seq, parcel_no in enumerate(roster_order, start=1):
        parcel_records = [record for record in items if record.parcel_no == parcel_no]
        parcel_records.sort(key=lambda record: rank.get(record.team, len(rank)))
        valid = [record for record in parcel_records if not record.withdrawn]
        eligible = [_eligibility(record) for record in valid]
        eligible_teams = [entry["team"] for entry in eligible]
        eligible_sheets = {entry["team"]: entry["sheet_no"] for entry in eligible}
        if len(valid) >= REGISTRATIONS_PER_PARCEL:
            eligible_both += 1

        if not valid:
            excluded.append(
                {"seq": seq, "parcel_no": parcel_no, "reason": "no_valid_registration"}
            )
            digest_material.append(f"{parcel_no}:none")
            continue

        selection = "default"
        chosen: Registration
        if parcel_no in choices:
            choice = _choice(choices[parcel_no])
            wanted_team = choice["team"]
            wanted_sheet = choice.get("sheet_no")
            chosen = next((record for record in valid if record.team == wanted_team), None)
            if chosen is None:
                raise BusinessError(
                    f"宗号 {parcel_no} 指定的领分队 {wanted_team} 在认领时点无有效记录",
                    409,
                    code="claim_not_eligible",
                )
            if wanted_sheet and wanted_sheet != chosen.sheet_no:
                raise BusinessError(
                    f"宗号 {parcel_no} 领分队幅号 {wanted_sheet} 与该队登记幅号 {chosen.sheet_no} 对不上",
                    409,
                    code="claim_sheet_mismatch",
                )
            selection = "explicit"
        else:
            chosen = next(
                (record for team in preference for record in valid if record.team == team),
                valid[0],
            )

        line = {
            "seq": seq,
            "parcel_no": parcel_no,
            "points": 1,
            "claimant": _eligibility(chosen),
            "claimant_team": chosen.team,
            "claimant_team_name": chosen.team_name,
            "claimant_sheet_ref": chosen.sheet_ref,
            "claimant_sheet_no": chosen.sheet_no,
            "claimant_sheet": chosen.sheet_no,
            "claimant_reg_ref": chosen.reg_id,
            "claimant_vertices": chosen.vertices,
            "eligible": eligible,
            "eligible_teams": eligible_teams,
            "eligible_sheets": eligible_sheets,
            "selection": selection,
        }
        line["digest"] = _line_digest(line)
        lines.append(line)
        digest_material.append(
            f"{parcel_no}:{chosen.team}:{chosen.sheet_no}:{','.join(eligible_teams)}"
        )

    snapshot_digest = sha256("|".join(digest_material).encode("utf-8")).hexdigest()
    return {
        "status": "attributed",
        "task_ref": tally_report["task_ref"],
        "roster": roster_order,
        "tally": tally_report,
        "registrations": len(items),
        "parcels": len(roster_order),
        "valid_parcels": len(lines),
        "excluded_parcels": len(excluded),
        "total_points": len(lines),
        "eligible_both": eligible_both,
        "lines": lines,
        # 语义别名：“看到全部归属”的归属表。
        "attributions": lines,
        "excluded": excluded,
        "snapshot_digest": snapshot_digest,
    }


# 常用别名：试算 / 归属 / 结算同义入口。
attribute = evaluate
adjudicate = evaluate
settle = evaluate
compute_attribution = evaluate
calculate_attribution = evaluate
trial_once = evaluate


# ---------------------------------------------------------------------------
# 20 次试算与 12 毫秒 SLO
# ---------------------------------------------------------------------------


def run_trial(
    records: Sequence[Registration | dict[str, Any]] | None = None,
    runs: int = TRIAL_RUNS,
    limit_ms: float = TRIAL_LIMIT_MS,
) -> dict[str, Any]:
    """连做 ``runs`` 次“点算 → 全部归属”，逐次计时并核对 12ms SLO。

    题面契约：标准 96 笔登记连做 20 次，至少 19 次不超过 12 毫秒。
    """
    if type(runs) is not int or not 1 <= runs <= 10000:
        raise BusinessError("runs expects an integer from 1 to 10000", 400, code="invalid_field")
    if not isinstance(limit_ms, (int, float)) or limit_ms <= 0:
        raise BusinessError("limit_ms expects a positive number", 400, code="invalid_field")
    source = CANONICAL_RECORDS if records is None else records

    times_ms: list[float] = []
    report: dict[str, Any] | None = None
    for _ in range(runs):
        started = time.perf_counter()
        report = evaluate(source)
        times_ms.append((time.perf_counter() - started) * 1000.0)

    fast_runs = sum(1 for elapsed in times_ms if elapsed <= float(limit_ms))
    required_fast = TRIAL_FAST_REQUIRED if runs == TRIAL_RUNS else max(1, runs - 1)
    ordered = sorted(times_ms)
    return {
        "status": "trial_complete",
        "task_ref": report["task_ref"] if report else TASK_REF,
        "registrations": len(source),
        "parcels": report["parcels"] if report else 0,
        "total_points": report["total_points"] if report else 0,
        "runs": runs,
        "limit_ms": float(limit_ms),
        "fast_runs": fast_runs,
        "slow_runs": runs - fast_runs,
        "required_fast": required_fast,
        "passed": fast_runs >= required_fast,
        "times_ms": times_ms,
        "min_ms": ordered[0],
        "max_ms": ordered[-1],
        "mean_ms": sum(times_ms) / runs,
        "p95_ms": ordered[min(runs - 1, int(round(0.95 * (runs - 1))))],
        "contract": {
            "runs": TRIAL_RUNS,
            "limit_ms": TRIAL_LIMIT_MS,
            "fast_required": TRIAL_FAST_REQUIRED,
            "achieved_fast": fast_runs if runs == TRIAL_RUNS else None,
            "passed": fast_runs >= TRIAL_FAST_REQUIRED if runs == TRIAL_RUNS else None,
        },
        "attribution": {
            "lines": report["lines"] if report else [],
            "excluded": report["excluded"] if report else [],
            "eligible_both": report["eligible_both"] if report else 0,
            "snapshot_digest": report["snapshot_digest"] if report else None,
        },
    }


# 别名：trial/benchmark 即 20 次连做试算。
trial = run_trial
benchmark = run_trial
run_benchmark = run_trial
trial_run = run_trial


def trial_command(conn, body: dict[str, Any], role: str) -> dict[str, Any]:
    """``piecework-trial`` 命令：对标准 96 笔登记做 SLO 试算（不依赖库状态）。"""
    runs = body.get("runs", TRIAL_RUNS)
    limit_ms = body.get("limit_ms", TRIAL_LIMIT_MS)
    if runs is not None and type(runs) is not int:
        raise BusinessError("runs expects an integer", 400, code="invalid_field")
    if limit_ms is not None and not isinstance(limit_ms, (int, float)):
        raise BusinessError("limit_ms expects a number", 400, code="invalid_field")
    return run_trial(runs=runs or TRIAL_RUNS, limit_ms=float(limit_ms or TRIAL_LIMIT_MS))


# ---------------------------------------------------------------------------
# 持久化：名册、撤幅、签单、原单查询
# ---------------------------------------------------------------------------


def seed_task(conn, task_ref: str = TASK_REF) -> dict[str, int]:
    """把标准 48 宗 / 96 笔登记与两幅安装进计件单库（幂等）。"""
    conn.execute("INSERT OR IGNORE INTO pw_state(task_ref, version) VALUES (?, 0)", (task_ref,))
    inserted_sheets = 0
    for spec in TEAMS:
        existing = conn.execute("SELECT 1 FROM pw_sheets WHERE ref=?", (spec["sheet_ref"],)).fetchone()
        if existing is None:
            conn.execute(
                """INSERT INTO pw_sheets
                   (ref, task_ref, sheet_no, team, team_name, title, vertices, revision, withdrawn)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0)""",
                (
                    spec["sheet_ref"], task_ref, spec["sheet_no"], spec["team"],
                    spec["team_name"], spec.get("title", ""), spec["vertices"],
                ),
            )
            inserted_sheets += 1
    inserted_registrations = 0
    for index, parcel_no in enumerate(CANONICAL_ROSTER, start=1):
        for spec in TEAMS:
            reg_id = f"pw-reg-{spec['team']}-{index:03d}"
            if conn.execute("SELECT 1 FROM pw_registrations WHERE ref=?", (reg_id,)).fetchone() is None:
                conn.execute(
                    """INSERT INTO pw_registrations
                       (ref, task_ref, parcel_no, team, team_name, sheet_ref, sheet_no, vertices, seq)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        reg_id, task_ref, parcel_no, spec["team"], spec["team_name"],
                        spec["sheet_ref"], spec["sheet_no"], spec["vertices"], index,
                    ),
                )
                inserted_registrations += 1
    return {
        "task_ref": task_ref,
        "sheets": len(TEAMS),
        "registrations": REGISTRATION_COUNT,
        "inserted_sheets": inserted_sheets,
        "inserted_registrations": inserted_registrations,
    }


def load_records(conn, task_ref: str = TASK_REF) -> list[Registration]:
    """从名册库读取某任务的 96 笔登记，并按图幅撤回状态叠加有效性。"""
    rows = conn.execute(
        """SELECT r.ref AS reg_id, r.task_ref AS task_ref, r.parcel_no AS parcel_no,
                  r.team AS team, r.team_name AS team_name, r.sheet_ref AS sheet_ref,
                  r.sheet_no AS sheet_no, r.vertices AS vertices, r.seq AS seq,
                  COALESCE(s.withdrawn, 0) AS sheet_withdrawn
           FROM pw_registrations r
           LEFT JOIN pw_sheets s ON s.ref = r.sheet_ref
           WHERE r.task_ref = ?
           ORDER BY r.seq, CASE r.team WHEN 'jia' THEN 0 ELSE 1 END""",
        (task_ref,),
    ).fetchall()
    return [
        Registration(
            reg_id=row["reg_id"], task_ref=row["task_ref"], parcel_no=row["parcel_no"],
            team=row["team"], team_name=row["team_name"], sheet_ref=row["sheet_ref"],
            sheet_no=row["sheet_no"], vertices=row["vertices"],
            withdrawn=bool(row["sheet_withdrawn"]),
        )
        for row in rows
    ]


def roster_from_db(conn, task_ref: str = TASK_REF) -> list[str]:
    rows = conn.execute(
        """SELECT parcel_no FROM pw_registrations WHERE task_ref=?
           GROUP BY parcel_no ORDER BY MIN(seq), parcel_no""",
        (task_ref,),
    ).fetchall()
    return [row["parcel_no"] for row in rows]


def order_request_digest(body: dict[str, Any]) -> str:
    """对原单号 + 任务 + 逐宗指定 + 优先序的语义请求做摘要（重试比对用）。"""
    semantic = {
        "order_no": body.get("order_no") or body.get("ref"),
        "task_ref": body.get("task_ref", TASK_REF),
        "prefer": body.get("prefer"),
        "claimants": body.get("claimants"),
        "lines": body.get("lines"),
    }
    return sha256(
        json.dumps(semantic, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _line_to_dict(row) -> dict[str, Any]:
    return {
        "seq": row["seq"],
        "parcel_no": row["parcel_no"],
        "points": row["points"],
        "claimant_team": row["claimant_team"],
        "claimant_team_name": row["claimant_team_name"],
        "claimant_sheet_ref": row["claimant_sheet_ref"],
        "claimant_sheet_no": row["claimant_sheet_no"],
        "claimant_sheet": row["claimant_sheet_no"],
        "claimant_reg_ref": row["claimant_reg_ref"],
        "selection": row["selection"],
        "eligible": json.loads(row["eligible_json"]),
        "eligible_teams": [entry["team"] for entry in json.loads(row["eligible_json"])],
        "eligible_sheets": {
            entry["team"]: entry["sheet_no"] for entry in json.loads(row["eligible_json"])
        },
        "digest": row["digest"],
    }


def inspect_order(conn, order_no: str) -> dict[str, Any]:
    """读取原单及其签时冻结的逐宗归属（名册查原单入口）。"""
    order = conn.execute("SELECT * FROM pw_orders WHERE order_no=?", (order_no,)).fetchone()
    if order is None:
        raise BusinessError("计件原单不存在", 404, code="not_found")
    line_rows = conn.execute(
        "SELECT * FROM pw_order_lines WHERE order_no=? ORDER BY seq", (order_no,)
    ).fetchall()
    exclusion_rows = conn.execute(
        "SELECT seq, parcel_no, reason FROM pw_order_exclusions WHERE order_no=? ORDER BY seq",
        (order_no,),
    ).fetchall()
    lines = [_line_to_dict(row) for row in line_rows]
    return {
        "order_no": order["order_no"],
        "ref": order["order_no"],
        "task_ref": order["task_ref"],
        "status": order["status"],
        "signer": order["signer"],
        "signed_at": order["signed_at"],
        "snapshot_version": order["snapshot_version"],
        "snapshot_digest": order["snapshot_digest"],
        "total_roster_parcels": order["total_roster_parcels"],
        "total_points": order["total_points"],
        "eligible_both": order["eligible_both"],
        "lines": lines,
        "attributions": lines,
        "excluded": [dict(row) for row in exclusion_rows],
    }


def sign(conn, body: dict[str, Any], role: str) -> dict[str, Any]:
    """签单（``piece-order`` 命令处理器）。

    在调用方已开启的写事务内完成：读整份名册同一时点状态 → 纯函数归属 →
    写原单/冻结线/记工台账。同一 ``order_no`` 的重试直接返回原单。
    """
    order_no = require_text(body, "order_no", limit=96, default=body.get("ref", ""))
    if not order_no:
        order_no = require_text(body, "ref", limit=96)
    task_ref = require_text(body, "task_ref", limit=80, default=TASK_REF)
    signer = require_text(body, "signer", limit=80, default=role)
    claimants = normalize_claimants(body)
    prefer = normalize_prefer(body.get("prefer"))
    digest = order_request_digest(body)

    existing = conn.execute("SELECT * FROM pw_orders WHERE order_no=?", (order_no,)).fetchone()
    if existing is not None:
        if existing["body_digest"] != digest:
            raise BusinessError(
                "原单号已签单；断线重试必须使用完全相同的签单内容",
                409,
                code="order_conflict",
            )
        # 原单号重试：返回签时原单，不写任何新记工。
        return inspect_order(conn, order_no)

    state = conn.execute("SELECT version FROM pw_state WHERE task_ref=?", (task_ref,)).fetchone()
    if state is None:
        raise BusinessError("名册任务尚未安装，请先执行 seed", 404, code="roster_missing")

    records = load_records(conn, task_ref)
    if not records:
        raise BusinessError("名册中没有该任务的登记记录", 404, code="roster_missing")
    roster = roster_from_db(conn, task_ref)
    report = evaluate(records, roster=roster, claimants=claimants, prefer=prefer)

    snapshot_version = int(state["version"])
    conn.execute(
        """INSERT INTO pw_orders
           (order_no, task_ref, status, total_roster_parcels, total_points, eligible_both,
            snapshot_version, snapshot_digest, body_digest, signer)
           VALUES (?, ?, 'signed', ?, ?, ?, ?, ?, ?, ?)""",
        (
            order_no, task_ref, len(roster), report["total_points"], report["eligible_both"],
            snapshot_version, report["snapshot_digest"], digest, signer,
        ),
    )
    for line in report["lines"]:
        eligible_json = json.dumps(line["eligible"], ensure_ascii=False, sort_keys=True)
        conn.execute(
            """INSERT INTO pw_order_lines
               (order_no, seq, parcel_no, points, claimant_team, claimant_team_name,
                claimant_sheet_ref, claimant_sheet_no, claimant_reg_ref, selection,
                eligible_json, digest)
               VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                order_no, line["seq"], line["parcel_no"], line["claimant_team"],
                line["claimant_team_name"], line["claimant_sheet_ref"],
                line["claimant_sheet_no"], line["claimant_reg_ref"], line["selection"],
                eligible_json, line["digest"],
            ),
        )
        conn.execute(
            """INSERT INTO pw_work_ledger
               (order_no, task_ref, parcel_no, points, team, team_name, sheet_no)
               VALUES (?, ?, ?, 1, ?, ?, ?)""",
            (
                order_no, task_ref, line["parcel_no"], line["claimant_team"],
                line["claimant_team_name"], line["claimant_sheet_no"],
            ),
        )
    for excluded in report["excluded"]:
        conn.execute(
            "INSERT INTO pw_order_exclusions(order_no, seq, parcel_no, reason) VALUES (?, ?, ?, ?)",
            (order_no, excluded["seq"], excluded["parcel_no"], excluded["reason"]),
        )
    return inspect_order(conn, order_no)


# 仓库命令约定的标准处理器名。
apply = sign


def sign_order(path: str, body: dict[str, Any], role: str = "operator") -> dict[str, Any]:
    """脚本/测试便捷入口：开一个写事务、确保标准名册存在后签单。"""
    from runtime import storage

    task_ref = body.get("task_ref", TASK_REF)
    with storage.transaction(path) as conn:
        seed_task(conn, task_ref)
        return sign(conn, body, role)


def inspect(conn, body: dict[str, Any], role: str) -> dict[str, Any]:
    order_no = require_text(body, "ref", limit=96, default=body.get("order_no", ""))
    if not order_no:
        order_no = require_text(body, "order_no", limit=96)
    return inspect_order(conn, order_no)


def history(conn, body: dict[str, Any], role: str) -> dict[str, Any]:
    order_no = require_text(body, "ref", limit=96, default=body.get("order_no", ""))
    if not order_no:
        order_no = require_text(body, "order_no", limit=96)
    order = conn.execute("SELECT * FROM pw_orders WHERE order_no=?", (order_no,)).fetchone()
    if order is None:
        raise BusinessError("计件原单不存在", 404, code="not_found")
    line_count = conn.execute(
        "SELECT COUNT(*) AS n FROM pw_order_lines WHERE order_no=?", (order_no,)
    ).fetchone()["n"]
    revision = {
        "ref": order["order_no"],
        "order_no": order["order_no"],
        "revision": 1,
        "status": order["status"],
        "source": order["signer"],
        "recorded_at": order["signed_at"],
        "task_ref": order["task_ref"],
        "total_points": order["total_points"],
        "line_count": line_count,
        "snapshot_version": order["snapshot_version"],
        "snapshot_digest": order["snapshot_digest"],
    }
    return {"ref": order_no, "order_no": order_no, "revisions": [revision]}


def available(conn, body: dict[str, Any], role: str) -> dict[str, Any]:
    cursor = require_text(body, "after", limit=96, default="", allow_empty=True)
    maximum = require_int_limit(body, "limit", 1, 100, 25)
    rows = conn.execute(
        """SELECT order_no, task_ref, status, total_roster_parcels, total_points,
                  eligible_both, snapshot_version, signer, signed_at
           FROM pw_orders WHERE order_no > ? ORDER BY order_no LIMIT ?""",
        (cursor, maximum),
    ).fetchall()
    entries = [dict(row) for row in rows]
    return {"entries": entries, "after": entries[-1]["order_no"] if len(entries) == maximum else None}


def require_int_limit(body: dict[str, Any], name: str, lower: int, upper: int, default: int) -> int:
    value = body.get(name, default)
    if type(value) is int and lower <= value <= upper:
        return value
    raise BusinessError(f"{name} expects an integer from {lower} to {upper}", 400, code="invalid_field")


def withdraw_sheet(conn, body: dict[str, Any], role: str) -> dict[str, Any]:
    """管理员撤幅：图幅撤回即其上 48 笔登记随幅失效，并推进整单状态版本。"""
    ref = require_text(body, "ref", limit=80)
    expected = require_int_limit(body, "expected_revision", 1, 1_000_000_000, 1)
    reason = require_text(body, "reason", limit=200, default="随图幅撤回")
    sheet = conn.execute("SELECT * FROM pw_sheets WHERE ref=?", (ref,)).fetchone()
    if sheet is None:
        raise BusinessError("图幅不存在", 404, code="not_found")
    if sheet["revision"] != expected:
        raise BusinessError("图幅版本已变化，请刷新后重试", 409, code="stale_revision")
    if sheet["withdrawn"]:
        return {
            "ref": ref, "sheet_no": sheet["sheet_no"], "revision": expected,
            "status": "withdrawn", "already": True,
        }
    conn.execute(
        """UPDATE pw_sheets
           SET withdrawn=1, withdrawn_at=CURRENT_TIMESTAMP, reason=?, revision=revision+1
           WHERE ref=?""",
        (reason, ref),
    )
    conn.execute("UPDATE pw_state SET version=version+1 WHERE task_ref=?", (sheet["task_ref"],))
    version = conn.execute(
        "SELECT version FROM pw_state WHERE task_ref=?", (sheet["task_ref"],)
    ).fetchone()["version"]
    return {
        "ref": ref,
        "sheet_no": sheet["sheet_no"],
        "team": sheet["team"],
        "revision": expected + 1,
        "status": "withdrawn",
        "task_ref": sheet["task_ref"],
        "snapshot_version": version,
        "reason": reason,
    }


def list_sheets(conn, body: dict[str, Any], role: str) -> dict[str, Any]:
    task_ref = require_text(body, "task_ref", limit=80, default=TASK_REF)
    rows = conn.execute(
        """SELECT s.ref, s.task_ref, s.sheet_no, s.team, s.team_name, s.title,
                  s.vertices, s.revision, s.withdrawn, s.reason, s.withdrawn_at,
                  (SELECT COUNT(*) FROM pw_registrations r WHERE r.sheet_ref=s.ref) AS registrations,
                  (SELECT version FROM pw_state st WHERE st.task_ref=s.task_ref) AS state_version
           FROM pw_sheets s WHERE s.task_ref=? ORDER BY s.team""",
        (task_ref,),
    ).fetchall()
    return {"task_ref": task_ref, "sheets": [dict(row) for row in rows]}


def roster_view(conn, body: dict[str, Any], role: str) -> dict[str, Any]:
    """照当前名册状态做一次实时试算（撤幅后的余队归属由此可见；不改原单）。"""
    task_ref = require_text(body, "task_ref", limit=80, default=TASK_REF)
    claimants = normalize_claimants(body)
    prefer = normalize_prefer(body.get("prefer"))
    state = conn.execute("SELECT version FROM pw_state WHERE task_ref=?", (task_ref,)).fetchone()
    records = load_records(conn, task_ref)
    report = evaluate(records, roster=roster_from_db(conn, task_ref), claimants=claimants, prefer=prefer)
    report["snapshot_version"] = state["version"] if state else 0
    report["source"] = "roster"
    return report


# ---------------------------------------------------------------------------
# 命令行试算入口：python3 -m domain.piecework [--runs 20] [--limit-ms 12]
# ---------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="水口计件单 96 笔登记 · 20 次试算 SLO")
    parser.add_argument("--runs", type=int, default=TRIAL_RUNS)
    parser.add_argument("--limit-ms", type=float, default=TRIAL_LIMIT_MS)
    parser.add_argument("--quiet", action="store_true", help="只打印一行结论")
    args = parser.parse_args(argv)

    report = run_trial(runs=args.runs, limit_ms=args.limit_ms)
    if args.quiet:
        print(
            f"piecework trial: {report['fast_runs']}/{report['runs']} runs <= "
            f"{report['limit_ms']:.1f}ms; max={report['max_ms']:.4f}ms "
            f"mean={report['mean_ms']:.4f}ms; passed={report['passed']}"
        )
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
