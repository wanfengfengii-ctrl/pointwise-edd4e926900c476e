import json
from pathlib import Path
import unittest

from tests.http_client import LibraryHTTPTests


_SAMPLE_PATH = Path(__file__).resolve().parent.parent / 'examples' / 'workday.json'


def _visible(view):
    return {
        'text': view['text'],
        'annotations': [{'ranges': item['ranges'], 'status': item['status']} for item in view['annotations']],
    }


def _report(case_id, input_, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    report = {
        'case_id': case_id,
        'input': input_,
        'expected': expected,
        'actual': actual,
        'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': code_paths,
        'oracle': oracle,
    }
    print('POINTWISE_SCENARIO ' + json.dumps(report, ensure_ascii=False, separators=(',', ':')))


class WorkdayTests(LibraryHTTPTests):
    def test_workday(self):
        sample = json.loads(_SAMPLE_PATH.read_text(encoding='utf-8'))
        opened = self.post('/editions', sample['intake'])
        edition = opened['edition_id']
        initial = opened['revision']['revision_id']
        round_id = opened['round']['round_id']
        first_reviewer, second_reviewer = sample['intake']['participants']
        self.assertEqual(self.get(f'/editions/{edition}/revisions/{initial}')['text'], sample['intake']['text'])
        early = self.annotate(edition, initial, *sample['original_selection'], author=first_reviewer)
        revision = initial
        for edit, expected_text in zip(sample['edits'], ('BCA', 'ABCA'), strict=True):
            advanced = self.post(f'/editions/{edition}/edits', {'base_revision_id': revision, **edit})
            self.assertEqual(advanced['text'], expected_text)
            revision = advanced['revision_id']
        late = self.annotate(edition, initial, *sample['original_selection'], author=second_reviewer)
        view = self.view(round_id, revision)
        self.assertEqual(_visible(view), sample['proof_expected'])
        self.assertEqual([item['annotation_id'] for item in view['annotations']], [early, late])
        self.assertEqual([item['source_revision_id'] for item in view['annotations']], [initial, initial])
        first_decision = self.decision(round_id, revision, first_reviewer, '核对落点')
        self.assertEqual(self.sign(round_id, revision, pending=True)['missing'], [second_reviewer])
        second_decision = self.decision(round_id, revision, second_reviewer, '核对正文')
        proof = self.sign(round_id, revision)
        old_id = proof['proof_id']
        expected_signed = {'view': sample['proof_expected'], 'decisions': [first_decision, second_decision]}
        actual_signed = {'view': _visible(proof['snapshot']), 'decisions': proof['snapshot']['decisions']}
        self.assertEqual(proof['snapshot']['revision_id'], revision)
        self.assertEqual(actual_signed, expected_signed)
        claimed_old = self.claim(old_id)
        self.assertEqual(claimed_old['proof'], proof)
        _report(
            'v4.split_and_late',
            {'text': sample['intake']['text'], 'edits': sample['edits'], 'selection': sample['original_selection']},
            sample['proof_expected'], _visible(view), expected_signed, actual_signed,
            ['editing/commands.py', 'editing/operations.py', 'editing/lineage.py', 'review/annotations.py',
             'review/projection.py', 'issue/snapshots.py', 'issue/proofs.py'],
            '手算 ABCA 中原 A 在末尾，原 B 在第二位；早交、迟交取同两段，签件还须有两席该版结论。',
        )

        correction = sample['correction']
        reproof = self.post(f'/proofs/{old_id}/reproofs', {'reason': correction['reason']})
        self.assertEqual(reproof['start_revision_id'], revision)
        self.assertEqual(reproof['participants'], sample['intake']['participants'])
        new_round = reproof['round_id']
        corrected = self.post(f'/editions/{edition}/edits', {'base_revision_id': revision, **correction['edit']})
        new_revision = corrected['revision_id']
        self.annotate(edition, revision, *correction['selection_on_old_proof'], author=first_reviewer)
        self.assertEqual(_visible(self.view(new_round, new_revision)), correction['proof_expected'])
        self.decision(new_round, new_revision, first_reviewer, '复核删除')
        self.decision(new_round, new_revision, second_reviewer, '核准更正')
        new = self.sign(new_round, new_revision)
        new_id = new['proof_id']
        self.assertEqual(_visible(new['snapshot']), correction['proof_expected'])
        self.assertEqual(new['snapshot']['replaces_proof_id'], old_id)
        expected_link = {'old_proof_id': old_id, 'new_proof_id': new_id, 'round_id': new_round}
        actual_link = self.get(f'/proofs/{new_id}/replacement')
        self.assertEqual(actual_link, expected_link)
        claimed_new = self.claim(new_id)
        self.assertEqual(claimed_new['proof'], new)
        self.library.restart()
        reread_old = self.claim(old_id)
        reread_new = self.claim(new_id)
        self.assertEqual(reread_old, claimed_old)
        self.assertEqual(reread_new, claimed_new)
        self.assertEqual(self.get(f'/proofs/{new_id}/replacement'), expected_link)
        _report(
            'v7.committed_link',
            {'old_proof_id': old_id, 'edit': correction['edit'], 'reason': correction['reason'],
             'selection': correction['selection_on_old_proof']},
            {'link': expected_link, 'new_view': correction['proof_expected']},
            {'link': actual_link, 'new_view': _visible(new['snapshot'])},
            {'old_view': sample['proof_expected'], 'new_view': correction['proof_expected'], 'same_receipts': True},
            {'old_view': _visible(reread_old['proof']['snapshot']), 'new_view': _visible(reread_new['proof']['snapshot']),
             'same_receipts': reread_old['receipt'] == claimed_old['receipt'] and reread_new['receipt'] == claimed_new['receipt']},
            ['correction/reproof.py', 'correction/outcomes.py', 'correction/history.py', 'issue/archive.py',
             'issue/handover.py', 'intake/http_service.py'],
            '手算删除 ABCA 的最后一字后，复校圈选的 BCA 只余 BC；关系必须连接请求所选旧签和实际更正签。',
        )


if __name__ == '__main__':
    unittest.main()
