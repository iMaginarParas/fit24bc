from fastapi import APIRouter, HTTPException
from typing import List
import uuid
from app.models.schemas import AddressCreate, AddressSchema
from app.database import MOCK_ADDRESSES, supabase_client

router = APIRouter(prefix="/addresses", tags=["Delivery Addresses"])

@router.get("", response_model=List[AddressSchema])
def list_addresses():
    if supabase_client:
        try:
            res = supabase_client.table("addresses").select("*").execute()
            if res.data:
                return res.data
        except Exception as e:
            print(f"Supabase list_addresses error: {e}")
    return MOCK_ADDRESSES

@router.post("", response_model=AddressSchema)
def add_address(payload: AddressCreate):
    new_addr = {
        "id": f"addr-{uuid.uuid4().hex[:6]}",
        "user_id": "demo-user",
        **payload.model_dump()
    }
    if new_addr.get("is_default"):
        for a in MOCK_ADDRESSES:
            a["is_default"] = False

    if supabase_client:
        try:
            res = supabase_client.table("addresses").insert(new_addr).execute()
            if res.data:
                return res.data[0]
        except Exception as e:
            print(f"Supabase add_address error: {e}")

    MOCK_ADDRESSES.append(new_addr)
    return new_addr

@router.delete("/{address_id}")
def delete_address(address_id: str):
    global MOCK_ADDRESSES
    MOCK_ADDRESSES = [a for a in MOCK_ADDRESSES if a["id"] != address_id]
    if supabase_client:
        try:
            supabase_client.table("addresses").delete().eq("id", address_id).execute()
        except Exception as e:
            print(f"Supabase delete_address error: {e}")
    return {"success": True, "message": "Address deleted"}
