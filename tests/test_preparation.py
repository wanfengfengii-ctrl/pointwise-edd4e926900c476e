import base64

from tests.http_client import LibraryHTTPTests


class PreparationTests(LibraryHTTPTests):
    def test_import_and_edit(self):
        original = '甲🙂乙'
        imported = self.post('/editions/import', {
            'batch': '地方史志-01', 'content_b64': base64.b64encode(original.encode('utf-8')).decode('ascii'),
        })
        edition = imported['edition_id']
        initial = imported['revision']['revision_id']
        opened = self.post(f'/editions/{edition}/rounds', {'revision_id': initial, 'participants': ['甲', '乙']})
        edited = self.edit(edition, initial, 'insert', 2, 2, text='新')
        self.assertEqual(edited['text'], '甲🙂新乙')
        self.assertEqual(edited['parent_revision_id'], initial)
        self.assertEqual(self.get(f'/editions/{edition}/revisions/{initial}'), imported['revision'])
        self.assertEqual(self.get(f'/editions/{edition}/revisions/{edited["revision_id"]}'), edited)
        self.assertEqual(self.get(f'/editions/{edition}/revisions/current'), edited)
        self.assertEqual(self.get(f'/editions/{edition}/import'), {
            'edition_id': edition, 'batch': '地方史志-01', 'text': original,
        })
        self.assertEqual(opened['edition_id'], edition)
        self.assertEqual(opened['start_revision_id'], initial)
        self.assertEqual(opened['participants'], ['甲', '乙'])
        self.assertEqual(self.get(f'/editions/{edition}/rounds/current'), opened)

    def test_coordinate_bases(self):
        edition, _, initial = self.open_manuscript('ABCDE')
        moved = self.edit(edition, initial, 'move', 1, 3, target=3)
        self.assertEqual(moved['text'], 'ADEBC')
        copied = self.edit(edition, moved['revision_id'], 'copy', 3, 5, target=1)
        self.assertEqual(copied['text'], 'ABCDEBC')
        self.assertEqual(self.get(f'/editions/{edition}/revisions/{moved["revision_id"]}'), moved)

    def test_invalid_open(self):
        tables = ('editions', 'manuscript_imports', 'revisions', 'revision_lineage', 'review_rounds')
        self.error('POST', '/editions/import', 400, 'invalid_utf8', {'batch': '坏稿', 'content_b64': '/w=='})
        self.error('POST', '/editions/import', 400, 'invalid_text', {'batch': '空稿', 'text': ' \n'})
        self.error('POST', '/editions', 400, 'duplicate_participant', {
            'batch': '卷一', 'text': 'ABC', 'participants': ['甲', ' 甲 '],
        })
        self.assertEqual(self.library.counts(*tables), (0, 0, 0, 0, 0))
        imported = self.post('/editions/import', {'batch': '卷二', 'text': 'ABC'})
        edition = imported['edition_id']
        self.error('POST', f'/editions/{edition}/rounds', 400, 'duplicate_participant', {
            'revision_id': imported['revision']['revision_id'], 'participants': ['甲', '甲'],
        })
        self.assertEqual(self.library.counts(*tables), (1, 1, 1, 1, 0))
        self.assertEqual(self.get(f'/editions/{edition}/revisions/current'), imported['revision'])
        self.error('GET', f'/editions/{edition}/rounds/current', 404, 'round_not_open')

    def test_initialize_repeat(self):
        edition, round_id, initial = self.open_manuscript('甲🙂乙')
        edited = self.edit(edition, initial, 'insert', 2, 2, text='新')
        tables = ('editions', 'revisions', 'revision_lineage', 'review_rounds', 'round_participants')
        self.assertEqual(self.library.counts(*tables), (1, 2, 2, 1, 2))
        self.library.restart()
        self.library.restart()
        self.assertEqual(self.get(f'/editions/{edition}/revisions/{initial}')['text'], '甲🙂乙')
        self.assertEqual(self.get(f'/editions/{edition}/revisions/current'), edited)
        self.assertEqual(self.get(f'/rounds/{round_id}')['participants'], ['甲', '乙'])
        self.assertEqual(self.library.counts(*tables), (1, 2, 2, 1, 2))

    def test_stale_edit(self):
        edition, _, initial = self.open_manuscript('ABC')
        _, _, foreign = self.open_manuscript('异稿')
        edited = self.edit(edition, initial, 'replace', 1, 2, text='新')
        self.assertEqual(edited['text'], 'A新C')
        path = f'/editions/{edition}/edits'
        operation = {'operation': 'delete', 'start': 0, 'end': 1}
        for base, status, code in (
            (initial, 409, 'stale_revision'),
            (foreign, 400, 'foreign_revision'),
            (999999, 404, 'revision_not_found'),
        ):
            with self.subTest(code=code):
                self.error('POST', path, status, code, {**operation, 'base_revision_id': base})
        self.error('POST', path, 400, 'invalid_range', {
            **operation, 'base_revision_id': edited['revision_id'], 'end': 4,
        })
        self.error('POST', path, 400, 'invalid_range', {
            **operation, 'base_revision_id': edited['revision_id'], 'start': False,
        })
        self.assertEqual(self.library.counts('revisions', 'revision_lineage'), (3, 3))
        self.assertEqual(self.get(f'/editions/{edition}/revisions/current'), edited)
        self.assertEqual(self.get(f'/editions/{edition}/revisions/{initial}')['text'], 'ABC')
