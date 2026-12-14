from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from apps.auditoria.services import registrar_evento_auditoria
from .forms import LoginForm, UsuarioCrearForm, UsuarioCrearForm, UsuarioEditarForm
from .models import Rol, Usuario
from .permissions import rol_requerido


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    form = LoginForm(request.POST or None)
    error_generico = None

    if request.method == "POST" and form.is_valid():
        username = form.cleaned_data["username"].strip().lower()
        password = form.cleaned_data["password"]

        usuario_existente = Usuario.objects.filter(username=username).first()
        
        if usuario_existente and usuario_existente.eliminado:
            registrar_evento_auditoria(
                usuario=usuario_existente,
                accion="LOGIN_CUENTA_ELIMINADA",
                entidad_afectada="Usuario",
                id_registro=str(usuario_existente.id_usuario),
                detalle=f"Intento de acceso con cuenta eliminada: {username}",
                request=request,
            )
            error_generico = "Usuario o contraseña incorrectos. Intenta nuevamente."
        elif usuario_existente and usuario_existente.esta_bloqueado():
            registrar_evento_auditoria(
                usuario=usuario_existente,
                accion="LOGIN_BLOQUEADO",
                entidad_afectada="Usuario",
                id_registro=str(usuario_existente.id_usuario),
                detalle=f"Intento de acceso sobre cuenta bloqueada temporalmente: {username}",
                request=request,
            )
            error_generico = "Usuario o contraseña incorrectos. Intenta nuevamente."
        else:
            user = authenticate(request, username=username, password=password)
            if user is not None and user.activo and not user.eliminado:
                user.reiniciar_intentos()
                login(request, user)
                registrar_evento_auditoria(
                    usuario=user,
                    accion="LOGIN_EXITOSO",
                    entidad_afectada="Usuario",
                    id_registro=str(user.id_usuario),
                    detalle=f"Inicio de sesión exitoso ({user.nombre_rol})",
                    request=request,
                )
                return redirect("dashboard")
            else:
                if usuario_existente and not usuario_existente.eliminado:
                    usuario_existente.registrar_intento_fallido()
                registrar_evento_auditoria(
                    usuario=usuario_existente,
                    accion="LOGIN_FALLIDO",
                    entidad_afectada="Usuario",
                    id_registro=str(usuario_existente.id_usuario) if usuario_existente else "",
                    detalle=f"Credenciales inválidas para usuario '{username}'",
                    request=request,
                )
                error_generico = "Usuario o contraseña incorrectos. Intenta nuevamente."
                
    return render(request, "accounts/login.html", {"form": form, "error_generico": error_generico})


@login_required
def logout_view(request):
    registrar_evento_auditoria(
        usuario=request.user,
        accion="LOGOUT",
        entidad_afectada="Usuario",
        id_registro=str(request.user.id_usuario),
        detalle="Cierre de sesión de usuario",
        request=request,
    )
    logout(request)
    return redirect("login")

@rol_requerido(Rol.ADMIN)
def editar_usuario_view(request, id_usuario):
    usuario_obj = get_object_or_404(Usuario, id_usuario=id_usuario, eliminado=False)

    if request.method == "POST":
        form = UsuarioEditarForm(request.POST, request.FILES, instance=usuario_obj)
        if form.is_valid():
            usuario_editado = form.save()
            registrar_evento_auditoria(
                usuario=request.user,
                accion="EDITAR_USUARIO",
                entidad_afectada="Usuario",
                id_registro=str(usuario_editado.id_usuario),
                detalle=(
                    f"Datos actualizados para '{usuario_editado.username}' "
                    f"(Nombre: {usuario_editado.nombre_completo or '—'}, "
                    f"RUT: {usuario_editado.rut or '—'}, Rol: {usuario_editado.nombre_rol or 'Sin rol'})"
                ),
                request=request,
            )
            messages.success(
                request,
                f"Datos de {usuario_editado.nombre_completo or usuario_editado.username} actualizados correctamente.",
            )
            return redirect("gestionar_usuarios")
    else:
        form = UsuarioEditarForm(instance=usuario_obj)

    return render(
        request,
        "accounts/editar_usuario.html",
        {"form": form, "usuario_obj": usuario_obj},
    )

@rol_requerido(Rol.ADMIN)
def toggle_estado_usuario_view(request, id_usuario):
    if request.method == "POST":
        objetivo = get_object_or_404(Usuario, id_usuario=id_usuario)
        if objetivo.id_usuario != request.user.id_usuario:
            objetivo.activo = not objetivo.activo
            objetivo.save(update_fields=["activo"])
            registrar_evento_auditoria(
                usuario=request.user,
                accion="CAMBIO_ESTADO_USUARIO",
                entidad_afectada="Usuario",
                id_registro=str(objetivo.id_usuario),
                detalle=f"Estado activo cambiado a {objetivo.activo} para '{objetivo.username}'",
                request=request,
            )
            messages.success(request, "Estado del usuario actualizado.")
    return redirect("gestionar_usuarios")

ROLES_BASE = [
    (Rol.ODONTOLOGO, "Profesional clínico con acceso a agenda y ficha clínica."),
    (Rol.RECEPCIONISTA, "Gestión de pacientes, reservas de horas y cálculo de subvención."),
    (Rol.AUDITOR, "Consulta de reportes financieros y bitácora inalterable de auditoría."),
    (Rol.ADMIN, "Administración integral del sistema, usuarios, roles y escala JSON."),
]


def _asegurar_roles_base():
    for nombre_rol, descripcion in ROLES_BASE:
        Rol.objects.get_or_create(
            nombre=nombre_rol,
            defaults={"descripcion": descripcion},
        )


@rol_requerido(Rol.ADMIN)
def gestionar_usuarios_view(request):
    _asegurar_roles_base()
    usuarios = Usuario.objects.select_related("rol").order_by("id_usuario")
    form = UsuarioCrearForm(request.POST or None, request.FILES or None)

    if request.method == "POST" and form.is_valid():
        nuevo_usuario = form.save()
        registrar_evento_auditoria(
            usuario=request.user,
            accion="CREAR_USUARIO",
            entidad_afectada="Usuario",
            id_registro=str(nuevo_usuario.id_usuario),
            detalle=(
                f"Usuario '{nuevo_usuario.username}' creado con rol '{nuevo_usuario.nombre_rol}'"
                f"(RUT: {nuevo_usuario.rut or '-'})"
            ),
            request=request,
        )
        messages.success(request, "Usuario registrado correctamente.")
        return redirect("gestionar_usuarios")

    return render(request, "accounts/usuarios.html", {"usuarios": usuarios, "form": form})

@rol_requerido(Rol.ADMIN)
def eliminar_usuario_view(request, id_usuario):
    if request.method == "POST":
        objetivo = get_object_or_404(Usuario, id_usuario=id_usuario)
        if objetivo.id_usuario == request.user.id_usuario:
            messages.error(request, "No puedes eliminar tu propia cuenta.")
            return redirect("gestionar_usuarios")

        objetivo.eliminado = True
        objetivo.activo = False
        objetivo.save(update_fields=["eliminado", "activo"])

        registrar_evento_auditoria(
            usuario=request.user,
            accion="ELIMINAR_USUARIO",
            entidad_afectada="Usuario",
            id_registro=str(objetivo.id_usuario),
            detalle=f"Cuenta eliminada lógicamente: '{objetivo.username}' (rol: '{objetivo.nombre_rol}')",
            request=request,
        )
        messages.success(request, f"Cuenta '{objetivo.username}' eliminada correctamente.")
    return redirect("gestionar_usuarios")