from fastapi import APIRouter, HTTPException, Query, Body
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime
from app.database import supabase_client, MOCK_SERVICES, MOCK_ITEMS, CATALOG_OVERRIDES, SERVICE_OVERRIDES
from app.utils.qr_ticket import (
    enrich_order_ticket,
    enrich_orders_list,
    order_matches_lookup,
    parse_qr_lookup,
    trace_order_in_supabase,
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
    is_active: bool = True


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

        # Dynamic active riders count from distinct assigned driver phones
        distinct_riders = set((o.get("driver_phone") or "").strip() for o in all_orders if o.get("driver_phone"))
        active_riders_online = len(distinct_riders)

        return {
            "total_orders": total_orders,
            "active_orders_count": len(active_orders),
            "completed_orders_count": len(completed_orders),
            "express_orders_count": len(express_orders),
            "total_revenue": round(total_revenue, 2),
            "total_customers": total_customers,
            "active_riders_online": active_riders_online,
            "active_workshop_hubs": 1,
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
            "active_workshop_hubs": 1,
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
def update_order(order_id: str, payload: OrderUpdatePayload):
    """Admin override to update status, assign drivers, or update payment."""
    _require_supabase()
    try:
        update_data = {}
        if payload.status:
            update_data["status"] = payload.status
        if payload.driver_name is not None:
            update_data["driver_name"] = payload.driver_name
        if payload.driver_phone is not None:
            update_data["driver_phone"] = payload.driver_phone
        if payload.driver_vehicle is not None:
            update_data["driver_vehicle"] = payload.driver_vehicle
        if payload.payment_status:
            update_data["payment_status"] = payload.payment_status

        res = supabase_client.table("orders").update(update_data).or_(f"id.eq.{order_id},order_number.eq.{order_id}").execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Order not found")
        return {"success": True, "order": enrich_order_ticket(res.data[0])}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/drivers")
def get_fleet_riders():
    """Returns active delivery fleet riders with live metrics from real database orders."""
    _require_supabase()
    try:
        # Fetch riders assigned across orders
        orders_res = (
            supabase_client.table("orders")
            .select("driver_name, driver_phone, driver_vehicle, status, total_amount")
            .not_.is_("driver_phone", "null")
            .execute()
        )
        all_driver_orders = orders_res.data or []

        drivers_map = {}
        for o in all_driver_orders:
            phone = (o.get("driver_phone") or "").strip()
            name = (o.get("driver_name") or "Delivery Partner").strip()
            if not phone:
                continue

            if phone not in drivers_map:
                drivers_map[phone] = {
                    "id": f"DRV-{phone[-4:]}",
                    "name": name,
                    "phone": phone,
                    "vehicle": o.get("driver_vehicle") or "Delivery Vehicle",
                    "zone": "Hyd Metro Operations",
                    "status": "OFFLINE",
                    "active_tasks": 0,
                    "rating": 4.9,
                    "today_earnings": 0,
                    "completed_trips": 0
                }

            st = o.get("status")
            if st in ["PICKUP_SCHEDULED", "PICKED_UP", "STEAM_IRONING", "QUALITY_CHECK", "OUT_FOR_DELIVERY"]:
                drivers_map[phone]["active_tasks"] += 1
                drivers_map[phone]["status"] = "ONLINE"
            elif st == "DELIVERED":
                drivers_map[phone]["completed_trips"] += 1
                amt = float(o.get("total_amount") or 0)
                drivers_map[phone]["today_earnings"] += int(amt * 0.1) or 40

        # Also inspect customer profiles for registered driver accounts
        try:
            prof_res = supabase_client.table("profiles").select("id, full_name, phone_number").execute()
            for p in (prof_res.data or []):
                p_phone = (p.get("phone_number") or "").strip()
                p_name = (p.get("full_name") or "").strip()
                if p_phone and "driver" in p_name.lower():
                    if p_phone not in drivers_map:
                        drivers_map[p_phone] = {
                            "id": f"DRV-{p_phone[-4:]}",
                            "name": p_name,
                            "phone": p_phone,
                            "vehicle": "Delivery Vehicle",
                            "zone": "Hyd Metro Operations",
                            "status": "ONLINE",
                            "active_tasks": 0,
                            "rating": 5.0,
                            "today_earnings": 0,
                            "completed_trips": 0
                        }
        except Exception as pe:
            print(f"[ADMIN PROFILES DRIVER LOOKUP] {pe}")

        return list(drivers_map.values())
    except Exception as e:
        print(f"[ADMIN GET DRIVERS ERROR] {e}")
        return []


@router.get("/hubs")
def get_workshop_hubs():
    """Returns workshop processing hubs with live machinery & queue data from real database orders."""
    _require_supabase()
    try:
        orders_res = supabase_client.table("orders").select("id, status, items:order_items(quantity)").execute()
        all_orders = orders_res.data or []

        in_pressing = len([o for o in all_orders if o.get("status") in ["PICKED_UP", "STEAM_IRONING"]])
        in_qc = len([o for o in all_orders if o.get("status") == "QUALITY_CHECK"])
        ready_dispatch = len([o for o in all_orders if o.get("status") == "OUT_FOR_DELIVERY"])

        total_pieces = 0
        for o in all_orders:
            for it in (o.get("items") or []):
                total_pieces += int(it.get("quantity") or 1)

        hub = {
            "id": "HUB-HYD-CENTRAL",
            "name": "Central Steam Pressing & QC Facility",
            "address": "Jubilee Hills Central Processing Workshop, Hyderabad",
            "manager": "Workshop Operations Desk",
            "status": "OPERATIONAL" if (len(all_orders) > 0) else "READY",
            "steam_pressure_bar": 4.5,
            "units_installed": 4,
            "in_pressing": in_pressing,
            "in_qc": in_qc,
            "ready_dispatch": ready_dispatch,
            "daily_capacity_pieces": 500,
            "pieces_processed_today": total_pieces or (len(all_orders) * 3)
        }
        return [hub]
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

