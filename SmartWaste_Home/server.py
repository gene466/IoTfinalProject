"""Local viewer and optional car01 MQTT adapter. No HTTP path writes to AWS."""

import argparse, json, time, webbrowser, queue, threading
from datetime import datetime, timezone
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import subprocess, shutil

FPS = 20
COST_PER_METER = 0.4
CHARGE_PER_SECOND = 1.0

ROOT = Path(__file__).resolve().parent
COMMAND = "smartwaste/car/car01/command"
STATUS = "smartwaste/car/car01/status"
EVENT = "smartwaste/tasks/events"
TARGET = {"bin01": "b1", "bin02": "b2"}


ROOMS = tuple(f"b{i}" for i in range(1, 13))
DIRECTION = {"bin01": "left", "bin02": "right"}


def valid_expiry(msg, limit):
    try:
        expires = datetime.fromisoformat(msg["expires_at"].replace("Z", "+00:00"))
        return 0 < (expires - utc()).total_seconds() <= limit
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


def trajectory(start, end):
    output = subprocess.run(
        ["node", str(ROOT / "segment.mjs"), start, end],
        capture_output=True,
        check=True,
        timeout=10,
    )
    frames = json.loads(output.stdout)
    if frames[-1]["phase"] != "arrived" or frames[-1]["goal"]["id"] != end:
        raise ValueError("No validated docking location")
    return frames


def utc():
    return datetime.now(timezone.utc)


def stamp():
    return utc().isoformat().replace("+00:00", "Z")


class Vehicle:
    def __init__(self, publish):
        self.publish = publish
        self.battery = 100.0
        self.last_tick = None
        self.origin = "base"
        self.dist_before = 0
        self.phase = "idle"
        self.task = self.target = ""
        self.pending = []
        self.schedule_at = ""
        self.room = ""
        self.frames = []
        self.index = 0
        self.seen = set()
        self.log = []
        self.last_beat = -100
        self.ready = False
        self.since = 0

    def record(self, text):
        self.log.append(time.strftime("%H:%M:%S") + "  " + text)
        self.log = self.log[-12:]
        print(self.log[-1], flush=True)

    def move(self, phase, now):
        self.phase, self.since = phase, now
        self.last_beat = -100

    def event(self, status, **extra):
        self.publish(
            EVENT,
            dict(
                device_id="car01",
                task_id=self.task,
                target=self.target,
                status=status,
                timestamp=stamp(),
                **extra,
            ),
        )
        self.record("↑ " + status)

    def receive(self, msg, now):
        if not isinstance(msg, dict):
            return
        op, tid, binid = (msg.get(k) for k in ("command", "task_id", "target"))
        if op == "schedule":
            at = msg.get("timestamp")
            stops = msg.get("stops")
            if isinstance(at, str) and at > self.schedule_at and isinstance(stops, list):
                self.schedule_at = at
                self.pending = [
                    (stop.get("room") or TARGET[stop["target"]])
                    for stop in stops if isinstance(stop, dict)
                    and stop.get("target") in tuple(TARGET)
                    and stop.get("room") in (None, *ROOMS)
                ]
            return
        if (
            not isinstance(tid, str)
            or not tid
            or not isinstance(binid, str)
            or binid not in TARGET
        ):
            return
        if op in ("collect", DIRECTION[binid]):
            if self.phase not in ("idle", "done") or tid in self.seen:
                return
            room = msg.get("room", TARGET[binid])
            if room not in ROOMS or not valid_expiry(msg, 35):
                return
            self.room = room
            self.pending = []
            self.seen.add(tid)
            self.task, self.target = tid, binid
            self.index = 0
            self.frames = []
            self.log = []
            self.record("↓ " + op + " · " + binid + " → " + room)
            self.move("drive", now)
            self.event("accepted")
            try:
                self.frames = trajectory(self.origin, room)
                self.delivery = trajectory(room, "out")
                self.trip_length = self.frames[-1]["dist"]
                self.dist_before = 0
            except Exception as e:
                self.fail("navigation: " + str(e), now)
                return
            self.since = now
            self.event("in_progress")
        elif (tid, binid) == (self.task, self.target) and self.phase == "wait":
            if (op == "depart" or (op == "center" and valid_expiry(msg, 610))) and now - self.since < 45:
                self.record("↓ " + op + " · 倒桶完成")
                self.move("dumped", now)
            elif op == "abort":
                self.record("↓ abort · 倒桶失敗")
                self.move("failed", now)

        elif (tid, binid) == (self.task, self.target) and self.phase == "unload":
            if op == "unload_complete":
                self.record("↓ unload_complete · 草坪卸貨完成")
                self.origin = "out"
                self.move("done", now)
            elif op == "unload_failed":
                self.record("↓ unload_failed · " + str(msg.get("reason", "卸貨失敗")))
                self.move("failed", now)

    def fail(self, reason, now):
        self.move("failed", now)
        self.record(reason)
        if self.ready:
            self.event("failed", reason=reason)

    @property
    def charging(self):
        return self.phase in ("idle", "done") and self.battery < 100

    def advance(self, dt):
        previous = self.frames[self.index]["dist"]
        self.index = min(len(self.frames) - 1, int(dt * FPS))
        meters = self.frames[self.index]["dist"] - previous
        self.battery = max(0, self.battery - meters * COST_PER_METER)

    def tick(self, now):
        if not self.ready:
            return
        if self.charging and self.last_tick is not None:
            self.battery = min(100, self.battery + (now - self.last_tick) * CHARGE_PER_SECOND)
        self.last_tick = now
        dt = now - self.since
        if self.phase == "drive":
            self.advance(dt)
            if self.index == len(self.frames) - 1:
                self.move("settle", now)
        elif self.phase == "settle" and dt >= 0.8:
            self.event("docked")
            self.move("wait", now)
        elif self.phase == "wait" and dt >= 45:
            self.fail("dump_timeout", now)
        elif self.phase == "dumped" and dt >= 1.6:
            self.frames = self.delivery
            total = self.dist_before + self.trip_length
            self.dist_before = total
            self.index = 0
            self.move("back", now)
        elif self.phase == "back":
            self.advance(dt)
            if self.index == len(self.frames) - 1:
                self.move("unload", now)
                self.event("center_arrived", location="out")
                self.record("草坪大垃圾桶卸貨")
        elif self.phase == "unload" and dt >= 45:
            # Cloud owns the 30 s hardware deadline. Never infer success locally.
            self.record("未收到卸貨結果，請檢查雲端任務")
            self.move("failed", now)
        if now - self.last_beat >= 7:
            idle = self.phase in ("idle", "done")
            self.publish(
                STATUS,
                dict(
                    device_id="car01",
                    viewer="home",
                    battery_level=round(self.battery, 1),
                    charging=self.charging,
                    location=self.origin if idle else ("out" if self.phase == "unload" else self.room),
                    status="idle" if idle else self.phase,
                    task_id=None if idle else self.task,
                    timestamp=stamp(),
                ),
            )
            self.last_beat = now

    def state(self):
        return dict(
            phase=self.phase,
            task=self.task,
            target=self.target,
            battery_level=round(self.battery, 1),
            charging=self.charging,
            pending=self.pending,
            room=self.room,
            index=self.index,
            online=self.ready,
            log=self.log,
            origin=self.origin,
            frame=(
                dict(
                    self.frames[self.index],
                    dist=self.frames[self.index]["dist"] + self.dist_before,
                )
                if self.frames
                else None
            ),
        )


def connect(args, inbox):
    import paho.mqtt.client as mqtt

    c = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2, client_id="car01", protocol=mqtt.MQTTv311
    )
    c.tls_set(
        ca_certs=str(args.keys / "AmazonRootCA1.pem"),
        certfile=str(args.keys / "device.crt"),
        keyfile=str(args.keys / "private.key"),
    )

    def connected(client, userdata, flags, reason, properties):
        if reason.is_failure:
            inbox.put(("offline", str(reason)))
        else:
            client.subscribe(COMMAND, qos=1)

    def subscribed(client, userdata, mid, codes, props):
        ok = bool(codes) and all(not n.is_failure for n in codes)
        inbox.put(("online" if ok else "offline", "MQTT SUBACK " + str(codes)))

    def message(client, userdata, m):
        if m.topic != COMMAND or m.retain:
            return
        try:
            inbox.put(("cmd", json.loads(m.payload)))
        except (ValueError, UnicodeError):
            pass

    c.on_connect = connected
    c.on_subscribe = subscribed
    c.on_message = message
    c.on_disconnect = lambda *_: inbox.put(("offline", "MQTT disconnected"))
    c.connect(args.endpoint, 8883, 30)
    c.loop_start()

    def publish(topic, data):
        info = c.publish(topic, json.dumps(data), qos=1, retain=False)
        info.wait_for_publish(timeout=3)
        if not info.is_published():
            raise RuntimeError("PUBACK timeout")

    return c, publish


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--live", action="store_true")
    p.add_argument("--keys", type=Path, default=Path.home() / ".smartwaste-car")
    p.add_argument(
        "--endpoint", default="a1rn8zirl6fhth-ats.iot.ap-southeast-2.amazonaws.com"
    )
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()
    inbox = queue.Queue()
    if args.live:
        for name in ("device.crt", "private.key", "AmazonRootCA1.pem"):
            if not (args.keys / name).is_file():
                p.error(f"Missing {args.keys / name}. See README.md section 4 (car01).")
    if args.live and not shutil.which("node"):
        p.error("Install Node.js 20+ before starting live mode.")
    url = f"http://127.0.0.1:{args.port}"
    state = {"live": args.live}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("Host") not in (url[7:], f"localhost:{args.port}"):
                return self.send_error(403)
            mime = "application/json"
            if self.path == "/":
                data = (
                    (ROOT / "web/index.html")
                    .read_bytes()
                    .replace(b"<html ", b"<html data-server ", 1)
                )
                mime = "text/html; charset=utf-8"
            elif self.path == "/state":
                data = json.dumps(state).encode()
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    if args.live:
        client, pub = connect(args, inbox)
        car = Vehicle(pub)
        state = dict(live=True, **car.state())
    print(url, flush=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if not args.no_browser:
        webbrowser.open(url)
    try:
        while True:
            if args.live:
                try:
                    while not inbox.empty():
                        kind, value = inbox.get()
                        if kind == "cmd":
                            if car.ready:
                                car.receive(value, time.monotonic())
                        else:
                            car.ready = kind == "online"
                            car.record(value.split(" [")[0])
                            car.last_beat = -100
                            if not car.ready and car.phase not in (
                                "idle",
                                "done",
                                "failed",
                            ):
                                car.move("failed", time.monotonic())
                    car.tick(time.monotonic())
                except Exception as e:
                    car.record("連線異常 " + str(e))
                    car.move("failed", time.monotonic())
                    car.ready = False
                state = dict(live=True, **car.state())
            time.sleep(0.02)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        if args.live:
            client.disconnect()
            client.loop_stop()


if __name__ == "__main__":
    main()
