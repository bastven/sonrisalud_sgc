from rest_framework import serializers
from .models import Atencion, Cita, DetalleAtencion, FichaClinica, Paciente, Procedimiento


class PacienteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Paciente
        fields = [
            "id_paciente",
            "rut",
            "nombres",
            "apellidos",
            "contacto",
            "clasificacion_socioeconomica",
            "activo",
        ]


class FichaClinicaSerializer(serializers.ModelSerializer):
    paciente_rut = serializers.CharField(source="paciente.rut", read_only=True)
    paciente_nombre = serializers.CharField(source="paciente.nombre_completo", read_only=True)

    class Meta:
        model = FichaClinica
        fields = [
            "id_ficha",
            "paciente",
            "paciente_rut",
            "paciente_nombre",
            "alergias",
            "historial_medico",
            "actualizado_en",
        ]


class CitaSerializer(serializers.ModelSerializer):
    paciente_rut = serializers.CharField(source="paciente.rut", read_only=True)
    paciente_nombre = serializers.CharField(source="paciente.nombre_completo", read_only=True)
    odontologo_nombre = serializers.CharField(source="odontologo.nombre_completo", read_only=True)

    class Meta:
        model = Cita
        fields = [
            "id_cita",
            "paciente",
            "paciente_rut",
            "paciente_nombre",
            "odontologo",
            "odontologo_nombre",
            "fecha_hora",
            "duracion_minutos",
            "estado",
            "motivo",
            "observaciones",
        ]


class ProcedimientoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Procedimiento
        fields = ["id_procedimiento", "codigo", "nombre", "arancel_base", "activo"]


class DetalleAtencionSerializer(serializers.ModelSerializer):
    procedimiento_nombre = serializers.CharField(source="procedimiento.nombre", read_only=True)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = DetalleAtencion
        fields = ["id_detalle", "procedimiento", "procedimiento_nombre", "cantidad", "arancel_aplicado", "subtotal"]


class AtencionSerializer(serializers.ModelSerializer):
    detalles = DetalleAtencionSerializer(many=True, read_only=True)

    class Meta:
        model = Atencion
        fields = [
            "id_atencion",
            "cita",
            "ficha",
            "odontologo",
            "diagnostico",
            "plan_tratamiento",
            "observaciones",
            "presupuesto_total",
            "fecha",
            "detalles",
        ]