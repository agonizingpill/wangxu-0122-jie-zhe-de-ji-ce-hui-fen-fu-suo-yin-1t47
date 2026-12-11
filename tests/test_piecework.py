"""水口测绘队月底计件单契约测试。

覆盖题面全部可核验承诺：

* 48 宗 × 两队 = 96 笔登记的点算结构；
* 每宗一个整工分（归属后恰 48 条计分线，不是 96 分）；
* 双份有效时两队都有资格、默认归属与逐宗幅号对上；
* 一份随图幅撤回时余下那队领分；
* 20 次试算至少 19 次 ≤ 12ms；
* 签单与撤幅并发时整单同一时点快照（线性一致的两种世界之一）；
* 原单号重试不重复记工（含并发同单号）、异内容冲突；
* 日后查原单仍见签时领分队与幅号（冻结）。
"""
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from domain import piecework as pw
from domain.piecework import (
    PARCEL_COUNT,
    REGISTRATION_COUNT,
    TRIAL_LIMIT_MS,
    TRIAL_RUNS,
    TRIAL_FAST_REQUIRED,
)
from runtime import dispatch, storage
from runtime.errors import BusinessError

ROOT = Path(pw.__file__).resolve().parents[1]
JIA_SHEET = "pw-sheet-jia"
YI_SHEET = "pw-sheet-yi"


class PieceworkPureCoreTests(unittest.TestCase):
    """无数据库热路径：点算 → 全部归属 → 试算 SLO。"""

    def test_canonical_dataset_is_exactly_48_parcels_96_registrations(self):
        records = pw.build_registrations()
        self.assertEqual(REGISTRATION_COUNT, 96)
        self.assertEqual(len(records), 96)
        roster = pw.build_roster()
        self.assertEqual(len(roster), PARCEL_COUNT)
        self.assertEqual(roster[0], "SK-001")
        self.assertEqual(roster[-1], "SK-048")
        self.assertEqual({r.parcel_no for r in records}, set(roster))
        jia = [r for r in records if r.team == "jia"]
        yi = [r for r in records if r.team == "yi"]
        self.assertEqual((len(jia), len(yi)), (48, 48))
        self.assertEqual({r.vertices for r in jia}, {4})  # 甲队每宗四个界点
        self.assertEqual({r.vertices for r in yi}, {8})    # 乙队补录八个界点
        self.assertEqual({r.sheet_no for r in jia}, {"SK-FU-A"})
        self.assertEqual({r.sheet_no for r in yi}, {"SK-FU-B"})
        # 同一宗上恰有甲、乙各一笔，且幅号不同（乙在另一幅）。
        for parcel in roster:
            pair = sorted((r.team, r.sheet_no) for r in records if r.parcel_no == parcel)
            self.assertEqual(pair, [("jia", "SK-FU-A"), ("yi", "SK-FU-B")])

    def test_tally_counts_96_pieces_against_roster(self):
        report = pw.tally(pw.build_registrations(), pw.build_roster())
        self.assertEqual(report["registrations"], 96)
        self.assertEqual(report["roster_parcels"], 48)
        self.assertTrue(report["complete"])
        self.assertEqual(set(report["by_team"]), {"jia", "yi"})
        self.assertEqual(report["by_team"], {"jia": 48, "yi": 48})
        self.assertEqual(report["vertices_by_team"], {"jia": 192, "yi": 384})
        self.assertTrue(all(n == 2 for n in report["pieces_by_parcel"].values()))

    def test_default_attribution_keeps_one_whole_point_per_parcel(self):
        result = pw.evaluate(pw.build_registrations())
        self.assertEqual(len(result["lines"]), 48)
        self.assertEqual(result["total_points"], 48)  # 绝不是 96 分
        self.assertEqual(result["eligible_both"], 48)
        self.assertEqual(result["excluded"], [])
        for line in result["lines"]:
            self.assertEqual(line["points"], 1)
            # 双有效：按约两队都有领分资格。
            self.assertEqual(line["eligible_teams"], ["jia", "yi"])
            self.assertEqual(set(line["eligible_sheets"]), {"jia", "yi"})
            # 默认领分方为持原测手簿的甲队，且队名/幅号逐宗对上登记。
            self.assertEqual(line["claimant_team"], "jia")
            self.assertEqual(line["claimant_team_name"], "甲队")
            self.assertEqual(line["claimant_sheet_no"], "SK-FU-A")
            source = next(r for r in pw.CANONICAL_RECORDS if r.reg_id == line["claimant_reg_ref"])
            self.assertEqual((source.team, source.sheet_no, source.parcel_no),
                             (line["claimant_team"], line["claimant_sheet_no"], line["parcel_no"]))
        self.assertEqual(len({line["digest"] for line in result["lines"]}), 48)
        self.assertEqual(len(result["snapshot_digest"]), 64)

    def test_one_sheet_withdrawn_survivor_claims(self):
        jia_withdrawn = pw.build_registrations(withdrawn_sheets=[JIA_SHEET])
        result = pw.evaluate(jia_withdrawn)
        self.assertEqual(result["total_points"], 48)
        self.assertEqual(result["eligible_both"], 0)
        for line in result["lines"]:
            self.assertEqual(line["eligible_teams"], ["yi"])
            self.assertEqual(line["claimant_team"], "yi")
            self.assertEqual(line["claimant_team_name"], "乙队")
            self.assertEqual(line["claimant_sheet_no"], "SK-FU-B")

        yi_withdrawn = pw.build_registrations(withdrawn_sheets=["SK-FU-B"])
        result = pw.evaluate(yi_withdrawn)
        for line in result["lines"]:
            self.assertEqual(line["eligible_teams"], ["jia"])
            self.assertEqual(line["claimant_team"], "jia")
            self.assertEqual(line["claimant_sheet_no"], "SK-FU-A")

    def test_both_sheets_withdrawn_parcels_have_no_point(self):
        records = pw.build_registrations(withdrawn_sheets=[JIA_SHEET, YI_SHEET])
        result = pw.evaluate(records)
        self.assertEqual(result["lines"], [])
        self.assertEqual(result["total_points"], 0)
        self.assertEqual(len(result["excluded"]), 48)
        self.assertTrue(all(e["reason"] == "no_valid_registration" for e in result["excluded"]))

    def test_explicit_claimant_must_match_eligible_team_and_sheet(self):
        body_claimants = {
            "SK-001": {"team": "yi", "sheet_no": "SK-FU-B"},
            "SK-002": "yi",  # 字符串简写
        }
        result = pw.evaluate(pw.build_registrations(), claimants=body_claimants)
        by_parcel = {line["parcel_no"]: line for line in result["lines"]}
        self.assertEqual(by_parcel["SK-001"]["selection"], "explicit")
        self.assertEqual(by_parcel["SK-001"]["claimant_team"], "yi")
        self.assertEqual(by_parcel["SK-002"]["claimant_sheet_no"], "SK-FU-B")
        # 未指定的宗仍走默认。
        self.assertEqual(by_parcel["SK-003"]["claimant_team"], "jia")

        with self.assertRaises(BusinessError) as ctx:
            pw.evaluate(pw.build_registrations(withdrawn_sheets=[YI_SHEET]),
                        claimants={"SK-001": {"team": "yi"}})
        self.assertEqual(ctx.exception.code, "claim_not_eligible")

        with self.assertRaises(BusinessError) as ctx:
            pw.evaluate(pw.build_registrations(),
                        claimants={"SK-001": {"team": "yi", "sheet_no": "SK-FU-A"}})
        self.assertEqual(ctx.exception.code, "claim_sheet_mismatch")

    def test_twenty_consecutive_trials_meet_12ms_slo(self):
        # 与题面完全一致的度量方式：20 次连做，从点算到全部归属。
        records = pw.build_registrations()
        elapsed_ms = []
        last = None
        for _ in range(TRIAL_RUNS):
            started = time.perf_counter()
            last = pw.evaluate(records)
            elapsed_ms.append((time.perf_counter() - started) * 1000.0)
        fast = sum(elapsed <= TRIAL_LIMIT_MS for elapsed in elapsed_ms)
        self.assertGreaterEqual(
            fast, TRIAL_FAST_REQUIRED,
            f"only {fast}/20 runs under {TRIAL_LIMIT_MS}ms: {[round(t, 3) for t in elapsed_ms]}",
        )
        self.assertEqual(len(last["lines"]), 48)
        self.assertEqual(last["total_points"], 48)

    def test_run_trial_report_contract(self):
        report = pw.run_trial()
        self.assertEqual(report["runs"], 20)
        self.assertEqual(report["registrations"], 96)
        self.assertEqual(report["parcels"], 48)
        self.assertEqual(report["fast_runs"], 20)
        self.assertTrue(report["passed"])
        self.assertLessEqual(report["max_ms"], TRIAL_LIMIT_MS)
        self.assertEqual(report["contract"]["fast_required"], 19)

    def test_public_aliases_and_fixture_descriptor(self):
        import domain.piece as piece_alias
        import domain.piece_order as piece_order_alias

        self.assertIs(piece_alias.run_trial, pw.run_trial)
        self.assertIs(piece_alias.settle, pw.settle)
        self.assertIs(piece_order_alias.settle, pw.settle)
        self.assertIs(pw.trial, pw.run_trial)
        self.assertIs(pw.benchmark, pw.run_trial)
        self.assertIs(pw.attribute, pw.evaluate)
        fixture = json.loads((ROOT / "fixtures" / "piecework.json").read_text(encoding="utf-8"))
        self.assertEqual((fixture["parcel_count"], fixture["registration_count"]), (48, 96))
        self.assertEqual(fixture["trial_contract"]["fast_runs_required"], 19)
        # 夹具内嵌的 96 笔 JSON 登记可直接走字典输入的归属热路径。
        fixture_result = pw.evaluate(fixture["registrations"], fixture["roster"])
        self.assertEqual((len(fixture["registrations"]), len(fixture_result["lines"])), (96, 48))
        self.assertTrue(all(line["claimant_team"] == "jia" for line in fixture_result["lines"]))
        self.assertEqual(fixture_result["snapshot_digest"], pw.evaluate(pw.CANONICAL_RECORDS)["snapshot_digest"])


class PieceworkStoreTests(unittest.TestCase):
    """SQLite 持久化、命令分发、幂等、并发与冻结历史。"""

    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory(prefix="pw-test-")
        self.path = str(Path(self.tmpdir.name) / "piece.sqlite3")
        with storage.transaction(self.path) as conn:
            self.seed_result = pw.seed_task(conn)

    def tearDown(self):
        self.tmpdir.cleanup()

    def invoke(self, command, body, role="operator", request_key=None):
        return dispatch.invoke(command, body, role, self.path, request_key)

    def counts(self):
        with storage.transaction(self.path, write=False) as conn:
            row = conn.execute(
                """SELECT (SELECT COUNT(*) FROM pw_orders),
                          (SELECT COUNT(*) FROM pw_order_lines),
                          (SELECT COUNT(*) FROM pw_work_ledger),
                          (SELECT COUNT(*) FROM pw_order_exclusions)"""
            ).fetchone()
            return tuple(row)

    def test_seed_installs_two_sheets_and_96_registrations(self):
        self.assertEqual(self.seed_result["inserted_registrations"], 96)
        with storage.transaction(self.path, write=False) as conn:
            records = pw.load_records(conn)
            self.assertEqual(len(records), 96)
            sheets = pw.list_sheets(conn, {}, "viewer")["sheets"]
            self.assertEqual({s["sheet_no"] for s in sheets}, {"SK-FU-A", "SK-FU-B"})
            self.assertTrue(all(s["registrations"] == 48 for s in sheets))

    def test_sign_through_dispatch_persists_order_lines_and_ledger(self):
        order = self.invoke("piece-order", {"order_no": "pw-order-001"})
        self.assertEqual(order["order_no"], "pw-order-001")
        self.assertEqual(order["ref"], "pw-order-001")
        self.assertEqual(order["status"], "signed")
        self.assertEqual((len(order["lines"]), order["total_points"]), (48, 48))
        self.assertEqual(order["snapshot_version"], 0)
        counts = self.counts()
        self.assertEqual(tuple(counts), (1, 48, 48, 0))
        # 台账每宗一行一个整工分，领分队/幅号与冻结线一致。
        with storage.transaction(self.path, write=False) as conn:
            ledger = conn.execute(
                "SELECT parcel_no, team, sheet_no, points FROM pw_work_ledger ORDER BY parcel_no"
            ).fetchall()
        self.assertEqual(len(ledger), 48)
        self.assertEqual({row["team"] for row in ledger}, {"jia"})
        self.assertTrue(all(row["points"] == 1 and row["sheet_no"] == "SK-FU-A" for row in ledger))

    def test_retry_with_original_order_no_returns_original_without_duplicate_work(self):
        body = {"order_no": "pw-order-retry", "signer": "clerk-zhou"}
        first = self.invoke("piece-order", body)
        # 模拟断线：新进程/新事务拿原单号原样重试（不带任何传输层键）。
        second = self.invoke("piece-order", dict(body))
        self.assertEqual(first, second)
        self.assertEqual(self.counts(), (1, 48, 48, 0))
        # inspect 与 history 同一原单。
        inspected = self.invoke("inspect-piece-order", {"ref": "pw-order-retry"}, "viewer")
        self.assertEqual(inspected["signed_at"], first["signed_at"])
        history = self.invoke("history-piece-order", {"order_no": "pw-order-retry"}, "operator")
        self.assertEqual(history["revisions"][0]["line_count"], 48)
        listed = self.invoke("list-piece-order", {"limit": 10}, "viewer")
        self.assertEqual([e["order_no"] for e in listed["entries"]], ["pw-order-retry"])

    def test_same_order_no_with_different_body_is_conflict(self):
        self.invoke("piece-order", {"order_no": "pw-conflict"})
        with self.assertRaises(BusinessError) as ctx:
            self.invoke("piece-order", {"order_no": "pw-conflict", "prefer": ["yi"]})
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.code, "order_conflict")
        self.assertEqual(self.counts()[0], 1)

    def test_viewer_cannot_sign_and_only_admin_can_withdraw_sheet(self):
        with self.assertRaises(BusinessError) as ctx:
            self.invoke("piece-order", {"order_no": "x"}, "viewer")
        self.assertEqual(ctx.exception.code, "forbidden")
        with self.assertRaises(BusinessError) as ctx:
            self.invoke("withdraw-piece-sheet",
                        {"ref": JIA_SHEET, "expected_revision": 1, "reason": "撤幅"}, "operator")
        self.assertEqual(ctx.exception.code, "forbidden")

    def test_frozen_order_keeps_signing_team_and_sheet_after_later_withdrawal(self):
        order = self.invoke("piece-order", {"order_no": "pw-frozen"})
        self.assertEqual({(line["claimant_team"], line["claimant_sheet_no"]) for line in order["lines"]},
                         {("jia", "SK-FU-A")})
        withdrawn = self.invoke(
            "withdraw-piece-sheet",
            {"ref": JIA_SHEET, "expected_revision": 1, "reason": "随甲图幅撤回"},
            "admin",
        )
        self.assertEqual((withdrawn["revision"], withdrawn["snapshot_version"]), (2, 1))
        # 重复撤幅幂等；陈旧版本被拒。
        again = self.invoke("withdraw-piece-sheet",
                            {"ref": JIA_SHEET, "expected_revision": 2, "reason": "again"}, "admin")
        self.assertTrue(again["status"] == "withdrawn" and again.get("already"))
        with self.assertRaises(BusinessError) as ctx:
            self.invoke("withdraw-piece-sheet",
                        {"ref": JIA_SHEET, "expected_revision": 1, "reason": "stale"}, "admin")
        self.assertEqual(ctx.exception.code, "stale_revision")
        # 日后在名册查原单：仍是签时的甲队 / SK-FU-A / 版本 0。
        later = self.invoke("inspect-piece-order", {"ref": "pw-frozen"}, "viewer")
        self.assertEqual(later["snapshot_version"], 0)
        self.assertEqual(
            {(line["claimant_team"], line["claimant_team_name"], line["claimant_sheet_no"]) for line in later["lines"]},
            {("jia", "甲队", "SK-FU-A")},
        )
        self.assertEqual(later["snapshot_digest"], order["snapshot_digest"])
        # 实时名册试算则已切换为余队乙。
        live = self.invoke("piecework-roster", {}, "viewer")
        self.assertEqual(live["snapshot_version"], 1)
        self.assertEqual({(line["claimant_team"], line["claimant_sheet_no"]) for line in live["lines"]},
                         {("yi", "SK-FU-B")})

    def test_explicit_full_order_lines_round_trip(self):
        lines = [{"parcel_no": p, "team": "yi", "sheet_no": "SK-FU-B"}
                 for p in pw.CANONICAL_ROSTER]
        order = self.invoke("piece-order", {"order_no": "pw-explicit-yi", "lines": lines})
        self.assertTrue(all(line["selection"] == "explicit" for line in order["lines"]))
        self.assertEqual({line["claimant_team"] for line in order["lines"]}, {"yi"})

    def test_concurrent_retries_of_same_order_no_record_work_once(self):
        body = {"order_no": "pw-race-idem"}
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(self.invoke, "piece-order", dict(body), "operator")
                        for _ in range(8)]
            results = [f.result(timeout=30) for f in futures]
        self.assertTrue(all(r["order_no"] == "pw-race-idem" for r in results))
        self.assertTrue(all(r["signed_at"] == results[0]["signed_at"] for r in results))
        self.assertEqual(self.counts(), (1, 48, 48, 0))

    def test_concurrent_distinct_orders_all_succeed(self):
        with ThreadPoolExecutor(max_workers=12) as pool:
            futures = [
                pool.submit(self.invoke, "piece-order",
                            {"order_no": f"pw-concurrent-{i:02d}"}, "operator")
                for i in range(12)
            ]
            orders = [f.result(timeout=30) for f in futures]
        self.assertTrue(all(len(o["lines"]) == 48 for o in orders))
        self.assertEqual(self.counts()[0], 12)
        self.assertEqual(self.counts()[1], 12 * 48)
        self.assertEqual(self.counts()[2], 12 * 48)

    def test_sign_and_withdraw_race_whole_order_uses_one_snapshot_world(self):
        # 多轮真实线程竞争：每轮一个全新库，签单与撤幅用屏障同时起跑。
        for round_index in range(10):
            directory = tempfile.mkdtemp(prefix=f"pw-race-{round_index}-")
            path = str(Path(directory) / "race.sqlite3")
            try:
                with storage.transaction(path) as conn:
                    pw.seed_task(conn)
                barrier = threading.Barrier(2)
                box: dict[str, object] = {}
                errors: list[BaseException] = []

                def signer():
                    try:
                        barrier.wait()
                        box["sign"] = dispatch.invoke(
                            "piece-order", {"order_no": f"race-order-{round_index}"},
                            "operator", path,
                        )
                    except BaseException as error:  # noqa: BLE001 - 在线程外重抛
                        errors.append(error)

                def withdrawer():
                    try:
                        barrier.wait()
                        # 极小调度抖动，让两种先后都有机会出现；锁仍保证整单快照一致。
                        if round_index % 3 == 0:
                            time.sleep(0.0002)
                        box["withdraw"] = dispatch.invoke(
                            "withdraw-piece-sheet",
                            {"ref": JIA_SHEET, "expected_revision": 1, "reason": "race 撤幅"},
                            "admin", path,
                        )
                    except BaseException as error:  # noqa: BLE001
                        errors.append(error)

                threads = [threading.Thread(target=signer), threading.Thread(target=withdrawer)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(timeout=30)
                    self.assertFalse(thread.is_alive(), "race thread hung")
                if errors:
                    raise errors[0]

                order = box["sign"]
                self.assertIsNotNone(order)
                # 整单只能对应两个连贯世界之一：签时版本 0（甲幅仍在 → 甲队）
                # 或版本 1（甲幅已撤 → 余队乙）；绝不允许逐宗混用。
                expected_version = order["snapshot_version"]
                withdrawn_sheets = [JIA_SHEET] if expected_version == 1 else []
                expected = pw.evaluate(pw.build_registrations(withdrawn_sheets=withdrawn_sheets))
                self.assertEqual(len(order["lines"]), 48)
                self.assertEqual(
                    [(line["parcel_no"], line["claimant_team"], line["claimant_sheet_no"]) for line in order["lines"]],
                    [(line["parcel_no"], line["claimant_team"], line["claimant_sheet_no"]) for line in expected["lines"]],
                )
                for line in order["lines"]:
                    self.assertIn(line["claimant_team"], line["eligible_teams"])
                    self.assertEqual(line["claimant_sheet_no"],
                                     line["eligible_sheets"][line["claimant_team"]])
                # 原单在竞争结束后仍可查且内容不变。
                again = dispatch.invoke(
                    "inspect-piece-order", {"ref": f"race-order-{round_index}"},
                    "viewer", path,
                )
                self.assertEqual(again["snapshot_digest"], order["snapshot_digest"])
            finally:
                shutil.rmtree(directory, ignore_errors=True)


class PieceworkCliTests(unittest.TestCase):
    def test_module_cli_trial_passes_slo(self):
        proc = subprocess.run(
            [sys.executable, "-m", "domain.piecework", "--quiet"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("passed=True", proc.stdout)

    def test_benchmark_script_emits_pass(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "bench_piecework.py"), "--runs", "20"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("RESULT: PASS", proc.stdout)
        self.assertIn("20/20", proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
