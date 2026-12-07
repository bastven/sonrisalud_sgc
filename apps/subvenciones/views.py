import io
from datetime import datetime
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.models import Rol
from apps.accounts.permissions import EsRecepcionistaOAdmin, rol_requerido
from apps.auditoria.services import registrar_evento_auditoria
from apps.clinica.models import Atencion, Paciente
from apps.clinica.validators import formatear_rut, limpiar_rut
from .engine import (
    actualizar_escala_json_atomica,
    confirmar_liquidacion_subvencion,
    leer_escala_vigente,
    previsualizar_calculo_subvencion,
)
from .models import Subvencion
from .serializers import CalcularSubvencionInputSerializer, SubvencionSerializer


@rol_requerido(Rol.RECEPCIONISTA, Rol.ADMIN)
def calcular_subvencion_view(request):
    rut_busqueda = request.GET.get("rut", "").strip() or request.POST.get("rut", "").strip()
    paciente = None
    atenciones = []
    atencion_seleccionada = None
    calculo_preview = None
    error_escala = None

    try:
        escala_actual = leer_escala_vigente()
    except ValidationError as exc:
        escala_actual = None
        error_escala = " ".join(exc.messages)

    if rut_busqueda:
        paciente = Paciente.objects.filter(rut=formatear_rut(rut_busqueda), activo=True).first()
        if paciente:
            atenciones = (
                Atencion.objects.filter(ficha__paciente=paciente)
                .select_related("cita", "odontologo")
                .prefetch_related("detalles__procedimiento")
                .order_by("-id_atencion")
            )
        else:
            messages.warning(request, "No se encontró un paciente activo con el RUT ingresado.")

    id_atencion = request.GET.get("atencion") or request.POST.get("id_atencion")
    if id_atencion and paciente:
        atencion_seleccionada = get_object_or_404(Atencion, id_atencion=id_atencion, ficha__paciente=paciente)

    if request.method == "POST" and atencion_seleccionada:
        accion = request.POST.get("accion")
        try:
            if accion == "simular":
                calculo_preview = previsualizar_calculo_subvencion(
                    atencion=atencion_seleccionada,
                    usuario_actor=request.user,
                    request=request,
                )
            elif accion == "confirmar":
                subvencion = confirmar_liquidacion_subvencion(
                    atencion=atencion_seleccionada,
                    usuario_actor=request.user,
                    request=request,
                )
                messages.success(
                    request,
                    f"Liquidación #{subvencion.id_subvencion} confirmada. Copago a cobrar: ${subvencion.copago:,.0f}",
                )
                return redirect(f"{request.path}?rut={paciente.rut}&atencion={atencion_seleccionada.id_atencion}")
        except ValidationError as exc:
            error_escala = " ".join(exc.messages)

    liquidacion_existente = None
    if atencion_seleccionada and hasattr(atencion_seleccionada, "subvencion"):
        liquidacion_existente = atencion_seleccionada.subvencion

    return render(
        request,
        "subvenciones/calcular.html",
        {
            "rut_busqueda": rut_busqueda,
            "paciente": paciente,
            "atenciones": atenciones,
            "atencion_seleccionada": atencion_seleccionada,
            "calculo_preview": calculo_preview,
            "liquidacion_existente": liquidacion_existente,
            "escala_actual": escala_actual,
            "error_escala": error_escala,
        },
    )


@rol_requerido(Rol.ADMIN)
def configurar_escala_view(request):
    escala_actual = None
    error_escala = None
    try:
        escala_actual = leer_escala_vigente()
    except ValidationError as exc:
        error_escala = " ".join(exc.messages)

    if request.method == "POST" and request.FILES.get("archivo_json"):
        try:
            nueva = actualizar_escala_json_atomica(
                archivo_subido=request.FILES["archivo_json"],
                usuario_actor=request.user,
                request=request,
            )
            messages.success(request, f"Escala SERPSALUD versión {nueva['version']} cargada correctamente.")
            return redirect("configurar_escala")
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))

    return render(
        request,
        "subvenciones/configurar_escala.html",
        {"escala_actual": escala_actual, "error_escala": error_escala},
    )


def _filtrar_subvenciones(request):
    qs = Subvencion.objects.select_related("atencion__ficha__paciente", "calculado_por").all()
    fecha_inicio = request.GET.get("fecha_inicio", "").strip()
    fecha_fin = request.GET.get("fecha_fin", "").strip()
    tramo = request.GET.get("tramo", "").strip().upper()

    if fecha_inicio:
        qs = qs.filter(fecha_calculo__date__gte=fecha_inicio)
    if fecha_fin:
        qs = qs.filter(fecha_calculo__date__lte=fecha_fin)
    if tramo:
        qs = qs.filter(tramo=tramo)

    return qs, fecha_inicio, fecha_fin, tramo


@rol_requerido(Rol.ADMIN, Rol.AUDITOR)
def reportes_subvencion_view(request):
    subvenciones, fecha_inicio, fecha_fin, tramo = _filtrar_subvenciones(request)
    totales = subvenciones.aggregate(
        total_arancel=Sum("monto_arancel"),
        total_subsidiado=Sum("monto_subsidiado"),
        total_copago=Sum("copago"),
    )
    return render(
        request,
        "subvenciones/reportes.html",
        {
            "subvenciones": subvenciones,
            "totales": totales,
            "fecha_inicio": fecha_inicio,
            "fecha_fin": fecha_fin,
            "tramo_seleccionado": tramo,
        },
    )


@rol_requerido(Rol.ADMIN, Rol.AUDITOR)
def exportar_reporte_json_view(request):
    subvenciones, fecha_inicio, fecha_fin, tramo = _filtrar_subvenciones(request)
    registros = [
        {
            "id_liquidacion": s.id_subvencion,
            "id_atencion": s.atencion_id,
            "paciente_rut": s.atencion.ficha.paciente.rut,
            "paciente_nombre": s.atencion.ficha.paciente.nombre_completo,
            "tramo": s.tramo,
            "porcentaje_subsidio": float(s.porcentaje_subsidio),
            "monto_arancel": float(s.monto_arancel),
            "monto_subsidiado": float(s.monto_subsidiado),
            "copago": float(s.copago),
            "version_escala": s.version_escala,
            "fecha_calculo": s.fecha_calculo.isoformat(),
        }
        for s in subvenciones
    ]

    registrar_evento_auditoria(
        usuario=request.user,
        accion="EXPORTAR_REPORTE_JSON",
        entidad_afectada="Subvencion",
        detalle=f"Exportación JSON de {len(registros)} liquidaciones (tramo={tramo or 'TODOS'})",
        request=request,
    )

    payload = {
        "sistema": "Sonrisalud SGC - SERPSALUD",
        "generado_en": datetime.now().isoformat(),
        "filtros": {"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin, "tramo": tramo or "TODOS"},
        "total_registros": len(registros),
        "liquidaciones": registros,
    }
    response = JsonResponse(payload, json_dumps_params={"ensure_ascii": False, "indent": 2})
    response["Content-Disposition"] = 'attachment; filename="reporte_serpsalud.json"'
    return response


@rol_requerido(Rol.ADMIN, Rol.AUDITOR)
def exportar_reporte_pdf_view(request):
    subvenciones, fecha_inicio, fecha_fin, tramo = _filtrar_subvenciones(request)

    registrar_evento_auditoria(
        usuario=request.user,
        accion="EXPORTAR_REPORTE_PDF",
        entidad_afectada="Subvencion",
        detalle=f"Exportación PDF de {subvenciones.count()} liquidaciones (tramo={tramo or 'TODOS'})",
        request=request,
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    elementos = [
        Paragraph("Clínica Odontológica Sonrisalud — Reporte Auditable SERPSALUD", styles["Title"]),
        Spacer(1, 8),
        Paragraph(
            f"Filtros: Desde {fecha_inicio or 'Inicio'} hasta {fecha_fin or 'Hoy'} | Tramo: {tramo or 'Todos'}",
            styles["Normal"],
        ),
        Spacer(1, 12),
    ]

    filas = [["ID Liq.", "Paciente", "RUT", "Tramo", "% Sub.", "Arancel", "Subsidio", "Copago", "Versión"]]
    for s in subvenciones:
        filas.append([
            f"#{s.id_subvencion}",
            s.atencion.ficha.paciente.nombre_completo,
            s.atencion.ficha.paciente.rut,
            s.tramo,
            f"{s.porcentaje_subsidio}%",
            f"${s.monto_arancel:,.0f}",
            f"${s.monto_subsidiado:,.0f}",
            f"${s.copago:,.0f}",
            s.version_escala,
        ])

    tabla = Table(filas, repeatRows=1)
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0d6efd")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f8fb")]),
    ]))
    elementos.append(tabla)
    doc.build(elementos)

    buffer.seek(0)
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = 'attachment; filename="reporte_serpsalud.pdf"'
    return response


# --- Endpoint API REST (PF-01 / PR-01: POST /api/subvenciones/calcular/) ---

class CalcularSubvencionAPIView(APIView):
    permission_classes = [IsAuthenticated, EsRecepcionistaOAdmin]

    def post(self, request):
        serializer = CalcularSubvencionInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"detalle": "Datos de entrada inválidos."}, status=status.HTTP_400_BAD_REQUEST)

        id_atencion = serializer.validated_data["id_atencion"]
        paciente_rut = serializer.validated_data.get("paciente_rut", "").strip()
        confirmar = serializer.validated_data.get("confirmar", False)

        atencion = Atencion.objects.select_related("ficha__paciente").filter(pk=id_atencion).first()
        if not atencion:
            return Response({"detalle": "Atención no encontrada."}, status=status.HTTP_404_NOT_FOUND)

        if paciente_rut and limpiar_rut(paciente_rut) != limpiar_rut(atencion.ficha.paciente.rut):
            return Response(
                {"detalle": "El RUT no corresponde al paciente de la atención."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            if confirmar:
                subvencion = confirmar_liquidacion_subvencion(
                    atencion=atencion,
                    usuario_actor=request.user,
                    request=request,
                )
                return Response(SubvencionSerializer(subvencion).data, status=status.HTTP_200_OK)

            calculo = previsualizar_calculo_subvencion(
                atencion=atencion,
                usuario_actor=request.user,
                request=request,
            )
            return Response(
                {
                    "id_atencion": calculo["id_atencion"],
                    "paciente_rut": calculo["paciente_rut"],
                    "tramo": calculo["tramo"],
                    "porcentaje_subsidio": float(calculo["porcentaje_subsidio"]),
                    "monto_arancel": float(calculo["monto_arancel"]),
                    "monto_subsidiado": float(calculo["monto_subsidiado"]),
                    "copago": float(calculo["copago"]),
                    "version_escala": calculo["version_escala"],
                },
                status=status.HTTP_200_OK,
            )
        except ValidationError as exc:
            return Response({"detalle": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)