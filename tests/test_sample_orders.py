import unittest

from tests.test_sample_transport import SampleTransportTests


def order(ready, station):
    return next(item for item in ready['orders'] if item['station'] == station)


class SampleOrderTests(SampleTransportTests):
    def board(self, group_id, pair):
        old, corrected = pair
        return self.post(
            '/sample-groups',
            {'group_id': group_id, 'old_proof_id': old['proof_id'], 'new_proof_id': corrected['proof_id']},
        )

    def station_delivery(self, node, order_id, delivery_id):
        return node.request('POST', f'/sample-orders/{order_id}/deliveries', {'delivery_id': delivery_id})

    def station_read(self, node, order_id):
        return node.request('GET', f'/sample-orders/{order_id}')

    def onboarded(self, group_id='bridge'):
        pair = self.proof_pair()
        ready = self.board(group_id, pair)
        self.assertEqual(ready['status'], 'ready')
        self.assertEqual(len(ready['orders']), 2)
        return pair, ready

    def test_merge_first_then_only_corrected_signature_delivers(self):
        pair, ready = self.onboarded('bridge')
        a_order, b_order = order(ready, 'a'), order(ready, 'b')
        merged = self.post('/sample-groups/bridge/merges', {'merge_id': 'combine-1'}, status=200)
        self.assertEqual(merged['status'], 'merged')
        self.assertEqual(merged['receipts'], [])
        self.assertEqual(merged['remaining']['order_id'], a_order['order_id'])
        self.library.stop()

        receipt = self.station_delivery(self.a, a_order['order_id'], 'retain-1')
        self.assertEqual(receipt[0], 200)
        self.assertEqual(receipt[1]['receipt'], {
            'order_id': a_order['order_id'], 'station': 'a',
            'proof_id': pair[1]['proof_id'], 'delivery_id': 'retain-1',
        })
        self.assertEqual(self.station_delivery(self.a, a_order['order_id'], 'retain-1'), receipt)
        self.assertEqual(self.station_delivery(self.b, b_order['order_id'], 'retain-2')[0], 409)

        self.library.start()
        self.assertEqual(
            self.get('/sample-groups/bridge/merges/combine-1')['status'], 'merged'
        )

    def test_late_old_signature_delivery_is_pending_then_recognised(self):
        pair, ready = self.onboarded('bridge')
        a_order, b_order = order(ready, 'a'), order(ready, 'b')
        other_a = order(self.board('other', self.proof_pair()), 'a')

        self.b.drop_next_reply('POST', f"/sample-orders/{b_order['order_id']}/deliveries")
        with self.assertRaises(Exception):
            self.station_delivery(self.b, b_order['order_id'], 'retain-1')
        status, stored = self.station_read(self.b, b_order['order_id'])
        self.assertEqual(status, 200)
        self.assertEqual([item['delivery_id'] for item in stored['deliveries']], ['retain-1'])
        self.b.stop()

        pending = self.post('/sample-groups/bridge/merges', {'merge_id': 'combine-1'}, status=202)
        self.assertEqual(pending['status'], 'pending')
        self.assertEqual(
            self.get('/sample-groups/bridge/merges/combine-1')['status'], 'pending'
        )
        self.assertEqual(self.station_delivery(self.a, other_a['order_id'], 'retain-other')[0], 200)

        self.b.start()
        merged = self.post('/sample-groups/bridge/merges', {'merge_id': 'combine-1'}, status=200)
        self.assertEqual(merged['status'], 'merged')
        self.assertEqual(merged['receipts'], [{
            'order_id': b_order['order_id'], 'station': 'b',
            'proof_id': pair[0]['proof_id'], 'delivery_id': 'retain-1',
        }])
        self.assertIsNone(merged['remaining'])
        self.assertEqual(self.station_delivery(self.a, a_order['order_id'], 'retain-a2')[0], 409)
        self.assertEqual(self.station_delivery(self.b, b_order['order_id'], 'retain-1')[0], 200)
        self.assertEqual(
            self.station_delivery(self.b, b_order['order_id'], 'retain-1')[1]['receipt']['delivery_id'],
            'retain-1',
        )

    def test_late_corrected_signature_delivery_is_recognised(self):
        pair, ready = self.onboarded('bridge')
        a_order, b_order = order(ready, 'a'), order(ready, 'b')
        self.a.drop_next_reply('POST', f"/sample-orders/{a_order['order_id']}/deliveries")
        with self.assertRaises(Exception):
            self.station_delivery(self.a, a_order['order_id'], 'retain-a')
        self.a.stop()
        pending = self.post('/sample-groups/bridge/merges', {'merge_id': 'combine-1'}, status=202)
        self.assertEqual(pending['status'], 'pending')
        self.a.start()
        merged = self.post('/sample-groups/bridge/merges', {'merge_id': 'combine-1'}, status=200)
        self.assertEqual(merged['status'], 'merged')
        self.assertEqual(merged['receipts'], [{
            'order_id': a_order['order_id'], 'station': 'a',
            'proof_id': pair[1]['proof_id'], 'delivery_id': 'retain-a',
        }])
        self.assertIsNone(merged['remaining'])
        self.assertEqual(self.station_delivery(self.b, b_order['order_id'], 'retain-b')[0], 409)

    def test_two_deliveries_reject_merge_and_are_read_back(self):
        pair, ready = self.onboarded('bridge')
        a_order, b_order = order(ready, 'a'), order(ready, 'b')
        a_receipt = self.station_delivery(self.a, a_order['order_id'], 'retain-a')
        b_receipt = self.station_delivery(self.b, b_order['order_id'], 'retain-b')
        self.assertEqual((a_receipt[0], b_receipt[0]), (200, 200))
        rejected = self.post('/sample-groups/bridge/merges', {'merge_id': 'combine-1'}, status=409)
        self.assertEqual(rejected['status'], 'rejected')
        self.assertEqual(len(rejected['receipts']), 2)
        self.assertIsNone(rejected['remaining'])
        self.assertEqual(
            {item['station'] for item in rejected['receipts']}, {'a', 'b'}
        )
        self.library.restart()
        reread = self.get('/sample-groups/bridge/merges/combine-1')
        self.assertEqual(reread['merge_id'], rejected['merge_id'])
        self.assertEqual(reread['status'], 'rejected')
        self.assertEqual(reread['receipts'], rejected['receipts'])
        self.assertEqual(self.station_delivery(self.a, a_order['order_id'], 'retain-a'), a_receipt)
        self.assertEqual(self.station_delivery(self.b, b_order['order_id'], 'retain-b'), b_receipt)

    def test_merge_completion_blocks_old_signature_first_delivery(self):
        _, ready = self.onboarded('bridge')
        b_order = order(ready, 'b')
        self.assertEqual(self.post('/sample-groups/bridge/merges', {'merge_id': 'combine-1'}, 200)['status'], 'merged')
        self.assertEqual(self.station_delivery(self.b, b_order['order_id'], 'retain-b')[0], 409)

    def test_signatures_without_direct_replacement_are_refused(self):
        old_pair = self.proof_pair()
        other_pair = self.proof_pair()
        response = self.post(
            '/sample-groups',
            {'group_id': 'mixed', 'old_proof_id': old_pair[0]['proof_id'], 'new_proof_id': other_pair[1]['proof_id']},
            status=409,
        )
        self.assertEqual(response['error']['code'], 'no_correction_link')
        self.assertEqual(self.a.counts('station_sample_orders'), (0,))
        self.assertEqual(self.b.counts('station_sample_orders'), (0,))

        old, corrected = old_pair
        old_claim = self.claim(old['proof_id'])
        new_claim = self.claim(corrected['proof_id'])
        self.assertEqual(old_claim['proof']['snapshot']['text'], '桥')
        self.assertEqual(new_claim['proof']['snapshot']['text'], '渡')
        self.assertEqual(old_claim['proof'], old)
        self.assertEqual(new_claim['proof'], corrected)

    def test_assembly_stays_pending_when_station_is_down(self):
        pair = self.proof_pair()
        request = {
            'group_id': 'bridge', 'old_proof_id': pair[0]['proof_id'], 'new_proof_id': pair[1]['proof_id'],
        }
        self.a.stop()
        pending = self.post('/sample-groups', request, status=202)
        self.assertEqual(pending['status'], 'pending')
        self.assertEqual(self.post('/sample-groups', request, status=202)['status'], 'pending')
        self.error('POST', '/sample-groups', 409, 'group_conflict',
                   {**request, 'group_id': 'bridge', 'old_proof_id': pair[1]['proof_id']})
        self.a.start()
        ready = self.post('/sample-groups', request, status=201)
        self.assertEqual(ready['status'], 'ready')
        self.assertEqual({item['station'] for item in ready['orders']}, {'a', 'b'})


if __name__ == '__main__':
    unittest.main()
