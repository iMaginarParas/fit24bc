from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
from app.models.schemas import UserProfile
from app.database import supabase_client

router = APIRouter(prefix="/auth", tags=["Authentication & User"])

class PhoneAuthRequest(BaseModel):
    phone_number: str

class VerifyOtpRequest(BaseModel):
    phone_number: str
    otp: str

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

@router.post("/send-otp")
def send_otp(payload: PhoneAuthRequest):
    # In live Supabase, calls supabase.auth.sign_in_with_otp
    if supabase_client:
        try:
            supabase_client.auth.sign_in_with_otp({"phone": payload.phone_number})
        except Exception as e:
            print(f"Supabase send_otp warning: {e}")
            
    return {
        "success": True,
        "message": f"OTP sent successfully to {payload.phone_number}. (Use demo OTP: 1234)",
        "demo_otp": "1234"
    }

@router.post("/verify-otp", response_model=AuthResponse)
def verify_otp(payload: VerifyOtpRequest):
    if payload.otp != "1234" and len(payload.otp) != 4 and len(payload.otp) != 6:
        raise HTTPException(status_code=400, detail="Invalid verification code")

    user_profile = UserProfile(
        id=MOCK_USER["id"],
        full_name=MOCK_USER["full_name"],
        phone_number=payload.phone_number,
        email=MOCK_USER["email"],
        wallet_balance=MOCK_USER["wallet_balance"]
    )

    return {
        "success": True,
        "token": "iron1_jwt_mock_token_secure_xyz",
        "user": user_profile,
        "message": "Login successful"
    }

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
