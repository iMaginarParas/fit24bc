import copy
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.main import app
from app.utils.qr_ticket import (
    build_pickup_ticket_payload,
    build_qr_code,
    enrich_order_ticket,
    normalize_bag_tag,
    parse_qr_lookup,
)


class _FakeResult:
    def __init__(self, data):
        self.data = data


class _FakeTableQuery:
    def __init__(self, db, table_name):
        self.db = db
        self.table_name = table_name
        self._op = "select"
        self._payload = None
        self._filters = []
        self._or_expr = None
        self._limit = None
        self._single = False

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def in_(self, col, vals):
        self._filters.append(("__in__", (col, vals)))
        return self

    def or_(self, expr):
        self._or_expr = expr
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, n):
        self._limit = n
        return self

    def single(self):
        self._single = True
        return self

    def _matches(self, row):
        for col, val in self._filters:
            if col == "__in__":
                c_name, allowed = val
                if row.get(c_name) not in allowed:
                    return False
            elif row.get(col) != val:
                return False
        if self._or_expr:
            clauses = [c.strip() for c in self._or_expr.split(",")]
            ok = False
            for clause in clauses:
                if ".eq." in clause:
                    c_name, c_val = clause.split(".eq.", 1)
                    if str(row.get(c_name, "")) == c_val:
                        ok = True
                        break
            if not ok:
                return False
        return True

    def execute(self):
        rows = self.db.setdefault(self.table_name, [])
        if self._op == "insert":
            to_insert = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for item in to_insert:
                rec = copy.deepcopy(item)
                rows.append(rec)
                inserted.append(copy.deepcopy(rec))
            return _FakeResult(inserted)

        if self._op == "update":
            if self.db.get("reject_qr_columns") and any(
                k in self._payload for k in ("bag_tag", "qr_code", "picked_up_count", "picked_up_at", "pickup_notes")
            ):
                raise RuntimeError("Could not find the 'bag_tag' column of 'orders' in the schema cache")
            updated = []
            for row in rows:
                if self._matches(row):
                    row.update(copy.deepcopy(self._payload))
                    updated.append(copy.deepcopy(row))
            return _FakeResult(updated)

        # select
        if self.db.get("reject_qr_columns"):
            for col, _val in self._filters:
                if col in ("bag_tag", "qr_code"):
                    raise RuntimeError(f"column orders.{col} does not exist")

        matched = [copy.deepcopy(r) for r in rows if self._matches(r)]
        if self.table_name == "orders":
            for m in matched:
                m["items"] = [copy.deepcopy(it) for it in self.db.get("order_items", []) if it.get("order_id") == m["id"]]
        if self._limit is not None:
            matched = matched[: self._limit]
        if self._single:
            return _FakeResult(matched[0] if matched else None)
        return _FakeResult(matched)


class _FakeSupabase:
    def __init__(self, initial_db):
        self.db = initial_db

    def table(self, name):
        return _FakeTableQuery(self.db, name)


class QrTicketTests(unittest.TestCase):
    def test_qr_generation_and_parsing(self):
        tag = normalize_bag_tag("bag-10482", "IRN-10482")
        self.assertEqual(tag, "BAG-10482")
        qr = build_qr_code(tag, "IRN-10482")
        self.assertEqual(qr, "IRON1|BAG:BAG-10482|ORD:IRN-10482")

        parsed = parse_qr_lookup(qr)
        self.assertEqual(parsed["bag_tag"], "BAG-10482")
        self.assertEqual(parsed["order_number"], "IRN-10482")
        self.assertEqual(parsed["qr_code"], qr)

        parsed_bag = parse_qr_lookup("bag-10482")
        self.assertEqual(parsed_bag["bag_tag"], "BAG-10482")

    def test_enrich_from_snapshot_fallback(self):
        order = {
            "id": "ord-1",
            "order_number": "IRN-9001",
            "status": "PICKED_UP",
            "address_snapshot": {
                "name": "Ravi",
                "pickup_ticket": {
                    "bag_tag": "BAG-9001",
                    "qr_code": "IRON1|BAG:BAG-9001|ORD:IRN-9001",
                    "picked_up_count": 7,
                    "picked_up_at": "2026-12-18T12:00:00Z",
                },
            },
        }
        enriched = enrich_order_ticket(order)
        self.assertEqual(enriched["bag_tag"], "BAG-9001")
        self.assertEqual(enriched["qr_code"], "IRON1|BAG:BAG-9001|ORD:IRN-9001")
        self.assertEqual(enriched["picked_up_count"], 7)

    def test_end_to_end_pickup_ticket_and_trace_with_and_without_migration(self):
        for reject_qr_columns in (False, True):
            db = {
                "reject_qr_columns": reject_qr_columns,
                "orders": [
                    {
                        "id": "11111111-1111-1111-1111-111111111111",
                        "order_number": "IRN-55210",
                        "user_id": "user-123",
                        "service_id": "steam_press",
                        "service_name": "Steam Iron",
                        "status": "PICKUP_SCHEDULED",
                        "pickup_date": "Today",
                        "pickup_slot": "10:00 AM - 12:00 PM",
                        "delivery_speed": "REGULAR",
                        "address_snapshot": {"name": "Aarav", "flat_no": "101", "street_address": "Road 12"},
                        "subtotal": 120.0,
                        "discount": 0.0,
                        "delivery_fee": 35.0,
                        "total_amount": 155.0,
                        "payment_method": "COD",
                        "payment_status": "PENDING",
                        "delivery_otp": "4321",
                        "driver_name": "Rajesh",
                        "driver_phone": "+91 98765 43210",
                        "created_at": "2026-12-18T10:00:00+00:00",
                    }
                ],
                "order_items": [
                    {
                        "order_id": "11111111-1111-1111-1111-111111111111",
                        "item_id": "sp_m_shirt",
                        "item_name": "Shirt",
                        "quantity": 5,
                        "unit_price": 12.0,
                        "total_price": 60.0,
                    }
                ],
                "order_timeline": [],
            }
            fake_sb = _FakeSupabase(db)
            client = TestClient(app)

            with (
                patch("app.routers.driver.supabase_client", fake_sb),
                patch("app.routers.vendor.supabase_client", fake_sb),
                patch("app.routers.admin.supabase_client", fake_sb),
                patch("app.routers.orders.supabase_client", fake_sb),
            ):
                # 1. Rider confirms pickup & generates ticket + QR
                res_pick = client.post(
                    "/api/v1/driver/orders/11111111-1111-1111-1111-111111111111/confirm_pickup",
                    json={
                        "bag_tag": "BAG-55210",
                        "item_count": 6,
                        "driver_notes": "1 extra kurta added at doorstep",
                        "driver_name": "Rajesh",
                        "driver_phone": "+91 98765 43210",
                    },
                )
                self.assertEqual(res_pick.status_code, 200, res_pick.text)
                body = res_pick.json()
                self.assertTrue(body["success"])
                expected_qr = "IRON1|BAG:BAG-55210|ORD:IRN-55210"
                self.assertEqual(body["ticket"]["bag_tag"], "BAG-55210")
                self.assertEqual(body["ticket"]["qr_code"], expected_qr)
                self.assertEqual(body["order"]["picked_up_count"], 6)
                self.assertEqual(body["order"]["qr_code"], expected_qr)

                # 2. Vendor traces bag via canonical QR string
                res_v = client.get("/api/v1/vendor/trace", params={"code": expected_qr})
                self.assertEqual(res_v.status_code, 200, res_v.text)
                self.assertEqual(res_v.json()["order"]["id"], "11111111-1111-1111-1111-111111111111")
                self.assertEqual(res_v.json()["ticket"]["bag_tag"], "BAG-55210")

                # 3. Admin traces bag via Bag Tag & searches orders by QR
                res_a = client.get("/api/v1/admin/trace", params={"code": "BAG-55210"})
                self.assertEqual(res_a.status_code, 200, res_a.text)
                self.assertEqual(res_a.json()["order"]["qr_code"], expected_qr)

                res_search = client.get("/api/v1/admin/orders", params={"search": "BAG-55210"})
                self.assertEqual(res_search.status_code, 200)
                self.assertEqual(len(res_search.json()), 1)
                self.assertEqual(res_search.json()[0]["qr_code"], expected_qr)

                # 4. Customer app timeline exposes QR identity
                res_tl = client.get(
                    "/api/v1/orders/11111111-1111-1111-1111-111111111111/timeline",
                    headers={"X-User-Id": "user-123"},
                )
                self.assertEqual(res_tl.status_code, 200, res_tl.text)
                self.assertEqual(res_tl.json()["qr_code"], expected_qr)
                self.assertEqual(res_tl.json()["bag_tag"], "BAG-55210")

                # 5. Customer trace endpoint finds order by QR
                res_ord_trace = client.get("/api/v1/orders/trace", params={"code": expected_qr})
                self.assertEqual(res_ord_trace.status_code, 200, res_ord_trace.text)
                self.assertEqual(res_ord_trace.json()["order"]["order_number"], "IRN-55210")


if __name__ == "__main__":
    unittest.main()
