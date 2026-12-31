"""@file
Tests de vacaciones LCT (escala, proporcional, asignación anual y saldo), tipos de novedad y ausentismo.
"""
from datetime import date, datetime

from psycopg2 import IntegrityError

from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

TZ = "America/Argentina/Cordoba"


@tagged("post_install", "-at_install")
class TestHolidays(TransactionCase):
    """Novedades y vacaciones según la LCT."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Empresa Vacaciones"})
        cls.env.user.company_ids |= cls.company
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=cls.company.ids))
        cls.calendar = cls.env["resource.calendar"].create({
            "name": "8 a 16", "tz": TZ, "company_id": cls.company.id,
            "attendance_ids": [
                (0, 0, {"name": f"día {d}", "dayofweek": str(d), "hour_from": 8, "hour_to": 16,
                        "day_period": "morning"})
                for d in range(5)
            ],
        })
        cls.company.resource_calendar_id = cls.calendar
        cls.Allocation = cls.env["hr.leave.allocation"]
        cls.vacation = cls.env.ref("hr_crucianelli_holidays.leave_type_vacaciones_lct")
        cls.sick = cls.env.ref("hr_crucianelli_holidays.leave_type_enfermedad")

    def _employee(self, start, legajo=0, **vals):
        return self.env["hr.employee"].create({
            "name": f"Persona {legajo or start}", "legajo": legajo, "company_id": self.company.id, "tz": TZ,
            "resource_calendar_id": self.calendar.id, "contract_date_start": start, **vals})

    def test_carga_novedades_desde_planilla(self):
        action = self.env.ref("hr_crucianelli_holidays.hr_leave_action_novedades")
        view = self.env.ref("hr_crucianelli_holidays.hr_leave_form_novedades")
        self.assertEqual(action.views[1], (view.id, "form"))
        employee = self._employee(date(2024, 1, 1), legajo=8123)
        leave = self.env["hr.leave"].with_context(carga_novedades=True, default_employee_id=False)
        defaults = leave.default_get(["employee_id", "holiday_status_id"])
        self.assertFalse(defaults.get("employee_id"))
        self.assertFalse(defaults.get("holiday_status_id"))
        with Form(leave, view=view) as form:
            form.employee_id = employee
            form.holiday_status_id = self.sick
            form.request_date_from = date(2026, 12, 14)
            form.request_date_to = date(2026, 12, 15)
            form.name = "Observaciones de prueba"
        novedad = form.record
        self.assertEqual(novedad.state, "validate")
        self.assertEqual(novedad.number_of_days, 2)
        self.assertEqual(novedad.employee_legajo, 8123)
        self.assertEqual(novedad.name, "Observaciones de prueba")

    def test_carga_novedad_por_horas_con_comprobante(self):
        employee = self._employee(date(2024, 1, 1))
        view = self.env.ref("hr_crucianelli_holidays.hr_leave_form_novedades")
        leave = self.env["hr.leave"].with_context(carga_novedades=True, default_employee_id=False)
        attachment = self.env["ir.attachment"].create({
            "name": "comprobante-ficticio.txt", "raw": b"Comprobante ficticio", "res_model": "hr.leave",
        })
        with Form(leave, view=view) as form:
            form.employee_id = employee
            form.holiday_status_id = self.env.ref("hr_crucianelli_holidays.leave_type_permiso_medico")
            form.request_date_from = date(2026, 12, 16)
            form.request_date_to = date(2026, 12, 16)
            form.request_hour_from = 9
            form.request_hour_to = 10.5
            form.supported_attachment_ids.add(attachment)
        self.assertEqual(form.record.state, "validate")
        self.assertEqual(form.record.number_of_hours, 1.5)
        self.assertIn(attachment, form.record.attachment_ids)

    def test_busqueda_colaborador_novedades(self):
        employee = self._employee(date(2024, 1, 1), legajo=8124, identification_id="987654321")
        officer = new_test_user(self.env, login="oficial_carga_novedades", groups="hr_holidays.group_hr_holidays_user",
                                company_id=self.company.id, company_ids=[(6, 0, self.company.ids)])
        employees = self.env["hr.employee"].with_user(officer).with_context(buscar_colaborador_novedades=True)
        self.assertIn(employee.id, dict(employees.name_search("0008124")))
        self.assertIn(employee.id, dict(employees.name_search("987654321")))
        self.assertIn(self.company.name, dict(employees.name_search("8124"))[employee.id])
        self.assertNotIn(employee.id, dict(employees.with_context(buscar_colaborador_novedades=False).name_search("987654321")))
        basic = new_test_user(self.env, login="empleado_sin_acceso_dni", groups="base.group_user",
                              company_id=self.company.id, company_ids=[(6, 0, self.company.ids)])
        self.assertNotIn(employee.id, dict(employees.with_user(basic).name_search("987654321")))
        responsible = new_test_user(
            self.env, login="responsable_busqueda_novedades", groups="hr_holidays.group_hr_holidays_responsible",
            company_id=self.company.id, company_ids=[(6, 0, self.company.ids)],
        )
        employee.leave_manager_id = responsible
        scoped = employees.with_user(responsible)
        label = dict(scoped.name_search("0008124"))[employee.id]
        self.assertIn("8124", label)
        self.assertIn(self.company.name, label)
        self.assertNotIn(employee.id, dict(scoped.name_search("987654321")))

    def test_escala_por_antiguedad(self):
        cases = {
            date(2024, 3, 1): 14,     # menos de 5 años
            date(2021, 12, 31): 14,   # 5 años justos al 31/12/2026: todavía no supera los 5
            date(2021, 12, 30): 21,   # más de 5 años por un día
            date(2016, 6, 1): 28,     # más de 10
            date(2006, 12, 31): 28,   # 20 años justos
            date(2006, 12, 30): 35,   # más de 20
        }
        for start, expected in cases.items():
            employee = self._employee(start)
            self.assertEqual(employee._lct_vacation_days(2026)[0], expected, start)

    def test_ingreso_en_el_anio(self):
        # Ingresó en marzo: trabajó más de la mitad de los días hábiles
        self.assertEqual(self._employee(date(2026, 3, 2))._lct_vacation_days(2026)[0], 14)
        # Ingresó el 1/10/2026: 66 días hábiles hasta el 31/12 → 3 días (1 cada 20)
        employee = self._employee(date(2026, 10, 1))
        self.assertEqual(employee._lct_workdays(date(2026, 10, 1), date(2026, 12, 31)), 66)
        self.assertEqual(employee._lct_vacation_days(2026)[0], 3)

    def test_sin_fecha_o_ingreso_posterior(self):
        self.assertEqual(self._employee(False)._lct_vacation_days(2026)[0], 0)
        self.assertEqual(self._employee(date(2027, 2, 1))._lct_vacation_days(2026)[0], 0)

    def test_antiguedad_reconocida(self):
        employee = self._employee(date(2024, 3, 1), seniority_date=date(2010, 5, 1))
        self.assertEqual(employee._lct_vacation_days(2026)[0], 28)

    def test_asignacion_anual(self):
        veteran = self._employee(date(2015, 1, 5), legajo=701)
        recent = self._employee(date(2025, 2, 3), legajo=702)
        future = self._employee(date(2027, 1, 4), legajo=703)
        created = self.Allocation._lct_generate(2026)
        by_employee = {allocation.employee_id: allocation for allocation in created}
        self.assertEqual(set(by_employee), {veteran, recent})
        self.assertNotIn(future, by_employee)
        self.assertEqual(by_employee[veteran].number_of_days, 28)
        self.assertEqual(by_employee[recent].number_of_days, 14)
        allocation = by_employee[veteran]
        self.assertEqual(
            (allocation.state, allocation.lct_year, allocation.holiday_status_id, allocation.date_from),
            ("validate", 2026, self.vacation, date(2026, 10, 1)))
        # No se repiten al volver a correr
        self.assertFalse(self.Allocation._lct_generate(2026))
        # El año siguiente es otra asignación
        self.assertEqual(len(self.Allocation._lct_generate(2027)), 3)

    def test_una_asignacion_por_anio(self):
        employee = self._employee(date(2015, 1, 5), legajo=704)
        allocation = self.Allocation._lct_generate(2026, employee)
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            allocation.copy({"lct_year": 2026})

    def test_saldo_y_dias_corridos(self):
        employee = self._employee(date(2015, 1, 5), legajo=705)
        allocation = self.Allocation._lct_generate(2026, employee)
        # Lunes 2/11/2026 a domingo 15/11/2026: 14 días corridos, aunque sólo 10 son hábiles
        leave = self.env["hr.leave"].with_context(leave_skip_date_check=True).create({
            "name": "Vacaciones", "employee_id": employee.id, "holiday_status_id": self.vacation.id,
            "request_date_from": date(2026, 11, 2), "request_date_to": date(2026, 11, 15),
        })
        self.assertEqual(leave.number_of_days, 14)
        leave.action_approve()
        self.assertEqual(leave.state, "validate")
        allocation.invalidate_recordset()
        self.assertEqual((allocation.lct_days_taken, allocation.lct_balance), (14, 14))
        allocation.lct_days_paid = 4
        self.assertEqual(allocation.lct_balance, 10)

    def test_tipos_de_novedad(self):
        types = self.env["hr.leave.type"].search([("code", "!=", False)])
        self.assertEqual(
            set(types.mapped("code")), {
                "VAC", "ENF", "ART", "PERM_MED", "LIC_ESP", "SUSP", "FALTA", "CAPAC",
                "LIC_NAC", "LIC_MAT", "LIC_FALL", "LIC_FALL_HNO", "LIC_EXAM", "VIAJE", "HO"})
        marriage = self.env.ref("hr_crucianelli_holidays.leave_type_licencia_matrimonio")
        self.assertEqual((marriage.max_days, marriage.request_unit), (10, "natural_day"))
        home_office = self.env.ref("hr_crucianelli_holidays.leave_type_home_office")
        self.assertEqual(home_office.time_type, "other")
        self.assertFalse(home_office.counts_as_absenteeism)
        self.assertTrue(self.sick.support_document)
        self.assertFalse(self.vacation.counts_as_absenteeism)
        with self.assertRaises(IntegrityError), mute_logger("odoo.sql_db"), self.env.cr.savepoint():
            self.env["hr.leave.type"].create({"name": "Otra", "code": "ENF", "company_id": False})

    def test_ausentismo(self):
        employees = self.env["hr.employee"]
        for i in range(4):
            employees |= self._employee(date(2020, 1, 6), legajo=710 + i)
        Leave = self.env["hr.leave"].with_context(leave_skip_date_check=True)
        # Semana del 2 al 6/11/2026: 4 personas × 40 hs = 160 hs teóricas
        sick = Leave.create({
            "name": "Enfermedad", "employee_id": employees[0].id, "holiday_status_id": self.sick.id,
            "request_date_from": date(2026, 11, 3), "request_date_to": date(2026, 11, 4),
        })
        # Las novedades se cargan sin validación: quedan aprobadas al guardar.
        self.assertEqual(sick.state, "validate")
        # Vacaciones: no cuentan. Hace falta la asignación.
        self.Allocation._lct_generate(2026, employees[1])
        vacation = Leave.create({
            "name": "Vacaciones", "employee_id": employees[1].id, "holiday_status_id": self.vacation.id,
            "request_date_from": date(2026, 11, 2), "request_date_to": date(2026, 11, 6),
        })
        self.assertEqual(vacation.state, "validate")
        # Rechazada: no cuenta
        Leave.create({
            "name": "Enfermedad", "employee_id": employees[2].id, "holiday_status_id": self.sick.id,
            "request_date_from": date(2026, 11, 5), "request_date_to": date(2026, 11, 5),
        }).action_refuse()
        report = self.env["hr.absenteeism.report"].create({
            "date_from": date(2026, 11, 2), "date_to": date(2026, 11, 6),
            "company_ids": [(6, 0, self.company.ids)]})
        self.assertEqual(report.headcount, 4)
        self.assertEqual(report.expected_hours, 160)
        self.assertEqual(report.lost_hours, 16)
        self.assertAlmostEqual(report.rate, 10.0, places=2)
        self.assertIn("Ausencia por enfermedad", report.detail)
        # Recorte al período: sólo el 3/11
        report.date_to = date(2026, 11, 3)
        self.assertEqual((report.expected_hours, report.lost_hours), (64, 8))
        self.assertEqual(self.env["hr.leave"].search(report._leave_domain(report._employees())), sick)
        self.assertLess(datetime(2026, 11, 3), sick.date_to)

    def _sick_leave(self, employee, day_from, day_to):
        return self.env["hr.leave"].with_context(leave_skip_date_check=True).create({
            "name": "Gripe", "employee_id": employee.id, "holiday_status_id": self.sick.id,
            "request_date_from": day_from, "request_date_to": day_to})

    def test_novedades_por_dia(self):
        employee = self._employee(date(2020, 1, 1), legajo=811)
        other_employee = self._employee(date(2020, 1, 1), legajo=812)
        first = date(2026, 11, 2)
        last = date(2026, 11, 4)
        illness = self._sick_leave(employee, first, last)
        refused = self._sick_leave(other_employee, last, last)
        refused.action_refuse()
        self.Allocation._lct_generate(2026, other_employee)
        vacation = self.env["hr.leave"].with_context(leave_skip_date_check=True).create({
            "employee_id": other_employee.id, "holiday_status_id": self.vacation.id,
            "request_date_from": date(2026, 11, 5), "request_date_to": date(2026, 11, 6),
        })
        wizard = self.env["hr.novedades.dia"].new({"fecha": first})
        self.assertEqual(wizard.novedad_ids._origin, illness)
        wizard.fecha = last
        self.assertEqual(wizard.novedad_ids._origin, illness)
        self.assertEqual(wizard.cantidad, 1)
        wizard.incluir_cerradas = True
        self.assertEqual(set(wizard.novedad_ids._origin), {illness, refused})
        self.assertEqual(wizard.cantidad, 2)
        wizard.fecha = date(2026, 11, 5)
        self.assertEqual(wizard.novedad_ids._origin, vacation)
        wizard.fecha = date(2026, 11, 7)
        self.assertFalse(wizard.novedad_ids)
        self.assertEqual(wizard.cantidad, 0)

        wizard.tipo_id = self.vacation
        wizard.fecha = last
        self.assertFalse(wizard.novedad_ids, "Ese día solo hay una enfermedad")
        wizard.fecha = date(2026, 11, 6)
        self.assertEqual(wizard.novedad_ids._origin, vacation)
        wizard.tipo_id = self.sick
        self.assertFalse(wizard.novedad_ids)

    def test_certificado_vencido(self):
        employee = self._employee(date(2020, 1, 1), legajo=31)
        old = self._sick_leave(employee, date(2026, 11, 2), date(2026, 11, 3))
        future = self._sick_leave(employee, date(2099, 1, 5), date(2099, 1, 5))
        self.assertTrue(old.certificate_overdue)
        self.assertFalse(future.certificate_overdue)
        overdue = self.env["hr.leave"].search([("certificate_overdue", "=", True), ("employee_id", "=", employee.id)])
        self.assertEqual(overdue, old)
        self.env["ir.attachment"].create({
            "name": "certificado.pdf", "res_model": "hr.leave", "res_id": old.id, "raw": b"x"})
        old.invalidate_recordset()
        self.assertFalse(old.certificate_overdue)

    def test_pasar_a_injustificada(self):
        employee = self._employee(date(2020, 1, 1), legajo=32)
        leave = self._sick_leave(employee, date(2026, 11, 2), date(2026, 11, 3))
        action = leave.action_mark_unjustified()
        falta = self.env["hr.leave"].browse(action["res_id"])
        self.assertEqual(leave.state, "refuse")
        self.assertEqual(falta.state, "validate")
        self.assertTrue(falta.holiday_status_id.is_unjustified)
        self.assertEqual((falta.request_date_from, falta.request_date_to), (date(2026, 11, 2), date(2026, 11, 3)))
        with self.assertRaises(UserError):
            falta.action_mark_unjustified()

    def test_menus_de_novedades(self):
        self.env["res.lang"]._activate_lang("es_AR")
        root = self.env.ref("hr_holidays.menu_hr_holidays_root").with_context(lang="es_AR")
        root.name = "Vacaciones"
        self.env["hr.leave.type"]._rename_time_off_menus()
        self.assertEqual(root.name, "Novedades")

    def test_un_solo_menu_para_cargar(self):
        """Novedades y vacaciones entran por el mismo lugar y no quedan los menús del estándar que lo repiten."""
        officer = new_test_user(self.env, login="oficial_menus", groups="hr_holidays.group_hr_holidays_user")
        root = self.env.ref("hr_holidays.menu_hr_holidays_root")
        menus = self.env["ir.ui.menu"].with_user(officer)
        visibles = menus.search([("parent_id", "=", root.id)])
        self.assertEqual(visibles.mapped("name")[:4], [
            "Novedades", "Novedades por día", "Cronograma de vacaciones", "Saldos de vacaciones"])
        for name in ("my_leaves", "dashboard", "management"):
            self.assertNotIn(self.env.ref(f"hr_holidays.menu_hr_holidays_{name}"), visibles)
        novedades = self.env.ref("hr_crucianelli_holidays.hr_leave_action_novedades")
        self.assertNotIn("is_lct_vacation", novedades.domain)
        # Un empleado sin permisos de Novedades no tiene nada para hacer ahí: no ve la aplicación
        basic = new_test_user(self.env, login="empleado_menus", groups="base.group_user")
        self.assertNotIn(root.id, self.env["ir.ui.menu"].with_user(basic).load_menus(False))

    def test_tope_de_dias(self):
        employee = self._employee(date(2020, 1, 1), legajo=33)
        self.sick.max_days = 2
        self._sick_leave(employee, date(2026, 11, 2), date(2026, 11, 3))
        with self.assertRaises(ValidationError):
            self._sick_leave(employee, date(2026, 11, 9), date(2026, 11, 11))

    def test_saldo_en_la_ficha(self):
        """La ficha muestra el saldo por año, igual que la pantalla de saldos (issue #6)."""
        employee = self._employee(date(2024, 3, 1))
        self.assertFalse(employee.lct_allocation_ids, "sin asignaciones no muestra ninguna")
        self.assertEqual(employee.lct_balance_total, 0)
        anterior = self.Allocation._lct_generate(2025, employee)
        actual = self.Allocation._lct_generate(2026, employee)
        anterior.lct_days_paid = anterior.number_of_days  # año agotado: se muestra con saldo 0
        employee.invalidate_recordset(["lct_allocation_ids", "lct_balance_total"])
        self.assertEqual(employee.lct_allocation_ids, actual | anterior)
        self.assertEqual(employee.lct_allocation_ids[0], actual, "el año más nuevo primero")
        self.assertEqual(anterior.lct_balance, 0)
        self.assertEqual(employee.lct_balance_total, actual.lct_balance)
        action = employee.action_open_lct_allocations()
        self.assertEqual(self.Allocation.search(action["domain"]), employee.lct_allocation_ids)

    def test_saldo_en_la_ficha_sin_permiso(self):
        """Quien no ve las ausencias de los demás no ve el saldo en la ficha."""
        rrhh = new_test_user(self.env, login="rrhh_sin_ausencias", groups="hr.group_hr_user",
                             company_ids=[(6, 0, self.company.ids)], company_id=self.company.id)
        employee = self._employee(date(2024, 3, 1))
        self.assertNotIn("lct_allocation_ids", employee.with_user(rrhh).fields_get())
