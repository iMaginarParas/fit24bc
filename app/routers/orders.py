from fastapi import APIRouter, BackgroundTasks, HTTPException, Header, Query
from typing import List, Optional
import uuid
import random
from datetime import datetime, timezone
from app.models.schemas import OrderCreate, OrderSchema, TrackingStep
from app.database import MOCK_SERVICES, supabase_client
from app.services.sms_service import sms_service
from app.services.push_service import push_service
from app.utils.qr_ticket import (
    enrich_order_ticket,
    enrich_orders_list,
    trace_order_in_supabase,
)
from app.utils.ops_store import phone_last10

router = APIRouter(prefix="/orders", tags=["Orders & Bookings"])


ORDER_STATUS_FLOW = [
    ("PLACED",            "Order Placed",            "Your booking request has been confirmed"),
    ("PICKUP_SCHEDULED",  "Pickup Scheduled",         "Rider assigned for doorstep pickup"),
    ("PICKED_UP",         "Clothes Picked Up",        "Items collected and tagged securely"),
    ("STEAM_IRONING",     "Steam Ironing in Progress","Processed with German vacuum steam press"),
    ("QUALITY_CHECK",     "Quality Inspection",       "Crease check, hanger bagging & fabric sanitization"),
    ("OUT_FOR_DELIVERY",  "Out for Delivery",         "Rider is heading to your doorstep"),
    ("DELIVERED",         "Delivered Clean & Crisp",  "Delivered successfully. Thank you for choosing IRON 1!"),
    ("CANCELLED",         "Order Cancelled",          "This order has been cancelled."),
]


def _require_supabase():
    if not supabase_client:
        raise HTTPException(status_code=503, detail="Database not connected. Please configure Supabase credentials.")


@router.get("", response_model=List[OrderSchema])
def list_orders(x_user_id: Optional[str] = Header(None, alias="X-User-Id")):
    """Returns all orders for the authenticated user (matching any sibling profiles with the same phone)."""
    if not x_user_id:
        return []
    _require_supabase()
    try:
        user_ids = [x_user_id]
        try:
            me = supabase_client.table("profiles").select("phone_number").eq("id", x_user_id).limit(1).execute()
            my_phone = ((me.data or [{}])[0]).get("phone_number") if me.data else ""
            d10 = phone_last10(my_phone)
            if len(d10) == 10:
                all_profs = supabase_client.table("profiles").select("id, phone_number").execute()
                for p in (all_profs.data or []):
                    if phone_last10(p.get("phone_number")) == d10 and p.get("id") not in user_ids:
                        user_ids.append(p["id"])
        except Exception:
            pass

        query = supabase_client.table("orders").select("*, items:order_items(*)")
        if len(user_ids) > 1:
            query = query.in_("user_id", user_ids)
        else:
            query = query.eq("user_id", x_user_id)
        res = query.order("created_at", desc=True).execute()
        return enrich_orders_list(res.data or [])
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("", response_model=OrderSchema)
def create_order(
    payload: OrderCreate,
    background_tasks: BackgroundTasks,
    x_user_id: Optional[str] = Header(None, alias="X-User-Id")
):
    """Places a new order and stores it in Supabase."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Authentication required to place an order.")
    _require_supabase()

    # Ensure customer profile exists (prevents Postgres FK failure on first booking)
    address_snap = payload.address_snapshot or {}
    try:
        prof = supabase_client.table("profiles").select("id").eq("id", x_user_id).limit(1).execute()
        if not prof.data:
            supabase_client.table("profiles").insert({
                "id": x_user_id,
                "full_name": address_snap.get("name") or address_snap.get("full_name") or "IRON 1 Customer",
                "phone_number": address_snap.get("phone") or "",
                "email": "",
                "wallet_balance": 0.0,
            }).execute()
    except Exception as prof_err:
        print(f"[ORDER PROFILE NOTICE] Non-blocking profile sync notice: {prof_err}")

    # Resolve service name if not provided
    service_name = payload.service_name or "Steam Iron"
    if not payload.service_name:
        for s in MOCK_SERVICES:
            if s["id"] == payload.service_id:
                service_name = s["name"]
                break

    order_id = str(uuid.uuid4())
    order_number = f"IRN-{random.randint(10000, 99999)}"
    delivery_otp = f"{random.randint(1000, 9999)}"
    now_iso = datetime.now(timezone.utc).isoformat()

    order_data = {
        "id": order_id,
        "order_number": order_number,
        "user_id": x_user_id,
        "service_id": payload.service_id,
        "service_name": service_name,
        "status": "PLACED",
        "pickup_date": payload.pickup_date,
        "pickup_slot": payload.pickup_slot,
        "delivery_date": "Within 24 Hours",
        "delivery_slot": "04:00 PM - 06:00 PM",
        "delivery_speed": payload.delivery_speed,
        "address_snapshot": payload.address_snapshot,
        "special_instructions": payload.special_instructions,
        "subtotal": payload.subtotal,
        "discount": payload.discount,
        "delivery_fee": payload.delivery_fee,
        "total_amount": payload.total_amount,
        "coupon_code": payload.coupon_code,
        "payment_method": payload.payment_method,
        "payment_status": "PENDING" if payload.payment_method == "COD" else "PAID",
        "delivery_otp": delivery_otp,
        "driver_name": "",
        "driver_phone": "",
        "created_at": now_iso,
    }

    created_order = order_data
    if supabase_client:
        try:
            insert_res = supabase_client.table("orders").insert(order_data).execute()
            if insert_res.data:
                created_order = insert_res.data[0]

            # Insert order items
            if payload.items:
                items_data = [
                    {
                        "order_id": order_id,
                        "item_id": item.item_id,
                        "item_name": item.item_name,
                        "quantity": item.quantity,
                        "unit_price": item.unit_price,
                        "total_price": item.total_price,
                    }
                    for item in payload.items
                ]
                supabase_client.table("order_items").insert(items_data).execute()
        except Exception as e:
            print(f"[ORDER DB WARNING] Failed to persist order to Supabase ({e}). Continuing with confirmation.")

    # Fetch full order with items
    try:
        full_res = (
            supabase_client.table("orders")
            .select("*, items:order_items(*)")
            .eq("id", order_id)
            .single()
            .execute()
        )
        new_order = full_res.data
    except Exception:
        new_order = {**created_order, "items": [i.model_dump() for i in payload.items]}

    enriched_order = enrich_order_ticket(new_order)

    # Trigger SMS notification cleanly via BackgroundTasks
    try:
        user_phone = address_snap.get("phone") or ""
        if user_phone:
            background_tasks.add_task(
                sms_service.send_order_confirmation,
                user_phone,
                enriched_order.get("order_number", order_id),
                payload.pickup_date,
                payload.pickup_slot,
            )
    except Exception as e:
        print(f"SMS trigger error (non-critical): {e}")

    # Alert Workshop App immediately via FCM push
    try:
        background_tasks.add_task(
            push_service.notify_workshop_new_order,
            supabase_client,
            enriched_order,
        )
    except Exception as e:
        print(f"Workshop push trigger error (non-critical): {e}")

    return enriched_order


@router.get("/trace")
def trace_order_by_qr_query(code: str = Query(..., description="Scanned QR payload, bag tag, or order number")):
    """Looks up an order by its QR identity, bag tag, order number, or ID."""
    return trace_order_by_qr(code)


@router.get("/trace/{code:path}")
def trace_order_by_qr(code: str):
    """Looks up an order by its QR identity, bag tag, order number, or ID."""
    _require_supabase()
    try:
        traced = trace_order_in_supabase(supabase_client, code)
        if not traced:
            raise HTTPException(status_code=404, detail=f"No order or bag ticket found matching '{code}'")
        return {"success": True, **traced}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{order_id}", response_model=OrderSchema)
def get_order(order_id: str, x_user_id: Optional[str] = Header(None, alias="X-User-Id")):
    """Returns a single order by ID, scoped to the authenticated user."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")
    _require_supabase()
    try:
        res = (
            supabase_client.table("orders")
            .select("*, items:order_items(*)")
            .eq("user_id", x_user_id)
            .or_(f"id.eq.{order_id},order_number.eq.{order_id}")
            .single()
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Order not found")
        return enrich_order_ticket(res.data)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{order_id}/timeline")
def get_order_timeline(order_id: str, x_user_id: Optional[str] = Header(None, alias="X-User-Id")):
    """Returns the status timeline for an order."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")
    _require_supabase()
    try:
        res = (
            supabase_client.table("orders")
            .select("*, items:order_items(*), timeline:order_timeline(*)")
            .eq("user_id", x_user_id)
            .or_(f"id.eq.{order_id},order_number.eq.{order_id}")
            .single()
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Order not found")
        order = res.data
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    order = enrich_order_ticket(order)
    current_status = order["status"]
    current_idx = 0
    for idx, (code, _, _) in enumerate(ORDER_STATUS_FLOW):
        if code == current_status:
            current_idx = idx
            break

    # Build timeline steps
    db_timeline = {t["status"]: t for t in (order.get("timeline") or [])}
    steps = []
    for idx, (code, title, desc) in enumerate(ORDER_STATUS_FLOW):
        completed = idx <= current_idx
        current = idx == current_idx
        ts = db_timeline.get(code, {}).get("created_at")
        steps.append({
            "code": code,
            "title": title,
            "description": desc,
            "completed": completed,
            "current": current,
            "timestamp": ts
        })

    return {
        "order_id": order["id"],
        "order_number": order.get("order_number", ""),
        "bag_tag": order.get("bag_tag"),
        "qr_code": order.get("qr_code"),
        "picked_up_count": order.get("picked_up_count"),
        "picked_up_at": order.get("picked_up_at"),
        "current_status": current_status,
        "delivery_otp": order.get("delivery_otp", ""),
        "driver": {
            "name": order.get("driver_name") or "",
            "phone": order.get("driver_phone") or "",
            "rating": 4.9,
            "vehicle": order.get("driver_vehicle") or ""
        },
        "steps": steps
    }


@router.post("/{order_id}/advance_status")
def advance_order_status(
    order_id: str,
    background_tasks: BackgroundTasks,
    x_user_id: Optional[str] = Header(None, alias="X-User-Id")
):
    """
    Advances an order to the next status step.
    Restricted to the order's own user for security.
    """
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")
    _require_supabase()
    try:
        res = (
            supabase_client.table("orders")
            .select("id, status, order_number, delivery_otp, driver_name, user_id")
            .eq("user_id", x_user_id)
            .or_(f"id.eq.{order_id},order_number.eq.{order_id}")
            .single()
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Order not found")
        order = res.data
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    status_codes = [s[0] for s in ORDER_STATUS_FLOW]
    order = enrich_order_ticket(order)
    current_status = order["status"]
    if current_status not in status_codes:
        raise HTTPException(status_code=400, detail="Unknown order status.")

    current_idx = status_codes.index(current_status)
    # Don't advance past DELIVERED or CANCELLED
    if current_idx >= len(status_codes) - 1 or current_status in ("DELIVERED", "CANCELLED"):
        return {"success": False, "message": "Order is already in a terminal state.", "current_status": current_status}

    next_status = status_codes[current_idx + 1]

    try:
        supabase_client.table("orders").update({"status": next_status}).eq("id", order["id"]).execute()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    # Fire delivery OTP SMS if now out for delivery
    if next_status == "OUT_FOR_DELIVERY":
        try:
            address_res = supabase_client.table("orders").select("address_snapshot").eq("id", order["id"]).single().execute()
            user_phone = (address_res.data or {}).get("address_snapshot", {}).get("phone", "")
            if user_phone:
                background_tasks.add_task(
                    sms_service.send_delivery_otp,
                    phone=user_phone,
                    order_number=order.get("order_number", order_id),
                    delivery_otp=order.get("delivery_otp", ""),
                    driver_name=order.get("driver_name") or "Your rider",
                )
        except Exception as err:
            print(f"Delivery SMS notice (non-critical): {err}")

    try:
        updated_order = {**order, "status": next_status}
        background_tasks.add_task(
            push_service.notify_customer_order_status,
            supabase_client,
            updated_order,
        )
    except Exception as err:
        print(f"Customer push trigger error (non-critical): {err}")

    return {"success": True, "new_status": next_status}
