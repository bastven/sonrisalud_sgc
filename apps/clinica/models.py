from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from .validators import formatear_rut, validar_rut_chileno


class Tratamiento(models.Model):
    codigo = models.CharField("Código", max_length=20, unique=True, blank=True)
    nombre_general = models.CharField("Nombre general", max_length=120)
    detalle = models.TextField("En qué consiste")
    precio = models.PositiveIntegerField(
        "Precio ($)",
        validators=[MinValueValidator(0)],
        help_text="Valor base en pesos chilenos (CLP).",
    )
    activo = models.BooleanField("Activo", default=True)
    eliminado = models.BooleanField("Eliminado", default=False)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre_general"]
        verbose_name = "Tratamiento"
        verbose_name_plural = "Tratamientos"

    def __str__(self):
        return f"{self.nombre_general} (${self.precio:,})".replace(",", ".")


class Paciente(models.Model):
    CLASIFICACION_CHOICES = [
        ("A", "Tramo A"),
        ("B", "Tramo B"),
        ("C", "Tramo C"),
        ("D", "Tramo D"),
    ]

    id_paciente = models.AutoField(primary_key=True)
    rut = models.CharField(
        max_length=12,
        unique=True,
        validators=[validar_rut_chileno],
        db_index=True,
    )
    nombres = models.CharField(max_length=120)
    apellidos = models.CharField(max_length=120)
    contacto = models.CharField(max_length=120, blank=True, default="")
    email = models.EmailField(max_length=150, blank=True, default="")
    clasificacion_socioeconomica = models.CharField(
        max_length=20,
        choices=CLASIFICACION_CHOICES,
        default="B",
    )
    activo = models.BooleanField(default=True)
    fecha_registro = models.DateTimeField(auto_now_add=True)
    

    class Meta:
        db_table = "paciente"
        ordering = ["apellidos", "nombres"]
        verbose_name = "Paciente"
        verbose_name_plural = "Pacientes"

    def save(self, *args, **kwargs):
        if self.rut:
            self.rut = formatear_rut(self.rut)
        super().save(*args, **kwargs)
        # Garantiza relación 1:1 con FichaClinica desde la admisión
        FichaClinica.objects.get_or_create(paciente=self)

    @property
    def nombre_completo(self):
        return f"{self.nombres} {self.apellidos}".strip()

    def __str__(self):
        return f"{self.nombre_completo} ({self.rut})"


class FichaClinica(models.Model):
    id_ficha = models.AutoField(primary_key=True)
    paciente = models.OneToOneField(
        Paciente,
        on_delete=models.PROTECT,
        related_name="ficha_clinica",
        db_column="id_paciente",
    )
    alergias = models.TextField(blank=True, default="Sin alergias registradas.")
    historial_medico = models.TextField(blank=True, default="")
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ficha_clinica"
        verbose_name = "Ficha clínica"
        verbose_name_plural = "Fichas clínicas"

    def __str__(self):
        return f"Ficha #{self.id_ficha} - {self.paciente.nombre_completo}"


class Cita(models.Model):
    RESERVADA = "Reservada"
    CONFIRMADA = "Confirmada"
    ATENDIDA = "Atendida"
    CANCELADA = "Cancelada"

    ESTADO_CHOICES = [
        (RESERVADA, "Reservada"),
        (CONFIRMADA, "Confirmada"),
        (ATENDIDA, "Atendida"),
        (CANCELADA, "Cancelada"),
    ]

    id_cita = models.AutoField(primary_key=True)
    paciente = models.ForeignKey(
        Paciente,
        on_delete=models.PROTECT,
        related_name="citas",
        db_column="id_paciente",
    )
    odontologo = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="citas_odontologo",
        db_column="id_odontologo",
    )
    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="citas_creadas",
        db_column="creada_por",
        null=True,
        blank=True,
    )
    fecha_hora = models.DateTimeField(db_index=True)
    duracion_minutos = models.PositiveIntegerField(
        default=30,
        validators=[MinValueValidator(10)],
    )
    estado = models.CharField(
        max_length=20,
        choices=ESTADO_CHOICES,
        default=RESERVADA,
        db_index=True,
    )
    motivo = models.CharField(max_length=200, blank=True, default="Consulta general")
    observaciones = models.TextField(blank=True, default="")

    class Meta:
        db_table = "cita"
        ordering = ["fecha_hora"]
        constraints = [
            models.UniqueConstraint(
                fields=["odontologo", "fecha_hora"],
                condition=~models.Q(estado="Cancelada"),
                name="uq_cita_odontologo_fecha_hora_activa",
            )
        ]
        verbose_name = "Cita"
        verbose_name_plural = "Citas"

    @property
    def hora_fin(self):
        return self.fecha_hora + timedelta(minutes=self.duracion_minutos)

    def __str__(self):
        return f"Cita #{self.id_cita} - {self.paciente.nombre_completo} ({self.fecha_hora:%Y-%m-%d %H:%M})"


class Procedimiento(models.Model):
    id_procedimiento = models.AutoField(primary_key=True)
    codigo = models.CharField(max_length=20, unique=True, blank=True, default="")
    nombre = models.CharField(max_length=150)
    arancel_base = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = "procedimiento"
        ordering = ["nombre"]
        verbose_name = "Procedimiento"
        verbose_name_plural = "Procedimientos"

    def __str__(self):
        return f"{self.nombre} (${self.arancel_base})"


class Atencion(models.Model):
    id_atencion = models.AutoField(primary_key=True)
    cita = models.OneToOneField(
        Cita,
        on_delete=models.PROTECT,
        related_name="atencion",
        db_column="id_cita",
    )
    ficha = models.ForeignKey(
        FichaClinica,
        on_delete=models.PROTECT,
        related_name="atenciones",
        db_column="id_ficha",
    )
    odontologo = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="atenciones_realizadas",
        db_column="id_odontologo",
    )
    diagnostico = models.TextField()
    plan_tratamiento = models.TextField()
    observaciones = models.TextField(blank=True, default="")
    presupuesto_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    fecha = models.DateField(auto_now_add=True)

    class Meta:
        db_table = "atencion"
        ordering = ["-fecha", "-id_atencion"]
        verbose_name = "Atención clínica"
        verbose_name_plural = "Atenciones clínicas"

    def recalcular_presupuesto(self):
        total = Decimal("0.00")
        for detalle in self.detalles.all():
            total += detalle.subtotal
        self.presupuesto_total = total
        self.save(update_fields=["presupuesto_total"])
        return self.presupuesto_total

    def __str__(self):
        return f"Atención #{self.id_atencion} - {self.ficha.paciente.nombre_completo}"


class DetalleAtencion(models.Model):
    id_detalle = models.AutoField(primary_key=True)
    atencion = models.ForeignKey(
        Atencion,
        on_delete=models.CASCADE,
        related_name="detalles",
        db_column="id_atencion",
    )
    procedimiento = models.ForeignKey(
        Procedimiento,
        on_delete=models.PROTECT,
        related_name="detalles_atencion",
        db_column="id_procedimiento",
    )
    cantidad = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    arancel_aplicado = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    class Meta:
        db_table = "detalle_atencion"
        verbose_name = "Detalle de atención"
        verbose_name_plural = "Detalles de atención"

    @property
    def subtotal(self):
        return Decimal(self.cantidad) * self.arancel_aplicado

    def __str__(self):
        return f"{self.procedimiento.nombre} x{self.cantidad}"

class FacturaClinica(models.Model):
    PENDIENTE = "Pendiente"
    PAGADA = "Pagada"
    ANULADA = "Anulada"

    ESTADO_CHOICES = [
        (PENDIENTE, "Pendiente"),
        (PAGADA, "Pagada"),
        (ANULADA, "Anulada"),
    ]

    METODO_PAGO_CHOICES = [
        ("Efectivo", "Efectivo"),
        ("Debito", "Débito"),
        ("Credito", "Crédito"),
        ("Transferencia", "Transferencia"),
    ]

    id_factura = models.AutoField(primary_key=True)
    atencion = models.OneToOneField(
        Atencion,
        on_delete=models.PROTECT,
        related_name="factura",
        db_column="id_atencion",
    )
    folio = models.CharField(max_length=30, unique=True)
    monto_bruto = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    monto_subsidio = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    monto_a_pagar = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    metodo_pago = models.CharField(
        max_length=20,
        choices=METODO_PAGO_CHOICES,
        default="Efectivo",
    )
    estado = models.CharField(
        max_length=20,
        choices=ESTADO_CHOICES,
        default=PENDIENTE,
        db_index=True,
    )
    emitida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="facturas_emitidas",
        null=True,
        blank=True,
    )
    cobrada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="facturas_cobradas",
        null=True,
        blank=True,
    )
    fecha_emision = models.DateTimeField(auto_now_add=True)
    fecha_pago = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "factura_clinica"
        ordering = ["-fecha_emision", "-id_factura"]
        verbose_name = "Factura clínica"
        verbose_name_plural = "Facturas clínicas"

    def __str__(self):
        return f"Factura {self.folio} - {self.estado} (${self.monto_a_pagar})"

class BoletaClinica(models.Model):
    PAGADO = "Pagado"
    PENDIENTE_POST_TRATAMIENTO = "Paga despues"

    ESTADO_PAGO_CHOICES = [
        (PAGADO, "Pagado"),
        (PENDIENTE_POST_TRATAMIENTO, "Paga después del tratamiento"),
    ]

    EFECTIVO = "Efectivo"
    TARJETA = "Tarjeta"

    MEDIO_PAGO_CHOICES = [
        (EFECTIVO, "Efectivo"),
        (TARJETA, "Tarjeta"),
    ]

    id_boleta = models.AutoField(primary_key=True)
    folio = models.CharField(max_length=30, unique=True, db_index=True)
    cita = models.OneToOneField(
        Cita,
        on_delete=models.PROTECT,
        related_name="boleta",
        db_column="id_cita",
    )
    atencion = models.OneToOneField(
        Atencion,
        on_delete=models.PROTECT,
        related_name="boleta",
        db_column="id_atencion",
    )
    monto_bruto = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    porcentaje_subsidio = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    monto_subsidio = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    monto_total_pagar = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    estado_pago = models.CharField(
        max_length=20,
        choices=ESTADO_PAGO_CHOICES,
        default=PAGADO,
        db_index=True,
    )
    medio_pago = models.CharField(
        max_length=20,
        choices=MEDIO_PAGO_CHOICES,
        default=EFECTIVO,
    )
    observaciones_caja = models.CharField(max_length=255, blank=True, default="")
    emitida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="boletas_emitidas",
        null=True,
        blank=True,
    )
    fecha_emision = models.DateTimeField(auto_now_add=True, db_index=True)
    fecha_pago = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "boleta_clinica"
        ordering = ["-fecha_emision", "-id_boleta"]
        verbose_name = "Boleta clínica"
        verbose_name_plural = "Boletas clínicas"

    def __str__(self):
        return f"Boleta {self.folio} - {self.cita.paciente.nombre_completo} (${self.monto_total_pagar:,.0f})"

