"""Simulator: replay the SKAB dataset as virtual devices over MQTT.

Each virtual device (devices.yaml) reads its assigned CSV, wraps every row as
a reading JSON and publishes it to AWS IoT Core over MQTT with TLS and the
device's X.509 certificate. When a file is exhausted it restarts from the
top (demo mode). paho-mqtt's network loop reconnects automatically after a
connection loss.

Run:
    python simulator.py --config devices.yaml
    python simulator.py --dry-run   # local check without contacting AWS

Certificate files are resolved from certs/<device_id>/, matching the names
written by Terraform (iac/modules/iot): certificate.pem.crt,
private.pem.key, AmazonRootCA1.pem. The AWS console download names
(device.pem.crt, root-CA.crt) are accepted as fallbacks.
"""

import argparse
import csv
import json
import logging
import os
import ssl
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
import yaml

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(threadName)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("simulator")

# The 8 standard sensor channels
REQUIRED_CHANNELS = [
    "Accelerometer1RMS",
    "Accelerometer2RMS",
    "Current",
    "Pressure",
    "Temperature",
    "Thermocouple",
    "Voltage",
    "RateRMS",
]

# SKAB CSV column -> standard channel name
CSV_COLUMN_MAPPING = {
    "Accelerometer1RMS": "Accelerometer1RMS",
    "Accelerometer2RMS": "Accelerometer2RMS",
    "Current": "Current",
    "Pressure": "Pressure",
    "Temperature": "Temperature",
    "Thermocouple": "Thermocouple",
    "Voltage": "Voltage",
    "Volume Flow RateRMS": "RateRMS",
    "RateRMS": "RateRMS",
}

# Timestamps and labels are metadata, never part of the metrics payload
SKIP_COLUMNS = {"datetime", "anomaly", "changepoint"}

# Certificate file names: primary = Terraform output, fallback = AWS console
CERT_FILES = {
    "cert": ("certificate.pem.crt", "device.pem.crt"),
    "key": ("private.pem.key",),
    "ca": ("AmazonRootCA1.pem", "root-CA.crt"),
}


def load_config(path: str) -> dict:
    """Load the devices.yaml configuration file.

    Parameters
    ----------
    path : str
        Path to the YAML file; relative paths also resolve against the
        directory holding this script.

    Returns
    -------
    dict
        The parsed configuration.

    """
    config_file = Path(path)
    if not config_file.is_absolute() and not config_file.exists():
        candidate = Path(__file__).parent / path
        if candidate.exists():
            config_file = candidate
    with open(config_file, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_env_defaults(path: Path) -> None:
    """Load KEY=VALUE pairs from a .env file into os.environ when unset.

    Existing environment variables win, so CI or a shell export always takes
    precedence over the file.

    Parameters
    ----------
    path : Path
        The .env file; a missing file is ignored.

    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def select_devices(devices: dict, selector: str) -> dict:
    if not selector or selector.strip().lower() == "all":
        return dict(devices)
    wanted = [item.strip() for item in selector.split(",") if item.strip()]
    unknown = [device_id for device_id in wanted if device_id not in devices]
    if unknown:
        raise KeyError(f"Unknown device ids: {unknown}")
    return {device_id: devices[device_id] for device_id in wanted}


def resolve_data_path(file_rel: str) -> Path:
    candidates = [
        Path(file_rel),
        Path("data/SKAB") / file_rel,
        Path("../data/SKAB") / file_rel,
        Path(__file__).resolve().parent.parent / "data" / "SKAB" / file_rel,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()
    raise FileNotFoundError(f"Data file not found: {file_rel}")


def find_cert_file(certs_dir: Path, kind: str) -> Path:
    """Return the first existing certificate file for a kind.

    Parameters
    ----------
    certs_dir : Path
        Device certificate directory (``certs/<device_id>``).
    kind : str
        One of ``cert``, ``key``, ``ca``.

    Returns
    -------
    Path
        The existing certificate file.

    Raises
    ------
    FileNotFoundError
        When none of the known file names is present.

    """
    for name in CERT_FILES[kind]:
        candidate = certs_dir / name
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        f"Missing {kind} file in {certs_dir}; expected one of {CERT_FILES[kind]}"
    )


def create_mqtt_client(device_id: str, endpoint: str, port: int, certs_dir: Path) -> mqtt.Client:
    """Build an MQTT client authenticated by the device's X.509 certificate.

    Parameters
    ----------
    device_id : str
        MQTT client id; must match the IoT thing name enforced by the policy.
    endpoint : str
        AWS IoT Core data endpoint.
    port : int
        TLS port (8883).
    certs_dir : Path
        Directory holding this device's certificate files.

    Returns
    -------
    mqtt.Client
        Connected client with its network loop running.

    """
    # Compatible with both paho-mqtt 1.x and 2.x
    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=device_id,
        )
    else:
        client = mqtt.Client(client_id=device_id)

    client.tls_set(
        ca_certs=str(find_cert_file(certs_dir, "ca")),
        certfile=str(find_cert_file(certs_dir, "cert")),
        keyfile=str(find_cert_file(certs_dir, "key")),
        tls_version=ssl.PROTOCOL_TLSv1_2,
    )

    def on_connect(c, userdata, flags, rc, *args):
        # rc is an int on callback API v1, a ReasonCode on v2
        code = getattr(rc, "value", rc)
        if code == 0:
            logger.info("MQTT connection established")
        else:
            logger.error("MQTT connection refused, code %s", code)

    def on_disconnect(c, userdata, *args):
        # paho-mqtt keeps retrying while the network loop runs
        logger.warning("MQTT connection lost; the client will retry...")

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect

    logger.info("Connecting to %s:%d ...", endpoint, port)
    client.connect(endpoint, port=port, keepalive=60)
    client.loop_start()
    return client


def build_reading_payload(
    device_id: str,
    row: dict,
    selected_channels,
    include_sent_at: bool = True,
) -> dict:
    """Convert one CSV row into the standard reading JSON payload.

    Parameters
    ----------
    device_id : str
        Source device id.
    row : dict
        One CSV row (semicolon-separated file parsed by DictReader).
    selected_channels : "all" or list of str
        Channel filter from the device configuration.
    include_sent_at : bool, optional
        When True (default), add a ``sent_at`` timestamp in UTC ISO-8601 with
        millisecond precision. Unlike ``ts`` it is meant for latency
        measurements, so it keeps sub-second precision.

    Returns
    -------
    dict
        ``{"device_id": ..., "ts": ..., "metrics": {...}}`` plus ``sent_at``
        when requested, with ``ts`` in UTC ISO-8601 Z format and wall-clock
        time so replayed data stays inside the dashboard's recent-data window.

    """
    metrics = {}
    for csv_col, val_str in row.items():
        if csv_col in SKIP_COLUMNS or not val_str:
            continue
        mapped_name = CSV_COLUMN_MAPPING.get(csv_col, csv_col)
        if selected_channels == "all" or mapped_name in selected_channels:
            try:
                metrics[mapped_name] = float(val_str)
            except ValueError:
                continue

    payload = {
        "device_id": device_id,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "metrics": metrics,
    }
    if include_sent_at:
        payload["sent_at"] = (
            datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
                "+00:00", "Z"
            )
        )
    return payload


def run_device_simulator(
    device_id: str,
    device_cfg: dict,
    defaults: dict,
    endpoint: str,
    certs_dir: Path,
    dry_run: bool = False,
    stop_event: threading.Event = None,
    include_sent_at: bool = True,
) -> None:
    """Run one device's publish loop (call inside a dedicated thread).

    Parameters
    ----------
    device_id : str
        Device id, also used as thread and MQTT client name.
    device_cfg : dict
        Per-device config (file, offset_seconds, channels).
    defaults : dict
        Shared defaults (interval_seconds, mqtt_port, topic_template).
    endpoint : str
        AWS IoT Core endpoint (unused in dry-run).
    certs_dir : Path
        Base directory of the device certificates.
    dry_run : bool, optional
        Log payloads instead of publishing.
    stop_event : threading.Event, optional
        Set by the main thread to stop the loop gracefully.
    include_sent_at : bool, optional
        Whether to attach a ``sent_at`` timestamp to each reading.

    """
    threading.current_thread().name = device_id
    interval = device_cfg.get("interval_seconds", defaults.get("interval_seconds", 5))
    offset = device_cfg.get("offset_seconds", 0)
    channels_cfg = device_cfg.get("channels", "all")
    topic = defaults.get("topic_template", "device/{device_id}/reading").format(
        device_id=device_id
    )
    port = defaults.get("mqtt_port", 8883)

    csv_path = resolve_data_path(device_cfg["file"])
    logger.info(
        "Starting: file %s (offset=%ds, interval=%ds)", csv_path.name, offset, interval
    )

    # Staggered start so devices sharing a file do not burst together
    if offset > 0:
        if stop_event:
            if stop_event.wait(timeout=offset):
                return
        else:
            time.sleep(offset)

    client = None
    if not dry_run:
        try:
            client = create_mqtt_client(device_id, endpoint, port, certs_dir / device_id)
            time.sleep(1)  # allow the TLS handshake to finish
        except Exception:
            logger.exception("Could not initialize the MQTT client")
            return

    # Infinite replay loop (demo mode)
    cycle = 0
    while stop_event is None or not stop_event.is_set():
        cycle += 1
        logger.info("Publish cycle %d starts", cycle)
        with open(csv_path, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                if stop_event and stop_event.is_set():
                    break

                payload = build_reading_payload(
                    device_id, row, channels_cfg, include_sent_at=include_sent_at
                )
                payload_json = json.dumps(payload, ensure_ascii=False)

                if dry_run:
                    logger.info("[DRY-RUN] Topic %s -> %s", topic, payload_json)
                else:
                    try:
                        res = client.publish(topic, payload_json, qos=1)
                        if res.rc != mqtt.MQTT_ERR_SUCCESS:
                            logger.warning("Publish failed, rc=%d", res.rc)
                    except Exception:
                        logger.exception("Publish error")

                if stop_event:
                    if stop_event.wait(timeout=interval):
                        break
                else:
                    time.sleep(interval)

        logger.info("File %s fully replayed, restarting...", csv_path.name)

    if client:
        client.loop_stop()
        client.disconnect()
        logger.info("MQTT disconnected")


def main() -> None:
    # Pick up IOT_ENDPOINT / AWS_REGION from the repo's .env if not exported
    load_env_defaults(Path(__file__).resolve().parent.parent / ".env")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="devices.yaml", help="Path to devices.yaml")
    parser.add_argument(
        "--endpoint",
        default=os.environ.get("IOT_ENDPOINT", ""),
        help="AWS IoT Core endpoint (or set IOT_ENDPOINT)",
    )
    parser.add_argument(
        "--certs-dir", default="certs", help="Directory holding certs/<device_id>/"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Log payloads locally, no AWS connection"
    )
    parser.add_argument(
        "--no-sent-at",
        action="store_true",
        help="Omit the sent_at timestamp from readings (latency measurement aid)",
    )
    parser.add_argument(
        "--devices",
        default="",
        help="Comma-separated device ids to run (default: all in config)",
    )
    parser.add_argument(
        "--duration",
        type=int,
        default=0,
        help="Stop automatically after N seconds (default: 0 = run forever)",
    )
    args = parser.parse_args()

    if args.duration < 0:
        parser.error("--duration must be >= 0")

    config = load_config(args.config)
    devices = config.get("devices", {})
    defaults = config.get("defaults", {})

    try:
        devices = select_devices(devices, args.devices)
    except KeyError as exc:
        parser.error(str(exc))

    if not args.dry_run and not args.endpoint:
        logger.error(
            "IOT_ENDPOINT is not set. Pass --endpoint or export IOT_ENDPOINT "
            "(see terraform -chdir=iac output iot_endpoint)."
        )
        logger.info("Tip: run with --dry-run to verify data generation locally first.")
        sys.exit(1)

    certs_dir = Path(args.certs_dir)
    if not certs_dir.is_absolute():
        candidate = Path(__file__).parent / args.certs_dir
        if candidate.exists():
            certs_dir = candidate

    logger.info("Starting the simulator with %d virtual devices...", len(devices))
    stop_event = threading.Event()
    threads = []

    for dev_id, dev_cfg in devices.items():
        t = threading.Thread(
            target=run_device_simulator,
            args=(
                dev_id,
                dev_cfg,
                defaults,
                args.endpoint,
                certs_dir,
                args.dry_run,
                stop_event,
                not args.no_sent_at,
            ),
            name=dev_id,
            daemon=True,
        )
        threads.append(t)
        t.start()

    started_at = time.monotonic()
    try:
        while True:
            if args.duration > 0 and time.monotonic() - started_at >= args.duration:
                logger.info("Duration of %ds reached, stopping...", args.duration)
                break
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Stop signal received (Ctrl+C), shutting down devices...")

    stop_event.set()
    for t in threads:
        t.join(timeout=2)
    logger.info("Simulator stopped safely.")


if __name__ == "__main__":
    main()
