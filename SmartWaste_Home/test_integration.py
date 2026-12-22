"""In-process MQTT messages + main Lambda code, mocked DynamoDB, real navigation."""

import os, unittest
from unittest.mock import patch
from datetime import timedelta
from moto import mock_aws
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cloud import backend as b
from trashcan.dump_cycle import DumpCycle
from server import Vehicle, utc, STATUS, EVENT
from server import trajectory


@mock_aws
class Demo(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, AWS_DEFAULT_REGION="ap-southeast-2"))
        b.db.cache_clear()
        self.addCleanup(b.db.cache_clear)
        for table, key in [(b.DEVICES, "device_id"), (b.TASKS, "task_id"), (b.REQUESTS, "bin_id")]:
            b.db().create_table(
                TableName=table,
                BillingMode="PAY_PER_REQUEST",
                KeySchema=[dict(AttributeName=key, KeyType="HASH")],
                AttributeDefinitions=[dict(AttributeName=key, AttributeType="S")],
            )
        self.out = []
        self.cloud = unittest.mock.Mock()
        def publish(cmd, *args):
            if cmd["command"] == "schedule":
                self.car.receive(cmd, 0)
            else:
                self.cloud(cmd, *args)
        self.enterContext(patch.object(b, "publish", publish))

        def send(topic, msg):
            self.out.append((topic, msg))
            b.ingest(dict(topic=topic, **msg), utc())

        self.car = Vehicle(send)
        self.car.ready = True
        self.car.tick(0)

    def bin(self, key, **props):
        b.ingest(
            dict(
                topic="smartwaste/bins/" + key + "/status",
                timestamp=b.iso(utc()),
                device_id=key,
                **props
            ),
            utc(),
        )

    def dispatch(self, key):
        self.bin(key, fill_level=85)
        code, task = b.queue_request(key, "task1", utc(), "manual")
        self.assertEqual(code, 202)
        self.command = self.cloud.call_args.args[0]
        self.car.receive(self.command, 0)
        self.car.receive(self.command, 1)
        self.assertEqual(self.events(), ["accepted", "in_progress"])
        self.car.tick(4)
        self.assertEqual(self.car.phase, "drive")
        self.car.tick(11)
        self.assertEqual(self.car.phase, "settle")
        self.assertEqual(self.cloud.call_count, 1)
        self.car.tick(12)
        self.assertEqual(self.events()[-1], "docked")
        cmd, target = self.cloud.call_args.args
        self.assertEqual((target, cmd["command"]), (key, "empty"))
        self.assertEqual(self.car.phase, "wait")
        return cmd

    def events(self):
        return [m["status"] for t, m in self.out if t == EVENT]

    def cycle(self, key, empty, floor):
        cmd = self.dispatch(key)
        d = DumpCycle(empty_cm=empty, floor_cm=floor)
        self.assertEqual(d.start(cmd["task_id"], 0), ["OPEN"])
        self.assertEqual(d.sample(floor, 0.9), [])
        self.assertEqual(d.sample(floor, 1.2), ["CLOSE"])
        self.assertEqual(d.sample(empty, 2.3), [])
        self.assertEqual(d.sample(empty, 2.4), ["completed"])
        self.bin(
            key, task_id="task1", command_id=cmd["command_id"], dump_result="completed"
        )
        answer = self.cloud.call_args.args[0]
        self.assertEqual(answer["command"], "center")
        self.car.receive(dict(answer, task_id="other"), 15)
        self.car.receive(
            dict(answer, target="bin02" if key == "bin01" else "bin01"), 16
        )
        self.assertEqual(self.car.phase, "wait")
        self.car.receive(answer, 17)
        self.car.receive(answer, 18)
        self.assertEqual(self.car.phase, "dumped")
        self.car.tick(19)
        self.assertEqual(self.car.phase, "back")
        self.car.tick(51)
        self.assertEqual(self.car.phase, "unload")
        self.assertEqual(self.car.frames[-1]["goal"]["id"], "out")
        task = b.read("task1", b.TASKS)
        self.assertEqual(task["unload_state"], "pending")
        self.assertEqual(task["unloading_location"], "out")
        self.assertTrue(task["unloading_at"])
        expected = 100 - self.car.state()["frame"]["dist"] * 0.4
        self.assertAlmostEqual(self.car.battery, expected)
        self.assertEqual(b.device("car01", utc())["battery_level"], b.percent(round(expected, 1)))
        self.assertFalse(self.car.charging)
        self.assertEqual(self.cloud.call_args.args[0]["command"], "unload")
        self.car.tick(53)
        self.car.receive(dict(command="unload_complete", task_id="wrong", target=key), 53)
        self.assertEqual(self.car.phase, "unload")
        b.ingest(dict(topic="smartwaste/car/car01/unload/status", device_id="car01-dumper",
                      task_id="task1", command_id="task1", target=key, result="completed",
                      timestamp=b.iso(utc())), utc())
        self.car.receive(self.cloud.call_args.args[0], 53)
        self.car.tick(53)
        self.assertEqual(b.read("task1", b.TASKS)["status"], "completed")
        self.assertEqual(b.device("car01", utc())["status"], "idle")
        self.assertTrue(b.device("car01", utc())["charging"])
        self.car.tick(54)
        self.assertAlmostEqual(self.car.battery, expected + 1)
        self.car.receive(self.command, 54)
        self.assertEqual(
            self.events(), ["accepted", "in_progress", "docked", "center_arrived"]
        )

    def test_left(self):
        self.cycle("bin01", 13, 14.9)

    def test_right(self):
        self.cycle("bin02", 12, 16)

    def test_abort(self):
        self.dispatch("bin01")
        self.bin("bin01", task_id="task1", command_id="task1", dump_result="failed")
        self.car.receive(self.cloud.call_args.args[0], 18)
        self.car.tick(80)
        self.assertEqual(self.car.phase, "failed")
        self.assertNotIn("completed", self.events())

    def test_timeout(self):
        self.dispatch("bin02")
        self.car.tick(57.1)
        self.car.receive(dict(command="depart", task_id="task1", target="bin02"), 58)
        self.assertEqual(self.events()[-1], "failed")
        self.assertEqual(self.car.phase, "failed")

    def test_expired(self):
        self.car.receive(
            dict(
                command="collect",
                target="bin01",
                task_id="old",
                expires_at=b.iso(utc() - timedelta(seconds=1)),
            ),
            0,
        )
        self.assertFalse(self.events())

    def test_bad_route(self):
        with patch("server.trajectory", side_effect=ValueError("no route")):
            self.car.receive(
                dict(
                    command="collect",
                    target="bin01",
                    task_id="test",
                    expires_at=b.iso(utc() + timedelta(seconds=25)),
                ),
                0,
            )
        self.assertEqual(self.events(), ["accepted", "failed"])

    def test_next_collection(self):
        self.cycle("bin02", 12, 16)
        self.bin("bin01", fill_level=82)
        b.queue_request("bin01", "task2", utc(), "manual")
        self.car.receive(self.cloud.call_args.args[0], 55)
        self.assertEqual(self.car.frames[0]["p"]["x"], 2.4)
        self.assertEqual(self.car.frames[-1]["goal"]["id"], "b1")

    def test_room_and_queue(self):
        self.bin("bin01", fill_level=50)
        self.bin("bin02", fill_level=60)
        b.queue_request("bin01", "one", utc(), "manual", "b10")
        cmd = self.cloud.call_args.args[0]
        self.car.receive(dict(cmd, command="right"), 0)
        self.assertFalse(self.events())
        self.car.receive(cmd, 0)
        self.assertEqual(self.car.frames[-1]["goal"]["id"], "b10")
        b.queue_request("bin02", "two", utc(), "manual", "b6")
        self.car.tick(1)
        self.assertEqual(self.car.state()["pending"], ["b6"])
        b.cancel_request("bin02", utc())
        self.car.tick(9)
        self.assertFalse(self.car.pending)

    def test_charge_and_dispatch_threshold(self):
        self.car.battery = 10
        self.car.tick(7)
        self.bin("bin01", fill_level=50)
        b.queue_request("bin01", "low", utc(), "manual")
        self.cloud.assert_not_called()
        self.car.tick(14)
        self.assertEqual(self.cloud.call_args.args[0]["task_id"], "low")
        self.car.tick(120)
        self.assertEqual(self.car.battery, 100)
        self.assertFalse(self.car.charging)

    def test_unload_failure_or_missing_result_stops_vehicle(self):
        for op in ("unload_failed", "unload"):
            with self.subTest(op=op):
                self.car.task, self.car.target = "one", "bin01"
                self.car.move("unload", 0)
                self.car.receive(dict(command=op, task_id="one", target="bin01"), 1)
                self.car.tick(46)
                self.car.receive(dict(command="unload_complete", task_id="one", target="bin01"), 47)
                self.assertEqual(self.car.phase, "failed")
                self.assertFalse(self.car.charging)
