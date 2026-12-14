from django import forms
from django.contrib.auth.password_validation import validate_password
from .models import Usuario, Rol


class LoginForm(forms.Form):
    username = forms.CharField(
        label="Usuario",
        max_length=150,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Ingrese su usuario",
            "autocomplete": "username",
            "required": True,
        }),
    )
    password = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "placeholder": "••••••••",
            "autocomplete": "current-password",
            "required": True,
        }),
    )


class UsuarioCrearForm(forms.ModelForm):
    password = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )

    class Meta:
        model = Usuario
        fields = ["rut", "username", "nombre_completo", "email", "rol", "activo"]
        widgets = {
            "rut": forms.TextInput(attrs={"class": "form-control", "placeholder": "12.345.678-9"}),
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "nombre_completo": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "rol": forms.Select(attrs={"class": "form-select"}),
            "imagen_perfil": forms.FileInput(attrs={"class": "form-control", "accept": "image/*"}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rol"].queryset = Rol.objects.all().order_by("nombre")
        self.fields["rol"].empty_label = "Selecciona un rol..."
        self.fields["rol"].required = True

    def clean_password(self):
        password = self.cleaned_data.get("password")
        validate_password(password)
        return password

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.username = usuario.username.strip().lower()
        usuario.set_password(self.cleaned_data["password"])
        if commit:
            usuario.save()
        return usuario

class UsuarioEditarForm(forms.ModelForm):
    class Meta:
        model = Usuario
        fields = ["rut", "username", "nombre_completo", "email", "rol", "imagen_perfil", "activo"]
        widgets = {
            "rut": forms.TextInput(attrs={"class": "form-control", "placeholder": "12.345.678-9"}),
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "nombre_completo": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "rol": forms.Select(attrs={"class": "form-select"}),
            "imagen_perfil": forms.FileInput(attrs={"class": "form-control", "accept": "image/*"}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rol"].queryset = Rol.objects.all().order_by("nombre")
        self.fields["rol"].empty_label = "Selecciona un rol..."
        self.fields["rol"].required = True


