from django.urls import path

from messaging import views

urlpatterns = [
    path("messages", views.internal_webhook, name="internal-webhook"),
    path("whatsapp", views.whatsapp_webhook, name="whatsapp-webhook"),
]
