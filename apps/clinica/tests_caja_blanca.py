import json
import tempfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth.models import AnonymousUser
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory
from rest_framework.exceptions import (
    APIException,
    NotAuthenticated,
    NotFound,
    PermissionDenied,
    ValidationError as DRFValidationError,
)

from apps.accounts.forms import UsuarioCrearForm
from apps.accounts.models import Rol, Usuario
from apps.accounts.permissions import EsOdontologoORecepcionista
from apps.clinica.models import (
    Atencion,
    BoletaClinica,
    Cita,
    FichaClinica,
    Paciente,
    Procedimiento,
)
from apps.clinica.services import (
    _normalizar_inicio_fin,
    cambiar_estado_cita,
    crear_cita_sin_traslape,
    reprogramar_cita,
)
from apps.clinica.validators import (
    calcular_dv_rut,
    formatear_rut,
    limpiar_rut,
    validar_rut_chileno,
)
from apps.subvenciones.engine import (
    actualizar_escala_json_atomica,
    confirmar_liquidacion_subvencion,
    leer_escala_vigente,
    previsualizar_calculo_subvencion,
    validar_estructura_escala,
)
from apps.subvenciones.models import Subvencion
from sonrisalud_sgc.exceptions import custom_drf_exception_handler


@override_settings(MONGO_AUDITORIA_ENABLED=False)
class PruebasCajaBlancaAccountsClinicaSubvenciones(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.rol_recepcionista = Rol.objects.create(nombre=Rol.RECEPCIONISTA)
        cls.rol_odontologo = Rol.objects.create(nombre=Rol.ODONTOLOGO)
        cls.rol_admin = Rol.objects.create(nombre=Rol.ADMIN)
        cls.rol_auditor = Rol.objects.create(nombre=Rol.AUDITOR)

        cls.recepcionista = Usuario.objects.create_user(
            username="recepcion",
            password="ClaveSegura-2026!",
            rol=cls.rol_recepcionista,
            nombre_completo="Rosa Recepcionista",
        )
        cls.odontologo = Usuario.objects.create_user(
            username="odontologo",
            password="ClaveSegura-2026!",
            rol=cls.rol_odontologo,
            nombre_completo="Omar Odontologo",
        )
        cls.auditor = Usuario.objects.create_user(
            username="auditor",
            password="ClaveSegura-2026!",
            rol=cls.rol_auditor,
        )
        cls.admin = Usuario.objects.create_user(
            username="administrador",
            password="ClaveSegura-2026!",
            rol=cls.rol_admin,
        )
        cls.paciente = Paciente.objects.create(
            rut="12345678-5",
            nombres="Ana",
            apellidos="Prueba",
            clasificacion_socioeconomica="B",
        )
        cls.fecha_cita = timezone.now() + timedelta(days=3)
        cls.cita = Cita.objects.create(
            paciente=cls.paciente,
            odontologo=cls.odontologo,
            fecha_hora=cls.fecha_cita,
            duracion_minutos=30,
        )
        cls.atencion = Atencion.objects.create(
            cita=cls.cita,
            ficha=cls.paciente.ficha_clinica,
            odontologo=cls.odontologo,
            diagnostico="Evaluación",
            plan_tratamiento="Control",
            presupuesto_total=Decimal("1000.00"),
        )

    def escala_valida(self, tramos=None):
        return {
            "version": "qa-1",
            "vigente_desde": date.today().isoformat(),
            "vigente_hasta": (date.today() + timedelta(days=30)).isoformat(),
            "tramos": tramos if tramos is not None else [
                {"clasificacion_paciente": "B", "codigo": "B", "porcentaje_subsidio": "50"}
            ],
        }

    def test_usuario_form_acepta_password_valida_y_rechaza_password_corta(self):
        datos_validos = {
            "username": " NuevoUsuario ",
            "nombre_completo": "Nuevo Usuario",
            "email": "nuevo@example.com",
            "rol": self.rol_recepcionista.pk,
            "activo": True,
            "password": "Clave-robusta-2026!",
        }
        formulario = UsuarioCrearForm(data=datos_validos)

        self.assertTrue(formulario.is_valid(), formulario.errors)
        usuario = formulario.save()
        self.assertEqual(usuario.username, "nuevousuario")
        self.assertTrue(usuario.check_password(datos_validos["password"]))

        datos_cortos = {**datos_validos, "username": "otro", "password": "Corta123"}
        formulario_corto = UsuarioCrearForm(data=datos_cortos)
        self.assertFalse(formulario_corto.is_valid())
        self.assertIn("password", formulario_corto.errors)

    def test_usuario_form_rechaza_email_invalido_y_rol_ausente(self):
        datos = {
            "username": "usuario_form",
            "nombre_completo": "Usuario",
            "email": "no-es-email",
            "rol": "",
            "activo": True,
            "password": "Clave-robusta-2026!",
        }
        formulario = UsuarioCrearForm(data=datos)

        self.assertFalse(formulario.is_valid())
        self.assertIn("email", formulario.errors)
        self.assertIn("rol", formulario.errors)

    def test_manager_normaliza_username_y_rechaza_username_vacio(self):
        usuario = Usuario.objects.create_user(username="  MAYUSCULA  ")

        self.assertEqual(usuario.username, "mayuscula")
        with self.assertRaisesMessage(ValueError, "El nombre de usuario es obligatorio."):
            Usuario.objects.create_user(username="")

    def test_manager_rechaza_username_que_queda_vacio_al_normalizar(self):
        with self.assertRaisesMessage(ValueError, "El nombre de usuario es obligatorio."):
            Usuario.objects.create_user(username=" ")

    def test_manager_create_superuser_y_usuario_sin_rol(self):
        superusuario = Usuario.objects.create_superuser(
            username="superqa",
            password="ClaveSegura-2026!",
        )
        self.assertTrue(superusuario.is_superuser)
        self.assertTrue(superusuario.is_staff)
        self.assertTrue(superusuario.activo)
        self.assertEqual(superusuario.nombre_rol, Rol.ADMIN)

        sin_rol = Usuario.objects.create_user(username="sinrol")
        self.assertEqual(sin_rol.nombre_rol, "")

    def test_formulario_puede_guardar_sin_commit(self):
        formulario = UsuarioCrearForm(
            data={
                "username": "pendiente",
                "nombre_completo": "Pendiente",
                "email": "",
                "rol": self.rol_recepcionista.pk,
                "activo": True,
                "password": "Clave-robusta-2026!",
            }
        )
        self.assertTrue(formulario.is_valid(), formulario.errors)
        usuario = formulario.save(commit=False)
        self.assertIsNone(usuario.pk)

    def test_bloqueo_temporal_incremento_y_reinicio_de_intentos(self):
        usuario = self.recepcionista
        self.assertFalse(usuario.esta_bloqueado())

        usuario.bloqueado_hasta = timezone.now() + timedelta(minutes=5)
        self.assertTrue(usuario.esta_bloqueado())
        usuario.bloqueado_hasta = timezone.now() - timedelta(minutes=5)
        self.assertFalse(usuario.esta_bloqueado())

        usuario.intentos_fallidos = 4
        usuario.registrar_intento_fallido()
        self.assertEqual(usuario.intentos_fallidos, 5)
        self.assertTrue(usuario.esta_bloqueado())
        usuario.reiniciar_intentos()
        self.assertEqual(usuario.intentos_fallidos, 0)
        self.assertIsNone(usuario.bloqueado_hasta)
        usuario.reiniciar_intentos()
        self.assertEqual(usuario.intentos_fallidos, 0)

    def test_vista_clinica_permite_rol_autorizado_y_deniega_auditor(self):
        self.client.force_login(self.recepcionista)
        permitido = self.client.get("/pacientes/")
        self.assertEqual(permitido.status_code, 200)

        self.client.force_login(self.auditor)
        denegado = self.client.get("/pacientes/")
        self.assertEqual(denegado.status_code, 403)

    def test_vista_subvenciones_permite_auditor_y_deniega_odontologo(self):
        self.client.force_login(self.auditor)
        permitido = self.client.get("/reportes/")
        self.assertEqual(permitido.status_code, 200)

        self.client.force_login(self.odontologo)
        denegado = self.client.get("/reportes/")
        self.assertEqual(denegado.status_code, 403)
        api_denegada = self.client.post(
            "/api/subvenciones/calcular/",
            data=json.dumps({}),
            content_type="application/json",
        )
        self.assertEqual(api_denegada.status_code, 403)

    def test_api_pacientes_aplica_roles_y_estado_activo(self):
        self.client.force_login(self.odontologo)
        permitido = self.client.get("/api/pacientes/")
        self.assertEqual(permitido.status_code, 200)

        self.client.force_login(self.auditor)
        denegado_por_rol = self.client.get("/api/pacientes/")
        self.assertEqual(denegado_por_rol.status_code, 403)

        self.recepcionista.activo = False
        self.recepcionista.save(update_fields=["activo"])
        self.client.force_login(self.recepcionista)
        denegado_inactivo = self.client.get("/api/pacientes/")
        self.assertEqual(denegado_inactivo.status_code, 403)

    def test_permiso_drf_deniega_usuario_anonimo_directamente(self):
        request = APIRequestFactory().get("/api/pacientes/")
        request.user = AnonymousUser()
        permiso = EsOdontologoORecepcionista()

        self.assertFalse(permiso.has_permission(request, None))

    def test_busqueda_paciente_cubre_entrada_vacia_invalida_ausente_y_existente(self):
        self.client.force_login(self.recepcionista)
        url = "/agenda/buscar-paciente/"

        vacia = self.client.get(url)
        self.assertEqual(vacia.status_code, 400)
        invalida = self.client.get(url, {"rut": "123"})
        self.assertEqual(invalida.status_code, 400)
        no_encontrada = self.client.get(url, {"rut": "11111111-1"})
        self.assertEqual(no_encontrada.status_code, 200)
        self.assertFalse(no_encontrada.json()["encontrado"])
        encontrada = self.client.get(url, {"rut": self.paciente.rut})
        self.assertEqual(encontrada.status_code, 200)
        self.assertTrue(encontrada.json()["encontrado"])

    def test_api_citas_rechaza_fecha_invalida_y_crea_cita_con_datos_validos(self):
        self.client.force_login(self.recepcionista)
        url = "/api/citas/"
        base = {
            "paciente": self.paciente.pk,
            "odontologo": self.odontologo.pk,
            "duracion_minutos": 30,
        }

        fecha_invalida = self.client.post(
            url,
            data=json.dumps({**base, "fecha_hora": "mañana"}),
            content_type="application/json",
        )
        self.assertEqual(fecha_invalida.status_code, 400)

        creada = self.client.post(
            url,
            data=json.dumps({
                **base,
                "fecha_hora": (timezone.now() + timedelta(days=12)).isoformat(),
            }),
            content_type="application/json",
        )
        self.assertEqual(creada.status_code, 201)

    def test_vista_pacientes_cubre_busqueda_y_post_permitido_o_rechazado(self):
        self.client.force_login(self.recepcionista)
        busqueda_valida = self.client.get("/pacientes/", {"rut": self.paciente.rut})
        self.assertEqual(busqueda_valida.status_code, 200)
        busqueda_libre = self.client.get("/pacientes/", {"rut": "no-es-rut"})
        self.assertEqual(busqueda_libre.status_code, 200)

        post_invalido = self.client.post(
            "/pacientes/",
            {
                "rut": "12345678-4",
                "nombres": "Inválida",
                "apellidos": "Prueba",
                "clasificacion_socioeconomica": "B",
            },
        )
        self.assertEqual(post_invalido.status_code, 200)

        post_valido = self.client.post(
            "/pacientes/",
            {
                "rut": "98765432-5",
                "nombres": "Valentina",
                "apellidos": "Nueva",
                "clasificacion_socioeconomica": "B",
            },
        )
        self.assertEqual(post_valido.status_code, 302)

        self.client.force_login(self.odontologo)
        post_sin_rol_registro = self.client.post(
            "/pacientes/",
            {
                "rut": "12345678-4",
                "nombres": "No",
                "apellidos": "Permitido",
                "clasificacion_socioeconomica": "B",
            },
        )
        self.assertEqual(post_sin_rol_registro.status_code, 302)

    def test_ficha_clinica_consulta_actualiza_y_registra_atencion(self):
        self.client.force_login(self.odontologo)
        url = f"/pacientes/{self.paciente.pk}/ficha/"
        self.assertEqual(self.client.get(url).status_code, 200)

        actualizada = self.client.post(
            url,
            {
                "accion_form": "guardar_ficha",
                "ficha-alergias": "Polen",
                "ficha-historial_medico": "Control anual",
            },
        )
        self.assertEqual(actualizada.status_code, 302)
        ficha = FichaClinica.objects.get(paciente=self.paciente)
        self.assertEqual(ficha.alergias, "Polen")

        cita = Cita.objects.create(
            paciente=self.paciente,
            odontologo=self.odontologo,
            fecha_hora=timezone.now() + timedelta(days=40),
        )
        registrada = self.client.post(
            url,
            {
                "accion_form": "registrar_atencion",
                "atencion-diagnostico": "Control",
                "atencion-plan_tratamiento": "Seguimiento",
                "atencion-observaciones": "",
                "atencion-procedimiento": "",
                "atencion-cantidad": "",
                "cita_id": cita.pk,
            },
        )
        self.assertEqual(registrada.status_code, 302)
        self.assertTrue(Atencion.objects.filter(cita=cita).exists())

    def test_agenda_cubre_fecha_invalida_rut_invalido_paciente_ausente_y_reserva(self):
        self.client.force_login(self.recepcionista)
        self.assertEqual(self.client.get("/agenda/", {"fecha": "fecha-mala"}).status_code, 200)
        base = {
            "odontologo": self.odontologo.pk,
            "fecha_hora": (timezone.now() + timedelta(days=50)).strftime("%Y-%m-%dT%H:%M"),
            "duracion_minutos": 30,
            "motivo": "Control",
            "observaciones": "",
        }

        rut_invalido = self.client.post("/agenda/", {**base, "rut_paciente": "123"})
        self.assertEqual(rut_invalido.status_code, 200)
        paciente_ausente = self.client.post(
            "/agenda/",
            {**base, "rut_paciente": "98.765.432-5"},
        )
        self.assertEqual(paciente_ausente.status_code, 200)
        reservada = self.client.post(
            "/agenda/",
            {**base, "rut_paciente": self.paciente.rut},
        )
        self.assertEqual(reservada.status_code, 302)

    def test_agenda_filtra_por_odontologo_estado_y_citas_canceladas(self):
        self.client.force_login(self.recepcionista)
        Cita.objects.create(
            paciente=self.paciente,
            odontologo=self.odontologo,
            fecha_hora=self.fecha_cita + timedelta(days=5),
            estado=Cita.CANCELADA,
        )
        respuesta = self.client.get(
            "/agenda/",
            {
                "fecha": self.fecha_cita.date().isoformat(),
                "semana_delta": "1",
                "odontologo": self.odontologo.pk,
                "estado": Cita.CONFIRMADA,
            },
        )
        self.assertEqual(respuesta.status_code, 200)

        from apps.clinica.views import obtener_contadores_citas

        contadores = obtener_contadores_citas(Cita.objects.none())
        self.assertEqual(contadores["citas_del_dia"], 0)

    def test_ficha_api_requiere_odontologo_y_permite_actualizacion(self):
        self.client.force_login(self.recepcionista)
        url = f"/api/fichas/{self.paciente.ficha_clinica.pk}/"
        self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_login(self.odontologo)
        self.assertEqual(self.client.get(url).status_code, 200)
        actualizada = self.client.patch(
            url,
            data=json.dumps({"alergias": "Latex"}),
            content_type="application/json",
        )
        self.assertEqual(actualizada.status_code, 200)

    def test_vistas_cambio_estado_y_reprogramacion_manejan_errores_y_exito(self):
        self.client.force_login(self.recepcionista)
        cambiar_url = f"/agenda/{self.cita.pk}/estado/"
        error_estado = self.client.post(cambiar_url, {"estado": "desconocido"})
        self.assertEqual(error_estado.status_code, 302)
        exito_estado = self.client.post(cambiar_url, {"estado": Cita.CONFIRMADA})
        self.assertEqual(exito_estado.status_code, 302)

        reprogramar_url = f"/agenda/{self.cita.pk}/reprogramar/"
        fecha_ausente = self.client.post(reprogramar_url, {"fecha_hora": ""})
        self.assertEqual(fecha_ausente.status_code, 302)
        duracion_invalida = self.client.post(
            reprogramar_url,
            {"fecha_hora": "2030-01-01T10:00:00", "duracion_minutos": "x"},
        )
        self.assertEqual(duracion_invalida.status_code, 302)
        reprogramada = self.client.post(
            reprogramar_url,
            {
                "fecha_hora": (timezone.now() + timedelta(days=60)).isoformat(),
                "duracion_minutos": "",
                "motivo": "  ",
                "observaciones": "Nota actualizada",
            },
        )
        self.assertEqual(reprogramada.status_code, 302)

    def test_facturacion_crea_actualiza_y_rechaza_montos_invalidos(self):
        self.client.force_login(self.recepcionista)
        procedimiento = Procedimiento.objects.create(
            codigo="QA01",
            nombre="Limpieza",
            arancel_base=Decimal("1000.00"),
        )
        calculo = SimpleNamespace(
            monto_arancel=Decimal("2000.00"),
            porcentaje_subsidio=Decimal("50.00"),
            monto_subsidiado=Decimal("1000.00"),
            copago=Decimal("1000.00"),
        )
        datos = {
            "cita_id": self.cita.pk,
            "procedimiento_id": procedimiento.pk,
            "cantidad": "2",
            "estado_pago": BoletaClinica.PENDIENTE_POST_TRATAMIENTO,
            "medio_pago": BoletaClinica.EFECTIVO,
        }

        with patch("apps.clinica.views.confirmar_liquidacion_subvencion", return_value=calculo):
            creada = self.client.post("/facturacion/", datos)
            self.assertEqual(creada.status_code, 302)
            boleta = BoletaClinica.objects.get(cita=self.cita)
            self.assertIsNone(boleta.fecha_pago)

            actualizada = self.client.post(
                "/facturacion/",
                {
                    **datos,
                    "estado_pago": BoletaClinica.PAGADO,
                    "medio_pago": BoletaClinica.TARJETA,
                    "monto_unitario": "1500.00",
                },
            )
            self.assertEqual(actualizada.status_code, 302)
            boleta.refresh_from_db()
            self.assertIsNotNone(boleta.fecha_pago)
            self.assertEqual(boleta.medio_pago, BoletaClinica.TARJETA)

            invalida = self.client.post(
                "/facturacion/",
                {**datos, "monto_unitario": "-1"},
            )
            self.assertEqual(invalida.status_code, 200)

    def test_marcar_pago_valida_medio_y_descarga_pdf_con_o_sin_observaciones(self):
        self.client.force_login(self.auditor)
        boleta = BoletaClinica.objects.create(
            folio="QA-BOLETA-1",
            cita=self.cita,
            atencion=self.atencion,
            monto_bruto=Decimal("1000.00"),
            monto_total_pagar=Decimal("500.00"),
            estado_pago=BoletaClinica.PENDIENTE_POST_TRATAMIENTO,
            medio_pago=BoletaClinica.EFECTIVO,
            observaciones_caja="Observación para PDF",
            emitida_por=self.recepcionista,
        )

        self.client.force_login(self.recepcionista)
        marcada = self.client.post(
            f"/facturacion/{boleta.pk}/pagar/",
            {"medio_pago": "no-valido"},
        )
        self.assertEqual(marcada.status_code, 302)
        boleta.refresh_from_db()
        self.assertEqual(boleta.medio_pago, BoletaClinica.EFECTIVO)
        self.assertEqual(boleta.estado_pago, BoletaClinica.PAGADO)

        self.client.force_login(self.auditor)
        pdf_con_obs = self.client.get(f"/facturacion/{boleta.pk}/pdf/")
        self.assertEqual(pdf_con_obs.status_code, 200)
        self.assertEqual(pdf_con_obs["Content-Type"], "application/pdf")

        boleta.observaciones_caja = ""
        boleta.save(update_fields=["observaciones_caja"])
        pdf_sin_obs = self.client.get(f"/facturacion/{boleta.pk}/pdf/")
        self.assertEqual(pdf_sin_obs.status_code, 200)

    def test_manejador_drf_formatea_errores_controlados(self):
        class ErrorInterno(APIException):
            status_code = 500

        vista = type("Vista", (), {"get_authenticate_header": lambda self, request: "Basic"})()
        casos = (
            (NotAuthenticated(), 401, "Credenciales no proporcionadas o inválidas."),
            (PermissionDenied(), 403, "Operación no permitida."),
            (NotFound(), 404, "Recurso no encontrado."),
            (ErrorInterno(), 500, "Error interno del servidor."),
            (DRFValidationError("dato inválido"), 400, "Solicitud inválida."),
        )

        for excepcion, codigo, detalle in casos:
            with self.subTest(codigo=codigo):
                respuesta = custom_drf_exception_handler(excepcion, {"view": vista})
                self.assertEqual(respuesta.status_code, codigo)
                self.assertEqual(respuesta.data, {"detalle": detalle})

        self.assertIsNone(custom_drf_exception_handler(ValueError("no controlado"), {}))

    def test_login_rechaza_cuentas_eliminadas_y_bloqueadas(self):
        self.recepcionista.eliminado = True
        self.recepcionista.save(update_fields=["eliminado"])
        eliminada = self.client.post(
            "/accounts/login/",
            {"username": self.recepcionista.username, "password": "ClaveSegura-2026!"},
        )
        self.assertEqual(eliminada.status_code, 200)

        self.recepcionista.eliminado = False
        self.recepcionista.bloqueado_hasta = timezone.now() + timedelta(minutes=10)
        self.recepcionista.save(update_fields=["eliminado", "bloqueado_hasta"])
        bloqueada = self.client.post(
            "/accounts/login/",
            {"username": self.recepcionista.username, "password": "ClaveSegura-2026!"},
        )
        self.assertEqual(bloqueada.status_code, 200)

    def test_login_formulario_incompleto_y_logout(self):
        incompleto = self.client.post("/accounts/login/", {"username": "sin-password"})
        self.assertEqual(incompleto.status_code, 200)

        self.client.force_login(self.recepcionista)
        logout = self.client.get("/accounts/logout/")
        self.assertEqual(logout.status_code, 302)
    def test_admin_gestiona_usuario_y_no_puede_eliminarse_o_desactivarse(self):
        self.client.force_login(self.admin)
        datos = {
            "username": "usuario_nuevo",
            "nombre_completo": "Nuevo",
            "email": "nuevo@example.com",
            "rol": self.rol_recepcionista.pk,
            "activo": "on",
            "password": "Clave-valida-2026!",
        }
        creado = self.client.post("/accounts/usuarios/", datos)
        self.assertEqual(creado.status_code, 302)
        self.assertTrue(Usuario.objects.filter(username="usuario_nuevo").exists())

        datos_invalidos = {**datos, "username": "usuario_corto", "password": "corta"}
        rechazado = self.client.post("/accounts/usuarios/", datos_invalidos)
        self.assertEqual(rechazado.status_code, 200)
        self.assertFalse(Usuario.objects.filter(username="usuario_corto").exists())

        self.client.post(f"/accounts/usuarios/{self.admin.pk}/estado/")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.activo)
        self.client.post(f"/accounts/usuarios/{self.recepcionista.pk}/estado/")
        self.recepcionista.refresh_from_db()
        self.assertFalse(self.recepcionista.activo)

        self.client.post(f"/accounts/usuarios/{self.admin.pk}/eliminar/")
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.eliminado)
        self.client.post(f"/accounts/usuarios/{self.recepcionista.pk}/eliminar/")
        self.recepcionista.refresh_from_db()
        self.assertTrue(self.recepcionista.eliminado)
        self.assertFalse(self.recepcionista.activo)

    def test_funciones_de_rut_validan_formatean_y_calculan_digito(self):
        self.assertEqual(limpiar_rut("12.345.678-k"), "12345678K")
        self.assertEqual(limpiar_rut(""), "")
        self.assertEqual(formatear_rut("123456785"), "12.345.678-5")
        self.assertEqual(formatear_rut("5"), "5")
        self.assertEqual(calcular_dv_rut("12345678"), "5")
        self.assertEqual(calcular_dv_rut("1"), "9")
        self.assertEqual(calcular_dv_rut("2"), "7")
        validar_rut_chileno("12.345.678-5")

        for rut in ("123", "12.345.678-4"):
            with self.subTest(rut=rut), self.assertRaises(ValidationError):
                validar_rut_chileno(rut)

    def test_normalizacion_y_reserva_cita_cubren_errores_y_traslape(self):
        with self.assertRaises(ValidationError):
            _normalizar_inicio_fin("no es fecha", 30)
        with self.assertRaises(ValidationError):
            _normalizar_inicio_fin(timezone.now(), 0)

        hora = self.fecha_cita + timedelta(days=1)
        cita = crear_cita_sin_traslape(
            paciente=self.paciente,
            odontologo=self.odontologo,
            fecha_hora=hora,
            duracion_minutos=30,
        )
        self.assertEqual(cita.estado, Cita.RESERVADA)
        self.assertIsNone(cita.creada_por_id)

        with self.assertRaises(ValidationError):
            crear_cita_sin_traslape(
                paciente=self.paciente,
                odontologo=self.odontologo,
                fecha_hora=hora + timedelta(minutes=10),
            )

    def test_reserva_cita_convierte_integrity_error_en_validacion(self):
        with patch("apps.clinica.services.Cita.objects.create", side_effect=IntegrityError):
            with self.assertRaisesMessage(ValidationError, "Ya existe una cita registrada"):
                crear_cita_sin_traslape(
                    paciente=self.paciente,
                    odontologo=self.odontologo,
                    fecha_hora=self.fecha_cita + timedelta(days=10),
                )

    def test_cambio_estado_y_reprogramacion_validan_reglas_de_negocio(self):
        with self.assertRaises(ValidationError):
            cambiar_estado_cita(cita=self.cita, nuevo_estado="Desconocido")
        cita_actualizada = cambiar_estado_cita(cita=self.cita, nuevo_estado=Cita.CONFIRMADA)
        self.assertEqual(cita_actualizada.estado, Cita.CONFIRMADA)

        cita_terminal = Cita.objects.create(
            paciente=self.paciente,
            odontologo=self.odontologo,
            fecha_hora=self.fecha_cita + timedelta(days=1),
            estado=Cita.CANCELADA,
        )
        with self.assertRaises(ValidationError):
            reprogramar_cita(cita=cita_terminal, nueva_fecha_hora=timezone.now())

        cita_reprogramada = reprogramar_cita(
            cita=self.cita,
            nueva_fecha_hora=datetime.now() + timedelta(days=20),
            nueva_duracion_minutos=None,
            motivo="   ",
            observaciones="  nueva nota  ",
        )
        self.assertEqual(cita_reprogramada.duracion_minutos, 30)
        self.assertEqual(cita_reprogramada.motivo, "Consulta general")
        self.assertEqual(cita_reprogramada.observaciones, "nueva nota")

    def test_reprogramacion_rechaza_traslape_y_duracion_no_valida(self):
        cita_existente = Cita.objects.create(
            paciente=self.paciente,
            odontologo=self.odontologo,
            fecha_hora=self.fecha_cita + timedelta(days=2),
        )
        with self.assertRaises(ValidationError):
            reprogramar_cita(cita=self.cita, nueva_fecha_hora=cita_existente.fecha_hora)
        with self.assertRaises(ValidationError):
            reprogramar_cita(
                cita=self.cita,
                nueva_fecha_hora=self.fecha_cita + timedelta(days=30),
                nueva_duracion_minutos=0,
            )

    def test_api_citas_deberia_devolver_400_ante_duracion_no_numerica(self):
        self.client.raise_request_exception = False
        self.client.force_login(self.recepcionista)

        respuesta = self.client.post(
            "/api/citas/",
            data=json.dumps({"duracion_minutos": "treinta"}),
            content_type="application/json",
        )

        self.assertEqual(respuesta.status_code, 400)

    def test_validacion_de_estructura_de_escala_cubre_caminos_invalidos(self):
        escala = self.escala_valida()
        self.assertEqual(validar_estructura_escala(escala), escala)

        casos_invalidos = (
            [],
            {**escala, "version": ""},
            {**escala, "vigente_desde": "ayer"},
            {**escala, "vigente_desde": "2027-01-02", "vigente_hasta": "2027-01-01"},
            {**escala, "tramos": []},
            {**escala, "tramos": ["no es objeto"]},
            {**escala, "tramos": [{"porcentaje_subsidio": 10}]},
            {**escala, "tramos": [
                {"clasificacion_paciente": "B", "porcentaje_subsidio": 10},
                {"clasificacion_paciente": "b", "porcentaje_subsidio": 20},
            ]},
            {**escala, "tramos": [{"clasificacion_paciente": "B", "porcentaje_subsidio": "abc"}]},
            {**escala, "tramos": [{"clasificacion_paciente": "B", "porcentaje_subsidio": -1}]},
            {**escala, "tramos": [{"clasificacion_paciente": "B", "porcentaje_subsidio": 101}]},
            {
                **escala,
                "vigente_desde": (date.today() - timedelta(days=40)).isoformat(),
                "vigente_hasta": (date.today() - timedelta(days=1)).isoformat(),
            },
        )
        for datos in casos_invalidos:
            with self.subTest(datos=datos), self.assertRaises(ValidationError):
                validar_estructura_escala(datos)

        sin_validar_vigencia = {
            **escala,
            "vigente_desde": "2020-01-01",
            "vigente_hasta": "2020-12-31",
        }
        self.assertEqual(
            validar_estructura_escala(sin_validar_vigencia, verificar_vigencia=False),
            sin_validar_vigencia,
        )

    def test_lectura_y_actualizacion_atomica_de_escala(self):
        with tempfile.TemporaryDirectory() as directorio:
            ruta = Path(directorio) / "escala.json"
            with override_settings(SERPSALUD_JSON_PATH=ruta):
                with self.assertRaises(ValidationError):
                    leer_escala_vigente()

                ruta.write_text("{", encoding="utf-8")
                with self.assertRaises(ValidationError):
                    leer_escala_vigente()

                datos = self.escala_valida()
                archivo = SimpleUploadedFile(
                    "escala.json",
                    json.dumps(datos).encode("utf-8"),
                    content_type="application/json",
                )
                resultado = actualizar_escala_json_atomica(archivo_subido=archivo)
                self.assertEqual(resultado["version"], "qa-1")
                self.assertEqual(leer_escala_vigente()["version"], "qa-1")

                invalido = SimpleUploadedFile("invalido.json", b"{")
                with self.assertRaises(ValidationError):
                    actualizar_escala_json_atomica(archivo_subido=invalido)

                archivo = SimpleUploadedFile(
                    "escala.json",
                    json.dumps(self.escala_valida()).encode("utf-8"),
                )
                with patch("apps.subvenciones.engine.os.replace", side_effect=OSError):
                    with self.assertRaises(OSError):
                        actualizar_escala_json_atomica(archivo_subido=archivo)
                self.assertEqual(list(Path(directorio).glob("*.tmp")), [])

    def test_previsualizacion_y_confirmacion_de_subvencion(self):
        escala = self.escala_valida()
        with patch("apps.subvenciones.engine.leer_escala_vigente", return_value=escala):
            calculo = previsualizar_calculo_subvencion(atencion=self.atencion)
            self.assertEqual(calculo["monto_arancel"], Decimal("1000.00"))
            self.assertEqual(calculo["monto_subsidiado"], Decimal("500.00"))
            self.assertEqual(calculo["copago"], Decimal("500.00"))

            liquidacion = confirmar_liquidacion_subvencion(atencion=self.atencion)
            self.assertEqual(liquidacion.tramo, "B")
            self.assertEqual(liquidacion.copago, Decimal("500.00"))
            self.assertEqual(self.cita.__class__.objects.get(pk=self.cita.pk).estado, Cita.ATENDIDA)

            with self.assertRaises(ValidationError):
                confirmar_liquidacion_subvencion(atencion=self.atencion)

    def test_confirmacion_no_cambia_cita_que_ya_esta_atendida(self):
        cita = Cita.objects.create(
            paciente=self.paciente,
            odontologo=self.odontologo,
            fecha_hora=timezone.now() + timedelta(days=80),
            estado=Cita.ATENDIDA,
        )
        atencion = Atencion.objects.create(
            cita=cita,
            ficha=self.paciente.ficha_clinica,
            odontologo=self.odontologo,
            diagnostico="Control",
            plan_tratamiento="Seguimiento",
            presupuesto_total=Decimal("100.00"),
        )
        with patch("apps.subvenciones.engine.leer_escala_vigente", return_value=self.escala_valida()):
            confirmar_liquidacion_subvencion(atencion=atencion)

        cita.refresh_from_db()
        self.assertEqual(cita.estado, Cita.ATENDIDA)

    def test_previsualizacion_falla_si_no_hay_tramo_aplicable(self):
        escala = self.escala_valida(tramos=[
            {"clasificacion_paciente": "A", "porcentaje_subsidio": 20}
        ])
        with patch("apps.subvenciones.engine.leer_escala_vigente", return_value=escala):
            with self.assertRaisesMessage(ValidationError, "No existe un tramo aplicable"):
                previsualizar_calculo_subvencion(atencion=self.atencion)

    def test_api_subvenciones_cubre_entrada_ausente_no_encontrada_y_rut_incorrecto(self):
        self.client.force_login(self.recepcionista)
        url = "/api/subvenciones/calcular/"

        invalido = self.client.post(url, data=json.dumps({}), content_type="application/json")
        self.assertEqual(invalido.status_code, 400)

        no_encontrada = self.client.post(
            url,
            data=json.dumps({"id_atencion": 999999}),
            content_type="application/json",
        )
        self.assertEqual(no_encontrada.status_code, 404)

        rut_incorrecto = self.client.post(
            url,
            data=json.dumps({"id_atencion": self.atencion.pk, "paciente_rut": "11111111-1"}),
            content_type="application/json",
        )
        self.assertEqual(rut_incorrecto.status_code, 400)

    def test_api_subvenciones_preview_y_confirmacion(self):
        self.client.force_login(self.recepcionista)
        url = "/api/subvenciones/calcular/"
        escala = self.escala_valida()

        with patch("apps.subvenciones.engine.leer_escala_vigente", return_value=escala):
            preview = self.client.post(
                url,
                data=json.dumps({"id_atencion": self.atencion.pk}),
                content_type="application/json",
            )
            self.assertEqual(preview.status_code, 200)
            self.assertEqual(preview.json()["copago"], 500.0)

            confirmar = self.client.post(
                url,
                data=json.dumps({"id_atencion": self.atencion.pk, "confirmar": True}),
                content_type="application/json",
            )
            self.assertEqual(confirmar.status_code, 200)
            self.assertEqual(Subvencion.objects.count(), 1)

    def test_api_subvenciones_devuelve_400_si_el_motor_lanza_validacion(self):
        self.client.force_login(self.recepcionista)
        with patch(
            "apps.subvenciones.views.previsualizar_calculo_subvencion",
            side_effect=ValidationError("escala inválida"),
        ):
            respuesta = self.client.post(
                "/api/subvenciones/calcular/",
                data=json.dumps({"id_atencion": self.atencion.pk}),
                content_type="application/json",
            )

        self.assertEqual(respuesta.status_code, 400)

    def test_vista_calculo_subvencion_cubre_busqueda_simulacion_y_confirmacion(self):
        self.client.force_login(self.recepcionista)
        url = "/subvencion/calcular/"
        with patch("apps.subvenciones.views.leer_escala_vigente", return_value=self.escala_valida()):
            sin_resultado = self.client.get(url, {"rut": "98.765.432-5"})
            self.assertEqual(sin_resultado.status_code, 200)

            datos = {
                "rut": self.paciente.rut,
                "id_atencion": self.atencion.pk,
                "accion": "simular",
            }
            with patch(
                "apps.subvenciones.views.previsualizar_calculo_subvencion",
                return_value={"monto_arancel": Decimal("1000.00")},
            ):
                simulada = self.client.post(url, datos)
                self.assertEqual(simulada.status_code, 200)

            with patch(
                "apps.subvenciones.views.confirmar_liquidacion_subvencion",
                return_value=SimpleNamespace(
                    id_subvencion=77,
                    copago=Decimal("500.00"),
                ),
            ):
                confirmada = self.client.post(
                    url,
                    {**datos, "accion": "confirmar"},
                )
                self.assertEqual(confirmada.status_code, 302)

    def test_vistas_reportes_y_exportaciones_subvencion(self):
        self.client.force_login(self.auditor)
        filtros = {
            "fecha_inicio": "2026-01-01",
            "fecha_fin": "2026-12-31",
            "tramo": "b",
        }
        self.assertEqual(self.client.get("/reportes/", filtros).status_code, 200)

        exportado_json = self.client.get("/reportes/exportar/json/", filtros)
        self.assertEqual(exportado_json.status_code, 200)
        self.assertEqual(exportado_json.json()["total_registros"], 0)
        self.assertEqual(self.client.get("/reportes/exportar/pdf/", filtros).status_code, 200)

    def test_configurar_escala_rechaza_archivo_invalido_y_acepta_escala_valida(self):
        self.client.force_login(self.admin)
        with tempfile.TemporaryDirectory() as directorio:
            ruta = Path(directorio) / "escala.json"
            with override_settings(SERPSALUD_JSON_PATH=ruta):
                with patch(
                    "apps.subvenciones.views.leer_escala_vigente",
                    side_effect=ValidationError("Escala no disponible"),
                ):
                    inicial = self.client.get("/administracion/escala-json/")
                    self.assertEqual(inicial.status_code, 200)

                invalido = self.client.post(
                    "/administracion/escala-json/",
                    {"archivo_json": SimpleUploadedFile("invalido.json", b"{")},
                )
                self.assertEqual(invalido.status_code, 200)

                valido = self.client.post(
                    "/administracion/escala-json/",
                    {
                        "archivo_json": SimpleUploadedFile(
                            "escala.json",
                            json.dumps(self.escala_valida()).encode("utf-8"),
                        )
                    },
                )
                self.assertEqual(valido.status_code, 302)
