from django.http import JsonResponse
from django.urls import include, path


def health(request):
    """Unauthenticated readiness probe used by the evaluator and the host."""
    return JsonResponse({"status": "ok"})


def root(request):
    return JsonResponse({"service": "Warehouse Management System API", "health": "/health/", "api": "/api/"})


urlpatterns = [
    path("", root),
    path("health/", health),
    path("api/", include("accounts.urls")),
    path("api/", include("warehouse.urls")),
]
