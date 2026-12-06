"""Diagnostic: verify the MQTT/TLS connection to AWS IoT Core for one device.

Checks that the certificate files exist, connects to the endpoint, publishes
one message to the device's own reading topic and reports the result. Use it
to debug connection problems before running the full simulator.

Run (from the simulator directory):
    IOT_ENDPOINT=<endpoint> python test_connect.py [--device dev-01]
"""

import argparse
import os
import sys
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt

from simulator import find_cert_file

PORT = 8883
TOPIC_TEMPLATE = "device/{device_id}/reading"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="dev-01", help="Device id to test")
    args = parser.parse_args()

    endpoint = os.environ.get("IOT_ENDPOINT", "")
    if not endpoint:
        print("ERROR: IOT_ENDPOINT is not set (see terraform -chdir=iac output iot_endpoint).")
        sys.exit(1)

    certs_dir = Path(__file__).parent / "certs" / args.device
    print(f"Endpoint: {endpoint}:{PORT}")
    print(f"Certs dir: {certs_dir}")
    try:
        root_ca = find_cert_file(certs_dir, "ca")
        cert_file = find_cert_file(certs_dir, "cert")
        key_file = find_cert_file(certs_dir, "key")
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}")
        print("Certs are written by Terraform into simulator/certs/<device_id>/.")
        sys.exit(1)
    print(f"CA:   {root_ca.name}")
    print(f"Cert: {cert_file.name}")
    print(f"Key:  {key_file.name}")

    topic = TOPIC_TEMPLATE.format(device_id=args.device)
    connected = threading.Event()
    published = threading.Event()
    connect_code = []

    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=args.device,
        )
    else:
        client = mqtt.Client(client_id=args.device)

    client.tls_set(
        ca_certs=str(root_ca),
        certfile=str(cert_file),
        keyfile=str(key_file),
    )

    def on_connect(c, userdata, flags, rc, *args):
        code = getattr(rc, "value", rc)
        connect_code.append(code)
        if code == 0:
            connected.set()

    def on_publish(c, userdata, mid, *args):
        published.set()

    client.on_connect = on_connect
    client.on_publish = on_publish

    print(f"Connecting as client '{args.device}'...")
    client.connect(endpoint, port=PORT, keepalive=30)
    client.loop_start()
    time.sleep(3)

    if not connected.is_set():
        print(f"FAIL: connection refused (code={connect_code}). Check the certificate")
        print("is active and the IoT policy allows iot:Connect for this client id.")
        client.loop_stop()
        sys.exit(1)
    print("OK: connected.")

    payload = f'{{"test": "{args.device}", "time": "{time.strftime("%H:%M:%S")}"}}'
    client.publish(topic, payload, qos=1)
    time.sleep(2)
    print(f"{'OK' if published.is_set() else 'FAIL'}: publish to '{topic}'.")

    client.loop_stop()
    client.disconnect()
    sys.exit(0 if published.is_set() else 1)


if __name__ == "__main__":
    main()
