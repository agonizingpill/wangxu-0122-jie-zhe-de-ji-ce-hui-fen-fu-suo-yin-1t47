"""CLI and HTTP command table for 界折 · 地籍测绘分幅索引."""
from domain import surveys, sheets, parcels, changes, snapshots, piecework, grid_reader

ALL = ("viewer", "operator", "admin")
TEAM = ("operator", "admin")
ADMIN = ("admin",)

OPERATIONS = {
    'survey': (surveys.apply, TEAM),
    'inspect-survey': (surveys.inspect, ALL),
    'history-survey': (surveys.history, TEAM),
    'withdraw-survey': (surveys.withdraw, ADMIN),
    'list-survey': (surveys.available, ALL),
    'sheet': (sheets.apply, TEAM),
    'inspect-sheet': (sheets.inspect, ALL),
    'history-sheet': (sheets.history, TEAM),
    'withdraw-sheet': (sheets.withdraw, ADMIN),
    'list-sheet': (sheets.available, ALL),
    'parcel': (parcels.apply, TEAM),
    'inspect-parcel': (parcels.inspect, ALL),
    'history-parcel': (parcels.history, TEAM),
    'withdraw-parcel': (parcels.withdraw, ADMIN),
    'list-parcel': (parcels.available, ALL),
    'change': (changes.apply, TEAM),
    'inspect-change': (changes.inspect, ALL),
    'history-change': (changes.history, TEAM),
    'withdraw-change': (changes.withdraw, ADMIN),
    'list-change': (changes.available, ALL),
    'snapshot': (snapshots.apply, TEAM),
    'inspect-snapshot': (snapshots.inspect, ALL),
    'history-snapshot': (snapshots.history, TEAM),
    'withdraw-snapshot': (snapshots.withdraw, ADMIN),
    'list-snapshot': (snapshots.available, ALL),
    # 水口测绘队月底计件单：48 宗 / 96 笔登记 / 每宗一个整工分。
    'piece-order': (piecework.apply, TEAM),
    'piece': (piecework.apply, TEAM),
    'sign-piece-order': (piecework.apply, TEAM),
    'inspect-piece-order': (piecework.inspect, ALL),
    'inspect-piece': (piecework.inspect, ALL),
    'history-piece-order': (piecework.history, TEAM),
    'history-piece': (piecework.history, TEAM),
    'list-piece-order': (piecework.available, ALL),
    'list-piece': (piecework.available, ALL),
    'piecework-roster': (piecework.roster_view, ALL),
    'roster-piece-order': (piecework.roster_view, ALL),
    'piecework-trial': (piecework.trial_command, ALL),
    'piece-trial': (piecework.trial_command, ALL),
    'piecework-benchmark': (piecework.trial_command, ALL),
    'withdraw-piece-sheet': (piecework.withdraw_sheet, ADMIN),
    'withdraw-piece': (piecework.withdraw_sheet, ADMIN),
    'list-piece-sheet': (piecework.list_sheets, ALL),
}

# Reads and policy-sensitive outcomes observe the newest upstream versions.
NO_REPLAY = frozenset({
    'inspect-survey',
    'history-survey',
    'withdraw-survey',
    'list-survey',
    'sheet',
    'inspect-sheet',
    'history-sheet',
    'withdraw-sheet',
    'list-sheet',
    'parcel',
    'inspect-parcel',
    'history-parcel',
    'withdraw-parcel',
    'list-parcel',
    'change',
    'inspect-change',
    'history-change',
    'withdraw-change',
    'list-change',
    'snapshot',
    'inspect-snapshot',
    'history-snapshot',
    'withdraw-snapshot',
    'list-snapshot',
})


OPERATIONS['snapshot'] = (grid_reader.publish, ADMIN)
OPERATIONS['withdraw-snapshot'] = (grid_reader.retire, ADMIN)
OPERATIONS['rollback-grid-release'] = (grid_reader.rollback, ADMIN)
OPERATIONS['search-grid-cells'] = (grid_reader.search_cells, ('viewer', 'operator', 'admin'))
NO_REPLAY = NO_REPLAY | {'search-grid-cells'}

# 计件单以原单号为业务幂等键，由领域处理器在事务内去重；撤幅与名册读同样
# 必须观察最新已提交状态，因此不走传输层请求键回放。
NO_REPLAY = NO_REPLAY | {
    'piece-order', 'piece', 'sign-piece-order',
    'inspect-piece-order', 'inspect-piece',
    'history-piece-order', 'history-piece',
    'list-piece-order', 'list-piece',
    'piecework-roster', 'roster-piece-order',
    'piecework-trial', 'piece-trial', 'piecework-benchmark',
    'withdraw-piece-sheet', 'withdraw-piece', 'list-piece-sheet',
}
