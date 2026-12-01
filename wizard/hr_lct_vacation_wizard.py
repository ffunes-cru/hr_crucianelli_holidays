"""@file
Asistente para asignar las vacaciones LCT de un año a mano (la tarea programada lo hace sola desde el 1/10).
"""
from odoo import fields, models


class HrLctVacationWizard(models.TransientModel):
    """Asigna las vacaciones de un año a quienes todavía no las tienen."""

    _name = "hr.lct.vacation.wizard"
    _description = "Asignar vacaciones LCT"

    year = fields.Integer(string="Año", required=True, default=lambda self: fields.Date.context_today(self).year)
    company_ids = fields.Many2many(
        "res.company", string="Empresas", required=True, default=lambda self: self.env.companies)

    def action_generate(self):
        """Crea las asignaciones que falten y las muestra."""
        self.ensure_one()
        employees = self.env["hr.employee"].sudo().search([("company_id", "in", self.company_ids.ids)])
        allocations = self.env["hr.leave.allocation"]._lct_generate(self.year, employees)
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "hr_crucianelli_holidays.hr_leave_allocation_action_lct")
        action["domain"] = [("id", "in", allocations.ids)]
        action["context"] = {}
        return action
