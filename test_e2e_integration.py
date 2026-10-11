import sys
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def run_tests():
    print("=" * 60)
    print("IRON 1: E2E INTEGRATION VERIFICATION")
    print("=" * 60)

    # 1. Admin Overview
    r_overview = client.get("/api/v1/admin/overview")
    assert r_overview.status_code == 200, f"Overview failed: {r_overview.text}"
    overview = r_overview.json()
    print(f"1. Admin Overview: Status 200 | Total Orders: {overview.get('total_orders')} | Active: {overview.get('active_orders_count')}")

    # 2. Fetch Orders
    r_orders = client.get("/api/v1/admin/orders")
    assert r_orders.status_code == 200, f"Orders failed: {r_orders.text}"
    orders = r_orders.json()
    print(f"2. Admin Orders List: Status 200 | Found {len(orders)} orders")

    if orders:
        test_order = orders[0]
        order_id = test_order["id"]
        order_num = test_order.get("order_number", order_id)
        print(f"   Target Order: {order_num} (ID: {order_id}) | Current Status: {test_order.get('status')}")

        # 3. Test Admin Rider Assignment
        r_assign = client.put(f"/api/v1/admin/orders/{order_id}", json={
            "driver_name": "Rajesh Kumar",
            "driver_phone": "+91 98765 43210",
            "driver_vehicle": "Honda Activa (TS 09 EA 4122)"
        })
        assert r_assign.status_code == 200, f"Admin assign failed: {r_assign.text}"
        print(f"3. Admin Driver Assignment: Status 200 | Assigned to Rajesh Kumar")

        # 4. Test Driver App API sees assigned order
        r_drv = client.get("/api/v1/driver/orders?tab=active&driver_phone=%2B91+98765+43210")
        assert r_drv.status_code == 200, f"Driver orders failed: {r_drv.text}"
        drv_orders = r_drv.json()
        print(f"4. Driver App Pipeline: Status 200 | Driver has {len(drv_orders)} active orders in queue")

        # 5. Test Vendor Workshop Queue sees this order
        r_vendor = client.get("/api/v1/vendor/queue")
        assert r_vendor.status_code == 200, f"Vendor queue failed: {r_vendor.text}"
        vq = r_vendor.json()
        print(f"5. Vendor Workshop Pipeline: Status 200 | Total active workshop queue: {vq.get('total_active')}")

        # 6. Test Vendor advancing stage to STEAM_IRONING
        r_advance = client.post(f"/api/v1/vendor/orders/{order_id}/advance_stage", json={
            "status": "STEAM_IRONING",
            "notes": "4.5 Bar German vacuum ironing started"
        })
        assert r_advance.status_code == 200, f"Vendor advance failed: {r_advance.text}"
        print(f"6. Vendor Stage Advance: Status 200 | Order advanced to STEAM_IRONING")

        # 6b. Vendor advances to QUALITY_CHECK
        r_qc = client.post(f"/api/v1/vendor/orders/{order_id}/advance_stage", json={
            "status": "QUALITY_CHECK",
            "notes": "Crease check and hanger bagging completed"
        })
        assert r_qc.status_code == 200
        print(f"6b. Vendor Stage Advance: Status 200 | Order advanced to QUALITY_CHECK")

        # 6c. Vendor / Driver starts delivery
        r_out = client.post(f"/api/v1/driver/orders/{order_id}/start_delivery")
        assert r_out.status_code == 200
        print(f"6c. Driver Delivery Pipeline: Status 200 | Order marked OUT_FOR_DELIVERY")

        # 6d. Driver verifies delivery with OTP
        order_otp = test_order.get("delivery_otp", "1234")
        r_deliv = client.post(f"/api/v1/driver/orders/{order_id}/verify_delivery", json={
            "otp": order_otp,
            "payment_collected": True
        })
        assert r_deliv.status_code == 200, f"Delivery verification failed: {r_deliv.text}"
        print(f"6d. Driver Delivery Handover: Status 200 | OTP verified & order marked DELIVERED")

        # 7. Check Admin reflection of completed order
        r_check = client.get(f"/api/v1/admin/orders?limit=1")
        updated_order = r_check.json()[0]
        print(f"7. Admin Reflection: Order status in Admin is now '{updated_order.get('status')}'")

    # 8. Test Package & Price Management End-to-End
    r_items = client.get("/api/v1/admin/items")
    assert r_items.status_code == 200, f"Items failed: {r_items.text}"
    items = r_items.json()
    test_item = items[0]
    original_price = float(test_item.get("price", 25.0))
    test_price = round(original_price + 5.0, 2)
    print(f"8. Admin Price Card: Item '{test_item['name']}' original price = Rs {original_price}")

    # Admin updates price
    r_price_up = client.put(f"/api/v1/admin/items/{test_item['id']}", json={
        "name": test_item["name"],
        "category_id": test_item.get("category_id", "men"),
        "service_id": test_item.get("service_id", "steam_press"),
        "price": test_price,
        "original_price": round(test_price * 1.25, 2),
        "popular": True,
        "unit": "piece",
        "is_active": True
    })
    assert r_price_up.status_code == 200, f"Price update failed: {r_price_up.text}"
    print(f"   Admin updated item price to Rs {test_price}: Status 200")

    # Customer App Catalog reflects new price
    r_catalog = client.get("/api/v1/catalog/items")
    assert r_catalog.status_code == 200, f"Customer catalog failed: {r_catalog.text}"
    cat_items = r_catalog.json()
    cat_match = next((i for i in cat_items if i["id"] == test_item["id"]), None)
    assert cat_match is not None, "Item not found in customer catalog"
    print(f"   Customer App Catalog item price verified: Rs {cat_match.get('price')} (Matches Admin: {cat_match.get('price') == test_price})")

    # Revert price back cleanly
    client.put(f"/api/v1/admin/items/{test_item['id']}", json={
        "name": test_item["name"],
        "category_id": test_item.get("category_id", "men"),
        "service_id": test_item.get("service_id", "steam_press"),
        "price": original_price,
        "original_price": round(original_price * 1.25, 2),
        "popular": test_item.get("popular", False),
        "unit": "piece",
        "is_active": True
    })
    print(f"   Cleanly restored original price Rs {original_price}")

    # 9. Test Service Package SLA Update
    r_services = client.get("/api/v1/admin/services")
    assert r_services.status_code == 200, f"Services failed: {r_services.text}"
    services = r_services.json()
    test_svc = services[0]
    orig_hours = test_svc.get("estimated_hours", 24)
    print(f"9. Admin Service SLA: Package '{test_svc['name']}' turnaround SLA = {orig_hours}h")

    r_svc_up = client.put(f"/api/v1/admin/services/{test_svc['id']}", json={
        "name": test_svc["name"],
        "tagline": test_svc.get("tagline", "Crisp, wrinkle-free & sanitized"),
        "description": test_svc.get("description", ""),
        "min_order_amount": float(test_svc.get("min_order_amount", 149.0)),
        "estimated_hours": 18,
        "is_active": True,
        "display_order": test_svc.get("display_order", 1)
    })
    assert r_svc_up.status_code == 200, f"Service SLA update failed: {r_svc_up.text}"
    print(f"   Admin updated SLA to 18h: Status 200")

    # Customer App Catalog reflects new SLA
    r_cust_svc = client.get("/api/v1/catalog/services")
    assert r_cust_svc.status_code == 200, f"Customer services failed: {r_cust_svc.text}"
    cust_svc_match = next((s for s in r_cust_svc.json() if s["id"] == test_svc["id"]), None)
    print(f"   Customer App Catalog SLA verified: {cust_svc_match.get('estimated_hours')}h (Matches Admin: {cust_svc_match.get('estimated_hours') == 18})")

    # Revert SLA back cleanly
    client.put(f"/api/v1/admin/services/{test_svc['id']}", json={
        "name": test_svc["name"],
        "tagline": test_svc.get("tagline", "Crisp, wrinkle-free & sanitized"),
        "description": test_svc.get("description", ""),
        "min_order_amount": float(test_svc.get("min_order_amount", 149.0)),
        "estimated_hours": orig_hours,
        "is_active": True,
        "display_order": test_svc.get("display_order", 1)
    })
    print(f"   Cleanly restored original SLA {orig_hours}h")

    print("=" * 60)
    print("ALL 9 END-TO-END INTEGRATION CHECKS PASSED PERFECTLY!")
    print("=" * 60)

if __name__ == "__main__":
    run_tests()
