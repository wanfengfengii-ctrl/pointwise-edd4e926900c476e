from tests.http_client import LibraryHTTPTests


class IssueTests(LibraryHTTPTests):
    def test_review_revision_binding(self):
        edition, round_id, initial = self.open_manuscript('甲乙')
        self.decision(round_id, initial, '甲', '初版已核对')
        edited = self.edit(edition, initial, 'insert', 2, 2, text='新')
        revision = edited['revision_id']
        self.decision(round_id, revision, '乙', '末字已核对')
        self.decision(round_id, revision, '乙', '新增末字已核对')
        pending = self.sign(round_id, revision, pending=True)
        self.assertEqual(pending, {'status': 'pending', 'missing': ['甲']})
        self.assertEqual(self.library.counts('proofs', 'review_decisions'), (0, 2))
        self.decision(round_id, revision, '甲', '新版已核对')
        proof = self.sign(round_id, revision)
        snapshot = proof['snapshot']
        self.assertEqual(snapshot['text'], '甲乙新')
        self.assertEqual(snapshot['revision_id'], revision)
        self.assertEqual(snapshot['annotations'], [])
        self.assertEqual(snapshot['decisions'], [
            {'round_id': round_id, 'revision_id': revision, 'reviewer': '甲', 'decision': '新版已核对'},
            {'round_id': round_id, 'revision_id': revision, 'reviewer': '乙', 'decision': '新增末字已核对'},
        ])
        self.assertEqual(self.get(f'/proofs/{proof["proof_id"]}'), proof)

    def test_invalid_decision_leaves_existing_decision_in_place(self):
        _, round_id, initial = self.open_manuscript('ABC')
        _, _, foreign = self.open_manuscript('XYZ')
        decision = self.decision(round_id, initial, '甲')
        path = f'/rounds/{round_id}/decisions'
        self.error('POST', path, 400, 'foreign_revision', {'reviewer': '甲', 'revision_id': foreign, 'decision': '无效'})
        self.error('POST', path, 404, 'revision_not_found', {'reviewer': '甲', 'revision_id': 999999, 'decision': '无效'})
        self.error('POST', path, 403, 'not_a_participant', {'reviewer': '丙', 'revision_id': initial, 'decision': '无效'})
        self.assertEqual(self.get(f'{path}/{initial}'), {'decisions': [decision]})
        self.assertEqual(self.library.counts('review_decisions'), (1,))

    def test_signed_snapshot(self):
        edition, round_id, initial = self.open_manuscript('ABC')
        first = self.annotate(edition, initial, 0, 2)
        first_decision = self.decision(round_id, initial, '甲', '原版确认')
        self.decision(round_id, initial, '乙', '原版文字无误')
        old = self.sign(round_id, initial)
        self.assertEqual(old['snapshot']['text'], 'ABC')
        self.assertEqual(old['snapshot']['annotations'][0]['ranges'], [[0, 2]])
        self.assertEqual(old['snapshot']['decisions'][0], first_decision)
        moved = self.edit(edition, initial, 'move', 0, 1, target=2)
        copied = self.edit(edition, moved['revision_id'], 'copy', 2, 3, target=0)
        revision = copied['revision_id']
        late = self.annotate(edition, initial, 0, 2, author='乙')
        decision_a = self.decision(round_id, revision, '甲', '分段已核对')
        decision_b = self.decision(round_id, revision, '乙', '同意签出')
        signed = self.sign(round_id, revision)
        snapshot = signed['snapshot']
        self.assertEqual(snapshot['text'], 'ABCA')
        self.assertEqual(snapshot['revision_id'], revision)
        self.assertEqual(snapshot['decisions'], [decision_a, decision_b])
        self.assertEqual(snapshot['import_batch'], '馆刊-01')
        self.assertEqual(snapshot['round_start_revision_id'], initial)
        self.assertEqual([item['annotation_id'] for item in snapshot['annotations']], [first, late])
        self.assertEqual([item['ranges'] for item in snapshot['annotations']], [[[1, 2], [3, 4]]] * 2)
        self.assertEqual([item['status'] for item in snapshot['annotations']], ['完整', '完整'])
        self.assertEqual(self.library.counts('proof_claims'), (0,))
        signed_id = signed['proof_id']
        first_claim = self.claim(signed_id)
        self.assertEqual(first_claim['proof'], signed)
        self.assertTrue(first_claim['receipt']['first_claimed_at'])
        self.assertEqual(first_claim['receipt']['proof_id'], signed_id)
        edited = self.edit(edition, revision, 'delete', 3, 4)
        self.annotate(edition, edited['revision_id'], 0, 1, note='签后补充')
        self.decision(round_id, revision, '甲', '签后改结论')
        current = self.view(round_id, edited['revision_id'])
        self.assertEqual(current['text'], 'ABC')
        self.assertEqual(current['annotations'][0]['ranges'], [[1, 2]])
        self.assertEqual(current['annotations'][0]['status'], '部分已删')
        self.assertEqual(len(current['annotations']), 3)
        self.assertEqual(self.get(f'/proofs/{signed_id}'), signed)
        self.assertEqual(self.claim(signed_id), first_claim)
        self.library.restart()
        self.assertEqual(self.claim(signed_id), first_claim)
        self.assertEqual(self.get(f'/proofs/{old["proof_id"]}'), old)
        self.assertEqual(self.library.counts('proof_claims'), (1,))
        self.error('POST', '/proofs/999999/claim', 404, 'proof_not_found', {})
        self.assertEqual(self.library.counts('proof_claims'), (1,))
