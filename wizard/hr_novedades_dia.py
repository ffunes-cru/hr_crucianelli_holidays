"""@file
Consulta por fecha de las novedades de personal.
"""
from odoo import api, fields, models


class HrNovedadesDia(models.TransientModel):
    """Muestra las novedades visibles para el usuario en una fecha elegida."""

    _name = "hr.novedades.dia"
    _description = "Consultar las novedades de un día"

    fecha = fields.Date(string="Fecha", required=True, default=fields.Date.context_today)
    tipo_id = fields.Many2one(
        "hr.leave.type", string="Tipo de novedad", domain="[('company_id', 'in', [False] + allowed_company_ids)]")
    incluir_cerradas = fields.Boolean(string="Incluir rechazadas y canceladas")
    novedad_ids = fields.Many2many("hr.leave", string="Novedades", compute="_compute_novedades")
    cantidad = fields.Integer(string="Cantidad de novedades", compute="_compute_novedades")

    def _compute_display_name(self):
        """Título de la pantalla: sin esto Odoo muestra el nombre técnico del modelo."""
        self.display_name = self.env._("Novedades por día")

    @api.depends("fecha", "tipo_id", "incluir_cerradas")
    @api.depends_context("allowed_company_ids", "uid")
    def _compute_novedades(self):
        """Cuenta las novedades del día para las empresas seleccionadas, según el tipo y el estado elegidos."""
        Leave = self.env["hr.leave"]
        for wizard in self:
            novedades = Leave
            if wizard.fecha:
                domain = [
                    ("employee_company_id", "in", self.env.companies.ids),
                    ("request_date_from", "<=", wizard.fecha),
                    ("request_date_to", ">=", wizard.fecha),
                ]
                if wizard.tipo_id:
                    domain.append(("holiday_status_id", "=", wizard.tipo_id.id))
                if not wizard.incluir_cerradas:
                    domain.append(("state", "in", ("confirm", "validate1", "validate")))
                novedades = Leave.search(domain, order="employee_company_id, employee_id, request_date_from, id")
            wizard.novedad_ids = novedades
            wizard.cantidad = len(novedades)
