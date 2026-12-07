from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission
from apps.auditoria.services import registrar_evento_auditoria


def rol_requerido(*roles_permitidos):
    """Decorador RBAC para vistas Django (Templates) con registro automático en bitácora."""
    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            usuario = request.user
            if usuario.is_superuser or usuario.nombre_rol in roles_permitidos:
                return view_func(request, *args, **kwargs)

            registrar_evento_auditoria(
                usuario=usuario,
                accion="ACCESO_DENEGADO_WEB",
                entidad_afectada="VistaProtegida",
                detalle=f"Rol '{usuario.nombre_rol}' intentó acceder a {request.path}. Permitidos: {roles_permitidos}",
                request=request,
            )
            raise PermissionDenied("Operación no permitida para su perfil.")
        return _wrapped_view
    return decorator


class TieneRolDRF(BasePermission):
    """Permiso base RBAC para endpoints de Django REST Framework."""
    roles_permitidos = ()
    mensaje = "Operación no permitida."

    def has_permission(self, request, view):
        usuario = request.user
        if not usuario or not usuario.is_authenticated or not usuario.activo:
            return False
        if usuario.is_superuser or usuario.nombre_rol in self.roles_permitidos:
            return True

        registrar_evento_auditoria(
            usuario=usuario,
            accion="ACCESO_DENEGADO_API",
            entidad_afectada="EndpointAPI",
            detalle=f"Rol '{usuario.nombre_rol}' sin permiso en {request.method} {request.path}",
            request=request,
        )
        return False


class EsOdontologo(TieneRolDRF):
    roles_permitidos = ("Odontologo",)


class EsRecepcionista(TieneRolDRF):
    roles_permitidos = ("Recepcionista",)


class EsAdmin(TieneRolDRF):
    roles_permitidos = ("Admin",)


class EsAuditor(TieneRolDRF):
    roles_permitidos = ("Auditor",)


class EsOdontologoORecepcionista(TieneRolDRF):
    roles_permitidos = ("Odontologo", "Recepcionista")


class EsRecepcionistaOAdmin(TieneRolDRF):
    roles_permitidos = ("Recepcionista", "Admin")


class EsAdminOAuditor(TieneRolDRF):
    roles_permitidos = ("Admin", "Auditor")