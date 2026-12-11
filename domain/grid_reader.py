"""Publish incrementally versioned parcel postings and apply live withdrawal masks."""
from collections import defaultdict
from dataclasses import dataclass
import re

from domain import changes, parcels, sheets, snapshots, surveys
from domain.contract import require_int, require_text
from runtime.errors import BusinessError

GRID = re.compile(r"G([0-9]{1,4})$", re.IGNORECASE)


@dataclass(frozen=True)
class Posting:
    parcel: str
    parcel_revision: int
    parcel_number: str
    sheet: str
    sheet_revision: int
    first: int
    last: int

    @classmethod
    def load(cls, row):
        return cls(*(row[column] for column in ('parcel', 'parcel_revision', 'parcel_number',
                                                  'sheet', 'sheet_revision', 'first_cell', 'last_cell')))

    def values(self):
        return (self.parcel, self.parcel_revision, self.parcel_number,
                self.sheet, self.sheet_revision, self.first, self.last)


def grid_number(label):
    match = GRID.fullmatch(label)
    return int(match[1]) if match else None


def source_survey(conn, change):
    parcel = parcels.read_live(conn, change['parcels_ref'])
    if parcel is None:
        raise BusinessError('Index source parcel was withdrawn', code='source_not_current')
    sheet = sheets.read_live(conn, parcel['sheets_ref'])
    return sheet['surveys_ref']


def current_postings(conn, survey):
    rows = conn.execute(
        '''SELECT p.ref AS parcel,s.ref AS sheet FROM parcels_current AS p
        JOIN sheets_current AS s ON p.sheets_ref=s.ref WHERE s.surveys_ref=? ORDER BY p.ref''', (survey,),
    )
    for row in rows:
        parcel = parcels.read_live(conn, row['parcel'])
        if parcel is None:
            continue
        sheet = sheets.read_live(conn, row['sheet'])
        first = grid_number(sheet['grid'])
        if first is not None:
            yield Posting(parcel['ref'], parcel['revision'], parcel['parcel_no'], sheet['ref'],
                          sheet['revision'], first, first + (sheet['area'] - 1) // 100)


def assigned_release(conn, survey):
    return conn.execute('''SELECT r.* FROM active_grid_releases AS p
        JOIN grid_releases AS r ON r.survey=p.survey AND r.generation=p.generation WHERE p.survey=?''',
                        (survey,)).fetchone()


def select_release(conn, survey, through):
    if through is None:
        return assigned_release(conn, survey)
    return conn.execute('''SELECT r.* FROM grid_releases AS r JOIN snapshots_current AS s ON s.ref=r.snapshot
        WHERE r.survey=? AND r.generation<=? AND s.withdrawn=0
        ORDER BY r.generation DESC LIMIT 1''', (survey, through)).fetchone()


def install(conn, row):
    change = changes.read_live(conn, row['changes_ref'])
    if change is None or not change['approved']:
        raise BusinessError('An approved boundary change is required for an index release', code='change_not_approved')
    survey = source_survey(conn, change)
    parent = conn.execute('SELECT max(generation) FROM grid_releases WHERE survey=?', (survey,)).fetchone()[0]
    generation = row['generation']
    if parent is not None and generation <= parent:
        raise BusinessError('Generation must be newer than previous publications', code='generation_conflict')
    conn.execute('INSERT INTO grid_releases VALUES(?,?,?,?,?)',
                 (survey, generation, row['ref'], row['revision'], parent))
    previous = {}
    if parent is not None:
        previous = {item['parcel']: Posting.load(item) for item in conn.execute(
            'SELECT * FROM grid_postings WHERE survey=? AND generation=?', (survey, parent),
        )}
    written = copied = 0
    for posting in current_postings(conn, survey):
        if posting == previous.pop(posting.parcel, None):
            conn.execute('''INSERT INTO grid_postings SELECT survey,?,parcel,parcel_revision,parcel_number,
                sheet,sheet_revision,first_cell,last_cell FROM grid_postings WHERE survey=? AND generation=? AND parcel=?''',
                         (generation, survey, parent, posting.parcel))
            copied += 1
        else:
            conn.execute('INSERT INTO grid_postings VALUES(?,?,?,?,?,?,?,?,?)', (survey, generation, *posting.values()))
            written += 1
    assign(conn, survey, generation)
    return {'survey': survey, 'generation': generation, 'unchanged': copied, 'reindexed': written, 'removed': len(previous)}


def assign(conn, survey, generation):
    conn.execute('''INSERT INTO active_grid_releases VALUES(?,?)
        ON CONFLICT(survey) DO UPDATE SET generation=excluded.generation''', (survey, generation))


def publish(conn, body, role):
    result = snapshots.apply(conn, body, role)
    if not result['active']:
        return {**result, 'status': 'draft'}
    return {**result, **install(conn, result), 'status': 'published'}


def retire(conn, body, role):
    result = snapshots.withdraw(conn, body, role)
    active = conn.execute("""SELECT p.survey,p.generation FROM active_grid_releases AS p
        JOIN grid_releases AS r ON r.survey=p.survey AND r.generation=p.generation
        WHERE r.snapshot=?""", (result['ref'],)).fetchall()
    for row in active:
        surviving = select_release(conn, row['survey'], row['generation'] - 1)
        if surviving is None:
            conn.execute('DELETE FROM active_grid_releases WHERE survey=?', (row['survey'],))
        else:
            assign(conn, row['survey'], surviving['generation'])
    return result


def rollback(conn, body, role):
    survey = require_text(body, 'survey', limit=80)
    expected = require_int(body, 'expected_generation', 1, 100000)
    generation = require_int(body, 'to_generation', 1, 100000)
    current = assigned_release(conn, survey)
    if current is None or current['generation'] != expected:
        raise BusinessError('Active release changed', code='stale_generation')
    release = select_release(conn, survey, generation)
    if release is None or release['generation'] != generation or generation >= expected:
        raise BusinessError('Rollback must target an older generation in the same survey', code='invalid_rollback')
    assign(conn, survey, generation)
    return {'status': 'rolled_back', 'generation': generation, 'prior_generation': expected}


def visible(conn, posting):
    if parcels.read_live(conn, posting.parcel) is None:
        return False
    pending = conn.execute('SELECT ref FROM changes_current WHERE parcels_ref=? ORDER BY revision DESC', (posting.parcel,))
    return not any(active['approved'] and '撤测' in active['reason']
                   for row in pending if (active := changes.read_live(conn, row['ref'])) is not None)


def search_cells(conn, body, role):
    survey_key = require_text(body, 'survey', limit=80)
    first = require_int(body, 'first_cell', 0, 9999)
    last = require_int(body, 'last_cell', 0, 9999)
    maximum = require_int(body, 'limit', 1, 50, default=10)
    through = require_int(body, 'generation', 1, 100000) if 'generation' in body else None
    if first > last:
        return {'status': 'needs_correction', 'reason': 'reversed_cell_range', 'matches': []}
    survey = surveys.read_live(conn, survey_key)
    release = select_release(conn, survey_key, through)
    if survey is None or release is None:
        return {'status': 'unavailable', 'reason': 'no_active_release', 'matches': []}
    rows = conn.execute('''SELECT * FROM grid_postings WHERE survey=? AND generation=? AND first_cell<=? AND last_cell>=?
        ORDER BY sheet,parcel_number''', (survey_key, release['generation'], last, first))
    visible_sheets = defaultdict(list)
    sort_keys = {}
    for row in rows:
        posting = Posting.load(row)
        if not visible(conn, posting):
            continue
        overlap = min(last, posting.last) - max(first, posting.first) + 1
        sort_keys[posting.sheet] = (-overlap / (posting.last - posting.first + 1), posting.sheet_revision)
        visible_sheets[posting.sheet].append({'parcel': posting.parcel_number, 'revision': posting.parcel_revision,
                                             'generation': release['generation']})
    ordered = sorted(visible_sheets, key=lambda key: (sort_keys[key][0], key))
    return {'status': 'matched' if ordered else 'empty', 'survey_revision': survey['revision'],
            'generation': release['generation'], 'release_revision': release['snapshot_revision'],
            'matches': [{'sheet': key, 'revision': sort_keys[key][1], 'parcels': visible_sheets[key]}
                        for key in ordered[:maximum]]}
