from django.conf import settings
from django.utils import timezone
from pymongo import MongoClient
from pymongo.errors import PyMongoError

_client = None


def _get_collection():
    global _client
    if not getattr(settings, "MONGO_AUDITORIA_ENABLED", False):
        return None
    try:
        if _client is None:
            _client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=1500)
        db = _client[settings.MONGO_DB_NAME]
        return db["eventos_auditoria"]
    except PyMongoError:
        return None


def registrar_evento_mongo(
    *,
    usuario,
    accion: str,
    entidad_afectada: str,
    id_registro: str = "",
    detalle: str = "",
    metadata: dict | None = None,
    ip_address: str = "",
):
    col = _get_collection()
    if col is None:
        return False

    documento = {
        "fecha_hora": timezone.now().isoformat(),
        "accion": accion,
        "entidad_afectada": entidad_afectada,
        "id_registro": str(id_registro or ""),
        "detalle": detalle,
        "metadata": metadata or {},
        "ip_address": ip_address or "",
        "usuario": {
            "id": getattr(usuario, "id_usuario", getattr(usuario, "pk", None)),
            "username": getattr(usuario, "username", None),
            "rol": getattr(usuario, "nombre_rol", None),
        }
        if usuario and getattr(usuario, "is_authenticated", False)
        else None,
    }

    try:
        col.insert_one(documento)
        return True
    except PyMongoError:
        return False