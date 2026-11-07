"""Simulator phat lai dataset SKAB nhu cac thiet bi ao (FR-01).

Doc moi file CSV duoc gan cho mot thiet bi (devices.yaml), dong goi tung dong
thanh reading JSON va publish len AWS IoT Core qua MQTT + TLS (port 8883).

Cach chay:
    python simulator.py --config devices.yaml
"""

import argparse
import json
import time

import yaml

# TODO (FR-01):
#   1. Tai devices.yaml: anh xa device_id -> file CSV (data/SKAB/...),
#      chu ky phat, danh sach kenh cam bien (mac dinh du 8 kenh).
#   2. Ket noi MQTT: paho-mqtt, TLS + chung chi X.509 tu simulator/certs/<device>/,
#      endpoint lay tu bien moi truong IOT_ENDPOINT.
#   3. Voi moi thiet bi, doc file CSV theo trinh tu thoi gian:
#        reading = {"device_id": ..., "ts": <iso>, "metrics": {8 kenh}}
#        publish len topic "device/{id}/reading"
#        sleep den moc thoi gian cua dong ke tiep (SIM_INTERVAL).
#   4. File het -> lap lai tu dau (che do demo); mat ket noi -> tu ket noi lai.
# NFR-02: ho tro it nhat 10 thiet bi ao, moi thiet bi 1 reading / 5 giay.

CHANNELS = [
    "Accelerometer1RMS",
    "Accelerometer2RMS",
    "Current",
    "Pressure",
    "Temperature",
    "Thermocouple",
    "Voltage",
    "RateRMS",
]


def load_config(path: str) -> dict:
    """Doc cau hinh devices.yaml."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="devices.yaml")
    args = parser.parse_args()

    config = load_config(args.config)
    print(json.dumps(config, indent=2, ensure_ascii=False))
    # TODO: nap du lieu va bat dau vong lap phat cho tung thiet bi (chay song song)


if __name__ == "__main__":
    main()
