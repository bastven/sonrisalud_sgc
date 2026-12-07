from django.core.management.base import BaseCommand
from django.db import transaction

from apps.clinica.models import Paciente


PACIENTES_PRUEBA = [
    {
        "rut": "15482910-3",
        "nombres": "Camila Andrea",
        "apellidos": "Rojas Soto",
        "contacto": "+56 9 8412 3390",
        "clasificacion_socioeconomica": "A",
    },
    {
        "rut": "16731204-8",
        "nombres": "Matías Ignacio",
        "apellidos": "Pérez Muñoz",
        "contacto": "+56 9 7521 8841",
        "clasificacion_socioeconomica": "B",
    },
    {
        "rut": "14890512-K",
        "nombres": "Valentina Belén",
        "apellidos": "Morales Díaz",
        "contacto": "+56 9 9184 2056",
        "clasificacion_socioeconomica": "B",
    },
    {
        "rut": "18204675-1",
        "nombres": "Diego Alonso",
        "apellidos": "Herrera Contreras",
        "contacto": "+56 9 6340 7712",
        "clasificacion_socioeconomica": "C",
    },
    {
        "rut": "13945128-6",
        "nombres": "Francisca Javiera",
        "apellidos": "Silva Reyes",
        "contacto": "+56 9 8876 4109",
        "clasificacion_socioeconomica": "A",
    },
    {
        "rut": "17519832-4",
        "nombres": "Sebastián Andrés",
        "apellidos": "Castro Fuentes",
        "contacto": "+56 9 7290 5534",
        "clasificacion_socioeconomica": "D",
    },
    {
        "rut": "19102348-7",
        "nombres": "Fernanda Paz",
        "apellidos": "Navarro Tapia",
        "contacto": "+56 9 9651 1283",
        "clasificacion_socioeconomica": "B",
    },
    {
        "rut": "12678901-5",
        "nombres": "Rodrigo Esteban",
        "apellidos": "Vargas Pino",
        "contacto": "+56 9 8109 6427",
        "clasificacion_socioeconomica": "C",
    },
]


class Command(BaseCommand):
    help = "Inyecta pacientes de prueba en la base de datos de Sonrisalud."

    @transaction.atomic
    def handle(self, *args, **options):
        creados = 0
        for data in PACIENTES_PRUEBA:
            paciente, created = Paciente.objects.get_or_create(
                rut=data["rut"],
                defaults={
                    "nombres": data["nombres"],
                    "apellidos": data["apellidos"],
                    "contacto": data["contacto"],
                    "clasificacion_socioeconomica": data["clasificacion_socioeconomica"],
                    "activo": True,
                },
            )
            if created:
                creados += 1
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Creado: {paciente.rut} - {paciente.nombres} {paciente.apellidos}"
                    )
                )
            else:
                self.stdout.write(
                    f"Ya existía: {paciente.rut} - {paciente.nombres} {paciente.apellidos}"
                )

        self.stdout.write(
            self.style.SUCCESS(f"Proceso terminado. Pacientes nuevos insertados: {creados}")
        )