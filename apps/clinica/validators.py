import re
from django.core.exceptions import ValidationError


def limpiar_rut(rut: str) -> str:
    if not rut:
        return ""
    return re.sub(r"[^0-9kK]", "", str(rut)).upper()


def formatear_rut(rut: str) -> str:
    limpio = limpiar_rut(rut)
    if len(limpio) < 2:
        return rut
    cuerpo, dv = limpio[:-1], limpio[-1]
    cuerpo_formateado = f"{int(cuerpo):,}".replace(",", ".")
    return f"{cuerpo_formateado}-{dv}"


def calcular_dv_rut(cuerpo_numerico: str) -> str:
    suma = 0
    multiplicador = 2
    for digito in reversed(cuerpo_numerico):
        suma += int(digito) * multiplicador
        multiplicador = 2 if multiplicador == 7 else multiplicador + 1
    resto = 11 - (suma % 11)
    if resto == 11:
        return "0"
    if resto == 10:
        return "K"
    return str(resto)


def validar_rut_chileno(rut: str):
    limpio = limpiar_rut(rut)
    if len(limpio) < 7 or len(limpio) > 9:
        raise ValidationError("El RUT ingresado no tiene un largo válido.")
    cuerpo, dv = limpio[:-1], limpio[-1]
    if not cuerpo.isdigit():
        raise ValidationError("El cuerpo del RUT debe contener solo dígitos.")
    dv_esperado = calcular_dv_rut(cuerpo)
    if dv != dv_esperado:
        raise ValidationError("El dígito verificador del RUT no es válido.")