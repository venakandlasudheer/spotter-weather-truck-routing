# Spotter AI – Weather-Aware Truck Routing

A full-stack web application that generates alternative truck routes and evaluates weather conditions along each route to help drivers choose safer and more reliable journeys.

## Live Application

- **Frontend:** https://spotter-weather-truck-routing-chi.vercel.app/
- **Backend API:** https://spotter-weather-api-gliy.onrender.com/
- **Backend Health Check:** https://spotter-weather-api-gliy.onrender.com/api/health/
- **GitHub Repository:** https://github.com/venakandlasudheer/spotter-weather-truck-routing

## Project Overview

This project helps truck drivers and fleet operators compare routes based on distance, travel time, weather conditions, and truck load weight.

The application generates three possible routes between an origin and destination. It checks weather conditions at checkpoints along each route and calculates a weather risk level.

It then recommends the safest suitable route based on the calculated risk and estimated travel time.

## Main Features

- Enter origin and destination locations.
- Select departure date and time.
- Enter truck load weight.
- Generate three alternative driving routes.
- Display routes on an interactive map.
- Check weather conditions at route checkpoints.
- Calculate weather risk using wind, rain, snow, and load weight.
- Display Low, Moderate, High, Severe, and No Travel risk levels.
- Recommend the best route based on weather risk and travel time.
- Display estimated arrival times at checkpoints.
- View weather conditions along routes using a map heatmap.
- Switch between departure, +24-hour, and +48-hour weather forecasts.

## Technology Stack

### Frontend
- React
- JavaScript
- Vite
- React Leaflet
- Leaflet
- CSS

### Backend
- Python
- Django
- Django REST Framework

### External APIs
- **OSRM:** Generates driving routes.
- **Open-Meteo Geocoding API:** Converts location names into coordinates.
- **Open-Meteo Weather API:** Provides weather forecast information.

### Deployment
- **Frontend:** Vercel
- **Backend:** Render
- **Version Control:** Git and GitHub

## Application Architecture

The application works through the following process:

1. The user enters the origin, destination, departure date and time, and truck load weight.
2. The React frontend sends the information to the Django backend.
3. The backend converts the locations into geographic coordinates.
4. OSRM generates three alternative driving routes.
5. The backend creates checkpoints along each route.
6. It calculates the estimated arrival time at each checkpoint.
7. Open-Meteo provides weather forecast data for those checkpoints.
8. The backend calculates weather risk based on the weather conditions and truck load.
9. The application compares the three routes and recommends the most suitable route.
10. React displays the routes, weather information, risk levels, and recommendation on the map.

## Weather Risk Calculation

Weather risk is calculated using wind speed, rain, and snowfall.

### Wind Speed Risk

| Wind Speed (mph) | Risk Level |
|---|---|
| Below 25 | Low |
| 25–34 | Moderate |
| 35–44 | High |
| 45–54 | Severe |
| 55 or above | No Travel |

### Rainfall Risk

| Rainfall (inches) | Risk Level |
|---|---|
| Below 0.10 | Low |
| 0.10–0.25 | Moderate |
| 0.25–0.50 | High |
| 0.50–1.00 | Severe |
| Above 1.00 | No Travel |

### Snowfall Risk

| Snowfall (inches) | Risk Level |
|---|---|
| Below 0.5 | Low |
| 0.5–1.0 | Moderate |
| 1.0–2.0 | High |
| 2.0–3.0 | Severe |
| Above 3.0 | No Travel |

## Truck Load Weight Rules

Truck load weight is also considered when evaluating wind risk.

- Wind speed of 55 mph or above results in No Travel for every load.
- Wind speed of 45–54 mph results in No Travel when the load is above 30,000 lb.
- Wind speed of 35–44 mph results in Severe risk when the load is above 40,000 lb.

These rules help account for the additional safety risks of driving a heavily loaded truck in strong winds.

## Route Recommendation Logic

The backend compares all three routes using the following priority:

1. Fewest No Travel miles.
2. Fewest Severe risk miles.
3. Fewest High risk miles.
4. Lowest average weather risk.
5. Shortest estimated travel time.

The route with the best overall result is recommended.

A recommendation is provided only when all three routes have complete weather coverage. This avoids making a recommendation using incomplete weather information.

## Checkpoints and Weather Forecast

Weather is checked at regular intervals along each route.

The user can select checkpoint intervals of:

- 10 miles
- 25 miles
- 50 miles

For every checkpoint, the backend calculates an estimated arrival time using the departure time and route progress.

Weather conditions are then matched to the estimated checkpoint arrival time.

The application also includes a forecast slider with three options:

- **+0 hours:** Weather around the planned departure time.
- **+24 hours:** Weather forecast approximately 24 hours later.
- **+48 hours:** Weather forecast approximately 48 hours later.

The map updates the displayed weather risk information when the forecast selection changes.

## Project Structure

```text
spotter-weather-truck-routing/
│
├── backend/
│   ├── config/
│   ├── routing/
│   │   ├── views.py
│   │   └── test_risk.py
│   ├── manage.py
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   ├── package.json
│   └── index.html
│
└── README.md
```

## Local Installation and Setup

### Prerequisites

- Python 3
- Node.js and npm
- Git

### 1. Clone the Repository

```bash
git clone https://github.com/venakandlasudheer/spotter-weather-truck-routing.git

cd spotter-weather-truck-routing
```

### 2. Set Up the Backend

```bash
cd backend

python -m venv .venv
```

Activate the virtual environment.

**macOS/Linux:**

```bash
source .venv/bin/activate
```

**Windows:**

```bash
.venv\Scripts\activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Run database migrations:

```bash
python manage.py migrate
```

Start the Django development server:

```bash
python manage.py runserver
```

Backend runs at:

http://127.0.0.1:8000/

### 3. Set Up the Frontend

Open another terminal:

```bash
cd frontend

npm install

npm run dev
```

Frontend runs at:

http://localhost:5173/

## API Endpoints

### Health Check

**GET**

```text
/api/health/
```

Checks whether the backend service is running.

### Route Planning

**POST**

```text
/api/route-plan/
```

Accepts the route planning details and returns generated routes, checkpoints, weather information, risk calculations, and route recommendations.

## Testing

The backend includes automated tests for weather risk calculations and truck load rules.

Run backend checks:

```bash
python manage.py check
```

Run backend tests:

```bash
python manage.py test
```

**Backend test result:** 8 tests passed.

Build the frontend:

```bash
npm run build
```

**Frontend build result:** Successful production build.

## Deployment

The application is deployed using:

- **Vercel:** Hosts the React frontend.
- **Render:** Hosts the Django backend.

The frontend communicates with the deployed backend using the configured API URL.

---

## Author

Developed as part of the Spotter AI Full Stack Developer Assessment.

**Project:** Weather-Aware Truck Routing

**Repository:** https://github.com/venakandlasudheer/spotter-weather-truck-routing
