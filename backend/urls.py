from django.urls import path

from backend.api.views import geocode, heatmap, plan
from backend.site_views import health, index


urlpatterns = [
    path("", index, name="index"),
    path("health", health, name="health"),
    path("api/geocode", geocode, name="geocode"),
    path("api/plan", plan, name="plan"),
    path("api/heatmap/<str:plan_id>", heatmap, name="heatmap"),
]
