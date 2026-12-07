from django.core.management.base import BaseCommand
from django.utils import timezone
from apps.auditoria.models import LogAuditoria
from apps.auditoria.mongo_client import _get_collection


class Command(BaseCommand):
    help = "Traspasa los registros existentes de LogAuditoria (SQLite) hacia MongoDB."

    def handle(self, *args, **options):
        col = _get_collection()
        if col is None:
            self.stderr.write(
                self.style.ERROR(
                    "No se pudo conectar a MongoDB o MONGO_AUDITORIA_ENABLED está desactivado."
                )
            )
            return

        logs = LogAuditoria.objects.select_related("usuario").order_by("pk")
        total = logs.count()
        insertados = 0
        omitidos = 0

        for log in logs:
            sqlite_id = log.pk

            # Evita duplicar si ya se migró este registro anteriormente
            if col.find_one({"metadata.sqlite_log_id": sqlite_id}):
                omitidos += 1
                continue

            fecha_raw = (
                getattr(log, "fecha_hora", None)
                or getattr(log, "fecha_creacion", None)
                or getattr(log, "created_at", None)
                or getattr(log, "fecha", None)
            )
            if fecha_raw and hasattr(fecha_raw, "isoformat"):
                fecha_iso = fecha_raw.isoformat()
            else:
                fecha_iso = timezone.now().isoformat()

            usuario_obj = getattr(log, "usuario", None)
            usuario_doc = (
                {
                    "id": getattr(usuario_obj, "id_usuario", getattr(usuario_obj, "pk", None)),
                    "username": getattr(usuario_obj, "username", None),
                    "rol": getattr(usuario_obj, "nombre_rol", None),
                }
                if usuario_obj is not None
                else None
            )

            documento = {
                "fecha_hora": fecha_iso,
                "accion": getattr(log, "accion", ""),
                "entidad_afectada": getattr(log, "entidad_afectada", ""),
                "id_registro": str(getattr(log, "id_registro", "") or ""),
                "detalle": getattr(log, "detalle", ""),
                "metadata": {
                    "migrado_desde_sqlite": True,
                    "sqlite_log_id": sqlite_id,
                },
                "ip_address": getattr(log, "ip_origen", "") or "",
                "usuario": usuario_doc,
            }

            col.insert_one(documento)
            insertados += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Proceso terminado. Total SQLite: {total} | Insertados en MongoDB: {insertados} | Ya existentes (omitidos): {omitidos}"
            )
        )