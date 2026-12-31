"""@file
Tests del cierre de fábrica: quién se carga, quién queda para revisar y qué pasa al editarlo.
"""
from datetime import date, datetime

from freezegun import freeze_time

from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

FIN = date(2027, 1, 31)


@tagged("post_install", "-at_install")
class TestCierre(TransactionCase):
    """Un cierre que termina el 31/01/2027, con las vacaciones de 2026."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Empresa Cierre"})
        cls.oficial = new_test_user(
            cls.env, login="cierre_oficial", groups="hr_holidays.group_hr_holidays_user",
            company_id=cls.company.id, company_ids=[(6, 0, cls.company.ids)])
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.company.ids))
        cls.env.user.company_ids |= cls.company
        cls.vacation = cls.env.ref("hr_crucianelli_holidays.leave_type_vacaciones_lct")
        cls.sick = cls.env.ref("hr_crucianelli_holidays.leave_type_enfermedad")
        cls.planta, cls.oficina = cls.env["hr.department"].create([
            {"name": "Planta cierre", "company_id": cls.company.id},
            {"name": "Oficina cierre", "company_id": cls.company.id}])
        cls.linea = cls.env["hr.department"].create({
            "name": "Línea cierre", "parent_id": cls.planta.id, "company_id": cls.company.id})
        # 14, 21 y 28 días según la antigüedad
        cls.nuevo = cls._persona(9201, "2024-03-01")
        cls.medio = cls._persona(9202, "2019-03-01")
        cls.viejo = cls._persona(9203, "2012-03-01")
        cls._asignar(cls.nuevo | cls.medio | cls.viejo)

    @classmethod
    def _persona(cls, legajo, ingreso, department=None):
        return cls.env["hr.employee"].create({
            "name": f"Persona Cierre {legajo}", "legajo": legajo, "company_id": cls.company.id,
            "department_id": (department or cls.linea).id, "contract_date_start": ingreso})

    @classmethod
    def _asignar(cls, employees, year=2026):
        return cls.env["hr.leave.allocation"]._lct_generate(year, employees)

    def _novedad(self, employee, desde, hasta, tipo=None):
        return self.env["hr.leave"].create({
            "employee_id": employee.id, "holiday_status_id": (tipo or self.vacation).id,
            "request_date_from": desde, "request_date_to": hasta})

    def _cierre(self, **vals):
        closure = self.env["hr.vacation.closure"].with_user(self.oficial).create({
            "name": "Cierre de prueba", "date_end": FIN, "company_ids": [(6, 0, self.company.ids)], **vals})
        closure.action_calculate()
        return closure

    def _linea(self, closure, employee):
        return closure.line_ids.filtered(lambda line: line.employee_id == employee)

    def _saldo(self, employee, year=2026):
        self.env.invalidate_all()  # el saldo guardado en memoria no se entera de las vacaciones nuevas
        return self.env["hr.leave.allocation"].search(
            [("employee_id", "=", employee.id), ("lct_year", "=", year)]).lct_balance

    def test_todos_terminan_el_mismo_dia(self):
        """El caso de enero de 2027 del issue #12: 14 días desde el 18, 21 desde el 11 y 28 desde el 4."""
        closure = self._cierre()
        self.assertEqual(closure.year, 2026, "En enero se toman las del año anterior")
        esperado = {self.nuevo: date(2027, 1, 18), self.medio: date(2027, 1, 11), self.viejo: date(2027, 1, 4)}
        self.assertEqual({line.employee_id: line.date_from for line in closure.load_line_ids}, esperado)
        self.assertFalse(closure.line_ids.leave_id, "Calcular no carga nada")
        closure.action_load()
        self.assertEqual((closure.done_count, closure.pending_count, closure.review_count), (3, 0, 0))
        for employee, desde in esperado.items():
            leave = self._linea(closure, employee).leave_id
            self.assertEqual((leave.request_date_from, leave.request_date_to), (desde, FIN))
            self.assertEqual((leave.state, leave.vacation_notice_state), ("validate", "missing"))
            self.assertEqual(self._saldo(employee), 0)
        closure.action_calculate()
        closure.action_load()
        self.assertEqual(self.env["hr.leave"].search_count(
            [("employee_id", "in", [e.id for e in esperado])]), 3, "Volver a cargar no duplica")

    def test_si_el_saldo_no_coincide_queda_para_revisar(self):
        """Opción B del issue #12: con saldo parcial o cero no se carga nada."""
        self._novedad(self.nuevo, "2026-11-02", "2026-11-06")
        self._novedad(self.medio, "2026-11-02", "2026-11-22")
        sin_asignar = self._persona(9204, "2024-03-01")
        con_anterior = self._persona(9205, "2024-03-01")
        self._asignar(con_anterior, 2025)
        self._asignar(con_anterior)
        closure = self._cierre()
        self.assertEqual(closure.review_line_ids.employee_id,
                         self.nuevo | self.medio | sin_asignar | con_anterior)
        self.assertEqual(self._linea(closure, self.nuevo).reason, "Le quedan 9 de 14 días")
        self.assertEqual(self._linea(closure, self.medio).reason, "No le quedan días de 2026")
        self.assertIn("No tiene asignadas", self._linea(closure, sin_asignar).reason)
        self.assertIn("años anteriores", self._linea(closure, con_anterior).reason)
        closure.action_load()
        self.assertEqual(closure.line_ids.leave_id.employee_id, self.viejo)
        self.assertEqual(self._saldo(self.nuevo), 9)

    def test_avisa_si_el_primer_dia_ya_paso(self):
        """No lo impide, porque se puede cargar tarde, pero se ve antes de confirmar."""
        with freeze_time("2027-01-12"):
            closure = self._cierre()
        self.assertEqual({line.employee_id: bool(line.reason) for line in closure.load_line_ids},
                         {self.nuevo: False, self.medio: True, self.viejo: True})

    def test_dias_liquidados_del_mismo_anio(self):
        self.env["hr.leave.allocation"].search(
            [("employee_id", "=", self.nuevo.id), ("lct_year", "=", 2026)]).lct_days_paid = 4
        self.assertEqual(self._linea(self._cierre(), self.nuevo).reason, "Le quedan 10 de 14 días")

    def test_un_anio_anterior_liquidado_no_se_mezcla(self):
        """Odoo descuenta de la asignación creada última y no sabe de días liquidados. Si iba a descontar de 2025,
        la persona queda para revisar y con los saldos intactos, sin frenar a las demás."""
        bien, mal = self._persona(9206, "2024-03-01"), self._persona(9207, "2024-03-01")
        for employee, ultima in ((bien, 2026), (mal, 2025)):
            for year in (2025, 2026):
                allocation = self._asignar(employee, year)
                if year == 2025:
                    allocation.lct_days_paid = allocation.number_of_days
                self.env.flush_all()
                self.env.cr.execute(
                    "UPDATE hr_leave_allocation SET create_date = %s WHERE id = %s",
                    (datetime(2026, 10, 2 if year == ultima else 1), allocation.id))
        self.env.invalidate_all()
        closure = self._cierre()
        self.assertFalse(closure.review_count, "Lo liquidado de 2025 no cuenta como saldo")
        closure.action_load()
        self.assertEqual((self._saldo(bien), self._saldo(bien, 2025)), (0, 0))
        self.assertEqual(closure.review_line_ids.employee_id, mal)
        self.assertIn("otro año", closure.review_line_ids.reason)
        self.assertFalse(closure.review_line_ids.leave_id)
        self.assertEqual((self._saldo(mal), self._saldo(mal, 2025)), (14, 0))
        self.assertEqual(closure.done_count, 4)

    def test_novedad_superpuesta_y_baja_programada(self):
        self._novedad(self.nuevo, "2027-01-18", "2027-01-20", self.sick)
        self.env["hr.employee.departure"].create({
            "employee_id": self.medio.id, "date": "2027-01-15",
            "reason_id": self.env["hr.departure.reason"].search([], limit=1).id})
        self._novedad(self.viejo, "2026-12-31", "2026-12-31", self.sick)
        closure = self._cierre()
        self.assertIn("18/01/2027 al 20/01/2027", self._linea(closure, self.nuevo).reason)
        self.assertIn("baja programada", self._linea(closure, self.medio).reason)
        self.assertEqual(self._linea(closure, self.viejo).state, "ready", "Terminó antes de empezar")

    def test_exclusiones(self):
        """Un sector completo, con sus subsectores, y personas puntuales."""
        aparte = self._persona(9207, "2024-03-01", self.oficina)
        otro = self._persona(9208, "2024-03-01", self.oficina)
        self._asignar(aparte | otro)
        closure = self._cierre(
            excluded_department_ids=[(6, 0, self.planta.ids)], excluded_employee_ids=[(6, 0, otro.ids)])
        self.assertEqual(closure.line_ids.employee_id, aparte)

    def test_editar_un_cierre_cargado(self):
        """Cambia el último día y sale una persona: se corrigen las fechas y le vuelven los días."""
        closure = self._cierre()
        closure.action_load()
        manual = self._linea(closure, self.viejo).leave_id
        manual.with_user(self.oficial).write({"request_date_from": "2027-01-11", "request_date_to": "2027-01-31"})
        leave = self._linea(closure, self.nuevo).leave_id
        leave.vacation_notice_date = "2026-11-20"
        closure.write({"date_end": "2027-02-07", "excluded_employee_ids": [(4, self.medio.id)]})
        self.assertFalse(closure.calculated)
        with self.assertRaises(UserError):
            closure.action_load()
        closure.action_calculate()
        self.assertEqual({line.employee_id: line.state for line in closure.line_ids},
                         {self.nuevo: "move", self.medio: "remove", self.viejo: "done"})
        self.assertEqual(leave.request_date_to, FIN, "Hasta cargar no cambia nada")
        closure.action_load()
        self.assertEqual((leave.request_date_from, leave.request_date_to), (date(2027, 1, 25), date(2027, 2, 7)))
        self.assertEqual((leave.state, leave.vacation_notice_state), ("validate", "missing"))
        self.assertEqual(manual.request_date_to, FIN, "Lo corregido a mano no se toca")
        self.assertEqual((self._saldo(self.nuevo), self._saldo(self.medio)), (0, 21))
        self.assertEqual(closure.line_ids.employee_id, self.nuevo | self.viejo)
        # Vuelve a entrar
        closure.excluded_employee_ids = False
        closure.action_calculate()
        closure.action_load()
        line = self._linea(closure, self.medio)
        self.assertEqual((line.state, line.reason, self._saldo(self.medio)), ("done", False, 0))

    def test_rechazada_a_mano_no_se_vuelve_a_cargar(self):
        closure = self._cierre()
        closure.action_load()
        self._linea(closure, self.nuevo).leave_id.action_refuse()
        closure.action_calculate()
        closure.action_load()
        self.assertEqual(self._linea(closure, self.nuevo).state, "review")
        self.assertEqual(self._saldo(self.nuevo), 14)

    def test_un_rechazo_de_odoo_no_frena_al_resto(self):
        self.vacation.max_days = 21
        closure = self._cierre()
        closure.action_load()
        self.assertEqual(closure.line_ids.leave_id.employee_id, self.nuevo | self.medio)
        self.assertIn("admite hasta 21 días", self._linea(closure, self.viejo).reason)
        self.assertEqual(self._saldo(self.viejo), 28)

    def test_no_se_borra_ni_cambia_de_anio_con_vacaciones_cargadas(self):
        closure = self._cierre()
        closure.action_load()
        with self.assertRaises(UserError):
            closure.unlink()
        with self.assertRaises(UserError):
            closure.year = 2025

    def test_quien_puede(self):
        closure = self._cierre()
        self.assertFalse(closure.line_ids.has_access("write"), "La lista la arma Odoo")
        responsable = new_test_user(
            self.env, login="cierre_responsable", groups="hr_holidays.group_hr_holidays_responsible",
            company_id=self.company.id, company_ids=[(6, 0, self.company.ids)])
        with self.assertRaises(AccessError):
            closure.with_user(responsable).action_calculate()
        with self.assertRaises(AccessError):
            closure.with_user(responsable).read(["name"])

    def test_multiempresa(self):
        """Un cierre de dos empresas no se ve ni se calcula con una sola elegida."""
        otra = self.env["res.company"].create({"name": "Otra Empresa Cierre"})
        self.oficial.company_ids |= otra
        ajeno = self.env["hr.employee"].create({
            "name": "Persona Cierre Ajena", "legajo": 9210, "company_id": otra.id,
            "contract_date_start": "2024-03-01"})
        self._asignar(ajeno)
        Closure = self.env["hr.vacation.closure"].with_user(self.oficial)
        ambas = Closure.with_context(allowed_company_ids=(self.company | otra).ids)
        closure = ambas.create({"date_end": FIN, "company_ids": [(6, 0, (self.company | otra).ids)]})
        closure.action_calculate()
        self.assertIn(ajeno, closure.line_ids.employee_id)
        closure.action_load()
        self.assertEqual(closure.done_count, 4)
        self.assertNotIn(closure.id, Closure.with_context(allowed_company_ids=self.company.ids).search([]).ids)

    def test_formulario(self):
        """La pantalla, con el usuario de RR. HH.: el botón está en Saldos y el año se propone solo."""
        view = self.env.ref("hr_crucianelli_holidays.hr_leave_allocation_view_list_lct")
        arch = self.env["hr.leave.allocation"].with_user(self.oficial).get_view(view.id, "list")["arch"]
        self.assertIn("Cierre de fábrica", arch)
        with Form(self.env["hr.vacation.closure"].with_user(self.oficial)) as form:
            form.date_end = FIN
            self.assertEqual(form.year, 2026)
            form.date_end = date(2026, 12, 31)
            self.assertEqual(form.year, 2026)
            form.excluded_employee_ids.add(self.nuevo)
        form.record.action_calculate()
        self.assertNotIn(self.nuevo, form.record.line_ids.employee_id)
