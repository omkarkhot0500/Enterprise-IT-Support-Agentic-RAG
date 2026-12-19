import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.messages import AIMessage

from app.core.config import get_settings
from app.main import app
from app.rag import tools as rag_tools
from app.rag import workflow
from app.services import audit, ticket_service


class TicketServiceAndApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmp_dir.name) / "test_audit.db")
        self.settings = get_settings()
        self._orig_db_path = self.settings.audit_db_path
        self._orig_admin_api_key = self.settings.admin_api_key
        self.settings.audit_db_path = self.db_path
        self.admin_headers = {"X-Admin-Key": "test-admin-secret"}
        self.settings.admin_api_key = self.admin_headers["X-Admin-Key"]
        audit.init_db()
        ticket_service.init_tickets_db(self.db_path)
        self.client = TestClient(app)

    def tearDown(self):
        self.settings.audit_db_path = self._orig_db_path
        self.settings.admin_api_key = self._orig_admin_api_key
        self._tmp_dir.cleanup()

    def test_tickets_table_coexists_with_unchanged_audit_table(self):
        audit.write_audit("How do I connect to VPN?", "private_kb", ["Router -> KB"])
        t = ticket_service.create_ticket(
            issue="VPN fails after gateway switch",
            category="Network",
            priority="High",
            description="Employee restarted client and tried alternate gateways without success.",
            db_path=self.db_path,
        )
        self.assertEqual(t["ticket_id"], "IT-1001")
        self.assertEqual(t["status"], "Open")
        self.assertEqual(t["created_by"], "AI Agent")

        con = sqlite3.connect(self.db_path)
        try:
            tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("query_audit", tables)
            self.assertIn("tickets", tables)
            audit_rows = con.execute("SELECT question, source_used FROM query_audit").fetchall()
            self.assertEqual(audit_rows, [("How do I connect to VPN?", "private_kb")])
        finally:
            con.close()

    def test_persistence_across_reinitialization(self):
        created = ticket_service.create_ticket(
            issue="Laptop battery swollen",
            category="Hardware",
            priority="High",
            description="Physical battery swelling requires replacement.",
            db_path=self.db_path,
        )
        # Simulate app restart re-running init_db and init_tickets_db
        audit.init_db()
        ticket_service.init_tickets_db(self.db_path)

        fetched = ticket_service.get_ticket_by_id(created["ticket_id"], db_path=self.db_path)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["ticket_id"], created["ticket_id"])
        self.assertEqual(fetched["category"], "Hardware")

    def test_ticket_management_endpoints_reject_missing_and_invalid_keys(self):
        ticket_service.create_ticket(
            issue="VPN authentication timeout",
            category="Network",
            priority="High",
            description="Employee restarted the VPN client without success.",
            db_path=self.db_path,
        )
        payload = {
            "issue": "Unable to access corporate email",
            "category": "Network",
            "priority": "High",
            "description": "Signed out and checked the web client, but access still fails.",
        }
        requests = [
            lambda headers: self.client.post("/api/tickets", json=payload, headers=headers),
            lambda headers: self.client.get("/api/tickets", headers=headers),
            lambda headers: self.client.get("/api/tickets/IT-1001", headers=headers),
            lambda headers: self.client.patch(
                "/api/tickets/IT-1001",
                json={"status": "Resolved"},
                headers=headers,
            ),
        ]

        for request in requests:
            for headers in ({}, {"X-Admin-Key": "incorrect-key"}):
                with self.subTest(headers=headers):
                    response = request(headers)
                    self.assertEqual(response.status_code, 401)

        # Unauthorized creation and updates must not change persisted ticket data.
        tickets = ticket_service.list_tickets(db_path=self.db_path)
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0]["status"], "Open")

    def test_ticket_management_endpoints_fail_closed_without_configured_key(self):
        self.settings.admin_api_key = ""
        response = self.client.get(
            "/api/tickets",
            headers=self.admin_headers,
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "Admin API key is not configured")

    def test_api_ticket_endpoints_create_list_get_and_404(self):
        create_res = self.client.post(
            "/api/tickets",
            json={
                "issue": "Unable to access corporate email",
                "category": "network",
                "priority": "high",
                "description": "Signed out, checked web client, still failing.",
            },
            headers=self.admin_headers,
        )
        self.assertEqual(create_res.status_code, 201)
        created = create_res.json()
        self.assertEqual(created["ticket_id"], "IT-1001")
        self.assertEqual(created["category"], "Network")
        self.assertEqual(created["priority"], "High")
        self.assertEqual(created["status"], "Open")

        list_res = self.client.get("/api/tickets", headers=self.admin_headers)
        self.assertEqual(list_res.status_code, 200)
        list_data = list_res.json()
        self.assertEqual(list_data["count"], 1)
        self.assertEqual(list_data["tickets"][0]["ticket_id"], "IT-1001")

        get_res = self.client.get("/api/tickets/IT-1001", headers=self.admin_headers)
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["issue"], "Unable to access corporate email")

        missing_res = self.client.get("/api/tickets/IT-9999", headers=self.admin_headers)
        self.assertEqual(missing_res.status_code, 404)

        bad_res = self.client.post(
            "/api/tickets",
            json={
                "issue": "Test issue",
                "category": "InvalidCategory",
                "priority": "High",
                "description": "Detailed description",
            },
            headers=self.admin_headers,
        )
        self.assertEqual(bad_res.status_code, 422)

    def test_update_ticket_status_service_and_api(self):
        created = ticket_service.create_ticket(
            issue="VPN authentication timeout",
            category="Network",
            priority="High",
            description="Restarted client and tried alternate gateways.",
            db_path=self.db_path,
        )
        self.assertEqual(created["status"], "Open")

        patch_res = self.client.patch(
            f"/api/tickets/{created['ticket_id']}",
            json={"status": "in progress"},
            headers=self.admin_headers,
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["status"], "In Progress")

        get_res = self.client.get(
            f"/api/tickets/{created['ticket_id']}",
            headers=self.admin_headers,
        )
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["status"], "In Progress")

        resolved_res = self.client.patch(
            f"/api/tickets/{created['ticket_id'].lower()}",
            json={"status": "Resolved"},
            headers=self.admin_headers,
        )
        self.assertEqual(resolved_res.status_code, 200)
        self.assertEqual(resolved_res.json()["status"], "Resolved")

        missing_res = self.client.patch(
            "/api/tickets/IT-9999",
            json={"status": "Resolved"},
            headers=self.admin_headers,
        )
        self.assertEqual(missing_res.status_code, 404)

        invalid_res = self.client.patch(
            f"/api/tickets/{created['ticket_id']}",
            json={"status": "Closed"},
            headers=self.admin_headers,
        )
        self.assertEqual(invalid_res.status_code, 422)

    def test_langgraph_create_ticket_tool_success_and_failure(self):
        result = rag_tools.create_ticket.invoke(
            {
                "issue": "MFA token rejected",
                "category": "Account",
                "priority": "High",
                "description": "User synced authenticator app and retried login; still locked.",
            }
        )
        self.assertTrue(result["success"])
        self.assertEqual(result["ticket"]["ticket_id"], "IT-1001")

        with patch.object(ticket_service, "create_ticket", side_effect=sqlite3.OperationalError("disk full")):
            fail_result = rag_tools.create_ticket.invoke(
                {
                    "issue": "VPN down",
                    "category": "Network",
                    "priority": "High",
                    "description": "Tried all steps.",
                }
            )
            self.assertFalse(fail_result["success"])
            self.assertIn("disk full", fail_result["error"])


class _FakeBoundLLM:
    def __init__(self, responses):
        self._responses = responses

    def invoke(self, _prompt):
        if not self._responses:
            return AIMessage(content="NO_TICKET")
        return self._responses.pop(0)


class _FakeStructuredLLM:
    def __init__(self, output):
        self._output = output

    def invoke(self, _prompt):
        return self._output


class _FakeLLM:
    def __init__(self, route_decisions, grade_decisions, answer_texts, escalation_responses):
        self.route_decisions = list(route_decisions)
        self.grade_decisions = list(grade_decisions)
        self.answer_texts = list(answer_texts)
        self.escalation_responses = list(escalation_responses)

    def with_structured_output(self, schema, **_kwargs):
        name = schema.__name__
        if name == "RouteDecision":
            return _FakeStructuredLLM(self.route_decisions.pop(0))
        if name == "EvidenceGrade":
            return _FakeStructuredLLM(self.grade_decisions.pop(0))
        raise AssertionError(f"Unexpected schema: {name}")

    def bind_tools(self, _tools):
        return _FakeBoundLLM(self.escalation_responses)

    def invoke(self, _prompt):
        text = self.answer_texts.pop(0) if self.answer_texts else "Grounded response."
        return AIMessage(content=text)


class _FakeRetriever:
    def invoke(self, _query):
        return [
            Document(
                page_content="1. Confirm internet connectivity.\n2. Restart NovaSecure VPN.\n3. Try another gateway. If problem remains, open an IT ticket.",
                metadata={"source": "company_it_handbook.md"},
            )
        ]


class WorkflowEscalationTests(unittest.TestCase):
    def setUp(self):
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmp_dir.name) / "wf_audit.db")
        self.settings = get_settings()
        self._orig_db_path = self.settings.audit_db_path
        self.settings.audit_db_path = self.db_path
        ticket_service.init_tickets_db(self.db_path)

    def tearDown(self):
        self.settings.audit_db_path = self._orig_db_path
        self._tmp_dir.cleanup()

    def test_normal_question_then_unresolved_then_duplicate_prevention(self):
        from app.rag.state import EvidenceGrade, RouteDecision

        fake_llm = _FakeLLM(
            route_decisions=[
                RouteDecision(route="kb", active_issue="VPN connection", tried_previous_steps=False),
                RouteDecision(route="kb", active_issue="VPN connection", tried_previous_steps=True),
                RouteDecision(route="direct", active_issue="VPN connection", tried_previous_steps=True),
            ],
            grade_decisions=[
                EvidenceGrade(grade="good"),
                EvidenceGrade(grade="good"),
            ],
            answer_texts=[
                "Based on the private knowledge base:\n1. Restart NovaSecure VPN.\n2. Try another gateway.",
                "VPN still not connecting after restarting and switching gateways",
                "Since those steps failed, please contact IT support.",
                "Ticket IT-1001 is already open for your VPN issue.",
            ],
            escalation_responses=[
                AIMessage(content="NO_TICKET"),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "create_ticket",
                            "args": {
                                "issue": "VPN connection fails after troubleshooting",
                                "category": "Network",
                                "priority": "High",
                                "description": "Employee restarted VPN client and tried another gateway; still cannot connect.",
                            },
                            "id": "call_1",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(content="NO_TICKET"),
            ],
        )

        thread = "test-thread-escalate"
        with patch.object(workflow, "llm", return_value=fake_llm), patch.object(
            workflow, "get_retriever", return_value=_FakeRetriever()
        ):
            # Turn 1: Normal VPN question -> no ticket
            res1 = workflow.ask("How do I connect to the company VPN?", thread_id=thread)
            self.assertIsNone(res1.get("ticket"))
            self.assertEqual(res1["source_used"], "private_kb")
            self.assertEqual(len(ticket_service.list_tickets(db_path=self.db_path)), 0)

            # Turn 2: Issue still unresolved -> ticket created
            res2 = workflow.ask("I followed all steps, still not connecting.", thread_id=thread)
            self.assertIsNotNone(res2.get("ticket"))
            self.assertEqual(res2["ticket"]["ticket_id"], "IT-1001")
            self.assertIn("IT-1001", res2["answer"])
            self.assertEqual(len(ticket_service.list_tickets(db_path=self.db_path)), 1)

            # Turn 3: Follow-up -> no duplicate ticket, ticket field is None for this turn
            res3 = workflow.ask("Is my ticket created?", thread_id=thread)
            self.assertIsNone(res3.get("ticket"))
            self.assertEqual(len(ticket_service.list_tickets(db_path=self.db_path)), 1)

    def test_db_failure_never_confirms_fake_ticket_id(self):
        from app.rag.state import RouteDecision

        fake_llm = _FakeLLM(
            route_decisions=[RouteDecision(route="direct", active_issue="Laptop broken", tried_previous_steps=False)],
            grade_decisions=[],
            answer_texts=["Let me escalate that."],
            escalation_responses=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "create_ticket",
                            "args": {
                                "issue": "Cracked laptop screen",
                                "category": "Hardware",
                                "priority": "High",
                                "description": "Physical screen damage.",
                            },
                            "id": "call_fail",
                            "type": "tool_call",
                        }
                    ],
                )
            ],
        )

        with patch.object(workflow, "llm", return_value=fake_llm), patch.object(
            ticket_service, "create_ticket", side_effect=RuntimeError("SQLite write error")
        ):
            res = workflow.ask("My laptop screen is cracked, please open a ticket.", thread_id="test-db-fail")
            self.assertIsNone(res.get("ticket"))
            self.assertIn("No ticket was created", res["answer"])
            self.assertNotIn("IT-1001", res["answer"])


if __name__ == "__main__":
    unittest.main()
