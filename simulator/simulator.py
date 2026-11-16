"""Simulator phat lai dataset SKAB nhu cac thiet bi ao (FR-01).

Doc moi file CSV duoc gan cho mot thiet bi (devices.yaml), dong goi tung dong
thanh reading JSON va publish len AWS IoT Core qua MQTT + TLS (port 8883).

Cach chay:
    python simulator.py --config devices.yaml
    python simulator.py --dry-run   # chay thu cuc bo khong can ket noi AWS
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

# 8 kenh chuan cua he thong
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

# Anh xa ten cot tu file CSV SKAB sang ten kenh tieu chuan
CSV_COLUMN_MAPPING = {
    "Accelerometer1RMS": "Accelerometer1RMS",
    "Accelerometer2RMS": "Accelerometer2RMS",
    "Current": "Current",
    "Pressure": "Pressure",
    "Temperature": "Temperature",
    "Thermocouple": "Thermocouple",
    "Voltage": "Voltage",
    "Volume Flow RateRMS": "RateRMS",  # SKAB dat ten la Volume Flow RateRMS
    "RateRMS": "RateRMS",
}

SKIP_COLUMNS = {"datetime", "anomaly", "changepoint"}


def load_config(path: str) -> dict:
    """Doc cau hinh devices.yaml."""
    config_file = Path(path)
    if not config_file.is_absolute():
        # Neu truyen duong dan tuong doi, tim tai thu muc hien tai hoac ngang cap file nay
        if not config_file.exists():
            candidate = Path(__file__).parent / path
            if candidate.exists():
                config_file = candidate
    with open(config_file, encoding="utf-8") as f:
        return yaml.safe_load(f)


def resolve_data_path(file_rel: str) -> Path:
    """Xac dinh duong dan tuyet doi den file CSV SKAB."""
    candidates = [
        Path(file_rel),
        Path("data/SKAB") / file_rel,
        Path("../data/SKAB") / file_rel,
        Path(__file__).resolve().parent.parent / "data" / "SKAB" / file_rel,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()
    raise FileNotFoundError(f"Khong tim thay file du lieu: {file_rel}")


def create_mqtt_client(
    device_id: str,
    endpoint: str,
    port: int,
    certs_dir: Path,
) -> mqtt.Client:
    """Khoi tao MQTT client voi chung chi TLS X.509."""
    # Tuong thich ca paho-mqtt v1 va v2
    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=device_id,
        )
    else:
        client = mqtt.Client(client_id=device_id)

    cert_path = certs_dir / device_id
    root_ca = cert_path / "root-CA.crt"
    cert_file = cert_path / "device.pem.crt"
    key_file = cert_path / "private.pem.key"

    if not (root_ca.exists() and cert_file.exists() and key_file.exists()):
        raise FileNotFoundError(
            f"Thieu chung chi cho {device_id} tai {cert_path}. "
            "Can co root-CA.crt, device.pem.crt, private.pem.key"
        )

    client.tls_set(
        ca_certs=str(root_ca),
        certfile=str(cert_file),
        keyfile=str(key_file),
        tls_version=ssl.PROTOCOL_TLSv1_2,
    )

    def on_connect(c, userdata, flags, rc, *args):
        # Xu ly ca v1 (rc la int) va v2 (rc co the la ReasonCode)
        code = getattr(rc, "value", rc)
        if code == 0:
            logger.info("Ket noi MQTT thanh cong")
        else:
            logger.error("Ket noi MQTT that bai: ma loi %s", code)

    def on_disconnect(c, userdata, *args):
        logger.warning("Mat ket noi MQTT, se tu dong thu lai...")

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect

    logger.info("Dang ket noi den %s:%d ...", endpoint, port)
    client.connect(endpoint, port=port, keepalive=60)
    client.loop_start()
    return client


def build_reading_payload(device_id: str, row: dict, selected_channels: list) -> dict:
    """Chuyen mot dong CSV thanh reading JSON dung format chuan."""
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

    return {
        "device_id": device_id,
        "ts": datetime.now(timezone.utc).isoformat(),
        "metrics": metrics,
    }


def run_device_simulator(
    device_id: str,
    device_cfg: dict,
    defaults: dict,
    endpoint: str,
    certs_dir: Path,
    dry_run: bool = False,
    stop_event: threading.Event = None,
):
    """Thread vong lap phat du lieu cua mot thiet bi ao."""
    threading.current_thread().name = device_id
    interval = device_cfg.get("interval_seconds", defaults.get("interval_seconds", 5))
    offset = device_cfg.get("offset_seconds", 0)
    channels_cfg = device_cfg.get("channels", "all")
    topic = defaults.get("topic_template", "device/{device_id}/reading").format(
        device_id=device_id
    )
    port = defaults.get("mqtt_port", 8883)

    csv_path = resolve_data_path(device_cfg["file"])
    logger.info("Khoi dong: doc file %s (offset=%ds, chu ky=%ds)", csv_path.name, offset, interval)

    if offset > 0:
        time.sleep(offset)

    client = None
    if not dry_run:
        try:
            client = create_mqtt_client(device_id, endpoint, port, certs_dir)
            time.sleep(1)  # doi broker handshake
        except Exception as e:
            logger.error("Khong the khoi tao MQTT client: %s", e)
            return

    # Vong lap phat du lieu vo han (demo mode)
    cycle = 0
    while stop_event is None or not stop_event.is_set():
        cycle += 1
        logger.info("Bat dau chu ky phat thu %d", cycle)
        with open(csv_path, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                if stop_event and stop_event.is_set():
                    break

                payload = build_reading_payload(device_id, row, channels_cfg)
                payload_json = json.dumps(payload, ensure_ascii=False)

                if dry_run:
                    logger.info("[DRY-RUN] Topic %s -> %s", topic, payload_json)
                else:
                    try:
                        res = client.publish(topic, payload_json, qos=1)
                        if res.rc != mqtt.MQTT_ERR_SUCCESS:
                            logger.warning("Loi publish rc=%d", res.rc)
                    except Exception as ex:
                        logger.error("Loi khi publish: %s", ex)

                # Cho den reading tiep theo
                if stop_event:
                    if stop_event.wait(timeout=interval):
                        break
                else:
                    time.sleep(interval)

        logger.info("Da phat het file %s, lap lai tu dau...", csv_path.name)

    if client:
        client.loop_stop()
        client.disconnect()
        logger.info("Da ngat ket noi MQTT")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="devices.yaml", help="Duong dan file devices.yaml")
    parser.add_argument("--endpoint", default=os.environ.get("IOT_ENDPOINT", ""), help="AWS IoT Core endpoint")
    parser.add_argument("--certs-dir", default="certs", help="Thu muc chua chung chi certs/<device>/")
    parser.add_argument("--dry-run", action="store_true", help="Chay thu cuc bo, in log ra man hinh, khong ket noi AWS")
    args = parser.parse_args()

    config = load_config(args.config)
    devices = config.get("devices", {})
    defaults = config.get("defaults", {})

    endpoint = args.endpoint
    if not args.dry_run and not endpoint:
        logger.error(
            "Chua cau hinh IOT_ENDPOINT! Vui long truyen qua --endpoint hoac export bien moi truong IOT_ENDPOINT."
        )
        logger.info("Meo: ban co the chay voi co --dry-run de kiem tra sinh du lieu cuc bo truoc.")
        sys.exit(1)

    certs_dir = Path(args.certs_dir)
    if not certs_dir.is_absolute():
        candidate = Path(__file__).parent / args.certs_dir
        if candidate.exists():
            certs_dir = candidate

    logger.info("Khoi dong Simulator voi %d thiet bi ao...", len(devices))
    stop_event = threading.Event()
    threads = []

    for dev_id, dev_cfg in devices.items():
        t = threading.Thread(
            target=run_device_simulator,
            args=(dev_id, dev_cfg, defaults, endpoint, certs_dir, args.dry_run, stop_event),
            name=dev_id,
            daemon=True,
        )
        threads.append(t)
        t.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Nhan tin hieu dung (Ctrl+C), dang dung cac thiet bi...")
        stop_event.set()
        for t in threads:
            t.join(timeout=2)
        logger.info("Simulator da dung an toan.")


if __name__ == "__main__":
    main()
