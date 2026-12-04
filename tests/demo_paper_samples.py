"""Paper sample demo: assemble, merge and hand over over real HTTP.

Starts both print stations and the desk on ephemeral loopback ports using
temporary databases, then prints the actual responses for each step.  The
stations are started on demand by this script.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from correction.sample_desk import serve as serve_desk
from issue.sample_station import serve as serve_station
from tests.test_sample_transport import LocalNode


def report(case_id, expected, actual, code_paths, oracle):
    print("POINTWISE_SCENARIO " + json.dumps({
        "case_id": case_id,
        "expected": expected,
        "actual": actual,
        "code_paths": code_paths,
        "oracle": oracle,
    }, ensure_ascii=False, separators=(",", ":")))


def main():
    with TemporaryDirectory() as root:
        root = Path(root)
        a = LocalNode(root / "press-a.sqlite3", lambda database, port: serve_station(database, "a", port=port))
        b = LocalNode(root / "press-b.sqlite3", lambda database, port: serve_station(database, "b", port=port))
        desk = LocalNode(
            root / "desk.sqlite3",
            lambda database, port: serve_desk(database, port=port, station_a=a.url, station_b=b.url),
        )
        with a, b, desk:
            opened = desk.request("POST", "/editions", {
                "batch": "馆刊-01", "text": "桥", "participants": ["甲", "乙"],
            })[1]
            edition, revision, round_id = opened["edition_id"], opened["revision"]["revision_id"], opened["round"]["round_id"]
            for reviewer in ("甲", "乙"):
                desk.request("POST", f"/rounds/{round_id}/decisions", {
                    "reviewer": reviewer, "revision_id": revision, "decision": "已核对",
                })
            old = desk.request("POST", f"/rounds/{round_id}/proofs", {"revision_id": revision})[1]["proof"]
            reproof = desk.request("POST", f"/proofs/{old['proof_id']}/reproofs", {"reason": "更正地名"})[1]
            fixed = desk.request("POST", f"/editions/{edition}/edits", {
                "base_revision_id": revision, "operation": "replace", "start": 0, "end": 1, "text": "渡",
            })[1]["revision_id"]
            for reviewer in ("甲", "乙"):
                desk.request("POST", f"/rounds/{reproof['round_id']}/decisions", {
                    "reviewer": reviewer, "revision_id": fixed, "decision": "已核对",
                })
            corrected = desk.request(
                "POST", f"/rounds/{reproof['round_id']}/proofs", {"revision_id": fixed}
            )[1]["proof"]

            ready = desk.request("POST", "/sample-groups", {
                "group_id": "bridge", "old_proof_id": old["proof_id"], "new_proof_id": corrected["proof_id"],
            })
            print("assemble", json.dumps(ready[1], ensure_ascii=False, sort_keys=True))
            a_order = next(item for item in ready[1]["orders"] if item["station"] == "a")
            b_order = next(item for item in ready[1]["orders"] if item["station"] == "b")

            merged = desk.request("POST", "/sample-groups/bridge/merges", {"merge_id": "combine-1"})
            print("merge", json.dumps(merged[1], ensure_ascii=False, sort_keys=True))
            receipt = a.request("POST", f"/sample-orders/{a_order['order_id']}/deliveries", {"delivery_id": "retain-1"})
            print("deliver-a", json.dumps(receipt[1], ensure_ascii=False, sort_keys=True))
            late = b.request("POST", f"/sample-orders/{b_order['order_id']}/deliveries", {"delivery_id": "retain-2"})
            print("deliver-b", json.dumps(late[1], ensure_ascii=False, sort_keys=True))
            desk.stop()
            replay = a.request("POST", f"/sample-orders/{a_order['order_id']}/deliveries", {"delivery_id": "retain-1"})
            print("redeliver-a-offline", json.dumps(replay[1], ensure_ascii=False, sort_keys=True))
            report(
                "paper.merge_first",
                {"remaining": a_order, "receipts": [], "late_status": 409, "replay": receipt[1]},
                {"remaining": merged[1]["remaining"], "receipts": merged[1]["receipts"],
                 "late_status": late[0], "replay": replay[1]},
                ["correction/sample_groups.py", "issue/sample_orders.py", "intake/http_service.py"],
                "先归并只留甲台更正签的离线首交，乙台旧签首交返回 409；馆台断联后甲台按原办理号复领同一原执。",
            )


if __name__ == "__main__":
    main()
