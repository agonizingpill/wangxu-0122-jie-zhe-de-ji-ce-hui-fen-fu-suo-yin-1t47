#!/usr/bin/env python3
"""水口计件单 SLO 试算器：拿 96 笔登记连做 20 次“点算 → 全部归属”。

验收契约（题面）：至少 19 次耗时不超过 12 毫秒。

用法::

    python3 bench_piecework.py                # 默认 20 次 / 12ms
    python3 bench_piecework.py --runs 20 --limit-ms 12 --json

退出码 0 表示 SLO 达成，1 表示未达成。
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from domain.piecework import TRIAL_FAST_REQUIRED, TRIAL_LIMIT_MS, TRIAL_RUNS, run_trial


def main(argv=None):
    parser = argparse.ArgumentParser(description="计件单 96 笔登记 20 次试算 SLO")
    parser.add_argument("--runs", type=int, default=TRIAL_RUNS)
    parser.add_argument("--limit-ms", type=float, default=TRIAL_LIMIT_MS)
    parser.add_argument("--json", action="store_true", help="输出完整 JSON 报告")
    args = parser.parse_args(argv)

    report = run_trial(runs=args.runs, limit_ms=args.limit_ms)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(
            f"任务 {report['task_ref']}: {report['registrations']} 笔登记 / "
            f"{report['parcels']} 宗 / {report['total_points']} 个整工分"
        )
        print(
            f"连做 {report['runs']} 次试算，阈值 {report['limit_ms']:.1f}ms："
            f"{report['fast_runs']}/{report['runs']} 次达标（要求至少 {min(TRIAL_FAST_REQUIRED, report['runs'])} 次）"
        )
        print(
            f"min={report['min_ms']:.4f}ms  mean={report['mean_ms']:.4f}ms  "
            f"p95={report['p95_ms']:.4f}ms  max={report['max_ms']:.4f}ms"
        )
        for index, elapsed in enumerate(report["times_ms"], start=1):
            flag = "ok " if elapsed <= report["limit_ms"] else "SLOW"
            print(f"  run {index:02d}: {elapsed:8.4f} ms  {flag}")
        print("RESULT:", "PASS" if report["passed"] else "FAIL")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
