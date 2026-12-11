"""Business and revision contract for 发布快照."""
from domain import snapshots
from runtime.errors import BusinessError
from tests.support import BusinessCase


class SnapshotsTests(BusinessCase):
    kind = 'snapshots'

    def test_seeded_record_applies_domain_rules(self):
        row = snapshots.inspect(self.conn, {"ref": self.payload["ref"]}, "viewer")
        self.assertEqual(row["status"], "current")
        self.assertEqual(row["revision"], 1)
        for field, expected in {'rank': 1, 'score': 96}.items():
            self.assertEqual(row[field], expected, field)

    def test_dirty_input_domain_branch(self):
        with self.assertRaises(BusinessError) as failure:
            snapshots.apply(self.conn, {**self.payload, **{'generation': 1}, "ref": "dirty"}, "operator")
        self.assertEqual(failure.exception.code, "domain_rejection")
        self.assertIsNone(snapshots.current(self.conn, "dirty"))

    def test_rejects_field_of_wrong_type(self):
        payload = {**self.payload, "ref": "wrong-type", 'change_key': None}
        with self.assertRaises(BusinessError) as failure:
            snapshots.apply(self.conn, payload, "operator")
        self.assertEqual(failure.exception.status, 400)
        self.assertIsNone(snapshots.current(self.conn, "wrong-type"))

    def test_stale_editor_does_not_replace_current_revision(self):
        with self.assertRaises(BusinessError) as failure:
            snapshots.apply(self.conn, self.payload, "operator")
        self.assertEqual(failure.exception.code, "stale_revision")
        self.assertEqual(snapshots.current(self.conn, self.payload["ref"])["revision"], 1)

    def test_revision_chain_retains_source_and_paginates(self):
        ref = self.payload["ref"]
        row = snapshots.apply(self.conn, {**self.payload, "expected_revision": 1, "source": "proof review"}, "operator")
        self.assertEqual((row["revision"], row["prior"], row["source"]), (2, 1, "proof review"))
        history = snapshots.history(self.conn, {"ref": ref, "before_revision": 2, "limit": 1}, "operator")
        self.assertEqual([previous["revision"] for previous in history["revisions"]], [1])
        entries = snapshots.available(self.conn, {"limit": 1}, "viewer")
        self.assertEqual(entries["after"], ref)
        self.assertFalse(snapshots.available(self.conn, {"after": ref}, "viewer")["entries"])

    def test_withdrawal_closes_reference_and_erases_public_fields(self):
        ref = self.payload["ref"]
        result = snapshots.withdraw(self.conn, {"ref": ref, "expected_revision": 1, "reason": "source withdrawn"}, "admin")
        self.assertEqual(result["revision"], 2)
        self.assertEqual(snapshots.inspect(self.conn, {"ref": ref}, "viewer")["status"], "unavailable")
        self.assertEqual(snapshots.available(self.conn, {}, "viewer")["entries"], [])
        with self.assertRaises(BusinessError) as failure:
            snapshots.apply(self.conn, {**self.payload, "expected_revision": 2}, "operator")
        self.assertEqual(failure.exception.code, "withdrawn")

    def test_stale_parent_hides_derived_record(self):
        from domain import changes
        reference = self.payload['changes']
        changes.withdraw(self.conn, {"ref": reference, "expected_revision": 1, "reason": "field correction"}, "admin")
        inspected = snapshots.inspect(self.conn, {"ref": self.payload["ref"]}, "viewer")
        self.assertEqual(inspected, {"ref": self.payload["ref"], "revision": 1, "status": "unavailable"})
        self.assertEqual(snapshots.available(self.conn, {}, "viewer")["entries"], [])

    def test_live_domain_outcome(self):
        from domain import grid_reader

        result = grid_reader.search_cells(self.conn, {'survey': 'survey-qing-1', 'first_cell': 18, 'last_cell': 19, 'generation': 2}, "viewer")
        for field, expected in {'status': 'matched', 'generation': 2}.items():
            self.assertEqual(result[field], expected, field)

    def test_live_dirty_request(self):
        from domain import grid_reader

        result = grid_reader.search_cells(self.conn, {'survey': 'survey-qing-1', 'first_cell': 19, 'last_cell': 18, 'generation': 2}, "viewer")
        for field, expected in {'status': 'needs_correction', 'reason': 'reversed_cell_range'}.items():
            self.assertEqual(result[field], expected, field)

    def test_source_change_for_live_command(self):
        from domain import grid_reader
        from domain.seed import MODULES, samples

        first_name = next(iter(MODULES))
        source = MODULES[first_name]
        reference = samples()[first_name]["ref"]
        source.withdraw(self.conn, {"ref": reference, "expected_revision": 1, "reason": "retracted"}, "admin")
        result = grid_reader.search_cells(self.conn, {'survey': 'survey-qing-1', 'first_cell': 18, 'last_cell': 19, 'generation': 2}, "viewer")
        self.assertNotEqual(result, {'status': 'matched', 'generation': 2})
        self.assertNotEqual(result['status'], 'matched')

    def test_new_generation_copies_unchanged_posting_and_materializes_only_new_parcel(self):
        from domain import grid_reader, parcels
        parcels.apply(self.conn, {'ref':'parcel-88','parcel_no':'Q-88','sheet_key':'grid-18',
                                  'vertices':5,'sheets':'grid-18'}, 'operator')
        published = grid_reader.publish(self.conn, {**self.payload,'ref':'snap-19','generation':3}, 'admin')
        self.assertEqual((published['unchanged'], published['reindexed'], published['removed']), (1, 1, 0))
        normal = {'survey':'survey-qing-1','first_cell':18,'last_cell':20}
        selected = grid_reader.search_cells(self.conn, normal, 'viewer')
        self.assertEqual(selected['generation'], 3)
        self.assertEqual([p['parcel'] for p in selected['matches'][0]['parcels']], ['Q-77','Q-88'])
        old = grid_reader.search_cells(self.conn, {**normal,'generation':2}, 'viewer')
        self.assertEqual([p['parcel'] for p in old['matches'][0]['parcels']], ['Q-77'])

    def test_rollback_updates_active_pointer_but_preserves_independent_withdrawal(self):
        from domain import changes, grid_reader
        grid_reader.publish(self.conn, {**self.payload,'ref':'snap-19','generation':3}, 'admin')
        changes.apply(self.conn, {'ref':'field-withdraw','parcel_key':'parcel-77','parcels':'parcel-77',
                                  'reason':'撤测，审批签署','approved':True}, 'operator')
        result = grid_reader.rollback(self.conn, {'survey':'survey-qing-1','expected_generation':3,
                                                 'to_generation':2}, 'admin')
        self.assertEqual(result['status'], 'rolled_back')
        body = {'survey':'survey-qing-1','first_cell':18,'last_cell':20}
        after = grid_reader.search_cells(self.conn, body, 'viewer')
        self.assertEqual((after['generation'], after['matches']), (2, []))

    def test_retiring_current_release_selects_last_valid_generation(self):
        from domain import grid_reader
        grid_reader.publish(self.conn, {**self.payload,'ref':'snap-19','generation':3}, 'admin')
        retracted = grid_reader.retire(self.conn, {'ref':'snap-19','expected_revision':1,
                                                  'reason':'corrupted release cut'}, 'admin')
        self.assertEqual(retracted['status'], 'withdrawn')
        self.assertEqual(grid_reader.assigned_release(self.conn, 'survey-qing-1')['generation'], 2)
        self.assertEqual(grid_reader.select_release(self.conn, 'survey-qing-1', 3)['generation'], 2)
