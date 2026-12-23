"""@file
Consulta por fecha de las novedades de personal.
"""
from odoo import api, fields, models


class HrNovedadesDia(models.TransientModel):
    """Muestra las novedades visibles para el usuario en una fecha elegida."""

    _name = "hr.novedades.dia"
    _description = "Consultar las novedades de un día"

    fecha = fields.Date(string="Fecha", required=True, default=fields.Date.context_today)
    incluir_cerradas = fields.Boolean(string="Incluir rechazadas y canceladas")
    novedad_ids = fields.Many2many("hr.leave", string="Novedades", compute="_compute_novedades")
    cantidad = fields.Integer(string="Cantidad de novedades", compute="_compute_novedades")

    @api.depends("fecha", "incluir_cerradas")
    @api.depends_context("allowed_company_ids", "consulta_solo_vacaciones", "uid")
    def _compute_novedades(self):
        """Cuenta las novedades del día para las empresas seleccionadas, según el filtro de estado."""
        Leave = self.env["hr.leave"]
        solo_vacaciones = self.env.context.get("consulta_solo_vacaciones")
        for wizard in self:
            novedades = Leave
            if wizard.fecha:
                domain = [
                    ("employee_company_id", "in", self.env.companies.ids),
                    ("request_date_from", "<=", wizard.fecha),
                    ("request_date_to", ">=", wizard.fecha),
                ]
                if solo_vacaciones:
                    domain.append(("holiday_status_id.is_lct_vacation", "=", True))
                if solo_vacaciones or not wizard.incluir_cerradas:
                    domain.append(("state", "in", ("confirm", "validate1", "validate")))
                novedades = Leave.search(domain, order="employee_company_id, employee_id, request_date_from, id")
                if solo_vacaciones:
                    por_persona = {}
                    for novedad in novedades:
                        actual = por_persona.get(novedad.employee_id.id)
                        if not actual or (actual.state != "validate" and novedad.state == "validate"):
                            por_persona[novedad.employee_id.id] = novedad
                    novedades = Leave.browse([novedad.id for novedad in por_persona.values()])
            wizard.novedad_ids = novedades
            wizard.cantidad = len(novedades)
