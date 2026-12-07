from django.conf import settings
from django.db import models


class LogAuditoria(models.Model):
    id_log = models.AutoField(primary_key=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="logs_auditoria",
        null=True,
        blank=True,
    )
    fecha_hora = models.DateTimeField(auto_now_add=True, db_index=True)
    accion = models.CharField(max_length=100)
    entidad_afectada = models.CharField(max_length=100)
    id_registro = models.CharField(max_length=64, blank=True, default="")
    detalle = models.TextField()
    ip_origen = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = "log_auditoria"
        ordering = ["-fecha_hora", "-id_log"]
        verbose_name = "Log de auditoría"
        verbose_name_plural = "Logs de auditoría"

    def save(self, *args, **kwargs):
        if self.pk is not None and LogAuditoria.objects.filter(pk=self.pk).exists():
            raise PermissionError("Los registros de LogAuditoria son inalterables.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Los registros de LogAuditoria no pueden eliminarse.")

    def __str__(self):
        return f"[{self.fecha_hora:%Y-%m-%d %H:%M}] {self.accion} - {self.entidad_afectada}"