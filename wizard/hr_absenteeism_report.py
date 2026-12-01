"""@file
Indicador de ausentismo de un período.

Ausentismo = horas perdidas / horas laborables teóricas × 100.
- Horas teóricas: las del horario de cada persona en el período (sin feriados), desde su ingreso y hasta
  su egreso si caen adentro.
- Horas perdidas: las de las ausencias aprobadas cuyo tipo cuenta para el ausentismo, recortadas al período.
  Vacaciones y capacitación no cuentan.
"""
from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models


class HrAbsenteeismReport(models.TransientModel):
    """Ausentismo de un período, total y por tipo de novedad."""

    _name = "hr.absenteeism.report"
    _description = "Indicador de ausentismo"

    date_from = fields.Date(
        string="Desde", required=True, default=lambda self: fields.Date.context_today(self).replace(day=1))
    date_to = fields.Date(string="Hasta", required=True, default=fields.Date.context_today)
    company_ids = fields.Many2many(
        "res.company", string="Empresas", required=True, default=lambda self: self.env.companies)
    department_id = fields.Many2one("hr.department", string="Sector", help="Vacío: todos. Incluye sus subsectores.")

    headcount = fields.Integer(string="Personas", compute="_compute_absenteeism")
    expected_hours = fields.Float(string="Horas laborables teóricas", compute="_compute_absenteeism")
    lost_hours = fields.Float(string="Horas perdidas", compute="_compute_absenteeism")
    rate = fields.Float(string="Ausentismo (%)", compute="_compute_absenteeism", digits=(16, 2))
    detail = fields.Html(string="Por tipo de novedad", compute="_compute_absenteeism", sanitize=False)

    def _employees(self):
        """@return Empleados (también archivados) que estuvieron en la dotación en algún día del período."""
        self.ensure_one()
        domain = [("company_id", "in", self.company_ids.ids)]
        if self.department_id:
            domain.append(("department_id", "child_of", self.department_id.id))
        employees = self.env["hr.employee"].sudo().with_context(active_test=False).search(domain)
        return employees.filtered(
            lambda e: (e.contract_date_start or e.create_date.date()) <= self.date_to
            and (e.active or (e.departure_date and e.departure_date >= self.date_from)))

    @staticmethod
    def _bounds(tz, date_from, date_to):
        """@return (inicio, fin) con zona horaria de un rango de fechas completo."""
        return (
            tz.localize(datetime.combine(date_from, time.min)),
            tz.localize(datetime.combine(date_to + timedelta(days=1), time.min)),
        )

    def _leave_domain(self, employees):
        """@return Dominio de las ausencias aprobadas que cuentan, de esos empleados, que tocan el período."""
        self.ensure_one()
        return [
            ("employee_id", "in", employees.ids), ("state", "=", "validate"),
            ("holiday_status_id.counts_as_absenteeism", "=", True),
            ("date_from", "<", datetime.combine(self.date_to + timedelta(days=2), time.min)),
            ("date_to", ">", datetime.combine(self.date_from - timedelta(days=1), time.min)),
        ]

    @api.depends("date_from", "date_to", "company_ids", "department_id")
    def _compute_absenteeism(self):
        """Horas teóricas, horas perdidas y tasa."""
        for report in self:
            report.update({"headcount": 0, "expected_hours": 0, "lost_hours": 0, "rate": 0, "detail": False})
            if not (report.date_from and report.date_to and report.date_from <= report.date_to
                    and report.company_ids):
                continue
            employees = report._employees()
            expected = 0.0
            spans = {}
            for employee in employees:
                calendar = employee.resource_calendar_id
                if not calendar:
                    continue
                tz = pytz.timezone(calendar.tz or employee.tz or "UTC")
                first = max(report.date_from, employee.contract_date_start or report.date_from)
                last = report.date_to
                if not employee.active and employee.departure_date:
                    last = min(last, employee.departure_date)
                if first > last:
                    continue
                start, stop = report._bounds(tz, first, last)
                spans[employee.id] = (calendar, start, stop)
                expected += calendar.get_work_hours_count(start, stop, compute_leaves=True)
            lost_by_type = {}
            leaves = self.env["hr.leave"].sudo().search(report._leave_domain(employees))
            for leave in leaves:
                span = spans.get(leave.employee_id.id)
                if not span:
                    continue
                calendar, start, stop = span
                leave_start = max(pytz.utc.localize(leave.date_from), start)
                leave_stop = min(pytz.utc.localize(leave.date_to), stop)
                if leave_start >= leave_stop:
                    continue
                hours = calendar.get_work_hours_count(leave_start, leave_stop, compute_leaves=True)
                leave_type = leave.holiday_status_id
                lost_by_type[leave_type] = lost_by_type.get(leave_type, 0.0) + hours
            lost = sum(lost_by_type.values())
            rows = "".join(
                f"<tr><td>{leave_type.display_name}</td><td class='text-end'>{hours:.1f}</td>"
                f"<td class='text-end'>{(hours / expected * 100 if expected else 0):.2f} %</td></tr>"
                for leave_type, hours in sorted(lost_by_type.items(), key=lambda item: -item[1]))
            report.update({
                "headcount": len(spans),
                "expected_hours": round(expected, 2),
                "lost_hours": round(lost, 2),
                "rate": lost / expected * 100 if expected else 0,
                "detail": (
                    "<table class='table table-sm'><thead><tr><th>Tipo de novedad</th>"
                    "<th class='text-end'>Horas perdidas</th><th class='text-end'>Ausentismo</th></tr></thead>"
                    f"<tbody>{rows}</tbody></table>") if rows else False,
            })

    def action_view_leaves(self):
        """Abre las ausencias que cuenta el indicador."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Ausencias del período",
            "res_model": "hr.leave",
            "view_mode": "list,form",
            "domain": self._leave_domain(self._employees()),
        }
