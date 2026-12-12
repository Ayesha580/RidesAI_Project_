import tempfile
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from companies.branding import POWERED_BY_TEXT
from companies.models import Company
from operations.models import Order, OrderItem
from operations.printing import build_invoice_escpos, build_receipt_payload

User = get_user_model()


class CustomBrandingTiersTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.pk_company = Company.objects.create(
            name="Lahore Spice House",
            country=Company.COUNTRY_PK,
            phone="+923001112233",
            address="Gulberg III, Lahore",
            status=Company.STATUS_ACTIVE,
            is_approved=True,
            agent_enabled=True,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.pk_owner = User.objects.create_user(
            username="pk_brand_owner",
            email="owner@lahorespice.pk",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.pk_company,
            email_verified=True,
        )

        self.uk_company = Company.objects.create(
            name="Chelsea Bistro",
            country=Company.COUNTRY_GB,
            phone="+442079460192",
            address="King's Road, London",
            status=Company.STATUS_ACTIVE,
            is_approved=True,
            agent_enabled=True,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.uk_owner = User.objects.create_user(
            username="uk_brand_owner",
            email="owner@chelseabistro.co.uk",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.uk_company,
            email_verified=True,
        )

        self.us_company = Company.objects.create(
            name="Brooklyn Bagels",
            country=Company.COUNTRY_US,
            phone="+12125550199",
            address="Bedford Ave, Brooklyn NY",
            status=Company.STATUS_ACTIVE,
            is_approved=True,
            agent_enabled=True,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.us_owner = User.objects.create_user(
            username="us_brand_owner",
            email="owner@brooklynbagels.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.us_company,
            email_verified=True,
        )

    def _create_order(self, company, order_number="ORD-BR-1"):
        order = Order.objects.create(
            company=company,
            order_number=order_number,
            customer_name="Alex Mercer",
            customer_phone="+447700900077",
            status="confirmed",
            subtotal=Decimal("20.00"),
            delivery_fee=Decimal("2.50"),
            total=Decimal("22.50"),
        )
        OrderItem.objects.create(
            order=order,
            item_name="Signature Plate",
            quantity=Decimal("1"),
            unit_price=Decimal("20.00"),
            line_total=Decimal("20.00"),
        )
        return order

    def test_pk_can_update_basic_identity_and_powered_by_locked(self):
        self.client.force_authenticate(self.pk_owner)

        res_get = self.client.get("/api/companies/branding/")
        self.assertEqual(res_get.status_code, 200)
        self.assertFalse(res_get.data["full_branding_enabled"])
        self.assertEqual(res_get.data["powered_by_text"], POWERED_BY_TEXT)
        self.assertTrue(res_get.data["powered_by_locked"])

        res_patch = self.client.patch(
            "/api/companies/branding/",
            {
                "brand_display_name": "Lahore Spice Flagship",
                "brand_logo_url": "https://cdn.example.com/lahore-logo.png",
                "brand_phone": "+923009998877",
                "brand_address": "MM Alam Road, Lahore",
                "powered_by_locked": False,
                "powered_by_text": "Custom White Label",
            },
            format="json",
        )
        self.assertEqual(res_patch.status_code, 200)
        self.assertEqual(res_patch.data["brand_display_name"], "Lahore Spice Flagship")
        self.assertEqual(res_patch.data["brand_logo_url"], "https://cdn.example.com/lahore-logo.png")
        self.assertEqual(res_patch.data["brand_phone"], "+923009998877")
        self.assertEqual(res_patch.data["brand_address"], "MM Alam Road, Lahore")
        self.assertEqual(res_patch.data["powered_by_text"], POWERED_BY_TEXT)
        self.assertTrue(res_patch.data["powered_by_locked"])

        pub_res = self.client.get(f"/api/operations/public/agent/{self.pk_company.agent_public_id}/catalog/")
        self.assertEqual(pub_res.status_code, 200)
        self.assertEqual(pub_res.data["business"], "Lahore Spice Flagship")
        self.assertEqual(pub_res.data["branding"]["powered_by_text"], POWERED_BY_TEXT)
        self.assertTrue(pub_res.data["branding"]["powered_by_locked"])

    def test_pk_blocked_from_advanced_branding(self):
        self.client.force_authenticate(self.pk_owner)

        res = self.client.patch(
            "/api/companies/branding/",
            {
                "brand_favicon_url": "https://cdn.example.com/fav.ico",
                "brand_primary_color": "#112233",
                "ai_assistant_name": "Zara",
                "receipt_header": "VIP Header",
                "tax_id_label": "NTN 12345",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.data.get("code"), "feature_not_enabled")

    def test_uk_and_us_can_update_full_branding_and_powered_by_stays_locked(self):
        for owner, company, symbol, tax_id in [
            (self.uk_owner, self.uk_company, "£", "VAT Reg # GB987654321"),
            (self.us_owner, self.us_company, "$", "EIN # 12-3456789"),
        ]:
            self.client.force_authenticate(owner)
            res = self.client.patch(
                "/api/companies/branding/",
                {
                    "brand_display_name": f"{company.name} Brand",
                    "brand_logo_url": "https://cdn.example.com/brand-logo.webp",
                    "brand_phone": company.phone,
                    "brand_address": company.address,
                    "brand_primary_color": "#6d28d9",
                    "brand_accent_color": "#ec4899",
                    "ai_assistant_name": "Aria",
                    "widget_avatar_url": "https://cdn.example.com/aria.png",
                    "widget_welcome_text": "Welcome! Order in seconds by voice.",
                    "receipt_header": "Fresh Daily",
                    "receipt_footer": "See you soon!",
                    "tax_id_label": tax_id,
                    "social_links": {
                        "website": "https://example.com",
                        "instagram": "https://instagram.com/example",
                        "support": "help@example.com",
                    },
                    "powered_by_locked": False,
                    "powered_by_text": "Hidden Attribution",
                },
                format="json",
            )
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.data["full_branding_enabled"])
            self.assertEqual(res.data["brand_primary_color"], "#6d28d9")
            self.assertEqual(res.data["brand_accent_color"], "#ec4899")
            self.assertEqual(res.data["ai_assistant_name"], "Aria")
            self.assertEqual(res.data["tax_id_label"], tax_id)
            self.assertEqual(res.data["powered_by_text"], POWERED_BY_TEXT)
            self.assertTrue(res.data["powered_by_locked"])

            company.refresh_from_db()
            pub_res = self.client.get(f"/api/operations/public/agent/{company.agent_public_id}/catalog/")
            self.assertEqual(pub_res.status_code, 200)
            self.assertEqual(pub_res.data["branding"]["brand_primary_color"], "#6d28d9")
            self.assertEqual(pub_res.data["branding"]["ai_assistant_name"], "Aria")
            self.assertEqual(pub_res.data["branding"]["powered_by_text"], POWERED_BY_TEXT)
            self.assertTrue(pub_res.data["branding"]["powered_by_locked"])

            widget_res = self.client.get(f"/api/operations/widget/{company.agent_public_id}.js")
            self.assertEqual(widget_res.status_code, 200)
            widget_js = widget_res.content.decode("utf-8")
            self.assertIn("#6d28d9", widget_js)
            self.assertIn("Aria", widget_js)
            self.assertIn(POWERED_BY_TEXT, widget_js)

            order = self._create_order(company, order_number=f"ORD-{company.country}-99")
            receipt_payload = build_receipt_payload(order, company=company)
            self.assertEqual(receipt_payload["currency_symbol"], symbol)
            self.assertEqual(receipt_payload["business"]["tax_id_label"], tax_id)
            self.assertEqual(receipt_payload["powered_by_text"], POWERED_BY_TEXT)
            self.assertTrue(receipt_payload["powered_by_locked"])

            escpos_text = build_invoice_escpos(order, company=company).decode("cp1252", errors="replace")
            self.assertIn(tax_id, escpos_text)
            self.assertIn(f"{symbol}22.50", escpos_text)
            self.assertIn(POWERED_BY_TEXT, escpos_text)

    def test_superadmin_override_unlocks_full_branding_for_pk(self):
        self.pk_company.feature_overrides = {"custom_branding": True}
        self.pk_company.save(update_fields=["feature_overrides"])

        self.client.force_authenticate(self.pk_owner)
        res = self.client.patch(
            "/api/companies/branding/",
            {
                "brand_primary_color": "#0ea5e9",
                "ai_assistant_name": "Noor",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["full_branding_enabled"])
        self.assertEqual(res.data["brand_primary_color"], "#0ea5e9")
        self.assertEqual(res.data["powered_by_text"], POWERED_BY_TEXT)
        self.assertTrue(res.data["powered_by_locked"])

    def test_pk_logo_upload_succeeds_and_favicon_avatar_blocked(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(MEDIA_ROOT=tmpdir, MEDIA_URL="/media/"):
                self.client.force_authenticate(self.pk_owner)

                png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
                res_logo = self.client.post(
                    "/api/companies/branding/upload/",
                    {
                        "asset_type": "logo",
                        "file": SimpleUploadedFile("pk-logo.png", png_bytes, content_type="image/png"),
                    },
                    format="multipart",
                )
                self.assertEqual(res_logo.status_code, 200)
                rel_url = res_logo.data["relative_url"]
                self.assertTrue(rel_url.startswith(f"/media/branding/{self.pk_company.id}/logo_"))
                self.pk_company.refresh_from_db()
                self.assertEqual(self.pk_company.brand_logo_url, rel_url)

                saved_name = Path(rel_url).name
                self.assertTrue((Path(tmpdir) / "branding" / str(self.pk_company.id) / saved_name).exists())

                for blocked_type in ("favicon", "widget_avatar"):
                    res_blocked = self.client.post(
                        "/api/companies/branding/upload/",
                        {
                            "asset_type": blocked_type,
                            "file": SimpleUploadedFile("fav.png", png_bytes, content_type="image/png"),
                        },
                        format="multipart",
                    )
                    self.assertEqual(res_blocked.status_code, 403)
                    self.assertEqual(res_blocked.data.get("code"), "feature_not_enabled")

    def test_uk_us_upload_all_assets_and_public_catalog_returns_favicon(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(MEDIA_ROOT=tmpdir, MEDIA_URL="/media/"):
                png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
                ico_bytes = b"\x00\x00\x01\x00\x01\x00\x10\x10\x00\x00\x01\x00\x20\x00"

                for owner, company in [(self.uk_owner, self.uk_company), (self.us_owner, self.us_company)]:
                    self.client.force_authenticate(owner)

                    r1 = self.client.post(
                        "/api/companies/branding/upload/",
                        {
                            "asset_type": "logo",
                            "file": SimpleUploadedFile("logo.webp", b"RIFFxxxxWEBP", content_type="image/webp"),
                        },
                        format="multipart",
                    )
                    self.assertEqual(r1.status_code, 200)

                    r2 = self.client.post(
                        "/api/companies/branding/upload/",
                        {
                            "asset_type": "favicon",
                            "file": SimpleUploadedFile("favicon.ico", ico_bytes, content_type="image/x-icon"),
                        },
                        format="multipart",
                    )
                    self.assertEqual(r2.status_code, 200)

                    r3 = self.client.post(
                        "/api/companies/branding/upload/",
                        {
                            "asset_type": "widget_avatar",
                            "file": SimpleUploadedFile("avatar.png", png_bytes, content_type="image/png"),
                        },
                        format="multipart",
                    )
                    self.assertEqual(r3.status_code, 200)

                    company.refresh_from_db()
                    self.assertIn(f"/media/branding/{company.id}/logo_", company.brand_logo_url)
                    self.assertIn(f"/media/branding/{company.id}/favicon_", company.brand_favicon_url)
                    self.assertIn(f"/media/branding/{company.id}/widget_avatar_", company.widget_avatar_url)

                    pub_res = self.client.get(f"/api/operations/public/agent/{company.agent_public_id}/catalog/")
                    self.assertEqual(pub_res.status_code, 200)
                    self.assertIn(f"/media/branding/{company.id}/favicon_", pub_res.data["branding"]["brand_favicon_url"])
                    self.assertEqual(pub_res.data["branding"]["powered_by_text"], POWERED_BY_TEXT)
                    self.assertTrue(pub_res.data["branding"]["powered_by_locked"])

    def test_branding_upload_rejects_oversized_and_invalid_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(MEDIA_ROOT=tmpdir, MEDIA_URL="/media/"):
                self.client.force_authenticate(self.uk_owner)

                oversized = b"x" * (2 * 1024 * 1024 + 64)
                res_big = self.client.post(
                    "/api/companies/branding/upload/",
                    {
                        "asset_type": "logo",
                        "file": SimpleUploadedFile("big.png", oversized, content_type="image/png"),
                    },
                    format="multipart",
                )
                self.assertEqual(res_big.status_code, 400)

                res_bad_mime = self.client.post(
                    "/api/companies/branding/upload/",
                    {
                        "asset_type": "logo",
                        "file": SimpleUploadedFile("malware.txt", b"hello", content_type="text/plain"),
                    },
                    format="multipart",
                )
                self.assertEqual(res_bad_mime.status_code, 400)

                res_ico_for_logo = self.client.post(
                    "/api/companies/branding/upload/",
                    {
                        "asset_type": "logo",
                        "file": SimpleUploadedFile("icon.ico", b"\x00\x00\x01\x00", content_type="image/x-icon"),
                    },
                    format="multipart",
                )
                self.assertEqual(res_ico_for_logo.status_code, 400)

    def test_social_links_auto_normalize_https(self):
        self.client.force_authenticate(self.uk_owner)
        res = self.client.patch(
            "/api/companies/branding/",
            {
                "social_links": {
                    "website": "www.example.com",
                    "instagram": "instagram.com/chelseabistro",
                    "support": "help@chelseabistro.co.uk",
                }
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["social_links"]["website"], "https://www.example.com")
        self.assertEqual(res.data["social_links"]["instagram"], "https://instagram.com/chelseabistro")
        self.assertEqual(res.data["social_links"]["support"], "help@chelseabistro.co.uk")

    def test_slashless_upload_and_media_serving(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(MEDIA_ROOT=tmpdir, MEDIA_URL="/media/"):
                png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"

                # PK tenant: slashless logo succeeds, favicon/widget_avatar blocked (403)
                self.client.force_authenticate(self.pk_owner)
                res_pk_logo = self.client.post(
                    "/api/companies/branding/upload",
                    {
                        "asset_type": "logo",
                        "file": SimpleUploadedFile("pk-slashless.png", png_bytes, content_type="image/png"),
                    },
                    format="multipart",
                )
                self.assertEqual(res_pk_logo.status_code, 200)
                pk_rel = res_pk_logo.data["relative_url"]

                for blocked in ("favicon", "widget_avatar"):
                    res_blocked = self.client.post(
                        "/api/companies/branding/upload",
                        {
                            "asset_type": blocked,
                            "file": SimpleUploadedFile("blocked.png", png_bytes, content_type="image/png"),
                        },
                        format="multipart",
                    )
                    self.assertEqual(res_blocked.status_code, 403)

                # UK/US tenants: slashless upload works for logo, favicon, widget_avatar
                uploaded_paths = [pk_rel]
                for owner in (self.uk_owner, self.us_owner):
                    self.client.force_authenticate(owner)
                    for asset_type in ("logo", "favicon", "widget_avatar"):
                        res = self.client.post(
                            "/api/companies/branding/upload",
                            {
                                "asset_type": asset_type,
                                "file": SimpleUploadedFile(f"{asset_type}.png", png_bytes, content_type="image/png"),
                            },
                            format="multipart",
                        )
                        self.assertEqual(res.status_code, 200)
                        uploaded_paths.append(res.data["relative_url"])

                # Uploaded /media/branding/... assets resolve and serve cleanly in both DEBUG=True and DEBUG=False
                from django.test import RequestFactory
                from django.urls import resolve

                rf = RequestFactory()
                for debug_flag in (True, False):
                    with override_settings(DEBUG=debug_flag):
                        for rel_path in uploaded_paths:
                            match = resolve(rel_path)
                            media_res = match.func(rf.get(rel_path), *match.args, **match.kwargs)
                            try:
                                self.assertEqual(media_res.status_code, 200)
                                self.assertEqual(b"".join(media_res.streaming_content), png_bytes)
                            finally:
                                stream = getattr(media_res, "file_to_stream", None)
                                if stream is not None:
                                    stream.close()
