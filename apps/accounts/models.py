from datetime import timedelta
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone
from apps.clinica.validators import formatear_rut, validar_rut_chileno



class Rol(models.Model):
    ODONTOLOGO = "Odontologo"
    RECEPCIONISTA = "Recepcionista"
    ADMIN = "Admin"
    AUDITOR = "Auditor"

    NOMBRES_CHOICES = [
        (ODONTOLOGO, "Odontólogo"),
        (RECEPCIONISTA, "Recepcionista"),
        (ADMIN, "Administrador"),
        (AUDITOR, "Auditor SERPSALUD"),
    ]

    id_rol = models.AutoField(primary_key=True)
    nombre = models.CharField(max_length=50, unique=True, choices=NOMBRES_CHOICES)
    descripcion = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "rol"
        verbose_name = "Rol"
        verbose_name_plural = "Roles"

    def __str__(self):
        return self.get_nombre_display()


class UsuarioManager(BaseUserManager):
    def create_user(self, username, password=None, rol=None, **extra_fields):
        if not username:
            raise ValueError("El nombre de usuario es obligatorio.")
        username = username.strip().lower()
        user = self.model(username=username, rol=rol, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("activo", True)
        rol_admin, _ = Rol.objects.get_or_create(
            nombre=Rol.ADMIN,
            defaults={"descripcion": "Administrador general del sistema"},
        )
        return self.create_user(username=username, password=password, rol=rol_admin, **extra_fields)


class Usuario(AbstractBaseUser, PermissionsMixin):
    eliminado = models.BooleanField(default=False, db_index=True)
    id_usuario = models.AutoField(primary_key=True)
    rol = models.ForeignKey(
        Rol,
        on_delete=models.PROTECT,
        related_name="usuarios",
        db_column="id_rol",
        null=True,
        blank=True,
    )
    rut = models.CharField(
        max_length=12,
        blank=True,
        default="",
        validators=[validar_rut_chileno],
    )
    username = models.CharField(max_length=150, unique=True)
    nombre_completo = models.CharField(max_length=150, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    imagen_perfil = models.ImageField(
        upload_to="perfiles/",
        blank=True,
        null=True,
    )
    activo = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    # Control de bloqueo temporal (5 intentos fallidos -> 15 minutos, Actividad 5.4)
    intentos_fallidos = models.PositiveSmallIntegerField(default=0)
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    objects = UsuarioManager()

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = []

    class Meta:
        db_table = "usuario"
        verbose_name = "Usuario"
        verbose_name_plural = "Usuarios"

    @property
    def is_active(self):
        return self.activo

    @is_active.setter
    def is_active(self, value):
        self.activo = bool(value)

    @property
    def nombre_rol(self):
        return self.rol.nombre if self.rol else ""

    def esta_bloqueado(self):
        if self.bloqueado_hasta and timezone.now() < self.bloqueado_hasta:
            return True
        return False

    def registrar_intento_fallido(self, max_intentos=5, minutos_bloqueo=15):
        self.intentos_fallidos += 1
        if self.intentos_fallidos >= max_intentos:
            self.bloqueado_hasta = timezone.now() + timedelta(minutes=minutos_bloqueo)
        self.save(update_fields=["intentos_fallidos", "bloqueado_hasta"])

    def reiniciar_intentos(self):
        if self.intentos_fallidos > 0 or self.bloqueado_hasta is not None:
            self.intentos_fallidos = 0
            self.bloqueado_hasta = None
            self.save(update_fields=["intentos_fallidos", "bloqueado_hasta"])

    def save(self, *args, **kwargs):
        if self.rut:
            self.rut = formatear_rut(self.rut)
        super().save(*args, **kwargs)

    def __str__(self):
        etiqueta = self.nombre_completo or self.username
        return f"{etiqueta} ({self.nombre_rol or 'Sin rol'})"