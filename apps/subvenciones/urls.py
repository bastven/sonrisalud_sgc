from django.urls import path
from . import views

urlpatterns = [
    path("subvencion/calcular/", views.calcular_subvencion_view, name="calcular_subvencion"),
    path("administracion/escala-json/", views.configurar_escala_view, name="configurar_escala"),
    path("reportes/", views.reportes_subvencion_view, name="reportes_subvencion"),
    path("reportes/exportar/json/", views.exportar_reporte_json_view, name="exportar_reporte_json"),
    path("reportes/exportar/pdf/", views.exportar_reporte_pdf_view, name="exportar_reporte_pdf"),
    path("api/subvenciones/calcular/", views.CalcularSubvencionAPIView.as_view(), name="api_calcular_subvencion"),
]