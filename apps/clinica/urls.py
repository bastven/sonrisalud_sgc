from django.urls import path
from . import views

urlpatterns = [
    path("pacientes/", views.pacientes_list_view, name="pacientes_list"),
    path("pacientes/<int:id_paciente>/ficha/", views.ficha_clinica_view, name="ficha_clinica"),
    path("agenda/", views.agenda_view, name="agenda"),
    path("agenda/<int:id_cita>/estado/", views.cambiar_estado_cita_view, name="cambiar_estado_cita"),
    path("pacientes/<int:id_paciente>/editar/", views.editar_paciente_view, name="editar_paciente"),
    # Endpoints DRF
    path("api/pacientes/", views.PacienteListCreateAPIView.as_view(), name="api_pacientes"),
    path("api/citas/", views.CitaListCreateAPIView.as_view(), name="api_citas"),
    path("api/fichas/<int:pk>/", views.FichaClinicaDetailAPIView.as_view(), name="api_ficha_detail"),
    path("agenda/buscar-paciente/", views.buscar_paciente_rut_json, name="buscar_paciente_rut_json"),
    path("agenda/<int:id_cita>/reprogramar/", views.reprogramar_cita_view, name="reprogramar_cita"),
    path("facturacion/", views.facturacion_view, name="facturacion"),
    path("facturacion/<int:id_boleta>/pagar/", views.marcar_boleta_pagada_view, name="marcar_boleta_pagada"),
    path("facturacion/<int:id_boleta>/pdf/", views.descargar_boleta_pdf_view, name="descargar_boleta_pdf"),
    path("tratamientos/", views.gestionar_tratamientos_view, name="gestionar_tratamientos"),
    path("tratamientos/<int:id_tratamiento>/editar/", views.editar_tratamiento_view, name="editar_tratamiento"),
    path("tratamientos/<int:id_tratamiento>/toggle-estado/", views.toggle_estado_tratamiento_view, name="toggle_estado_tratamiento"),
    path("tratamientos/<int:id_tratamiento>/eliminar/", views.eliminar_tratamiento_view, name="eliminar_tratamiento"),

]