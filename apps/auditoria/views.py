from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone
from apps.accounts.models import Rol
from apps.accounts.permissions import rol_requerido
from apps.clinica.models import Cita, Paciente
from apps.subvenciones.models import Subvencion
from .models import LogAuditoria
from datetime import datetime, time, timedelta

def obtener_contexto_dashboard_citas(usuario=None):
    hoy = timezone.localdate()
    tz = timezone.get_current_timezone()
    inicio_dia = timezone.make_aware(datetime.combine(hoy, time.min), tz)
    fin_dia = inicio_dia + timedelta(days=1)

    qs = (
        Cita.objects.filter(fecha_hora__gte=inicio_dia, fecha_hora__lt=fin_dia)
        .select_related("paciente", "odontologo")
        .order_by("fecha_hora")
    )

    if (
        usuario is not None
        and getattr(usuario, "nombre_rol", None) == Rol.ODONTOLOGO
        and not getattr(usuario, "is_superuser", False)
    ):
        qs = qs.filter(odontologo=usuario)

    return {
        "citas_hoy": qs,
        "total_citas_hoy": qs.count(),
        "confirmadas_hoy": qs.filter(estado=Cita.CONFIRMADA).count(),
        "reservadas_hoy": qs.filter(estado=Cita.RESERVADA).count(),
        "atendidas_hoy": qs.filter(estado=Cita.ATENDIDA).count(),
    }


@login_required
def dashboard_view(request):
    context = obtener_contexto_dashboard_citas(request.user)
    context.update({
        "total_pacientes": Paciente.objects.filter(activo=True).count(),
        "total_liquidaciones": Subvencion.objects.count(),
    })
    return render(request, "dashboard.html", context)


@rol_requerido(Rol.ADMIN, Rol.AUDITOR)
def logs_auditoria_view(request):
    logs = LogAuditoria.objects.select_related("usuario").all()[:200]
    return render(request, "auditoria/logs.html", {"logs": logs})