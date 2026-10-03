import os
import uuid
from typing import Optional, List, Dict, Any
from app.config import settings

# Attempt Supabase client import
supabase_client = None
try:
    if settings.SUPABASE_URL and "your-project-id" not in settings.SUPABASE_URL:
        from supabase import create_client, Client
        supabase_client: Optional[Client] = create_client(
            settings.SUPABASE_URL,
            settings.SUPABASE_SERVICE_ROLE_KEY or settings.SUPABASE_ANON_KEY
        )
        print("Connected to Supabase successfully!")
    else:
        print("Using local mock store (configure SUPABASE_URL in .env to connect to live Supabase)")
except Exception as e:
    print(f"Supabase connection notice: {e}. Falling back to in-memory store.")

# Local In-Memory Storage for standalone development and immediate testing
MOCK_SERVICES = [
    {
        "id": "steam_press",
        "name": "Steam Press",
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
    # Men Steam Press
    {"id": "m_shirt_press", "name": "Men's Shirt", "category_id": "men", "service_id": "steam_press", "price": 15.0, "original_price": 20.0, "icon": "checkroom", "popular": True, "unit": "piece"},
    {"id": "m_trouser_press", "name": "Trousers / Chinos", "category_id": "men", "service_id": "steam_press", "price": 18.0, "original_price": 25.0, "icon": "airline_seat_legroom_extra", "popular": True, "unit": "piece"},
    {"id": "m_tshirt_press", "name": "T-Shirt / Polo", "category_id": "men", "service_id": "steam_press", "price": 12.0, "original_price": 18.0, "icon": "checkroom", "popular": False, "unit": "piece"},
    {"id": "m_kurta_press", "name": "Kurta / Pyjama", "category_id": "men", "service_id": "steam_press", "price": 25.0, "original_price": 35.0, "icon": "accessibility", "popular": True, "unit": "piece"},
    {"id": "m_suit_press", "name": "Blazer / Suit (2pc)", "category_id": "men", "service_id": "steam_press", "price": 120.0, "original_price": 160.0, "icon": "badge", "popular": True, "unit": "piece"},

    # Women Steam Press
    {"id": "w_saree_press", "name": "Saree (Steam Press)", "category_id": "women", "service_id": "steam_press", "price": 60.0, "original_price": 80.0, "icon": "waves", "popular": True, "unit": "piece"},
    {"id": "w_kurti_press", "name": "Kurti / Tunic", "category_id": "women", "service_id": "steam_press", "price": 18.0, "original_price": 25.0, "icon": "checkroom", "popular": True, "unit": "piece"},
    {"id": "w_salwar_press", "name": "Salwar Suit (3pc)", "category_id": "women", "service_id": "steam_press", "price": 50.0, "original_price": 70.0, "icon": "accessibility", "popular": True, "unit": "piece"},
    {"id": "w_dress_press", "name": "Western Dress", "category_id": "women", "service_id": "steam_press", "price": 45.0, "original_price": 60.0, "icon": "checkroom", "popular": False, "unit": "piece"},
    {"id": "w_lehenga_press", "name": "Heavy Lehenga", "category_id": "women", "service_id": "steam_press", "price": 150.0, "original_price": 200.0, "icon": "flare", "popular": False, "unit": "piece"},

    # Kids
    {"id": "k_uniform_press", "name": "School Uniform", "category_id": "kids", "service_id": "steam_press", "price": 22.0, "original_price": 30.0, "icon": "school", "popular": True, "unit": "pair"},
    {"id": "k_dress_press", "name": "Kids Party Wear", "category_id": "kids", "service_id": "steam_press", "price": 25.0, "original_price": 35.0, "icon": "child_friendly", "popular": False, "unit": "piece"},

    # Household
    {"id": "h_bedsheet_single", "name": "Single Bedsheet", "category_id": "household", "service_id": "steam_press", "price": 30.0, "original_price": 40.0, "icon": "bed", "popular": False, "unit": "piece"},
    {"id": "h_bedsheet_double", "name": "Double Bedsheet + Covers", "category_id": "household", "service_id": "steam_press", "price": 55.0, "original_price": 75.0, "icon": "hotel", "popular": True, "unit": "set"},
    {"id": "h_curtain_press", "name": "Window / Door Curtain", "category_id": "household", "service_id": "steam_press", "price": 65.0, "original_price": 85.0, "icon": "curtains", "popular": False, "unit": "panel"},

    # Wash & Steam
    {"id": "ws_shirt", "name": "Shirt (Wash & Steam)", "category_id": "men", "service_id": "wash_steam", "price": 39.0, "original_price": 50.0, "icon": "local_laundry_service", "popular": True, "unit": "piece"},
    {"id": "ws_trouser", "name": "Trouser (Wash & Steam)", "category_id": "men", "service_id": "wash_steam", "price": 45.0, "original_price": 55.0, "icon": "local_laundry_service", "popular": True, "unit": "piece"},
    
    # Dry Clean
    {"id": "dc_blazer", "name": "Men's Blazer (Dry Clean)", "category_id": "men", "service_id": "dry_cleaning", "price": 219.0, "original_price": 280.0, "icon": "dry_cleaning", "popular": True, "unit": "piece"},
    {"id": "dc_saree_silk", "name": "Silk Saree (Dry Clean)", "category_id": "women", "service_id": "dry_cleaning", "price": 199.0, "original_price": 250.0, "icon": "dry_cleaning", "popular": True, "unit": "piece"}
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
    }
]

# Initial demo order
MOCK_ORDERS = [
    {
        "id": "ord-1001",
        "order_number": "IRN-8392",
        "user_id": "demo-user",
        "service_id": "steam_press",
        "service_name": "Steam Press",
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
        "created_at": "2026-10-03T11:30:00Z",
        "items": [
            {"item_id": "m_shirt_press", "item_name": "Men's Shirt", "quantity": 4, "unit_price": 15.0, "total_price": 60.0},
            {"item_id": "m_trouser_press", "item_name": "Trousers / Chinos", "quantity": 3, "unit_price": 18.0, "total_price": 54.0},
            {"item_id": "w_saree_press", "item_name": "Saree (Steam Press)", "quantity": 1, "unit_price": 60.0, "total_price": 60.0},
            {"item_id": "m_kurta_press", "item_name": "Kurta / Pyjama", "quantity": 1, "unit_price": 25.0, "total_price": 25.0}
        ]
    }
]
