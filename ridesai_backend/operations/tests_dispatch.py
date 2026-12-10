import json
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from companies.models import CatalogItem, Company, Inventory
from operations.models import (
    AgentConversation,
    AgentMessage,
    DepartmentWebhook,
    DispatchTicket,
    GoogleSheetConnection,
    IntegrationDeliveryLog,
    Order,
    OrderEvent,
    OrderItem,
)
from operations.whatsapp_agent import (
    _build_system_prompt,
    _generate_agent_reply,
    execute_check_dispatch_status,
    execute_create_dispatch_ticket,
    execute_edit_active_order,
    get_business_context_for_company,
)

User = get_user_model()


def _inline_submit(fn, *args, **kwargs):
    fn(*args, **kwargs)
    return MagicMock()


class ZeroWaitDispatchAndVoiceOrderEditTests(TestCase):
    def setUp(self):
        self.company_us = Company.objects.create(
            name="US Bistro Dispatch",
            business_type="restaurant",
            country="US",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.company_gb = Company.objects.create(
            name="UK Health Clinic",
            business_type="clinic",
            country="GB",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.company_pk = Company.objects.create(
            name="Lahore Grill PK",
            business_type="restaurant",
            country="PK",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )

        self.owner_us = User.objects.create_user(
            username="dsp_owner_us",
            email="dsp_us@test.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.company_us,
        )
        self.owner_gb = User.objects.create_user(
            username="dsp_owner_gb",
            email="dsp_gb@test.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.company_gb,
        )
        self.owner_pk = User.objects.create_user(
            username="dsp_owner_pk",
            email="dsp_pk@test.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.company_pk,
        )
        self.superadmin = User.objects.create_user(
            username="dsp_superadmin",
            email="dsp_sa@test.com",
            password="Password123!",
            role=User.ROLE_SUPERADMIN,
            is_superuser=True,
            is_staff=True,
        )

        self.client_us = APIClient()
        self.client_us.force_authenticate(user=self.owner_us)
        self.client_gb = APIClient()
        self.client_gb.force_authenticate(user=self.owner_gb)
        self.client_pk = APIClient()
        self.client_pk.force_authenticate(user=self.owner_pk)
        self.client_sa = APIClient()
        self.client_sa.force_authenticate(user=self.superadmin)

    @patch("operations.integrations_service._EXECUTOR.submit", side_effect=_inline_submit)
    @patch("operations.integrations_service.requests.post")
    def test_us_gb_dispatch_crud_lifecycle_and_integrations_sync(self, mock_post, _mock_submit):
        mock_post.return_value = MagicMock(status_code=200, text='{"ok": true}')

        GoogleSheetConnection.objects.create(
            company=self.company_us,
            name="US Master Sheet",
            webhook_url="https://script.google.com/macros/s/us-dispatch/exec",
            is_active=True,
        )
        DepartmentWebhook.objects.create(
            company=self.company_us,
            name="Kitchen KDS Hook",
            department="kitchen",
            target_url="https://example.com/hooks/kitchen",
            event_types=["order.created", "order.updated"],
            is_active=True,
        )

        # 1. Create ticket for US company
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client_us.post(
                "/api/operations/dispatch/",
                {
                    "source_department": "counter",
                    "target_department": "kitchen",
                    "customer_name": "Alice Cooper",
                    "customer_phone": "+14155550199",
                    "items_summary": "2x Zinger Burger, 1x Fries",
                    "priority": "urgent",
                    "notes": "No mayo",
                },
                format="json",
            )
        self.assertEqual(res.status_code, 201, res.content)
        tid = res.data["id"]
        tcode = res.data["ticket_code"]
        self.assertTrue(tcode.startswith("DSP-"))
        self.assertEqual(res.data["status"], DispatchTicket.STATUS_PENDING)

        created_logs = IntegrationDeliveryLog.objects.filter(
            company=self.company_us,
            event_type="order.created",
            status="success",
        )
        self.assertEqual(created_logs.count(), 2)
        for lg in created_logs:
            data_block = lg.payload_json.get("data") or lg.payload_json
            self.assertEqual(data_block.get("record_key"), f"dispatch:{tid}")
            self.assertEqual(data_block.get("order_code"), tcode)

        # 2. Advance through preparing -> ready_for_pickup -> collected
        with self.captureOnCommitCallbacks(execute=True):
            r1 = self.client_us.post(f"/api/operations/dispatch/{tid}/advance/", {}, format="json")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.data["status"], DispatchTicket.STATUS_PREPARING)

        with self.captureOnCommitCallbacks(execute=True):
            r2 = self.client_us.post(f"/api/operations/dispatch/{tid}/advance/", {}, format="json")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.data["status"], DispatchTicket.STATUS_READY_FOR_PICKUP)
        self.assertIsNotNone(r2.data["ready_at"])

        with self.captureOnCommitCallbacks(execute=True):
            r3 = self.client_us.post(f"/api/operations/dispatch/{tid}/advance/", {}, format="json")
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(r3.data["status"], DispatchTicket.STATUS_COLLECTED)
        self.assertIsNotNone(r3.data["collected_at"])

        updated_logs = IntegrationDeliveryLog.objects.filter(
            company=self.company_us,
            event_type="order.updated",
            status="success",
        )
        # 3 transitions x 2 targets = 6 updated logs, all sharing stable record_key dispatch:<id>
        self.assertEqual(updated_logs.count(), 6)
        self.assertTrue(
            all(((lg.payload_json.get("data") or lg.payload_json).get("record_key") == f"dispatch:{tid}") for lg in updated_logs)
        )

        # 3. Tenant isolation: GB cannot see US ticket, can manage own tickets
        gb_list = self.client_gb.get("/api/operations/dispatch/")
        self.assertEqual(gb_list.status_code, 200)
        self.assertEqual(len(gb_list.data["results"]), 0)

        gb_detail = self.client_gb.get(f"/api/operations/dispatch/{tid}/")
        self.assertEqual(gb_detail.status_code, 404)

        gb_create = self.client_gb.post(
            "/api/operations/dispatch/",
            {
                "source_department": "reception",
                "target_department": "pharmacy",
                "customer_name": "Oliver Grant",
                "items_summary": "Amoxicillin 500mg Pack",
            },
            format="json",
        )
        self.assertEqual(gb_create.status_code, 201)

    def test_pk_feature_gating_403_and_superadmin_override(self):
        # PK blocked by default on all dispatch endpoints + AI dispatch tools
        r_list = self.client_pk.get("/api/operations/dispatch/")
        self.assertEqual(r_list.status_code, 403)
        self.assertEqual(r_list.data.get("code"), "feature_not_enabled")

        r_create = self.client_pk.post(
            "/api/operations/dispatch/",
            {"target_department": "kitchen", "items_summary": "1x Karahi"},
            format="json",
        )
        self.assertEqual(r_create.status_code, 403)
        self.assertEqual(r_create.data.get("code"), "feature_not_enabled")

        r_sum = self.client_pk.get("/api/operations/dispatch/summary/")
        self.assertEqual(r_sum.status_code, 403)

        ai_create = execute_create_dispatch_ticket(
            self.company_pk,
            target_department="kitchen",
            items_summary="1x Biryani",
        )
        self.assertFalse(ai_create["success"])
        self.assertEqual(ai_create.get("code"), "feature_not_enabled")

        ai_edit = execute_edit_active_order(
            self.company_pk,
            order_number="ORD-9999",
            notes="Test",
        )
        self.assertFalse(ai_edit["success"])
        self.assertEqual(ai_edit.get("code"), "feature_not_enabled")

        # SuperAdmin can access/create dispatch for PK company directly
        sa_create = self.client_sa.post(
            f"/api/operations/dispatch/?company_id={self.company_pk.id}",
            {
                "company_id": self.company_pk.id,
                "target_department": "counter",
                "items_summary": "Assisted Test Ticket",
            },
            format="json",
        )
        self.assertEqual(sa_create.status_code, 201)

        # SuperAdmin override unlocks PK company owner
        self.company_pk.feature_overrides = {"zero_wait_dispatch": True}
        self.company_pk.save(update_fields=["feature_overrides"])

        unlocked_list = self.client_pk.get("/api/operations/dispatch/")
        self.assertEqual(unlocked_list.status_code, 200)
        self.assertEqual(len(unlocked_list.data["results"]), 1)

        ai_chk = execute_check_dispatch_status(self.company_pk, target_department="counter")
        self.assertTrue(ai_chk["found"])

    @patch("operations.integrations_service._EXECUTOR.submit", side_effect=_inline_submit)
    @patch("operations.integrations_service.requests.post")
    def test_edit_active_order_atomic_recalc_and_finalized_refusal(self, mock_post, _mock_submit):
        mock_post.return_value = MagicMock(status_code=200, text="ok")

        GoogleSheetConnection.objects.create(
            company=self.company_us,
            name="US Order Sheet",
            webhook_url="https://script.google.com/macros/s/us-orders/exec",
            is_active=True,
        )

        burger = CatalogItem.objects.create(
            company=self.company_us,
            name="Zinger Burger",
            price=Decimal("600.00"),
            is_available=True,
        )
        fries = CatalogItem.objects.create(
            company=self.company_us,
            name="Loaded Fries",
            price=Decimal("350.00"),
            is_available=True,
        )
        cola = CatalogItem.objects.create(
            company=self.company_us,
            name="Cold Drink",
            price=Decimal("150.00"),
            is_available=True,
        )
        inv_burger = Inventory.objects.create(company=self.company_us, item=burger, quantity=8, is_unlimited=False)
        inv_fries = Inventory.objects.create(company=self.company_us, item=fries, quantity=5, is_unlimited=False)
        inv_cola = Inventory.objects.create(company=self.company_us, item=cola, quantity=2, is_unlimited=False)

        order = Order.objects.create(
            company=self.company_us,
            order_type=Order.ORDER_TYPE_DELIVERY,
            customer_name="Bilal Tariq",
            customer_phone="03001112233",
            delivery_address="123 Main St",
            status=Order.STATUS_CONFIRMED,
            subtotal=Decimal("1200.00"),
            delivery_fee=Decimal("100.00"),
            total=Decimal("1300.00"),
        )
        OrderItem.objects.create(
            order=order,
            item=burger,
            item_name="Zinger Burger",
            quantity=2,
            unit_price=Decimal("600.00"),
            line_total=Decimal("1200.00"),
        )

        # 1. Valid atomic edit: set Zinger Burger 2 -> 1 (+1 stock => 9), add 2 Loaded Fries (-2 stock => 3), update notes
        with self.captureOnCommitCallbacks(execute=True):
            res = execute_edit_active_order(
                company=self.company_us,
                order_number=order.order_number,
                set_quantities=[{"name": "Zinger Burger", "quantity": 1}],
                add_items=[{"name": "Loaded Fries", "quantity": 2}],
                notes="Extra ketchup",
            )
        self.assertTrue(res["success"], res)
        self.assertEqual(Decimal(res["subtotal"]), Decimal("1300.00"))
        self.assertEqual(Decimal(res["total"]), Decimal("1400.00"))

        inv_burger.refresh_from_db()
        inv_fries.refresh_from_db()
        self.assertEqual(inv_burger.quantity, 9)
        self.assertEqual(inv_fries.quantity, 3)

        order.refresh_from_db()
        self.assertEqual(order.total, Decimal("1400.00"))
        self.assertIn("Extra ketchup", order.notes)
        self.assertTrue(OrderEvent.objects.filter(order=order, event_type="updated").exists())
        self.assertTrue(
            IntegrationDeliveryLog.objects.filter(
                company=self.company_us,
                event_type="order.updated",
                status="success",
            ).exists()
        )

        # 2. Insufficient stock rolls back atomically (adding 10 Cold Drinks when only 2 left)
        fail_stock = execute_edit_active_order(
            company=self.company_us,
            order_number=order.order_number,
            remove_items=["Loaded Fries"],
            add_items=[{"name": "Cold Drink", "quantity": 10}],
        )
        self.assertFalse(fail_stock["success"])
        self.assertIn("Insufficient stock", fail_stock["error"])
        inv_fries.refresh_from_db()
        inv_cola.refresh_from_db()
        self.assertEqual(inv_fries.quantity, 3)  # Rolled back! Loaded Fries still present
        self.assertEqual(inv_cola.quantity, 2)
        self.assertEqual(order.items.count(), 2)

        # 3. Finalized orders strictly refused (delivered, cancelled, collected)
        for blocked_status in (Order.STATUS_DELIVERED, Order.STATUS_CANCELLED, "collected", "completed"):
            order.status = blocked_status
            order.save(update_fields=["status", "updated_at"])
            blocked_res = execute_edit_active_order(
                company=self.company_us,
                order_number=order.order_number,
                add_items=[{"name": "Cold Drink", "quantity": 1}],
            )
            self.assertFalse(blocked_res["success"], f"Status {blocked_status} should be blocked")
            self.assertIn("cannot be edited", blocked_res["error"].lower())

        # Inventory untouched after refused edits
        inv_cola.refresh_from_db()
        self.assertEqual(inv_cola.quantity, 2)

    def test_pricing_checklist_includes_zero_wait_dispatch_for_us_gb_only(self):
        r_us = self.client_us.get("/api/billing/pricing-config/?country=US")
        self.assertEqual(r_us.status_code, 200)
        us_features = r_us.data["plans"][0]["included_features"]
        self.assertIn("Zero-Wait Cross-Department Dispatch & Voice Order Edit", us_features)

        r_gb = self.client_gb.get("/api/billing/pricing-config/?country=GB")
        self.assertEqual(r_gb.status_code, 200)
        gb_features = r_gb.data["plans"][0]["included_features"]
        self.assertIn("Zero-Wait Cross-Department Dispatch & Voice Order Edit", gb_features)

        r_pk = self.client_pk.get("/api/billing/pricing-config/?country=PK")
        self.assertEqual(r_pk.status_code, 200)
        pk_features = r_pk.data["plans"][0]["included_features"]
        self.assertNotIn("Zero-Wait Cross-Department Dispatch & Voice Order Edit", pk_features)

    @override_settings(OPENAI_API_KEY="sk-test-fake-openai-key-12345", GROQ_API_KEY="")
    @patch("operations.whatsapp_agent.OpenAI")
    def test_voice_edit_prevents_duplicate_order_and_confirmation_fallback(self, mock_openai_cls):
        sandwich = CatalogItem.objects.create(
            company=self.company_us,
            name="Club Sandwich",
            price=Decimal("550.00"),
            is_available=True,
        )
        fries = CatalogItem.objects.create(
            company=self.company_us,
            name="Crispy Fries",
            price=Decimal("400.00"),
            is_available=True,
        )
        inv_sandwich = Inventory.objects.create(company=self.company_us, item=sandwich, quantity=10, is_unlimited=False)
        inv_fries = Inventory.objects.create(company=self.company_us, item=fries, quantity=10, is_unlimited=False)

        order = Order.objects.create(
            company=self.company_us,
            order_type=Order.ORDER_TYPE_DELIVERY,
            customer_name="Alice Cooper",
            customer_phone="+14155550199",
            delivery_address="42 Market St",
            status=Order.STATUS_CONFIRMED,
            subtotal=Decimal("550.00"),
            delivery_fee=Decimal("100.00"),
            total=Decimal("650.00"),
        )
        OrderItem.objects.create(
            order=order,
            item=sandwich,
            item_name="Club Sandwich",
            quantity=1,
            unit_price=Decimal("550.00"),
            line_total=Decimal("550.00"),
        )

        conv = AgentConversation.objects.create(
            company=self.company_us,
            customer_name="Alice Cooper",
            customer_phone="+14155550199",
            status="bot",
        )
        AgentMessage.objects.create(
            conversation=conv,
            role="assistant",
            content=f"Your order #{order.order_number} is confirmed for Rs. 650.",
            metadata={"order_summary": {"order_number": order.order_number, "total": "650.00", "status": "confirmed"}},
        )
        AgentMessage.objects.create(
            conversation=conv,
            role="user",
            content="mere isi order mein ek crispy fries add kar do aur note mein likh do ke extra mayo daal do",
        )
        AgentMessage.objects.create(
            conversation=conv,
            role="assistant",
            content=f"I can update order #{order.order_number} to add 1 Crispy Fries (Rs. 400) and note extra mayo. Please confirm?",
        )

        # Prompt must include active order banner and edit_active_order instruction
        ctx = get_business_context_for_company(self.company_us)
        ctx["active_editable_order"] = order
        prompt = _build_system_prompt("Alice Cooper", ctx, is_voice_note=True, has_prior_history=True, sender_phone="+14155550199")
        self.assertIn(order.order_number, prompt)
        self.assertIn("edit_active_order", prompt)

        # Simulate LLM mistakenly calling `create_order` on "Yes, confirm it." AND Pass 2 throwing an error
        tc = MagicMock()
        tc.id = "call_dup_guard"
        tc.function.name = "create_order"
        tc.function.arguments = json.dumps({
            "customer_name": "Alice Cooper",
            "customer_phone": "+14155550199",
            "delivery_address": "42 Market St",
            "items": [
                {"item_name": "Club Sandwich", "quantity": 1},
                {"item_name": "Crispy Fries", "quantity": 1},
            ],
            "notes": "extra mayo daal do",
        })
        pass1_msg = MagicMock()
        pass1_msg.content = ""
        pass1_msg.tool_calls = [tc]
        pass1_resp = MagicMock()
        pass1_resp.choices = [MagicMock(message=pass1_msg)]

        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            pass1_resp,
            RuntimeError("Simulated OpenAI Pass 2 failure"),
        ]
        mock_openai_cls.return_value = mock_client

        reply = _generate_agent_reply(
            message_text="Yes, confirm it.",
            customer_name="Alice Cooper",
            context=ctx,
            sender_phone="+14155550199",
            is_voice_note=True,
            record_turn=False,
            conversation_obj=conv,
        )

        # Zero duplicate order! Only the original order exists, updated cleanly
        self.assertEqual(Order.objects.filter(company=self.company_us).count(), 1)
        order.refresh_from_db()
        self.assertEqual(order.items.count(), 2)
        self.assertEqual(order.subtotal, Decimal("950.00"))
        self.assertEqual(order.total, Decimal("1050.00"))
        self.assertIn("extra mayo", order.notes.lower())

        inv_sandwich.refresh_from_db()
        inv_fries.refresh_from_db()
        self.assertEqual(inv_sandwich.quantity, 10)  # Existing sandwich NOT deducted again
        self.assertEqual(inv_fries.quantity, 9)      # Crispy Fries deducted once

        self.assertTrue(ctx.get("order_summary", {}).get("order_updated"))
        self.assertEqual(ctx["order_summary"]["order_number"], order.order_number)
        self.assertNotIn("We received your message", reply)
        self.assertIn(order.order_number, reply)
        self.assertIn("1050", reply)

    @override_settings(OPENAI_API_KEY="sk-test-fake-openai-key-12345", GROQ_API_KEY="")
    @patch("operations.whatsapp_agent.OpenAI")
    def test_create_order_confirmation_never_falls_back_to_generic_received_message(self, mock_openai_cls):
        burger = CatalogItem.objects.create(
            company=self.company_us,
            name="Zinger Burger",
            price=Decimal("600.00"),
            is_available=True,
        )
        Inventory.objects.create(company=self.company_us, item=burger, quantity=10, is_unlimited=False)

        tc = MagicMock()
        tc.id = "call_new_order"
        tc.function.name = "create_order"
        tc.function.arguments = json.dumps({
            "customer_name": "Sara Khan",
            "customer_phone": "+14155550122",
            "delivery_address": "10 Oak Ave",
            "order_type": "delivery",
            "items": [{"item_name": "Zinger Burger", "quantity": 1}],
        })
        pass1_msg = MagicMock()
        pass1_msg.content = ""
        pass1_msg.tool_calls = [tc]
        pass1_resp = MagicMock()
        pass1_resp.choices = [MagicMock(message=pass1_msg)]

        pass2_msg = MagicMock()
        pass2_msg.content = ""
        pass2_resp = MagicMock()
        pass2_resp.choices = [MagicMock(message=pass2_msg)]

        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [pass1_resp, pass2_resp]
        mock_openai_cls.return_value = mock_client

        ctx = get_business_context_for_company(self.company_us)
        reply = _generate_agent_reply(
            message_text="Yes, confirm it.",
            customer_name="Sara Khan",
            context=ctx,
            sender_phone="+14155550122",
            is_voice_note=True,
            record_turn=False,
        )

        self.assertEqual(Order.objects.filter(company=self.company_us).count(), 1)
        created_order = Order.objects.get(company=self.company_us)
        self.assertNotIn("We received your message", reply)
        self.assertIn(created_order.order_number, reply)
        self.assertIn("confirmed", reply.lower())

    @override_settings(OPENAI_API_KEY="sk-test-fake-openai-key-12345", GROQ_API_KEY="")
    @patch("operations.integrations_service._EXECUTOR.submit", side_effect=_inline_submit)
    @patch("operations.integrations_service.requests.post")
    @patch("operations.whatsapp_agent.OpenAI")
    def test_hallucinated_order_edit_confirmation_forces_real_db_update_and_sheets_sync(
        self, mock_openai_cls, mock_post, _mock_submit
    ):
        mock_post.return_value = MagicMock(status_code=200, text='{"ok": true}')

        GoogleSheetConnection.objects.create(
            company=self.company_us,
            name="US Live Sheet",
            webhook_url="https://script.google.com/macros/s/us-hallucination/exec",
            is_active=True,
        )

        burger = CatalogItem.objects.create(
            company=self.company_us,
            name="Zinger Burger",
            price=Decimal("725.00"),
            is_available=True,
        )
        fries = CatalogItem.objects.create(
            company=self.company_us,
            name="Crispy Fries",
            price=Decimal("220.00"),
            is_available=True,
        )
        inv_burger = Inventory.objects.create(company=self.company_us, item=burger, quantity=10, is_unlimited=False)
        inv_fries = Inventory.objects.create(company=self.company_us, item=fries, quantity=10, is_unlimited=False)

        order = Order.objects.create(
            company=self.company_us,
            order_type=Order.ORDER_TYPE_DELIVERY,
            customer_name="Hassan Raza",
            customer_phone="+14155550177",
            delivery_address="88 Pine Rd",
            status=Order.STATUS_CONFIRMED,
            subtotal=Decimal("1450.00"),
            delivery_fee=Decimal("0.00"),
            total=Decimal("1450.00"),
        )
        OrderItem.objects.create(
            order=order,
            item=burger,
            item_name="Zinger Burger",
            quantity=2,
            unit_price=Decimal("725.00"),
            line_total=Decimal("1450.00"),
        )

        conv = AgentConversation.objects.create(
            company=self.company_us,
            customer_name="Hassan Raza",
            customer_phone="+14155550177",
            status="bot",
        )
        AgentMessage.objects.create(
            conversation=conv,
            role="assistant",
            content=f"Your order #{order.order_number} for 2x Zinger Burger is confirmed for 1450 rupees.",
            metadata={"order_summary": {"order_number": order.order_number, "total": "1450.00", "status": "confirmed"}},
        )
        AgentMessage.objects.create(
            conversation=conv,
            role="user",
            content="add crispy fries to my order",
        )
        AgentMessage.objects.create(
            conversation=conv,
            role="assistant",
            content="I will add Crispy Fries for 220 rupees to your order. Let me confirm the update.",
        )

        # Mock LLM attempting to hallucinate "Your order is updated..." with ZERO tool calls on both initial & forced retry
        hallucinated_msg = MagicMock()
        hallucinated_msg.content = "Your order is updated with Crispy Fries! Total is 1670 rupees."
        hallucinated_msg.tool_calls = None
        hallucinated_resp = MagicMock()
        hallucinated_resp.choices = [MagicMock(message=hallucinated_msg)]

        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [hallucinated_resp, hallucinated_resp]
        mock_openai_cls.return_value = mock_client

        ctx = get_business_context_for_company(self.company_us)
        with self.captureOnCommitCallbacks(execute=True):
            reply = _generate_agent_reply(
                message_text="Yes, confirm it.",
                customer_name="Hassan Raza",
                context=ctx,
                sender_phone="+14155550177",
                is_voice_note=True,
                record_turn=False,
                conversation_obj=conv,
            )

        # DB must actually contain 2x Zinger Burger + 1x Crispy Fries on the SAME single order
        self.assertEqual(Order.objects.filter(company=self.company_us).count(), 1)
        order.refresh_from_db()
        self.assertEqual(order.subtotal, Decimal("1670.00"))
        self.assertEqual(order.total, Decimal("1670.00"))

        items_by_name = {oi.item_name: oi for oi in order.items.all()}
        self.assertEqual(items_by_name["Zinger Burger"].quantity, 2)
        self.assertIn("Crispy Fries", items_by_name)
        self.assertEqual(items_by_name["Crispy Fries"].quantity, 1)

        inv_burger.refresh_from_db()
        inv_fries.refresh_from_db()
        self.assertEqual(inv_burger.quantity, 10)
        self.assertEqual(inv_fries.quantity, 9)

        # Frontend order card summary must carry order_updated=True & updated total
        summary = ctx.get("order_summary") or {}
        self.assertTrue(summary.get("order_updated"))
        self.assertEqual(summary.get("order_number"), order.order_number)
        self.assertEqual(Decimal(summary.get("total")), Decimal("1670.00"))

        # Reply confirms the real update cleanly
        self.assertIn(order.order_number, reply)
        self.assertIn("1670", reply)

        # Step 1 Google Sheet order.updated sync fired with record_key = order:<id>
        sheet_log = IntegrationDeliveryLog.objects.filter(
            company=self.company_us,
            integration_type="google_sheet",
            event_type="order.updated",
            status="success",
        ).order_by("-id").first()
        self.assertIsNotNone(sheet_log)
        data_block = sheet_log.payload_json.get("data") or sheet_log.payload_json
        self.assertEqual(data_block.get("record_key"), f"order:{order.id}")
        self.assertEqual(data_block.get("total_amount"), 1670.0)

    @override_settings(OPENAI_API_KEY="sk-test-fake-openai-key-12345", GROQ_API_KEY="")
    @patch("operations.audio_service.synthesize_speech", return_value=None)
    @patch("operations.whatsapp_agent.OpenAI")
    def test_public_agent_chat_endpoint_voice_order_edit_returns_200_without_decimal_error(
        self, mock_openai_cls, _mock_tts
    ):
        self.company_us.agent_enabled = True
        self.company_us.save(update_fields=["agent_enabled"])

        burger = CatalogItem.objects.create(
            company=self.company_us,
            name="Zinger Burger",
            price=Decimal("725.00"),
            is_available=True,
        )
        fries = CatalogItem.objects.create(
            company=self.company_us,
            name="Crispy Fries",
            price=Decimal("220.00"),
            is_available=True,
        )
        Inventory.objects.create(company=self.company_us, item=burger, quantity=10, is_unlimited=False)
        Inventory.objects.create(company=self.company_us, item=fries, quantity=10, is_unlimited=False)

        order = Order.objects.create(
            company=self.company_us,
            order_type=Order.ORDER_TYPE_DELIVERY,
            customer_name="Zain Abbas",
            customer_phone="+14155550188",
            delivery_address="15 Sunset Blvd",
            status=Order.STATUS_CONFIRMED,
            subtotal=Decimal("1450.00"),
            delivery_fee=Decimal("0.00"),
            total=Decimal("1450.00"),
        )
        OrderItem.objects.create(
            order=order,
            item=burger,
            item_name="Zinger Burger",
            quantity=Decimal("2"),
            unit_price=Decimal("725.00"),
            line_total=Decimal("1450.00"),
        )

        conv = AgentConversation.objects.create(
            company=self.company_us,
            customer_name="Zain Abbas",
            customer_phone="+14155550188",
            status="bot",
        )
        AgentMessage.objects.create(
            conversation=conv,
            role="assistant",
            content=f"Your order #{order.order_number} for 2x Zinger Burger is confirmed for 1450 rupees.",
            metadata={"order_summary": {"order_number": order.order_number, "total": "1450.00", "status": "confirmed"}},
        )
        AgentMessage.objects.create(
            conversation=conv,
            role="user",
            content="add crispy fries to my order",
        )
        AgentMessage.objects.create(
            conversation=conv,
            role="assistant",
            content="I will add Crispy Fries for 220 rupees to your order. Let me confirm the update.",
        )

        tc = MagicMock()
        tc.id = "call_public_edit"
        tc.function.name = "edit_active_order"
        tc.function.arguments = json.dumps({
            "order_number": order.order_number,
            "add_items": [{"name": "Crispy Fries", "quantity": 1}],
        })
        pass1_msg = MagicMock()
        pass1_msg.content = ""
        pass1_msg.tool_calls = [tc]
        pass1_resp = MagicMock()
        pass1_resp.choices = [MagicMock(message=pass1_msg)]

        pass2_msg = MagicMock()
        pass2_msg.content = f"Your order {order.order_number} is updated with Crispy Fries. New total is 1670 rupees."
        pass2_resp = MagicMock()
        pass2_resp.choices = [MagicMock(message=pass2_msg)]

        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = [pass1_resp, pass2_resp]
        mock_openai_cls.return_value = mock_client

        anon_client = APIClient()
        res = anon_client.post(
            f"/api/operations/public/agent/{self.company_us.agent_public_id}/chat/",
            {
                "conversation_id": str(conv.conversation_key),
                "message": "Yes, confirm it.",
                "customer_name": "Zain Abbas",
                "customer_phone": "+14155550188",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(res.data["order_updated"])
        self.assertEqual(res.data["order_summary"]["order_number"], order.order_number)
        self.assertEqual(Decimal(str(res.data["order_summary"]["total"])), Decimal("1670.00"))
        self.assertTrue(
            all(not isinstance(it.get("quantity"), Decimal) for it in (res.data["order_summary"].get("items") or []))
        )

        saved_msg = conv.messages.filter(role="assistant").order_by("-id").first()
        self.assertIsNotNone(saved_msg)
        self.assertTrue((saved_msg.metadata or {}).get("order_summary", {}).get("order_updated"))
