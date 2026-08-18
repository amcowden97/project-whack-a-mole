import argparse
import json
import signal
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import urlopen


def fetch_json(url: str) -> dict:
    with urlopen(url, timeout=10) as response:
        if response.status != 200:
            raise RuntimeError(f"{url} returned HTTP {response.status}")
        return json.loads(response.read())


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor a Whack-a-Mole production deployment continuously")
    parser.add_argument("base_url", help="Public HTTPS origin, for example https://home.example.net")
    parser.add_argument("--duration-hours", type=float, default=24)
    parser.add_argument("--interval-seconds", type=int, default=60)
    parser.add_argument("--output", type=Path, default=Path("soak-results.jsonl"))
    arguments = parser.parse_args()
    if not arguments.base_url.startswith("https://"):
        parser.error("base_url must use HTTPS")
    if arguments.duration_hours <= 0 or arguments.interval_seconds <= 0:
        parser.error("duration and interval must be greater than zero")

    stopping = False

    def stop(_signum: int, _frame: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    started = datetime.now(timezone.utc)
    deadline = started + timedelta(hours=arguments.duration_hours)
    samples = failures = 0
    base = arguments.base_url.rstrip("/")
    with arguments.output.open("a", encoding="utf-8") as output:
        while not stopping and datetime.now(timezone.utc) < deadline:
            timestamp = datetime.now(timezone.utc)
            sample: dict = {"timestamp": timestamp.isoformat(), "ok": False}
            try:
                health = fetch_json(f"{base}/health")
                readiness = fetch_json(f"{base}/ready")
                if health.get("status") != "healthy":
                    raise RuntimeError(f"health status is {health.get('status')}")
                if readiness.get("status") != "ready":
                    raise RuntimeError(f"readiness status is {readiness.get('status')}")
                sample.update({
                    "ok": True, "version": health.get("version"),
                    "scheduler": health.get("scheduler"), "database": health.get("database"),
                })
            except Exception as exc:
                failures += 1
                sample["error"] = f"{type(exc).__name__}: {exc}"
            samples += 1
            output.write(json.dumps(sample, separators=(",", ":")) + "\n")
            output.flush()
            if not stopping:
                time.sleep(min(arguments.interval_seconds, max(0, (deadline - datetime.now(timezone.utc)).total_seconds())))
    summary = {
        "started_at": started.isoformat(), "ended_at": datetime.now(timezone.utc).isoformat(),
        "samples": samples, "failures": failures, "interrupted": stopping,
    }
    print(json.dumps(summary, indent=2))
    raise SystemExit(0 if failures == 0 and not stopping and samples > 0 else 1)


if __name__ == "__main__":
    main()
