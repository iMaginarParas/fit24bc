"""
Google Maps Integration Service
Handles geocoding, reverse geocoding, address autocomplete, and distance matrix / ETA calculation.
Includes realistic Hyderabad fabric care delivery routing fallback when API key is pending.
"""
import math
import logging
from typing import Dict, Any, List, Optional
import httpx
from app.config import settings

logger = logging.getLogger("maps_service")

# Curated Hyderabad hub and popular localities for instant offline/dev matching
HYDERABAD_LOCALITIES = [
    {
        "name": "Banjara Hills",
        "description": "Road No. 12, Banjara Hills, Hyderabad, Telangana",
        "lat": 17.4156,
        "lng": 78.4352,
        "pincode": "500034"
    },
    {
        "name": "Jubilee Hills",
        "description": "Road No. 36, Jubilee Hills, Hyderabad, Telangana",
        "lat": 17.4319,
        "lng": 78.4073,
        "pincode": "500033"
    },
    {
        "name": "Hitec City / Madhapur",
        "description": "Cyber Towers, Hitec City, Madhapur, Hyderabad, Telangana",
        "lat": 17.4504,
        "lng": 78.3808,
        "pincode": "500081"
    },
    {
        "name": "Gachibowli",
        "description": "Financial District, Gachibowli, Hyderabad, Telangana",
        "lat": 17.4401,
        "lng": 78.3489,
        "pincode": "500032"
    },
    {
        "name": "Kondapur",
        "description": "Near Botanical Garden, Kondapur, Hyderabad, Telangana",
        "lat": 17.4699,
        "lng": 78.3578,
        "pincode": "500084"
    },
    {
        "name": "Begumpet",
        "description": "Prakash Nagar, Begumpet, Hyderabad, Telangana",
        "lat": 17.4448,
        "lng": 78.4664,
        "pincode": "500016"
    },
    {
        "name": "Secunderabad",
        "description": "MG Road, Secunderabad, Telangana",
        "lat": 17.4399,
        "lng": 78.4983,
        "pincode": "500003"
    },
    {
        "name": "Kukatpally",
        "description": "KPHB Colony, Kukatpally, Hyderabad, Telangana",
        "lat": 17.4938,
        "lng": 78.3999,
        "pincode": "500072"
    }
]

# Central Ironing & Laundry Processing Plant (IRON 1 Main Facility)
IRON1_MAIN_HUB = {
    "name": "IRON 1 Central Processing Facility",
    "lat": 17.4345,
    "lng": 78.4110,
    "address": "Plot 18, Industrial Area, Jubilee Hills Extension, Hyderabad, 500033"
}

class GoogleMapsService:
    def __init__(self):
        self.api_key = (settings.GOOGLE_MAPS_API_KEY or "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and not self.api_key.startswith("your-") and len(self.api_key) > 10)

    async def geocode(self, address: str) -> Dict[str, Any]:
        """
        Geocodes a street address or location string into latitude, longitude, and formatted address.
        """
        if self.is_configured:
            url = "https://maps.googleapis.com/maps/api/geocode/json"
            params = {"address": address, "key": self.api_key, "region": "in"}
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(url, params=params)
                    data = resp.json()
                    if data.get("status") == "OK" and data.get("results"):
                        res = data["results"][0]
                        loc = res["geometry"]["location"]
                        return {
                            "success": True,
                            "formatted_address": res.get("formatted_address"),
                            "latitude": loc["lat"],
                            "longitude": loc["lng"],
                            "place_id": res.get("place_id"),
                            "provider": "Google Maps Live"
                        }
            except Exception as e:
                logger.error(f"Google Maps Geocode error: {e}")

        # Intelligent Hyderabad Fallback
        addr_lower = address.lower()
        matched = HYDERABAD_LOCALITIES[0]
        for loc in HYDERABAD_LOCALITIES:
            if loc["name"].lower() in addr_lower or loc["pincode"] in addr_lower:
                matched = loc
                break

        return {
            "success": True,
            "formatted_address": f"{address}, {matched['name']}, Hyderabad, Telangana, {matched['pincode']}",
            "latitude": matched["lat"],
            "longitude": matched["lng"],
            "place_id": f"mock_place_{matched['name'].lower().replace(' ', '_')}",
            "provider": "Hyderabad Geospatial Fallback (Configure GOOGLE_MAPS_API_KEY in .env for live API)"
        }

    async def reverse_geocode(self, lat: float, lng: float) -> Dict[str, Any]:
        """
        Converts latitude and longitude coordinates into a human-readable street address.
        """
        if self.is_configured:
            url = "https://maps.googleapis.com/maps/api/geocode/json"
            params = {"latlng": f"{lat},{lng}", "key": self.api_key}
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(url, params=params)
                    data = resp.json()
                    if data.get("status") == "OK" and data.get("results"):
                        res = data["results"][0]
                        return {
                            "success": True,
                            "formatted_address": res.get("formatted_address"),
                            "latitude": lat,
                            "longitude": lng,
                            "provider": "Google Maps Live"
                        }
            except Exception as e:
                logger.error(f"Google Maps Reverse Geocode error: {e}")

        # Find closest Hyderabad locality
        closest = min(
            HYDERABAD_LOCALITIES,
            key=lambda l: (l["lat"] - lat) ** 2 + (l["lng"] - lng) ** 2
        )

        return {
            "success": True,
            "formatted_address": f"Near {closest['name']}, Hyderabad, Telangana {closest['pincode']}",
            "city": "Hyderabad",
            "pincode": closest["pincode"],
            "latitude": lat,
            "longitude": lng,
            "provider": "Hyderabad Geospatial Fallback"
        }

    async def autocomplete(self, query: str, city: str = "Hyderabad") -> List[Dict[str, Any]]:
        """
        Returns address autocompletion suggestions as the user types.
        """
        if self.is_configured:
            url = "https://maps.googleapis.com/maps/api/place/autocomplete/json"
            params = {
                "input": query,
                "components": "country:in",
                "key": self.api_key
            }
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(url, params=params)
                    data = resp.json()
                    if data.get("status") == "OK":
                        return [
                            {
                                "description": p["description"],
                                "place_id": p["place_id"],
                                "main_text": p["structured_formatting"]["main_text"],
                                "secondary_text": p["structured_formatting"].get("secondary_text", "")
                            }
                            for p in data.get("predictions", [])
                        ]
            except Exception as e:
                logger.error(f"Google Maps Places Autocomplete error: {e}")

        # Fallback suggestions based on query
        q = query.lower().strip()
        results = []
        for loc in HYDERABAD_LOCALITIES:
            if not q or q in loc["name"].lower() or q in loc["description"].lower() or q in loc["pincode"]:
                results.append({
                    "description": loc["description"],
                    "place_id": f"mock_{loc['name'].lower().replace(' ', '_')}",
                    "main_text": loc["name"],
                    "secondary_text": f"Hyderabad, Telangana - {loc['pincode']}"
                })
        if not results:
            results.append({
                "description": f"{query}, Hyderabad, Telangana",
                "place_id": "mock_custom_query",
                "main_text": query,
                "secondary_text": "Hyderabad, Telangana"
            })
        return results

    async def calculate_distance_and_eta(
        self,
        origin_lat: float,
        origin_lng: float,
        dest_lat: float,
        dest_lng: float
    ) -> Dict[str, Any]:
        """
        Calculates road distance and travel ETA between two coordinates.
        Useful for pickup/delivery driver tracking.
        """
        if self.is_configured:
            url = "https://maps.googleapis.com/maps/api/distancematrix/json"
            params = {
                "origins": f"{origin_lat},{origin_lng}",
                "destinations": f"{dest_lat},{dest_lng}",
                "key": self.api_key
            }
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.get(url, params=params)
                    data = resp.json()
                    if data.get("status") == "OK":
                        element = data["rows"][0]["elements"][0]
                        if element.get("status") == "OK":
                            return {
                                "success": True,
                                "distance_km": round(element["distance"]["value"] / 1000.0, 1),
                                "distance_text": element["distance"]["text"],
                                "duration_mins": round(element["duration"]["value"] / 60.0),
                                "duration_text": element["duration"]["text"],
                                "provider": "Google Maps Distance Matrix Live"
                            }
            except Exception as e:
                logger.error(f"Distance Matrix error: {e}")

        # Fallback Haversine Calculation with urban traffic factor
        # Haversine formula
        r = 6371.0  # Earth radius in kilometers
        d_lat = math.radians(dest_lat - origin_lat)
        d_lng = math.radians(dest_lng - origin_lng)
        a = (
            math.sin(d_lat / 2) ** 2
            + math.cos(math.radians(origin_lat))
            * math.cos(math.radians(dest_lat))
            * math.sin(d_lng / 2) ** 2
        )
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        aerial_distance = r * c

        # Road detour factor (~1.3 in Indian urban cities)
        road_distance = round(aerial_distance * 1.3, 1)
        # Average two-wheeler / delivery vehicle speed in traffic (~22 km/h)
        duration_mins = max(10, round((road_distance / 22.0) * 60))

        return {
            "success": True,
            "distance_km": road_distance,
            "distance_text": f"{road_distance} km",
            "duration_mins": duration_mins,
            "duration_text": f"{duration_mins} mins",
            "provider": "Geospatial Road Estimation Fallback"
        }

# Singleton instance
maps_service = GoogleMapsService()
