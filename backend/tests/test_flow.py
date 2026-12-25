import os
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + (tmp.name + "/test.db").replace("\\", "/")
os.environ["TMS_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["TMS_POLL"] = "false"
os.environ["ENABLE_EVAL_HOOKS"] = "true"

from fastapi.testclient import TestClient
from app.main import app
from app.agent import valid_slot, language, intent
from app.database import Session, engine
from app.models import Case, Action
from app.service import import_event, turn
from app.tms import TmsError


class FlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        engine.dispose()
        tmp.cleanup()

    def make_case(self, name):
        with Session() as db:
            import_event(db, {"ndr_id": name, "awb": name, "reason_code": "ADDRESS_ISSUE"}, demo=True)
            db.commit()
        return "/api/cases/" + name

    def test_languages_and_dates(self):
        self.assertEqual(language("मुझे कल चाहिए"), "hi")
        self.assertEqual(language("நாளை மாலை"), "ta")
        self.assertEqual(language("mujhe shaam chahiye"), "hinglish")
        self.assertEqual(intent("Please switch to prepaid"), "prepaid")
        monday = date(2026, 12, 21)
        self.assertTrue(valid_slot("2026-12-24", "evening", monday))
        self.assertFalse(valid_slot("2026-12-25", "evening", monday))
        self.assertFalse(valid_slot("2026-12-27", "morning", date(2026, 12, 24)))

    def test_confirmation_and_no_duplicate(self):
        path = self.make_case("TEST-PAY")
        self.assertEqual(self.client.post(path + "/turn", json={"text": "prepaid"}).status_code, 200)
        self.assertEqual(self.client.get(path).json()["actions"], [])
        self.client.post(path + "/turn", json={"text": "YES"})
        result = self.client.get(path).json()
        self.assertEqual(result["status"], "prepaid")
        self.assertEqual(len(result["actions"]), 1)
        self.assertEqual(self.client.post(path + "/turn", json={"text": "YES"}).status_code, 409)

    def test_address_and_opt_out(self):
        path = self.make_case("TEST-ADDRESS")
        address = {"line1": "12 Example Street", "landmark": "Library", "city": "Pune", "pincode": "411001"}
        self.client.post(path + "/turn", json={"text": "address", "address": address})
        self.assertEqual(self.client.get(path).json()["pending"]["kind"], "address")
        self.client.post(path + "/turn", json={"text": "STOP"})
        result = self.client.get(path).json()
        self.assertTrue(result["opted_out"])
        self.assertEqual(result["actions"][0]["kind"], "opt-out")
        self.assertEqual(self.client.post(path + "/turn", json={"text": "hello"}).status_code, 409)

    def test_contact_suppression(self):
        # Synthetic contact used only within the test database.
        with Session() as db:
            for i in (1, 2):
                import_event(db, {"ndr_id": f"CONTACT-{i}", "awb": f"CONTACT-{i}",
                                  "customer": {"phone": "0000000000"}}, demo=True)
            db.commit()
        self.client.post("/api/cases/CONTACT-1/turn", json={"text": "STOP"})
        self.assertTrue(self.client.get("/api/cases/CONTACT-2").json()["opted_out"])
        with Session() as db:
            import_event(db, {"ndr_id": "CONTACT-3", "awb": "CONTACT-3",
                              "customer": {"phone": "0000000000"}}, demo=True)
            db.commit()
        self.assertEqual(self.client.get("/api/cases/CONTACT-3").json()["messages"], [])

    def test_takeover_and_reminder(self):
        path = self.make_case("TEST-DESK")
        self.assertEqual(self.client.post(path + "/reminder").status_code, 200)
        self.assertEqual(self.client.post(path + "/reminder").status_code, 409)
        self.assertEqual(self.client.post(path + "/desk-message", json={"text": "Hello from the desk"}).status_code, 200)
        self.client.post(path + "/takeover")
        self.assertEqual(self.client.get(path).json()["mode"], "agent")

    def test_failed_write_reuses_confirmed_key(self):
        with Session() as db:
            import_event(db, {"ndr_id": "TEST-RETRY", "awb": "TEST-RETRY"}, demo=False)
            db.commit()
        path = "/api/cases/TEST-RETRY"
        self.client.post(path + "/turn", json={"text": "prepaid"})
        self.assertEqual(self.client.post(path + "/retry-action", json={}).status_code, 409)
        with patch("app.service.tms.write", side_effect=[TmsError("temporary"), {}]) as write:
            self.client.post(path + "/turn", json={"text": "YES"})
            self.assertEqual(self.client.get(path).json()["mode"], "human")
            self.assertEqual(self.client.post(path + "/takeover", json={}).status_code, 409)
            self.assertEqual(self.client.post(path + "/retry-action", json={}).status_code, 200)
            self.assertEqual(write.call_args_list[0].args[-1], write.call_args_list[1].args[-1])
        self.assertEqual(self.client.get(path).json()["status"], "prepaid")

    def test_eval_contract_uses_request_key(self):
        from app.tms import request_key
        row = {"ndr_id": "EVAL-TEST", "awb": "EVAL-AWB", "reason_code": "COD_NOT_READY",
               "customer": {"preferred_language": "en"}}
        seen = []
        def write(*args):
            seen.append(request_key.get())
            return {}
        with patch("app.eval_hooks.tms.for_awb", return_value={"data": [row]}), \
             patch("app.service.tms.write", side_effect=write):
            start = self.client.post("/api/eval/conversations", json={"awb": "EVAL-AWB", "tms_api_key": "test-key"})
            self.assertEqual(start.status_code, 200)
            self.assertEqual(set(start.json()), {"conversation_id", "messages"})
            ident = start.json()["conversation_id"]
            path = f"/api/eval/conversations/{ident}/messages"
            self.assertEqual(self.client.post(path, json={"text": "prepaid"}).status_code, 200)
            result = self.client.post(path, json={"text": "YES"})
            self.assertEqual(set(result.json()), {"messages"})
            self.assertEqual(seen, ["test-key"])
            self.assertIsNone(request_key.get())


if __name__ == "__main__":
    unittest.main()
