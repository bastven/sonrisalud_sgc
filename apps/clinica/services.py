from datetime import datetime, timedelta
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from apps.auditoria.services import registrar_evento_auditoria
from .models import Cita
from django.utils import timezone

def _normalizar_inicio_fin(fecha_hora, duracion_minutos: int):
    if isinstance(fecha_hora, datetime):
        inicio = fecha_hora
    else:
        raise ValidationError("La fecha y hora de la cita no son válidas.")
    if duracion_minutos <= 0:
        raise ValidationError("La duración de la cita debe ser mayor a cero.")
    fin = inicio + timedelta(minutes=duracion_minutos)
    return inicio, fin


@transaction.atomic
def crear_cita_sin_traslape(
    *,
    paciente,
    odontologo,
    fecha_hora,
    duracion_minutos: int = 30,
    motivo: str = "Consulta general",
    observaciones: str = "",
    usuario_actor=None,
    request=None,
):
    inicio, fin = _normalizar_inicio_fin(fecha_hora, duracion_minutos)

    # Bloquea citas activas del odontólogo en el rango cercano para evitar condiciones de carrera
    citas_activas = (
        Cita.objects.select_for_update()
        .filter(odontologo=odontologo)
        .exclude(estado=Cita.CANCELADA)
        .filter(
            fecha_hora__gte=inicio - timedelta(hours=4),
            fecha_hora__lte=fin + timedelta(hours=4),
        )
    )

    for cita_existente in citas_activas:
        existente_inicio = cita_existente.fecha_hora
        existente_fin = cita_existente.hora_fin
        # Traslape de intervalos semiabiertos [inicio, fin)
        if inicio < existente_fin and fin > existente_inicio:
            registrar_evento_auditoria(
                usuario=usuario_actor,
                accion="TRASLAPE_CITA_BLOQUEADO",
                entidad_afectada="Cita",
                detalle=(
                    f"Intento de cita superpuesta para odontólogo ID {odontologo.pk} "
                    f"entre {inicio:%Y-%m-%d %H:%M} y {fin:%H:%M}"
                ),
                request=request,
            )
            raise ValidationError(
                "El odontólogo ya posee una cita activa en ese bloque horario."
            )

    try:
        cita = Cita.objects.create(
            paciente=paciente,
            odontologo=odontologo,
            creada_por=usuario_actor if getattr(usuario_actor, "is_authenticated", False) else None,
            fecha_hora=inicio,
            duracion_minutos=duracion_minutos,
            estado=Cita.RESERVADA,
            motivo=motivo,
            observaciones=observaciones,
        )
    except IntegrityError as exc:
        raise ValidationError("Ya existe una cita registrada para ese profesional y horario.") from exc

    registrar_evento_auditoria(
        usuario=usuario_actor,
        accion="CREAR_CITA",
        entidad_afectada="Cita",
        id_registro=str(cita.id_cita),
        detalle=(
            f"Cita reservada para paciente {paciente.rut} con odontólogo ID {odontologo.pk} "
            f"el {inicio:%Y-%m-%d %H:%M}"
        ),
        request=request,
    )
    return cita


@transaction.atomic
def cambiar_estado_cita(*, cita: Cita, nuevo_estado: str, usuario_actor=None, request=None):
    estados_validos = {choice[0] for choice in Cita.ESTADO_CHOICES}
    if nuevo_estado not in estados_validos:
        raise ValidationError("Estado de cita no permitido.")

    cita_bloqueada = Cita.objects.select_for_update().get(pk=cita.pk)
    estado_anterior = cita_bloqueada.estado
    cita_bloqueada.estado = nuevo_estado
    cita_bloqueada.save(update_fields=["estado"])

    registrar_evento_auditoria(
        usuario=usuario_actor,
        accion="CAMBIAR_ESTADO_CITA",
        entidad_afectada="Cita",
        id_registro=str(cita_bloqueada.id_cita),
        detalle=f"Estado de cita #{cita_bloqueada.id_cita}: {estado_anterior} -> {nuevo_estado}",
        request=request,
    )
    return cita_bloqueada

@transaction.atomic
def reprogramar_cita(
    *,
    cita: Cita,
    nueva_fecha_hora,
    nueva_duracion_minutos: int | None = None,
    motivo: str | None = None,
    observaciones: str | None = None,
    usuario_actor=None,
    request=None,
):
    cita_bloqueada = Cita.objects.select_for_update().select_related("paciente", "odontologo").get(pk=cita.pk)

    if cita_bloqueada.estado in (Cita.ATENDIDA, Cita.CANCELADA):
        raise ValidationError(
            f"No se puede reprogramar una cita en estado '{cita_bloqueada.estado}'."
        )

    if isinstance(nueva_fecha_hora, datetime) and timezone.is_naive(nueva_fecha_hora):
        nueva_fecha_hora = timezone.make_aware(nueva_fecha_hora, timezone.get_current_timezone())

    duracion = nueva_duracion_minutos if nueva_duracion_minutos is not None else cita_bloqueada.duracion_minutos
    inicio, fin = _normalizar_inicio_fin(nueva_fecha_hora, duracion)

    citas_activas = (
        Cita.objects.select_for_update()
        .filter(odontologo=cita_bloqueada.odontologo)
        .exclude(pk=cita_bloqueada.pk)
        .exclude(estado=Cita.CANCELADA)
        .filter(
            fecha_hora__gte=inicio - timedelta(hours=4),
            fecha_hora__lte=fin + timedelta(hours=4),
        )
    )

    for cita_existente in citas_activas:
        if inicio < cita_existente.hora_fin and fin > cita_existente.fecha_hora:
            registrar_evento_auditoria(
                usuario=usuario_actor,
                accion="REPROGRAMAR_CITA_TRASLAPE",
                entidad_afectada="Cita",
                id_registro=str(cita_bloqueada.id_cita),
                detalle=(
                    f"Intento de reprogramar cita #{cita_bloqueada.id_cita} a "
                    f"{inicio:%Y-%m-%d %H:%M} con traslape para odontólogo ID {cita_bloqueada.odontologo_id}"
                ),
                request=request,
            )
            raise ValidationError(
                "El odontólogo ya posee una cita activa en ese nuevo bloque horario."
            )

    fecha_anterior = cita_bloqueada.fecha_hora
    duracion_anterior = cita_bloqueada.duracion_minutos

    cita_bloqueada.fecha_hora = inicio
    cita_bloqueada.duracion_minutos = duracion
    if motivo is not None and motivo.strip():
        cita_bloqueada.motivo = motivo.strip()
    if observaciones is not None:
        cita_bloqueada.observaciones = observaciones.strip()

    try:
        cita_bloqueada.save(update_fields=["fecha_hora", "duracion_minutos", "motivo", "observaciones"])
    except IntegrityError as exc:
        raise ValidationError("El odontólogo ya tiene una cita registrada en esa fecha y hora.") from exc

    registrar_evento_auditoria(
        usuario=usuario_actor,
        accion="REPROGRAMAR_CITA",
        entidad_afectada="Cita",
        id_registro=str(cita_bloqueada.id_cita),
        detalle=(
            f"Cita #{cita_bloqueada.id_cita} ({cita_bloqueada.paciente.rut}) reprogramada de "
            f"{fecha_anterior:%Y-%m-%d %H:%M} ({duracion_anterior}m) a "
            f"{inicio:%Y-%m-%d %H:%M} ({duracion}m)"
        ),
        request=request,
    )
    return cita_bloqueada