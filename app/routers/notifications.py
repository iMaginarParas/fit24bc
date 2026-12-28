from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from app.database import supabase_client
from app.services.push_service import (
    ALLOWED_ROLES,
    CHANNEL_CUSTOMER_ORDER,
    CHANNEL_DRIVER_PICKUP,
    CHANNEL_VENDOR_ORDER,
    push_service,
)

router = APIRouter(prefix="/notifications", tags=["Push Notifications (FCM)"])


class RegisterTokenRequest(BaseModel):
    app_role: str
    fcm_token: str
    user_id: Optional[str] = ""
    phone: Optional[str] = ""
    platform: Optional[str] = "android"
    device_name: Optional[str] = ""


class UnregisterTokenRequest(BaseModel):
    app_role: Optional[str] = None
    fcm_token: Optional[str] = None
    user_id: Optional[str] = None
    phone: Optional[str] = None


class TestPushRequest(BaseModel):
    app_role: str = "DRIVER"
    phone: Optional[str] = None
    user_id: Optional[str] = None
    title: Optional[str] = "IRON 1 Test Alert"
    body: Optional[str] = "Background push notifications are active!"


@router.get("/status")
def get_push_status():
    """Returns FCM service configuration status and active device counts per app role."""
    status = push_service.status()
    counts = push_service.get_role_counts(supabase_client)
    return {
        **status,
        "registered_devices": counts,
    }


@router.post("/register-token")
def register_fcm_token(payload: RegisterTokenRequest):
    """Stores or refreshes an Android/iOS FCM device token for Customer, Driver, or Workshop apps."""
    role = payload.app_role.strip().upper()
    if role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid app_role '{payload.app_role}'")
    if not payload.fcm_token.strip():
        raise HTTPException(status_code=400, detail="fcm_token is required")

    rec = push_service.register_token(
        supabase_client,
        app_role=role,
        fcm_token=payload.fcm_token,
        user_id=payload.user_id or "",
        phone=payload.phone or "",
        platform=payload.platform or "android",
        device_name=payload.device_name or "",
    )
    if not rec:
        raise HTTPException(status_code=500, detail="Unable to register push token")
    return {"success": True, "id": rec["id"], "app_role": role}


@router.post("/unregister-token")
def unregister_fcm_token(payload: UnregisterTokenRequest):
    """Deactivates an FCM token on sign-out so alerts stop for logged-out devices."""
    deactivated = push_service.unregister_token(
        supabase_client,
        app_role=payload.app_role,
        fcm_token=payload.fcm_token,
        user_id=payload.user_id,
        phone=payload.phone,
    )
    return {"success": True, "deactivated": deactivated}


@router.post("/test")
def send_test_push(payload: TestPushRequest):
    """Sends a manual test FCM notification to matching registered devices."""
    role = payload.app_role.strip().upper()
    if role not in ALLOWED_ROLES:
        raise HTTPException(status_code=400, detail="Invalid app_role")

    tokens = push_service._fetch_tokens(
        supabase_client,
        role,
        user_ids=[payload.user_id] if payload.user_id else None,
        phone=payload.phone,
    )
    channel_map = {
        "DRIVER": CHANNEL_DRIVER_PICKUP,
        "VENDOR": CHANNEL_VENDOR_ORDER,
        "CUSTOMER": CHANNEL_CUSTOMER_ORDER,
        "ADMIN": CHANNEL_VENDOR_ORDER,
    }
    res = push_service.send_to_tokens(
        supabase_client,
        tokens,
        title=payload.title or "IRON 1 Test Alert",
        body=payload.body or "Background push notifications are active!",
        channel_id=channel_map[role],
        android_priority="max" if role in ("DRIVER", "VENDOR") else "high",
        data={
            "type": "TEST_ALERT",
            "ring": "true" if role == "DRIVER" else "false",
        },
    )
    return {"success": res.get("sent", 0) > 0, **res}
