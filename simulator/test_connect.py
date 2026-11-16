"""Script kiem tra chan doan ket noi AWS IoT Core (test_connect.py)
Chay: python test_connect.py
"""

import os
import ssl
import sys
import time
from pathlib import Path
import paho.mqtt.client as mqtt

ENDPOINT = os.environ.get("IOT_ENDPOINT", "a1mprrejwvzzhn-ats.iot.ap-southeast-2.amazonaws.com")
PORT = 8883

CERTS_DIR = Path(__file__).parent / "certs" / "dev-01"
ROOT_CA = CERTS_DIR / "root-CA.crt"
CERT_FILE = CERTS_DIR / "device.pem.crt"
KEY_FILE = CERTS_DIR / "private.pem.key"

print("=" * 60)
print("KIEM TRA CHAN DOAN KET NOI AWS IOT CORE")
print("=" * 60)
print(f"Endpoint: {ENDPOINT}")
print(f"Root CA : {ROOT_CA} (Ton tai: {ROOT_CA.exists()})")
print(f"Cert    : {CERT_FILE} (Ton tai: {CERT_FILE.exists()})")
print(f"Key     : {KEY_FILE} (Ton tai: {KEY_FILE.exists()})")
print("-" * 60)

if not (ROOT_CA.exists() and CERT_FILE.exists() and KEY_FILE.exists()):
    print("LOI: Thieu file cert hoac key!")
    sys.exit(1)

def run_test(client_id: str, topic: str):
    print(f"\nDang thu ket noi voi:")
    print(f"  - Client ID: '{client_id}'")
    print(f"  - Topic    : '{topic}'")

    connected = False
    disconnect_reason = None

    client = mqtt.Client(client_id=client_id)
    client.tls_set(
        ca_certs=str(ROOT_CA),
        certfile=str(CERT_FILE),
        keyfile=str(KEY_FILE),
        tls_version=ssl.PROTOCOL_TLSv1_2,
    )

    def on_connect(c, userdata, flags, rc):
        nonlocal connected
        if rc == 0:
            connected = True
            print("  --> [THANH CONG] Ket noi MQTT thanh cong (rc=0)!")
        else:
            print(f"  --> [THAT BAI] Broker tu choi ket noi voi ma loi rc={rc}")

    def on_disconnect(c, userdata, rc):
        nonlocal disconnect_reason
        disconnect_reason = rc
        if rc != 0:
            print(f"  --> [CANH BAO] Bi ngat ket noi (rc={rc})")

    def on_publish(c, userdata, mid):
        print(f"  --> [THANH CONG] Da publish ban tin len topic '{topic}'!")

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_publish = on_publish

    try:
        client.connect(ENDPOINT, port=PORT, keepalive=30)
        client.loop_start()
        time.sleep(3)

        if connected:
            payload = '{"test": "hello from test script", "time": "%s"}' % time.ctime()
            res = client.publish(topic, payload, qos=1)
            time.sleep(2)
        else:
            print("  --> [KET QUA] Khong the duy tri ket noi (bi AWS ngat ngay lap tuc).")

        client.loop_stop()
        client.disconnect()
    except Exception as e:
        print(f"  --> [NGOAI LE]: {e}")

# Thu nghiem 1: Thiet lap mac dinh cua AWS Quick Connect (chac chan dung neu cert hop le)
print("\n[THU NGHIEM 1] Dung Client ID va Topic mac dinh cua goi Quick Connect:")
run_test(client_id="basicPubSub", topic="sdk/test/python")

# Thu nghiem 2: Thiet lap cua du an ta (dev-01 + device/dev-01/reading)
print("\n[THU NGHIEM 2] Dung Client ID va Topic cua du an:")
run_test(client_id="dev-01", topic="device/dev-01/reading")

print("\n" + "=" * 60)
print("HOAN TAT CHAN DOAN.")
print("=" * 60)
