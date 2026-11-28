"""
GÖK SENSORLAB - Backend API & Server Tests
Verifies FastAPI routing, simulation endpoints, zero tare, and telemetry health.
"""

import unittest
from fastapi.testclient import TestClient
from backend.main import app

class TestBackendAPI(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_status_endpoint(self):
        response = self.client.get("/api/system/status")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ONLINE")
        self.assertIn("system_info", data)
        self.assertIn("hall_source", data)
        self.assertIn("piezo_source", data)

    def test_hardware_endpoints(self):
        r_ports = self.client.get("/api/hardware/ports")
        self.assertEqual(r_ports.status_code, 200)
        self.assertIn("ports", r_ports.json())

        r_ni = self.client.get("/api/hardware/ni-daq")
        self.assertEqual(r_ni.status_code, 200)
        self.assertIn("devices", r_ni.json())

    def test_simulator_toggle_and_triggers(self):
        # Turn simulator on
        r_on = self.client.post("/api/simulator/toggle", json={
            "enabled": True,
            "simulate_hall": True,
            "simulate_piezo": True,
            "hall_rate_hz": 100,
            "piezo_rate_hz": 500
        })
        self.assertEqual(r_on.status_code, 200)
        self.assertTrue(r_on.json()["success"])

        # Trigger shocks
        r_shock = self.client.post("/api/simulator/trigger", json={
            "event_type": "mechanical_shock",
            "amplitude": 3.2
        })
        self.assertEqual(r_shock.status_code, 200)

        # Trigger magnet pulse
        r_mag = self.client.post("/api/simulator/trigger", json={
            "event_type": "magnetic_pulse",
            "amplitude": 15.0
        })
        self.assertEqual(r_mag.status_code, 200)

        # Turn simulator off
        r_off = self.client.post("/api/simulator/toggle", json={"enabled": False})
        self.assertEqual(r_off.status_code, 200)

    def test_hall_zero_tare(self):
        r = self.client.post("/api/hall/zero")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["success"])

    def test_recording_lifecycle(self):
        # Start
        r_start = self.client.post("/api/recording/start", json={
            "session_name": "api_test_session",
            "notes": "Automated endpoint test"
        })
        self.assertEqual(r_start.status_code, 200)
        data_start = r_start.json()
        self.assertTrue(data_start["success"])

        # Stop
        r_stop = self.client.post("/api/recording/stop")
        self.assertEqual(r_stop.status_code, 200)
        data_stop = r_stop.json()
        self.assertTrue(data_stop["success"])

    def test_index_page(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("GOK_SENSORLAB", r.text)

    def test_websocket_stream_and_keepalive(self):
        with self.client.websocket_connect("/ws") as websocket:
            data = websocket.receive_json()
            self.assertEqual(data["type"], "system_greeting")
            self.assertIn("GÖK SENSORLAB", data["message"])
            websocket.send_text("ping")
            reply = websocket.receive_text()
            self.assertEqual(reply, "pong")

if __name__ == "__main__":
    unittest.main()

