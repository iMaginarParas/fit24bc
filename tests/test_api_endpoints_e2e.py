import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

from app.main import app
from app.database import _build_seed_tables
from app.utils.fallback_db import FallbackStore, ResilientSupabaseProxy


class ApiEndpointsE2ETests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        store_path = str(Path(self.tmp_dir.name) / "test_fallback.json")
        store = FallbackStore(_build_seed_tables(), persist_path=store_path)
        self.proxy = ResilientSupabaseProxy(
            real_client=None,
            supabase_url="https://nonexistent.invalid",
            fallback_store=store,
        )
        self.client = TestClient(app)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_full_api_and_qr_lifecycle(self):
        modules = [
            "app.database",
            "app.routers.auth",
            "app.routers.addresses",
            "app.routers.catalog",
            "app.routers.coupons",
            "app.routers.orders",
            "app.routers.driver",
            "app.routers.vendor",
            "app.routers.admin",
            "app.routers.notifications",
        ]
        patchers = [patch(f"{m}.supabase_client", self.proxy) for m in modules]
        for p in patchers:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in patchers])

        # 1. Health & root
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "healthy")
        self.assertEqual(self.client.get("/").status_code, 200)

        # 2. Auth: send-otp -> verify-otp (reject invalid, accept issued) -> profile GET/PUT
        phone = "+919999912345"
        with patch("app.routers.auth.sms_service.send_otp_sms", new=AsyncMock(return_value={"success": True, "provider": "MockSMS"})):
            r_otp = self.client.post("/api/v1/auth/send-otp", json={"phone_number": phone})
            self.assertEqual(r_otp.status_code, 200)
            self.assertTrue(r_otp.json()["success"])

        from app.services.otp_service import otp_service
        norm_key = otp_service._normalize_phone(phone)
        issued_otp = otp_service._store[norm_key]["otp"]

        bad_ver = self.client.post("/api/v1/auth/verify-otp", json={"phone_number": phone, "otp": "0000"})
        self.assertEqual(bad_ver.status_code, 400)

        ok_ver = self.client.post("/api/v1/auth/verify-otp", json={"phone_number": phone, "otp": issued_otp})
        self.assertEqual(ok_ver.status_code, 200)
        user_id = ok_ver.json()["user"]["id"]
        headers = {"X-User-Id": user_id}

        r_prof_upd = self.client.put(
            "/api/v1/auth/profile",
            headers=headers,
            json={"full_name": "Aarav Sharma", "email": "aarav@iron1.in"},
        )
        self.assertEqual(r_prof_upd.status_code, 200)
        self.assertEqual(r_prof_upd.json()["full_name"], "Aarav Sharma")

        r_prof_get = self.client.get("/api/v1/auth/profile", headers=headers)
        self.assertEqual(r_prof_get.status_code, 200)
        self.assertEqual(r_prof_get.json()["email"], "aarav@iron1.in")

        # 3. Catalog, Coupons & Maps
        self.assertEqual(self.client.get("/api/v1/catalog/services").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/catalog/categories").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/catalog/items").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/coupons").status_code, 200)

        r_coup = self.client.post(
            "/api/v1/coupons/apply",
            headers=headers,
            json={"code": "FIRST50", "order_amount": 300.0},
        )
        self.assertEqual(r_coup.status_code, 200)
        self.assertTrue(r_coup.json()["valid"])
        self.assertEqual(r_coup.json()["discount_amount"], 100.0)

        self.assertEqual(self.client.get("/api/v1/maps/config").status_code, 200)

        # 4. Addresses CRUD
        r_addr = self.client.post(
            "/api/v1/addresses",
            headers=headers,
            json={
                "label": "Home",
                "flat_no": "402",
                "street_address": "Road No 12 Banjara Hills",
                "city": "Hyderabad",
                "pincode": "500034",
                "is_default": True,
            },
        )
        self.assertEqual(r_addr.status_code, 200)
        addr_id = r_addr.json()["id"]
        self.assertGreaterEqual(len(self.client.get("/api/v1/addresses", headers=headers).json()), 1)
        self.assertEqual(
            self.client.put(
                f"/api/v1/addresses/{addr_id}",
                headers=headers,
                json={
                    "label": "Work",
                    "flat_no": "501",
                    "street_address": "Hitec City",
                    "city": "Hyderabad",
                    "pincode": "500081",
                    "is_default": True,
                },
            ).status_code,
            200,
        )

        # 5. Full Order -> Vendor Assign -> Rider Pickup QR -> Trace x4 -> Stages -> Deliver OTP
        r_order = self.client.post(
            "/api/v1/orders",
            headers=headers,
            json={
                "service_id": "steam_press",
                "service_name": "Steam Iron",
                "pickup_date": "Today",
                "pickup_slot": "10:00 AM - 12:00 PM",
                "delivery_speed": "EXPRESS",
                "address_snapshot": {"name": "Aarav", "phone": phone, "flat_no": "402", "street_address": "Banjara Hills"},
                "subtotal": 200.0,
                "discount": 50.0,
                "delivery_fee": 0.0,
                "total_amount": 150.0,
                "payment_method": "COD",
                "items": [
                    {"item_id": "sp_m_shirt", "item_name": "Shirt", "quantity": 5, "unit_price": 12.0, "total_price": 60.0}
                ],
            },
        )
        self.assertEqual(r_order.status_code, 200)
        order_json = r_order.json()
        order_id = order_json["id"]
        order_num = order_json["order_number"]
        delivery_otp = order_json["delivery_otp"]
        self.assertTrue(order_num.startswith("IRN-"))
        self.assertIsNone(order_json.get("qr_code"))

        # Vendor assigns rider
        r_assign = self.client.post(
            f"/api/v1/vendor/orders/{order_id}/assign_rider",
            json={"driver_name": "Rajesh Kumar", "driver_phone": "+91 98765 43210", "driver_vehicle": "Activa"},
        )
        self.assertEqual(r_assign.status_code, 200)

        # Driver confirms pickup -> generates QR identity
        r_pick = self.client.post(
            f"/api/v1/driver/orders/{order_id}/confirm_pickup",
            json={"bag_tag": "BAG-E2E-77", "item_count": 5, "driver_name": "Rajesh Kumar", "driver_phone": "+91 98765 43210"},
        )
        self.assertEqual(r_pick.status_code, 200)
        qr_code = r_pick.json()["ticket"]["qr_code"]
        self.assertEqual(qr_code, f"IRON1|BAG:BAG-E2E-77|ORD:{order_num}")

        # Trace via ALL 4 surfaces (Customer, Driver, Vendor, Admin)
        for surface in ("orders", "driver", "vendor", "admin"):
            r_trace = self.client.get(f"/api/v1/{surface}/trace", params={"code": qr_code})
            self.assertEqual(r_trace.status_code, 200, f"{surface} trace failed: {r_trace.text}")
            self.assertEqual(r_trace.json()["order"]["id"], order_id)
            self.assertEqual(r_trace.json()["order"]["qr_code"], qr_code)

        # Customer timeline exposes QR
        r_tl = self.client.get(f"/api/v1/orders/{order_id}/timeline", headers=headers)
        self.assertEqual(r_tl.status_code, 200)
        self.assertEqual(r_tl.json()["qr_code"], qr_code)

        # Vendor advances stages & Admin inspects
        self.assertEqual(
            self.client.post(
                f"/api/v1/vendor/orders/{order_id}/advance_stage",
                json={"status": "STEAM_IRONING", "scanned_qr": qr_code},
            ).status_code,
            200,
        )
        self.assertEqual(self.client.get("/api/v1/vendor/queue").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/vendor/metrics").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/driver/orders").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/driver/stats").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/overview").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/orders").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/drivers").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/hubs").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/services").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/items").status_code, 200)

        # Driver starts delivery & verifies OTP
        self.assertEqual(
            self.client.post(f"/api/v1/driver/orders/{order_id}/start_delivery", json={}).status_code,
            200,
        )
        bad_deliv = self.client.post(
            f"/api/v1/driver/orders/{order_id}/verify_delivery",
            json={"otp": "0000"},
        )
        self.assertEqual(bad_deliv.status_code, 400)
        ok_deliv = self.client.post(
            f"/api/v1/driver/orders/{order_id}/verify_delivery",
            json={"otp": delivery_otp},
        )
        self.assertEqual(ok_deliv.status_code, 200)

        # Clean delete address
        self.assertEqual(self.client.delete(f"/api/v1/addresses/{addr_id}", headers=headers).status_code, 200)

        # 6. Canonical phone login reuses the exact same user_id & order history
        with patch("app.routers.auth.sms_service.send_otp_sms", new=AsyncMock(return_value={"success": True, "provider": "MockSMS"})):
            alt_phone = "9999912345"  # bare 10 digits instead of +91 prefix
            otp_service._store.clear()
            r_otp2 = self.client.post("/api/v1/auth/send-otp", json={"phone_number": alt_phone})
            self.assertEqual(r_otp2.status_code, 200)
            issued2 = otp_service._store[otp_service._normalize_phone(alt_phone)]["otp"]
            ok_ver2 = self.client.post("/api/v1/auth/verify-otp", json={"phone_number": alt_phone, "otp": issued2})
            self.assertEqual(ok_ver2.status_code, 200)
            self.assertEqual(ok_ver2.json()["user"]["id"], user_id)

        # 7. Driver Onboarding + Vendor Driver List + Franchise Model CRUD
        r_drv = self.client.post(
            "/api/v1/admin/drivers",
            json={"name": "Vikram Rathore", "phone": "9112233445", "vehicle": "Activa 6G", "zone": "Kota South"},
        )
        self.assertEqual(r_drv.status_code, 200)
        self.assertEqual(r_drv.json()["driver"]["phone"], "+91 9112233445")
        v_drivers = self.client.get("/api/v1/vendor/drivers").json()
        self.assertTrue(any(d.get("name") == "Vikram Rathore" for d in v_drivers))

        r_fr_create = self.client.post(
            "/api/v1/admin/franchises",
            json={
                "franchise_code": "FRN-JPR-01",
                "name": "IRON 1 Jaipur Vaishali Hub",
                "owner_name": "Rohit Mathur",
                "owner_phone": "9829000111",
                "city": "Jaipur",
                "zone": "Vaishali Nagar",
                "pincode": "302021",
                "royalty_percent": 12.0,
            },
        )
        self.assertEqual(r_fr_create.status_code, 200)
        fr_list = self.client.get("/api/v1/admin/franchises").json()
        self.assertTrue(any(f.get("franchise_code") == "FRN-JPR-01" for f in fr_list))
        self.assertEqual(
            self.client.put(
                "/api/v1/admin/franchises/frn-jpr-01",
                json={
                    "name": "IRON 1 Jaipur Master Hub",
                    "owner_name": "Rohit Mathur",
                    "owner_phone": "9829000111",
                    "city": "Jaipur",
                    "zone": "Vaishali Nagar",
                    "status": "ACTIVE",
                },
            ).status_code,
            200,
        )
        self.assertEqual(self.client.delete("/api/v1/admin/franchises/frn-jpr-01").status_code, 200)

        # 8. Push Notification Token Registration & FCM Payload Building
        for role, uid, ph, tok in [
            ("CUSTOMER", user_id, phone, "fcm-cust-tok-1"),
            ("DRIVER", "drv-9112233445", "+91 9112233445", "fcm-drv-tok-1"),
            ("VENDOR", "vendor-1", "+91 9351325466", "fcm-vend-tok-1"),
        ]:
            reg = self.client.post(
                "/api/v1/notifications/register-token",
                json={"app_role": role, "fcm_token": tok, "user_id": uid, "phone": ph},
            )
            self.assertEqual(reg.status_code, 200)
            self.assertTrue(reg.json()["success"])

        st_res = self.client.get("/api/v1/notifications/status")
        self.assertEqual(st_res.status_code, 200)
        self.assertEqual(st_res.json()["registered_devices"]["CUSTOMER"], 1)
        self.assertEqual(st_res.json()["registered_devices"]["DRIVER"], 1)
        self.assertEqual(st_res.json()["registered_devices"]["VENDOR"], 1)

        from app.services.push_service import push_service
        from types import SimpleNamespace
        captured_messages = []

        def _fake_multicast(multicast_msg):
            # Also exercise encoder to confirm AndroidNotification enums validate cleanly
            from firebase_admin._messaging_encoder import MessageEncoder
            MessageEncoder.encode_android(multicast_msg.android)
            captured_messages.append(multicast_msg)
            return SimpleNamespace(
                success_count=len(multicast_msg.tokens),
                failure_count=0,
                responses=[SimpleNamespace(success=True, exception=None) for _ in multicast_msg.tokens],
            )

        with patch.object(push_service, "_ensure_initialized", return_value=True), \
             patch("app.services.push_service.messaging.send_each_for_multicast", side_effect=_fake_multicast):
            test_push = self.client.post(
                "/api/v1/notifications/test",
                json={"app_role": "DRIVER", "phone": "9112233445"},
            )
            self.assertEqual(test_push.status_code, 200)
            self.assertTrue(test_push.json()["success"])
            self.assertEqual(len(captured_messages), 1)
            self.assertEqual(captured_messages[0].android.notification.channel_id, "iron1_rider_pickup_alerts_v2")

            sample_order = {
                "id": "ord-push-1",
                "order_number": "IRN-55555",
                "user_id": user_id,
                "status": "PICKUP_SCHEDULED",
                "pickup_date": "Today",
                "pickup_slot": "10:00 AM - 12:00 PM",
                "service_name": "Steam Iron",
                "driver_name": "Vikram Rathore",
                "driver_phone": "+91 9112233445",
                "address_snapshot": {"name": "Aarav Sharma", "phone": phone, "city": "Hyderabad"},
            }
            push_service.notify_workshop_new_order(self.proxy, sample_order)
            push_service.notify_driver_pickup_assigned(self.proxy, sample_order)
            push_service.notify_customer_order_status(self.proxy, sample_order)
            self.assertEqual(len(captured_messages), 4)

        unreg = self.client.post(
            "/api/v1/notifications/unregister-token",
            json={"app_role": "DRIVER", "fcm_token": "fcm-drv-tok-1"},
        )
        self.assertEqual(unreg.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/notifications/status").json()["registered_devices"]["DRIVER"], 0)
