from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Body
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime
from app.database import supabase_client
from app.services.push_service import push_service
from app.utils.qr_ticket import (
    build_pickup_ticket_payload,
    enrich_order_ticket,
    enrich_orders_list,
    persist_pickup_ticket,
    trace_order_in_supabase,
)
from app.utils.ops_store import format_indian_phone, phone_last10, upsert_driver_directory

router = APIRouter(prefix="/driver", tags=["Driver & Logistics"])


class PickupConfirmation(BaseModel):
    bag_tag: Optional[str] = None
    item_count: Optional[int] = None
    driver_notes: Optional[str] = None
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    driver_vehicle: Optional[str] = None


class VerifyDeliveryOtp(BaseModel):
    otp: str
    payment_collected: Optional[bool] = True


class AssignDriverRequest(BaseModel):
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    driver_vehicle: Optional[str] = "Motorcycle"


class RegisterDriverProfile(BaseModel):
    name: str
    phone: str
    vehicle: Optional[str] = "Motorcycle"
    zone: Optional[str] = "Metro Operations"
    franchise_id: Optional[str] = None
    status: Optional[str] = "ONLINE"


def _require_supabase():
    if not supabase_client:
        raise HTTPException(status_code=503, detail="Database not connected. Please configure Supabase credentials.")


@router.get("/orders")
def get_driver_orders(
    tab: str = Query("active", description="active, pickups, deliveries, completed"),
    driver_phone: Optional[str] = Query(None)
):
    """
    Returns orders categorized for rider tasks with single-rider isolation:
    - active: pending pickups and out-for-delivery orders
    - pickups: orders in PLACED (unassigned or claimed by this rider) or PICKUP_SCHEDULED (claimed by this rider)
    - deliveries: orders in OUT_FOR_DELIVERY
    - completed: DELIVERED
    """
    _require_supabase()
    try:
        query = supabase_client.table("orders").select("*, items:order_items(*)")
        
        if tab == "pickups":
            query = query.eq("status", "PICKUP_SCHEDULED")
        elif tab == "deliveries":
            query = query.eq("status", "OUT_FOR_DELIVERY")
        elif tab == "completed":
            query = query.eq("status", "DELIVERED")
        else: # active
            query = query.in_("status", ["PICKUP_SCHEDULED", "OUT_FOR_DELIVERY"])

        res = query.order("created_at", desc=True).limit(50).execute()
        orders = res.data or []

        # Single Rider Isolation (normalized by 10-digit phone so spacing/+91 never hides tasks):
        # If driver_phone is supplied, exclude orders already claimed by other drivers.
        if driver_phone:
            clean_digits = phone_last10(driver_phone)
            clean_phone = driver_phone.strip()
            filtered = []
            for o in orders:
                assigned_raw = (o.get("driver_phone") or "").strip()
                assigned_digits = phone_last10(assigned_raw)
                matches_me = (
                    (bool(clean_digits) and assigned_digits == clean_digits)
                    or (assigned_raw == clean_phone)
                )
                if tab == "completed":
                    if matches_me:
                        filtered.append(o)
                else:
                    if not assigned_raw or matches_me:
                        filtered.append(o)
            return enrich_orders_list(filtered)

        return enrich_orders_list(orders)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/orders/{order_id}/accept_pickup")
def accept_pickup(order_id: str, payload: AssignDriverRequest, background_tasks: BackgroundTasks):
    """Assigns driver to pickup task and sets status to PICKUP_SCHEDULED with single-rider exclusivity."""
    _require_supabase()
    try:
        # 1. Fetch current order to check assignment lock
        existing = supabase_client.table("orders").select("id, status, driver_phone, driver_name").or_(f"id.eq.{order_id},order_number.eq.{order_id}").limit(1).execute()
        if not existing.data:
            raise HTTPException(status_code=404, detail="Order not found")
        order = existing.data[0]
        
        # Enforce single-rider exclusivity using normalized phone digits
        existing_phone = (order.get("driver_phone") or "").strip()
        new_phone = format_indian_phone(payload.driver_phone) or (payload.driver_phone or "").strip()
        if existing_phone and phone_last10(existing_phone) != phone_last10(new_phone):
            raise HTTPException(
                status_code=409,
                detail=f"This order is already claimed by rider {order.get('driver_name', 'another rider')}."
            )

        update_data = {
            "status": "PICKUP_SCHEDULED",
            "driver_name": payload.driver_name,
            "driver_phone": new_phone,
            "driver_vehicle": payload.driver_vehicle or "Motorcycle"
        }
        res = supabase_client.table("orders").update(update_data).eq("id", order["id"]).execute()
        upsert_driver_directory(
            supabase_client,
            name=payload.driver_name or "Rider",
            phone=new_phone,
            vehicle=payload.driver_vehicle,
        )
        enriched = enrich_order_ticket(res.data[0])
        try:
            background_tasks.add_task(push_service.notify_customer_order_status, supabase_client, enriched)
        except Exception as push_exc:
            print(f"[DRIVER ACCEPT PUSH NOTICE] {push_exc}")
        return {"success": True, "message": "Pickup assigned to rider exclusively", "order": enriched}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/orders/{order_id}/confirm_pickup")
def confirm_pickup(order_id: str, payload: PickupConfirmation, background_tasks: BackgroundTasks):
    """
    Driver confirms garments collected at doorstep, generates the official Pickup Ticket
    and canonical QR Code identity for the order/bag, and persists it across the ecosystem.
    """
    _require_supabase()
    try:
        existing_res = (
            supabase_client.table("orders")
            .select("*, items:order_items(*)")
            .or_(f"id.eq.{order_id},order_number.eq.{order_id}")
            .limit(1)
            .execute()
        )
        if not existing_res.data:
            raise HTTPException(status_code=404, detail="Order not found")

        order = existing_res.data[0]
        ticket, merged_snapshot = build_pickup_ticket_payload(
            order,
            bag_tag=payload.bag_tag,
            item_count=payload.item_count,
            driver_notes=payload.driver_notes,
            driver_name=payload.driver_name,
            driver_phone=payload.driver_phone,
        )

        base_updates = {"status": "PICKED_UP"}
        if payload.driver_name:
            base_updates["driver_name"] = payload.driver_name
        if payload.driver_phone:
            norm_phone = format_indian_phone(payload.driver_phone)
            base_updates["driver_phone"] = norm_phone
            upsert_driver_directory(
                supabase_client,
                name=payload.driver_name or "Rider",
                phone=norm_phone,
                vehicle=payload.driver_vehicle,
            )
        if payload.driver_vehicle:
            base_updates["driver_vehicle"] = payload.driver_vehicle

        updated_order = persist_pickup_ticket(
            supabase_client,
            order,
            base_updates=base_updates,
            ticket=ticket,
            merged_snapshot=merged_snapshot,
        )
        try:
            background_tasks.add_task(push_service.notify_customer_order_status, supabase_client, updated_order)
        except Exception as push_exc:
            print(f"[DRIVER PICKUP PUSH NOTICE] {push_exc}")
        return {
            "success": True,
            "message": f"Pickup ticket {ticket['bag_tag']} & QR generated successfully",
            "ticket": ticket,
            "order": updated_order,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/trace")
def driver_trace_order_query(code: str = Query(..., description="Scanned QR payload, bag tag, or order number")):
    """Traces an order/bag by scanned QR code, bag tag, or order number."""
    return driver_trace_order(code)


@router.get("/trace/{code:path}")
def driver_trace_order(code: str):
    """Traces an order/bag by scanned QR code, bag tag, or order number."""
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


@router.post("/orders/{order_id}/start_delivery")
def start_delivery(order_id: str, background_tasks: BackgroundTasks, payload: Optional[AssignDriverRequest] = None):
    """Marks order OUT_FOR_DELIVERY and assigns rider exclusively."""
    _require_supabase()
    try:
        # Check current order state
        existing = supabase_client.table("orders").select("id, status, driver_phone, driver_name").or_(f"id.eq.{order_id},order_number.eq.{order_id}").limit(1).execute()
        if not existing.data:
            raise HTTPException(status_code=404, detail="Order not found")
        order = existing.data[0]

        if payload and (payload.driver_phone or payload.driver_name):
            existing_phone = (order.get("driver_phone") or "").strip()
            new_phone = (payload.driver_phone or "").strip()
            if existing_phone and new_phone and existing_phone != new_phone and order.get("status") == "OUT_FOR_DELIVERY":
                raise HTTPException(
                    status_code=409,
                    detail=f"This delivery is already assigned to rider {order.get('driver_name', 'another partner')}."
                )

        update_data = {"status": "OUT_FOR_DELIVERY"}
        if payload:
            if payload.driver_name:
                update_data["driver_name"] = payload.driver_name
            if payload.driver_phone:
                update_data["driver_phone"] = payload.driver_phone
            if payload.driver_vehicle:
                update_data["driver_vehicle"] = payload.driver_vehicle
            
        res = supabase_client.table("orders").update(update_data).eq("id", order["id"]).execute()
        enriched = enrich_order_ticket(res.data[0])
        try:
            background_tasks.add_task(push_service.notify_customer_order_status, supabase_client, enriched)
        except Exception as push_exc:
            print(f"[DRIVER START DELIVERY PUSH NOTICE] {push_exc}")
        return {"success": True, "message": "Order is out for delivery", "order": enriched}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/orders/{order_id}/verify_delivery")
def verify_delivery(order_id: str, payload: VerifyDeliveryOtp, background_tasks: BackgroundTasks):
    """
    Verifies customer delivery OTP and completes delivery.
    """
    _require_supabase()
    try:
        # Fetch order to inspect OTP
        fetch_res = supabase_client.table("orders").select("*").or_(f"id.eq.{order_id},order_number.eq.{order_id}").single().execute()
        if not fetch_res.data:
            raise HTTPException(status_code=404, detail="Order not found")
        
        order = fetch_res.data
        expected_otp = (order.get("delivery_otp") or "").strip()
        provided_otp = payload.otp.strip()

        if expected_otp and provided_otp != expected_otp:
            raise HTTPException(status_code=400, detail="Invalid Delivery OTP. Please verify with customer.")

        update_data = {
            "status": "DELIVERED",
            "payment_status": "COMPLETED"
        }
        update_res = supabase_client.table("orders").update(update_data).eq("id", order["id"]).execute()
        enriched = enrich_order_ticket(update_res.data[0] if update_res.data else order)
        try:
            background_tasks.add_task(push_service.notify_customer_order_status, supabase_client, enriched)
        except Exception as push_exc:
            print(f"[DRIVER DELIVERED PUSH NOTICE] {push_exc}")
        return {
            "success": True,
            "message": "Order delivered successfully! Payment confirmed.",
            "order": enriched
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/register")
def register_driver_profile(payload: RegisterDriverProfile):
    """Registers or updates a rider in the central Fleet directory (used by Driver App & Admin)."""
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
        raise HTTPException(status_code=400, detail="Valid driver phone and name are required")
    return {"success": True, "driver": rec}


@router.get("/stats")
def get_driver_stats(driver_phone: Optional[str] = Query(None)):
    """Returns real trip stats, active count, and earnings summary for the rider."""
    _require_supabase()
    try:
        all_orders = supabase_client.table("orders").select("id, status, total_amount, driver_phone, delivery_speed").execute()
        data = all_orders.data or []
        my_digits = phone_last10(driver_phone) if driver_phone else ""

        pickups_count = 0
        deliveries_count = 0
        delivered_count = 0
        for o in data:
            assigned_raw = (o.get("driver_phone") or "").strip()
            assigned_digits = phone_last10(assigned_raw)
            st = o.get("status")
            if my_digits:
                matches_me = bool(assigned_digits and assigned_digits == my_digits)
                if st == "DELIVERED":
                    if matches_me:
                        delivered_count += 1
                    continue
                if assigned_raw and not matches_me:
                    continue
            elif st == "DELIVERED":
                delivered_count += 1
                continue

            if st == "PICKUP_SCHEDULED":
                pickups_count += 1
            elif st == "OUT_FOR_DELIVERY":
                deliveries_count += 1

        total_earnings = delivered_count * 50

        return {
            "active_pickups": pickups_count,
            "active_deliveries": deliveries_count,
            "completed_today": delivered_count,
            "total_earnings": total_earnings,
            "online_status": True
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
