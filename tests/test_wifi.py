import io
import json
import unittest
from pathlib import Path

from ingest import extract
from wifi import classify_ip, correlate_wifi, normalize_mac


class TestWifiDhcp(unittest.TestCase):
    def test_ip_classification(self):
        self.assertEqual((classify_ip("10.0.0.5")["scope"], classify_ip("10.0.0.5")["ipClass"]), ("Private", "A"))
        self.assertEqual((classify_ip("172.16.4.1")["scope"], classify_ip("172.16.4.1")["ipClass"]), ("Private", "B"))
        self.assertEqual((classify_ip("192.168.1.2")["scope"], classify_ip("192.168.1.2")["ipClass"]), ("Private", "C"))
        self.assertEqual(classify_ip("100.64.0.1")["scope"], "CGNAT")
        self.assertEqual(classify_ip("127.0.0.1")["scope"], "Loopback")
        self.assertEqual(classify_ip("169.254.1.1")["scope"], "Link-local")
        self.assertEqual(classify_ip("8.8.8.8")["scope"], "Public")
        self.assertEqual(classify_ip("224.0.0.1")["ipClass"], "D (Multicast)")
        self.assertEqual(classify_ip("240.0.0.1")["ipClass"], "E (Reserved)")
        self.assertFalse(classify_ip("999.1.1.1")["valid"])

    def test_mac_normalization_and_randomization(self):
        normal = normalize_mac("00-1a-2b-3c-4d-5e")
        self.assertTrue(normal["valid"])
        self.assertEqual(normal["mac"], "00:1A:2B:3C:4D:5E")
        self.assertFalse(normal["randomized"])

        rand = normalize_mac("02:1a:2b:3c:4d:5e")
        self.assertTrue(rand["valid"])
        self.assertTrue(rand["randomized"])

        self.assertFalse(normalize_mac("FF:FF:FF:FF:FF:FF")["valid"])
        self.assertFalse(normalize_mac("not-a-mac")["valid"])

    def test_txt_dhcp_syslog(self):
        log = (
            "2026-12-18 20:15:00 dnsmasq-dhcp DHCPACK ip=192.168.1.44 mac=02:aa:bb:cc:dd:ee public_ip=203.0.113.5 ssid=Office-WiFi user=vikram\n"
            "2026-12-18 20:22:00 dnsmasq-dhcp DHCPACK ip=192.168.1.45 mac=00:11:22:33:44:55 public_ip=203.0.113.5 ssid=Office-WiFi\n"
        )
        res = extract("dhcp.txt", log.encode(), 330)
        self.assertEqual(len(res["events"]), 2)
        summary = correlate_wifi(res["events"])
        self.assertEqual(summary["uniqueDevices"], 2)
        self.assertEqual(len(summary["sharedPublicIps"]), 1)
        self.assertEqual(summary["randomizedMacs"], ["02:AA:BB:CC:DD:EE"])

    def test_json_dhcp(self):
        payload = json.dumps({
            "leases": [
                {
                    "leaseStart": "2026-12-18 20:00:00",
                    "leaseEnd": "2026-12-18 21:00:00",
                    "mac": "00:11:22:33:44:01",
                    "privateIp": "192.168.1.10",
                    "publicIp": "203.0.113.9",
                    "assignment": "Static",
                    "ssid": "Lab-Net",
                }
            ]
        }).encode()
        res = extract("leases.json", payload, 330)
        self.assertEqual(len(res["events"]), 1)
        self.assertEqual(res["events"][0]["wifi"]["assignment"], "Static")

    def test_500_device_synthetic_dataset(self):
        path = Path(__file__).resolve().parent.parent / "demo_jury" / "wifi_dhcp_multiple_devices.csv"
        self.assertTrue(path.is_file(), "500-device synthetic dataset missing")
        res = extract(path.name, path.read_bytes(), 330)
        self.assertGreaterEqual(len(res["events"]), 500)
        summary = correlate_wifi(res["events"])
        self.assertGreaterEqual(summary["uniqueDevices"], 500)
        self.assertGreaterEqual(len(summary["sharedPublicIps"]), 2)
        self.assertGreaterEqual(len(summary["reassignedIps"]), 1)
        self.assertGreaterEqual(len(summary["overlappingLeases"]), 1)
        self.assertGreater(len(summary["randomizedMacs"]), 100)
        self.assertGreaterEqual(len(summary["multiApDevices"]), 1)
        self.assertGreaterEqual(len(summary["gateways"]), 2)

    def test_dataset_classification_persistence(self):
        from tests.test_formats import Integration
        api = Integration()
        api.setUp()
        self.addCleanup(api.doCleanups)
        csv_bytes = (
            "Lease Start,Lease End,MAC Address,Private IP,Public IP,Assignment,SSID\n"
            "2026-12-18 20:00:00,2026-12-18 21:00:00,02:AA:BB:CC:DD:01,192.168.1.20,203.0.113.10,Dynamic,Test-WiFi\n"
        ).encode()
        c = api.post(
            "/import",
            linked="1",
            classification="SYNTHETIC",
            provenance="Generated for unit test",
            files=(io.BytesIO(csv_bytes), "wifi.csv"),
        )
        self.assertEqual(c["files"][0]["classification"], "SYNTHETIC")
        self.assertEqual(c["files"][0]["provenance"], "Generated for unit test")
        self.assertIsNotNone(c["wifiSummary"])
        self.assertEqual(c["wifiSummary"]["uniqueDevices"], 1)
