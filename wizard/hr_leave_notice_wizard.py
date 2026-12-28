"""@file
Registra de una vez el aviso de vacaciones de varias personas.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError

from ..models.hr_leave import ACTIVE_STATES


class HrLeaveNoticeWizard(models.TransientModel):
    """Pide el día del aviso y lo anota en las vacaciones elegidas en la planilla."""

    _name = "hr.leave.notice.wizard"
    _description = "Registrar el aviso de vacaciones"

    leave_ids = fields.Many2many("hr.leave", string="Vacaciones", required=True)
    date = fields.Date(string="Día del aviso", required=True, default=fields.Date.context_today)
    leave_count = fields.Integer(string="Vacaciones elegidas", compute="_compute_counts")
    late_count = fields.Integer(string="Con menos de 45 días", compute="_compute_counts")

    @api.model
    def default_get(self, fields_list):
        """Toma las vacaciones vigentes de la selección."""
        defaults = super().default_get(fields_list)
        if "leave_ids" in fields_list and self.env.context.get("active_model") == "hr.leave":
            leaves = self.env["hr.leave"].browse(self.env.context.get("active_ids", [])).filtered(
                lambda leave: leave.holiday_status_id.is_lct_vacation and leave.state in ACTIVE_STATES)
            defaults["leave_ids"] = [(6, 0, leaves.ids)]
        return defaults

    @api.depends("leave_ids", "date")
    def _compute_counts(self):
        """Cuántas se avisan y cuántas quedan fuera de término con ese día."""
        for wizard in self:
            wizard.leave_count = len(wizard.leave_ids)
            wizard.late_count = len(wizard.leave_ids.filtered(
                lambda leave, day=wizard.date: day and day > leave.vacation_notice_deadline))

    def action_apply(self):
        """Anota el aviso.

        @return Acción que cierra el asistente.
        @throws UserError Si no hay vacaciones elegidas o el día es futuro.
        """
        self.ensure_one()
        if not self.leave_ids:
            raise UserError(self.env._("Elegí al menos unas vacaciones vigentes."))
        if self.date > fields.Date.context_today(self):
            raise UserError(self.env._("El aviso se registra cuando ya se dio: el día no puede ser futuro."))
        self.leave_ids.write({"vacation_notice_date": self.date})
        return {"type": "ir.actions.act_window_close"}
