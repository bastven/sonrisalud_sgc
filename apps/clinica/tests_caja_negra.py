import json

from django.test import TestCase, override_settings

from apps.accounts.models import Rol, Usuario


@override_settings(MONGO_AUDITORIA_ENABLED=False)
class PruebasCajaNegraSonrisalud(TestCase):
    def setUp(self):
        self.rol_recepcionista = Rol.objects.create(nombre=Rol.RECEPCIONISTA)
        self.usuario = Usuario.objects.create_user(
            username="qa_recepcionista",
            password="ClaveSegura-2026",
            rol=self.rol_recepcionista,
            nombre_completo="Usuario de pruebas",
        )

    def test_dashboard_anonymous_redirects_to_login(self):
        response = self.client.get("/dashboard/")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/accounts/login/?next=/dashboard/")

    def test_invalid_login_keeps_user_out_of_dashboard(self):
        response = self.client.post(
            "/accounts/login/",
            {"username": self.usuario.username, "password": "incorrecta"},
        )

        self.assertEqual(response.status_code, 200)
        dashboard_response = self.client.get("/dashboard/")
        self.assertEqual(dashboard_response.status_code, 302)
        self.assertEqual(
            dashboard_response.url,
            "/accounts/login/?next=/dashboard/",
        )

    def test_valid_login_redirects_to_dashboard(self):
        response = self.client.post(
            "/accounts/login/",
            {"username": self.usuario.username, "password": "ClaveSegura-2026"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/dashboard/")
        self.assertEqual(self.client.get("/dashboard/").status_code, 200)

    def test_api_rejects_anonymous_request(self):
        response = self.client.get("/api/pacientes/")

        self.assertIn(response.status_code, (401, 403))

    def test_api_accepts_valid_patient_data(self):
        self.client.force_login(self.usuario)
        datos = {
            "rut": "12345678-5",
            "nombres": "Ana",
            "apellidos": "Prueba",
            "contacto": "ana@example.com",
            "clasificacion_socioeconomica": "B",
            "activo": True,
        }

        response = self.client.post(
            "/api/pacientes/",
            data=json.dumps(datos),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)

    def test_api_rejects_incomplete_patient_data(self):
        self.client.force_login(self.usuario)
        datos = {"rut": "12345678-5"}

        response = self.client.post(
            "/api/pacientes/",
            data=json.dumps(datos),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
