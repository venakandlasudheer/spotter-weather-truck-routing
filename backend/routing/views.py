
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import math
import time
import threading

import requests

from rest_framework.decorators import api_view
from rest_framework.response import Response


OSRM_URL = "https" + chr(58) + chr(47) * 2 + "router.project-osrm.org/route/v1/driving"
GEOCODE_URL = "https" + chr(58) + chr(47) * 2 + "geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https" + chr(58) + chr(47) * 2 + "api.open-meteo.com/v1/forecast"

WEATHER_BATCH_SIZE = 20
WEATHER_RETRIES = 3
WEATHER_CACHE_TTL_SECONDS = 3600
WEATHER_BATCH_PAUSE_SECONDS = 1.5

# Serialize Open-Meteo requests within this Python process.
WEATHER_API_LOCK = threading.Lock()

# Cache successful weather responses for one hour.
WEATHER_CACHE = {}
WEATHER_CACHE_LOCK = threading.Lock()


RANK = {
    "low": 0,
    "moderate": 1,
    "high": 2,
    "severe": 3,
    "no_travel": 4,
    "unavailable": -1,
}


def request_with_retry(url, params=None, timeout=20):
    """Send Open-Meteo requests one at a time and retry temporary errors."""
    last_error = None

    # Keep the lock while retrying so another request from this process
    # does not hit Open-Meteo at the same time.
    with WEATHER_API_LOCK:
        for attempt in range(WEATHER_RETRIES):
            try:
                response = requests.get(
                    url,
                    params=params,
                    timeout=timeout,
                )

                if response.status_code == 429 or response.status_code >= 500:
                    last_error = requests.HTTPError(
                        f"HTTP {response.status_code}: {response.text[:200]}",
                        response=response,
                    )

                    if attempt < WEATHER_RETRIES - 1:
                        retry_after = response.headers.get("Retry-After")

                        try:
                            wait_seconds = float(retry_after)
                        except (TypeError, ValueError):
                            wait_seconds = 5 * (attempt + 1)

                        time.sleep(min(max(wait_seconds, 5), 30))
                        continue

                response.raise_for_status()
                return response

            except requests.RequestException as exc:
                last_error = exc

                if attempt < WEATHER_RETRIES - 1:
                    time.sleep(5 * (attempt + 1))

    raise last_error


def geocode(place):
    response = request_with_retry(
        GEOCODE_URL,
        params={
            "name": place,
            "count": 1,
            "language": "en",
            "format": "json",
        },
        timeout=15,
    )

    results = response.json().get("results") or []

    if not results:
        raise ValueError(f"Could not find location: {place}")

    location = results[0]

    return {
        "lat": location["latitude"],
        "lon": location["longitude"],
        "timezone": location.get("timezone"),
        "label": ", ".join(
            filter(
                None,
                [
                    location.get("name"),
                    location.get("admin1"),
                    location.get("country"),
                ],
            )
        ),
    }


def get_timezone(lat, lon):
    """Fallback only when geocoding does not return a timezone."""
    response = request_with_retry(
        FORECAST_URL,
        params={
            "latitude": lat,
            "longitude": lon,
            "hourly": "wind_speed_10m",
            "forecast_days": 1,
            "timezone": "auto",
        },
        timeout=20,
    )

    timezone_name = response.json().get("timezone")

    if not timezone_name:
        raise ValueError("Could not determine the origin time zone.")

    ZoneInfo(timezone_name)
    return timezone_name


def haversine(a, b):
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    h = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1)
        * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    return 3958.8 * 2 * math.asin(math.sqrt(h))


def waypoint_between(origin, destination, fraction, offset_miles):
    lat1 = math.radians(origin["lat"])
    lon1 = math.radians(origin["lon"])
    lat2 = math.radians(destination["lat"])
    lon2 = math.radians(destination["lon"])

    dlon = lon2 - lon1

    bx = math.cos(lat2) * math.cos(dlon)
    by = math.cos(lat2) * math.sin(dlon)

    lat = math.atan2(
        math.sin(lat1) * (1 - fraction)
        + math.sin(lat2) * fraction,
        math.sqrt(
            (
                math.cos(lat1) * (1 - fraction)
                + bx * fraction
            ) ** 2
            + (by * fraction) ** 2
        ),
    )

    lon = lon1 + fraction * dlon

    bearing = math.atan2(
        math.sin(dlon) * math.cos(lat2),
        math.cos(lat1) * math.sin(lat2)
        - math.sin(lat1)
        * math.cos(lat2)
        * math.cos(dlon),
    )

    offset_radians = offset_miles / 3958.8
    perpendicular = bearing + math.pi / 2

    lat2_offset = math.asin(
        math.sin(lat) * math.cos(offset_radians)
        + math.cos(lat)
        * math.sin(offset_radians)
        * math.cos(perpendicular)
    )

    lon2_offset = lon + math.atan2(
        math.sin(perpendicular)
        * math.sin(offset_radians)
        * math.cos(lat),
        math.cos(offset_radians)
        - math.sin(lat) * math.sin(lat2_offset),
    )

    return {
        "lon": math.degrees(lon2_offset),
        "lat": math.degrees(lat2_offset),
    }


def route_signature(route):
    coordinates = route["geometry"]["coordinates"]

    if len(coordinates) < 2:
        return ()

    signature = []

    for i in range(9):
        index = round(i * (len(coordinates) - 1) / 8)
        lon, lat = coordinates[index]
        signature.append((round(lon, 2), round(lat, 2)))

    return tuple(signature)


def request_osrm_route(coordinates, alternatives="3"):
    coords = ";".join(
        f'{point["lon"]},{point["lat"]}'
        for point in coordinates
    )

    response = requests.get(
        f"{OSRM_URL}/{coords}",
        params={
            "alternatives": alternatives,
            "steps": "false",
            "overview": "full",
            "geometries": "geojson",
        },
        timeout=30,
    )

    response.raise_for_status()
    data = response.json()

    if data.get("code") != "Ok":
        return []

    return data.get("routes") or []


def get_routes(origin, destination):
    direct_routes = request_osrm_route(
        [origin, destination],
        alternatives="3",
    )

    candidates = []
    signatures = set()

    for route in direct_routes:
        signature = route_signature(route)

        if signature and signature not in signatures:
            candidates.append(route)
            signatures.add(signature)

    shortest_distance = (
        min(route["distance"] for route in candidates)
        if candidates
        else float("inf")
    )

    waypoint_options = [
        (0.35, 30),
        (0.35, -30),
        (0.50, 50),
        (0.50, -50),
        (0.65, 30),
        (0.65, -30),
        (0.50, 80),
        (0.50, -80),
    ]

    for fraction, offset in waypoint_options:
        if len(candidates) >= 3:
            break

        waypoint = waypoint_between(
            origin,
            destination,
            fraction,
            offset,
        )

        try:
            waypoint_routes = request_osrm_route(
                [origin, waypoint, destination],
                alternatives="false",
            )
        except requests.RequestException:
            continue

        for route in waypoint_routes:
            signature = route_signature(route)

            if not signature or signature in signatures:
                continue

            if shortest_distance != float("inf"):
                if route["distance"] > shortest_distance * 1.6:
                    continue

                if route["distance"] > shortest_distance + 350000:
                    continue

            candidates.append(route)
            signatures.add(signature)

            if len(candidates) >= 3:
                break

    if not candidates:
        raise ValueError(
            "Routing provider could not generate a route for these locations."
        )

    return candidates[:3]


def sample_line(coords, spacing):
    points = []
    cumulative = 0.0
    next_at = 0.0

    for i in range(len(coords) - 1):
        a = coords[i]
        b = coords[i + 1]

        segment = haversine(a, b)

        if segment <= 0:
            continue

        while next_at <= cumulative + segment:
            fraction = max(
                0,
                (next_at - cumulative) / segment,
            )

            points.append({
                "lon": a[0] + (b[0] - a[0]) * fraction,
                "lat": a[1] + (b[1] - a[1]) * fraction,
                "mile": next_at,
            })

            next_at += spacing

        cumulative += segment

    if not points or points[-1]["mile"] < cumulative:
        points.append({
            "lon": coords[-1][0],
            "lat": coords[-1][1],
            "mile": cumulative,
        })

    return points, cumulative


def weather_key(point):
    return (
        round(point["lat"], 3),
        round(point["lon"], 3),
    )


def prepare_hourly_times(hourly):
    parsed = []

    for value in hourly.get("time", []):
        timestamp = datetime.fromisoformat(value)

        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        else:
            timestamp = timestamp.astimezone(timezone.utc)

        parsed.append(timestamp)

    return parsed


def normalize_weather_response(data):
    """Open-Meteo returns a list for multiple locations."""
    if isinstance(data, list):
        return data

    return [data]


def fetch_weather_batch(points):
    """Fetch hourly forecasts for multiple coordinates in one API request."""
    if not points:
        return []

    latitudes = ",".join(
        str(round(point["lat"], 4))
        for point in points
    )

    longitudes = ",".join(
        str(round(point["lon"], 4))
        for point in points
    )

    response = request_with_retry(
        FORECAST_URL,
        params={
            "latitude": latitudes,
            "longitude": longitudes,
            "hourly": "wind_speed_10m,precipitation,snowfall",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "snowfall_unit": "inch",
            "forecast_days": 7,
            "timezone": "UTC",
        },
        timeout=45,
    )

    return normalize_weather_response(response.json())


def prepare_weather_cache(routes, spacing):
    """
    Collect all route checkpoints and fetch weather in batches.
    Reuse successful results from the one-hour process cache.
    """
    unique_points = {}

    for route in routes:
        coordinates = route["geometry"]["coordinates"]
        points, _ = sample_line(coordinates, spacing)

        for point in points:
            unique_points.setdefault(
                weather_key(point),
                point,
            )

    all_points = list(unique_points.values())
    weather_cache = {}
    missing_points = []
    current_time = time.time()

    # Read the shared cache and remove expired entries.
    with WEATHER_CACHE_LOCK:
        expired_keys = [
            key
            for key, entry in WEATHER_CACHE.items()
            if current_time - entry["cached_at"] > WEATHER_CACHE_TTL_SECONDS
        ]

        for key in expired_keys:
            WEATHER_CACHE.pop(key, None)

        for point in all_points:
            key = weather_key(point)
            cached_entry = WEATHER_CACHE.get(key)

            if cached_entry:
                weather_cache[key] = cached_entry["data"]
            else:
                missing_points.append(point)

    # Fetch only locations that are not already cached.
    for start in range(0, len(missing_points), WEATHER_BATCH_SIZE):
        batch = missing_points[
            start:start + WEATHER_BATCH_SIZE
        ]

        try:
            results = fetch_weather_batch(batch)

            if len(results) != len(batch):
                raise ValueError(
                    "Weather provider returned an unexpected number "
                    "of locations."
                )

            successful_entries = {}

            for point, result in zip(batch, results):
                hourly = result.get("hourly", {})

                weather_data = {
                    "hourly": hourly,
                    "parsed_times": prepare_hourly_times(hourly),
                }

                key = weather_key(point)
                weather_cache[key] = weather_data

                successful_entries[key] = {
                    "data": weather_data,
                    "cached_at": time.time(),
                }

            # Store only successful results.
            with WEATHER_CACHE_LOCK:
                WEATHER_CACHE.update(successful_entries)

        except (
            requests.RequestException,
            ValueError,
            TypeError,
            KeyError,
        ) as exc:
            print(
                f"Weather batch failed: {type(exc).__name__}: {exc}"
            )

            # Keep routes available even if a weather batch fails.
            # Failed results are not stored in the shared cache.
            for point in batch:
                weather_cache[weather_key(point)] = None

        # Give the external API a short break between batches.
        if start + WEATHER_BATCH_SIZE < len(missing_points):
            time.sleep(WEATHER_BATCH_PAUSE_SECONDS)

    return weather_cache


def nearest_hour(weather_data, when):
    if not weather_data:
        return None

    hourly = weather_data.get("hourly", {})
    times = hourly.get("time", [])
    parsed_times = weather_data.get("parsed_times", [])

    if not times or not parsed_times:
        return None

    target = when.astimezone(timezone.utc).replace(
        minute=0,
        second=0,
        microsecond=0,
    )

    index = min(
        range(len(parsed_times)),
        key=lambda i: abs(
            (parsed_times[i] - target).total_seconds()
        ),
    )

    if abs(
        (parsed_times[index] - target).total_seconds()
    ) > 90 * 60:
        return None

    def value(key):
        values = hourly.get(key, [])
        return values[index] if index < len(values) else None

    return {
        "forecast_time": times[index],
        "wind_mph": value("wind_speed_10m"),
        "rain_in_hr": value("precipitation"),
        "snow_in_hr": value("snowfall"),
    }


def risk_for(weather, load_lb):
    if not weather or any(
        weather.get(key) is None
        for key in ("wind_mph", "rain_in_hr", "snow_in_hr")
    ):
        return {
            "level": "unavailable",
            "reasons": ["Forecast unavailable"],
        }

    wind = weather["wind_mph"]
    rain = weather["rain_in_hr"]
    snow = weather["snow_in_hr"]

    risks = [
        (
            "no_travel" if wind >= 55
            else "severe" if wind >= 45
            else "high" if wind >= 35
            else "moderate" if wind >= 25
            else "low"
        ),
        (
            "no_travel" if rain > 1.0
            else "severe" if rain >= 0.5
            else "high" if rain >= 0.25
            else "moderate" if rain >= 0.10
            else "low"
        ),
        (
            "no_travel" if snow > 3.0
            else "severe" if snow >= 2.0
            else "high" if snow >= 1.0
            else "moderate" if snow >= 0.5
            else "low"
        ),
    ]

    if wind >= 55:
        risks.append("no_travel")
    elif 45 <= wind < 55 and load_lb > 30000:
        risks.append("no_travel")
    elif 35 <= wind < 45 and load_lb > 40000:
        risks.append("severe")

    level = max(risks, key=lambda item: RANK[item])

    return {
        "level": level,
        "reasons": [
            f"Wind {wind:.1f} mph",
            f"Rain {rain:.3f} in/hr",
            f"Snow {snow:.3f} in/hr",
        ],
    }


def build_route(
    route,
    idx,
    departure,
    load_lb,
    spacing,
    shared_weather_cache,
):
    coords = route["geometry"]["coordinates"]
    points, distance = sample_line(coords, spacing)

    duration_sec = route["duration"]
    checkpoints = []

    for point in points:
        eta = departure + timedelta(
            seconds=duration_sec * (
                point["mile"] / max(distance, 0.001)
            )
        )

        weather_data = shared_weather_cache.get(
            weather_key(point)
        )

        weather = nearest_hour(weather_data, eta)
        risk = risk_for(weather, load_lb)

        forecast_series = []

        for hour_offset in range(49):
            forecast_at = eta + timedelta(
                hours=hour_offset
            )

            forecast_weather = nearest_hour(
                weather_data,
                forecast_at,
            )

            forecast_risk = risk_for(
                forecast_weather,
                load_lb,
            )

            forecast_series.append({
                "hour": hour_offset,
                "weather": forecast_weather,
                "risk": forecast_risk["level"],
            })

        segment_miles = (
            min(
                spacing,
                max(0, distance - point["mile"]),
            )
            if point["mile"] < distance
            else 0
        )

        checkpoints.append({
            **point,
            "eta": eta.isoformat(),
            "segment_miles": round(segment_miles, 2),
            "weather": weather,
            "risk": risk["level"],
            "risk_reasons": risk["reasons"],
            "forecast": forecast_series,
        })

    severe_miles = sum(
        c["segment_miles"]
        for c in checkpoints
        if c["risk"] == "severe"
    )

    high_miles = sum(
        c["segment_miles"]
        for c in checkpoints
        if c["risk"] == "high"
    )

    no_travel_miles = sum(
        c["segment_miles"]
        for c in checkpoints
        if c["risk"] == "no_travel"
    )

    unavailable_miles = sum(
        c["segment_miles"]
        for c in checkpoints
        if c["risk"] == "unavailable"
    )

    risk_scores = [
        RANK[c["risk"]]
        for c in checkpoints
        if c["risk"] != "unavailable"
    ]

    average = (
        round(sum(risk_scores) / len(risk_scores), 2)
        if risk_scores
        else None
    )

    available_checkpoints = len(risk_scores)

    weather_coverage = (
        round(
            available_checkpoints / len(checkpoints) * 100,
            1,
        )
        if checkpoints
        else 0
    )

    return {
        "id": f"route-{idx + 1}",
        "name": f"Route {idx + 1}",
        "distance_miles": round(distance, 1),
        "duration_seconds": duration_sec,
        "duration_hours": round(duration_sec / 3600, 2),
        "eta": (
            departure + timedelta(seconds=duration_sec)
        ).isoformat(),
        "geometry": [
            [lat, lon] for lon, lat in coords
        ],
        "checkpoints": checkpoints,
        "severe_miles": round(severe_miles, 1),
        "high_miles": round(high_miles, 1),
        "no_travel_miles": round(no_travel_miles, 1),
        "unavailable_miles": round(unavailable_miles, 1),
        "average_risk_score": average,
        "available_checkpoints": available_checkpoints,
        "weather_coverage_percent": weather_coverage,
        "no_travel_checkpoints": sum(
            c["risk"] == "no_travel"
            for c in checkpoints
        ),
        "unavailable_checkpoints": sum(
            c["risk"] == "unavailable"
            for c in checkpoints
        ),
    }


@api_view(["GET"])
def health(request):
    return Response({
        "status": "ok",
        "service": "Spotter Weather-Aware Truck Routing API",
    })


@api_view(["POST"])
def plan_routes(request):
    try:
        origin_text = str(
            request.data.get("origin", "")
        ).strip()

        destination_text = str(
            request.data.get("destination", "")
        ).strip()

        departure_text = str(
            request.data.get("departure", "")
        ).strip()

        load_lb = float(
            request.data.get("load_weight_lb", 0)
        )

        spacing = int(
            request.data.get("spacing_miles", 25)
        )

        if (
            not origin_text
            or not destination_text
            or not departure_text
        ):
            return Response(
                {
                    "error": (
                        "Origin, destination, and departure "
                        "date/time are required."
                    )
                },
                status=400,
            )

        if not math.isfinite(load_lb) or load_lb < 0:
            return Response(
                {
                    "error": (
                        "Load weight must be a finite "
                        "non-negative number."
                    )
                },
                status=400,
            )

        if spacing not in (10, 25, 50):
            return Response(
                {
                    "error": (
                        "Spacing must be 10, 25, or 50 miles."
                    )
                },
                status=400,
            )

        departure_input = datetime.fromisoformat(
            departure_text.replace("Z", "+00:00")
        )

        origin = geocode(origin_text)
        destination = geocode(destination_text)

        origin_timezone = origin.get("timezone")

        if not origin_timezone:
            origin_timezone = get_timezone(
                origin["lat"],
                origin["lon"],
            )

        ZoneInfo(origin_timezone)
        origin["timezone"] = origin_timezone

        if departure_input.tzinfo is None:
            departure = departure_input.replace(
                tzinfo=ZoneInfo(origin_timezone)
            ).astimezone(timezone.utc)
        else:
            departure = departure_input.astimezone(timezone.utc)

        raw_routes = get_routes(origin, destination)

        # Fetch weather for all route checkpoints in batches.
        shared_weather_cache = prepare_weather_cache(
            raw_routes,
            spacing,
        )

        routes = [
            build_route(
                route,
                index,
                departure,
                load_lb,
                spacing,
                shared_weather_cache,
            )
            for index, route in enumerate(raw_routes)
        ]

        # Complete weather coverage is required before making
        # a route recommendation.
        complete_weather_coverage = (
            bool(routes)
            and all(
                route["weather_coverage_percent"] == 100
                for route in routes
            )
        )

        # Sort safely when weather data is unavailable.
        routes.sort(
            key=lambda route: (
                route["no_travel_miles"],
                route["severe_miles"],
                route["high_miles"],
                (
                    route["average_risk_score"]
                    if route["average_risk_score"] is not None
                    else float("inf")
                ),
                route["duration_seconds"],
            )
        )

        for index, route in enumerate(routes):
            route["recommended"] = (
                index == 0 and complete_weather_coverage
            )
            route["rank"] = index + 1

        if complete_weather_coverage:
            recommendation_status = "available"
            recommendation_basis = [
                "Complete weather coverage is available for all routes.",
                "Safety override: fewest no-travel miles",
                "Fewest severe miles",
                "Fewest high miles",
                "Lowest average risk",
                "Shortest travel time",
            ]
        else:
            recommendation_status = "unavailable_weather_data"
            recommendation_basis = [
                "A reliable route recommendation cannot be made.",
                "Weather data is missing for one or more route checkpoints.",
                "Unavailable weather is not treated as safe or as a numeric risk score.",
                "Retry the route request when weather data is available.",
            ]

        return Response({
            "origin": origin,
            "destination": destination,
            "departure": departure.isoformat(),
            "load_weight_lb": load_lb,
            "spacing_miles": spacing,
            "routes": routes,
            "routes_generated": len(routes),
            "weather_locations_requested": len(
                shared_weather_cache
            ),
            "weather_request_batches": math.ceil(
                len(shared_weather_cache) / WEATHER_BATCH_SIZE
            ),
            "recommendation_available": complete_weather_coverage,
            "recommendation_status": recommendation_status,
            "recommendation_basis": recommendation_basis,
        })

    except requests.RequestException as exc:
        return Response(
            {
                "error": (
                    "External routing or geocoding service error: "
                    f"{exc}"
                )
            },
            status=502,
        )

    except (ValueError, TypeError, OverflowError) as exc:
        return Response(
            {"error": str(exc)},
            status=400,
        )

    except Exception as exc:
        return Response(
            {"error": f"Unexpected server error: {exc}"},
            status=500,
        )
