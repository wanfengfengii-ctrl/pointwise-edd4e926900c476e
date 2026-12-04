from tests.http_client import LibraryHTTPTests


class ReviewTests(LibraryHTTPTests):
    def assert_targets(self, view, identifiers, ranges, status):
        self.assertEqual([item['annotation_id'] for item in view['annotations']], identifiers)
        for item in view['annotations']:
            self.assertEqual(item['ranges'], ranges)
            self.assertEqual(item['status'], status)

    def test_original_selection(self):
        edition, round_id, initial = self.open_manuscript('ABCD')
        annotation = self.annotate(edition, initial, 1, 3)
        edited = self.edit(edition, initial, 'insert', 0, 0, text='新')
        view = self.view(round_id, edited['revision_id'])
        self.assertEqual(view['text'], '新ABCD')
        self.assert_targets(view, [annotation], [[2, 4]], '完整')
        self.assertEqual(view['annotations'][0]['original_range'], [1, 3])
        self.assertEqual(view['annotations'][0]['source_revision_id'], initial)
        self.assert_targets(self.view(round_id, initial), [annotation], [[1, 3]], '完整')

    def test_move_retains_the_selected_character(self):
        edition, round_id, initial = self.open_manuscript('ABC')
        annotation = self.annotate(edition, initial, 0, 1)
        moved = self.edit(edition, initial, 'move', 0, 1, target=2)
        self.assertEqual(moved['text'], 'BCA')
        self.assert_targets(self.view(round_id, moved['revision_id']), [annotation], [[2, 3]], '完整')

    def test_moved_and_copied_selection(self):
        edition, round_id, initial = self.open_manuscript('ABC')
        early = self.annotate(edition, initial, 0, 2)
        moved = self.edit(edition, initial, 'move', 0, 1, target=2)
        copied = self.edit(edition, moved['revision_id'], 'copy', 2, 3, target=0)
        late = self.annotate(edition, initial, 0, 2, author='乙', note='仍按初版')
        view = self.view(round_id, copied['revision_id'])
        self.assertEqual(view['text'], 'ABCA')
        self.assert_targets(view, [early, late], [[1, 2], [3, 4]], '完整')
        for item in view['annotations']:
            self.assertEqual(item['source_revision_id'], initial)
            self.assertEqual(item['original_range'], [0, 2])
        deleted_a = self.edit(edition, copied['revision_id'], 'delete', 3, 4)
        self.assertEqual(deleted_a['text'], 'ABC')
        self.assert_targets(self.view(round_id, deleted_a['revision_id']), [early, late], [[1, 2]], '部分已删')
        deleted_b = self.edit(edition, deleted_a['revision_id'], 'delete', 1, 2)
        self.assertEqual(deleted_b['text'], 'AC')
        self.assert_targets(self.view(round_id, deleted_b['revision_id']), [early, late], [], '全部已删')
        self.assertEqual(self.view(round_id, copied['revision_id']), view)

    def test_same_text_replacement(self):
        edition, round_id, initial = self.open_manuscript('ABC')
        annotation = self.annotate(edition, initial, 0, 1)
        replaced = self.edit(edition, initial, 'replace', 0, 1, text='A')
        self.assertEqual(replaced['text'], 'ABC')
        self.assert_targets(self.view(round_id, replaced['revision_id']), [annotation], [], '全部已删')
        self.assert_targets(self.view(round_id, initial), [annotation], [[0, 1]], '完整')

    def test_equal_snapshots(self):
        edition, round_id, initial = self.open_manuscript('ABC')
        other_edition, other_round, other_initial = self.open_manuscript('ABC')
        original = self.annotate(edition, initial, 0, 2)
        replacement = self.annotate(other_edition, other_initial, 0, 2)
        moved = self.edit(edition, initial, 'move', 0, 1, target=2)
        replaced = self.edit(other_edition, other_initial, 'replace', 0, 3, text='BCA')
        self.assertEqual(moved['text'], 'BCA')
        self.assertEqual(replaced['text'], moved['text'])
        self.assert_targets(self.view(round_id, moved['revision_id']), [original], [[0, 1], [2, 3]], '完整')
        self.assert_targets(self.view(other_round, replaced['revision_id']), [replacement], [], '全部已删')

    def test_foreign_revision(self):
        edition, round_id, initial = self.open_manuscript('ABC')
        _, _, foreign = self.open_manuscript('XYZ')
        self.error('POST', f'/editions/{edition}/annotations', 400, 'foreign_revision', {
            'author': '甲', 'revision_id': foreign, 'start': 0, 'end': 2, 'note': '异稿',
        })
        self.error('GET', f'/rounds/{round_id}/review/{foreign}', 400, 'foreign_revision')
        self.assertEqual(self.view(round_id, initial)['annotations'], [])
        self.assertEqual(self.library.counts('annotations'), (0,))

    def test_invalid_selection_and_membership(self):
        edition, round_id, initial = self.open_manuscript('ABC')
        self.annotate(edition, initial, 0, 1)
        before = self.view(round_id, initial)
        path = f'/editions/{edition}/annotations'
        valid = {'author': '甲', 'revision_id': initial, 'start': 0, 'end': 1, 'note': '核对'}
        for updates, status, code in (
            ({'author': '旁人'}, 403, 'not_a_participant'),
            ({'end': 0}, 400, 'invalid_selection'),
            ({'end': 4}, 400, 'invalid_selection'),
            ({'revision_id': 999999}, 404, 'revision_not_found'),
        ):
            with self.subTest(updates=updates):
                self.error('POST', path, status, code, {**valid, **updates})
        self.assertEqual(self.view(round_id, initial), before)
        self.assertEqual(self.library.counts('annotations'), (1,))

    def test_annotations_follow_the_current_round(self):
        edition, old_round, initial = self.open_manuscript('ABC')
        old = self.annotate(edition, initial, 0, 1)
        new_round = self.post(f'/editions/{edition}/rounds', {
            'revision_id': initial, 'participants': ['丙'],
        })['round_id']
        new = self.annotate(edition, initial, 1, 2, author='丙')
        self.assert_targets(self.view(old_round, initial), [old], [[0, 1]], '完整')
        self.assert_targets(self.view(new_round, initial), [new], [[1, 2]], '完整')
