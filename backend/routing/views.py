from datetime import datetime, timedelta, timezone
import math
import requests
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import status

OSRM_URL = "https://router.project-osrm.org/route/v1/driving"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

RANK = {"low": 0, "moderate": 1, "high": 2, "severe": 3, "no_travel": 4, "unavailable": -1}
LABEL = {v: k for k, v in RANK.items() if v >= 0}

def geocode(place):
    r = requests.get(GEOCODE_URL, params={"name": place, "count": 1, "language": "en", "format": "json"}, timeout=15)
    r.raise_for_status()
    results = r.json().get("results") or []
    if not results:
        raise ValueError(f"Could not find location: {place}")
    x = results[0]
    return {"lat": x["latitude"], "lon": x["longitude"], "label": ", ".join(filter(None, [x.get("name"), x.get("admin1"), x.get("country")]))}

def get_routes(origin, destination):
    coords = f'{origin["lon"]},{origin["lat"]};{destination["lon"]},{destination["lat"]}'
    r = requests.get(f"{OSRM_URL}/{coords}", params={
        "alternatives": "3", "steps": "false", "overview": "full", "geometries": "geojson"
    }, timeout=25)
    r.raise_for_status()
    data = r.json()
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ValueError("Routing provider could not generate a route for these locations.")
    return data["routes"][:3]

def haversine(a, b):
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    dlat, dlon = lat2-lat1, lon2-lon1
    h = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 3958.8 * 2 * math.asin(math.sqrt(h))

def sample_line(coords, spacing):
    # OSRM coordinates are [lon, lat]. Interpolate along each geometry segment.
    points = []
    cumulative = 0.0
    next_at = 0.0
    for i in range(len(coords)-1):
        a, b = coords[i], coords[i+1]
        seg = haversine(a, b)
        if seg <= 0:
            continue
        while next_at <= cumulative + seg:
            frac = max(0, (next_at-cumulative)/seg)
            points.append({"lon": a[0] + (b[0]-a[0])*frac, "lat": a[1] + (b[1]-a[1])*frac, "mile": next_at})
            next_at += spacing
        cumulative += seg
    if not points or points[-1]["mile"] < cumulative:
        points.append({"lon": coords[-1][0], "lat": coords[-1][1], "mile": cumulative})
    return points, cumulative

def hourly_weather(lat, lon):
    r = requests.get(FORECAST_URL, params={
        "latitude": lat, "longitude": lon,
        "hourly": "wind_speed_10m,precipitation,snowfall",
        "wind_speed_unit": "mph", "precipitation_unit": "inch",
        "forecast_days": 3, "timezone": "UTC"
    }, timeout=20)
    r.raise_for_status()
    return r.json().get("hourly", {})

def nearest_hour(hourly, when):
    times = hourly.get("time", [])
    if not times:
        return None
    target = when.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    keys = [datetime.fromisoformat(t).replace(tzinfo=timezone.utc) for t in times]
    idx = min(range(len(keys)), key=lambda i: abs((keys[i]-target).total_seconds()))
    if abs((keys[idx]-target).total_seconds()) > 90*60:
        return None
    def val(key):
        arr = hourly.get(key, [])
        return arr[idx] if idx < len(arr) else None
    return {
        "forecast_time": times[idx],
        "wind_mph": val("wind_speed_10m"),
        "rain_in_hr": val("precipitation"),
        "snow_in_hr": val("snowfall"),
    }

def classify(value, bands):
    if value is None:
        return "unavailable"
    for limit, label, inclusive in bands:
        if (value >= limit if inclusive else value > limit):
            return label
    return "low"

def risk_for(weather, load_lb):
    if not weather or any(weather.get(k) is None for k in ("wind_mph", "rain_in_hr", "snow_in_hr")):
        return {"level": "unavailable", "reasons": ["Forecast unavailable"]}
    wind = weather["wind_mph"]
    rain = weather["rain_in_hr"]
    snow = weather["snow_in_hr"]
    # Thresholds are implemented as upper-bound bands to preserve the brief's boundary values.
    risks = []
    risks.append("no_travel" if wind >= 55 else "severe" if wind >= 45 else "high" if wind >= 35 else "moderate" if wind >= 25 else "low")
    risks.append("no_travel" if rain > 1.0 else "severe" if rain >= 0.5 else "high" if rain >= 0.25 else "moderate" if rain >= 0.10 else "low")
    risks.append("no_travel" if snow > 3.0 else "severe" if snow >= 2.0 else "high" if snow >= 1.0 else "moderate" if snow >= 0.5 else "low")
    if wind >= 55:
        risks.append("no_travel")
    elif 45 <= wind < 55 and load_lb > 30000:
        risks.append("no_travel")
    elif 35 <= wind < 45 and load_lb > 40000:
        risks.append("severe")
    level = max(risks, key=lambda x: RANK[x])
    return {"level": level, "reasons": [f"Wind {wind:.1f} mph", f"Rain {rain:.3f} in/hr", f"Snow {snow:.3f} in/hr"]}

def build_route(route, idx, departure, load_lb, spacing):
    coords = route["geometry"]["coordinates"]
    points, distance = sample_line(coords, spacing)
    duration_sec = route["duration"]
    checkpoints = []
    weather_cache = {}
    for p in points:
        eta = departure + timedelta(seconds=duration_sec * (p["mile"] / max(distance, 0.001)))
        # Cache rounded coordinates to avoid duplicate requests for nearby points.
        key = (round(p["lat"], 3), round(p["lon"], 3))
        if key not in weather_cache:
            weather_cache[key] = hourly_weather(p["lat"], p["lon"])
        hourly = weather_cache[key]
        weather = nearest_hour(hourly, eta)
        risk = risk_for(weather, load_lb)
        forecast_series = []
        for hour_offset in range(49):
            forecast_at = departure + timedelta(hours=hour_offset)
            forecast_weather = nearest_hour(hourly, forecast_at)
            forecast_risk = risk_for(forecast_weather, load_lb)
            forecast_series.append({
                "hour": hour_offset,
                "weather": forecast_weather,
                "risk": forecast_risk["level"]
            })
        segment_miles = min(spacing, max(0, distance-p["mile"])) if p["mile"] < distance else 0
        checkpoints.append({
            **p, "eta": eta.isoformat(), "segment_miles": round(segment_miles, 2),
            "weather": weather, "risk": risk["level"], "risk_reasons": risk["reasons"],
            "forecast": forecast_series
        })
    severe = sum(c["segment_miles"] for c in checkpoints if c["risk"] == "severe")
    high = sum(c["segment_miles"] for c in checkpoints if c["risk"] == "high")
    valid = [c for c in checkpoints if c["risk"] != "unavailable"]
    avg = sum(RANK[c["risk"]] for c in valid) / len(valid) if valid else 99
    return {
        "id": f"route-{idx+1}", "name": f"Route {idx+1}",
        "distance_miles": round(distance, 1), "duration_seconds": duration_sec,
        "duration_hours": round(duration_sec/3600, 2),
        "eta": (departure + timedelta(seconds=duration_sec)).isoformat(),
        "geometry": [[lat, lon] for lon, lat in coords],
        "checkpoints": checkpoints,
        "severe_miles": round(severe, 1), "high_miles": round(high, 1),
        "average_risk_score": round(avg, 2),
        "no_travel_checkpoints": sum(c["risk"] == "no_travel" for c in checkpoints),
        "unavailable_checkpoints": sum(c["risk"] == "unavailable" for c in checkpoints),
    }

@api_view(["GET"])
def health(request):
    return Response({"status": "ok", "service": "Spotter Weather-Aware Truck Routing API"})

@api_view(["POST"])
def plan_routes(request):
    try:
        origin_text = str(request.data.get("origin", "")).strip()
        destination_text = str(request.data.get("destination", "")).strip()
        departure_text = str(request.data.get("departure", "")).strip()
        load_lb = float(request.data.get("load_weight_lb", 0))
        spacing = int(request.data.get("spacing_miles", 25))
        if not origin_text or not destination_text or not departure_text:
            return Response({"error": "Origin, destination, and departure date/time are required."}, status=400)
        if load_lb < 0 or spacing not in (10, 25, 50):
            return Response({"error": "Load weight must be non-negative and spacing must be 10, 25, or 50 miles."}, status=400)
        departure = datetime.fromisoformat(departure_text.replace("Z", "+00:00"))
        if departure.tzinfo is None:
            departure = departure.replace(tzinfo=timezone.utc)
        origin = geocode(origin_text)
        destination = geocode(destination_text)
        raw_routes = get_routes(origin, destination)
        routes = [build_route(r, i, departure, load_lb, spacing) for i, r in enumerate(raw_routes)]
        routes.sort(key=lambda r: (r["severe_miles"], r["high_miles"], r["average_risk_score"], r["duration_seconds"]))
        for i, route in enumerate(routes):
            route["recommended"] = i == 0
            route["rank"] = i + 1
        return Response({
            "origin": origin, "destination": destination, "departure": departure.isoformat(),
            "load_weight_lb": load_lb, "spacing_miles": spacing, "routes": routes,
            "recommendation_basis": ["Fewest severe miles", "Fewest high miles", "Lowest average risk", "Shortest travel time"]
        })
    except requests.RequestException as exc:
        return Response({"error": f"External routing/weather service error: {exc}"}, status=502)
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)
    except Exception as exc:
        return Response({"error": f"Unexpected server error: {exc}"}, status=500)
