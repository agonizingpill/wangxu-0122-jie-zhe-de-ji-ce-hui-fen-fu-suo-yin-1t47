-- 水口测绘队 · 月底计件单
-- 一项任务 48 宗：甲队每宗 4 个界点登记在甲幅，乙队在另一幅补录每宗 8 个界点。
-- 照名册逐笔点数为 96 笔登记；每宗只发一个整工分，签单时整单按同一时点认领分资格。

CREATE TABLE pw_sheets (
    ref TEXT PRIMARY KEY CHECK(length(ref) BETWEEN 1 AND 80),
    task_ref TEXT NOT NULL CHECK(length(task_ref) BETWEEN 1 AND 80),
    sheet_no TEXT NOT NULL CHECK(length(sheet_no) BETWEEN 1 AND 80),
    team TEXT NOT NULL CHECK(team IN ('jia','yi')),
    team_name TEXT NOT NULL CHECK(length(team_name) BETWEEN 1 AND 40),
    title TEXT NOT NULL DEFAULT '',
    vertices INTEGER NOT NULL CHECK(vertices BETWEEN 1 AND 10000),
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    reason TEXT,
    withdrawn_at TEXT
);

CREATE TABLE pw_registrations (
    ref TEXT PRIMARY KEY CHECK(length(ref) BETWEEN 1 AND 80),
    task_ref TEXT NOT NULL CHECK(length(task_ref) BETWEEN 1 AND 80),
    parcel_no TEXT NOT NULL CHECK(length(parcel_no) BETWEEN 1 AND 80),
    team TEXT NOT NULL CHECK(team IN ('jia','yi')),
    team_name TEXT NOT NULL CHECK(length(team_name) BETWEEN 1 AND 40),
    sheet_ref TEXT NOT NULL REFERENCES pw_sheets(ref),
    sheet_no TEXT NOT NULL CHECK(length(sheet_no) BETWEEN 1 AND 80),
    vertices INTEGER NOT NULL CHECK(vertices BETWEEN 1 AND 10000),
    seq INTEGER NOT NULL CHECK(seq > 0),
    UNIQUE(task_ref, parcel_no, team)
);
CREATE INDEX pw_registrations_by_parcel ON pw_registrations(task_ref, parcel_no, team);
CREATE INDEX pw_registrations_by_sheet ON pw_registrations(sheet_ref);

-- 每个任务一个单调状态版本：撤幅推进版本，签单记录签时版本作为整单同一时点凭证。
CREATE TABLE pw_state (
    task_ref TEXT PRIMARY KEY CHECK(length(task_ref) BETWEEN 1 AND 80),
    version INTEGER NOT NULL DEFAULT 0 CHECK(version >= 0)
);

-- 计件单以原单号为主键：断线重试同一原单号只返回原单，不重复记工。
CREATE TABLE pw_orders (
    order_no TEXT PRIMARY KEY CHECK(length(order_no) BETWEEN 1 AND 96),
    task_ref TEXT NOT NULL CHECK(length(task_ref) BETWEEN 1 AND 80),
    status TEXT NOT NULL DEFAULT 'signed' CHECK(status IN ('signed','void')),
    total_roster_parcels INTEGER NOT NULL CHECK(total_roster_parcels >= 0),
    total_points INTEGER NOT NULL CHECK(total_points >= 0),
    eligible_both INTEGER NOT NULL DEFAULT 0 CHECK(eligible_both >= 0),
    snapshot_version INTEGER NOT NULL CHECK(snapshot_version >= 0),
    snapshot_digest TEXT NOT NULL CHECK(length(snapshot_digest) = 64),
    body_digest TEXT NOT NULL CHECK(length(body_digest) = 64),
    signer TEXT NOT NULL CHECK(length(signer) BETWEEN 1 AND 80),
    signed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX pw_orders_by_task ON pw_orders(task_ref, signed_at);

-- 签单时冻结的逐宗归属：日后名册查原单看到的永远是签时的领分队与幅号。
CREATE TABLE pw_order_lines (
    order_no TEXT NOT NULL REFERENCES pw_orders(order_no),
    seq INTEGER NOT NULL CHECK(seq > 0),
    parcel_no TEXT NOT NULL CHECK(length(parcel_no) BETWEEN 1 AND 80),
    points INTEGER NOT NULL DEFAULT 1 CHECK(points = 1),
    claimant_team TEXT NOT NULL CHECK(claimant_team IN ('jia','yi','none')),
    claimant_team_name TEXT NOT NULL,
    claimant_sheet_ref TEXT NOT NULL DEFAULT '',
    claimant_sheet_no TEXT NOT NULL,
    claimant_reg_ref TEXT NOT NULL,
    selection TEXT NOT NULL CHECK(selection IN ('explicit','default')),
    eligible_json TEXT NOT NULL,
    digest TEXT NOT NULL CHECK(length(digest) = 64),
    PRIMARY KEY(order_no, parcel_no)
);
CREATE INDEX pw_order_lines_by_parcel ON pw_order_lines(parcel_no);

-- 记工台账：每宗一行一个整工分，(原单号, 宗号) 唯一，数据库层兜底防重复记工。
CREATE TABLE pw_work_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_no TEXT NOT NULL REFERENCES pw_orders(order_no),
    task_ref TEXT NOT NULL,
    parcel_no TEXT NOT NULL,
    points INTEGER NOT NULL DEFAULT 1 CHECK(points = 1),
    team TEXT NOT NULL,
    team_name TEXT NOT NULL,
    sheet_no TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(order_no, parcel_no)
);
CREATE INDEX pw_work_ledger_by_task ON pw_work_ledger(task_ref, parcel_no);

-- 签单时点两份记录均已随幅撤回、因而无有效宗号的排除清单。
CREATE TABLE pw_order_exclusions (
    order_no TEXT NOT NULL REFERENCES pw_orders(order_no),
    seq INTEGER NOT NULL,
    parcel_no TEXT NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY(order_no, parcel_no)
);
