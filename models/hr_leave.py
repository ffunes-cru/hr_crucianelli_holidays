"""@file
Novedad con el aviso de certificado vencido y el pase a falta injustificada.
"""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

## Estados en los que una novedad está vigente (ni rechazada ni cancelada).
ACTIVE_STATES = ("confirm", "validate1", "validate")


class HrLeave(models.Model):
    """Novedad que avisa cuando venció el plazo del certificado."""

    _inherit = "hr.leave"

    def action_edit_novelty_type(self):
        """Abre la configuración del tipo seleccionado en la novedad."""
        self.ensure_one()
        self.check_access("read")
        leave_type = self.holiday_status_id
        leave_type.check_access("write")
        return {
            "type": "ir.actions.act_window",
            "name": "Editar tipo de novedad",
            "res_model": "hr.leave.type",
            "res_id": leave_type.id,
            "views": [(self.env.ref("hr_holidays.edit_holiday_status_form").id, "form")],
            "target": "new",
        }

    certificate_overdue = fields.Boolean(
        string="Certificado vencido",
        compute="_compute_certificate_overdue",
        search="_search_certificate_overdue",
        help="El tipo de novedad pide certificado, no hay ninguno adjunto y ya pasó el plazo para presentarlo.",
    )

    @api.depends("holiday_status_id", "state", "date_from", "attachment_ids")
    def _compute_certificate_overdue(self):
        now = fields.Datetime.now()
        for leave in self:
            leave_type = leave.holiday_status_id
            leave.certificate_overdue = bool(
                leave_type.support_document
                and leave.state in ACTIVE_STATES
                and leave.date_from
                and not leave.attachment_ids
                and leave.date_from + timedelta(hours=leave_type.certificate_deadline_hours) < now,
            )

    @api.model
    def _search_certificate_overdue(self, operator, value):
        if operator not in ("=", "!=", "in", "not in"):
            return NotImplemented
        if operator in ("in", "not in"):
            value = True in value if operator == "in" else True not in value
        elif operator == "!=":
            value = not value
        candidates = self.search([
            ("holiday_status_id.support_document", "=", True),
            ("state", "in", ACTIVE_STATES),
            ("date_from", "<", fields.Datetime.now()),
        ])
        overdue = candidates.filtered("certificate_overdue")
        return [("id", "in" if value else "not in", overdue.ids)]

    @api.constrains("holiday_status_id", "number_of_days", "state")
    def _check_max_days(self):
        """Una novedad no supera el tope de días de su tipo."""
        for leave in self:
            max_days = leave.holiday_status_id.max_days
            if max_days and leave.state in ACTIVE_STATES and leave.number_of_days > max_days:
                raise ValidationError(
                    f"'{leave.holiday_status_id.name}' admite hasta {max_days:g} días y la novedad tiene "
                    f"{leave.number_of_days:g}.")

    @api.model
    def _unjustified_type(self, company):
        """Tipo de novedad "Falta injustificada" de una empresa (propio o compartido).

        @param company res.company.
        @return hr.leave.type.
        @throws UserError No hay ningún tipo marcado como falta injustificada.
        """
        leave_type = self.env["hr.leave.type"].sudo().search(
            [("is_unjustified", "=", True), ("company_id", "in", [company.id, False])],
            order="company_id", limit=1)
        if not leave_type:
            raise UserError(
                "No hay un tipo de novedad marcado como \"Falta injustificada\". Marcalo en Ausencias › "
                "Configuración › Tipos de ausencia.")
        return leave_type

    def action_mark_unjustified(self):
        """Pasa la novedad a falta injustificada: la rechaza y crea la falta por las mismas fechas.

        Es la salida de una novedad cuyo certificado no llegó. La decide RR. HH. caso por caso.

        @return Acción que abre la falta creada.
        @throws UserError La novedad no está vigente o ya es una falta injustificada.
        """
        self.ensure_one()
        if self.state not in ACTIVE_STATES:
            raise UserError("Sólo se puede pasar a injustificada una novedad vigente.")
        if self.holiday_status_id.is_unjustified:
            raise UserError("La novedad ya es una falta injustificada.")
        leave_type = self._unjustified_type(self.employee_id.company_id)
        vals = {
            "name": f"{self.name or self.holiday_status_id.name} (sin certificado, era "
                    f"{self.holiday_status_id.name})",
            "employee_id": self.employee_id.id,
            "holiday_status_id": leave_type.id,
            "request_date_from": self.request_date_from,
            "request_date_to": self.request_date_to,
        }
        self.action_refuse()
        falta = self.with_context(leave_skip_date_check=True, leave_fast_create=True).create(vals)
        if falta.state != "validate":
            falta.action_approve()
        falta.message_post(body=f"Creada al pasar a injustificada la novedad «{self.display_name}».")
        return {
            "type": "ir.actions.act_window", "res_model": "hr.leave", "res_id": falta.id,
            "view_mode": "form", "views": [(self.env.ref("hr_holidays.hr_leave_view_form_manager").id, "form")],
        }
