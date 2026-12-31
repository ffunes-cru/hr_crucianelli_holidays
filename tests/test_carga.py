"""@file
Tests de la carga ágil: vacaciones aprobadas al guardar, quién las carga y las corrige, y "Guardar y nuevo".
"""
from datetime import date

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged


class CargaCommon(TransactionCase):
    """Una empresa con una persona con 14 días asignados y usuarios de cada rol."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.vacation = cls.env.ref("hr_crucianelli_holidays.leave_type_vacaciones_lct")
        cls.oficial = new_test_user(cls.env, login="carga_oficial", groups="hr_holidays.group_hr_holidays_user")
        cls.interno = new_test_user(cls.env, login="carga_interno", groups="base.group_user")
        cls.persona = cls.env["hr.employee"].create({
            "name": "Persona Tour Uno", "legajo": 9101, "user_id": cls.interno.id, "company_id": cls.company.id,
            "contract_date_start": "2025-01-02"})
        cls.asignacion = cls.env["hr.leave.allocation"]._lct_generate(2026, cls.persona)

    def _vacaciones(self, user, **vals):
        return self.env["hr.leave"].with_user(user).create({
            "employee_id": self.persona.id, "holiday_status_id": self.vacation.id,
            "request_date_from": "2027-01-18", "request_date_to": "2027-01-24", **vals})


@tagged("post_install", "-at_install")
class TestCargaVacaciones(CargaCommon):
    """Las vacaciones las define RR. HH."""

    def test_quedan_aprobadas_al_guardar(self):
        view = self.env.ref("hr_crucianelli_holidays.hr_leave_form_novedades")
        leave = self.env["hr.leave"].with_user(self.oficial).with_context(
            carga_novedades=True, default_employee_id=False)
        with Form(leave, view=view) as form:
            self.assertFalse(form.holiday_status_id, "RR. HH. elige el tipo, sea o no vacaciones")
            form.employee_id = self.persona
            form.holiday_status_id = self.vacation
            form.request_date_from = date(2027, 1, 18)
            form.request_date_to = date(2027, 1, 24)
        self.assertEqual(form.record.state, "validate")
        self.assertEqual(self.asignacion.lct_balance, 7)

    def test_el_oficial_corrige_las_fechas_ya_aprobadas(self):
        """Sin volver a aprobar, y con el saldo y el calendario al día."""
        leave = self._vacaciones(self.oficial)
        view = self.env.ref("hr_crucianelli_holidays.hr_leave_form_novedades")
        with Form(leave, view=view) as form:
            form.request_date_to = date(2027, 1, 27)
        self.assertEqual((leave.state, leave.number_of_days), ("validate", 10))
        self.assertEqual(self.asignacion.lct_balance, 4)
        ausencia = self.env["resource.calendar.leaves"].search([("holiday_id", "=", leave.id)])
        self.assertEqual(ausencia.date_to, leave.date_to)

    def _asignar_2025(self, creada, **vals):
        """Asigna 2025 creada antes o después que 2026: el orden no tiene que cambiar los saldos."""
        anterior = self.env["hr.leave.allocation"]._lct_generate(2025, self.persona)
        anterior.write(vals)
        self.env.flush_all()
        self.env.cr.execute("UPDATE hr_leave_allocation SET create_date = %s WHERE id = %s", (creada, anterior.id))
        self.env.invalidate_all()
        return anterior

    def _saldos(self, *asignaciones):
        self.env.invalidate_all()
        return [a.lct_balance for a in asignaciones]

    def test_un_anio_liquidado_no_se_vuelve_a_descontar(self):
        """2025 está pagado: las vacaciones salen de 2026 aunque 2025 se haya cargado después en Odoo."""
        anterior = self._asignar_2025("2099-01-01", lct_days_paid=14)
        self._vacaciones(self.oficial)
        self.assertEqual(self._saldos(anterior, self.asignacion), [0, 7])

    def test_se_descuenta_primero_el_anio_mas_viejo(self):
        for creada in ("2000-01-01", "2099-01-01"):
            with self.subTest(creada=creada), self.env.cr.savepoint() as savepoint:
                anterior = self._asignar_2025(creada, lct_days_paid=10)
                self._vacaciones(self.oficial)
                self.assertEqual(self._saldos(anterior, self.asignacion), [0, 11], "4 de 2025 y 3 de 2026")
                savepoint.rollback()
                self.env.invalidate_all()

    def test_no_se_toman_dias_ya_liquidados(self):
        self.asignacion.lct_days_paid = 10
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._vacaciones(self.oficial)
        self._vacaciones(self.oficial, request_date_to="2027-01-21")
        self.assertEqual(self._saldos(self.asignacion), [0])

    def test_el_empleado_no_se_carga_vacaciones(self):
        with self.assertRaises(AccessError):
            self._vacaciones(self.interno)

    def test_el_empleado_no_convierte_una_novedad_en_vacaciones(self):
        otra = self.env["hr.leave.type"].create({
            "name": "Con aprobación", "requires_allocation": False, "leave_validation_type": "hr"})
        leave = self._vacaciones(self.interno, holiday_status_id=otra.id)
        with self.assertRaises(AccessError):
            leave.write({"holiday_status_id": self.vacation.id})

    def test_el_oficial_corrige_el_saldo(self):
        self.asignacion.with_user(self.oficial).write({"number_of_days": 16})
        self.assertEqual(self.asignacion.lct_balance, 16)

    def test_asignar_un_anio_desde_los_saldos(self):
        """La asignación manual salió del menú diario y la tiene el oficial en la pantalla de saldos."""
        self.assertFalse(self.env.ref("hr_crucianelli_holidays.menu_lct_generate", raise_if_not_found=False))
        view = self.env.ref("hr_crucianelli_holidays.hr_leave_allocation_view_list_lct")
        arch = self.env["hr.leave.allocation"].with_user(self.oficial).get_view(view.id, "list")["arch"]
        self.assertIn(str(self.env.ref("hr_crucianelli_holidays.hr_lct_vacation_wizard_action").id), arch)
        wizard = self.env["hr.lct.vacation.wizard"].with_user(self.oficial).create({"year": 2025})
        wizard.action_generate()
        self.assertTrue(self.env["hr.leave.allocation"].search_count(
            [("employee_id", "=", self.persona.id), ("lct_year", "=", 2025)]))


@tagged("post_install", "-at_install")
class TestGuardarYNuevo(CargaCommon, HttpCase):
    """Dos novedades seguidas desde el formulario. Sin Chrome (el CI) se saltea."""

    def test_guardar_y_nuevo(self):
        self.env["hr.employee"].create({
            "name": "Persona Tour Dos", "legajo": 9102, "company_id": self.company.id,
            "contract_date_start": "2025-01-02"})
        # El tour carga las vacaciones con las fechas que propone el formulario, que son las de hoy
        self.asignacion.date_from = "2020-01-01"
        action = self.env.ref("hr_crucianelli_holidays.hr_leave_action_novedades")
        self.start_tour(f"/odoo/action-{action.id}", "hr_crucianelli_guardar_y_nuevo", login="carga_oficial")
        leaves = self.env["hr.leave"].search([("employee_id.legajo", "in", (9101, 9102))])
        self.assertEqual(sorted(leaves.employee_id.mapped("legajo")), [9101, 9102])
        self.assertEqual(set(leaves.mapped("state")), {"validate"})
        self.assertEqual(
            leaves.filtered("holiday_status_id.is_lct_vacation").employee_id, self.persona,
            "Unas vacaciones y una suspensión, desde el mismo formulario")
