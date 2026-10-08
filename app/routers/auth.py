from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from app.models.schemas import UserProfile
from app.database import supabase_client
from app.services.sms_service import sms_service
from app.services.otp_service import otp_service
from app.config import settings

router = APIRouter(prefix="/auth", tags=["Authentication & User"])

class PhoneAuthRequest(BaseModel):
    phone_number: str = Field(..., example="+91 98765 00123")

class VerifyOtpRequest(BaseModel):
    phone_number: str = Field(..., example="+91 98765 00123")
    otp: str = Field(..., example="123456")

class TestSmsRequest(BaseModel):
    phone_number: str
    message: str

class AuthResponse(BaseModel):
    success: bool
    token: str
    user: UserProfile
    message: str

MOCK_USER = {
    "id": "usr-8891-iron1",
    "full_name": "Arjun Sharma",
    "phone_number": "+91 98765 00123",
    "email": "arjun.sharma@example.com",
    "wallet_balance": 250.00
}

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
        "status": "ready" if sms_service.is_configured else "development_mock_mode",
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

    # Generate 6-digit OTP
    otp = otp_service.generate_otp(phone, length=6)

    # Dispatch via SMSIndiaHub
    sms_res = await sms_service.send_otp_sms(phone, otp)

    # Forward to Supabase auth if connected
    if supabase_client:
        try:
            supabase_client.auth.sign_in_with_otp({"phone": phone})
        except Exception as e:
            print(f"Supabase auth notice: {e}")

    resp: Dict[str, Any] = {
        "success": True,
        "message": f"OTP sent to {phone} via SMSIndiaHub.",
        "provider": sms_res.get("provider", "SMSIndiaHub"),
        "expires_in_seconds": otp_service.ttl_seconds
    }

    # Provide dev_otp when in development mode, credentials not configured, or live carrier delivery failed
    if settings.DEBUG or not sms_service.is_configured or not sms_res.get("success"):
        resp["dev_otp"] = otp
        resp["demo_fallback"] = "1234 or 123456"

    return resp

@router.post("/verify-otp", response_model=AuthResponse)
def verify_otp(payload: VerifyOtpRequest):
    """
    Validates user OTP and logs in / creates account.
    """
    phone = payload.phone_number.strip()
    otp = payload.otp.strip()

    is_valid, msg = otp_service.verify_otp(phone, otp)
    if not is_valid:
        raise HTTPException(status_code=400, detail=msg)

    # Supabase profile handling
    user_id = MOCK_USER["id"]
    user_name = MOCK_USER["full_name"]
    user_email = MOCK_USER["email"]
    wallet = MOCK_USER["wallet_balance"]

    if supabase_client:
        try:
            # Check or insert profile in Supabase
            res = supabase_client.table("profiles").select("*").eq("phone_number", phone).execute()
            if res.data:
                profile = res.data[0]
                user_id = profile.get("id", user_id)
                user_name = profile.get("full_name", user_name)
                user_email = profile.get("email", user_email)
                wallet = float(profile.get("wallet_balance", wallet))
            else:
                new_user = {
                    "phone_number": phone,
                    "full_name": user_name,
                    "email": user_email,
                    "wallet_balance": wallet
                }
                insert_res = supabase_client.table("profiles").insert(new_user).execute()
                if insert_res.data:
                    user_id = insert_res.data[0].get("id", user_id)
        except Exception as e:
            print(f"Supabase profile query notice: {e}")

    user_profile = UserProfile(
        id=user_id,
        full_name=user_name,
        phone_number=phone,
        email=user_email,
        wallet_balance=wallet
    )

    return {
        "success": True,
        "token": f"iron1_jwt_auth_token_{user_id}",
        "user": user_profile,
        "message": "Login successful"
    }

@router.post("/test-sms")
async def test_sms(payload: TestSmsRequest):
    """
    Admin/developer test endpoint to trigger an arbitrary SMS via SMSIndiaHub.
    """
    res = await sms_service.send_sms(payload.phone_number, payload.message)
    return res

@router.get("/profile", response_model=UserProfile)
def get_profile():
    return UserProfile(**MOCK_USER)

@router.put("/profile", response_model=UserProfile)
def update_profile(full_name: Optional[str] = None, email: Optional[str] = None):
    if full_name:
        MOCK_USER["full_name"] = full_name
    if email:
        MOCK_USER["email"] = email
    return UserProfile(**MOCK_USER)
