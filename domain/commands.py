"""CLI and HTTP command table for 界折 · 地籍测绘分幅索引."""
from domain import surveys, sheets, parcels, changes, snapshots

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


from domain import grid_reader
OPERATIONS['snapshot'] = (grid_reader.publish, ADMIN)
OPERATIONS['withdraw-snapshot'] = (grid_reader.retire, ADMIN)
OPERATIONS['rollback-grid-release'] = (grid_reader.rollback, ADMIN)
OPERATIONS['search-grid-cells'] = (grid_reader.search_cells, ('viewer', 'operator', 'admin'))
NO_REPLAY = NO_REPLAY | {'search-grid-cells'}
