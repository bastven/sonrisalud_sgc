from decimal import Decimal
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from apps.clinica.models import Atencion


class Subvencion(models.Model):
    id_subvencion = models.AutoField(primary_key=True)
    atencion = models.OneToOneField(
        Atencion,
        on_delete=models.PROTECT,
        related_name="subvencion",
        db_column="id_atencion",
    )
    calculado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="subvenciones_calculadas",
        db_column="calculado_por",
        null=True,
        blank=True,
    )
    tramo = models.CharField(max_length=20, db_index=True)
    porcentaje_subsidio = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00")), MaxValueValidator(Decimal("100.00"))],
    )
    monto_arancel = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    monto_subsidiado = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    copago = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    version_escala = models.CharField(max_length=50)
    fecha_calculo = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "subvencion"
        ordering = ["-fecha_calculo", "-id_subvencion"]
        verbose_name = "Subvención"
        verbose_name_plural = "Subvenciones"

    def __str__(self):
        return f"Liquidación #{self.id_subvencion} - Tramo {self.tramo} (Copago ${self.copago})"