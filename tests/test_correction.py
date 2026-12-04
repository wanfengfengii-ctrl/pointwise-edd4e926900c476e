from tests.http_client import LibraryHTTPTests


class CorrectionTests(LibraryHTTPTests):
    def test_reproof_readback(self):
        edition, original_round, initial = self.open_manuscript('甲乙')
        self.annotate(edition, initial, 0, 1)
        self.decision(original_round, initial, '甲', '初核')
        self.decision(original_round, initial, '乙', '初版复读')
        first = self.sign(original_round, initial)
        first_id = first['proof_id']
        advanced = self.edit(edition, initial, 'insert', 2, 2, text='旧')
        head = advanced['revision_id']
        self.decision(original_round, head, '甲', '第二版初核')
        self.decision(original_round, head, '乙', '第二版复读')
        second = self.sign(original_round, head)
        self.assertNotEqual(first_id, second['proof_id'])

        reproof = self.post(f'/proofs/{first_id}/reproofs', {'reason': '  刊期有误  '})
        new_round = reproof['round_id']
        self.assertNotEqual(new_round, original_round)
        self.assertEqual(reproof['start_revision_id'], initial)
        self.assertEqual(reproof['participants'], ['甲', '乙'])
        self.assertEqual(reproof['correction'], {
            'round_id': new_round, 'edition_id': edition, 'old_proof_id': first_id,
            'old_revision_id': initial, 'reason': '刊期有误',
        })
        self.assertEqual(self.get(f'/editions/{edition}/rounds/current'), reproof)
        self.assertEqual(self.get(f'/editions/{edition}/revisions/current'), advanced)
        self.assertEqual(self.library.counts('proof_claims'), (0,))
        self.assertEqual(self.sign(new_round, head, pending=True)['missing'], ['甲', '乙'])

        fixed = self.edit(edition, head, 'replace', 2, 3, text='新')
        revision = fixed['revision_id']
        annotation = self.annotate(edition, initial, 1, 2)
        self.assertEqual(self.view(new_round, revision)['annotations'][0]['ranges'], [[1, 2]])
        self.decision(new_round, head, '乙', '核对复校前正文')
        decision_a = self.decision(new_round, revision, '甲', '刊期已核正')
        self.assertEqual(self.sign(new_round, revision, pending=True), {'status': 'pending', 'missing': ['乙']})
        self.assertEqual(self.library.counts('proofs', 'proof_replacements', 'proof_claims'), (2, 0, 0))
        self.error('GET', f'/proofs/{first_id}/replacement', 404, 'replacement_not_found')
        decision_b = self.decision(new_round, revision, '乙', '更正复读完毕')
        corrected = self.sign(new_round, revision)
        corrected_id = corrected['proof_id']
        replacement = {'old_proof_id': first_id, 'new_proof_id': corrected_id, 'round_id': new_round}
        self.assertEqual(self.get(f'/proofs/{corrected_id}'), corrected)
        self.assertEqual(self.get(f'/proofs/{corrected_id}/replacement'), replacement)
        self.assertEqual(self.library.counts('proofs', 'proof_replacements', 'proof_claims'), (3, 1, 0))
        snapshot = corrected['snapshot']
        self.assertEqual(snapshot['replaces_proof_id'], first_id)
        self.assertEqual(snapshot['round_start_revision_id'], initial)
        self.assertEqual(snapshot['correction_reason'], '刊期有误')
        self.assertEqual(snapshot['text'], '甲乙新')
        self.assertEqual(snapshot['revision_id'], revision)
        self.assertEqual(snapshot['decisions'], [decision_a, decision_b])
        self.assertEqual([item['annotation_id'] for item in snapshot['annotations']], [annotation])
        self.assertEqual(snapshot['annotations'][0]['ranges'], [[1, 2]])
        old_claim = self.claim(first_id)
        new_claim = self.claim(corrected_id)
        self.assertEqual(old_claim['proof'], first)
        self.assertEqual(new_claim['proof'], corrected)
        self.library.restart()
        self.assertEqual(self.claim(first_id), old_claim)
        self.assertEqual(self.claim(corrected_id), new_claim)
        self.assertEqual(self.get(f'/proofs/{second["proof_id"]}'), second)
        self.assertEqual(self.get(f'/proofs/{corrected_id}/replacement'), replacement)
        self.assertEqual(self.get(f'/editions/{edition}/revisions/current'), fixed)

    def test_unknown_proof(self):
        edition, round_id, _ = self.open_manuscript('甲乙')
        current = self.get(f'/rounds/{round_id}')
        self.error('POST', '/proofs/999999/reproofs', 404, 'proof_not_found', {'reason': '提供勘误'})
        self.assertEqual(self.library.counts('review_rounds', 'erratum_requests', 'proof_replacements'), (1, 0, 0))
        self.assertEqual(self.get(f'/editions/{edition}/rounds/current'), current)

    def test_blank_reason(self):
        edition, round_id, initial = self.open_manuscript('甲乙')
        self.decision(round_id, initial, '甲')
        self.decision(round_id, initial, '乙')
        first = self.sign(round_id, initial)
        self.error('POST', f'/proofs/{first["proof_id"]}/reproofs', 400, 'invalid_reason', {'reason': ' \n\t '})
        self.assertEqual(self.library.counts('review_rounds', 'erratum_requests', 'proof_replacements'), (1, 0, 0))
        self.assertEqual(self.get(f'/editions/{edition}/rounds/current')['round_id'], round_id)
        self.assertEqual(self.get(f'/proofs/{first["proof_id"]}'), first)
