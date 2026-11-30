from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from . import views

urlpatterns = [
    path("", views.home), path("api/public/", views.public_data),
    path("panel/", views.panel), path("api/reports/", views.panel),
    path("accounts/login/", LoginView.as_view()), path("accounts/logout/", LogoutView.as_view()),
    path("operations/", views.operations), path("admin/", admin.site.urls),
]
