from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime, date

class ServiceSchema(BaseModel):
    id: str
    name: str
    tagline: str
    description: str
    icon: str
    color_hex: str
    estimated_hours: int = 24
    min_order_amount: float = 149.0
    is_active: bool = True
    display_order: int = 0

class CategorySchema(BaseModel):
    id: str
    name: str
    icon: str
    display_order: int = 0

class ItemSchema(BaseModel):
    id: str
    name: str
    category_id: str
    service_id: str
    price: float
    original_price: Optional[float] = None
    icon: str
    popular: bool = False
    unit: str = "piece"

class AddressBase(BaseModel):
    label: str = "Home"  # Home, Office, Other
    flat_no: str
    street_address: str
    landmark: Optional[str] = None
    city: str = "Hyderabad"
    pincode: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    is_default: bool = False

class AddressCreate(AddressBase):
    pass

class AddressSchema(AddressBase):
    id: str
    user_id: Optional[str] = None
    created_at: Optional[datetime] = None

class OrderItemCreate(BaseModel):
    item_id: Optional[str] = None
    item_name: str
    quantity: int
    unit_price: float
    total_price: float

class OrderCreate(BaseModel):
    service_id: str
    service_name: Optional[str] = None
    items: List[OrderItemCreate] = []
    pickup_date: str # YYYY-MM-DD or string
    pickup_slot: str # e.g. "08:00 AM - 10:00 AM"
    delivery_speed: str = "REGULAR" # REGULAR, EXPRESS
    address_id: Optional[str] = None
    address_snapshot: Optional[Dict[str, Any]] = None
    special_instructions: Optional[str] = None
    subtotal: float = 0.0
    discount: float = 0.0
    delivery_fee: float = 0.0
    total_amount: float = 0.0
    coupon_code: Optional[str] = None
    payment_method: str = "COD" # COD, UPI, ONLINE

class OrderSchema(BaseModel):
    id: str
    order_number: str = ""
    user_id: Optional[str] = None
    service_id: Optional[str] = "steam_press"
    service_name: Optional[str] = None
    status: str # PLACED, PICKUP_SCHEDULED, PICKED_UP, STEAM_IRONING, QUALITY_CHECK, OUT_FOR_DELIVERY, DELIVERED
    pickup_date: Optional[str] = "Today"
    pickup_slot: Optional[str] = "ASAP"
    delivery_date: Optional[str] = None
    delivery_slot: Optional[str] = None
    delivery_speed: str = "REGULAR"
    address_snapshot: Optional[Dict[str, Any]] = None
    special_instructions: Optional[str] = None
    subtotal: float = 0.0
    discount: float = 0.0
    delivery_fee: float = 0.0
    total_amount: float = 0.0
    coupon_code: Optional[str] = None
    payment_method: str = "COD"
    payment_status: str = "PENDING"
    delivery_otp: Optional[str] = None
    driver_name: Optional[str] = None
    driver_phone: Optional[str] = None
    driver_vehicle: Optional[str] = None
    bag_tag: Optional[str] = None
    qr_code: Optional[str] = None
    picked_up_count: Optional[int] = None
    picked_up_at: Optional[datetime] = None
    pickup_notes: Optional[str] = None
    created_at: Optional[datetime] = None
    items: List[OrderItemCreate] = []

class CouponSchema(BaseModel):
    code: str
    title: str
    description: str
    discount_type: str # PERCENTAGE, FLAT
    discount_value: float
    min_order_value: float = 0.0
    max_discount: Optional[float] = None
    is_active: bool = True

class UserProfile(BaseModel):
    id: str
    full_name: Optional[str] = ""
    phone_number: Optional[str] = ""
    email: Optional[str] = None
    wallet_balance: float = 0.0
    created_at: Optional[datetime] = None

class TrackingStep(BaseModel):
    title: str
    subtitle: str
    completed: bool
    current: bool
    timestamp: Optional[str] = None
    icon: str
