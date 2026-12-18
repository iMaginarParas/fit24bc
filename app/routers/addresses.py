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
    
    new_addr = {
        "id": str(uuid.uuid4()),
        "user_id": x_user_id,
        **payload.model_dump()
    }

    if supabase_client:
        try:
            try:
                prof = supabase_client.table("profiles").select("id").eq("id", x_user_id).limit(1).execute()
                if not prof.data:
                    supabase_client.table("profiles").insert({
                        "id": x_user_id,
                        "full_name": "IRON 1 Customer",
                        "phone_number": "",
                        "email": "",
                        "wallet_balance": 0.0,
                    }).execute()
            except Exception:
                pass
            if payload.is_default:
                try:
                    supabase_client.table("addresses").update({"is_default": False}).eq("user_id", x_user_id).execute()
                except Exception:
                    pass
            res = supabase_client.table("addresses").insert(new_addr).execute()
            if res.data:
                return res.data[0]
        except Exception as e:
            print(f"[ADDRESS DB WARNING] Failed to persist to Supabase ({e}). Returning address object.")

    return AddressSchema(**new_addr)


@router.put("/{address_id}", response_model=AddressSchema)
def update_address(address_id: str, payload: AddressCreate, x_user_id: Optional[str] = Header(None, alias="X-User-Id")):
    """Updates an existing address for the authenticated user."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Authentication required to update address.")

    if supabase_client:
        try:
            if payload.is_default:
                try:
                    supabase_client.table("addresses").update({"is_default": False}).eq("user_id", x_user_id).execute()
                except Exception:
                    pass
            res = (
                supabase_client.table("addresses")
                .update(payload.model_dump())
                .eq("id", address_id)
                .eq("user_id", x_user_id)
                .execute()
            )
            if res.data:
                return res.data[0]
        except Exception as e:
            print(f"[ADDRESS DB WARNING] Failed to update address in Supabase ({e})")

    return AddressSchema(id=address_id, user_id=x_user_id, **payload.model_dump())


@router.delete("/{address_id}")
def delete_address(address_id: str, x_user_id: Optional[str] = Header(None, alias="X-User-Id")):
    """Deletes an address belonging to the authenticated user."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="Authentication required to delete address.")

    if supabase_client:
        try:
            supabase_client.table("addresses").delete().eq("id", address_id).eq("user_id", x_user_id).execute()
        except Exception as e:
            print(f"[ADDRESS DB WARNING] Failed to delete address in Supabase ({e})")

    return {"success": True, "message": "Address deleted"}
