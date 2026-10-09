from fastapi import APIRouter, HTTPException, Header
from typing import List, Optional
import uuid
from app.models.schemas import AddressCreate, AddressSchema
from app.database import supabase_client

router = APIRouter(prefix="/addresses", tags=["Delivery Addresses"])


def _require_supabase():
    if not supabase_client:
        raise HTTPException(status_code=503, detail="Database not connected.")


@router.get("", response_model=List[AddressSchema])
def list_addresses(x_user_id: Optional[str] = Header(None, alias="X-User-Id")):
    """Returns all saved addresses for the authenticated user. Returns empty list if not logged in."""
    if not x_user_id:
        return []
    _require_supabase()
    try:
        res = (
            supabase_client.table("addresses")
            .select("*")
            .eq("user_id", x_user_id)
            .order("is_default", desc=True)
            .execute()
        )
        return res.data or []
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("", response_model=AddressSchema)
def add_address(payload: AddressCreate, x_user_id: Optional[str] = Header(None, alias="X-User-Id")):
    """Saves a new delivery address for the authenticated user."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Authentication required to save address.")
    _require_supabase()
    try:
        new_addr = {
            "id": str(uuid.uuid4()),
            "user_id": x_user_id,
            **payload.model_dump()
        }

        # If this is marked as default, clear other defaults first
        if payload.is_default:
            supabase_client.table("addresses").update({"is_default": False}).eq("user_id", x_user_id).execute()

        res = supabase_client.table("addresses").insert(new_addr).execute()
        if not res.data:
            raise HTTPException(status_code=500, detail="Failed to save address.")
        return res.data[0]
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/{address_id}", response_model=AddressSchema)
def update_address(address_id: str, payload: AddressCreate, x_user_id: Optional[str] = Header(None, alias="X-User-Id")):
    """Updates an existing address for the authenticated user."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Authentication required to update address.")
    _require_supabase()
    try:
        update_data = payload.model_dump()

        if payload.is_default:
            supabase_client.table("addresses").update({"is_default": False}).eq("user_id", x_user_id).execute()

        res = (
            supabase_client.table("addresses")
            .update(update_data)
            .eq("id", address_id)
            .eq("user_id", x_user_id)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Address not found.")
        return res.data[0]
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/{address_id}")
def delete_address(address_id: str, x_user_id: Optional[str] = Header(None, alias="X-User-Id")):
    """Deletes an address belonging to the authenticated user."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Authentication required to delete address.")
    _require_supabase()
    try:
        supabase_client.table("addresses").delete().eq("id", address_id).eq("user_id", x_user_id).execute()
        return {"success": True, "message": "Address deleted"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
