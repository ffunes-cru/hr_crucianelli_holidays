"""@file
Datos del cronograma de vacaciones por sector (`static/src/cronograma`).
"""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from .hr_leave import ACTIVE_STATES

## Período más largo que se puede pedir, para que la pantalla siga siendo legible.
MAX_DAYS = 190


class HrVacationSchedule(models.AbstractModel):
    """Arma el cronograma: quién está de vacaciones cada día, agrupado por sector."""

    _name = "hr.vacation.schedule"
    _description = "Cronograma de vacaciones por sector"

    @api.model
    def get_departments(self):
        """@return Lista de sectores [{id, name}] para el filtro.

        Con sudo: quien maneja Ausencias no siempre puede leer los sectores, y acá solo ve el nombre.
        """
        self.env["hr.leave"].check_access("read")
        departments = self.env["hr.department"].sudo().search([("company_id", "in", [False, *self.env.companies.ids])])
        return sorted(({"id": d.id, "name": d.complete_name} for d in departments), key=lambda d: d["name"].lower())

    @api.model
    def get_schedule(self, date_from, date_to, department_id=False):
        """Vacaciones que tocan el período, de las empresas elegidas y con los permisos del usuario.

        @param date_from Primer día (texto ISO).
        @param date_to Último día (texto ISO).
        @param department_id Sector, con sus subsectores; vacío: todos.
        @return dict con `days` y `sectors`; cada sector trae su gente, sus vacaciones y cuántos faltan por día.
        @throws UserError Si el período está al revés o es demasiado largo.
        """
        start, stop = fields.Date.to_date(date_from), fields.Date.to_date(date_to)
        if not start or not stop or not 0 <= (stop - start).days < MAX_DAYS:
            raise UserError(self.env._("El período del cronograma no es válido."))
        domain = Domain([
            ("holiday_status_id.is_lct_vacation", "=", True), ("state", "in", ACTIVE_STATES),
            ("employee_company_id", "in", self.env.companies.ids),
            ("request_date_from", "<=", stop), ("request_date_to", ">=", start)])
        if department_id:
            domain &= Domain("employee_id.department_id", "child_of", department_id)
        leaves = self.env["hr.leave"].search(domain, order="request_date_from, id")
        days = [start + timedelta(days=offset) for offset in range((stop - start).days + 1)]
        # Con sudo solo el nombre, el legajo y el sector de personas cuyas vacaciones el usuario ya puede ver
        by_department = leaves.sudo().grouped(lambda leave: leave.employee_id.department_id)
        sectors = []
        for department, sector_leaves in by_department.items():
            people = [
                {"id": employee.id, "name": employee.name, "legajo": employee.legajo,
                 "leaves": [self._leave_data(leave) for leave in own]}
                for employee, own in sector_leaves.grouped("employee_id").items()]
            sectors.append({
                "id": department.id or 0,
                "name": department.complete_name or self.env._("Sin sector"),
                "people": sorted(people, key=lambda person: person["name"].lower()),
                "headcount": self.env["hr.employee"].sudo().search_count([
                    ("department_id", "=", department.id), ("company_id", "in", self.env.companies.ids)]),
                "away": [
                    len(sector_leaves.filtered(
                        lambda leave, day=day: leave.request_date_from <= day <= leave.request_date_to).employee_id)
                    for day in days],
            })
        return {
            "days": [{"date": day.isoformat(), "weekend": day.weekday() >= 5} for day in days],
            "sectors": sorted(sectors, key=lambda sector: sector["name"].lower()),
        }

    def _leave_data(self, leave):
        """@param leave hr.leave.
        @return Lo que la pantalla muestra de unas vacaciones."""
        labels = dict(leave._fields["vacation_notice_state"]._description_selection(self.env))
        return {
            "id": leave.id,
            "date_from": leave.request_date_from.isoformat(),
            "date_to": leave.request_date_to.isoformat(),
            "days": leave.number_of_days,
            "notice": leave.vacation_notice_state,
            "notice_label": labels.get(leave.vacation_notice_state, ""),
        }
