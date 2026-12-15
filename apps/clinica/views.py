from decimal import Decimal
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.models import Rol, Usuario
from apps.accounts.permissions import (
    EsOdontologo,
    EsOdontologoORecepcionista,
    EsRecepcionistaOAdmin,
    rol_requerido,
)
from apps.auditoria.services import registrar_evento_auditoria
from .forms import AtencionClinicaForm, CitaReservaForm, FichaClinicaForm, PacienteForm, TratamientoForm
from .models import Atencion, Cita, DetalleAtencion, FichaClinica, Paciente, Procedimiento, Tratamiento
from .serializers import AtencionSerializer, CitaSerializer, FichaClinicaSerializer, PacienteSerializer
from .services import cambiar_estado_cita, crear_cita_sin_traslape, reprogramar_cita
from .validators import formatear_rut, validar_rut_chileno
from django.db.models import Count, Q
from django.utils import timezone
from datetime import datetime, time, timedelta
from django.http import JsonResponse
import io
from django.http import HttpResponse, JsonResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from apps.subvenciones.engine import confirmar_liquidacion_subvencion
from .models import Atencion, BoletaClinica, Cita, DetalleAtencion, FichaClinica, Paciente, Procedimiento



def obtener_contadores_citas(citas_qs=None):
    hoy = timezone.localdate()
    tz = timezone.get_current_timezone()
    inicio_dia = timezone.make_aware(datetime.combine(hoy, time.min), tz)
    fin_dia = inicio_dia + timedelta(days=1)

    base = citas_qs if citas_qs is not None else Cita.objects.all()
    citas_hoy = base.filter(fecha_hora__gte=inicio_dia, fecha_hora__lt=fin_dia)

    return citas_hoy.aggregate(
        citas_del_dia=Count("id_cita"),
        reservadas=Count("id_cita", filter=Q(estado=Cita.RESERVADA)),
        confirmadas=Count("id_cita", filter=Q(estado=Cita.CONFIRMADA)),
        atendidas=Count("id_cita", filter=Q(estado=Cita.ATENDIDA)),
        canceladas=Count("id_cita", filter=Q(estado=Cita.CANCELADA)),
    )

@rol_requerido(Rol.RECEPCIONISTA, Rol.ODONTOLOGO, Rol.ADMIN)
def buscar_paciente_rut_json(request):
    rut_raw = request.GET.get("rut", "").strip()
    if not rut_raw:
        return JsonResponse(
            {"encontrado": False, "error": True, "mensaje": "Ingresa un RUT para buscar."},
            status=400,
        )

    try:
        validar_rut_chileno(rut_raw)
        rut_formateado = formatear_rut(rut_raw)
    except ValidationError as exc:
        return JsonResponse(
            {
                "encontrado": False,
                "error": True,
                "mensaje": " ".join(exc.messages) or "RUT inválido.",
            },
            status=400,
        )

    paciente = Paciente.objects.filter(rut=rut_formateado, activo=True).first()

    if not paciente:
        return JsonResponse(
            {
                "encontrado": False,
                "error": False,
                "rut": rut_formateado,
                "mensaje": f"El paciente con RUT {rut_formateado} no existe y hay que crearlo antes de reservar.",
            }
        )

    ficha = FichaClinica.objects.filter(paciente=paciente).first()
    return JsonResponse(
        {
            "encontrado": True,
            "error": False,
            "paciente": {
                "id": paciente.id_paciente,
                "nombre_completo": paciente.nombre_completo,
                "rut": paciente.rut,
                "clasificacion": paciente.clasificacion_socioeconomica,
                "contacto": paciente.contacto or "Sin contacto registrado",
                "email": paciente.email or "Sin correo registrado",
                "alergias": ficha.alergias if ficha and ficha.alergias else "Sin alergias registradas",
            },
        }
    )

@rol_requerido(Rol.RECEPCIONISTA, Rol.ODONTOLOGO, Rol.ADMIN)
def pacientes_list_view(request):
    rut_busqueda = request.GET.get("rut", "").strip()
    pacientes = Paciente.objects.filter(activo=True)
    if rut_busqueda:
        try:
            validar_rut_chileno(rut_busqueda)
            pacientes = pacientes.filter(rut=formatear_rut(rut_busqueda))
        except ValidationError:
            pacientes = pacientes.filter(rut__icontains=rut_busqueda)
    pacientes = pacientes.order_by("apellidos", "nombres")            

    form = PacienteForm(request.POST or None)
    if request.method == "POST":
        if request.user.nombre_rol not in (Rol.RECEPCIONISTA, Rol.ADMIN) and not request.user.is_superuser:
            registrar_evento_auditoria(
                usuario=request.user,
                accion="ACCESO_DENEGADO_REGISTRO_PACIENTE",
                entidad_afectada="Paciente",
                detalle="Intento de registrar paciente sin permiso de Recepcionista/Admin",
                request=request,
            )
            messages.error(request, "No tiene permisos para registrar pacientes.")
            return redirect("pacientes_list")

        if form.is_valid():
            paciente = form.save()
            registrar_evento_auditoria(
                usuario=request.user,
                accion="REGISTRAR_PACIENTE",
                entidad_afectada="Paciente",
                id_registro=str(paciente.id_paciente),
                detalle=f"Paciente registrado: {paciente.nombre_completo} ({paciente.rut})",
                request=request,
            )
            messages.success(request, "Paciente registrado y ficha clínica creada.")
            return redirect("pacientes_list")

    return render(
        request,
        "clinica/pacientes.html",
        {"pacientes": pacientes, "form": form, "rut_busqueda": rut_busqueda},
    )


@rol_requerido(Rol.ODONTOLOGO, Rol.ADMIN)
def ficha_clinica_view(request, id_paciente):
    paciente = get_object_or_404(Paciente, id_paciente=id_paciente)
    ficha, _ = FichaClinica.objects.get_or_create(paciente=paciente)
    atenciones = ficha.atenciones.select_related("odontologo").prefetch_related("detalles__procedimiento")
    citas_confirmadas = Cita.objects.filter(
        paciente=paciente,
        estado__in=[Cita.RESERVADA, Cita.CONFIRMADA],
    ).order_by("fecha_hora")

    ficha_form = FichaClinicaForm(request.POST or None, instance=ficha, prefix="ficha")
    atencion_form = AtencionClinicaForm(request.POST or None, prefix="atencion")

    if request.method == "POST":
        accion_form = request.POST.get("accion_form")
        if accion_form == "guardar_ficha" and ficha_form.is_valid():
            ficha_form.save()
            registrar_evento_auditoria(
                usuario=request.user,
                accion="ACTUALIZAR_FICHA_CLINICA",
                entidad_afectada="FichaClinica",
                id_registro=str(ficha.id_ficha),
                detalle=f"Ficha clínica actualizada para paciente {paciente.rut}",
                request=request,
            )
            messages.success(request, "Antecedentes y alergias actualizados.")
            return redirect("ficha_clinica", id_paciente=paciente.id_paciente)

        if accion_form == "registrar_atencion" and atencion_form.is_valid():
            cita_id = request.POST.get("cita_id")
            cita = get_object_or_404(Cita, id_cita=cita_id, paciente=paciente)
            with transaction.atomic():
                atencion = Atencion.objects.create(
                    cita=cita,
                    ficha=ficha,
                    odontologo=request.user if request.user.nombre_rol == Rol.ODONTOLOGO else cita.odontologo,
                    diagnostico=atencion_form.cleaned_data["diagnostico"],
                    plan_tratamiento=atencion_form.cleaned_data["plan_tratamiento"],
                    observaciones=atencion_form.cleaned_data["observaciones"],
                )
                procedimiento = atencion_form.cleaned_data.get("procedimiento")
                cantidad = atencion_form.cleaned_data.get("cantidad") or 1
                if procedimiento:
                    DetalleAtencion.objects.create(
                        atencion=atencion,
                        procedimiento=procedimiento,
                        cantidad=cantidad,
                        arancel_aplicado=procedimiento.arancel_base,
                    )
                atencion.recalcular_presupuesto()

            registrar_evento_auditoria(
                usuario=request.user,
                accion="REGISTRAR_ATENCION_CLINICA",
                entidad_afectada="Atencion",
                id_registro=str(atencion.id_atencion),
                detalle=f"Atención clínica registrada en ficha #{ficha.id_ficha} (Paciente {paciente.rut})",
                request=request,
            )
            messages.success(request, "Atención clínica y presupuesto registrados.")
            return redirect("ficha_clinica", id_paciente=paciente.id_paciente)

    return render(
        request,
        "clinica/ficha_paciente.html",
        {
            "paciente": paciente,
            "ficha": ficha,
            "atenciones": atenciones,
            "citas_confirmadas": citas_confirmadas,
            "ficha_form": ficha_form,
            "atencion_form": atencion_form,
        },
    )


@rol_requerido(Rol.RECEPCIONISTA, Rol.ODONTOLOGO, Rol.ADMIN)
def agenda_view(request):
    hoy = timezone.localdate()
    fecha_str = request.GET.get("fecha", "").strip()
    semana_delta = int(request.GET.get("semana_delta", 0) or 0)
    estado_filtro = request.GET.get("estado", "").strip()
    odontologo_id = request.GET.get("odontologo", "").strip()

    try:
        fecha_base = datetime.strptime(fecha_str, "%Y-%m-%d").date() if fecha_str else hoy
    except ValueError:
        fecha_base = hoy

    if semana_delta:
        fecha_base = fecha_base + timedelta(days=semana_delta * 7)

    lunes = fecha_base - timedelta(days=fecha_base.weekday())
    dias_semana = [lunes + timedelta(days=offset) for offset in range(5)]  # Lunes a Viernes
    viernes = dias_semana[-1]

    odontologos = Usuario.objects.filter(
        activo=True,
        rol__nombre=Rol.ODONTOLOGO,
    ).order_by("nombre_completo", "username")

    odontologo_obj = None
    if odontologo_id:
        odontologo_obj = odontologos.filter(pk=odontologo_id).first()

    # Manejo de reserva de hora (POST)
    if request.method == "POST":
        if request.user.nombre_rol not in (Rol.RECEPCIONISTA, Rol.ADMIN) and not request.user.is_superuser:
            messages.error(request, "No tienes permisos para reservar horas.")
            return redirect("agenda")

        form = CitaReservaForm(request.POST)
        if form.is_valid():
            rut_raw = form.cleaned_data["rut_paciente"].strip()
            try:
                validar_rut_chileno(rut_raw)
                rut_formateado = formatear_rut(rut_raw)
            except ValidationError as exc:
                form.add_error("rut_paciente", " ".join(exc.messages))
                rut_formateado = None

            if rut_formateado:
                paciente = Paciente.objects.filter(rut=rut_formateado, activo=True).first()
                if not paciente:
                    form.add_error(
                        "rut_paciente",
                        f"No existe un paciente activo con RUT {rut_formateado}. Créalo primero en Pacientes.",
                    )
                else:
                    try:
                        crear_cita_sin_traslape(
                            paciente=paciente,
                            odontologo=form.cleaned_data["odontologo"],
                            fecha_hora=form.cleaned_data["fecha_hora"],
                            duracion_minutos=form.cleaned_data["duracion_minutos"],
                            motivo=form.cleaned_data.get("motivo") or "Consulta dental",
                            observaciones=form.cleaned_data.get("observaciones") or "",
                            usuario_actor=request.user,
                            request=request,
                        )
                        messages.success(
                            request,
                            f"Hora reservada para {paciente.nombre_completo} ({paciente.rut}).",
                        )
                        return redirect("agenda")
                    except ValidationError as exc:
                        form.add_error(None, " ".join(exc.messages))
    else:
        form = CitaReservaForm(initial={"duracion_minutos": 30, "motivo": "Consulta dental"})

    inicio_dt = timezone.make_aware(datetime.combine(lunes, time.min), timezone.get_current_timezone())
    fin_dt = timezone.make_aware(datetime.combine(viernes, time.max), timezone.get_current_timezone())

    citas_semana_qs = Cita.objects.filter(
        fecha_hora__gte=inicio_dt,
        fecha_hora__lte=fin_dt,
    ).select_related("paciente", "odontologo").order_by("fecha_hora")

    if odontologo_obj:
        citas_semana_qs = citas_semana_qs.filter(odontologo=odontologo_obj)
    if estado_filtro:
        citas_semana_qs = citas_semana_qs.filter(estado=estado_filtro)

    mapa_citas = {}
    for cita in citas_semana_qs:
        if cita.estado == Cita.CANCELADA:
            continue
        hora_local = timezone.localtime(cita.fecha_hora)
        clave = (hora_local.date(), hora_local.hour)
        if clave not in mapa_citas:
            mapa_citas[clave] = cita

    filas_agenda = []
    for h in range(9, 19):  # 09:00 a 18:00
        hora_label = f"{h:02d}:00"
        celdas = []
        for dia in dias_semana:
            celdas.append({
                "fecha": dia,
                "hora": hora_label,
                "cita": mapa_citas.get((dia, h)),
            })
        filas_agenda.append({"hora": hora_label, "celdas": celdas})

    citas_atendidas_qs = Cita.objects.filter(
        estado=Cita.ATENDIDA,
    ).select_related("paciente", "odontologo").order_by("-fecha_hora")
    if odontologo_obj:
        citas_atendidas_qs = citas_atendidas_qs.filter(odontologo=odontologo_obj)

    return render(
        request,
        "clinica/agenda.html",
        {
            "form": form,
            "hoy": hoy,
            "fecha_seleccionada": fecha_base.isoformat(),
            "lunes": lunes,
            "viernes": viernes,
            "dias_semana": dias_semana,
            "filas_agenda": filas_agenda,
            "citas": list(citas_semana_qs),
            "citas_atendidas": list(citas_atendidas_qs[:25]),
            "odontologos": odontologos,
            "odontologo_seleccionado": odontologo_id,
            "odontologo_seleccionado_obj": odontologo_obj,
            "estado_seleccionado": estado_filtro,
            "estados": Cita.ESTADO_CHOICES,
        },
    )


@rol_requerido(Rol.RECEPCIONISTA, Rol.ODONTOLOGO, Rol.ADMIN)
def cambiar_estado_cita_view(request, id_cita):
    if request.method == "POST":
        cita = get_object_or_404(Cita, id_cita=id_cita)
        nuevo_estado = request.POST.get("estado", "")
        try:
            cambiar_estado_cita(cita=cita, nuevo_estado=nuevo_estado, usuario_actor=request.user, request=request)
            messages.success(request, f"Cita #{cita.id_cita} actualizada a '{nuevo_estado}'.")
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
    return redirect("agenda")


@rol_requerido(Rol.RECEPCIONISTA, Rol.ODONTOLOGO, Rol.ADMIN)
def reprogramar_cita_view(request, id_cita):
    if request.method == "POST":
        cita = get_object_or_404(Cita, id_cita=id_cita)
        fecha_hora_str = request.POST.get("fecha_hora", "").strip()
        duracion_raw = request.POST.get("duracion_minutos", "").strip()
        motivo = request.POST.get("motivo")
        observaciones = request.POST.get("observaciones")

        from django.utils.dateparse import parse_datetime
        nueva_fecha_hora = parse_datetime(fecha_hora_str) if fecha_hora_str else None
        if not nueva_fecha_hora:
            messages.error(request, "Debes ingresar una fecha y hora válida para reprogramar.")
            return redirect("agenda")

        try:
            duracion = int(duracion_raw) if duracion_raw else cita.duracion_minutos
            reprogramar_cita(
                cita=cita,
                nueva_fecha_hora=nueva_fecha_hora,
                nueva_duracion_minutos=duracion,
                motivo=motivo,
                observaciones=observaciones,
                usuario_actor=request.user,
                request=request,
            )
            messages.success(
                request,
                f"Cita #{cita.id_cita} reprogramada para el {nueva_fecha_hora:%d/%m/%Y %H:%M}.",
            )
        except (ValueError, ValidationError) as exc:
            msg = " ".join(exc.messages) if isinstance(exc, ValidationError) else "Duración inválida."
            messages.error(request, msg)
    return redirect("agenda")

@rol_requerido(Rol.RECEPCIONISTA, Rol.ADMIN)
def editar_paciente_view(request, id_paciente):
    paciente = get_object_or_404(Paciente, id_paciente=id_paciente)

    if request.method == "POST":
        form = PacienteForm(request.POST, instance=paciente)
        if form.is_valid():
            paciente_editado = form.save()
            registrar_evento_auditoria(
                usuario=request.user,
                accion="EDITAR_PACIENTE",
                entidad_afectada="Paciente",
                id_registro=str(paciente_editado.id_paciente),
                detalle=(
                    f"Datos actualizados para {paciente_editado.nombre_completo} "
                    f"({paciente_editado.rut}) — Tramo {paciente_editado.clasificacion_socioeconomica}"
                ),
                request=request,
            )
            messages.success(
                request,
                f"Datos de {paciente_editado.nombre_completo} actualizados correctamente.",
            )
            return redirect("pacientes_list")
    else:
        form = PacienteForm(instance=paciente)

    return render(
        request,
        "clinica/editar_paciente.html",
        {"form": form, "paciente": paciente},
    )



# --- Endpoints API REST (Django REST Framework) ---

class PacienteListCreateAPIView(generics.ListCreateAPIView):
    queryset = Paciente.objects.filter(activo=True)
    serializer_class = PacienteSerializer
    permission_classes = [IsAuthenticated, EsOdontologoORecepcionista]


class CitaListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, EsOdontologoORecepcionista]

    def get(self, request):
        citas = Cita.objects.select_related("paciente", "odontologo").all()
        serializer = CitaSerializer(citas, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        if request.user.nombre_rol not in (Rol.RECEPCIONISTA, Rol.ADMIN) and not request.user.is_superuser:
            return Response({"detalle": "Operación no permitida."}, status=status.HTTP_403_FORBIDDEN)

        paciente_id = request.data.get("paciente")
        odontologo_id = request.data.get("odontologo")
        fecha_hora_str = request.data.get("fecha_hora")
        duracion = int(request.data.get("duracion_minutos", 30))

        paciente = get_object_or_404(Paciente, pk=paciente_id)
        odontologo = get_object_or_404(Usuario, pk=odontologo_id)

        from django.utils.dateparse import parse_datetime
        fecha_hora = parse_datetime(str(fecha_hora_str)) if fecha_hora_str else None
        if not fecha_hora:
            return Response({"detalle": "Formato de fecha_hora inválido."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            cita = crear_cita_sin_traslape(
                paciente=paciente,
                odontologo=odontologo,
                fecha_hora=fecha_hora,
                duracion_minutos=duracion,
                motivo=request.data.get("motivo", "Consulta dental"),
                observaciones=request.data.get("observaciones", ""),
                usuario_actor=request.user,
                request=request,
            )
            return Response(CitaSerializer(cita).data, status=status.HTTP_201_CREATED)
        except ValidationError as exc:
            return Response({"detalle": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)


class FichaClinicaDetailAPIView(generics.RetrieveUpdateAPIView):
    queryset = FichaClinica.objects.select_related("paciente").all()
    serializer_class = FichaClinicaSerializer
    permission_classes = [IsAuthenticated, EsOdontologo]



@rol_requerido(Rol.RECEPCIONISTA, Rol.ADMIN)
def facturacion_view(request):
    citas_disponibles = (
        Cita.objects.exclude(estado=Cita.CANCELADA)
        .exclude(boleta__estado_pago=BoletaClinica.PAGADO)
        .select_related("paciente", "odontologo")
        .order_by("-fecha_hora")
    )
    tratamientos = Tratamiento.objects.filter(
        activo=True,
        eliminado=False,
    ).order_by("nombre_general")
    boletas = (
        BoletaClinica.objects.select_related("cita__paciente", "cita__odontologo", "emitida_por")
        .prefetch_related("atencion__detalles__procedimiento")
        .all()
    )

    if request.method == "POST":
        cita_id = request.POST.get("cita_id")
        tratamiento_id = request.POST.get("tratamiento_id")
        cantidad = int(request.POST.get("cantidad") or 1)
        monto_unitario_raw = request.POST.get("monto_unitario", "").strip()
        estado_pago = request.POST.get("estado_pago", BoletaClinica.PAGADO)
        medio_pago = request.POST.get("medio_pago", BoletaClinica.EFECTIVO)
        observaciones_caja = request.POST.get("observaciones_caja", "").strip()

        cita = get_object_or_404(Cita, id_cita=cita_id)
        tratamiento = get_object_or_404(Tratamiento, pk=tratamiento_id, eliminado=False)

        try:
            monto_unitario = (
                Decimal(monto_unitario_raw)
                if monto_unitario_raw != ""
                else Decimal(tratamiento.precio)
            )
            if monto_unitario < 0 or cantidad < 1:
                raise ValidationError("El monto y la cantidad deben ser valores positivos.")

            with transaction.atomic():
                procedimiento_obj = Procedimiento.objects.filter(
                    nombre=tratamiento.nombre_general
                ).first()

                if not procedimiento_obj:
                    codigo_limpio = (tratamiento.codigo or "")[:20].strip()
                    if codigo_limpio and Procedimiento.objects.filter(codigo=codigo_limpio).exists():
                        codigo_limpio = ""
                    procedimiento_obj = Procedimiento.objects.create(
                        codigo=codigo_limpio,
                        nombre=tratamiento.nombre_general,
                        arancel_base=Decimal(tratamiento.precio),
                        activo=tratamiento.activo,
                    )

                ficha, _ = FichaClinica.objects.get_or_create(paciente=cita.paciente)
                atencion, _ = Atencion.objects.get_or_create(
                    cita=cita,
                    defaults={
                        "ficha": ficha,
                        "odontologo": cita.odontologo,
                        "diagnostico": "Evaluación / Tratamiento agendado en recepción",
                        "plan_tratamiento": tratamiento.nombre_general,
                        "observaciones": observaciones_caja,
                    },
                )

                DetalleAtencion.objects.create(
                    atencion=atencion,
                    procedimiento=procedimiento_obj,
                    cantidad=cantidad,
                    arancel_aplicado=monto_unitario,
                )
                atencion.recalcular_presupuesto()

                subvencion = confirmar_liquidacion_subvencion(
                    atencion=atencion,
                    usuario_actor=request.user,
                    request=request,
                )

                boleta, creada = BoletaClinica.objects.get_or_create(
                    cita=cita,
                    defaults={
                        "folio": f"BOL-{timezone.now():%Y%m%d}-{cita.id_cita:04d}",
                        "atencion": atencion,
                        "monto_bruto": subvencion.monto_arancel,
                        "porcentaje_subsidio": subvencion.porcentaje_subsidio,
                        "monto_subsidio": subvencion.monto_subsidiado,
                        "monto_total_pagar": subvencion.copago,
                        "estado_pago": estado_pago,
                        "medio_pago": medio_pago,
                        "observaciones_caja": observaciones_caja,
                        "emitida_por": request.user,
                        "fecha_pago": timezone.now() if estado_pago == BoletaClinica.PAGADO else None,
                    },
                )

                if not creada:
                    boleta.monto_bruto = subvencion.monto_arancel
                    boleta.porcentaje_subsidio = subvencion.porcentaje_subsidio
                    boleta.monto_subsidio = subvencion.monto_subsidiado
                    boleta.monto_total_pagar = subvencion.copago
                    boleta.estado_pago = estado_pago
                    boleta.medio_pago = medio_pago
                    boleta.observaciones_caja = observaciones_caja
                    if estado_pago == BoletaClinica.PAGADO and not boleta.fecha_pago:
                        boleta.fecha_pago = timezone.now()
                    boleta.save()

            registrar_evento_auditoria(
                usuario=request.user,
                accion="EMITIR_BOLETA_CLINICA",
                entidad_afectada="BoletaClinica",
                id_registro=str(boleta.id_boleta),
                detalle=(
                    f"Boleta {boleta.folio} ({boleta.estado_pago} - {boleta.medio_pago}) "
                    f"por ${boleta.monto_total_pagar:,.0f} para {cita.paciente.rut}"
                ),
                request=request,
            )
            messages.success(
                request,
                f"Boleta {boleta.folio} registrada (${boleta.monto_total_pagar:,.0f} | {boleta.get_estado_pago_display()}).",
            )
            return redirect("facturacion")
        except (ValidationError, ArithmeticError, ValueError) as exc:
            msg = " ".join(exc.messages) if isinstance(exc, ValidationError) else "Monto inválido ingresado."
            messages.error(request, msg)

    return render(
        request,
        "clinica/facturacion.html",
        {
            "citas": citas_disponibles,
            "tratamientos": tratamientos,
            "boletas": boletas,
            "estados_pago": BoletaClinica.ESTADO_PAGO_CHOICES,
            "medios_pago": BoletaClinica.MEDIO_PAGO_CHOICES,
        },
    )


@rol_requerido(Rol.RECEPCIONISTA, Rol.ADMIN)
def marcar_boleta_pagada_view(request, id_boleta):
    if request.method == "POST":
        boleta = get_object_or_404(BoletaClinica, id_boleta=id_boleta)
        medios_validos = {val for val, _ in BoletaClinica.MEDIO_PAGO_CHOICES}
        medio_pago = request.POST.get("medio_pago", boleta.medio_pago)
        if medio_pago not in medios_validos:
            medio_pago = boleta.medio_pago
        boleta.estado_pago = BoletaClinica.PAGADO
        boleta.medio_pago = medio_pago
        boleta.fecha_pago = timezone.now()
        boleta.save(update_fields=["estado_pago", "medio_pago", "fecha_pago"])

        registrar_evento_auditoria(
            usuario=request.user,
            accion="COBRAR_BOLETA_PENDIENTE",
            entidad_afectada="BoletaClinica",
            id_registro=str(boleta.id_boleta),
            detalle=f"Boleta {boleta.folio} marcada como Pagada ({medio_pago})",
            request=request,
        )
        messages.success(request, f"Boleta {boleta.folio} marcada como Pagada ({medio_pago}).")
    return redirect("facturacion")


@rol_requerido(Rol.RECEPCIONISTA, Rol.ADMIN, Rol.AUDITOR)
def descargar_boleta_pdf_view(request, id_boleta):
    boleta = get_object_or_404(
        BoletaClinica.objects.select_related("cita__paciente", "cita__odontologo", "emitida_por"),
        id_boleta=id_boleta,
    )
    detalles = boleta.atencion.detalles.select_related("procedimiento").all()

    registrar_evento_auditoria(
        usuario=request.user,
        accion="DESCARGAR_BOLETA_PDF",
        entidad_afectada="BoletaClinica",
        id_registro=str(boleta.id_boleta),
        detalle=f"Descarga PDF de boleta {boleta.folio}",
        request=request,
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    paciente = boleta.cita.paciente

    elementos = [
        Paragraph("Clínica Odontológica Sonrisalud", styles["Title"]),
        Paragraph(f"<b>Boleta / Comprobante de Atención N° {boleta.folio}</b>", styles["Heading2"]),
        Spacer(1, 8),
        Paragraph(f"<b>Paciente:</b> {paciente.nombre_completo} &nbsp;&nbsp; <b>RUT:</b> {paciente.rut}", styles["Normal"]),
        Paragraph(f"<b>Tramo Socioeconómico:</b> Tramo {paciente.clasificacion_socioeconomica} ({boleta.porcentaje_subsidio}% subvención)", styles["Normal"]),
        Paragraph(f"<b>Odontólogo tratante:</b> {boleta.cita.odontologo.nombre_completo or boleta.cita.odontologo.username}", styles["Normal"]),
        Paragraph(f"<b>Fecha emisión:</b> {timezone.localtime(boleta.fecha_emision):%d/%m/%Y %H:%M}", styles["Normal"]),
        Paragraph(f"<b>Estado de pago:</b> {boleta.get_estado_pago_display()} &nbsp;&nbsp; <b>Medio de pago:</b> {boleta.medio_pago}", styles["Normal"]),
        Spacer(1, 14),
    ]

    filas = [["Tratamiento / Procedimiento", "Cant.", "Valor Unitario", "Subtotal"]]
    for d in detalles:
        filas.append([
            d.procedimiento.nombre,
            str(d.cantidad),
            f"${d.arancel_aplicado:,.0f}",
            f"${d.subtotal:,.0f}",
        ])

    filas.append(["", "", "Subtotal Arancel:", f"${boleta.monto_bruto:,.0f}"])
    filas.append(["", "", f"Subsidio SERPSALUD ({boleta.porcentaje_subsidio}%):", f"-${boleta.monto_subsidio:,.0f}"])
    filas.append(["", "", "TOTAL A PAGAR (COPAGO):", f"${boleta.monto_total_pagar:,.0f}"])

    tabla = Table(filas, colWidths=[250, 50, 115, 105])
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0e9f96")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -4), 0.5, colors.grey),
        ("FONTNAME", (2, -1), (3, -1), "Helvetica-Bold"),
        ("BACKGROUND", (2, -1), (3, -1), colors.HexColor("#e8f7f6")),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
    ]))
    elementos.append(tabla)

    if boleta.observaciones_caja:
        elementos.append(Spacer(1, 12))
        elementos.append(Paragraph(f"<b>Observaciones de caja:</b> {boleta.observaciones_caja}", styles["Normal"]))

    doc.build(elementos)
    buffer.seek(0)
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="boleta_{boleta.folio}.pdf"'
    return response


@rol_requerido(Rol.ADMIN, Rol.RECEPCIONISTA)
def gestionar_tratamientos_view(request):
    tratamientos = Tratamiento.objects.filter(eliminado=False).order_by("nombre_general")
    form = TratamientoForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        nuevo_tratamiento = form.save()
        registrar_evento_auditoria(
            usuario=request.user,
            accion="CREAR_TRATAMIENTO",
            entidad_afectada="Tratamiento",
            id_registro=str(nuevo_tratamiento.pk),
            detalle=(
                f"Tratamiento '{nuevo_tratamiento.nombre_general}' creado "
                f"(Código: {nuevo_tratamiento.codigo or '—'}, Precio: ${nuevo_tratamiento.precio})"
            ),
            request=request,
        )
        messages.success(
            request,
            f"Tratamiento '{nuevo_tratamiento.nombre_general}' registrado correctamente.",
        )
        return redirect("gestionar_tratamientos")

    return render(
        request,
        "clinica/tratamientos.html",
        {"tratamientos": tratamientos, "form": form},
    )


@rol_requerido(Rol.ADMIN, Rol.RECEPCIONISTA)
def editar_tratamiento_view(request, id_tratamiento):
    tratamiento_obj = get_object_or_404(Tratamiento, id=id_tratamiento, eliminado=False)

    if request.method == "POST":
        form = TratamientoForm(request.POST, instance=tratamiento_obj)
        if form.is_valid():
            tratamiento_editado = form.save()
            registrar_evento_auditoria(
                usuario=request.user,
                accion="EDITAR_TRATAMIENTO",
                entidad_afectada="Tratamiento",
                id_registro=str(tratamiento_editado.pk),
                detalle=(
                    f"Tratamiento '{tratamiento_editado.nombre_general}' actualizado "
                    f"(Precio: ${tratamiento_editado.precio}, Activo: {tratamiento_editado.activo})"
                ),
                request=request,
            )
            messages.success(
                request,
                f"Tratamiento '{tratamiento_editado.nombre_general}' actualizado correctamente.",
            )
            return redirect("gestionar_tratamientos")
    else:
        form = TratamientoForm(instance=tratamiento_obj)

    return render(
        request,
        "clinica/editar_tratamiento.html",
        {"form": form, "tratamiento_obj": tratamiento_obj},
    )


@rol_requerido(Rol.ADMIN, Rol.RECEPCIONISTA)
def toggle_estado_tratamiento_view(request, id_tratamiento):
    if request.method == "POST":
        objetivo = get_object_or_404(Tratamiento, id=id_tratamiento, eliminado=False)
        objetivo.activo = not objetivo.activo
        objetivo.save(update_fields=["activo"])
        registrar_evento_auditoria(
            usuario=request.user,
            accion="CAMBIO_ESTADO_TRATAMIENTO",
            entidad_afectada="Tratamiento",
            id_registro=str(objetivo.pk),
            detalle=f"Estado activo cambiado a {objetivo.activo} para '{objetivo.nombre_general}'",
            request=request,
        )
        messages.success(request, f"Estado de '{objetivo.nombre_general}' actualizado.")
    return redirect("gestionar_tratamientos")


@rol_requerido(Rol.ADMIN)
def eliminar_tratamiento_view(request, id_tratamiento):
    if request.method == "POST":
        objetivo = get_object_or_404(Tratamiento, id=id_tratamiento, eliminado=False)
        objetivo.eliminado = True
        objetivo.activo = False
        objetivo.save(update_fields=["eliminado", "activo"])
        registrar_evento_auditoria(
            usuario=request.user,
            accion="ELIMINAR_TRATAMIENTO",
            entidad_afectada="Tratamiento",
            id_registro=str(objetivo.pk),
            detalle=f"Tratamiento eliminado lógicamente: '{objetivo.nombre_general}'",
            request=request,
        )
        messages.success(request, f"Tratamiento '{objetivo.nombre_general}' eliminado correctamente.")
    return redirect("gestionar_tratamientos")
