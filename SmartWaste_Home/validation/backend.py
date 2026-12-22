"""Lambda entry points for API Gateway HTTP API, IoT Rules and scheduled checks."""
import hashlib
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer

DEVICES = os.getenv("DEVICE_TABLE", "SmartWasteDeviceStatus")
TASKS = os.getenv("TASK_TABLE", "SmartWasteTasks")
BINS = os.getenv("BIN_IDS", "bin01,bin02").split(",")
CAR = "car01"
END = {"completed", "failed"}
STEPS = ["requested", "accepted", "in_progress", "completed"]
UTC = timezone.utc


class Problem(Exception):
    def __init__(self, code, reason):
        self.code = code
        self.reason = reason
        super().__init__(reason)


@lru_cache
def db():
    return boto3.client("dynamodb")


def encode(item):
    return {k: TypeSerializer().serialize(v) for k, v in item.items()}


def read(key, table=DEVICES):
    field = "device_id" if table == DEVICES else "task_id"
    result = db().get_item(TableName=table, Key=encode({field: key}), ConsistentRead=True)
    return {k: TypeDeserializer().deserialize(v) for k, v in result.get("Item", {}).items()}


def save(*records, check_bin=None):
    # Compare versions across the vehicle and its task in one transaction.
    changes = []
    for item in records:
        device = "device_id" in item
        version = item.get("_v", 0)
        put = dict(TableName=DEVICES if device else TASKS,
                   Item=encode({**item, "_v": version + 1}))
        if version:
            put.update(ConditionExpression="#v = :v", ExpressionAttributeNames={"#v": "_v"},
                       ExpressionAttributeValues=encode({":v": version}))
        else:
            put["ConditionExpression"] = "attribute_not_exists(%s)" % (
                "device_id" if device else "task_id")
        changes.append({"Put": put})
    if check_bin:
        changes.append({"ConditionCheck": dict(
            TableName=DEVICES, Key=encode({"device_id": check_bin["device_id"]}),
            ConditionExpression="#v = :v", ExpressionAttributeNames={"#v": "_v"},
            ExpressionAttributeValues=encode({":v": check_bin["_v"]}))})
    db().transact_write_items(TransactItems=changes)


def iso(t):
    return t.isoformat().replace("+00:00", "Z")


def parse(value):
    t = datetime.fromisoformat(value)
    if not t.tzinfo:
        raise ValueError("timezone required")
    return t.astimezone(UTC)


def device(key, now):
    item = read(key) or {"device_id": key, "updated_at": None, "status": "unknown"}
    item["online"] = bool(item["updated_at"] and
                          now - parse(item["updated_at"]) <= timedelta(seconds=30))
    if key == CAR:
        item.setdefault("battery_level", None)
        item.setdefault("location", None)
        item.setdefault("task_id", None)
        item.setdefault("target", None)
    else:
        item.setdefault("fill_level", None)
    return item


def percent(value):
    if type(value) not in (float, int, Decimal) or not 0 <= value <= 100:
        raise ValueError("invalid percentage")
    return Decimal(str(value))


def progress(task, car, status, at, reason=None):
    if task["status"] in END or car.get("task_id") != task["task_id"]:
        return
    if status == "completed" and task.get("requires_dump") and task.get("dump_state") != "completed":
        return
    if at < parse(task["updated_at"]):
        return
    if status != "failed" and STEPS.index(status) <= STEPS.index(task["status"]):
        return
    task.update(status=status, updated_at=iso(at))
    if reason:
        task["reason"] = reason
    if status in END:
        car.update(task_id=None, target=None)
        # Require a fresh idle heartbeat before reusing the vehicle.
        car["ready_after"] = iso(at)
    save(task, car)


def ingest(event, now):
    topic = event["topic"]
    key = event["device_id"]
    at = parse(event["timestamp"])
    if at > now + timedelta(seconds=5):
        raise ValueError("future timestamp")
    if topic == "smartwaste/tasks/events" and key == CAR:
        task = read(event["task_id"], TASKS)
        if task:
            car = read(CAR)
            if event["status"] == "docked":
                docked(task, car, event, at)
            else:
                progress(task, car, event["status"], at, event.get("reason"))
        return
    if key in BINS and topic == f"smartwaste/bins/{key}/status":
        if "dump_result" in event:
            dump_result(event, at)
            return
        level = percent(event["fill_level"])
        distance = event.get("distance_cm")
        if distance is not None:
            if type(distance) not in (int, float, Decimal) or not 2 <= distance <= 350:
                raise ValueError("invalid Grove distance")
            distance = Decimal(str(distance))
        fields = dict(fill_level=level, distance_cm=distance,
                      status="full" if level >= 80 else "normal")
    elif key == CAR and topic == f"smartwaste/car/{CAR}/status":
        battery = event.get("battery_level")
        fields = dict(status=event["status"], location=event.get("location"),
                      reported_task=event.get("task_id"),
                      battery_level=None if battery is None else percent(battery))
    else:
        raise ValueError("unexpected device or topic")
    old = read(key)
    if old and parse(old["updated_at"]) >= at:
        return
    save({**old, **fields, "device_id": key, "updated_at": iso(at)})


def publish(command, target=CAR):
    client = boto3.client("iot-data", endpoint_url=os.environ["IOT_ENDPOINT"])
    topic = (f"smartwaste/car/{CAR}/command" if target == CAR
             else f"smartwaste/bins/{target}/command")
    client.publish(topic=topic, qos=1, retain=False,
                   payload=json.dumps(command).encode())


def docked(task, car, event, at):
    if (car.get("task_id") != task["task_id"] or task["status"] not in ("accepted", "in_progress")
            or event.get("target") != task["target"] or not task.get("requires_dump")):
        return
    if task.get("dump_state") == "completed":
        publish(dict(command="depart", task_id=task["task_id"], target=task["target"]))
        return
    if task.get("dump_state") == "pending":
        publish(dict(command="empty", task_id=task["task_id"], command_id=task["task_id"],
                     expires_at=task["dump_expires_at"]), task["target"])
        return
    expires = iso(at + timedelta(seconds=45))
    task.update(status="in_progress", dump_state="pending", dump_expires_at=expires,
                updated_at=iso(at))
    save(task)
    publish(dict(command="empty", task_id=task["task_id"], command_id=task["task_id"],
                 expires_at=expires), task["target"])


def dump_result(event, at):
    task = read(event["task_id"], TASKS)
    if (not task or task.get("target") != event["device_id"]
            or event.get("command_id") != task["task_id"]):
        return
    car = read(CAR)
    if car.get("task_id") != task["task_id"]:
        return
    if task.get("dump_state") == "completed" and event["dump_result"] == "completed":
        publish(dict(command="depart", task_id=task["task_id"], target=task["target"]))
        return
    if task.get("dump_state") != "pending":
        return
    if event["dump_result"] == "completed":
        task.update(dump_state="completed", updated_at=iso(at))
        save(task)
        publish(dict(command="depart", task_id=task["task_id"], target=task["target"]))
    elif event["dump_result"] == "failed":
        task["dump_state"] = "failed"
        progress(task, car, "failed", at, event.get("reason", "dump_failed"))
        publish(dict(command="abort", task_id=task["task_id"], target=task["target"]))
    else:
        raise ValueError("invalid dump result")


def collect(target, task_id, now):
    if target not in BINS:
        raise Problem(404, "unknown_bin")
    previous = read(task_id, TASKS)
    if previous:
        if previous["target"] != target:
            raise Problem(409, "idempotency_key_reused")
        return 200, previous
    bin_state = device(target, now)
    car = device(CAR, now)
    if not bin_state["online"]:
        raise Problem(409, "bin_offline")
    if not car["online"]:
        raise Problem(409, "vehicle_offline")
    if car["status"] != "idle" or car["task_id"] or car.get("reported_task"):
        raise Problem(409, "vehicle_busy")
    if car.get("ready_after") and parse(car["updated_at"]) <= parse(car["ready_after"]):
        raise Problem(409, "awaiting_idle")
    battery = car["battery_level"]
    if battery is not None and battery < 20:
        raise Problem(409, "low_battery")
    expires = iso(now + timedelta(seconds=30))
    task = dict(task_id=task_id, target=target, status="requested", requires_dump=True,
                updated_at=iso(now), expires_at=expires)
    car.update(task_id=task_id, target=target)
    car.pop("online")
    save(car, task, check_bin=bin_state)
    try:
        publish(dict(command="collect", task_id=task_id, target=target, expires_at=expires))
    except Exception:
        # A network timeout can occur after delivery. Keep the reservation.
        return 503, {"error": "delivery_uncertain", "task_id": task_id}
    return 202, task


def expire(now):
    car = read(CAR)
    if not car.get("task_id"):
        return
    task = read(car["task_id"], TASKS)
    deadline = (parse(task["expires_at"]) if task["status"] == "requested"
                else parse(task["dump_expires_at"]) if task.get("dump_state") == "pending"
                else parse(task["updated_at"]) + timedelta(minutes=10))
    if now > deadline:
        dumping = task.get("dump_state") == "pending"
        progress(task, car, "failed", now,
                 "dump_timeout" if dumping else "timeout")
        if dumping:
            publish(dict(command="abort", task_id=task["task_id"], target=task["target"]))


def retry(action):
    for attempt in range(3):
        try:
            return action()
        except db().exceptions.TransactionCanceledException:
            if attempt == 2:
                raise


def iot_handler(event, context):
    retry(lambda: ingest(event, datetime.now(UTC)))


def timeout_handler(event, context):
    retry(lambda: expire(datetime.now(UTC)))


def route(event, now):
    claims = event["requestContext"].get("authorizer", {}).get("jwt", {}).get("claims", {})
    if not claims.get("sub"):
        raise Problem(401, "unauthorized")
    key = event["routeKey"]
    if key == "GET /bins":
        return 200, {"bins": [device(b, now) for b in BINS]}
    if key == "GET /vehicle":
        return 200, device(CAR, now)
    if key == "GET /tasks/{task_id}":
        task = read(event["pathParameters"]["task_id"], TASKS)
        if task:
            return 200, task
    if key == "POST /collect":
        try:
            target = json.loads(event.get("body") or "")["bin_id"]
        except (ValueError, TypeError, KeyError):
            raise Problem(400, "invalid_body") from None
        token = (event.get("headers") or {}).get("idempotency-key") or uuid.uuid4().hex
        task_id = hashlib.sha256(f"{claims['sub']}:{token}".encode()).hexdigest()
        return retry(lambda: collect(target, task_id, now))
    raise Problem(404, "not_found")


def api_handler(event, context):
    try:
        code, data = route(event, datetime.now(UTC))
    except Problem as error:
        code, data = error.code, {"error": error.reason}
    except db().exceptions.TransactionCanceledException:
        code, data = 409, {"error": "state_changed"}
    # Exclude internal concurrency and heartbeat fields.
    for item in data.get("bins", [data]):
        for key in ("_v", "reported_task", "ready_after"):
            item.pop(key, None)
    return {"statusCode": code, "headers": {"content-type": "application/json"},
            "body": json.dumps(data, default=float)}
