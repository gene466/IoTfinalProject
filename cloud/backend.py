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
REQUESTS = os.getenv("REQUEST_TABLE", "SmartWasteRequests")
BINS = os.getenv("BIN_IDS", "bin01,bin02").split(",")
CAR = "car01"
END = {"completed", "failed", "cancelled"}
STEPS = ["queued", "requested", "accepted", "in_progress", "unloading", "completed"]
UTC = timezone.utc
AUTO_LEVEL = Decimal(95)
MANUAL_PRIORITY = Decimal(os.getenv("MANUAL_PRIORITY", "150"))
PRIORITY_DOUBLING = Decimal(os.getenv("PRIORITY_DOUBLING", "5"))
DIRECTIONS = {"bin01": "left", "bin02": "right"}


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
    field = {DEVICES: "device_id", TASKS: "task_id", REQUESTS: "bin_id"}[table]
    result = db().get_item(TableName=table, Key=encode({field: key}), ConsistentRead=True)
    return {k: TypeDeserializer().deserialize(v) for k, v in result.get("Item", {}).items()}


def save(*records, check_bin=None, check_requests=None):
    # Compare versions across the request, vehicle and task in one transaction.
    changes = []
    for item in records:
        field, table = (("device_id", DEVICES) if "device_id" in item else
                        ("bin_id", REQUESTS) if "bin_id" in item else
                        ("task_id", TASKS))
        version = item.get("_v", 0)
        put = dict(TableName=table,
                   Item=encode({**item, "_v": version + 1}))
        if version:
            put.update(ConditionExpression="#v = :v", ExpressionAttributeNames={"#v": "_v"},
                       ExpressionAttributeValues=encode({":v": version}))
        else:
            put["ConditionExpression"] = f"attribute_not_exists({field})"
        changes.append({"Put": put})
    if check_bin:
        changes.append({"ConditionCheck": dict(
            TableName=DEVICES, Key=encode({"device_id": check_bin["device_id"]}),
            ConditionExpression="#v = :v", ExpressionAttributeNames={"#v": "_v"},
            ExpressionAttributeValues=encode({":v": check_bin["_v"]}))})
    for bin_id, request in (check_requests or {}).items():
        check = dict(TableName=REQUESTS, Key=encode({"bin_id": bin_id}))
        if request:
            check.update(ConditionExpression="#v = :v",
                         ExpressionAttributeNames={"#v": "_v"},
                         ExpressionAttributeValues=encode({":v": request["_v"]}))
        else:
            check["ConditionExpression"] = "attribute_not_exists(bin_id)"
        changes.append({"ConditionCheck": check})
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


def auto_priority(level):
    # A five-point rise doubles the score by default: 95%=100, 100%=200.
    return Decimal(str(round(100 * 2 ** (float((level - AUTO_LEVEL) / PRIORITY_DOUBLING)), 3)))


def queued_requests():
    items = []
    cursor = None
    while True:
        params = dict(TableName=REQUESTS, ConsistentRead=True)
        if cursor:
            params["ExclusiveStartKey"] = cursor
        result = db().scan(**params)
        items.extend({k: TypeDeserializer().deserialize(v) for k, v in row.items()}
                     for row in result.get("Items", []))
        cursor = result.get("LastEvaluatedKey")
        if not cursor:
            return items


def can_dispatch(car):
    return (car["online"] and car["status"] == "idle" and not car["task_id"]
            and not car.get("reported_task")
            and (not car.get("ready_after")
                 or parse(car["updated_at"]) > parse(car["ready_after"]))
            and (car["battery_level"] is None or car["battery_level"] >= 20))


def dispatch(now):
    """Claim the highest-priority eligible request for the available car."""
    for _ in range(3):
        car = device(CAR, now)
        if not can_dispatch(car):
            return None
        snapshot = {bin_id: read(bin_id, REQUESTS) for bin_id in BINS}
        requests = sorted((r for r in snapshot.values() if r and r.get("status") == "queued"),
                          key=lambda r: (-r["priority"], r["created_at"], r["bin_id"]))
        conflicted = False
        for request in requests:
            bin_state = device(request["bin_id"], now)
            if not bin_state["online"]:
                continue
            task = read(request["task_id"], TASKS)
            if not task or task["status"] != "queued":
                continue
            command_expires = iso(now + timedelta(seconds=30))
            expires = iso(now + timedelta(minutes=10))
            request.update(status="assigned", updated_at=iso(now))
            task.update(status="requested", updated_at=iso(now), expires_at=expires,
                        car_id=CAR)
            car.update(task_id=task["task_id"], target=request["bin_id"])
            car.pop("online")
            try:
                save(request, car, task, check_bin=bin_state,
                     check_requests={bin_id: other for bin_id, other in snapshot.items()
                                     if bin_id != request["bin_id"]})
            except db().exceptions.TransactionCanceledException:
                conflicted = True
                break
            try:
                publish(dict(command=DIRECTIONS[request["bin_id"]], task_id=task["task_id"],
                             target=request["bin_id"], expires_at=command_expires,
                             **({"room": task["room"]} if task.get("room") else {})))
            except Exception:
                # Delivery may have succeeded before the timeout. Keep the reservation.
                return task["task_id"], False
            return task["task_id"], True
        if not conflicted:
            return None
    raise db().exceptions.TransactionCanceledException(
        {"Error": {"Code": "TransactionCanceledException", "Message": "dispatch conflict"}},
        "TransactWriteItems")


def queue_request(target, task_id, now, source, room=None):
    if room is not None and room not in tuple(f"b{i}" for i in range(1, 13)):
        raise Problem(400, "invalid_room")
    if target not in BINS:
        raise Problem(404, "unknown_bin")
    previous = read(task_id, TASKS)
    if previous:
        if previous["target"] != target or previous.get("room") != room:
            raise Problem(409, "idempotency_key_reused")
        if previous.get("alias_to"):
            previous = read(previous["alias_to"], TASKS)
        return 200, previous
    bin_state = device(target, now)
    if source == "auto" and bin_state["fill_level"] < AUTO_LEVEL:
        return None
    request = read(target, REQUESTS)
    if request and request["status"] in ("queued", "assigned"):
        task = read(request["task_id"], TASKS)
        if room and task.get("room") != room:
            raise Problem(409, "bin_already_scheduled")
        alias = (dict(task_id=task_id, target=target, room=room, alias_to=task["task_id"])
                 if source == "manual" else None)
        if source == "manual" and request["status"] == "queued" and not request.get("manual"):
            request.update(manual=True, priority=max(request["priority"], MANUAL_PRIORITY),
                           updated_at=iso(now))
            task["manual"] = True
            save(request, task, alias)
        elif alias:
            save(alias)
        dispatch(now)
        return 200, read(task["task_id"], TASKS)
    if source == "auto" and request and request["status"] != "idle":
        return None
    request = {**(request or {}), "bin_id": target, "task_id": task_id, "status": "queued",
               "room": room, "source": source, "manual": source == "manual", "fill_level": bin_state["fill_level"],
               "priority": MANUAL_PRIORITY if source == "manual" else auto_priority(bin_state["fill_level"]),
               "created_at": iso(now), "updated_at": iso(now), "seen_below": False}
    task = dict(task_id=task_id, target=target, status="queued", room=room, requires_dump=True,
                source=source, manual=source == "manual", created_at=iso(now), updated_at=iso(now))
    save(request, task)
    result = dispatch(now)
    if result == (task_id, False):
        return 503, {"error": "delivery_uncertain", "task_id": task_id}
    return 202, read(task_id, TASKS)


def refresh_request(target, level, now):
    request = read(target, REQUESTS)
    if request and request["status"] == "queued":
        request["fill_level"] = level
        request["priority"] = max(auto_priority(level), MANUAL_PRIORITY) if request.get("manual") else auto_priority(level)
        request["updated_at"] = iso(now)
        save(request)
        dispatch(now)
    elif request and request["status"] == "assigned":
        request["fill_level"] = level
        request["seen_below"] = request.get("seen_below", False) or level < AUTO_LEVEL
        request["updated_at"] = iso(now)
        save(request)
    elif request and request["status"] in ("completed", "cancelled") and level < AUTO_LEVEL:
        request.update(status="idle", fill_level=level, updated_at=iso(now))
        save(request)
    elif level >= AUTO_LEVEL and (not request or request["status"] == "idle"):
        queue_request(target, uuid.uuid4().hex, now, "auto")


def cancel_request(target, now):
    if target not in BINS:
        raise Problem(404, "unknown_bin")
    request = read(target, REQUESTS)
    if not request:
        raise Problem(404, "not_found")
    if request["status"] != "queued":
        raise Problem(409, "request_not_queued")
    task = read(request["task_id"], TASKS)
    request.update(status="cancelled", updated_at=iso(now))
    task.update(status="cancelled", updated_at=iso(now), reason="cancelled_by_user")
    save(request, task)
    return task


def progress(task, car, status, at, reason=None):
    if task["status"] in END or car.get("task_id") != task["task_id"]:
        return
    if status == "completed" and task.get("requires_dump") and task.get("dump_state") != "completed":
        return
    if status == "completed" and task.get("car_id") and task.get("unload_state") != "completed":
        return
    if at < parse(task["updated_at"]):
        return
    if status != "failed" and STEPS.index(status) <= STEPS.index(task["status"]):
        return
    task.update(status=status, updated_at=iso(at))
    if reason:
        task["reason"] = reason
    request = None
    if status in END:
        car.update(task_id=None, target=None)
        # Require a fresh idle heartbeat before reusing the vehicle.
        car["ready_after"] = iso(at)
        request = read(task["target"], REQUESTS)
        if request and request.get("task_id") == task["task_id"]:
            request.update(status="idle" if status == "completed" and request.get("seen_below") else status,
                           updated_at=iso(at))
    if request and request.get("task_id") == task["task_id"]:
        save(task, car, request)
    else:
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
            elif event["status"] == "center_arrived":
                center_arrived(task, car, event, at)
            elif event["status"] in ("accepted", "in_progress", "completed", "failed"):
                progress(task, car, event["status"], at, event.get("reason"))
        return
    if topic == "smartwaste/car/car01/unload/status" and key == "car01-dumper":
        unload_result(event, at)
        return
    bin_telemetry = key in BINS and topic == f"smartwaste/bins/{key}/status"
    if bin_telemetry:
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
                      reported_task=event.get("task_id"), charging=event.get("charging") is True,
                      battery_level=None if battery is None else percent(battery))
    else:
        raise ValueError("unexpected device or topic")
    old = read(key)
    if old and parse(old["updated_at"]) >= at:
        return
    record = {**old, **fields, "device_id": key, "updated_at": iso(at)}
    record.pop("auto_latched", None)
    save(record)
    if bin_telemetry:
        refresh_request(key, level, now)
    elif fields["status"] == "idle" and fields["reported_task"] is None:
        dispatch(now)
    if key == CAR and event.get("viewer") == "home":
        pending = [read(bin_id, REQUESTS) for bin_id in BINS]
        waiting = sorted((r for r in pending if r and r["status"] == "queued"),
                         key=lambda r: (-r["priority"], r["created_at"], r["bin_id"]))
        publish(dict(command="schedule", timestamp=event["timestamp"],
                     stops=[dict(target=r["bin_id"], room=r.get("room")) for r in waiting]))


def publish(command, target=CAR):
    client = boto3.client("iot-data", endpoint_url=os.environ["IOT_ENDPOINT"])
    topic = (f"smartwaste/car/{CAR}/command" if target == CAR
             else f"smartwaste/bins/{target}/command")
    client.publish(topic=topic, qos=1, retain=False,
                   payload=json.dumps(command).encode())


def return_command(task):
    if task.get("source") == "manual" and not task.get("car_id"):
        # Preserve the old command for a manual task already running at upgrade time.
        return dict(command="depart", task_id=task["task_id"], target=task["target"])
    return dict(command="center", task_id=task["task_id"], target=task["target"],
                expires_at=task["center_expires_at"])


def docked(task, car, event, at):
    if (car.get("task_id") != task["task_id"] or task["status"] not in ("requested", "accepted", "in_progress")
            or event.get("target") != task["target"] or not task.get("requires_dump")):
        return
    if task.get("dump_state") == "completed":
        publish(return_command(task))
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
        publish(return_command(task))
        return
    if task.get("dump_state") != "pending":
        return
    if event["dump_result"] == "completed":
        task.update(dump_state="completed", updated_at=iso(at),
                    center_expires_at=iso(at + timedelta(minutes=10)))
        save(task)
        publish(return_command(task))
    elif event["dump_result"] == "failed":
        task["dump_state"] = "failed"
        progress(task, car, "failed", at, event.get("reason", "dump_failed"))
        publish(dict(command="abort", task_id=task["task_id"], target=task["target"]))
    else:
        raise ValueError("invalid dump result")


def unload_command(task):
    return dict(command="unload", task_id=task["task_id"], command_id=task["task_id"],
                target=task["target"], expires_at=task["unload_expires_at"])


def center_arrived(task, car, event, at):
    last_update = parse(task["updated_at"])
    if (car.get("task_id") != task["task_id"] or event.get("target") != task["target"]
            or task["status"] != "in_progress" or task.get("dump_state") != "completed"
            or at + timedelta(seconds=5) < last_update):
        return
    if task.get("unload_state") == "pending":
        publish(unload_command(task))
        return
    if task.get("unload_state"):
        return
    task.update(unload_state="pending", unloading_at=iso(at), unloading_location="out",
                unload_expires_at=iso(max(at, last_update) + timedelta(seconds=30)),
                updated_at=iso(max(at, last_update)))
    save(task)
    publish(unload_command(task))


def unload_result(event, at):
    task = read(event["task_id"], TASKS)
    if (not task or event.get("command_id") != task["task_id"]
            or event.get("target") != task["target"]):
        return
    if task.get("unload_state") == "completed" and event.get("result") == "completed":
        publish(dict(command="unload_complete", task_id=task["task_id"], target=task["target"]))
        return
    car = read(CAR)
    last_update = parse(task["updated_at"])
    if (car.get("task_id") != task["task_id"] or task.get("unload_state") != "pending"
            or at + timedelta(seconds=5) < last_update):
        return
    if event.get("result") == "completed":
        task["unload_state"] = "completed"
        progress(task, car, "completed", max(at, last_update))
        publish(dict(command="unload_complete", task_id=task["task_id"], target=task["target"]))
    elif event.get("result") == "failed":
        task["unload_state"] = "failed"
        progress(task, car, "failed", max(at, last_update),
                 event.get("reason", "unload_failed"))
        publish(dict(command="unload_failed", task_id=task["task_id"], target=task["target"],
                     reason=event.get("reason", "unload_failed")))
    else:
        raise ValueError("invalid unload result")


def expire(now):
    car = read(CAR)
    if not car.get("task_id"):
        return
    task = read(car["task_id"], TASKS)
    deadline = (parse(task["unload_expires_at"]) if task.get("unload_state") == "pending"
                else parse(task["expires_at"]) if task["status"] == "requested"
                else parse(task["dump_expires_at"]) if task.get("dump_state") == "pending"
                else parse(task["updated_at"]) + timedelta(minutes=10))
    if now > deadline:
        dumping = task.get("dump_state") == "pending"
        unloading = task.get("unload_state") == "pending"
        if unloading:
            task["unload_state"] = "failed"
        progress(task, car, "failed", now,
                 "unload_timeout" if unloading else "dump_timeout" if dumping else "timeout")
        if dumping:
            publish(dict(command="abort", task_id=task["task_id"], target=task["target"]))
        elif unloading:
            publish(dict(command="unload_failed", task_id=task["task_id"],
                         target=task["target"], reason="unload_timeout"))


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
    now = datetime.now(UTC)
    retry(lambda: expire(now))
    dispatch(now)


def route(event, now):
    claims = event["requestContext"].get("authorizer", {}).get("jwt", {}).get("claims", {})
    if not claims.get("sub"):
        raise Problem(401, "unauthorized")
    key = event["routeKey"]
    if key == "GET /bins":
        return 200, {"bins": [device(b, now) for b in BINS]}
    if key == "GET /vehicle":
        return 200, device(CAR, now)
    if key == "GET /requests":
        return 200, {"requests": queued_requests()}
    if key == "GET /tasks/{task_id}":
        task = read(event["pathParameters"]["task_id"], TASKS)
        if task:
            if task.get("alias_to"):
                task = read(task["alias_to"], TASKS)
            return 200, task
    if key == "DELETE /requests/{bin_id}":
        return 200, cancel_request(event["pathParameters"]["bin_id"], now)
    if key == "POST /collect":
        try:
            body = json.loads(event.get("body") or "")
            target = body["bin_id"]
        except (ValueError, TypeError, KeyError):
            raise Problem(400, "invalid_body") from None
        token = (event.get("headers") or {}).get("idempotency-key") or uuid.uuid4().hex
        task_id = hashlib.sha256(f"{claims['sub']}:{token}".encode()).hexdigest()
        return retry(lambda: queue_request(target, task_id, now, "manual", body.get("room")))
    raise Problem(404, "not_found")


def api_handler(event, context):
    try:
        code, data = route(event, datetime.now(UTC))
    except Problem as error:
        code, data = error.code, {"error": error.reason}
    except db().exceptions.TransactionCanceledException:
        code, data = 409, {"error": "state_changed"}
    # Exclude internal concurrency and heartbeat fields.
    for item in data.get("bins", data.get("requests", [data])):
        for key in ("_v", "reported_task", "ready_after", "auto_latched"):
            item.pop(key, None)
    return {"statusCode": code, "headers": {"content-type": "application/json"},
            "body": json.dumps(data, default=float)}
