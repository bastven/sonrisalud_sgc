from django.urls import path
from . import views
from .views import (
    eliminar_usuario_view,
    gestionar_usuarios_view,
    login_view,
    logout_view,
    toggle_estado_usuario_view,
)

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("usuarios/", views.gestionar_usuarios_view, name="gestionar_usuarios"),
    path("usuarios/<int:id_usuario>/estado/", views.toggle_estado_usuario_view, name="toggle_estado_usuario"),
    path("usuarios/<int:id_usuario>/eliminar/", eliminar_usuario_view, name="eliminar_usuario"),
    path("usuarios/<int:id_usuario>/editar/", views.editar_usuario_view, name="editar_usuario"),
]