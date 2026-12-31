from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("webhooks/", include("messaging.urls")),
    path("", include("simulator.urls")),
]
