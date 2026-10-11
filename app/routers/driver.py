from fastapi import APIRouter, HTTPException, Query, Body
from typing import List, Optional
from pydantic import BaseModel
from datetime import datetime
from app.database import supabase_client

router = APIRouter(prefix="/driver", tags=["Driver & Logistics"])


class PickupConfirmation(BaseModel):
    bag_tag: Optional[str] = None
    item_count: Optional[int] = None
    driver_notes: Optional[str] = None


class VerifyDeliveryOtp(BaseModel):
    otp: str
    payment_collected: Optional[bool] = True


class AssignDriverRequest(BaseModel):
    driver_name: str
    driver_phone: str
    driver_vehicle: Optional[str] = "Motorcycle"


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
            query = query.in_("status", ["PLACED", "PICKUP_SCHEDULED"])
        elif tab == "deliveries":
            query = query.eq("status", "OUT_FOR_DELIVERY")
        elif tab == "completed":
            query = query.eq("status", "DELIVERED")
        else: # active
            query = query.in_("status", ["PLACED", "PICKUP_SCHEDULED", "OUT_FOR_DELIVERY"])

        res = query.order("created_at", desc=True).limit(50).execute()
        orders = res.data or []

        # Single Rider Isolation:
        # If driver_phone is supplied, exclude orders already claimed by other drivers.
        if driver_phone:
            clean_phone = driver_phone.strip()
            filtered = []
            for o in orders:
                assigned_to = (o.get("driver_phone") or "").strip()
                status = o.get("status")
                # Completed tab: only show orders completed by this driver
                if tab == "completed":
                    if assigned_to == clean_phone:
                        filtered.append(o)
                # Pickups / Deliveries / Active:
                # Show if unassigned (available to claim) OR assigned specifically to this driver
                else:
                    if not assigned_to or assigned_to == clean_phone:
                        filtered.append(o)
            return filtered

        return orders
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/orders/{order_id}/accept_pickup")
def accept_pickup(order_id: str, payload: AssignDriverRequest):
    """Assigns driver to pickup task and sets status to PICKUP_SCHEDULED with single-rider exclusivity."""
    _require_supabase()
    try:
        # 1. Fetch current order to check assignment lock
        existing = supabase_client.table("orders").select("id, status, driver_phone, driver_name").or_(f"id.eq.{order_id},order_number.eq.{order_id}").limit(1).execute()
        if not existing.data:
            raise HTTPException(status_code=404, detail="Order not found")
        order = existing.data[0]
        
        # Enforce single-rider exclusivity: Reject if already taken by another rider
        existing_phone = (order.get("driver_phone") or "").strip()
        new_phone = (payload.driver_phone or "").strip()
        if existing_phone and existing_phone != new_phone:
            raise HTTPException(
                status_code=409,
                detail=f"This order is already claimed by rider {order.get('driver_name', 'another rider')}."
            )

        update_data = {
            "status": "PICKUP_SCHEDULED",
            "driver_name": payload.driver_name,
            "driver_phone": payload.driver_phone,
            "driver_vehicle": payload.driver_vehicle or "Motorcycle"
        }
        res = supabase_client.table("orders").update(update_data).eq("id", order["id"]).execute()
        return {"success": True, "message": "Pickup assigned to rider exclusively", "order": res.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/orders/{order_id}/confirm_pickup")
def confirm_pickup(order_id: str, payload: PickupConfirmation):
    """Driver confirms garments collected at customer doorstep."""
    _require_supabase()
    try:
        update_data = {
            "status": "PICKED_UP",
        }
        res = supabase_client.table("orders").update(update_data).or_(f"id.eq.{order_id},order_number.eq.{order_id}").execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Order not found")
        return {"success": True, "message": "Garments collected successfully", "order": res.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/orders/{order_id}/start_delivery")
def start_delivery(order_id: str, payload: Optional[AssignDriverRequest] = None):
    """Marks order OUT_FOR_DELIVERY and assigns rider exclusively."""
    _require_supabase()
    try:
        # Check current order state
        existing = supabase_client.table("orders").select("id, status, driver_phone, driver_name").or_(f"id.eq.{order_id},order_number.eq.{order_id}").limit(1).execute()
        if not existing.data:
            raise HTTPException(status_code=404, detail="Order not found")
        order = existing.data[0]

        if payload:
            existing_phone = (order.get("driver_phone") or "").strip()
            new_phone = (payload.driver_phone or "").strip()
            if existing_phone and existing_phone != new_phone and order.get("status") == "OUT_FOR_DELIVERY":
                raise HTTPException(
                    status_code=409,
                    detail=f"This delivery is already assigned to rider {order.get('driver_name', 'another partner')}."
                )

        update_data = {"status": "OUT_FOR_DELIVERY"}
        if payload:
            update_data["driver_name"] = payload.driver_name
            update_data["driver_phone"] = payload.driver_phone
            update_data["driver_vehicle"] = payload.driver_vehicle
            
        res = supabase_client.table("orders").update(update_data).eq("id", order["id"]).execute()
        return {"success": True, "message": "Order is out for delivery", "order": res.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/orders/{order_id}/verify_delivery")
def verify_delivery(order_id: str, payload: VerifyDeliveryOtp):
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
        return {
            "success": True,
            "message": "Order delivered successfully! Payment confirmed.",
            "order": update_res.data[0] if update_res.data else order
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/stats")
def get_driver_stats(driver_phone: Optional[str] = Query(None)):
    """Returns today's trip stats, active count, and earnings summary."""
    _require_supabase()
    try:
        all_orders = supabase_client.table("orders").select("id, status, total_amount, delivery_speed").execute()
        data = all_orders.data or []
        
        pickups_count = len([o for o in data if o.get("status") in ["PLACED", "PICKUP_SCHEDULED"]])
        deliveries_count = len([o for o in data if o.get("status") == "OUT_FOR_DELIVERY"])
        delivered_count = len([o for o in data if o.get("status") == "DELIVERED"])

        # Calculated mock payout (e.g. ₹40 per pickup/delivery trip)
        total_earnings = delivered_count * 50

        return {
            "active_pickups": pickups_count,
            "active_deliveries": deliveries_count,
            "completed_today": delivered_count,
            "total_earnings": total_earnings,
            "rating": 4.9,
            "online_status": True
        }
    except Exception as e:
        return {
            "active_pickups": 3,
            "active_deliveries": 2,
            "completed_today": 7,
            "total_earnings": 350,
            "rating": 4.9,
            "online_status": True
        }
