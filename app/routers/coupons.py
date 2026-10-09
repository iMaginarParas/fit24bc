from fastapi import APIRouter, HTTPException, Header
from typing import List, Optional
from pydantic import BaseModel
from app.models.schemas import CouponSchema
from app.database import MOCK_COUPONS, supabase_client

router = APIRouter(prefix="/coupons", tags=["Coupons & Offers"])


class CouponApplyRequest(BaseModel):
    code: str
    order_amount: float
    user_id: Optional[str] = None  # passed by frontend for usage check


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
    # Fallback to static seed data when Supabase is unavailable
    return [c for c in MOCK_COUPONS if c["is_active"]]


@router.post("/apply", response_model=CouponApplyResponse)
def apply_coupon(payload: CouponApplyRequest, x_user_id: Optional[str] = Header(None, alias="X-User-Id")):
    """
    Validates and applies a coupon code.
    Checks per-user usage history to prevent reuse of single-use coupons.
    """
    code_upper = payload.code.strip().upper()
    coupon = None

    if supabase_client:
        try:
            res = supabase_client.table("coupons").select("*").eq("code", code_upper).eq("is_active", True).single().execute()
            coupon = res.data if res.data else None
        except Exception as e:
            print(f"Supabase coupon lookup error: {e}")

    # Fallback to seed data
    if coupon is None:
        coupon = next((c for c in MOCK_COUPONS if c["code"] == code_upper and c["is_active"]), None)

    if not coupon:
        raise HTTPException(status_code=400, detail="Invalid or expired coupon code")

    if payload.order_amount < float(coupon["min_order_value"]):
        raise HTTPException(
            status_code=400,
            detail=f"Coupon valid only on orders above \u20b9{coupon['min_order_value']:.0f}"
        )

    # Check if user has already used this coupon (if Supabase connected)
    effective_user_id = x_user_id or payload.user_id
    if supabase_client and effective_user_id:
        try:
            usage_res = (
                supabase_client.table("coupon_usages")
                .select("id")
                .eq("user_id", effective_user_id)
                .eq("coupon_code", code_upper)
                .execute()
            )
            if usage_res.data:
                raise HTTPException(status_code=400, detail="You have already used this coupon.")
        except HTTPException:
            raise
        except Exception as e:
            print(f"Coupon usage check error (non-critical): {e}")

    discount = 0.0
    if coupon["discount_type"] == "PERCENTAGE":
        discount = (payload.order_amount * float(coupon["discount_value"])) / 100.0
        if coupon.get("max_discount"):
            discount = min(discount, float(coupon["max_discount"]))
    elif coupon["discount_type"] == "FLAT":
        discount = float(coupon["discount_value"])

    discount = min(discount, payload.order_amount)
    final_amount = max(0.0, payload.order_amount - discount)

    return {
        "valid": True,
        "discount_amount": round(discount, 2),
        "message": f"Yay! You saved \u20b9{discount:.0f} with {coupon['code']}",
        "final_amount": round(final_amount, 2)
    }
