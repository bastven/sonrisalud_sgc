from rest_framework.views import exception_handler


def custom_drf_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None

    if response.status_code == 401:
        detalle = "Credenciales no proporcionadas o inválidas."
    elif response.status_code == 403:
        detalle = "Operación no permitida."
    elif response.status_code == 404:
        detalle = "Recurso no encontrado."
    elif response.status_code >= 500:
        detalle = "Error interno del servidor."
    else:
        detalle = "Solicitud inválida."

    return response.__class__({"detalle": detalle}, status=response.status_code)