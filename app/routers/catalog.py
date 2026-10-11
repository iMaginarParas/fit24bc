from fastapi import APIRouter, HTTPException, Query
from typing import List, Optional
from app.models.schemas import ServiceSchema, CategorySchema, ItemSchema
from app.database import MOCK_SERVICES, MOCK_CATEGORIES, MOCK_ITEMS, supabase_client, CATALOG_OVERRIDES, SERVICE_OVERRIDES

router = APIRouter(prefix="/catalog", tags=["Catalog & Services"])

@router.get("/services", response_model=List[ServiceSchema])
def get_services():
    services = []
    if supabase_client:
        try:
            res = supabase_client.table("services").select("*").eq("is_active", True).order("display_order").execute()
            if res.data:
                services = res.data
        except Exception as e:
            print(f"Supabase get_services error: {e}")
    if not services:
        services = [dict(s) for s in MOCK_SERVICES]
    else:
        services = [dict(s) for s in services]

    # Overlay live Admin overrides
    for s in services:
        if s.get("id") in SERVICE_OVERRIDES:
            s.update(SERVICE_OVERRIDES[s["id"]])

    # Ensure Steam Iron is always first
    def sort_key(s):
        name = s.get("name", "").lower()
        is_steam = s.get("id") == "steam_press" or "steam iron" in name or "steam press" in name
        return (0 if is_steam else 1, s.get("display_order", 99))

    return sorted(services, key=sort_key)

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
    items = []
    if supabase_client:
        try:
            query = supabase_client.table("items").select("*")
            if service_id:
                query = query.eq("service_id", service_id)
            if category_id:
                query = query.eq("category_id", category_id)
            res = query.execute()
            if res.data:
                items = [dict(it) for it in res.data]
        except Exception as e:
            print(f"Supabase get_items error: {e}")
            
    if not items:
        filtered = [dict(it) for it in MOCK_ITEMS]
        if service_id:
            filtered = [item for item in filtered if item["service_id"] == service_id]
        if category_id:
            filtered = [item for item in filtered if item["category_id"] == category_id]
        items = filtered

    # Overlay live Admin price overrides
    for it in items:
        if it.get("id") in CATALOG_OVERRIDES:
            it.update(CATALOG_OVERRIDES[it["id"]])

    return items

@router.get("/item/{item_id}", response_model=ItemSchema)
def get_item(item_id: str):
    for item in MOCK_ITEMS:
        if item["id"] == item_id:
            return item
    raise HTTPException(status_code=404, detail="Item not found")
