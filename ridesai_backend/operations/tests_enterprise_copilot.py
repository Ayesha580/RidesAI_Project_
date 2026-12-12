import io
import tempfile
import zipfile
import zlib
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from companies.features import get_company_feature_flags, has_enterprise_copilot_access
from companies.models import BusinessKnowledge, Company
from operations.models import (
    Customer,
    CustomerCRMProfile,
    CustomerFollowUp,
    DepartmentWebhook,
    DispatchTicket,
    EnterpriseCopilotActionLog,
    EnterpriseCopilotSession,
    EnterpriseDocument,
    Order,
    OrderItem,
)

User = get_user_model()


def _build_minimal_docx(paragraphs):
    buf = io.BytesIO()
    body_xml = "".join(
        f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body_xml}</w:body></w:document>"
    )
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
    return buf.getvalue()


def _build_minimal_pdf(text_line: str) -> bytes:
    stream_body = f"BT /F1 12 Tf 72 720 Td ({text_line}) Tj ET".encode("latin-1")
    compressed = zlib.compress(stream_body)
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /Contents 4 0 R >> endobj\n"
        + f"4 0 obj << /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("latin-1")
        + compressed
        + b"\nendstream\nendobj\n%%EOF"
    )


class EnterpriseCopilotTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.superadmin = User.objects.create_user(
            username="copilot_superadmin",
            email="superadmin@rides.ai",
            password="Password123!",
            role=User.ROLE_SUPERADMIN,
            is_superuser=True,
            is_staff=True,
            email_verified=True,
        )

        # 1. Pakistan tenant (even if tampered with is_large_client/override -> still blocked)
        self.pk_company = Company.objects.create(
            name="Karachi Mart Enterprise",
            country=Company.COUNTRY_PK,
            business_type=Company.BUSINESS_TYPE_RETAIL,
            status=Company.STATUS_ACTIVE,
            is_approved=True,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.pk_owner = User.objects.create_user(
            username="pk_copilot_owner",
            email="owner@karachimart.pk",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.pk_company,
            email_verified=True,
        )

        # 2. Standard (non-large) US tenant
        self.us_std_company = Company.objects.create(
            name="Austin Tacos",
            country=Company.COUNTRY_US,
            is_large_client=False,
            business_type=Company.BUSINESS_TYPE_RESTAURANT,
            status=Company.STATUS_ACTIVE,
            is_approved=True,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.us_std_owner = User.objects.create_user(
            username="us_std_owner",
            email="owner@austintacos.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.us_std_company,
            email_verified=True,
        )

        # 3. UK Large Client (enabled)
        self.uk_large_company = Company.objects.create(
            name="Mayfair Pharmacy Group",
            country=Company.COUNTRY_GB,
            is_large_client=True,
            business_type=Company.BUSINESS_TYPE_PHARMACY,
            status=Company.STATUS_ACTIVE,
            is_approved=True,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.uk_large_owner = User.objects.create_user(
            username="uk_large_owner",
            email="owner@mayfairpharmacy.co.uk",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.uk_large_company,
            email_verified=True,
        )

        # 4. US Large Client (for cross-company isolation tests)
        self.us_large_company = Company.objects.create(
            name="Manhattan Logistics Mart",
            country=Company.COUNTRY_US,
            is_large_client=True,
            business_type=Company.BUSINESS_TYPE_RETAIL,
            status=Company.STATUS_ACTIVE,
            is_approved=True,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.us_large_owner = User.objects.create_user(
            username="us_large_owner",
            email="owner@manhattanmart.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.us_large_company,
            email_verified=True,
        )

    def _assert_all_endpoints_restricted(self, user):
        self.client.force_authenticate(user)
        checks = [
            ("get", "/api/enterprise-copilot/documents/", {}),
            ("post", "/api/enterprise-copilot/documents", {}),
            ("post", "/api/enterprise-copilot/research/", {"query": "test"}),
            ("post", "/api/enterprise-copilot/suggestions/", {}),
            ("get", "/api/enterprise-copilot/actions/", {}),
            ("post", "/api/enterprise-copilot/actions/1/execute/", {}),
            ("post", "/api/enterprise-copilot/actions/1/reject/", {}),
        ]
        for method, url, data in checks:
            res = getattr(self.client, method)(url, data, format="json")
            self.assertEqual(res.status_code, 403, f"Expected 403 on {method} {url}, got {res.status_code}")
            self.assertEqual(res.data.get("code"), "enterprise_copilot_restricted")

    def test_pk_and_regular_us_uk_tenants_strictly_blocked_403(self):
        # Flag checks
        self.assertFalse(get_company_feature_flags(self.pk_company)["enterprise_copilot"])
        self.assertFalse(has_enterprise_copilot_access(self.pk_company))
        self.assertFalse(get_company_feature_flags(self.us_std_company)["enterprise_copilot"])
        self.assertFalse(has_enterprise_copilot_access(self.us_std_company))
        self.assertTrue(get_company_feature_flags(self.uk_large_company)["enterprise_copilot"])
        self.assertTrue(has_enterprise_copilot_access(self.uk_large_company))

        # PK tenant blocked
        self._assert_all_endpoints_restricted(self.pk_owner)

        # Even if DB flags are manually tampered on PK, access stays blocked
        self.pk_company.is_large_client = True
        self.pk_company.feature_overrides = {"enterprise_copilot": True}
        self.pk_company.save(update_fields=["is_large_client", "feature_overrides"])
        self.assertFalse(has_enterprise_copilot_access(self.pk_company))
        self._assert_all_endpoints_restricted(self.pk_owner)

        # Non-large US tenant blocked
        self._assert_all_endpoints_restricted(self.us_std_owner)

        # SuperAdmin cannot enable is_large_client / enterprise_copilot for PK
        self.client.force_authenticate(self.superadmin)
        res_sa_block = self.client.patch(
            f"/api/superadmin/companies/{self.pk_company.id}/features/",
            {"country": "PK", "is_large_client": True},
            format="json",
        )
        self.assertEqual(res_sa_block.status_code, 400)
        self.assertEqual(res_sa_block.data.get("code"), "enterprise_copilot_restricted")

        # SuperAdmin CAN toggle is_large_client on US/UK standard tenant
        res_sa_enable = self.client.patch(
            f"/api/superadmin/companies/{self.us_std_company.id}/features/",
            {"country": "US", "is_large_client": True},
            format="json",
        )
        self.assertEqual(res_sa_enable.status_code, 200)
        self.assertTrue(res_sa_enable.data["is_large_client"])
        self.assertTrue(res_sa_enable.data["feature_flags"]["enterprise_copilot"])

    def test_document_upload_parsing_research_suggestions_and_guarded_actions(self):
        Customer.objects.create(
            company=self.uk_large_company,
            name="Eleanor Vance",
            phone="+447700900111",
        )
        order = Order.objects.create(
            company=self.uk_large_company,
            order_number="ORD-MAY-1001",
            customer_name="Eleanor Vance",
            customer_phone="+447700900111",
            status="confirmed",
            subtotal=Decimal("120.00"),
            total=Decimal("120.00"),
        )
        OrderItem.objects.create(
            order=order,
            item_name="Cold Chain Courier Pack",
            quantity=Decimal("2"),
            unit_price=Decimal("60.00"),
            line_total=Decimal("120.00"),
        )
        webhook = DepartmentWebhook.objects.create(
            company=self.uk_large_company,
            name="UK ERP Sync",
            department="all",
            target_url="https://hooks.example.com/uk-erp",
            event_types=["copilot.insight", "order.created"],
            is_active=True,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(MEDIA_ROOT=tmpdir, MEDIA_URL="/media/"):
                self.client.force_authenticate(self.uk_large_owner)

                # 1. Upload .txt (slashless route), .csv, .docx, and .pdf
                long_txt = ("Wholesale cold-chain SLA requires dispatch within 30 minutes for priority accounts. " * 25).encode("utf-8")
                r_txt = self.client.post(
                    "/api/enterprise-copilot/documents",
                    {
                        "title": "Cold Chain SLA Manual",
                        "category": "sop",
                        "file": SimpleUploadedFile("sla.txt", long_txt, content_type="text/plain"),
                    },
                    format="multipart",
                )
                self.assertEqual(r_txt.status_code, 201)
                self.assertGreaterEqual(r_txt.data["chunk_count"], 2)
                doc_txt_id = r_txt.data["id"]

                csv_bytes = b"SKU,Product,TierPrice\nMED-10,Insulin Cooler,45.00\nMED-20,Thermal Pouch,12.50\n"
                r_csv = self.client.post(
                    "/api/enterprise-copilot/documents/",
                    {
                        "title": "UK Wholesale Pricing",
                        "category": "financial",
                        "file": SimpleUploadedFile("pricing.csv", csv_bytes, content_type="text/csv"),
                    },
                    format="multipart",
                )
                self.assertEqual(r_csv.status_code, 201)
                self.assertEqual(r_csv.data["file_type"], "csv")

                docx_bytes = _build_minimal_docx([
                    "Mayfair Return Policy",
                    "Priority VIP customers receive complimentary next-day replacement on damaged temperature packs.",
                ])
                r_docx = self.client.post(
                    "/api/enterprise-copilot/documents/",
                    {
                        "category": "policy",
                        "file": SimpleUploadedFile(
                            "return_policy.docx",
                            docx_bytes,
                            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        ),
                    },
                    format="multipart",
                )
                self.assertEqual(r_docx.status_code, 201)
                self.assertEqual(r_docx.data["file_type"], "docx")

                pdf_bytes = _build_minimal_pdf("NHS Contract Clause 4: 99.5 percent SLA uptime.")
                r_pdf = self.client.post(
                    "/api/enterprise-copilot/documents/",
                    {
                        "title": "NHS Supply Contract",
                        "category": "contract",
                        "file": SimpleUploadedFile("nhs_contract.pdf", pdf_bytes, content_type="application/pdf"),
                    },
                    format="multipart",
                )
                self.assertEqual(r_pdf.status_code, 201)
                self.assertEqual(r_pdf.data["file_type"], "pdf")
                pdf_doc_id = r_pdf.data["id"]

                # List docs
                r_list = self.client.get("/api/enterprise-copilot/documents/")
                self.assertEqual(r_list.status_code, 200)
                self.assertEqual(r_list.data["total"], 4)

                # Delete one doc cleanly
                r_del = self.client.delete(f"/api/enterprise-copilot/documents/{r_csv.data['id']}/")
                self.assertEqual(r_del.status_code, 200)
                self.assertEqual(EnterpriseDocument.objects.filter(company=self.uk_large_company).count(), 3)

                # 2. Grounded Research with mocked LLM returning citations + proposed actions
                mock_research_llm = {
                    "answer": "Under Cold Chain SLA Manual and NHS Supply Contract, priority cold-chain orders require 30-minute dispatch and 99.5% uptime.",
                    "citations": [
                        {"document_id": doc_txt_id, "title": "Cold Chain SLA Manual", "excerpt": "dispatch within 30 minutes"},
                        {"document_id": pdf_doc_id, "title": "NHS Supply Contract", "excerpt": "99.5 percent SLA uptime"},
                    ],
                    "suggestions": ["Publish cold-chain SLA summary to AI Knowledge Base."],
                    "proposed_actions": [
                        {
                            "action_type": "create_crm_followup",
                            "title": "Follow up with Eleanor Vance on cold-chain SLA",
                            "rationale": "Top 30d account placed cold-chain order ORD-MAY-1001.",
                            "payload": {
                                "customer_name": "Eleanor Vance",
                                "customer_phone": "+447700900111",
                                "title": "Confirm Cold Chain SLA delivery window",
                                "notes": "Enterprise Copilot research task",
                            },
                        },
                        {
                            "action_type": "add_knowledge_base_entry",
                            "title": "Publish Cold Chain SLA to Knowledge Base",
                            "rationale": "Keep customer AI responses grounded.",
                            "payload": {
                                "entry_type": "policy",
                                "title": "Cold Chain 30m Dispatch SLA",
                                "content": "Priority cold-chain dispatches leave within 30 minutes.",
                            },
                        },
                    ],
                }
                with patch("operations.enterprise_copilot.rag_engine.call_copilot_llm", return_value=mock_research_llm):
                    r_res = self.client.post(
                        "/api/enterprise-copilot/research/",
                        {"query": "What are our cold chain SLA requirements?"},
                        format="json",
                    )
                self.assertEqual(r_res.status_code, 200)
                self.assertEqual(len(r_res.data["citations"]), 2)
                self.assertEqual(len(r_res.data["proposed_actions"]), 2)
                ses_id = r_res.data["session_id"]

                # Session persistence check
                r_ses = self.client.get(f"/api/enterprise-copilot/sessions/{ses_id}/")
                self.assertEqual(r_ses.status_code, 200)
                self.assertEqual(len(r_ses.data["messages"]), 2)

                # Approve action #1 (create_crm_followup) and reject action #2
                act1_id = r_res.data["proposed_actions"][0]["action_id"]
                act2_id = r_res.data["proposed_actions"][1]["action_id"]

                r_exec1 = self.client.post(f"/api/enterprise-copilot/actions/{act1_id}/execute/", {}, format="json")
                self.assertEqual(r_exec1.status_code, 200)
                self.assertEqual(r_exec1.data["action"]["status"], "executed")
                self.assertTrue(CustomerFollowUp.objects.filter(company=self.uk_large_company, customer_phone="+447700900111").exists())

                # Re-executing an executed action is prevented (400)
                r_reexec = self.client.post(f"/api/enterprise-copilot/actions/{act1_id}/execute/", {}, format="json")
                self.assertEqual(r_reexec.status_code, 400)

                r_rej2 = self.client.post(
                    f"/api/enterprise-copilot/actions/{act2_id}/reject/",
                    {"reason": "Not needed yet"},
                    format="json",
                )
                self.assertEqual(r_rej2.status_code, 200)
                self.assertEqual(r_rej2.data["action"]["status"], "rejected")

                # Test remaining 3 guarded action types directly through ActionLog + execute endpoint
                extra_actions = [
                    EnterpriseCopilotActionLog.objects.create(
                        company=self.uk_large_company,
                        action_type="tag_crm_customer",
                        title="Promote Eleanor Vance to VIP",
                        payload={"customer_phone": "+447700900111", "segment": "vip", "tags": ["enterprise", "cold-chain"]},
                    ),
                    EnterpriseCopilotActionLog.objects.create(
                        company=self.uk_large_company,
                        action_type="create_dispatch_ticket",
                        title="Create urgent pharmacy dispatch ticket",
                        payload={"target_department": "pharmacy", "items_summary": "2x Cold Chain Pack", "priority": "urgent"},
                    ),
                    EnterpriseCopilotActionLog.objects.create(
                        company=self.uk_large_company,
                        action_type="add_knowledge_base_entry",
                        title="Add NHS SLA policy to KB",
                        payload={"entry_type": "policy", "title": "NHS 99.5% Uptime", "content": "Guaranteed 99.5% uptime SLA."},
                    ),
                    EnterpriseCopilotActionLog.objects.create(
                        company=self.uk_large_company,
                        action_type="trigger_webhook_event",
                        title="Notify UK ERP Webhook",
                        payload={"department": "all", "event_type": "copilot.insight", "data": {"sla": "99.5%"}},
                    ),
                ]
                with patch(
                    "operations.integrations_service._send_http_post",
                    return_value=(True, 200, 18, "ok", ""),
                ):
                    for act in extra_actions:
                        res_ex = self.client.post(f"/api/enterprise-copilot/actions/{act.id}/execute/", {}, format="json")
                        self.assertEqual(res_ex.status_code, 200, f"Failed action {act.action_type}: {res_ex.data}")
                        self.assertEqual(res_ex.data["action"]["status"], "executed")

                self.assertTrue(CustomerCRMProfile.objects.filter(company=self.uk_large_company, segment="vip").exists())
                self.assertTrue(DispatchTicket.objects.filter(company=self.uk_large_company, target_department="pharmacy").exists())
                self.assertTrue(BusinessKnowledge.objects.filter(company=self.uk_large_company, title="NHS 99.5% Uptime").exists())
                webhook.refresh_from_db()
                self.assertIsNotNone(webhook.last_triggered_at)

                # 3. Proactive Insights (deterministic fallback without LLM key)
                with patch("operations.enterprise_copilot.rag_engine.call_copilot_llm", return_value=None):
                    r_sug = self.client.post("/api/enterprise-copilot/suggestions/", {}, format="json")
                self.assertEqual(r_sug.status_code, 200)
                self.assertGreaterEqual(len(r_sug.data["suggestions"]), 3)

                # Audit log lists all actions
                r_logs = self.client.get("/api/enterprise-copilot/actions/")
                self.assertEqual(r_logs.status_code, 200)
                self.assertGreaterEqual(len(r_logs.data["actions"]), 6)

    def test_cross_company_isolation_between_uk_and_us_large_clients(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(MEDIA_ROOT=tmpdir, MEDIA_URL="/media/"):
                self.client.force_authenticate(self.uk_large_owner)
                res_doc = self.client.post(
                    "/api/enterprise-copilot/documents/",
                    {
                        "title": "Mayfair Secret Contract",
                        "category": "contract",
                        "file": SimpleUploadedFile("secret.txt", b"Confidential UK pricing terms.", content_type="text/plain"),
                    },
                    format="multipart",
                )
                self.assertEqual(res_doc.status_code, 201)
                uk_doc_id = res_doc.data["id"]

                uk_session = EnterpriseCopilotSession.objects.create(
                    company=self.uk_large_company,
                    title="UK Private Session",
                    created_by=self.uk_large_owner,
                )
                uk_action = EnterpriseCopilotActionLog.objects.create(
                    company=self.uk_large_company,
                    session=uk_session,
                    action_type="add_knowledge_base_entry",
                    title="UK Secret KB",
                    payload={"title": "UK Only", "content": "Private"},
                )

                # Authenticate as US Large Client B -> must NOT see or mutate UK Large Client A's records
                self.client.force_authenticate(self.us_large_owner)
                r_list = self.client.get("/api/enterprise-copilot/documents/")
                self.assertEqual(r_list.status_code, 200)
                self.assertEqual(r_list.data["total"], 0)

                self.assertEqual(self.client.get(f"/api/enterprise-copilot/documents/{uk_doc_id}/").status_code, 404)
                self.assertEqual(self.client.delete(f"/api/enterprise-copilot/documents/{uk_doc_id}/").status_code, 404)
                self.assertEqual(self.client.get(f"/api/enterprise-copilot/sessions/{uk_session.id}/").status_code, 404)
                self.assertEqual(self.client.post(f"/api/enterprise-copilot/actions/{uk_action.id}/execute/", {}, format="json").status_code, 404)
                self.assertEqual(self.client.post(f"/api/enterprise-copilot/actions/{uk_action.id}/reject/", {}, format="json").status_code, 404)

    def test_research_auto_execute_mode_and_strict_gating(self):
        # PK and non-large US tenants stay strictly blocked (403) even with auto_execute=True
        for blocked_user in (self.pk_owner, self.us_std_owner):
            self.client.force_authenticate(blocked_user)
            r_blk = self.client.post(
                "/api/enterprise-copilot/research/",
                {"query": "Create follow up", "auto_execute": True},
                format="json",
            )
            self.assertEqual(r_blk.status_code, 403)
            self.assertEqual(r_blk.data.get("code"), "enterprise_copilot_restricted")

        # UK Large Client with auto_execute=True executes safe actions immediately
        Customer.objects.create(
            company=self.uk_large_company,
            name="Arthur Pendelton",
            phone="+447700900888",
        )
        self.client.force_authenticate(self.uk_large_owner)
        mock_autopilot_llm = {
            "answer": "Created a CRM follow-up for Arthur Pendelton and published the SLA rule to Knowledge Base automatically.",
            "citations": [],
            "suggestions": ["Verify follow-up due tomorrow in CRM."],
            "proposed_actions": [
                {
                    "action_type": "create_crm_followup",
                    "title": "Executive check-in with Arthur Pendelton",
                    "rationale": "Autopilot research action",
                    "payload": {
                        "customer_name": "Arthur Pendelton",
                        "customer_phone": "+447700900888",
                        "title": "Autopilot Executive Check-In",
                        "notes": "Auto-scheduled by Enterprise Copilot",
                    },
                },
                {
                    "action_type": "add_knowledge_base_entry",
                    "title": "Publish Autopilot SLA Entry",
                    "rationale": "Autopilot KB update",
                    "payload": {
                        "entry_type": "policy",
                        "title": "Autopilot Same-Day Dispatch",
                        "content": "Orders before 2pm UK time dispatch same day.",
                    },
                },
            ],
        }
        with patch("operations.enterprise_copilot.rag_engine.call_copilot_llm", return_value=mock_autopilot_llm):
            res = self.client.post(
                "/api/enterprise-copilot/research/",
                {"query": "Schedule follow up for Arthur and update KB policy", "auto_execute": True},
                format="json",
            )

        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["auto_execute"])
        self.assertEqual(len(res.data["proposed_actions"]), 2)
        for act in res.data["proposed_actions"]:
            self.assertEqual(act["status"], "executed")
            self.assertTrue(act.get("auto_executed"))
            self.assertTrue(act.get("result_summary"))

            db_log = EnterpriseCopilotActionLog.objects.get(pk=act["action_id"], company=self.uk_large_company)
            self.assertEqual(db_log.status, EnterpriseCopilotActionLog.STATUS_EXECUTED)
            self.assertEqual(db_log.executed_by_id, self.uk_large_owner.id)
            self.assertEqual(db_log.result_summary, act["result_summary"])

        self.assertTrue(
            CustomerFollowUp.objects.filter(
                company=self.uk_large_company,
                title="Autopilot Executive Check-In",
            ).exists()
        )
        self.assertTrue(
            BusinessKnowledge.objects.filter(
                company=self.uk_large_company,
                title="Autopilot Same-Day Dispatch",
            ).exists()
        )

    def test_sparse_dispatch_and_action_payloads_auto_execute(self):
        self.client.force_authenticate(self.uk_large_owner)

        mock_sparse_llm = {
            "answer": "Dispatching kitchen alert and saving brief policy note.",
            "citations": [],
            "suggestions": ["Monitor kitchen prep turnaround."],
            "proposed_actions": [
                {
                    "action_type": "create_dispatch_ticket",
                    "title": "Urgent Kitchen Prep Alert: Bulk Order",
                    "rationale": "Customer requested express handling within 15 minutes.",
                    "payload": {
                        "department": "kitchen",
                        "priority": "high",
                    },
                },
                {
                    "action_type": "add_knowledge_base_entry",
                    "title": "Express Handling SOP",
                    "rationale": "Ensure consistent floor communication.",
                    "payload": {
                        "description": "Bulk orders marked urgent must be prioritized at station 1.",
                    },
                },
                {
                    "action_type": "trigger_webhook_event",
                    "title": "Notify unconfigured webhook",
                    "rationale": "Expected to fail cleanly when no webhook exists.",
                    "payload": {},
                },
            ],
        }
        with patch("operations.enterprise_copilot.rag_engine.call_copilot_llm", return_value=mock_sparse_llm):
            res = self.client.post(
                "/api/enterprise-copilot/research/",
                {"query": "Send urgent prep ticket to kitchen and log SOP", "auto_execute": True},
                format="json",
            )

        self.assertEqual(res.status_code, 200)
        actions_out = res.data["proposed_actions"]
        self.assertEqual(len(actions_out), 3)

        # 1. Sparse create_dispatch_ticket -> executed cleanly with DispatchTicket created
        dispatch_act = actions_out[0]
        self.assertEqual(dispatch_act["status"], "executed")
        self.assertTrue(dispatch_act["auto_executed"])
        self.assertIn("Zero-Wait Dispatch", dispatch_act["result_summary"])
        ticket = DispatchTicket.objects.filter(company=self.uk_large_company, target_department="kitchen").latest("id")
        self.assertEqual(ticket.priority, "urgent")
        self.assertEqual(ticket.items_summary, "Urgent Kitchen Prep Alert: Bulk Order")
        self.assertEqual(ticket.notes, "Customer requested express handling within 15 minutes.")

        # 2. Sparse add_knowledge_base_entry -> executed cleanly
        kb_act = actions_out[1]
        self.assertEqual(kb_act["status"], "executed")
        self.assertTrue(kb_act["auto_executed"])
        self.assertTrue(
            BusinessKnowledge.objects.filter(
                company=self.uk_large_company,
                title="Express Handling SOP",
                content="Bulk orders marked urgent must be prioritized at station 1.",
            ).exists()
        )

        # 3. Genuine failure (no active webhooks) -> clean failed status + auto_executed=False
        wh_act = actions_out[2]
        self.assertEqual(wh_act["status"], "failed")
        self.assertFalse(wh_act.get("auto_executed"))
        self.assertIn("No active DepartmentWebhook", wh_act["result_summary"])
