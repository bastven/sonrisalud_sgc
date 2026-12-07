from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard_view, name="dashboard"),
    path("dashboard/", views.dashboard_view, name="dashboard_home"),
    path("administracion/logs/", views.logs_auditoria_view, name="logs_auditoria"),
]