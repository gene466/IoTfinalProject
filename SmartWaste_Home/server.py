"""Local viewer and optional car01 MQTT adapter. No HTTP path writes to AWS."""

import argparse, json, time, webbrowser, queue, threading
from datetime import datetime, timezone
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import subprocess, shutil

FPS = 20

ROOT = Path(__file__).resolve().parent
COMMAND = "smartwaste/car/car01/command"
STATUS = "smartwaste/car/car01/status"
EVENT = "smartwaste/tasks/events"
TARGET = {"bin01": "b1", "bin02": "b2"}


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
        self.origin = "base"
        self.dist_before = 0
        self.phase = "idle"
        self.task = self.target = ""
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
        if (
            not isinstance(tid, str)
            or not tid
            or not isinstance(binid, str)
            or binid not in TARGET
        ):
            return
        if op == "collect":
            if self.phase not in ("idle", "done") or tid in self.seen:
                return
            try:
                expires = datetime.fromisoformat(
                    msg["expires_at"].replace("Z", "+00:00")
                )
                if not 0 < (expires - utc()).total_seconds() <= 35:
                    return
            except (KeyError, ValueError, TypeError, AttributeError):
                return
            self.seen.add(tid)
            self.task, self.target = tid, binid
            self.index = 0
            self.frames = []
            self.log = []
            self.record("↓ collect · " + binid)
            self.move("drive", now)
            self.event("accepted")
            try:
                self.frames = trajectory(self.origin, TARGET[binid])
                self.delivery = trajectory(TARGET[binid], "out")
                self.trip_length = self.frames[-1]["dist"]
                self.dist_before = 0
            except Exception as e:
                self.fail("navigation: " + str(e), now)
                return
            self.since = now
            self.event("in_progress")
        elif (tid, binid) == (self.task, self.target) and self.phase == "wait":
            if op == "depart" and now - self.since < 45:
                self.record("↓ depart · 倒桶完成")
                self.move("dumped", now)
            elif op == "abort":
                self.record("↓ abort · 倒桶失敗")
                self.move("failed", now)

    def fail(self, reason, now):
        self.move("failed", now)
        self.record(reason)
        if self.ready:
            self.event("failed", reason=reason)

    def tick(self, now):
        if not self.ready:
            return
        dt = now - self.since
        if self.phase == "drive":
            self.index = min(len(self.frames) - 1, int(dt * FPS))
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
            self.index = min(len(self.frames) - 1, int(dt * FPS))
            if self.index == len(self.frames) - 1:
                self.move("unload", now)
                self.record("戶外大桶卸貨")
        elif self.phase == "unload" and dt >= 1.6:
            self.event("completed")
            self.origin = "out"
            self.move("done", now)
        if now - self.last_beat >= 7:
            idle = self.phase in ("idle", "done")
            self.publish(
                STATUS,
                dict(
                    device_id="car01",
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
