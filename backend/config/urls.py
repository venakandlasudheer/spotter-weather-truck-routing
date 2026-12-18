from django.urls import path
from routing.views import health, plan_routes

urlpatterns = [
    path("api/health/", health),
    path("api/route-plan/", plan_routes),
]
