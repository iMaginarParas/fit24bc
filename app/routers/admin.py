from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Body
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime, timezone
import uuid
from app.database import supabase_client, MOCK_SERVICES, MOCK_ITEMS, CATALOG_OVERRIDES, SERVICE_OVERRIDES
from app.services.push_service import push_service
from app.utils.qr_ticket import (
    enrich_order_ticket,
    enrich_orders_list,
    order_matches_lookup,
    parse_qr_lookup,
    trace_order_in_supabase,
)
from app.utils.ops_store import (
    exec_with_table_fallback,
    format_indian_phone,
    get_merged_drivers,
    phone_last10,
    upsert_driver_directory,
)

router = APIRouter(prefix="/admin", tags=["Admin Control Center"])


class OrderUpdatePayload(BaseModel):
    status: Optional[str] = None
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    driver_vehicle: Optional[str] = None
    payment_status: Optional[str] = None


class DriverRegisterPayload(BaseModel):
    name: str
    phone: str
    vehicle: str
    zone: Optional[str] = "Metro Operations"
    franchise_id: Optional[str] = None
    status: Optional[str] = "ONLINE"
    is_active: bool = True


class FranchisePayload(BaseModel):
    franchise_code: Optional[str] = None
    name: str
    owner_name: str
    owner_phone: str
    owner_email: Optional[str] = ""
    city: str = "Hyderabad"
    zone: str = "Central Zone"
    pincode: Optional[str] = ""
    address: Optional[str] = ""
    tier: str = "FLAGSHIP_HUB"
    status: str = "ACTIVE"
    royalty_percent: float = 12.0
    setup_fee: float = 250000.0
    monthly_capacity_pieces: int = 15000
    linked_hub_id: Optional[str] = None
    notes: Optional[str] = ""


def _require_supabase():
    if not supabase_client:
        raise HTTPException(status_code=503, detail="Database not connected. Please configure Supabase credentials.")


@router.get("/overview")
def get_admin_overview():
    """Returns high-level analytics for the entire ecosystem (Customer, Driver, Vendor)."""
    _require_supabase()
    try:
        orders_res = supabase_client.table("orders").select("id, status, total_amount, delivery_speed, driver_phone, created_at").execute()
        all_orders = orders_res.data or []

        total_orders = len(all_orders)
        active_orders = [o for o in all_orders if o.get("status") not in ["DELIVERED", "CANCELLED"]]
        completed_orders = [o for o in all_orders if o.get("status") == "DELIVERED"]
        express_orders = [o for o in active_orders if o.get("delivery_speed") == "EXPRESS"]
        total_revenue = sum(float(o.get("total_amount") or 0) for o in all_orders if o.get("status") == "DELIVERED")

        # Counts by status
        status_counts = {}
        for o in all_orders:
            st = o.get("status", "UNKNOWN")
            status_counts[st] = status_counts.get(st, 0) + 1

        # Customer count from profiles
        cust_res = supabase_client.table("profiles").select("id", count="exact").execute()
        total_customers = cust_res.count or len(cust_res.data or []) or 0

        # Dynamic active riders count including registered fleet + distinct assigned drivers
        merged_drivers = get_merged_drivers(supabase_client, all_orders)
        active_riders_online = len([d for d in merged_drivers if d.get("status") == "ONLINE"]) or len(merged_drivers)

        franchises_res = exec_with_table_fallback(
            supabase_client,
            "franchises",
            lambda t: t.select("id, status").execute(),
        )
        all_franchises = franchises_res.data or []
        active_franchises = [f for f in all_franchises if f.get("status") == "ACTIVE"]

        return {
            "total_orders": total_orders,
            "active_orders_count": len(active_orders),
            "completed_orders_count": len(completed_orders),
            "express_orders_count": len(express_orders),
            "total_revenue": round(total_revenue, 2),
            "total_customers": total_customers,
            "active_riders_online": active_riders_online,
            "active_workshop_hubs": len(active_franchises),
            "total_franchises": len(all_franchises),
            "active_franchises_count": len(active_franchises),
            "status_breakdown": status_counts,
        }
    except Exception as e:
        print(f"[ADMIN OVERVIEW ERROR] {e}")
        return {
            "total_orders": 0,
            "active_orders_count": 0,
            "completed_orders_count": 0,
            "express_orders_count": 0,
            "total_revenue": 0.0,
            "total_customers": 0,
            "active_riders_online": 0,
            "active_workshop_hubs": 0,
            "total_franchises": 0,
            "active_franchises_count": 0,
            "status_breakdown": {}
        }


@router.get("/orders")
def get_all_orders(
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(50)
):
    """Returns all orders across all customers with search and status filtering."""
    _require_supabase()
    try:
        query = supabase_client.table("orders").select("*, items:order_items(*)").order("created_at", desc=True)
        if status and status != "ALL":
            query = query.eq("status", status)
        
        res = query.limit(limit).execute()
        data = enrich_orders_list(res.data or [])

        if search:
            s = search.lower().strip()
            lookup = parse_qr_lookup(search)
            data = [
                o for o in data
                if s in (o.get("order_number") or "").lower()
                or s in (o.get("bag_tag") or "").lower()
                or s in (o.get("qr_code") or "").lower()
                or s in str(o.get("address_snapshot") or {}).lower()
                or s in (o.get("driver_name") or "").lower()
                or order_matches_lookup(o, lookup)
            ]

        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/trace")
def admin_trace_bag_query(code: str = Query(..., description="Scanned QR payload, bag tag, or order number")):
    """Traces any bag/order in Admin Control Center by QR code, bag tag, or order number."""
    return admin_trace_bag(code)


@router.get("/trace/{code:path}")
def admin_trace_bag(code: str):
    """Traces any bag/order in Admin Control Center by QR code, bag tag, order number, or ID."""
    _require_supabase()
    try:
        traced = trace_order_in_supabase(supabase_client, code)
        if not traced:
            raise HTTPException(status_code=404, detail=f"No bag or order found matching '{code}'")
        return {"success": True, **traced}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/orders/{order_id}")
def update_order(order_id: str, payload: OrderUpdatePayload, background_tasks: BackgroundTasks):
    """Admin override to update status, assign drivers, or update payment."""
    _require_supabase()
    try:
        update_data = {}
        if payload.status:
            update_data["status"] = payload.status
        if payload.driver_name is not None:
            update_data["driver_name"] = payload.driver_name.strip()
        if payload.driver_phone is not None:
            norm_phone = format_indian_phone(payload.driver_phone)
            update_data["driver_phone"] = norm_phone
            if norm_phone:
                upsert_driver_directory(
                    supabase_client,
                    name=payload.driver_name or "Rider",
                    phone=norm_phone,
                    vehicle=payload.driver_vehicle,
                )
        if payload.driver_vehicle is not None:
            update_data["driver_vehicle"] = payload.driver_vehicle
        if payload.payment_status:
            update_data["payment_status"] = payload.payment_status

        res = supabase_client.table("orders").update(update_data).or_(f"id.eq.{order_id},order_number.eq.{order_id}").execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Order not found")
        enriched = enrich_order_ticket(res.data[0])
        try:
            if payload.driver_phone or payload.status == "PICKUP_SCHEDULED":
                background_tasks.add_task(push_service.notify_driver_pickup_assigned, supabase_client, enriched)
            if payload.status == "OUT_FOR_DELIVERY" and (enriched.get("driver_phone") or "").strip():
                background_tasks.add_task(push_service.notify_driver_delivery_assigned, supabase_client, enriched)
            if payload.status or payload.driver_phone:
                background_tasks.add_task(push_service.notify_customer_order_status, supabase_client, enriched)
        except Exception as push_exc:
            print(f"[ADMIN PUSH NOTICE] {push_exc}")
        return {"success": True, "order": enriched}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/drivers")
def get_fleet_riders():
    """Returns registered fleet riders merged with live order assignment metrics."""
    _require_supabase()
    try:
        return get_merged_drivers(supabase_client)
    except Exception as e:
        print(f"[ADMIN GET DRIVERS ERROR] {e}")
        return []


@router.post("/drivers")
def register_new_driver(payload: DriverRegisterPayload):
    """Admin endpoint to onboard/register a new delivery rider into the fleet."""
    _require_supabase()
    rec = upsert_driver_directory(
        supabase_client,
        name=payload.name,
        phone=payload.phone,
        vehicle=payload.vehicle,
        zone=payload.zone,
        franchise_id=payload.franchise_id,
        status=payload.status or "ONLINE",
    )
    if not rec:
        raise HTTPException(status_code=400, detail="Valid rider name and phone number are required.")
    return {"success": True, "message": f"Rider {rec['name']} registered in fleet", "driver": rec}


@router.put("/drivers/{driver_id}")
def update_registered_driver(driver_id: str, payload: DriverRegisterPayload):
    """Updates an existing fleet rider's details or status."""
    _require_supabase()
    now_iso = datetime.now(timezone.utc).isoformat()
    updates = {
        "name": payload.name.strip(),
        "phone": format_indian_phone(payload.phone) or payload.phone.strip(),
        "vehicle": payload.vehicle.strip(),
        "zone": (payload.zone or "Metro Operations").strip(),
        "franchise_id": payload.franchise_id,
        "status": payload.status or "ONLINE",
        "is_active": payload.is_active,
        "updated_at": now_iso,
    }
    res = exec_with_table_fallback(
        supabase_client,
        "drivers",
        lambda t: t.update(updates).eq("id", driver_id).execute(),
    )
    if not res.data:
        rec = upsert_driver_directory(
            supabase_client,
            name=updates["name"],
            phone=updates["phone"],
            vehicle=updates["vehicle"],
            zone=updates["zone"],
            franchise_id=updates["franchise_id"],
            status=updates["status"],
        )
        return {"success": True, "driver": rec}
    return {"success": True, "driver": res.data[0]}


@router.delete("/drivers/{driver_id}")
def remove_registered_driver(driver_id: str):
    """Deactivates/removes a driver from the active fleet directory."""
    _require_supabase()
    exec_with_table_fallback(
        supabase_client,
        "drivers",
        lambda t: t.delete().eq("id", driver_id).execute(),
    )
    return {"success": True, "message": "Rider removed from fleet"}


@router.get("/hubs")
def get_workshop_hubs():
    """Returns live workshop hubs derived from registered Franchises and real database orders."""
    _require_supabase()
    try:
        fr_res = exec_with_table_fallback(
            supabase_client,
            "franchises",
            lambda t: t.select("*").order("created_at", desc=True).execute(),
        )
        franchises = fr_res.data or []
        if not franchises:
            return []

        orders_res = (
            supabase_client.table("orders")
            .select("id, status, picked_up_count, address_snapshot, items:order_items(quantity)")
            .execute()
        )
        all_orders = orders_res.data or []

        hubs = []
        for fr in franchises:
            city_l = (fr.get("city") or "").strip().lower()
            pincode = (fr.get("pincode") or "").strip()
            matched = []
            for o in all_orders:
                snap = o.get("address_snapshot") or {}
                o_pin = (snap.get("pincode") or "").strip()
                o_city = (snap.get("city") or "").strip().lower()
                if (pincode and o_pin == pincode) or (city_l and city_l in o_city):
                    matched.append(o)

            total_pieces = 0
            for o in matched:
                if o.get("picked_up_count"):
                    total_pieces += int(o.get("picked_up_count") or 0)
                else:
                    for it in (o.get("items") or []):
                        total_pieces += int(it.get("quantity") or 0)

            monthly_cap = int(fr.get("monthly_capacity_pieces") or 15000)
            owner_name = (fr.get("owner_name") or "").strip()
            owner_phone = (fr.get("owner_phone") or "").strip()
            manager_label = f"{owner_name} ({owner_phone})" if (owner_name and owner_phone) else (owner_name or owner_phone or "Partner Desk")

            hubs.append({
                "id": fr.get("linked_hub_id") or fr.get("franchise_code") or fr.get("id"),
                "name": fr.get("name") or "Workshop Hub",
                "address": (fr.get("address") or "").strip() or f"{fr.get('zone') or ''}, {fr.get('city') or ''}".strip(", "),
                "manager": manager_label,
                "status": fr.get("status") or "ACTIVE",
                "in_pressing": len([o for o in matched if o.get("status") in ["PICKED_UP", "STEAM_IRONING"]]),
                "in_qc": len([o for o in matched if o.get("status") == "QUALITY_CHECK"]),
                "ready_dispatch": len([o for o in matched if o.get("status") == "OUT_FOR_DELIVERY"]),
                "orders_matched": len(matched),
                "daily_capacity_pieces": max(1, monthly_cap // 30),
                "pieces_processed_today": total_pieces,
            })
        return hubs
    except Exception as e:
        print(f"[ADMIN GET HUBS ERROR] {e}")
        return []


# ============================================================
# PACKAGE & PRICE MANAGEMENT ENDPOINTS (ADMIN ROLE)
# ============================================================

class ItemCreateOrUpdate(BaseModel):
    name: str
    category_id: str
    service_id: str
    price: float
    original_price: Optional[float] = None
    popular: Optional[bool] = False
    unit: Optional[str] = "piece"
    is_active: Optional[bool] = True


class ServicePackageCreateOrUpdate(BaseModel):
    name: str
    tagline: Optional[str] = None
    description: Optional[str] = None
    min_order_amount: float
    estimated_hours: int
    is_active: Optional[bool] = True
    display_order: Optional[int] = 1


@router.get("/items")
def admin_get_all_items():
    """Returns all real items in the database catalog for admin price management."""
    _require_supabase()
    try:
        res = supabase_client.table("items").select("*").order("name").execute()
        items = [dict(it) for it in (res.data or [])]
        # Overlay any dynamic Admin overrides
        for it in items:
            if it.get("id") in CATALOG_OVERRIDES:
                it.update(CATALOG_OVERRIDES[it["id"]])
        return items
    except Exception as e:
        print(f"Supabase admin_get_all_items error: {e}")
        return []


@router.post("/items")
def admin_create_item(payload: ItemCreateOrUpdate):
    """Creates a new garment or item in the price list."""
    import uuid
    item_id = f"item_{payload.name.lower().replace(' ', '_')}_{str(uuid.uuid4())[:6]}"
    data = {
        "id": item_id,
        "name": payload.name,
        "category_id": payload.category_id,
        "service_id": payload.service_id,
        "price": payload.price,
        "original_price": payload.original_price or round(payload.price * 1.25, 2),
        "popular": payload.popular,
        "unit": payload.unit or "piece",
        "is_active": payload.is_active
    }
    CATALOG_OVERRIDES[item_id] = data
    MOCK_ITEMS.append(data)

    if supabase_client:
        try:
            res = supabase_client.table("items").insert(data).execute()
            if res.data:
                return {"success": True, "message": f"Item '{payload.name}' created in database", "item": res.data[0]}
        except Exception as e:
            print(f"Supabase insert item warning (RLS or schema): {e}")

    return {"success": True, "message": f"Item '{payload.name}' created in catalog", "item": data}


@router.put("/items/{item_id}")
def admin_update_item(item_id: str, payload: ItemCreateOrUpdate):
    """Updates the price, original price, name, or popular badge of an item."""
    update_data = {
        "id": item_id,
        "name": payload.name,
        "category_id": payload.category_id,
        "service_id": payload.service_id,
        "price": payload.price,
        "original_price": payload.original_price,
        "popular": payload.popular,
        "unit": payload.unit or "piece",
        "is_active": payload.is_active
    }
    # Always update live overrides so Customer & Admin apps reflect price immediately
    CATALOG_OVERRIDES[item_id] = update_data
    for it in MOCK_ITEMS:
        if it.get("id") == item_id:
            it.update(update_data)

    db_persisted = False
    if supabase_client:
        try:
            res = supabase_client.table("items").update(update_data).eq("id", item_id).execute()
            if res.data:
                db_persisted = True
            else:
                # If row didn't exist in Supabase yet, attempt insert
                res_ins = supabase_client.table("items").insert(update_data).execute()
                if res_ins.data:
                    db_persisted = True
        except Exception as e:
            print(f"Supabase update item note: {e}")

    status_note = "Persisted to database" if db_persisted else "Live in app catalog"
    return {
        "success": True,
        "message": f"Price updated to ₹{payload.price} ({status_note})",
        "item": update_data,
        "db_persisted": db_persisted
    }


@router.delete("/items/{item_id}")
def admin_delete_item(item_id: str):
    """Deletes or deactivates an item from the price list."""
    if item_id in CATALOG_OVERRIDES:
        del CATALOG_OVERRIDES[item_id]

    if supabase_client:
        try:
            supabase_client.table("items").delete().eq("id", item_id).execute()
        except Exception as e:
            print(f"Supabase delete note: {e}")

    return {"success": True, "message": "Item removed from price list"}


@router.get("/services")
def admin_get_all_services():
    """Returns all real service packages from the database for admin management."""
    _require_supabase()
    try:
        res = supabase_client.table("services").select("*").order("display_order").execute()
        services = [dict(s) for s in (res.data or [])]
        # Overlay live dynamic overrides
        for s in services:
            if s.get("id") in SERVICE_OVERRIDES:
                s.update(SERVICE_OVERRIDES[s["id"]])
        return services
    except Exception as e:
        print(f"Supabase admin_get_all_services error: {e}")
        return []


@router.post("/services")
def admin_create_service(payload: ServicePackageCreateOrUpdate):
    """Creates a new service package or subscription bundle."""
    import uuid
    service_id = f"pkg_{payload.name.lower().replace(' ', '_')}_{str(uuid.uuid4())[:6]}"
    data = {
        "id": service_id,
        "name": payload.name,
        "tagline": payload.tagline or "Quality fabric care",
        "description": payload.description or "",
        "min_order_amount": payload.min_order_amount,
        "estimated_hours": payload.estimated_hours,
        "is_active": payload.is_active,
        "display_order": payload.display_order or 1
    }
    SERVICE_OVERRIDES[service_id] = data
    MOCK_SERVICES.append(data)

    if supabase_client:
        try:
            res = supabase_client.table("services").insert(data).execute()
            if res.data:
                return {"success": True, "message": f"Package '{payload.name}' created in database", "service": res.data[0]}
        except Exception as e:
            print(f"Supabase insert service note: {e}")

    return {"success": True, "message": f"Package '{payload.name}' created", "service": data}


@router.put("/services/{service_id}")
def admin_update_service(service_id: str, payload: ServicePackageCreateOrUpdate):
    """Updates minimum order amount, turnaround SLA, and package details."""
    update_data = {
        "id": service_id,
        "name": payload.name,
        "tagline": payload.tagline,
        "description": payload.description,
        "min_order_amount": payload.min_order_amount,
        "estimated_hours": payload.estimated_hours,
        "is_active": payload.is_active,
        "display_order": payload.display_order
    }
    SERVICE_OVERRIDES[service_id] = update_data
    for s in MOCK_SERVICES:
        if s.get("id") == service_id:
            s.update(update_data)

    db_persisted = False
    if supabase_client:
        try:
            res = supabase_client.table("services").update(update_data).eq("id", service_id).execute()
            if res.data:
                db_persisted = True
            else:
                res_ins = supabase_client.table("services").insert(update_data).execute()
                if res_ins.data:
                    db_persisted = True
        except Exception as e:
            print(f"Supabase update service note: {e}")

    status_note = "Persisted to database" if db_persisted else "Live in app catalog"
    return {
        "success": True,
        "message": f"Package '{payload.name}' updated ({status_note})",
        "service": update_data,
        "db_persisted": db_persisted
    }


# ============================================================
# FRANCHISE NETWORK MANAGEMENT ENDPOINTS
# ============================================================

def _enrich_franchises(franchises: List[dict], orders: List[dict], drivers: List[dict]) -> List[dict]:
    enriched = []
    for fr in franchises:
        rec = dict(fr)
        city_l = (rec.get("city") or "").strip().lower()
        pincode = (rec.get("pincode") or "").strip()
        fid = rec.get("id")
        royalty_pct = float(rec.get("royalty_percent") or 12.0)

        matched_orders = []
        for o in orders:
            addr = o.get("address_snapshot") or {}
            o_city = (addr.get("city") or "").strip().lower()
            o_pin = (addr.get("pincode") or "").strip()
            if (pincode and o_pin == pincode) or (city_l and city_l in o_city):
                matched_orders.append(o)

        gross_rev = sum(float(o.get("total_amount") or 0) for o in matched_orders)
        delivered_rev = sum(float(o.get("total_amount") or 0) for o in matched_orders if o.get("status") == "DELIVERED")
        royalty_earned = round((gross_rev * royalty_pct) / 100.0, 2)
        franchise_net = round(gross_rev - royalty_earned, 2)
        active_cnt = len([o for o in matched_orders if o.get("status") not in ("DELIVERED", "CANCELLED")])
        linked_drivers = [
            d for d in drivers
            if d.get("franchise_id") == fid or (city_l and city_l in (d.get("zone") or "").lower())
        ]

        rec["orders_count"] = len(matched_orders)
        rec["active_orders_count"] = active_cnt
        rec["gross_revenue"] = round(gross_rev, 2)
        rec["delivered_revenue"] = round(delivered_rev, 2)
        rec["royalty_earned"] = royalty_earned
        rec["franchise_payout"] = franchise_net
        rec["drivers_count"] = len(linked_drivers)
        enriched.append(rec)
    return enriched


@router.get("/franchises")
def admin_list_franchises():
    """Returns all IRON 1 Franchise partners with live city/pincode order & royalty analytics."""
    _require_supabase()
    fr_res = exec_with_table_fallback(
        supabase_client,
        "franchises",
        lambda t: t.select("*").order("created_at", desc=True).execute(),
    )
    franchises = fr_res.data or []
    try:
        orders = (supabase_client.table("orders").select("id, status, total_amount, address_snapshot").execute().data or [])
    except Exception:
        orders = []
    drivers = get_merged_drivers(supabase_client)
    return _enrich_franchises(franchises, orders, drivers)


@router.post("/franchises")
def admin_create_franchise(payload: FranchisePayload):
    """Creates/onboards a new Franchise Partner."""
    _require_supabase()
    now_iso = datetime.now(timezone.utc).isoformat()
    city_code = (payload.city or "IND").strip()[:3].upper()
    code = (payload.franchise_code or f"FRN-{city_code}-{uuid.uuid4().hex[:3].upper()}").strip().upper()
    fid = code.lower()
    record = {
        "id": fid,
        "franchise_code": code,
        "name": payload.name.strip(),
        "owner_name": payload.owner_name.strip(),
        "owner_phone": format_indian_phone(payload.owner_phone) or payload.owner_phone.strip(),
        "owner_email": (payload.owner_email or "").strip(),
        "city": payload.city.strip(),
        "zone": payload.zone.strip(),
        "pincode": (payload.pincode or "").strip(),
        "address": (payload.address or "").strip(),
        "tier": payload.tier,
        "status": payload.status,
        "royalty_percent": payload.royalty_percent,
        "setup_fee": payload.setup_fee,
        "monthly_capacity_pieces": payload.monthly_capacity_pieces,
        "linked_hub_id": payload.linked_hub_id or f"HUB-{city_code}-01",
        "notes": (payload.notes or "").strip(),
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    res = exec_with_table_fallback(
        supabase_client,
        "franchises",
        lambda t: t.insert(record).execute(),
    )
    created = res.data[0] if res.data else record
    return {"success": True, "message": f"Franchise '{payload.name}' onboarded", "franchise": created}


@router.put("/franchises/{franchise_id}")
def admin_update_franchise(franchise_id: str, payload: FranchisePayload):
    """Updates an existing Franchise Partner."""
    _require_supabase()
    now_iso = datetime.now(timezone.utc).isoformat()
    updates = {
        "name": payload.name.strip(),
        "owner_name": payload.owner_name.strip(),
        "owner_phone": format_indian_phone(payload.owner_phone) or payload.owner_phone.strip(),
        "owner_email": (payload.owner_email or "").strip(),
        "city": payload.city.strip(),
        "zone": payload.zone.strip(),
        "pincode": (payload.pincode or "").strip(),
        "address": (payload.address or "").strip(),
        "tier": payload.tier,
        "status": payload.status,
        "royalty_percent": payload.royalty_percent,
        "setup_fee": payload.setup_fee,
        "monthly_capacity_pieces": payload.monthly_capacity_pieces,
        "linked_hub_id": payload.linked_hub_id,
        "notes": (payload.notes or "").strip(),
        "updated_at": now_iso,
    }
    if payload.franchise_code:
        updates["franchise_code"] = payload.franchise_code.strip().upper()
    res = exec_with_table_fallback(
        supabase_client,
        "franchises",
        lambda t: t.update(updates).eq("id", franchise_id).execute(),
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="Franchise not found")
    return {"success": True, "message": f"Franchise '{payload.name}' updated", "franchise": res.data[0]}


@router.delete("/franchises/{franchise_id}")
def admin_delete_franchise(franchise_id: str):
    """Deletes a Franchise Partner."""
    _require_supabase()
    exec_with_table_fallback(
        supabase_client,
        "franchises",
        lambda t: t.delete().eq("id", franchise_id).execute(),
    )
    return {"success": True, "message": "Franchise removed"}

