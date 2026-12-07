from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.clinica.models import Cita, Paciente

Usuario = get_user_model()

PLANTILLA_CITAS = [
    {"horas_offset": 1, "duracion_minutos": 30, "motivo": "Evaluación odontológica general", "estado": Cita.CONFIRMADA},
    {"horas_offset": 2, "duracion_minutos": 45, "motivo": "Obturación resina simple", "estado": Cita.RESERVADA},
    {"horas_offset": 3, "duracion_minutos": 30, "motivo": "Limpieza dental / destartraje", "estado": Cita.CONFIRMADA},
    {"horas_offset": 4, "duracion_minutos": 40, "motivo": "Control periodontal y diagnóstico", "estado": Cita.RESERVADA},
    {"horas_offset": -2, "duracion_minutos": 30, "motivo": "Control post-tratamiento", "estado": Cita.ATENDIDA},
    {"horas_offset": 5, "duracion_minutos": 45, "motivo": "Extracción simple", "estado": Cita.RESERVADA},
]


class Command(BaseCommand):
    help = "Inyecta citas de prueba usando los pacientes ya existentes en la base de datos."

    @transaction.atomic
    def handle(self, *args, **options):
        pacientes = list(Paciente.objects.filter(activo=True).order_by("id_paciente")[: len(PLANTILLA_CITAS)])
        if not pacientes:
            self.stdout.write(
                self.style.WARNING("No hay pacientes activos en la base de datos para crear citas.")
            )
            return

        odontologo = (
            Usuario.objects.filter(rol__nombre__iexact="Odontologo").first()
            or Usuario.objects.filter(is_superuser=True).first()
        )
        if not odontologo:
            self.stdout.write(
                self.style.ERROR("No se encontró un usuario Odontólogo ni superusuario para asignar las citas.")
            )
            return

        creador = (
            Usuario.objects.filter(rol__nombre__iexact="Recepcionista").first()
            or odontologo
        )

        base_dt = timezone.localtime(timezone.now()).replace(minute=0, second=0, microsecond=0)
        creadas = 0

        for paciente, item in zip(pacientes, PLANTILLA_CITAS):
            fecha_hora = base_dt + timedelta(hours=item["horas_offset"])
            cita, created = Cita.objects.get_or_create(
                paciente=paciente,
                fecha_hora=fecha_hora,
                defaults={
                    "odontologo": odontologo,
                    "creada_por": creador,
                    "duracion_minutos": item["duracion_minutos"],
                    "motivo": item["motivo"],
                    "estado": item["estado"],
                    "observaciones": "Cita de prueba generada para validación del sistema.",
                },
            )
            if created:
                creadas += 1
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Cita creada: {paciente.rut} - {paciente.nombres} {paciente.apellidos} ({cita.fecha_hora:%d/%m %H:%M}) - {cita.estado}"
                    )
                )
            else:
                self.stdout.write(
                    f"Ya existía cita para {paciente.rut} en {fecha_hora:%d/%m %H:%M}."
                )

        self.stdout.write(
            self.style.SUCCESS(f"Proceso terminado. Citas nuevas creadas: {creadas}")
        )