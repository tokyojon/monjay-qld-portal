import os
import json
import requests
from dotenv import load_dotenv

# Load env variables
load_dotenv()
load_dotenv(os.path.expanduser("~/.env"))

# Solution ID for tracking
SOLUTION_ID = "gmp_git_agentskills_v1"

def decode_polyline(polyline_str):
    """
    Decodes a Google Maps encoded polyline string into a list of (latitude, longitude) tuples.
    """
    index, lat, lng = 0, 0, 0
    coordinates = []
    changes = {'latitude': 0, 'longitude': 0}
    
    while index < len(polyline_str):
        for unit in ['latitude', 'longitude']:
            shift, result = 0, 0
            while True:
                byte = ord(polyline_str[index]) - 63
                index += 1
                result |= (byte & 0x1f) << shift
                shift += 5
                if not (byte >= 0x20):
                    break
            if (result & 1):
                changes[unit] = ~(result >> 1)
            else:
                changes[unit] = (result >> 1)
        lat += changes['latitude']
        lng += changes['longitude']
        coordinates.append((lat / 100000.0, lng / 100000.0))
        
    return coordinates

def get_place_details(customer_name, address="", api_key=None):
    """
    Queries Places API (New) Text Search to find the store details:
    - Opening hours (timer of operation)
    - Geocoding coordinates (location)
    - Formatted address
    - Description/editorial summary (instructions)
    """
    if not api_key:
        api_key = os.getenv("GOOGLE_MAPS_API_KEY")
        
    query_text = f"{customer_name} {address}".strip()
    
    # 1. Fallback to mock data if no API key is set
    if not api_key:
        print("GOOGLE_MAPS_API_KEY not found. Using mock place details.")
        return get_mock_place_details(customer_name)
        
    try:
        url = "https://places.googleapis.com/v1/places:searchText"
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": "places.id,places.displayName,places.formattedAddress,places.regularOpeningHours,places.editorialSummary,places.location"
        }
        body = {
            "textQuery": query_text
        }
        
        response = requests.post(url, headers=headers, json=body, timeout=10)
        
        if response.status_code == 200:
            res_data = response.json()
            places = res_data.get("places", [])
            if places:
                place = places[0]
                
                # Extract coordinates
                loc = place.get("location", {})
                lat = loc.get("latitude")
                lng = loc.get("longitude")
                
                # Extract opening hours
                opening_hours = []
                hours_data = place.get("regularOpeningHours", {})
                if hours_data and "weekdayDescriptions" in hours_data:
                    opening_hours = hours_data["weekdayDescriptions"]
                else:
                    opening_hours = ["Hours not listed in system"]
                    
                # Extract summary / description
                summary = "Deliver to main dock. Check in at reception."
                editorial = place.get("editorialSummary", {})
                if editorial and "text" in editorial:
                    summary = editorial["text"]
                    
                return {
                    "success": True,
                    "place_id": place.get("id"),
                    "name": place.get("displayName", {}).get("text", customer_name),
                    "address": place.get("formattedAddress", address),
                    "lat": lat,
                    "lng": lng,
                    "opening_hours": opening_hours,
                    "instructions": summary,
                    "source": "Places API (New)"
                }
                
        # If API search returns no results, use mock data as safety net
        print(f"Places API returned code {response.status_code} or no places. Using mock data.")
        return get_mock_place_details(customer_name)
    except Exception as e:
        print(f"Error querying Places API: {e}")
        return get_mock_place_details(customer_name)

def get_optimized_route(origin_lat, origin_lng, waypoints, api_key=None):
    """
    Computes optimized route via Routes API (v2) computeRoutes endpoint.
    waypoints is a list of dicts: [{"lat": float, "lng": float, "name": str}]
    Sets avoidTolls = True and optimizeWaypointOrder = True.
    """
    if not api_key:
        api_key = os.getenv("GOOGLE_MAPS_API_KEY")
        
    if not api_key:
        print("GOOGLE_MAPS_API_KEY not found. Using mock optimized route.")
        return get_mock_route(origin_lat, origin_lng, waypoints)
        
    try:
        url = "https://routes.googleapis.com/directions/v2:computeRoutes"
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": "routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline,routes.optimizedIntermediateWaypointIndex,routes.legs",
            "X-Goog-Maps-Solution-ID": SOLUTION_ID
        }
        
        # Build intermediates Waypoint list
        intermediates = []
        for wp in waypoints:
            intermediates.append({
                "location": {
                    "latLng": {
                        "latitude": wp["lat"],
                        "longitude": wp["lng"]
                    }
                }
            })
            
        # Origin and Destination (End at origin for round trip loop)
        body = {
            "origin": {
                "location": {
                    "latLng": {
                        "latitude": origin_lat,
                        "longitude": origin_lng
                    }
                }
            },
            "destination": {
                "location": {
                    "latLng": {
                        "latitude": origin_lat,
                        "longitude": origin_lng
                    }
                }
            },
            "intermediates": intermediates,
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
            "routeModifiers": {
                "avoidTolls": True,
                "avoidHighways": False,
                "avoidFerries": false
            },
            "optimizeWaypointOrder": True
        }
        
        response = requests.post(url, headers=headers, json=body, timeout=15)
        
        if response.status_code == 200:
            res_data = response.json()
            routes = res_data.get("routes", [])
            if routes:
                route = routes[0]
                
                duration = route.get("duration", "0s")
                distance = route.get("distanceMeters", 0)
                polyline_str = route.get("polyline", {}).get("encodedPolyline", "")
                
                # Get optimized indices order
                # In Routes API, routes[0].optimizedIntermediateWaypointIndex is returned
                opt_indices = route.get("optimizedIntermediateWaypointIndex", [])
                
                # Reorder waypoints list based on optimized index
                # Note: opt_indices is list of integers matching the original intermediates index order
                ordered_waypoints = []
                for idx in opt_indices:
                    if idx < len(waypoints):
                        ordered_waypoints.append(waypoints[idx])
                
                # Fallback if indices missing
                if not ordered_waypoints:
                    ordered_waypoints = waypoints
                    
                path = decode_polyline(polyline_str)
                
                return {
                    "success": True,
                    "distance_meters": distance,
                    "duration_str": duration,
                    "polyline": polyline_str,
                    "path_coordinates": path,
                    "ordered_waypoints": ordered_waypoints,
                    "source": "Routes API (New)"
                }
                
        print(f"Routes API returned code {response.status_code}. Using mock route.")
        return get_mock_route(origin_lat, origin_lng, waypoints)
    except Exception as e:
        print(f"Error querying Routes API: {e}")
        return get_mock_route(origin_lat, origin_lng, waypoints)

# --- MOCK DATA FALLBACKS ---

def get_mock_place_details(name):
    """Returns mock geocoding and opening hours details for Queensland locations."""
    # Seed coordinate offsets in Brisbane area based on customer name hash
    h = hash(name)
    lat_offset = (h % 100) / 1000.0  # offset between 0.000 and 0.099
    lng_offset = ((h // 100) % 100) / 1000.0
    
    # Base coords: Brisbane central (-27.4698, 153.0251)
    # Disperse coordinates to make route visualization distinct
    lat = -27.4698 + lat_offset - 0.05
    lng = 153.0251 + lng_offset - 0.05
    
    return {
        "success": True,
        "place_id": f"mock_place_{abs(h)}",
        "name": name,
        "address": f"{abs(h) % 900 + 100} Boundary St, West End QLD 4101",
        "lat": lat,
        "lng": lng,
        "opening_hours": [
            "Monday: 7:00 AM - 5:00 PM",
            "Tuesday: 7:00 AM - 5:00 PM",
            "Wednesday: 7:00 AM - 5:00 PM",
            "Thursday: 7:00 AM - 7:00 PM",
            "Friday: 7:00 AM - 7:00 PM",
            "Saturday: 8:00 AM - 4:00 PM",
            "Sunday: Closed"
        ],
        "instructions": "Go to loading dock in lane 3. RING BELL. Ask for store manager.",
        "source": "Mock Places Geocoder"
    }

def get_mock_route(origin_lat, origin_lng, waypoints):
    """Generates a mock round-trip polyline path linking Brisbane geocoded waypoints."""
    # Create simple polyline path connecting the dots: Origin -> WP1 -> WP2 -> ... -> Origin
    path = [(origin_lat, origin_lng)]
    for wp in waypoints:
        path.append((wp["lat"], wp["lng"]))
    path.append((origin_lat, origin_lng))
    
    # Interleave some intermediate points to simulate roads
    detailed_path = []
    for i in range(len(path) - 1):
        p1 = path[i]
        p2 = path[i+1]
        detailed_path.append(p1)
        # Add midpoints for visual curve
        mid1 = (p1[0]*0.7 + p2[0]*0.3, p1[1]*0.7 + p2[1]*0.3)
        mid2 = (p1[0]*0.3 + p2[0]*0.7, p1[1]*0.3 + p2[1]*0.7)
        detailed_path.extend([mid1, mid2])
    detailed_path.append(path[-1])
    
    # Calculate mock metrics: 2.5 km per leg roughly
    num_legs = len(waypoints) + 1
    distance_meters = num_legs * 3500
    duration_seconds = num_legs * 420
    
    # Generate simple encoded polyline placeholder
    # For mock data we don't need real encoding as we pass detailed_path directly
    return {
        "success": True,
        "distance_meters": distance_meters,
        "duration_str": f"{duration_seconds}s",
        "polyline": "mock_polyline_string",
        "path_coordinates": detailed_path,
        "ordered_waypoints": waypoints,  # Keep same order or just list them
        "source": "Mock Route Calculator"
    }
