from fastapi import APIRouter, HTTPException, Query
from typing import List, Optional
from app.models.schemas import ServiceSchema, CategorySchema, ItemSchema
from app.database import MOCK_SERVICES, MOCK_CATEGORIES, MOCK_ITEMS, supabase_client

router = APIRouter(prefix="/catalog", tags=["Catalog & Services"])

@router.get("/services", response_model=List[ServiceSchema])
def get_services():
    if supabase_client:
        try:
            res = supabase_client.table("services").select("*").eq("is_active", True).order("display_order").execute()
            if res.data:
                return res.data
        except Exception as e:
            print(f"Supabase get_services error: {e}")
    return MOCK_SERVICES

@router.get("/categories", response_model=List[CategorySchema])
def get_categories():
    if supabase_client:
        try:
            res = supabase_client.table("categories").select("*").order("display_order").execute()
            if res.data:
                return res.data
        except Exception as e:
            print(f"Supabase get_categories error: {e}")
    return MOCK_CATEGORIES

@router.get("/items", response_model=List[ItemSchema])
def get_items(
    service_id: Optional[str] = Query(None, description="Filter items by service ID"),
    category_id: Optional[str] = Query(None, description="Filter items by category ID")
):
    if supabase_client:
        try:
            query = supabase_client.table("items").select("*")
            if service_id:
                query = query.eq("service_id", service_id)
            if category_id:
                query = query.eq("category_id", category_id)
            res = query.execute()
            if res.data:
                return res.data
        except Exception as e:
            print(f"Supabase get_items error: {e}")
            
    filtered = MOCK_ITEMS
    if service_id:
        filtered = [item for item in filtered if item["service_id"] == service_id]
    if category_id:
        filtered = [item for item in filtered if item["category_id"] == category_id]
    return filtered

@router.get("/item/{item_id}", response_model=ItemSchema)
def get_item(item_id: str):
    for item in MOCK_ITEMS:
        if item["id"] == item_id:
            return item
    raise HTTPException(status_code=404, detail="Item not found")
