import hashlib
import json
import os
import tempfile
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from apps.auditoria.services import registrar_evento_auditoria
from apps.clinica.models import Atencion, Cita
from .models import Subvencion


def obtener_ruta_escala() -> Path:
    return Path(getattr(settings, "SERPSALUD_JSON_PATH", Path(settings.BASE_DIR) / "data" / "serpsalud_escala.json"))


def validar_estructura_escala(data: dict, verificar_vigencia: bool = True) -> dict:
    if not isinstance(data, dict):
        raise ValidationError("El archivo de escala SERPSALUD tiene un formato inválido.")

    version = str(data.get("version", "")).strip()
    if not version:
        raise ValidationError("La escala SERPSALUD no especifica versión.")

    vigente_desde_str = data.get("vigente_desde")
    vigente_hasta_str = data.get("vigente_hasta")
    try:
        vigente_desde = date.fromisoformat(str(vigente_desde_str))
        vigente_hasta = date.fromisoformat(str(vigente_hasta_str))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Las fechas de vigencia de la escala SERPSALUD son inválidas.") from exc

    if vigente_desde > vigente_hasta:
        raise ValidationError("El rango de fechas de vigencia de la escala es inconsistente.")

    if verificar_vigencia:
        hoy = date.today()
        if not (vigente_desde <= hoy <= vigente_hasta):
            raise ValidationError("La escala SERPSALUD no se encuentra vigente para la fecha actual.")

    tramos = data.get("tramos")
    if not isinstance(tramos, list) or len(tramos) == 0:
        raise ValidationError("La escala SERPSALUD no contiene tramos configurados.")

    clasificaciones_vistas = set()
    for tramo in tramos:
        if not isinstance(tramo, dict):
            raise ValidationError("Estructura de tramo inválida en la escala SERPSALUD.")
        clasif = str(tramo.get("clasificacion_paciente", "")).strip().upper()
        if not clasif:
            raise ValidationError("Un tramo no define clasificacion_paciente.")
        if clasif in clasificaciones_vistas:
            raise ValidationError(f"Tramo duplicado en la escala SERPSALUD: {clasif}.")
        clasificaciones_vistas.add(clasif)

        try:
            porcentaje = Decimal(str(tramo.get("porcentaje_subsidio")))
        except Exception as exc:
            raise ValidationError("Porcentaje de subsidio no numérico en escala SERPSALUD.") from exc

        if porcentaje < Decimal("0") or porcentaje > Decimal("100"):
            raise ValidationError("Porcentaje de subsidio fuera del rango permitido (0 a 100).")

    return data


def leer_escala_vigente(usuario_actor=None, request=None) -> dict:
    ruta = obtener_ruta_escala()
    try:
        if not ruta.exists():
            raise ValidationError("La escala de subvenciones SERPSALUD no está disponible.")
        contenido = ruta.read_text(encoding="utf-8")
        data = json.loads(contenido)
        return validar_estructura_escala(data, verificar_vigencia=True)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        mensaje = exc.messages[0] if isinstance(exc, ValidationError) else "Error al leer escala SERPSALUD."
        registrar_evento_auditoria(
            usuario=usuario_actor,
            accion="ERROR_ESCALA_SERPSALUD",
            entidad_afectada="EscalaJSON",
            detalle=f"Fallo controlado leyendo escala SERPSALUD: {mensaje}",
            request=request,
        )
        raise ValidationError("Escala SERPSALUD no disponible o inválida.") from exc


def previsualizar_calculo_subvencion(*, atencion: Atencion, usuario_actor=None, request=None) -> dict:
    escala = leer_escala_vigente(usuario_actor=usuario_actor, request=request)
    paciente = atencion.ficha.paciente
    clasificacion = str(paciente.clasificacion_socioeconomica).strip().upper()

    tramo_encontrado = None
    for tramo in escala["tramos"]:
        if str(tramo.get("clasificacion_paciente", "")).strip().upper() == clasificacion:
            tramo_encontrado = tramo
            break

    if not tramo_encontrado:
        registrar_evento_auditoria(
            usuario=usuario_actor,
            accion="TRAMO_NO_ENCONTRADO",
            entidad_afectada="Subvencion",
            id_registro=str(atencion.id_atencion),
            detalle=f"No existe tramo aplicable para clasificación '{clasificacion}' del paciente {paciente.rut}",
            request=request,
        )
        raise ValidationError("No existe un tramo aplicable en la escala vigente para este paciente.")

    monto_arancel = Decimal(atencion.presupuesto_total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    porcentaje = Decimal(str(tramo_encontrado["porcentaje_subsidio"])).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    monto_subsidiado = (monto_arancel * porcentaje / Decimal("100")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    copago = (monto_arancel - monto_subsidiado).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    resultado = {
        "id_atencion": atencion.id_atencion,
        "paciente_rut": paciente.rut,
        "paciente_nombre": paciente.nombre_completo,
        "tramo": tramo_encontrado.get("codigo", clasificacion),
        "nombre_tramo": tramo_encontrado.get("nombre", f"Tramo {clasificacion}"),
        "porcentaje_subsidio": porcentaje,
        "monto_arancel": monto_arancel,
        "monto_subsidiado": monto_subsidiado,
        "copago": copago,
        "version_escala": str(escala["version"]),
    }

    registrar_evento_auditoria(
        usuario=usuario_actor,
        accion="SIMULAR_SUBVENCION",
        entidad_afectada="Subvencion",
        id_registro=str(atencion.id_atencion),
        detalle=(
            f"Cálculo SERPSALUD (v{resultado['version_escala']}) para atención #{atencion.id_atencion}: "
            f"Tramo {resultado['tramo']} ({porcentaje}%), Arancel ${monto_arancel}, Copago ${copago}"
        ),
        request=request,
    )
    return resultado


@transaction.atomic
def confirmar_liquidacion_subvencion(*, atencion: Atencion, usuario_actor=None, request=None) -> Subvencion:
    atencion_bloqueada = Atencion.objects.select_for_update().select_related("cita", "ficha__paciente").get(
        pk=atencion.pk
    )

    if hasattr(atencion_bloqueada, "subvencion"):
        raise ValidationError("Esta atención ya posee una liquidación confirmada.")

    calculo = previsualizar_calculo_subvencion(
        atencion=atencion_bloqueada,
        usuario_actor=usuario_actor,
        request=request,
    )

    subvencion = Subvencion.objects.create(
        atencion=atencion_bloqueada,
        calculado_por=usuario_actor if getattr(usuario_actor, "is_authenticated", False) else None,
        tramo=calculo["tramo"],
        porcentaje_subsidio=calculo["porcentaje_subsidio"],
        monto_arancel=calculo["monto_arancel"],
        monto_subsidiado=calculo["monto_subsidiado"],
        copago=calculo["copago"],
        version_escala=calculo["version_escala"],
    )

    # La cita asociada pasa a Atendida al confirmar la liquidación (Actividad 2.3)
    cita = atencion_bloqueada.cita
    if cita.estado != Cita.ATENDIDA:
        cita.estado = Cita.ATENDIDA
        cita.save(update_fields=["estado"])

    registrar_evento_auditoria(
        usuario=usuario_actor,
        accion="CONFIRMAR_LIQUIDACION",
        entidad_afectada="Subvencion",
        id_registro=str(subvencion.id_subvencion),
        detalle=(
            f"Liquidación #{subvencion.id_subvencion} confirmada para atención #{atencion_bloqueada.id_atencion}. "
            f"Tramo {subvencion.tramo}, Subsidio ${subvencion.monto_subsidiado}, Copago ${subvencion.copago} "
            f"(Escala {subvencion.version_escala})"
        ),
        request=request,
    )
    return subvencion


def actualizar_escala_json_atomica(*, archivo_subido, usuario_actor=None, request=None) -> dict:
    """Valida y reemplaza atómicamente el archivo JSON de escala SERPSALUD (RF-09)."""
    try:
        contenido_bytes = archivo_subido.read()
        contenido_texto = contenido_bytes.decode("utf-8")
        data = json.loads(contenido_texto)
        validar_estructura_escala(data, verificar_vigencia=False)
    except Exception as exc:
        mensaje = exc.messages[0] if isinstance(exc, ValidationError) else "Archivo JSON inválido."
        registrar_evento_auditoria(
            usuario=usuario_actor,
            accion="CARGA_JSON_RECHAZADA",
            entidad_afectada="EscalaJSON",
            detalle=f"Carga de escala rechazada: {mensaje}",
            request=request,
        )
        raise ValidationError(mensaje) from exc

    ruta_destino = obtener_ruta_escala()
    ruta_destino.parent.mkdir(parents=True, exist_ok=True)
    sha256 = hashlib.sha256(contenido_bytes).hexdigest()

    fd, ruta_temporal = tempfile.mkstemp(dir=str(ruta_destino.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            tmp_file.write(json.dumps(data, ensure_ascii=False, indent=2))
        os.replace(ruta_temporal, ruta_destino)
    finally:
        if os.path.exists(ruta_temporal):
            os.remove(ruta_temporal)

    registrar_evento_auditoria(
        usuario=usuario_actor,
        accion="ACTUALIZAR_ESCALA_JSON",
        entidad_afectada="EscalaJSON",
        detalle=f"Nueva escala SERPSALUD cargada: versión {data['version']} (SHA-256: {sha256[:16]}...)",
        request=request,
    )
    return data