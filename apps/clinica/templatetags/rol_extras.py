from django import template
from apps.accounts.models import Rol 
register = template.Library()

@register.filter(name='avatar_rol')
def avatar_rol(user):
    """
    Filtro de plantilla para obtener la ruta del avatar según el rol del usuario.
    Uso en template: {{ user|avatar_rol }}
    """
    if not user.is_authenticated:
        return 'images/default_avatar.png' 

    
    rol_nombre = getattr(user, 'nombre_rol', None) # O user.rol.nombre

    if rol_nombre == Rol.ODONTOLOGO: 
        return 'img/avatar_odontologo.jpeg'
    elif rol_nombre == Rol.RECEPCIONISTA:
        return 'img/avatar_recepcion.jpeg'
    elif rol_nombre == Rol.AUDITOR: 
        return 'img/auditor.png'
    elif rol_nombre == Rol.ADMIN: 
        return 'img/administrador.png'
    else:
        return 'images/default_avatar.png'