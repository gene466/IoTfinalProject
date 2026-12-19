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
        for table, key in [(b.DEVICES, "device_id"), (b.TASKS, "task_id")]:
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

    def api(self, key="POST /collect", token="a", task_id=""):
        response = b.api_handler({
            "requestContext": {"authorizer": {"jwt": {"claims": {"sub": "test"}}}},
            "routeKey": key, "headers": {"idempotency-key": token},
            "body": '{"bin_id":"bin01"}', "pathParameters": {"task_id": task_id}}, None)
        return response["statusCode"], json.loads(response["body"])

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
        self.assertEqual(self.api(token="b")[0], 409)
        self.publish.assert_called_once()
        self.send("car/car01/status", b.CAR, 4, status="idle", task_id=None)
        tid = task["task_id"]
        self.assertEqual(self.api("GET /vehicle")[1]["task_id"], tid)
        for i, status in enumerate(["accepted", "in_progress", "completed", "accepted"]):
            self.send("tasks/events", b.CAR, i+5, task_id=tid, status=status)
        self.assertIsNone(self.api("GET /vehicle")[1]["task_id"])
        self.assertEqual(self.api("GET /tasks/{task_id}", task_id=tid)[1]["status"], "completed")

    def test_denied(self):
        self.assertEqual(b.api_handler({"requestContext": {}}, None)["statusCode"], 401)
        self.send("car/car01/status", b.CAR, 1, status="idle", battery_level=19)
        self.assertEqual(self.api()[1]["error"], "low_battery")
        with self.assertRaisesRegex(b.Problem, "bin_offline"):
            b.collect("bin01", "expired", self.now + timedelta(minutes=1))
        self.publish.assert_not_called()

    def test_uncertain_delivery(self):
        self.publish.side_effect = TimeoutError()
        code, response = self.api()
        self.assertEqual(code, 503)
        tid = b.read(b.CAR)["task_id"]
        self.assertEqual(response["task_id"], tid)
        self.assertTrue(tid)
        b.expire(self.now + timedelta(minutes=1))
        self.assertEqual(b.read(tid, b.TASKS)["status"], "failed")
        self.assertIsNone(b.read(b.CAR)["task_id"])
        self.assertEqual(self.api(token="b")[1]["error"], "awaiting_idle")
