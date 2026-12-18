# Spotter AI — Weather-Aware Truck Routing

A React + Django MVP for comparing three truck routes using forecast weather, load-aware risk rules, and travel time.

## Features
- Origin, destination, departure date/time, load weight, and checkpoint spacing (10/25/50 miles).
- Three alternative driving routes via OSRM (public demo server).
- Hourly weather sampled at each route checkpoint using estimated arrival time.
- Risk classification for wind, rain, and snow, including load rules.
- Deterministic route ranking: fewest severe miles, fewest high miles, lowest average risk, shortest duration.
- Leaflet map with route lines, checkpoint risk markers, and a 0–48 hour forecast slider.

## Run locally

### Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 8000
```

### Frontend
In a second terminal:
```bash
cd frontend
npm install
npm run dev
```
Open http://localhost:5173.

## Configuration
The frontend expects the API at `http://localhost:8000`. Override with `VITE_API_URL`.
The backend uses:
- OSRM demo routing server for route geometry and alternatives.
- Open-Meteo geocoding and forecast APIs for geocoding and weather.
These public services are suitable for assessment/demo use; check their current usage policies and replace them with production keys/services before commercial deployment.

## Important implementation notes
- Weather provider values are converted to mph and inches/hour before applying the supplied thresholds.
- Open-Meteo's hourly precipitation and snowfall values are treated as hourly rates.
- Risk at a checkpoint is the maximum severity across wind, rain, and snow after applying load rules.
- For each checkpoint, estimated arrival time is departure time plus proportional route travel time based on distance along the route.
- "Severe miles" and "High miles" are estimated by assigning each checkpoint the distance since the previous checkpoint (the final segment is capped at the spacing interval).
- If a forecast is unavailable at a checkpoint/time, the API reports it as unavailable rather than silently assuming safe conditions.

## Assessment rule mapping
- Wind: <25 low, 25–34 moderate, 35–44 high, 45–54 severe, >=55 no travel.
- Rain (in/hr): <0.10 low, 0.10–0.25 moderate, 0.25–0.50 high, 0.50–1.00 severe, >1.00 no travel.
- Snow (in/hr): <0.5 low, 0.5–1.0 moderate, 1.0–2.0 high, 2.0–3.0 severe, >3.0 no travel.
- Load rules: >=55 mph no travel for any load; 45–54 mph with >30,000 lb no travel; 35–44 mph with >40,000 lb severe.
- Recommendation priority: fewest severe miles, fewest high miles, lowest average risk, shortest travel time.

## Before submission
1. Add tests and validate edge cases.
2. Replace public demo API endpoints if needed for reliable hosted use.
3. Deploy Django and React, set CORS and `VITE_API_URL`.
4. Record a 5–10 minute Loom walkthrough showing a real comparison and explaining the risk logic.
