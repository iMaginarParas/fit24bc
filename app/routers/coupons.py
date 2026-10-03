from fastapi import APIRouter, HTTPException
from typing import List
from pydantic import BaseModel
from app.models.schemas import CouponSchema
from app.database import MOCK_COUPONS, supabase_client

router = APIRouter(prefix="/coupons", tags=["Coupons & Offers"])

class CouponApplyRequest(BaseModel):
    code: str
    order_amount: float

class CouponApplyResponse(BaseModel):
    valid: bool
    discount_amount: float
    message: str
    final_amount: float

@router.get("", response_model=List[CouponSchema])
def list_coupons():
    if supabase_client:
        try:
            res = supabase_client.table("coupons").select("*").eq("is_active", True).execute()
            if res.data:
                return res.data
        except Exception as e:
            print(f"Supabase list_coupons error: {e}")
    return MOCK_COUPONS

@router.post("/apply", response_model=CouponApplyResponse)
def apply_coupon(payload: CouponApplyRequest):
    code_upper = payload.code.strip().upper()
    coupon = next((c for c in MOCK_COUPONS if c["code"] == code_upper and c["is_active"]), None)
    
    if not coupon:
        raise HTTPException(status_code=400, detail="Invalid or expired coupon code")

    if payload.order_amount < coupon["min_order_value"]:
        raise HTTPException(
            status_code=400, 
            detail=f"Coupon valid only on orders above ₹{coupon['min_order_value']:.0f}"
        )

    discount = 0.0
    if coupon["discount_type"] == "PERCENTAGE":
        discount = (payload.order_amount * coupon["discount_value"]) / 100.0
        if coupon.get("max_discount"):
            discount = min(discount, coupon["max_discount"])
    elif coupon["discount_type"] == "FLAT":
        discount = coupon["discount_value"]

    discount = min(discount, payload.order_amount)
    final_amount = max(0.0, payload.order_amount - discount)

    return {
        "valid": True,
        "discount_amount": discount,
        "message": f"Yay! You saved ₹{discount:.0f} with {coupon['code']}",
        "final_amount": final_amount
    }
