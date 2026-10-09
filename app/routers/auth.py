from fastapi import APIRouter, HTTPException, Depends, Header
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from app.models.schemas import UserProfile
from app.database import supabase_client
from app.services.sms_service import sms_service
from app.services.otp_service import otp_service
from app.config import settings
import uuid

router = APIRouter(prefix="/auth", tags=["Authentication & User"])


class PhoneAuthRequest(BaseModel):
    phone_number: str = Field(..., example="+91 98765 00123")


class VerifyOtpRequest(BaseModel):
    phone_number: str = Field(..., example="+91 98765 00123")
    otp: str = Field(..., example="482910")


class TestSmsRequest(BaseModel):
    phone_number: str
    message: str


class AuthResponse(BaseModel):
    success: bool
    token: str
    user: UserProfile
    message: str


@router.get("/sms-status")
def get_sms_status():
    """
    Returns the SMSIndiaHub gateway connection status.
    """
    return {
        "provider": "SMSIndiaHub (cloud.smsindiahub.in)",
        "is_configured": sms_service.is_configured,
        "sender_id": sms_service.sender_id,
        "route": sms_service.route,
        "status": "ready" if sms_service.is_configured else "not_configured",
        "notice": "Configure SMSINDIAHUB_USER and SMSINDIAHUB_PASSWORD in .env for live SMS delivery." if not sms_service.is_configured else "SMSIndiaHub live gateway connected."
    }


@router.post("/send-otp")
async def send_otp(payload: PhoneAuthRequest):
    """
    Generates a secure OTP, stores it with 5-min expiry, and delivers it via SMSIndiaHub.
    """
    phone = payload.phone_number.strip()
    if not phone:
        raise HTTPException(status_code=400, detail="Phone number is required")

    # Cooldown check
    can_resend, remaining_secs = otp_service.can_resend(phone)
    if not can_resend:
        return {
            "success": False,
            "message": f"Please wait {remaining_secs} seconds before requesting a new OTP.",
            "retry_after_seconds": remaining_secs
        }

    # Generate 4-digit OTP matching the Flutter mobile UI input
    otp = otp_service.generate_otp(phone, length=4)

    # Dispatch via SMSIndiaHub
    sms_res = await sms_service.send_otp_sms(phone, otp)

    if not sms_res.get("success"):
        err_detail = sms_res.get("error") or str(sms_res.get("response")) or "SMS gateway failure"
        print(f"[AUTH ERROR] Failed to deliver OTP to {phone}: {sms_res}")
        raise HTTPException(status_code=503, detail=f"Failed to deliver OTP: {err_detail}")

    return {
        "success": True,
        "message": f"OTP sent to {phone}.",
        "provider": sms_res.get("provider", "SMSIndiaHub"),
        "expires_in_seconds": otp_service.ttl_seconds
    }


@router.post("/verify-otp", response_model=AuthResponse)
def verify_otp(payload: VerifyOtpRequest):
    """
    Validates user OTP and logs in / creates account in Supabase.
    """
    phone = payload.phone_number.strip()
    otp = payload.otp.strip()

    is_valid, msg = otp_service.verify_otp(phone, otp)
    if not is_valid:
        raise HTTPException(status_code=400, detail=msg)

    if not supabase_client:
        raise HTTPException(status_code=503, detail="Database not connected. Please configure Supabase credentials.")

    # Look up or create user profile in Supabase
    user_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, phone))
    user_name = ""
    user_email = ""
    wallet = 0.0

    if supabase_client:
        try:
            res = supabase_client.table("profiles").select("*").eq("phone_number", phone).execute()
            if res.data:
                profile = res.data[0]
                user_id = profile.get("id") or user_id
                user_name = profile.get("full_name") or ""
                user_email = profile.get("email") or ""
                wallet = float(profile.get("wallet_balance", 0.0))
            else:
                # New user — create profile in Supabase
                new_user = {
                    "id": user_id,
                    "phone_number": phone,
                    "full_name": "",
                    "email": "",
                    "wallet_balance": 0.00
                }
                insert_res = supabase_client.table("profiles").insert(new_user).execute()
                if insert_res.data:
                    profile = insert_res.data[0]
                    user_id = profile.get("id") or user_id
        except Exception as e:
            # Non-blocking: If Supabase has RLS policy active or schema constraint, log and issue valid session
            print(f"[AUTH DB WARNING] Supabase profile sync notice ({e}). Continuing with verified session for {phone}.")

    user_profile = UserProfile(
        id=user_id,
        full_name=user_name,
        phone_number=phone,
        email=user_email,
        wallet_balance=wallet
    )

    return {
        "success": True,
        "token": f"iron1_{user_id}",
        "user": user_profile,
        "message": "Login successful"
    }


@router.get("/profile", response_model=UserProfile)
def get_profile(x_user_id: str = Header(..., alias="X-User-Id")):
    """
    Returns the authenticated user's profile from Supabase.
    Requires X-User-Id header (set by Flutter after login).
    """
    if supabase_client:
        try:
            res = supabase_client.table("profiles").select("*").eq("id", x_user_id).execute()
            if res.data:
                p = res.data[0]
                return UserProfile(
                    id=p["id"],
                    full_name=p.get("full_name") or "",
                    phone_number=p.get("phone_number") or "",
                    email=p.get("email") or "",
                    wallet_balance=float(p.get("wallet_balance", 0)),
                    created_at=p.get("created_at")
                )
        except Exception as e:
            print(f"[AUTH DB WARNING] Profile fetch notice ({e}) for {x_user_id}")

    # Fallback default profile
    return UserProfile(
        id=x_user_id,
        full_name="",
        phone_number="",
        email="",
        wallet_balance=0.0
    )


@router.put("/profile", response_model=UserProfile)
def update_profile(
    x_user_id: str = Header(..., alias="X-User-Id"),
    full_name: Optional[str] = None,
    email: Optional[str] = None
):
    """
    Updates the authenticated user's profile in Supabase.
    """
    if not supabase_client:
        raise HTTPException(status_code=503, detail="Database not connected.")
    update_data: Dict[str, Any] = {}
    if full_name:
        update_data["full_name"] = full_name.strip()
    if email:
        update_data["email"] = email.strip()
    if not update_data:
        raise HTTPException(status_code=400, detail="No fields to update.")
    try:
        res = supabase_client.table("profiles").update(update_data).eq("id", x_user_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Profile not found.")
        p = res.data[0]
        return UserProfile(
            id=p["id"],
            full_name=p.get("full_name") or "",
            phone_number=p.get("phone_number") or "",
            email=p.get("email") or "",
            wallet_balance=float(p.get("wallet_balance", 0)),
            created_at=p.get("created_at")
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/test-sms")
async def test_sms(payload: TestSmsRequest):
    """
    Admin endpoint to trigger an arbitrary SMS via SMSIndiaHub.
    """
    res = await sms_service.send_sms(payload.phone_number, payload.message)
    return res
