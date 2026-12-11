"""Install stable fixtures and replay the actual command handlers."""
import json
from pathlib import Path

from domain import surveys, sheets, parcels, changes, grid_reader, snapshots, piecework

DATA = Path(__file__).resolve().parents[1] / "fixtures" / "desk.json"
MODULES = {
    'surveys': surveys,
    'sheets': sheets,
    'parcels': parcels,
    'changes': changes,
    'snapshots': snapshots,
}


def samples():
    return json.loads(DATA.read_text(encoding="utf-8"))


def seed(conn):
    source = samples()
    for key, module in MODULES.items():
        record = source[key]
        if module.current(conn, record["ref"]) is None:
            if module is snapshots:
                grid_reader.publish(conn, record, "admin")
            else:
                module.apply(conn, record, "operator")
    piecework_state = piecework.seed_task(conn)
    return {"examples": len(source), "desk": 'snap-18', "piecework": piecework_state}


def demo(conn):
    source = samples()
    target = source['snapshots']["ref"]
    clean = snapshots.inspect(conn, {"ref": target}, "viewer")
    changed = {**source['changes'], **{'approved': False}, "ref": "correction-example"}
    dirty = changes.apply(conn, changed, "operator")
    reference = source['surveys']["ref"]
    stop = surveys.withdraw(conn, {"ref": reference, "expected_revision": 1, "reason": "source change"}, "admin")
    now = snapshots.inspect(conn, {"ref": target}, "viewer")
    trial = piecework.run_trial()
    return {
        "result": clean,
        "dirty": dirty,
        "source_revision": stop,
        "current_view": now,
        "piecework_trial": {
            "runs": trial["runs"],
            "fast_runs": trial["fast_runs"],
            "passed": trial["passed"],
            "max_ms": round(trial["max_ms"], 4),
            "total_points": trial["total_points"],
        },
    }
