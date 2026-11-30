from django.urls import path

from .views import (
    DashboardView,
    LoadPalletView,
    LocationListView,
    ShuttleActivityView,
    ShuttleChargeView,
    ShuttleView,
    UnloadPalletView,
)

urlpatterns = [
    path("locations/", LocationListView.as_view()),
    path("locations/<str:code>/unload/", UnloadPalletView.as_view()),
    path("pallets/load/", LoadPalletView.as_view()),
    path("shuttle/", ShuttleView.as_view()),
    path("shuttle/activity/", ShuttleActivityView.as_view()),
    path("shuttle/charge/", ShuttleChargeView.as_view()),
    path("dashboard/", DashboardView.as_view()),
]
