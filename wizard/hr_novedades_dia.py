from odoo import api, fields, models


class HrNovedadesDia(models.TransientModel):
    _name = "hr.novedades.dia"
    _description = "Consultar las novedades de un día"

    fecha = fields.Date(string="Fecha", required=True, default=fields.Date.context_today)
    novedad_ids = fields.Many2many("hr.leave", string="Novedades", compute="_compute_novedades")
    cantidad = fields.Integer(string="Cantidad de novedades", compute="_compute_novedades")

    @api.depends("fecha")
    @api.depends_context("company", "uid")
    def _compute_novedades(self):
        Leave = self.env["hr.leave"]
        for wizard in self:
            novedades = Leave
            if wizard.fecha:
                novedades = Leave.search([
                    ("employee_company_id", "in", self.env.companies.ids),
                    ("request_date_from", "<=", wizard.fecha),
                    ("request_date_to", ">=", wizard.fecha),
                ], order="employee_company_id, employee_id, request_date_from, id")
            wizard.novedad_ids = novedades
            wizard.cantidad = len(novedades)
