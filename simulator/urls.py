from django.urls import path

from simulator import views

urlpatterns = [
    path("", views.chat_page, name="simulator"),
    path("simulator/send", views.send_message, name="simulator-send"),
]
