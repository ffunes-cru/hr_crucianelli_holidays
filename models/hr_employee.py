"""@file
Antigüedad del empleado y días de vacaciones que le corresponden por la LCT.

Art. 150: 14 días corridos hasta 5 años de antigüedad, 21 con más de 5, 28 con más de 10 y 35 con más de
20. La antigüedad se mira al 31 de diciembre del año al que corresponden las vacaciones. Art. 151 y 153:
quien no trabajó al menos la mitad de los días hábiles del año tiene 1 día cada 20 trabajados.
"""
from datetime import date, timedelta

from odoo import api, fields, models
from odoo.fields import Domain

## (años que hay que superar, días corridos), de mayor a menor.
LCT_SCALE = [(20, 35), (10, 28), (5, 21)]
LCT_BASE_DAYS = 14
LCT_DAYS_PER_VACATION_DAY = 20


def _legajo_domain(context, operator, value):
    """Busca legajos enteros en Novedades, incluso con ceros iniciales."""
    if (not context.get("buscar_colaborador_novedades") or operator not in ("ilike", "=ilike", "=")
            or not isinstance(value, str)):
        return Domain.FALSE
    digits = value.strip()
    legajo = digits.lstrip("0")
    if digits.isascii() and digits.isdecimal() and 0 < len(legajo) <= 10 and int(legajo) <= 2**31 - 1:
        return Domain("legajo", "=", int(legajo))
    return Domain.FALSE


def _label_con_legajo(employee):
    """Devuelve la etiqueta del selector con los datos del perfil público."""
    label = f"{employee.legajo} · {employee.display_name}" if employee.legajo else employee.display_name
    return f"{label} ({employee.company_id.name})"


class HrEmployeePublic(models.Model):
    """Permite buscar por legajo desde la ficha pública de colaboradores."""

    _inherit = "hr.employee.public"

    @api.depends("name", "legajo", "company_id.name")
    @api.depends_context("buscar_colaborador_novedades")
    def _compute_display_name(self):
        """Muestra legajo y empresa en el selector de Novedades."""
        super()._compute_display_name()
        if self.env.context.get("buscar_colaborador_novedades"):
            for employee in self:
                employee.display_name = _label_con_legajo(employee)

    @api.model
    def _search_display_name(self, operator, value):
        """Incluye el legajo cuando Odoo delega la búsqueda al perfil público."""
        domain = super()._search_display_name(operator, value)
        return Domain(domain) | _legajo_domain(self.env.context, operator, value)


class HrEmployee(models.Model):
    """Empleado con fecha de antigüedad reconocida y cálculo de vacaciones LCT."""

    _inherit = "hr.employee"

    @api.depends("name", "legajo", "company_id.name")
    @api.depends_context("buscar_colaborador_novedades", "uid")
    def _compute_display_name(self):
        """Muestra legajo y empresa en el selector de colaboradores de Novedades."""
        super()._compute_display_name()
        if self.env.context.get("buscar_colaborador_novedades") and self.browse().has_access("read"):
            for employee in self:
                employee.display_name = _label_con_legajo(employee)

    @api.model
    def _search_display_name(self, operator, value):
        """Amplía la búsqueda por legajo y reserva la búsqueda por DNI a RR. HH."""
        domain = Domain(super()._search_display_name(operator, value)) | _legajo_domain(self.env.context, operator, value)
        if (not self.env.context.get("buscar_colaborador_novedades")
                or not self.env.user.has_group("hr.group_hr_user")
                or operator not in ("ilike", "=ilike", "=")
                or not isinstance(value, str)):
            return domain
        digits = value.strip()
        if digits.isascii() and digits.isdecimal():
            domain |= Domain("identification_id", "=", digits)
        return domain

    seniority_date = fields.Date(
        string="Antigüedad reconocida desde", groups="hr.group_hr_user", tracking=True,
        help="Fecha desde la que se cuenta la antigüedad cuando no es la de ingreso (por ejemplo, viene de "
        "otra empresa del grupo). Vacía: se usa la fecha de ingreso del contrato.",
    )

    lct_allocation_ids = fields.One2many(
        "hr.leave.allocation", compute="_compute_lct_allocations", string="Vacaciones LCT",
        groups="hr_holidays.group_hr_holidays_user",
        help="Saldo de vacaciones LCT por año, el mismo de Novedades › Saldos de vacaciones.",
    )
    lct_balance_total = fields.Float(
        compute="_compute_lct_allocations", string="Saldo LCT", groups="hr_holidays.group_hr_holidays_user",
        help="Días de vacaciones LCT que le quedan por gozar, sumando todos los años.",
    )

    def _compute_lct_allocations(self):
        """Asignaciones LCT de cada persona, del año más nuevo al más viejo.

        Usa el dominio de la pantalla de saldos (`action_open_lct_allocations`) y el saldo que ya calcula
        cada asignación, para que la ficha y esa pantalla muestren lo mismo.
        """
        allocations = self.env["hr.leave.allocation"].search(
            [("employee_id", "in", self._origin.ids), ("lct_year", "!=", False)], order="lct_year desc")
        for employee in self:
            own = allocations.filtered(lambda a: a.employee_id == employee._origin)
            employee.lct_allocation_ids = own
            employee.lct_balance_total = sum(own.mapped("lct_balance"))

    def _get_seniority_date(self):
        """@return Fecha desde la que se cuenta la antigüedad, o False si no hay ninguna cargada."""
        self.ensure_one()
        employee = self.sudo()
        return employee.seniority_date or employee.contract_date_start or False

    def _lct_workdays(self, date_from, date_to):
        """Días hábiles del empleado entre dos fechas: los días de la semana de su horario (lunes a
        viernes si no tiene). No se descuentan feriados ni licencias: la LCT los computa como trabajados
        (art. 152).

        @return Cantidad de días.
        """
        self.ensure_one()
        weekdays = {int(day) for day in self.sudo().resource_calendar_id.attendance_ids.mapped("dayofweek")}
        weekdays = weekdays or {0, 1, 2, 3, 4}
        days = (date_to - date_from).days + 1
        return sum(1 for i in range(max(days, 0)) if (date_from + timedelta(days=i)).weekday() in weekdays)

    def _lct_vacation_days(self, year):
        """Días corridos de vacaciones que corresponden por el año `year`.

        @param year Año al que corresponden las vacaciones (antigüedad al 31/12 de ese año).
        @return (días, explicación). 0 días si no hay fecha de antigüedad o ingresó después de ese año.
        """
        self.ensure_one()
        seniority = self._get_seniority_date()
        if not seniority:
            return 0, "Sin fecha de ingreso cargada"
        cutoff = date(year, 12, 31)
        if seniority > cutoff:
            return 0, f"Ingresó después del 31/12/{year}"
        if seniority.year == year:
            worked = self._lct_workdays(seniority, cutoff)
            total = self._lct_workdays(date(year, 1, 1), cutoff)
            if worked * 2 >= total:
                return LCT_BASE_DAYS, f"Ingresó en {year} y trabajó más de la mitad de los días hábiles"
            days = worked // LCT_DAYS_PER_VACATION_DAY
            return days, f"Ingresó en {year}: {worked} días hábiles trabajados, 1 día cada 20 (art. 153)"
        for years, days in LCT_SCALE:
            # "Más de N años" al 31/12: la antigüedad empezó antes del 31/12 de N años atrás
            if seniority < date(year - years, 12, 31):
                return days, f"Más de {years} años de antigüedad al 31/12/{year}"
        return LCT_BASE_DAYS, f"Hasta 5 años de antigüedad al 31/12/{year}"

    def action_open_lct_allocations(self):
        """Abre los saldos de vacaciones LCT de la persona."""
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "hr_crucianelli_holidays.hr_leave_allocation_action_lct")
        action["domain"] = [("lct_year", "!=", False), ("employee_id", "=", self.id)]
        action["context"] = {}
        return action
