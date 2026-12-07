from rest_framework import serializers
from .models import Subvencion


class CalcularSubvencionInputSerializer(serializers.Serializer):
    paciente_rut = serializers.CharField(max_length=12, required=False, allow_blank=True)
    id_atencion = serializers.IntegerField(min_value=1)
    confirmar = serializers.BooleanField(default=False, required=False)


class SubvencionSerializer(serializers.ModelSerializer):
    paciente_rut = serializers.CharField(source="atencion.ficha.paciente.rut", read_only=True)
    paciente_nombre = serializers.CharField(source="atencion.ficha.paciente.nombre_completo", read_only=True)

    class Meta:
        model = Subvencion
        fields = [
            "id_subvencion",
            "atencion",
            "paciente_rut",
            "paciente_nombre",
            "tramo",
            "porcentaje_subsidio",
            "monto_arancel",
            "monto_subsidiado",
            "copago",
            "version_escala",
            "fecha_calculo",
        ]