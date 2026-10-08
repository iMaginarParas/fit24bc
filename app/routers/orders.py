from fastapi import APIRouter, HTTPException
from typing import List, Optional
import uuid
import random
from datetime import datetime
from app.models.schemas import OrderCreate, OrderSchema, TrackingStep
from app.database import MOCK_ORDERS, MOCK_SERVICES, supabase_client
from app.services.sms_service import sms_service

router = APIRouter(prefix="/orders", tags=["Orders & Bookings"])


ORDER_STATUS_FLOW = [
    ("PLACED", "Order Placed", "Your booking request has been confirmed"),
    ("PICKUP_SCHEDULED", "Pickup Scheduled", "Rider assigned for doorstep pickup"),
    ("PICKED_UP", "Clothes Picked Up", "Items collected and tagged securely"),
    ("STEAM_IRONING", "Steam Ironing in Progress", "Processed with German vacuum steam press"),
    ("QUALITY_CHECK", "Quality Inspection", "Crease check, hanger bagging & fabric sanitization"),
    ("OUT_FOR_DELIVERY", "Out for Delivery", "Rider is heading to your doorstep"),
    ("DELIVERED", "Delivered Clean & Crisp", "Delivered successfully. Thank you for choosing IRON 1!")
]

@router.get("", response_model=List[OrderSchema])
def list_orders(user_id: Optional[str] = "demo-user"):
    if supabase_client:
        try:
            res = supabase_client.table("orders").select("*, items:order_items(*)").order("created_at", desc=True).execute()
            if res.data:
                return res.data
        except Exception as e:
            print(f"Supabase list_orders error: {e}")
    return sorted(MOCK_ORDERS, key=lambda x: str(x.get("created_at", "")), reverse=True)

@router.post("", response_model=OrderSchema)
def create_order(payload: OrderCreate):
    # Lookup service name
    service_name = payload.service_name or "Steam Press"
    if not payload.service_name:
        for s in MOCK_SERVICES:
            if s["id"] == payload.service_id:
                service_name = s["name"]
                break

    # Calculate or confirm totals
    order_id = f"ord-{uuid.uuid4().hex[:8]}"
    order_num = f"IRN-{random.randint(1000, 9999)}"
    delivery_otp = str(random.randint(1000, 9999))

    new_order = {
        "id": order_id,
        "order_number": order_num,
        "user_id": "demo-user",
        "service_id": payload.service_id,
        "service_name": service_name,
        "status": "PLACED",
        "pickup_date": payload.pickup_date,
        "pickup_slot": payload.pickup_slot,
        "delivery_date": "Within 24 Hours",
        "delivery_slot": "04:00 PM - 06:00 PM",
        "delivery_speed": payload.delivery_speed,
        "address_snapshot": payload.address_snapshot or {},
        "special_instructions": payload.special_instructions,
        "subtotal": payload.subtotal,
        "discount": payload.discount,
        "delivery_fee": payload.delivery_fee,
        "total_amount": payload.total_amount,
        "coupon_code": payload.coupon_code,
        "payment_method": payload.payment_method,
        "payment_status": "PENDING" if payload.payment_method == "COD" else "PAID",
        "delivery_otp": delivery_otp,
        "driver_name": "Ramesh Varma",
        "driver_phone": "+91 98765 43210",
        "created_at": datetime.utcnow().isoformat(),
        "items": [item.model_dump() for item in payload.items]
    }

    if supabase_client:
        try:
            # Insert into Supabase
            supabase_client.table("orders").insert({
                "id": order_id,
                "order_number": order_num,
                "service_id": payload.service_id,
                "status": "PLACED",
                "pickup_date": payload.pickup_date,
                "pickup_slot": payload.pickup_slot,
                "delivery_speed": payload.delivery_speed,
                "address_snapshot": payload.address_snapshot,
                "special_instructions": payload.special_instructions,
                "subtotal": payload.subtotal,
                "discount": payload.discount,
                "delivery_fee": payload.delivery_fee,
                "total_amount": payload.total_amount,
                "coupon_code": payload.coupon_code,
                "payment_method": payload.payment_method,
                "delivery_otp": delivery_otp,
                "driver_name": "Ramesh Varma",
                "driver_phone": "+91 98765 43210"
            }).execute()
        except Exception as e:
            print(f"Supabase create_order error: {e}")

    MOCK_ORDERS.insert(0, new_order)

    # Trigger SMS Notification via SMSIndiaHub (non-blocking)
    try:
        user_phone = payload.address_snapshot.get("phone") if payload.address_snapshot else None
        if not user_phone:
            user_phone = "9876500123"  # Default user phone fallback
        import asyncio
        asyncio.create_task(
            sms_service.send_order_confirmation(
                user_phone,
                order_num,
                payload.pickup_date,
                payload.pickup_slot
            )
        )
    except Exception as e:
        print(f"SMS trigger error: {e}")

    return new_order


@router.get("/{order_id}", response_model=OrderSchema)
def get_order(order_id: str):
    for o in MOCK_ORDERS:
        if o["id"] == order_id or o.get("order_number") == order_id:
            return o
    raise HTTPException(status_code=404, detail="Order not found")

@router.get("/{order_id}/timeline")
def get_order_timeline(order_id: str):
    order = None
    for o in MOCK_ORDERS:
        if o["id"] == order_id or o.get("order_number") == order_id:
            order = o
            break
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    current_status = order["status"]
    current_idx = 0
    for idx, (code, _, _) in enumerate(ORDER_STATUS_FLOW):
        if code == current_status:
            current_idx = idx
            break

    timeline = []
    for idx, (code, title, desc) in enumerate(ORDER_STATUS_FLOW):
        completed = idx <= current_idx
        current = idx == current_idx
        timeline.append({
            "code": code,
            "title": title,
            "description": desc,
            "completed": completed,
            "current": current,
            "timestamp": "Today, 10:45 AM" if completed else None
        })

    return {
        "order_id": order["id"],
        "order_number": order["order_number"],
        "current_status": current_status,
        "delivery_otp": order.get("delivery_otp", "4892"),
        "driver": {
            "name": order.get("driver_name", "Ramesh Kumar"),
            "phone": order.get("driver_phone", "+91 98765 43210"),
            "rating": 4.9,
            "vehicle": "Hero Electric / TS 09 EA 4412"
        },
        "steps": timeline
    }

@router.post("/{order_id}/advance_status")
def advance_order_status(order_id: str):
    for o in MOCK_ORDERS:
        if o["id"] == order_id or o.get("order_number") == order_id:
            status_codes = [s[0] for s in ORDER_STATUS_FLOW]
            current_idx = status_codes.index(o["status"]) if o["status"] in status_codes else 0
            next_idx = min(current_idx + 1, len(status_codes) - 1)
            next_status = status_codes[next_idx]
            o["status"] = next_status

            if next_status == "OUT_FOR_DELIVERY":
                try:
                    import asyncio
                    asyncio.create_task(
                        sms_service.send_delivery_otp(
                            phone="9876500123",
                            order_number=o.get("order_number", order_id),
                            delivery_otp=o.get("delivery_otp", "4892"),
                            driver_name=o.get("driver_name", "Ramesh Varma")
                        )
                    )
                except Exception as err:
                    print(f"Delivery SMS notice: {err}")

            return {"success": True, "new_status": o["status"]}
    raise HTTPException(status_code=404, detail="Order not found")

