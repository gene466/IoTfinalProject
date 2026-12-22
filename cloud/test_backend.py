import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from moto import mock_aws
from cloud import backend as b


@mock_aws
class BackendTests(unittest.TestCase):
    def setUp(self):
        b.db.cache_clear()
        self.addCleanup(b.db.cache_clear)
        for table, key in [(b.DEVICES, "device_id"), (b.TASKS, "task_id"),
                           (b.REQUESTS, "bin_id")]:
            b.db().create_table(
                TableName=table, BillingMode="PAY_PER_REQUEST",
                KeySchema=[dict(AttributeName=key, KeyType="HASH")],
                AttributeDefinitions=[dict(AttributeName=key, AttributeType="S")])
        self.now = datetime.now(b.UTC) - timedelta(seconds=3)
        self.send("bins/bin01/status", "bin01", fill_level=85.5)
        self.send("car/car01/status", b.CAR, status="idle")
        self.publish = self.enterContext(patch.object(b, "publish"))

    def send(self, topic, key, offset=0, **fields):
        t = self.now + timedelta(seconds=offset)
        b.ingest(dict(topic="smartwaste/" + topic, device_id=key,
                      timestamp=b.iso(t), **fields), t)

    def api(self, key="POST /collect", token="a", task_id="", bin_id="bin01", room=None):
        response = b.api_handler({
            "requestContext": {"authorizer": {"jwt": {"claims": {"sub": "test"}}}},
            "routeKey": key, "headers": {"idempotency-key": token},
            "body": json.dumps({"bin_id": bin_id, "room": room}),
            "pathParameters": {"task_id": task_id, "bin_id": bin_id}}, None)
        return response["statusCode"], json.loads(response["body"])


    def test_home_dispatch(self):
        self.assertEqual(self.api(room="out")[0], 400)
        code, task = self.api(room="b10")
        self.assertEqual(code, 202)
        self.assertEqual(self.publish.call_args.args[0]["room"], "b10")
        self.assertEqual(self.api(room="b11")[0], 409)
        self.send("tasks/events", b.CAR, 4, status="center_arrived", task_id=task["task_id"],
                  target="bin01", location="out")
        self.assertNotIn("unloading_at", b.read(task["task_id"], b.TASKS))

    def finish_unload(self, task_id, bin_id, arrival=10, result_at=11):
        self.send("tasks/events", b.CAR, arrival, task_id=task_id,
                  target=bin_id, status="center_arrived")
        self.assertEqual(self.publish.call_args.args[0]["command"], "unload")
        self.send("car/car01/unload/status", "car01-dumper", result_at,
                  task_id=task_id, command_id=task_id, target=bin_id,
                  result="completed")
        self.assertEqual(self.publish.call_args.args[0]["command"], "unload_complete")


    def test_distance(self):
        self.send("bins/bin01/status", "bin01", 1, fill_level=80, distance_cm=11.2)
        state = self.api("GET /bins")[1]["bins"][0]
        self.assertEqual((state["distance_cm"], state["status"]), (11.2, "full"))
        with self.assertRaises(ValueError):
            self.send("bins/bin01/status", "bin01", 2, fill_level=100, distance_cm=0)
        self.send("bins/bin01/status", "bin01", 2, fill_level=50)
        self.assertIsNone(self.api("GET /bins")[1]["bins"][0]["distance_cm"])

    def test_lifecycle(self):
        self.send("bins/bin01/status", "bin01", -1, fill_level=1)
        self.assertEqual(self.api("GET /bins")[1]["bins"][0]["fill_level"], 85.5)
        stale_car = b.read(b.CAR)
        code, task = self.api()
        self.assertEqual(code, 202)
        with self.assertRaises(b.db().exceptions.TransactionCanceledException):
            b.save(stale_car, dict(task_id="race"))
        self.assertFalse(b.read("race", b.TASKS))
        self.assertEqual(self.api()[1], task)
        self.assertEqual(self.api(token="b")[1]["task_id"], task["task_id"])
        self.publish.assert_called_once()
        self.send("car/car01/status", b.CAR, 4, status="idle", task_id=None)
        tid = task["task_id"]
        self.assertEqual(self.api("GET /vehicle")[1]["task_id"], tid)
        self.send("tasks/events", b.CAR, 5, task_id=tid, status="accepted")
        self.send("tasks/events", b.CAR, 6, task_id=tid, status="in_progress")
        self.send("tasks/events", b.CAR, 7, task_id=tid, status="completed")
        self.assertEqual(b.read(tid, b.TASKS)["status"], "in_progress")
        self.send("tasks/events", b.CAR, 8, task_id=tid, target="bin01", status="docked")
        self.assertEqual(b.read(tid, b.TASKS)["dump_state"], "pending")
        self.assertEqual(self.publish.call_args.args[1], "bin01")
        self.send("bins/bin01/status", "bin01", 9, task_id=tid, command_id=tid,
                  dump_result="completed")
        self.assertEqual(b.read(tid, b.TASKS)["dump_state"], "completed")
        self.assertEqual(self.publish.call_args.args[0]["command"], "center")
        self.send("tasks/events", b.CAR, 10, task_id=tid, status="completed")
        self.assertEqual(b.read(tid, b.TASKS)["status"], "in_progress")
        self.finish_unload(tid, "bin01", arrival=11, result_at=12)
        self.send("tasks/events", b.CAR, 13, task_id=tid, status="accepted")
        self.assertIsNone(self.api("GET /vehicle")[1]["task_id"])
        self.assertEqual(self.api("GET /tasks/{task_id}", task_id=tid)[1]["status"], "completed")

    def test_dump_failure_and_timeout(self):
        _, task = self.api()
        tid = task["task_id"]
        self.send("tasks/events", b.CAR, 5, task_id=tid, status="accepted")
        self.send("tasks/events", b.CAR, 6, task_id=tid, target="bin02", status="docked")
        self.assertNotIn("dump_state", b.read(tid, b.TASKS))
        self.send("tasks/events", b.CAR, 7, task_id=tid, target="bin01", status="docked")
        self.send("bins/bin02/status", "bin02", 8, task_id=tid, command_id=tid,
                  dump_result="completed")
        self.assertEqual(b.read(tid, b.TASKS)["dump_state"], "pending")
        self.send("bins/bin01/status", "bin01", 9, task_id=tid, command_id=tid,
                  dump_result="failed", reason="close_timeout")
        self.assertEqual(b.read(tid, b.TASKS)["reason"], "close_timeout")
        self.assertEqual(b.read(tid, b.TASKS)["status"], "failed")

    def test_cloud_dump_timeout(self):
        _, task = self.api(token="timeout")
        tid = task["task_id"]
        self.send("tasks/events", b.CAR, 5, task_id=tid, status="accepted")
        self.send("tasks/events", b.CAR, 6, task_id=tid, target="bin01", status="docked")
        deadline = b.parse(b.read(tid, b.TASKS)["dump_expires_at"])
        self.assertEqual(deadline, self.now + timedelta(seconds=96))
        b.expire(deadline + timedelta(seconds=1))
        self.assertEqual(b.read(tid, b.TASKS)["reason"], "dump_timeout")
        self.assertEqual(self.publish.call_args.args[0]["command"], "abort")

    def test_simulator_only_sends_two_arrivals(self):
        _, task = self.api(token="two-arrivals")
        tid = task["task_id"]
        self.send("tasks/events", b.CAR, 4, task_id=tid, target="bin01",
                  status="center_arrived")
        self.assertNotIn("unload_state", b.read(tid, b.TASKS))
        self.send("tasks/events", b.CAR, 5, task_id=tid, target="bin01", status="docked")
        self.assertEqual(self.publish.call_args.args[0]["command"], "empty")
        self.send("bins/bin01/status", "bin01", 6, task_id=tid,
                  command_id=tid, dump_result="completed")
        self.send("tasks/events", b.CAR, 7, task_id=tid, target="bin02",
                  status="center_arrived")
        self.assertNotIn("unload_state", b.read(tid, b.TASKS))
        self.send("tasks/events", b.CAR, 8, task_id=tid, target="bin01",
                  status="center_arrived")
        expires = b.read(tid, b.TASKS)["unload_expires_at"]
        self.assertEqual(self.publish.call_args.args[0]["command"], "unload")
        self.send("tasks/events", b.CAR, 9, task_id=tid, target="bin01",
                  status="center_arrived")
        self.assertEqual(b.read(tid, b.TASKS)["unload_expires_at"], expires)
        self.send("car/car01/unload/status", "car01-dumper", 10,
                  task_id=tid, command_id=tid, target="bin02", result="completed")
        self.assertEqual(b.read(tid, b.TASKS)["status"], "in_progress")
        self.send("car/car01/unload/status", "car01-dumper", 11,
                  task_id=tid, command_id=tid, target="bin01", result="completed")
        self.assertEqual(b.read(tid, b.TASKS)["status"], "completed")

    def test_unload_timeout_reports_failure(self):
        _, task = self.api(token="unload-timeout")
        tid = task["task_id"]
        self.send("tasks/events", b.CAR, 5, task_id=tid, target="bin01", status="docked")
        self.send("bins/bin01/status", "bin01", 6, task_id=tid,
                  command_id=tid, dump_result="completed")
        self.send("tasks/events", b.CAR, 7, task_id=tid, target="bin01",
                  status="center_arrived")
        deadline = b.parse(b.read(tid, b.TASKS)["unload_expires_at"])
        b.expire(deadline + timedelta(seconds=1))
        self.assertEqual(b.read(tid, b.TASKS)["reason"], "unload_timeout")
        self.assertEqual(self.publish.call_args.args[0]["command"], "unload_failed")

    def test_threshold_auto_dispatch_left_and_center(self):
        self.send("bins/bin01/status", "bin01", 4, fill_level=94)
        self.publish.assert_not_called()
        self.send("bins/bin01/status", "bin01", 5, fill_level=96)
        car = b.read(b.CAR)
        task = b.read(car["task_id"], b.TASKS)
        self.assertEqual((task["source"], task["target"]), ("auto", "bin01"))
        self.assertEqual(self.publish.call_args.args[0]["command"], "left")
        self.assertEqual(b.read("bin01", b.REQUESTS)["status"], "assigned")
        self.send("bins/bin01/status", "bin01", 7, fill_level=95)
        self.assertEqual(self.publish.call_count, 1)
        self.send("tasks/events", b.CAR, 8, task_id=task["task_id"], status="accepted")
        self.send("tasks/events", b.CAR, 9, task_id=task["task_id"], status="in_progress")
        self.send("tasks/events", b.CAR, 10, task_id=task["task_id"], target="bin01", status="docked")
        self.send("bins/bin01/status", "bin01", 11, task_id=task["task_id"],
                  command_id=task["task_id"], dump_result="completed")
        self.assertEqual(self.publish.call_args.args[0]["command"], "center")
        self.assertEqual(self.publish.call_args.args[0]["task_id"], task["task_id"])
        self.assertEqual(self.publish.call_args.args[0]["expires_at"],
                         b.read(task["task_id"], b.TASKS)["center_expires_at"])
        self.finish_unload(task["task_id"], "bin01", arrival=12, result_at=13)
        self.assertEqual(b.read(task["task_id"], b.TASKS)["status"], "completed")
        self.send("car/car01/status", b.CAR, 14, status="idle", task_id=None)
        self.send("bins/bin01/status", "bin01", 15, fill_level=95)
        self.assertIsNone(b.read(b.CAR)["task_id"])
        self.send("bins/bin01/status", "bin01", 16, fill_level=0)
        self.assertEqual(b.read("bin01", b.REQUESTS)["status"], "idle")
        self.send("bins/bin01/status", "bin01", 17, fill_level=95)
        self.assertNotEqual(b.read(b.CAR)["task_id"], task["task_id"])
        self.assertEqual(self.publish.call_args.args[0]["command"], "left")

    def test_busy_car_retries_other_bin_and_sends_right(self):
        self.send("bins/bin01/status", "bin01", 5, fill_level=95)
        first = b.read(b.CAR)["task_id"]
        self.send("bins/bin02/status", "bin02", 6, fill_level=95)
        waiting = b.read("bin02", b.REQUESTS)["task_id"]
        self.send("bins/bin02/status", "bin02", 6.5, fill_level=95)
        self.assertEqual(b.read("bin02", b.REQUESTS)["task_id"], waiting)
        self.assertEqual(b.read(b.CAR)["task_id"], first)
        self.assertFalse(b.read("bin02").get("auto_latched", False))
        self.send("tasks/events", b.CAR, 7, task_id=first, status="accepted")
        self.send("tasks/events", b.CAR, 8, task_id=first, target="bin01", status="docked")
        self.send("bins/bin01/status", "bin01", 9, task_id=first,
                  command_id=first, dump_result="completed")
        self.finish_unload(first, "bin01", arrival=10, result_at=11)
        self.send("car/car01/status", b.CAR, 12, status="idle", task_id=None)
        self.send("bins/bin02/status", "bin02", 13, fill_level=95)
        second = b.read(b.CAR)["task_id"]
        self.assertNotEqual(second, first)
        self.assertEqual(b.read(second, b.TASKS)["target"], "bin02")
        self.assertEqual(self.publish.call_args.args[0]["command"], "right")

    def test_highest_priority_wins_when_car_becomes_idle(self):
        self.send("car/car01/status", b.CAR, 1, status="busy")
        self.send("bins/bin01/status", "bin01", 2, fill_level=95)
        self.send("bins/bin02/status", "bin02", 3, fill_level=100)
        self.assertEqual(b.read("bin01", b.REQUESTS)["priority"], 100)
        self.assertEqual(b.read("bin02", b.REQUESTS)["priority"], 200)
        self.publish.assert_not_called()
        self.send("car/car01/status", b.CAR, 4, status="idle", task_id=None)
        self.assertEqual(b.read(b.CAR)["target"], "bin02")
        self.assertEqual(b.read("bin01", b.REQUESTS)["status"], "queued")
        self.assertEqual(self.publish.call_args.args[0]["command"], "right")

    def test_manual_request_joins_queue_and_promotes_existing_bin(self):
        self.send("car/car01/status", b.CAR, 1, status="busy")
        self.send("bins/bin02/status", "bin02", 2, fill_level=0)
        self.send("bins/bin01/status", "bin01", 2, fill_level=95)
        auto_task = b.read("bin01", b.REQUESTS)["task_id"]
        code, task = self.api()
        self.assertEqual((code, task["task_id"]), (200, auto_task))
        self.assertEqual(b.read("bin01", b.REQUESTS)["priority"], b.MANUAL_PRIORITY)
        self.assertEqual(self.api()[1]["task_id"], auto_task)
        code, manual = self.api(token="manual-bin02", bin_id="bin02")
        self.assertEqual((code, manual["status"]), (202, "queued"))
        self.assertEqual(self.api("GET /requests")[1]["requests"][0].get("_v"), None)
        self.assertEqual(len(self.api("GET /requests")[1]["requests"]), 2)
        self.send("car/car01/status", b.CAR, 4, status="idle", task_id=None)
        self.assertEqual(b.read(b.CAR)["target"], "bin01")
        self.assertEqual(self.publish.call_args.args[0]["command"], "left")
        self.send("tasks/events", b.CAR, 5, task_id=auto_task, status="accepted")
        self.send("tasks/events", b.CAR, 6, task_id=auto_task, target="bin01", status="docked")
        self.send("bins/bin01/status", "bin01", 7, task_id=auto_task,
                  command_id=auto_task, dump_result="completed")
        self.finish_unload(auto_task, "bin01", arrival=8, result_at=9)
        self.assertEqual(self.api()[1]["task_id"], auto_task)

    def test_cancel_only_queued_request_and_rearm_below_95(self):
        self.send("car/car01/status", b.CAR, 1, status="busy")
        self.send("bins/bin01/status", "bin01", 2, fill_level=95)
        first = b.read("bin01", b.REQUESTS)["task_id"]
        code, task = self.api("DELETE /requests/{bin_id}")
        self.assertEqual((code, task["status"]), (200, "cancelled"))
        self.send("bins/bin01/status", "bin01", 3, fill_level=95)
        self.assertEqual(b.read("bin01", b.REQUESTS)["status"], "cancelled")
        self.send("bins/bin01/status", "bin01", 4, fill_level=94)
        self.send("bins/bin01/status", "bin01", 5, fill_level=95)
        second = b.read("bin01", b.REQUESTS)["task_id"]
        self.assertNotEqual(first, second)
        self.send("car/car01/status", b.CAR, 6, status="idle", task_id=None)
        self.assertEqual(b.read("bin01", b.REQUESTS)["status"], "assigned")
        self.assertEqual(self.api("DELETE /requests/{bin_id}")[1]["error"],
                         "request_not_queued")

    def test_failed_request_does_not_loop_dispatch(self):
        self.send("bins/bin01/status", "bin01", 2, fill_level=95)
        tid = b.read(b.CAR)["task_id"]
        self.send("tasks/events", b.CAR, 3, task_id=tid, status="failed", reason="stuck")
        self.send("car/car01/status", b.CAR, 4, status="idle", task_id=None)
        self.send("bins/bin01/status", "bin01", 5, fill_level=95)
        self.assertEqual(b.read("bin01", b.REQUESTS)["status"], "failed")
        self.assertIsNone(b.read(b.CAR)["task_id"])
        self.assertEqual(self.publish.call_count, 1)
        code, task = self.api(token="retry-failed")
        self.assertEqual((code, task["status"]), (202, "requested"))
        self.assertNotEqual(task["task_id"], tid)

    def test_legacy_manual_task_keeps_depart_during_upgrade(self):
        command = b.return_command(dict(source="manual", task_id="old", target="bin01"))
        self.assertEqual(command["command"], "depart")

    def test_denied(self):
        self.assertEqual(b.api_handler({"requestContext": {}}, None)["statusCode"], 401)
        self.send("car/car01/status", b.CAR, 1, status="idle", battery_level=19)
        code, task = self.api()
        self.assertEqual((code, task["status"]), (202, "queued"))
        self.publish.assert_not_called()

    def test_uncertain_delivery(self):
        self.publish.side_effect = TimeoutError()
        code, response = self.api()
        self.assertEqual(code, 503)
        tid = b.read(b.CAR)["task_id"]
        self.assertEqual(response["task_id"], tid)
        self.assertTrue(tid)
        b.expire(self.now + timedelta(minutes=11))
        self.assertEqual(b.read(tid, b.TASKS)["status"], "failed")
        self.assertIsNone(b.read(b.CAR)["task_id"])
        code, queued = self.api(token="b", bin_id="bin02")
        self.assertEqual((code, queued["status"]), (202, "queued"))
