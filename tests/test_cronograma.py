"""@file
Tests del aviso de 45 días y del cronograma de vacaciones por sector.
"""
from datetime import date, timedelta

from lxml import etree

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, HttpCase, tagged

from .test_carga import CargaCommon


class CronogramaCommon(CargaCommon):
    """Dos sectores: en Soldadura hay dos personas y una de vacaciones; en Pintura, una."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.soldadura, cls.pintura = cls.env["hr.department"].create([
            {"name": "Soldadura cronograma"}, {"name": "Pintura cronograma"}])
        cls.persona.department_id = cls.soldadura
        cls.otra, cls.companero = cls.env["hr.employee"].create([
            {"name": "Persona Tour Dos", "legajo": 9102, "contract_date_start": "2025-01-02",
             "department_id": cls.pintura.id},
            {"name": "Persona Tour Tres", "legajo": 9103, "contract_date_start": "2025-01-02",
             "department_id": cls.soldadura.id}])
        cls.env["hr.leave.allocation"]._lct_generate(2026, cls.otra)


@tagged("post_install", "-at_install")
class TestAvisoVacaciones(CronogramaCommon):
    """El aviso se registra por persona y se compara con el primer día."""

    def test_45_dias_justos_es_en_termino(self):
        leave = self._vacaciones(self.oficial)
        self.assertEqual(leave.vacation_notice_state, "missing")
        self.assertEqual(leave.vacation_notice_deadline, date(2026, 12, 4))
        leave.vacation_notice_date = "2026-12-04"
        self.assertEqual((leave.vacation_notice_days, leave.vacation_notice_state), (45, "ok"))
        leave.vacation_notice_date = "2026-12-05"
        self.assertEqual((leave.vacation_notice_days, leave.vacation_notice_state), (44, "late"))

    def test_otras_novedades_no_llevan_aviso(self):
        tipo = self.env["hr.leave.type"].create({"name": "Otra", "requires_allocation": False})
        self.assertFalse(self._vacaciones(self.oficial, holiday_status_id=tipo.id).vacation_notice_state)

    def test_cambiar_el_primer_dia_pide_avisar_de_nuevo(self):
        leave = self._vacaciones(self.oficial)
        leave.vacation_notice_date = "2026-12-01"
        leave.request_date_to = "2027-01-22"
        self.assertTrue(leave.vacation_notice_date, "Cambiar solo el final no invalida el aviso")
        leave.write({"request_date_from": "2027-01-19", "request_date_to": "2027-01-23"})
        self.assertEqual(leave.vacation_notice_state, "missing")
        self.assertIn("01/12/2026", leave.message_ids[0].body)
        leave.write({"request_date_from": "2027-01-20", "vacation_notice_date": "2026-12-02"})
        self.assertEqual(leave.vacation_notice_date, date(2026, 12, 2))

    def test_lo_registra_rrhh(self):
        leave = self._vacaciones(self.oficial)
        with self.assertRaises(AccessError):
            leave.with_user(self.interno).write({"vacation_notice_date": "2026-12-01"})

    def test_registrar_varios_avisos(self):
        hoy = fields.Date.context_today(self.persona)
        vacaciones = self._vacaciones(self.oficial) | self._vacaciones(self.oficial, employee_id=self.otra.id)
        tipo = self.env["hr.leave.type"].create({"name": "Otra", "requires_allocation": False})
        novedad = self._vacaciones(
            self.oficial, holiday_status_id=tipo.id, employee_id=self.companero.id)
        Wizard = self.env["hr.leave.notice.wizard"].with_user(self.oficial).with_context(
            active_model="hr.leave", active_ids=(vacaciones | novedad).ids)
        with Form(Wizard) as form:
            self.assertEqual(form.leave_count, 2, "La novedad que no es vacaciones queda afuera")
            form.date = hoy
        form.record.action_apply()
        self.assertEqual(set(vacaciones.mapped("vacation_notice_date")), {hoy})
        with Form(Wizard) as form:
            form.date = hoy + timedelta(days=1)
        with self.assertRaises(UserError):
            form.record.action_apply()


@tagged("post_install", "-at_install")
class TestCronograma(CronogramaCommon):
    """El cronograma por sector."""

    def _schedule(self, user, department=False, date_from="2027-01-01", date_to="2027-01-31"):
        data = self.env["hr.vacation.schedule"].with_user(user).get_schedule(date_from, date_to, department)
        ours = (self.soldadura | self.pintura).ids
        return {sector["id"]: sector for sector in data["sectors"] if sector["id"] in ours}

    def test_por_sector_y_dia(self):
        leave = self._vacaciones(self.oficial)
        self._vacaciones(self.oficial, employee_id=self.otra.id, request_date_from="2027-01-30",
                         request_date_to="2027-02-03")
        sectors = self._schedule(self.oficial)
        soldadura = sectors[self.soldadura.id]
        self.assertEqual([p["id"] for p in soldadura["people"]], self.persona.ids)
        self.assertEqual(soldadura["headcount"], 2)
        self.assertEqual(soldadura["away"], [0] * 17 + [1] * 7 + [0] * 7)
        self.assertEqual(soldadura["people"][0]["leaves"][0]["id"], leave.id)
        self.assertEqual(sum(sectors[self.pintura.id]["away"]), 2, "Las que siguen en febrero entran en los dos meses")
        self.assertEqual(set(self._schedule(self.oficial, self.pintura.id)), {self.pintura.id})
        leave.action_refuse()
        self.assertNotIn(self.soldadura.id, self._schedule(self.oficial))

    def test_cada_uno_ve_lo_que_ya_puede_ver(self):
        self._vacaciones(self.oficial, employee_id=self.otra.id)
        ajenas = self._schedule(self.interno)
        self.assertFalse(ajenas)

    def test_periodo_invalido(self):
        with self.assertRaises(UserError):
            self._schedule(self.oficial, date_from="2027-02-01", date_to="2027-01-01")
        with self.assertRaises(UserError):
            self._schedule(self.oficial, date_from="2020-01-01", date_to="2027-01-01")


@tagged("post_install", "-at_install")
class TestCronogramaPantalla(CronogramaCommon, HttpCase):
    """La pantalla, con el usuario de RR. HH."""

    def test_tour(self):
        inicio = fields.Date.context_today(self.persona).replace(day=1)
        self.env["hr.leave.allocation"].search([("employee_id", "in", (self.persona | self.otra).ids)]).date_from = \
            inicio - timedelta(days=1)
        self._vacaciones(self.oficial, request_date_from=inicio + timedelta(days=9),
                         request_date_to=inicio + timedelta(days=15))
        self.start_tour(
            "/odoo/action-hr_crucianelli_holidays.hr_vacation_schedule_action", "hr_cronograma_vacaciones",
            login="carga_oficial")

    def test_boton_registrar_aviso(self):
        """La lista de `hr_holidays` esconde los botones que no conoce: el del aviso se ve si hay vacaciones elegidas."""
        view = self.env.ref("hr_crucianelli_holidays.hr_leave_list_novedades")
        arch = etree.fromstring(self.env["hr.leave"].with_user(self.oficial).get_view(view.id, "list")["arch"])
        self.assertEqual(arch.get("js_class"), "hr_novedad_list")
        self.assertIn("Registrar aviso", arch.xpath("//header/button/@string"))
        leave = self._vacaciones(self.oficial)
        suspension = self.env.ref("hr_crucianelli_holidays.leave_type_suspension")
        self._vacaciones(self.oficial, employee_id=self.otra.id, holiday_status_id=suspension.id)
        self.start_tour(
            "/odoo/action-hr_crucianelli_holidays.hr_leave_action_novedades", "hr_registrar_aviso",
            login="carga_oficial")
        self.assertEqual(leave.vacation_notice_date, fields.Date.context_today(leave))
