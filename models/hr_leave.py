"""@file
Novedad con el aviso de certificado vencido y el pase a falta injustificada.
"""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

## Estados en los que una novedad está vigente (ni rechazada ni cancelada).
ACTIVE_STATES = ("confirm", "validate1", "validate")
## Anticipación mínima del aviso de vacaciones (art. 154 LCT).
VACATION_NOTICE_DAYS = 45


class HrLeave(models.Model):
    """Novedad que avisa cuando venció el plazo del certificado."""

    _inherit = "hr.leave"

    employee_legajo = fields.Integer(related="employee_id.legajo", string="Legajo", groups="hr.group_hr_user")

    vacation_notice_date = fields.Date(
        string="Avisado el", tracking=True, copy=False,
        help="Día en que se le avisó a la persona la fecha de estas vacaciones.")
    vacation_notice_deadline = fields.Date(
        string="Avisar hasta", compute="_compute_vacation_notice", store=True,
        help="Último día para avisar con 45 días de anticipación (art. 154 LCT).")
    vacation_notice_days = fields.Integer(
        string="Anticipación (días)", compute="_compute_vacation_notice", store=True, aggregator="min")
    vacation_notice_state = fields.Selection(
        [("missing", "Sin aviso"), ("late", "Menos de 45 días"), ("ok", "En término")],
        string="Aviso", compute="_compute_vacation_notice", store=True)

    @api.depends("vacation_notice_date", "request_date_from", "holiday_status_id.is_lct_vacation")
    def _compute_vacation_notice(self):
        """Compara el día del aviso con el primer día de las vacaciones. En otras novedades no hay aviso."""
        for leave in self:
            start, notice = leave.request_date_from, leave.vacation_notice_date
            is_vacation = leave.holiday_status_id.is_lct_vacation and start
            leave.vacation_notice_deadline = is_vacation and start - timedelta(days=VACATION_NOTICE_DAYS)
            leave.vacation_notice_days = (start - notice).days if is_vacation and notice else 0
            if not is_vacation:
                leave.vacation_notice_state = False
            elif not notice:
                leave.vacation_notice_state = "missing"
            else:
                leave.vacation_notice_state = (
                    "ok" if leave.vacation_notice_days >= VACATION_NOTICE_DAYS else "late")

    def _reset_vacation_notice(self, vals):
        """Si cambia el primer día, el aviso que se dio era por otra fecha: se borra y queda en el historial.

        @param vals Valores que se van a escribir.
        """
        if "request_date_from" not in vals or "vacation_notice_date" in vals:
            return
        start = fields.Date.to_date(vals["request_date_from"])
        for leave in self.filtered(lambda l: l.vacation_notice_date and l.request_date_from != start):
            leave.message_post(body=self.env._(
                "Cambió el primer día: el aviso del %(aviso)s era por el %(inicio)s. Hay que avisar de nuevo.",
                aviso=leave.vacation_notice_date.strftime("%d/%m/%Y"),
                inicio=leave.request_date_from.strftime("%d/%m/%Y")))
            leave.vacation_notice_date = False

    def _check_vacation_notice_access(self, vals_list):
        """@param vals_list Valores que se van a guardar.
        @throws AccessError Si carga el aviso alguien que no es oficial de Ausencias.
        """
        if self.env.su or self.env.user.has_group("hr_holidays.group_hr_holidays_user"):
            return
        if any("vacation_notice_date" in vals for vals in vals_list):
            raise AccessError(self.env._("El aviso de vacaciones lo registra RR. HH."))

    @api.model
    def default_get(self, fields_list):
        """Evita que el formulario dedicado preseleccione un tipo mediante la clave del estándar."""
        if not self.env.context.get("carga_novedades"):
            return super().default_get(fields_list)
        defaults = super(HrLeave, self.with_context(holiday_status_display_name=False)).default_get(fields_list)
        if self.env.context.get("carga_vacaciones") and "holiday_status_id" in fields_list:
            defaults["holiday_status_id"] = self.env["hr.leave.allocation"]._lct_vacation_type(self.env.company).id
        return defaults

    @api.model_create_multi
    def create(self, vals_list):
        """Controla quién carga vacaciones y su aviso."""
        self._check_vacation_notice_access(vals_list)
        leaves = super().create(vals_list)
        leaves._check_lct_vacation_access()
        return leaves

    def write(self, vals):
        """Controla quién pasa una novedad a vacaciones y quién registra el aviso, que vale para una fecha."""
        self._check_vacation_notice_access([vals])
        self._reset_vacation_notice(vals)
        result = super().write(vals)
        if "holiday_status_id" in vals:
            self._check_lct_vacation_access()
        return result

    def _check_lct_vacation_access(self):
        """Las vacaciones LCT las carga RR. HH.: como quedan aprobadas al guardar, el empleado no se las asigna.

        @throws AccessError El usuario no es oficial de Ausencias.
        """
        if self.env.su or self.env.user.has_group("hr_holidays.group_hr_holidays_user"):
            return
        if any(leave.holiday_status_id.is_lct_vacation for leave in self):
            raise AccessError("Las vacaciones las carga RR. HH.")

    @api.constrains("date_from", "date_to", "employee_id")
    def _check_date_state(self):
        """El estándar no deja mover una ausencia aprobada. Lo que se aprueba solo al guardar, RR. HH. lo corrige
        sin volver atrás la aprobación; el estándar ya actualiza el saldo y el calendario."""
        editable = self.browse()
        if self.env.su or self.env.user.has_group("hr_holidays.group_hr_holidays_user"):
            editable = self.filtered(lambda leave: leave.validation_type == "no_validation")
        return super(HrLeave, self - editable)._check_date_state()

    def action_save_and_new(self):
        """Botón "Guardar y nuevo". Lo resuelve el formulario (`static/src/guardar_y_nuevo.js`) sin llamar acá;
        el método existe porque la vista exige que el botón tenga uno."""
        return True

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
