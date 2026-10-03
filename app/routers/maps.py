"""
Delivery Location & Google Maps API Router
"""
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from app.services.maps_service import maps_service, IRON1_MAIN_HUB

router = APIRouter(prefix="/maps", tags=["Maps & Location Services"])

class DistanceRequest(BaseModel):
    origin_lat: float
    origin_lng: float
    dest_lat: float
    dest_lng: float

class HubDistanceRequest(BaseModel):
    dest_lat: float
    dest_lng: float

@router.get("/config")
def get_maps_config():
    """
    Returns Maps configuration status and active facility coordinates.
    """
    return {
        "google_maps_active": maps_service.is_configured,
        "service_area": "Greater Hyderabad (Telangana)",
        "facility_hub": IRON1_MAIN_HUB,
        "currency": "INR",
        "notice": "Configure GOOGLE_MAPS_API_KEY in backend .env to enable live Google Places & Geocoding." if not maps_service.is_configured else "Google Maps Live is connected."
    }

@router.get("/geocode")
async def geocode_address(address: str = Query(..., description="Street address or locality in Hyderabad")):
    """
    Converts an address string into latitude and longitude coordinates.
    """
    if not address.strip():
        raise HTTPException(status_code=400, detail="Address cannot be empty")
    return await maps_service.geocode(address)

@router.get("/reverse-geocode")
async def reverse_geocode_coordinates(
    lat: float = Query(..., description="Latitude coordinate"),
    lng: float = Query(..., description="Longitude coordinate")
):
    """
    Converts GPS latitude/longitude coordinates into a readable delivery address.
    """
    return await maps_service.reverse_geocode(lat, lng)

@router.get("/autocomplete")
async def address_autocomplete(
    query: str = Query(..., description="Address search query prefix"),
    city: str = Query("Hyderabad", description="City filter")
):
    """
    Provides real-time address suggestions as the customer types their address.
    """
    return await maps_service.autocomplete(query, city=city)

@router.post("/distance-eta")
async def calculate_distance(payload: DistanceRequest):
    """
    Calculates road distance and travel ETA between two points.
    """
    return await maps_service.calculate_distance_and_eta(
        payload.origin_lat,
        payload.origin_lng,
        payload.dest_lat,
        payload.dest_lng
    )

@router.post("/hub-distance")
async def calculate_hub_distance(payload: HubDistanceRequest):
    """
    Calculates road distance and ETA from the central IRON 1 facility to the user's doorstep.
    """
    return await maps_service.calculate_distance_and_eta(
        IRON1_MAIN_HUB["lat"],
        IRON1_MAIN_HUB["lng"],
        payload.dest_lat,
        payload.dest_lng
    )
