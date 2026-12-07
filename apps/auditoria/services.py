from .models import LogAuditoria
from .mongo_client import registrar_evento_mongo


def obtener_ip_cliente(request):
    if not request:
        return None
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def registrar_evento_auditoria(
    *,
    usuario,
    accion: str,
    entidad_afectada: str,
    detalle: str,
    id_registro: str = "",
    request=None,
    metadata: dict | None = None,
):
    usuario_valido = (
        usuario
        if (usuario is not None and getattr(usuario, "is_authenticated", False))
        else None
    )
    ip_origen = obtener_ip_cliente(request)

    log = LogAuditoria.objects.create(
        usuario=usuario_valido,
        accion=accion[:100],
        entidad_afectada=entidad_afectada[:100],
        id_registro=str(id_registro)[:64],
        detalle=detalle,
        ip_origen=ip_origen,
    )

    registrar_evento_mongo(
        usuario=usuario,
        accion=accion,
        entidad_afectada=entidad_afectada,
        id_registro=id_registro,
        detalle=detalle,
        metadata=metadata or {},
        ip_address=ip_origen or "",
    )

    return log