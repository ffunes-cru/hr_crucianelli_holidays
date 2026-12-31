"""@file
Asignación anual de vacaciones LCT: una por persona y por año, con sus días liquidados.

El saldo de un año es lo que corresponde menos lo tomado. Los días liquidados (pagados sin gozar, por
ejemplo en una liquidación final) se anotan aparte y también descuentan del saldo.
"""
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import UserError


class HrLeaveAllocation(models.Model):
    """Asignación de ausencias con los datos del período de vacaciones LCT."""

    _inherit = "hr.leave.allocation"

    lct_year = fields.Integer(
        string="Año LCT", readonly=True, copy=False, index=True, aggregator=None,
        help="Año al que corresponden estas vacaciones (antigüedad al 31/12 de ese año).",
    )
    lct_detail = fields.Char(string="Cálculo", readonly=True, copy=False)
    lct_days_paid = fields.Float(
        string="Días liquidados", copy=False, tracking=True,
        help="Días de este período pagados sin gozar. Descuentan del saldo.",
    )
    lct_days_taken = fields.Float(string="Días tomados", compute="_compute_lct_balance")
    lct_balance = fields.Float(string="Saldo", compute="_compute_lct_balance")
    legajo = fields.Integer(related="employee_id.legajo", string="N° de Legajo")

    _lct_year_uniq = models.UniqueIndex(
        "(employee_id, holiday_status_id, lct_year) WHERE lct_year IS NOT NULL AND lct_year <> 0",
        "La persona ya tiene asignadas las vacaciones de ese año.",
    )
    _lct_days_paid_positive = models.Constraint(
        "CHECK(lct_days_paid IS NULL OR lct_days_paid >= 0)", "Los días liquidados no pueden ser negativos.")

    @api.depends("lct_days_paid", "lct_year")
    def _compute_leaves(self):
        """Los días liquidados cambian de qué año se descuenta (`hr.employee._get_consumed_leaves`)."""
        super()._compute_leaves()

    @api.depends("number_of_days", "leaves_taken", "lct_days_paid")
    def _compute_lct_balance(self):
        """Saldo = corresponden − tomados − liquidados."""
        for allocation in self:
            allocation.lct_days_taken = allocation.leaves_taken
            allocation.lct_balance = allocation.number_of_days - allocation.leaves_taken - allocation.lct_days_paid

    def _lct_available(self):
        """@return Días que todavía se pueden cargar de este año: descuenta lo liquidado y lo que falta aprobar."""
        self.ensure_one()
        return self.virtual_remaining_leaves

    @api.model
    def _lct_vacation_type(self, company):
        """@return Tipo de ausencia de vacaciones LCT de la empresa (propio o compartido).
        @throws UserError No hay ningún tipo marcado como Vacaciones LCT.
        """
        leave_type = self.env["hr.leave.type"].sudo().search(
            [("is_lct_vacation", "=", True), ("company_id", "in", [company.id, False])],
            order="company_id", limit=1)
        if not leave_type:
            raise UserError("No hay ningún tipo de ausencia marcado como Vacaciones LCT.")
        return leave_type

    @api.model
    def _lct_generate(self, year, employees=None):
        """Asigna las vacaciones del año a quien todavía no las tiene.

        No toca las asignaciones que ya existen: si cambió la antigüedad de alguien, se corrige a mano.

        @param year Año al que corresponden las vacaciones.
        @param employees Empleados (por defecto, todos los activos de las empresas del usuario).
        @return hr.leave.allocation creadas.
        """
        Employee = self.env["hr.employee"].sudo()
        if employees is None:
            employees = Employee.search([("company_id", "in", self.env.companies.ids)])
        employees = employees.sudo()
        existing = self.sudo().search([("lct_year", "=", year), ("employee_id", "in", employees.ids)])
        pending = employees - existing.employee_id
        vals_list = []
        for company, company_employees in pending.grouped("company_id").items():
            leave_type = self._lct_vacation_type(company)
            for employee in company_employees:
                days, detail = employee._lct_vacation_days(year)
                if days <= 0:
                    continue
                vals_list.append({
                    "name": f"Vacaciones {year}",
                    "employee_id": employee.id,
                    "holiday_status_id": leave_type.id,
                    "number_of_days": days,
                    # Se gozan entre el 1/10 del año y el 30/4 siguiente (art. 154); no se les pone vencimiento
                    "date_from": date(year, 10, 1),
                    "lct_year": year,
                    "lct_detail": detail,
                })
        allocations = self.sudo().with_context(mail_create_nosubscribe=True, mail_notrack=True).create(vals_list)
        allocations.filtered(lambda a: a.state == "confirm").action_approve()
        return allocations

    @api.model
    def _cron_lct_generate(self):
        """Tarea diaria: desde el 1/10, asigna las vacaciones del año a quien le falten (también a quien
        ingresa después de esa fecha)."""
        today = fields.Date.context_today(self)
        if today >= date(today.year, 10, 1):
            companies = self.env["res.company"].sudo().search([])
            self.with_context(allowed_company_ids=companies.ids)._lct_generate(today.year)
