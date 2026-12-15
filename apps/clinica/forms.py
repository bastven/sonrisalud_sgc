from django import forms
from apps.accounts.models import Rol, Usuario
from .models import Atencion, FichaClinica, Paciente, Procedimiento, Tratamiento


class TratamientoForm(forms.ModelForm):
    class Meta:
        model = Tratamiento
        fields = ["codigo", "nombre_general", "detalle", "precio", "activo"]
        widgets = {
            "codigo": forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej: TRT-01"}),
            "nombre_general": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Ej: Limpieza dental / Destartraje"}
            ),
            "detalle": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Describe brevemente en qué consiste el procedimiento...",
                }
            ),
            "precio": forms.NumberInput(
                attrs={"class": "form-control", "min": "0", "step": "100", "placeholder": "Ej: 35000"}
            ),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class PacienteForm(forms.ModelForm):
    class Meta:
        model = Paciente
        fields = ["rut", "nombres", "apellidos", "contacto", "email", "clasificacion_socioeconomica"]
        widgets = {
            "rut": forms.TextInput(attrs={"class": "form-control", "placeholder": "12.345.678-9"}),
            "nombres": forms.TextInput(attrs={"class": "form-control"}),
            "apellidos": forms.TextInput(attrs={"class": "form-control"}),
            "contacto": forms.TextInput(attrs={"class": "form-control", "placeholder": "+56 9 ..."}),
            "email": forms.EmailInput(attrs={"class": "form-control", "placeholder": "paciente@correo.cl"}),
            "clasificacion_socioeconomica": forms.Select(attrs={"class": "form-select"}),
        }


class FichaClinicaForm(forms.ModelForm):
    class Meta:
        model = FichaClinica
        fields = ["alergias", "historial_medico"]
        widgets = {
            "alergias": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "historial_medico": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }


class CitaReservaForm(forms.Form):
    rut_paciente = forms.CharField(
        label="RUT Paciente",
        max_length=12,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "12.345.678-9"}),
    )
    odontologo = forms.ModelChoiceField(
        label="Odontólogo",
        queryset=Usuario.objects.filter(activo=True, rol__nombre=Rol.ODONTOLOGO),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    fecha_hora = forms.DateTimeField(
        label="Fecha y hora",
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M"],
        widget=forms.DateTimeInput(
            attrs={"class": "form-control", "type": "datetime-local"},
            format="%Y-%m-%dT%H:%M",
        ),
    )
    duracion_minutos = forms.IntegerField(
        label="Duración (min)",
        min_value=10,
        max_value=240,
        initial=30,
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    motivo = forms.ModelChoiceField(
        label="Tratamiento / Motivo de la cita",
        queryset=Tratamiento.objects.filter(activo=True, eliminado=False).order_by("nombre_general"),
        required=True,
        empty_label="Selecciona un tratamiento...",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    observaciones = forms.CharField(
        label="Observaciones",
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["odontologo"].queryset = Usuario.objects.filter(
            activo=True, rol__nombre=Rol.ODONTOLOGO
        ).order_by("nombre_completo", "id_usuario")
        self.fields["odontologo"].empty_label = "Selecciona un odontólogo..."
        self.fields["odontologo"].label_from_instance = (
            lambda obj: getattr(obj, "nombre_completo", None) or obj.get_full_name() or obj.username
        )
        self.fields["motivo"].queryset = Tratamiento.objects.filter(
            activo=True, eliminado=False
        ).order_by("nombre_general")
        self.fields["motivo"].label_from_instance = (
            lambda obj: f"{obj.nombre_general} (${obj.precio:,})".replace(",", ".")
        )


class AtencionClinicaForm(forms.ModelForm):
    procedimiento = forms.ModelChoiceField(
        label="Procedimiento principal",
        queryset=Procedimiento.objects.filter(activo=True),
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    cantidad = forms.IntegerField(
        label="Cantidad",
        min_value=1,
        initial=1,
        required=False,
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )

    class Meta:
        model = Atencion
        fields = ["diagnostico", "plan_tratamiento", "observaciones"]
        widgets = {
            "diagnostico": forms.Textarea(attrs={"class": "form-control", "rows": 3, "required": True}),
            "plan_tratamiento": forms.Textarea(attrs={"class": "form-control", "rows": 3, "required": True}),
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }