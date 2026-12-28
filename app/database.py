import os
import copy
import uuid
from typing import Optional, List, Dict, Any
from app.config import settings
from app.utils.fallback_db import FallbackStore, ResilientSupabaseProxy

# Attempt Supabase client import
raw_supabase_client = None
try:
    if settings.SUPABASE_URL and "your-project-id" not in settings.SUPABASE_URL:
        from supabase import create_client, Client
        raw_supabase_client = create_client(
            settings.SUPABASE_URL,
            settings.SUPABASE_SERVICE_ROLE_KEY or settings.SUPABASE_ANON_KEY
        )
        print("Connected to Supabase client!")
    else:
        print("Using local fallback store (configure SUPABASE_URL in .env to connect to live Supabase)")
except Exception as e:
    print(f"Supabase connection notice: {e}. Falling back to local store.")

# Local In-Memory Storage for standalone development and immediate testing
MOCK_SERVICES = [
    {
        "id": "steam_press",
        "name": "Steam Iron",
        "tagline": "Crisp, wrinkle-free & sanitized",
        "description": "German vacuum steam iron technology, temperature controlled with zero fabric shine guarantee.",
        "icon": "iron",
        "color_hex": "1055CC",
        "estimated_hours": 24,
        "min_order_amount": 149.0,
        "is_active": True,
        "display_order": 1
    },
    {
        "id": "wash_steam",
        "name": "Wash & Steam Iron",
        "tagline": "Complete fabric revitalization",
        "description": "Gentle antibacterial wash followed by premium steam press and hanger packaging.",
        "icon": "local_laundry_service",
        "color_hex": "00897B",
        "estimated_hours": 48,
        "min_order_amount": 199.0,
        "is_active": True,
        "display_order": 2
    },
    {
        "id": "dry_cleaning",
        "name": "Premium Dry Clean",
        "tagline": "Eco-friendly chemical-free care",
        "description": "Specialized dry cleaning for silks, blazers, designer ethnic wear, and delicate woolens.",
        "icon": "dry_cleaning",
        "color_hex": "6A1B9A",
        "estimated_hours": 72,
        "min_order_amount": 299.0,
        "is_active": True,
        "display_order": 3
    },
    {
        "id": "wash_fold",
        "name": "Wash & Fold",
        "tagline": "Everyday wear neatly bundled",
        "description": "Daily clothes washed with premium allergen-free detergent and neatly folded.",
        "icon": "inventory_2",
        "color_hex": "E65100",
        "estimated_hours": 48,
        "min_order_amount": 149.0,
        "is_active": True,
        "display_order": 4
    },
    {
        "id": "express_iron",
        "name": "Express 6-Hour Iron",
        "tagline": "Superfast turnaround",
        "description": "Same-day pickup, high-priority steam press, and delivery within 6 hours.",
        "icon": "bolt",
        "color_hex": "D84315",
        "estimated_hours": 6,
        "min_order_amount": 249.0,
        "is_active": True,
        "display_order": 5
    },
    {
        "id": "shoe_care",
        "name": "Shoe & Bag Spa",
        "tagline": "Deep restoration & conditioning",
        "description": "Revitalize sneakers, suede boots, leather formals, and luxury handbags.",
        "icon": "roller_skating",
        "color_hex": "37474F",
        "estimated_hours": 72,
        "min_order_amount": 349.0,
        "is_active": True,
        "display_order": 6
    }
]

MOCK_CATEGORIES = [
    {"id": "men", "name": "Men", "icon": "man", "display_order": 1},
    {"id": "women", "name": "Women", "icon": "woman", "display_order": 2},
    {"id": "kids", "name": "Kids", "icon": "child_care", "display_order": 3},
    {"id": "household", "name": "Household", "icon": "bed", "display_order": 4},
    {"id": "heavy", "name": "Heavy & Woolen", "icon": "ac_unit", "display_order": 5}
]

MOCK_ITEMS = [
    # 1. STEAM PRESS
    # 1.1 Men's wear / general ironing
    {"id": "sp_m_pants", "name": "Pants", "category_id": "men", "service_id": "steam_press", "price": 12.0, "original_price": 15.0, "icon": "airline_seat_legroom_extra", "popular": True, "unit": "piece"},
    {"id": "sp_m_shirt", "name": "Shirt", "category_id": "men", "service_id": "steam_press", "price": 12.0, "original_price": 15.0, "icon": "checkroom", "popular": True, "unit": "piece"},
    {"id": "sp_m_tshirt", "name": "T-shirt", "category_id": "men", "service_id": "steam_press", "price": 12.0, "original_price": 15.0, "icon": "checkroom", "popular": True, "unit": "piece"},
    {"id": "sp_m_kurta_top", "name": "Kurta Top", "category_id": "men", "service_id": "steam_press", "price": 12.0, "original_price": 16.0, "icon": "accessibility", "popular": True, "unit": "piece"},
    {"id": "sp_m_kurta_bottom", "name": "Kurta Bottom", "category_id": "men", "service_id": "steam_press", "price": 12.0, "original_price": 16.0, "icon": "accessibility", "popular": False, "unit": "piece"},
    {"id": "sp_m_shorts", "name": "Shorts", "category_id": "men", "service_id": "steam_press", "price": 8.0, "original_price": 12.0, "icon": "airline_seat_legroom_extra", "popular": False, "unit": "piece"},
    {"id": "sp_m_dhoti", "name": "Dhoti", "category_id": "men", "service_id": "steam_press", "price": 20.0, "original_price": 25.0, "icon": "accessibility", "popular": False, "unit": "piece"},
    {"id": "sp_m_shalya", "name": "Shalya", "category_id": "men", "service_id": "steam_press", "price": 10.0, "original_price": 15.0, "icon": "waves", "popular": False, "unit": "piece"},
    {"id": "sp_m_blazer", "name": "Blazer", "category_id": "men", "service_id": "steam_press", "price": 40.0, "original_price": 60.0, "icon": "badge", "popular": True, "unit": "piece"},

    # 1.2 Ladies' wear
    {"id": "sp_w_kurta_top", "name": "Kurta Top", "category_id": "women", "service_id": "steam_press", "price": 12.0, "original_price": 16.0, "icon": "checkroom", "popular": True, "unit": "piece"},
    {"id": "sp_w_kurta_bottom", "name": "Kurta Bottom", "category_id": "women", "service_id": "steam_press", "price": 12.0, "original_price": 16.0, "icon": "accessibility", "popular": False, "unit": "piece"},
    {"id": "sp_w_dupatta", "name": "Dupatta (Any)", "category_id": "women", "service_id": "steam_press", "price": 10.0, "original_price": 15.0, "icon": "waves", "popular": True, "unit": "piece"},
    {"id": "sp_w_formal_shirt", "name": "Formal Shirt", "category_id": "women", "service_id": "steam_press", "price": 12.0, "original_price": 16.0, "icon": "checkroom", "popular": False, "unit": "piece"},
    {"id": "sp_w_skirt", "name": "Skirt", "category_id": "women", "service_id": "steam_press", "price": 12.0, "original_price": 16.0, "icon": "checkroom", "popular": False, "unit": "piece"},
    {"id": "sp_w_designer_dress", "name": "Designer Dress", "category_id": "women", "service_id": "steam_press", "price": 15.0, "original_price": 22.0, "icon": "flare", "popular": True, "unit": "piece"},
    {"id": "sp_w_cotton_saree", "name": "Cotton Saree", "category_id": "women", "service_id": "steam_press", "price": 40.0, "original_price": 50.0, "icon": "waves", "popular": True, "unit": "piece"},
    {"id": "sp_w_silk_saree", "name": "Silk Saree", "category_id": "women", "service_id": "steam_press", "price": 40.0, "original_price": 55.0, "icon": "waves", "popular": True, "unit": "piece"},
    {"id": "sp_w_blouse", "name": "Blouse (Any)", "category_id": "women", "service_id": "steam_press", "price": 8.0, "original_price": 12.0, "icon": "checkroom", "popular": False, "unit": "piece"},

    # 1.3 Kids' wear
    {"id": "sp_k_designer_dress", "name": "Designer Dress", "category_id": "kids", "service_id": "steam_press", "price": 10.0, "original_price": 15.0, "icon": "child_friendly", "popular": True, "unit": "piece"},
    {"id": "sp_k_tshirt", "name": "T-shirt", "category_id": "kids", "service_id": "steam_press", "price": 8.0, "original_price": 12.0, "icon": "checkroom", "popular": True, "unit": "piece"},
    {"id": "sp_k_kurta_top", "name": "Kurta Top", "category_id": "kids", "service_id": "steam_press", "price": 8.0, "original_price": 12.0, "icon": "accessibility", "popular": False, "unit": "piece"},
    {"id": "sp_k_shirt", "name": "Shirt", "category_id": "kids", "service_id": "steam_press", "price": 8.0, "original_price": 12.0, "icon": "checkroom", "popular": True, "unit": "piece"},
    {"id": "sp_k_trousers", "name": "Trousers", "category_id": "kids", "service_id": "steam_press", "price": 8.0, "original_price": 12.0, "icon": "airline_seat_legroom_extra", "popular": False, "unit": "piece"},
    {"id": "sp_k_skirt", "name": "Skirt", "category_id": "kids", "service_id": "steam_press", "price": 8.0, "original_price": 12.0, "icon": "child_friendly", "popular": False, "unit": "piece"},
    {"id": "sp_k_shorts", "name": "Shorts", "category_id": "kids", "service_id": "steam_press", "price": 8.0, "original_price": 12.0, "icon": "airline_seat_legroom_extra", "popular": False, "unit": "piece"},
    {"id": "sp_k_kurta_bottom", "name": "Kurta Bottom", "category_id": "kids", "service_id": "steam_press", "price": 8.0, "original_price": 12.0, "icon": "accessibility", "popular": False, "unit": "piece"},

    # 1.4 Household items
    {"id": "sp_h_bedsheet_single", "name": "Bedsheet — Single", "category_id": "household", "service_id": "steam_press", "price": 30.0, "original_price": 40.0, "icon": "bed", "popular": True, "unit": "piece"},
    {"id": "sp_h_bedsheet_double", "name": "Bedsheet — Double", "category_id": "household", "service_id": "steam_press", "price": 40.0, "original_price": 55.0, "icon": "hotel", "popular": True, "unit": "piece"},
    {"id": "sp_h_curtain_single", "name": "Curtain — Single", "category_id": "household", "service_id": "steam_press", "price": 35.0, "original_price": 45.0, "icon": "curtains", "popular": False, "unit": "panel"},
    {"id": "sp_h_curtain_double", "name": "Curtain — Double", "category_id": "household", "service_id": "steam_press", "price": 40.0, "original_price": 55.0, "icon": "curtains", "popular": False, "unit": "panel"},
    {"id": "sp_h_pillow_cover", "name": "Pillow Cover", "category_id": "household", "service_id": "steam_press", "price": 7.0, "original_price": 10.0, "icon": "bed", "popular": False, "unit": "piece"},

    # 2. WASH & STEAM
    {"id": "ws_m_shirt", "name": "Men's Shirt (Wash & Steam)", "category_id": "men", "service_id": "wash_steam", "price": 39.0, "original_price": 50.0, "icon": "checkroom", "popular": True, "unit": "piece"},
    {"id": "ws_m_trouser", "name": "Trousers (Wash & Steam)", "category_id": "men", "service_id": "wash_steam", "price": 45.0, "original_price": 55.0, "icon": "airline_seat_legroom_extra", "popular": True, "unit": "piece"},
    {"id": "ws_w_saree", "name": "Cotton Saree (Wash & Steam)", "category_id": "women", "service_id": "wash_steam", "price": 99.0, "original_price": 130.0, "icon": "waves", "popular": True, "unit": "piece"},
    {"id": "ws_w_kurti", "name": "Kurti (Wash & Steam)", "category_id": "women", "service_id": "wash_steam", "price": 45.0, "original_price": 60.0, "icon": "checkroom", "popular": True, "unit": "piece"},
    {"id": "ws_k_uniform", "name": "School Uniform (Wash & Steam)", "category_id": "kids", "service_id": "wash_steam", "price": 42.0, "original_price": 55.0, "icon": "school", "popular": True, "unit": "piece"},
    {"id": "ws_h_bedsheet", "name": "Double Bedsheet + Covers", "category_id": "household", "service_id": "wash_steam", "price": 119.0, "original_price": 150.0, "icon": "hotel", "popular": True, "unit": "set"},
    {"id": "ws_hv_pullover", "name": "Woolen Pullover (Wash & Steam)", "category_id": "heavy", "service_id": "wash_steam", "price": 89.0, "original_price": 110.0, "icon": "ac_unit", "popular": False, "unit": "piece"},

    # 3. DRY CLEAN
    {"id": "dc_m_blazer", "name": "Men's Blazer (Dry Clean)", "category_id": "men", "service_id": "dry_cleaning", "price": 219.0, "original_price": 280.0, "icon": "badge", "popular": True, "unit": "piece"},
    {"id": "dc_m_suit3", "name": "Suit (3pc Complete)", "category_id": "men", "service_id": "dry_cleaning", "price": 329.0, "original_price": 420.0, "icon": "badge", "popular": True, "unit": "piece"},
    {"id": "dc_w_saree", "name": "Silk / Zari Saree (Dry Clean)", "category_id": "women", "service_id": "dry_cleaning", "price": 199.0, "original_price": 250.0, "icon": "waves", "popular": True, "unit": "piece"},
    {"id": "dc_w_lehenga", "name": "Bridal Heavy Lehenga", "category_id": "women", "service_id": "dry_cleaning", "price": 499.0, "original_price": 700.0, "icon": "flare", "popular": True, "unit": "piece"},
    {"id": "dc_h_quilt_s", "name": "Single Quilt / Comforter", "category_id": "household", "service_id": "dry_cleaning", "price": 249.0, "original_price": 320.0, "icon": "hotel", "popular": True, "unit": "piece"},
    {"id": "dc_hv_cashmere", "name": "Pure Cashmere Overcoat", "category_id": "heavy", "service_id": "dry_cleaning", "price": 349.0, "original_price": 480.0, "icon": "ac_unit", "popular": True, "unit": "piece"},

    # 4. WASH & FOLD
    {"id": "wf_m_bundle", "name": "Daily Wear Clothes (Per kg)", "category_id": "men", "service_id": "wash_fold", "price": 49.0, "original_price": 65.0, "icon": "inventory_2", "popular": True, "unit": "kg"},
    {"id": "wf_w_daily", "name": "Women Daily Wear (Per kg)", "category_id": "women", "service_id": "wash_fold", "price": 49.0, "original_price": 65.0, "icon": "inventory_2", "popular": True, "unit": "kg"},
    {"id": "wf_h_linens", "name": "Bedsheets & Towels (Per kg)", "category_id": "household", "service_id": "wash_fold", "price": 59.0, "original_price": 75.0, "icon": "bed", "popular": True, "unit": "kg"},

    # 5. EXPRESS IRON
    {"id": "ex_m_shirt", "name": "Express Shirt Steam Press", "category_id": "men", "service_id": "express_iron", "price": 28.0, "original_price": 38.0, "icon": "bolt", "popular": True, "unit": "piece"},
    {"id": "ex_w_saree", "name": "Express Saree Steam Press", "category_id": "women", "service_id": "express_iron", "price": 95.0, "original_price": 130.0, "icon": "bolt", "popular": True, "unit": "piece"},
    {"id": "ex_m_suit", "name": "Express Blazer / Suit 2pc", "category_id": "men", "service_id": "express_iron", "price": 180.0, "original_price": 240.0, "icon": "bolt", "popular": True, "unit": "piece"},

    # 6. SHOE & BAG SPA
    {"id": "sb_m_leather", "name": "Formal Leather Shoes Spa", "category_id": "men", "service_id": "shoe_care", "price": 299.0, "original_price": 399.0, "icon": "roller_skating", "popular": True, "unit": "pair"},
    {"id": "sb_w_handbag", "name": "Luxury Leather Handbag Spa", "category_id": "women", "service_id": "shoe_care", "price": 499.0, "original_price": 650.0, "icon": "shopping_bag", "popular": True, "unit": "piece"}
]

MOCK_COUPONS = [
    {
        "code": "FIRST50",
        "title": "50% OFF First Order",
        "description": "Flat 50% discount up to ₹100 on your first booking",
        "discount_type": "PERCENTAGE",
        "discount_value": 50.0,
        "min_order_value": 199.0,
        "max_discount": 100.0,
        "is_active": True
    },
    {
        "code": "IRON1FREE",
        "title": "₹50 OFF on ₹299+",
        "description": "Flat ₹50 savings on any booking above ₹299",
        "discount_type": "FLAT",
        "discount_value": 50.0,
        "min_order_value": 299.0,
        "max_discount": 50.0,
        "is_active": True
    },
    {
        "code": "STEAMPRO",
        "title": "20% OFF Bulk Ironing",
        "description": "Special 20% discount on orders above ₹499",
        "discount_type": "PERCENTAGE",
        "discount_value": 20.0,
        "min_order_value": 499.0,
        "max_discount": 150.0,
        "is_active": True
    }
]

MOCK_ADDRESSES = [
    {
        "id": "addr-1",
        "user_id": "demo-user",
        "label": "Home",
        "flat_no": "Flat 402, Tower B",
        "street_address": "Green Heights, Road No. 12, Banjara Hills",
        "landmark": "Near City Center Mall",
        "city": "Hyderabad",
        "pincode": "500034",
        "latitude": 17.4156,
        "longitude": 78.4350,
        "is_default": True
    },
    {
        "id": "addr-2",
        "user_id": "demo-user",
        "label": "Office",
        "flat_no": "Level 5, Cyber Gateway",
        "street_address": "Hitec City, Madhapur",
        "landmark": "Opposite Cyber Towers",
        "city": "Hyderabad",
        "pincode": "500081",
        "latitude": 17.4474,
        "longitude": 78.3762,
        "is_default": False
    },
    {
        "id": "addr-3",
        "user_id": "demo-user",
        "label": "Parents' Home",
        "flat_no": "Villa 18, Palm Meadows",
        "street_address": "Road No. 36, Jubilee Hills",
        "landmark": "Near Jubilee Hills Metro Station",
        "city": "Hyderabad",
        "pincode": "500033",
        "latitude": 17.4312,
        "longitude": 78.4068,
        "is_default": False
    }
]

# Initial demo orders
MOCK_ORDERS = [
    {
        "id": "ord-1001",
        "order_number": "IRN-8392",
        "user_id": "demo-user",
        "service_id": "steam_press",
        "service_name": "Steam Iron",
        "status": "STEAM_IRONING", # PLACED -> PICKUP_SCHEDULED -> PICKED_UP -> STEAM_IRONING -> QUALITY_CHECK -> OUT_FOR_DELIVERY -> DELIVERED
        "pickup_date": "Today",
        "pickup_slot": "10:00 AM - 12:00 PM",
        "delivery_date": "Tomorrow",
        "delivery_slot": "04:00 PM - 06:00 PM",
        "delivery_speed": "REGULAR",
        "address_snapshot": MOCK_ADDRESSES[0],
        "special_instructions": "Extra sharp crease on formal trousers, pack shirts on hangers.",
        "subtotal": 184.0,
        "discount": 50.0,
        "delivery_fee": 0.0,
        "total_amount": 134.0,
        "coupon_code": "FIRST50",
        "payment_method": "Pay on Delivery (UPI/Cash)",
        "payment_status": "PENDING",
        "delivery_otp": "7193",
        "driver_name": "Ramesh Kumar",
        "driver_phone": "+91 98765 43210",
        "created_at": "2026-10-07T11:30:00Z",
        "items": [
            {"item_id": "sp_m_shirt", "item_name": "Men's Shirt", "quantity": 4, "unit_price": 15.0, "total_price": 60.0},
            {"item_id": "sp_m_trouser", "item_name": "Trousers / Chinos", "quantity": 3, "unit_price": 18.0, "total_price": 54.0},
            {"item_id": "sp_w_saree", "item_name": "Saree (Steam Press)", "quantity": 1, "unit_price": 60.0, "total_price": 60.0}
        ]
    },
    {
        "id": "ord-1002",
        "order_number": "IRN-7421",
        "user_id": "demo-user",
        "service_id": "wash_steam",
        "service_name": "Wash & Steam Iron",
        "status": "DELIVERED",
        "pickup_date": "3 Oct 2026",
        "pickup_slot": "02:00 PM - 04:00 PM",
        "delivery_date": "5 Oct 2026",
        "delivery_slot": "05:00 PM - 07:00 PM",
        "delivery_speed": "REGULAR",
        "address_snapshot": MOCK_ADDRESSES[0],
        "special_instructions": "Use hypoallergenic detergent.",
        "subtotal": 349.0,
        "discount": 0.0,
        "delivery_fee": 0.0,
        "total_amount": 349.0,
        "coupon_code": None,
        "payment_method": "Paid Online (UPI)",
        "payment_status": "COMPLETED",
        "delivery_otp": "8204",
        "driver_name": "Suresh Rao",
        "driver_phone": "+91 98111 22334",
        "created_at": "2026-10-03T14:00:00Z",
        "items": [
            {"item_id": "ws_m_shirt", "item_name": "Men's Shirt (Wash & Steam)", "quantity": 3, "unit_price": 39.0, "total_price": 117.0},
            {"item_id": "ws_w_saree", "item_name": "Cotton Saree (Wash & Steam)", "quantity": 1, "unit_price": 99.0, "total_price": 99.0},
            {"item_id": "ws_h_bedsheet", "item_name": "Double Bedsheet + Covers", "quantity": 1, "unit_price": 119.0, "total_price": 119.0}
        ]
    },
    {
        "id": "ord-1003",
        "order_number": "IRN-6510",
        "user_id": "demo-user",
        "service_id": "dry_cleaning",
        "service_name": "Premium Dry Clean",
        "status": "DELIVERED",
        "pickup_date": "28 Sep 2026",
        "pickup_slot": "10:00 AM - 12:00 PM",
        "delivery_date": "1 Oct 2026",
        "delivery_slot": "04:00 PM - 06:00 PM",
        "delivery_speed": "REGULAR",
        "address_snapshot": MOCK_ADDRESSES[1],
        "special_instructions": "Handle silk saree with utmost care.",
        "subtotal": 418.0,
        "discount": 50.0,
        "delivery_fee": 0.0,
        "total_amount": 368.0,
        "coupon_code": "IRON1FREE",
        "payment_method": "Paid Online (GPay)",
        "payment_status": "COMPLETED",
        "delivery_otp": "5198",
        "driver_name": "Vikram Singh",
        "driver_phone": "+91 99887 66554",
        "created_at": "2026-09-28T10:00:00Z",
        "items": [
            {"item_id": "dc_m_blazer", "item_name": "Men's Blazer (Dry Clean)", "quantity": 1, "unit_price": 219.0, "total_price": 219.0},
            {"item_id": "dc_w_saree", "item_name": "Silk / Zari Saree (Dry Clean)", "quantity": 1, "unit_price": 199.0, "total_price": 199.0}
        ]
    }
]

# Real-time overrides applied by Admin Portal across the entire app ecosystem
CATALOG_OVERRIDES: Dict[str, Dict[str, Any]] = {}
SERVICE_OVERRIDES: Dict[str, Dict[str, Any]] = {}


def _build_seed_tables() -> Dict[str, List[Dict[str, Any]]]:
    orders_rows: List[Dict[str, Any]] = []
    order_items_rows: List[Dict[str, Any]] = []
    timeline_rows: List[Dict[str, Any]] = []

    seed_orders = copy.deepcopy(MOCK_ORDERS)
    seed_orders.append({
        "id": "ord-1004",
        "order_number": "IRN-9104",
        "user_id": "demo-user",
        "service_id": "steam_press",
        "service_name": "Steam Iron",
        "status": "PICKUP_SCHEDULED",
        "pickup_date": "Today",
        "pickup_slot": "04:00 PM - 06:00 PM",
        "delivery_date": "Tomorrow",
        "delivery_slot": "10:00 AM - 12:00 PM",
        "delivery_speed": "EXPRESS",
        "address_snapshot": MOCK_ADDRESSES[0],
        "special_instructions": "Ring doorbell on arrival.",
        "subtotal": 120.0,
        "discount": 0.0,
        "delivery_fee": 0.0,
        "total_amount": 120.0,
        "coupon_code": None,
        "payment_method": "COD",
        "payment_status": "PENDING",
        "delivery_otp": "5914",
        "driver_name": "Ramesh Kumar",
        "driver_phone": "+91 98765 43210",
        "driver_vehicle": "Honda Activa (TS 09 EA 4122)",
        "created_at": "2026-10-08T09:00:00Z",
        "items": [
            {"item_id": "sp_m_shirt", "item_name": "Shirt", "quantity": 6, "unit_price": 12.0, "total_price": 72.0},
            {"item_id": "sp_m_pants", "item_name": "Pants", "quantity": 4, "unit_price": 12.0, "total_price": 48.0},
        ],
    })

    for o in seed_orders:
        items = o.pop("items", [])
        if o.get("status") in ("PICKED_UP", "STEAM_IRONING", "QUALITY_CHECK", "OUT_FOR_DELIVERY", "DELIVERED"):
            suffix = o["order_number"].split("-")[-1]
            bag_tag = f"BAG-{suffix}"
            qr_code = f"IRON1|BAG:{bag_tag}|ORD:{o['order_number']}"
            o["bag_tag"] = bag_tag
            o["qr_code"] = qr_code
            o["picked_up_count"] = sum(i.get("quantity", 1) for i in items)
            o["picked_up_at"] = o.get("created_at")
            timeline_rows.append({
                "id": str(uuid.uuid4()),
                "order_id": o["id"],
                "status": "PICKED_UP",
                "title": f"Pickup Ticket Generated ({bag_tag})",
                "description": f"QR Identity {qr_code} • {o['picked_up_count']} garments collected",
                "changed_by": o.get("driver_name") or "RIDER",
                "created_at": o.get("created_at"),
            })
        orders_rows.append(o)
        for it in items:
            order_items_rows.append({
                "id": str(uuid.uuid4()),
                "order_id": o["id"],
                **it,
            })

    return {
        "services": copy.deepcopy(MOCK_SERVICES),
        "categories": copy.deepcopy(MOCK_CATEGORIES),
        "items": copy.deepcopy(MOCK_ITEMS),
        "coupons": copy.deepcopy(MOCK_COUPONS),
        "addresses": copy.deepcopy(MOCK_ADDRESSES),
        "orders": orders_rows,
        "order_items": order_items_rows,
        "order_timeline": timeline_rows,
        "profiles": [],
        "coupon_usages": [],
        "device_tokens": [],
        "franchises": [
            {
                "id": "frn-hyd-01",
                "franchise_code": "FRN-HYD-01",
                "name": "IRON 1 Jubilee Hills Flagship Hub",
                "owner_name": "Suresh Naidu",
                "owner_phone": "+91 93513 25466",
                "owner_email": "hyd.jubilee@iron1.in",
                "city": "Hyderabad",
                "zone": "Jubilee & Banjara Hills",
                "pincode": "500033",
                "address": "Plot 18, Road No. 36, Jubilee Hills, Hyderabad",
                "tier": "COCO_HUB",
                "status": "ACTIVE",
                "royalty_percent": 10.0,
                "setup_fee": 350000.0,
                "monthly_capacity_pieces": 25000,
                "linked_hub_id": "HUB-HYD-CENTRAL",
                "notes": "Primary Company-Owned Workshop & Steam Pressing Facility",
                "created_at": "2026-10-01T09:00:00Z",
            },
            {
                "id": "frn-kot-01",
                "franchise_code": "FRN-KOT-01",
                "name": "IRON 1 Kota Anantpura Partner Hub",
                "owner_name": "Sunil Sharma",
                "owner_phone": "+91 83106 38457",
                "owner_email": "kota.hub@iron1.in",
                "city": "Kota",
                "zone": "Anantpura & Talwandi",
                "pincode": "324005",
                "address": "C-212, Om Enclave, Near Toyota Showroom, Anantpura, Kota",
                "tier": "FLAGSHIP_HUB",
                "status": "ACTIVE",
                "royalty_percent": 12.0,
                "setup_fee": 250000.0,
                "monthly_capacity_pieces": 15000,
                "linked_hub_id": "HUB-KOT-01",
                "notes": "Regional Franchise Partner Outlet",
                "created_at": "2026-10-10T09:00:00Z",
            },
        ],
        "drivers": [
            {
                "id": "drv-9876543210",
                "name": "Rajesh Kumar",
                "phone": "+91 9876543210",
                "vehicle": "Honda Activa (TS 09 EA 4122)",
                "zone": "Hyd Metro Operations",
                "franchise_id": "frn-hyd-01",
                "status": "ONLINE",
                "rating": 4.9,
                "is_active": True,
                "created_at": "2026-10-01T09:00:00Z",
            },
            {
                "id": "drv-9351325466",
                "name": "Mukesh Sharma",
                "phone": "+91 9351325466",
                "vehicle": "Hero Splendor (RJ 20 CS 1108)",
                "zone": "Kota South & Anantpura",
                "franchise_id": "frn-kot-01",
                "status": "ONLINE",
                "rating": 4.9,
                "is_active": True,
                "created_at": "2026-10-10T09:00:00Z",
            },
        ],
    }


_fallback_store = FallbackStore(_build_seed_tables())
supabase_client = ResilientSupabaseProxy(
    real_client=raw_supabase_client,
    supabase_url=settings.SUPABASE_URL,
    fallback_store=_fallback_store,
)


def get_database_status() -> Dict[str, Any]:
    if isinstance(supabase_client, ResilientSupabaseProxy):
        return supabase_client.status()
    return {"mode": "custom", "supabase_reachable": supabase_client is not None}


