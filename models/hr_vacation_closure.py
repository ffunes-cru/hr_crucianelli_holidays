"""@file
Cierre de fábrica: carga las vacaciones de todos para que terminen el mismo día.

El inicio de cada persona sale de los días que le corresponden. Solo se carga a quien tiene disponibles todos los
días del año; el resto queda en un listado para que RR. HH. lo resuelva a mano (definido en el issue #12).

El cierre se puede editar después de cargado: se recalcula y, al volver a cargar, corrige las fechas o quita las
vacaciones que cargó el propio cierre. Lo que RR. HH. corrigió a mano no se toca.
"""
from datetime import timedelta

from psycopg2 import Error as DatabaseError

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command

from .hr_leave import ACTIVE_STATES

## Lo que hace "Cargar vacaciones" con cada persona.
PENDING_STATES = ("ready", "move", "remove")
## Datos que, si cambian, obligan a volver a calcular.
PLAN_FIELDS = {"year", "date_end", "company_ids", "excluded_department_ids", "excluded_employee_ids"}


class HrVacationClosure(models.Model):
    """Un cierre de fábrica, con la lista de personas y lo que pasa con cada una."""

    _name = "hr.vacation.closure"
    _description = "Cierre de fábrica"
    _inherit = ["mail.thread"]
    _order = "date_end desc, id desc"

    name = fields.Char(string="Nombre", required=True, default="Cierre de fábrica")
    date_end = fields.Date(
        string="Último día", required=True, tracking=True,
        help="Todos terminan sus vacaciones este día. El primer día de cada uno depende de los días que le "
        "corresponden.")
    year = fields.Integer(
        string="Vacaciones del año", required=True, tracking=True, aggregator=None,
        compute="_compute_year", store=True, readonly=False, precompute=True,
        help="Año al que corresponden los días. De enero a septiembre se toman los del año anterior.")
    company_ids = fields.Many2many(
        "res.company", string="Empresas", required=True, default=lambda self: self.env.companies)
    excluded_department_ids = fields.Many2many(
        "hr.department", string="Sectores excluidos", help="Se excluyen también sus subsectores.")
    excluded_employee_ids = fields.Many2many("hr.employee", string="Personas excluidas")
    calculated = fields.Boolean(string="Calculado", readonly=True, copy=False)
    line_ids = fields.One2many("hr.vacation.closure.line", "closure_id", string="Personas", copy=False)
    load_line_ids = fields.One2many(
        "hr.vacation.closure.line", "closure_id", domain=[("state", "!=", "review")], string="Se cargan")
    review_line_ids = fields.One2many(
        "hr.vacation.closure.line", "closure_id", domain=[("state", "=", "review")], string="Para revisar")
    pending_count = fields.Integer(string="Por cargar", compute="_compute_counts")
    done_count = fields.Integer(string="Cargadas", compute="_compute_counts")
    review_count = fields.Integer(string="Para revisar a mano", compute="_compute_counts")

    @api.depends("date_end")
    def _compute_year(self):
        """Las vacaciones de un año se gozan desde octubre hasta el año siguiente (art. 154 LCT)."""
        for closure in self:
            if closure.date_end:
                closure.year = closure.date_end.year - (closure.date_end.month < 10)

    @api.depends("line_ids.state")
    def _compute_counts(self):
        """Cuántas personas hay en cada situación."""
        for closure in self:
            states = closure.line_ids.mapped("state")
            closure.pending_count = sum(state in PENDING_STATES for state in states)
            closure.done_count = states.count("done")
            closure.review_count = states.count("review")

    def write(self, vals):
        """Si cambia lo que define el cierre, la lista deja de valer hasta volver a calcular."""
        if "year" in vals and any(c.year != vals["year"] and c.line_ids.leave_id for c in self):
            raise UserError(self.env._(
                "Este cierre ya cargó vacaciones de otro año. Para cambiar el año, creá un cierre nuevo."))
        if PLAN_FIELDS & set(vals):
            vals = {**vals, "calculated": False}
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_loaded(self):
        """@throws UserError Si el cierre tiene vacaciones cargadas: se perdería de dónde salieron."""
        if any(leave.state in ACTIVE_STATES for leave in self.line_ids.leave_id):
            raise UserError(self.env._("El cierre tiene vacaciones cargadas y no se puede borrar."))

    # ---------------------------------------------------------------- cálculo

    def _get_employees(self):
        """Personas activas de las empresas del cierre, sin las excluidas.

        Con sudo: quien maneja Novedades no siempre puede leer las fichas. Las empresas se limitan a las del usuario.

        @return hr.employee
        """
        self.ensure_one()
        domain = [("company_id", "in", (self.company_ids & self.env.companies).ids),
                  ("id", "not in", self.excluded_employee_ids.ids)]
        if self.excluded_department_ids:
            domain += ["!", ("department_id", "child_of", self.excluded_department_ids.ids)]
        return self.env["hr.employee"].sudo().search(domain)

    def action_calculate(self):
        """Arma la lista: a quién se le carga, desde qué día, y quién queda para revisar. No carga nada."""
        self.ensure_one()
        self.check_access("write")
        if not self.company_ids <= self.env.companies:
            raise UserError(self.env._("Elegí arriba a la derecha todas las empresas del cierre para calcularlo."))
        lines = {line.employee_id.id: line for line in self.sudo().line_ids}
        employees = self._get_employees()
        # Quien salió del cierre solo importa si el cierre le había cargado algo
        others = self.env["hr.employee"].sudo().browse(
            [employee_id for employee_id, line in lines.items() if line.leave_id]) - employees
        data = self._collect(employees | others)
        commands = []
        for employee in employees | others:
            line = lines.pop(employee.id, self.env["hr.vacation.closure.line"].sudo())
            vals = self._line_vals(employee, line, employee in employees, data)
            commands.append(Command.update(line.id, vals) if line
                            else Command.create({**vals, "employee_id": employee.id}))
        commands += [Command.delete(line.id) for line in lines.values()]
        self.sudo().write({"line_ids": commands, "calculated": True})
        self.invalidate_recordset(["load_line_ids", "review_line_ids"])
        return True

    def _collect(self, employees):
        """Lee de una vez lo que hace falta de todas las personas.

        @return dict con saldos, bajas programadas y novedades vigentes, por persona.
        """
        Allocation = self.env["hr.leave.allocation"].sudo()
        allocations = Allocation.search([
            ("employee_id", "in", employees.ids), ("holiday_status_id.is_lct_vacation", "=", True),
            ("state", "=", "validate")])
        # El saldo no depende formalmente de las vacaciones cargadas: sin esto puede venir viejo
        allocations.invalidate_recordset(["leaves_taken", "virtual_remaining_leaves"])
        departures = self.env["hr.employee.departure"].sudo().search([
            ("employee_id", "in", employees.ids), ("state", "=", "scheduled"), ("date", "<=", self.date_end)])
        leaves = self.env["hr.leave"].sudo().search([
            ("employee_id", "in", employees.ids), ("state", "in", ACTIVE_STATES),
            ("request_date_from", "<=", self.date_end),
            ("request_date_to", ">=", self.date_end - timedelta(days=366))], order="request_date_from")
        return {
            "allocations": allocations.grouped("employee_id"),
            "departures": departures.grouped("employee_id"),
            "leaves": leaves.grouped("employee_id"),
        }

    def _line_vals(self, employee, line, included, data):
        """Decide qué pasa con una persona.

        @param line Renglón que ya tenía, o vacío.
        @param included Si sigue dentro del cierre.
        @param data Resultado de `_collect`.
        @return Valores del renglón.
        """
        leave = line.leave_id
        if not leave:
            return self._new_line_vals(employee, data)
        days = int(leave.number_of_days)
        vals = {"days": days, "date_from": leave.request_date_from, "date_to": leave.request_date_to, "reason": False}
        if leave.state not in ACTIVE_STATES:
            return {**vals, "state": "review", "reason": self.env._("Las vacaciones de este cierre se rechazaron a mano")}
        if (leave.request_date_from, leave.request_date_to) != (line.loaded_from, line.loaded_to):
            return {**vals, "state": "done", "reason": self.env._("Corregida a mano: el cierre no la cambia")}
        if not employee.active:
            return {**vals, "state": "review", "reason": self.env._("La persona ya no está activa")}
        if not included:
            return {**vals, "state": "remove", "reason": self.env._("Quedó fuera del cierre")}
        start = self.date_end - timedelta(days=days - 1)
        if (start, self.date_end) == (line.loaded_from, line.loaded_to):
            return {**vals, "state": "done"}
        vals.update(date_from=start, date_to=self.date_end)
        problem = self._period_problem(employee, start, data, leave)
        if problem:
            return {**vals, "state": "review", "reason": problem}
        return {**vals, "state": "move", "reason": self.env._(
            "Hoy está cargada del %(desde)s al %(hasta)s",
            desde=line.loaded_from.strftime("%d/%m/%Y"), hasta=line.loaded_to.strftime("%d/%m/%Y"))}

    def _new_line_vals(self, employee, data):
        """@return Valores del renglón de quien todavía no tiene vacaciones de este cierre."""
        allocations = data["allocations"].get(employee, self.env["hr.leave.allocation"])
        current = allocations.filtered(lambda a: a.lct_year == self.year)
        due = current.number_of_days if current else 0
        available = current._lct_available() if current else 0
        vals = {"days": due, "date_from": False, "date_to": False, "state": "review"}
        previous = sum(a._lct_available() for a in allocations if a.lct_year < self.year)
        if not current:
            return {**vals, "reason": self.env._("No tiene asignadas las vacaciones %s", self.year)}
        if available <= 0:
            return {**vals, "reason": self.env._("No le quedan días de %s", self.year)}
        if available != due:
            return {**vals, "reason": self.env._(
                "Le quedan %(quedan)g de %(total)g días", quedan=available, total=due)}
        if previous:
            return {**vals, "reason": self.env._("Tiene %g días de años anteriores", previous)}
        if due != int(due):
            return {**vals, "reason": self.env._("Le corresponden %g días: no es un número entero", due)}
        start = self.date_end - timedelta(days=int(due) - 1)
        vals.update(date_from=start, date_to=self.date_end)
        if current.date_from > start:
            return {**vals, "reason": self.env._(
                "Puede tomarlas recién desde el %s", current.date_from.strftime("%d/%m/%Y"))}
        problem = self._period_problem(employee, start, data)
        if problem:
            return {**vals, "reason": problem}
        started = start < fields.Date.context_today(self)
        return {**vals, "state": "ready", "reason": started and self.env._("Ojo: el primer día ya pasó")}

    def _period_problem(self, employee, start, data, own=None):
        """@param own Vacaciones del propio cierre, que no cuentan como superpuestas.
        @return Por qué la persona no puede tomar esas fechas, o False."""
        departure = data["departures"].get(employee)
        if departure:
            return self.env._("Tiene una baja programada para el %s", departure[0].date.strftime("%d/%m/%Y"))
        for leave in data["leaves"].get(employee, []):
            if leave != own and leave.request_date_to >= start:
                return self.env._(
                    "Ya tiene «%(tipo)s» del %(desde)s al %(hasta)s", tipo=leave.holiday_status_id.name,
                    desde=leave.request_date_from.strftime("%d/%m/%Y"),
                    hasta=leave.request_date_to.strftime("%d/%m/%Y"))
        return False

    # ------------------------------------------------------------------ carga

    def action_load(self):
        """Carga, corrige y quita vacaciones según la lista. Antes vuelve a calcular, por si algo cambió."""
        self.ensure_one()
        if not self.calculated:
            raise UserError(self.env._("Cambió algo del cierre: calculalo de nuevo y revisá la lista antes de cargar."))
        self.action_calculate()
        counts = {}
        for state in ("remove", "move", "ready"):
            pending = self.line_ids.filtered(lambda line, state=state: line.state == state)
            counts[state] = pending._apply(state) if pending else 0
        self.message_post(body=self.env._(
            "Vacaciones cargadas: %(ready)s. Fechas corregidas: %(move)s. Quitadas: %(remove)s. "
            "Para revisar: %(review)s.", **counts, review=self.review_count))
        self.invalidate_recordset(["load_line_ids", "review_line_ids"])
        return True

    def action_view_leaves(self):
        """Abre en Novedades las vacaciones de este cierre, por ejemplo para registrar el aviso."""
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("hr_crucianelli_holidays.hr_leave_action_novedades")
        action["domain"] = [("id", "in", self.line_ids.leave_id.ids)]
        return action


class HrVacationClosureLine(models.Model):
    """Lo que pasa con una persona en un cierre de fábrica."""

    _name = "hr.vacation.closure.line"
    _description = "Persona en un cierre de fábrica"
    _order = "department_id, legajo, id"

    closure_id = fields.Many2one("hr.vacation.closure", required=True, index=True, ondelete="cascade")
    employee_id = fields.Many2one("hr.employee", string="Empleado", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="employee_id.company_id", store=True, index=True)
    legajo = fields.Integer(related="employee_id.legajo", store=True, aggregator=None)
    department_id = fields.Many2one(related="employee_id.department_id", store=True, string="Sector")
    days = fields.Float(string="Días que le corresponden", aggregator=None)
    date_from = fields.Date(string="Desde")
    date_to = fields.Date(string="Hasta")
    state = fields.Selection([
        ("ready", "Se carga"), ("move", "Cambia la fecha"), ("remove", "Se quita"), ("done", "Cargada"),
        ("review", "Para revisar"),
    ], string="Qué pasa", required=True, index=True)
    reason = fields.Char(string="Aclaración")
    leave_id = fields.Many2one("hr.leave", string="Vacaciones", ondelete="set null", index="btree_not_null")
    ## Fechas con las que el cierre cargó las vacaciones: si las actuales son otras, alguien las corrigió a mano.
    loaded_from = fields.Date()
    loaded_to = fields.Date()

    _employee_uniq = models.UniqueIndex("(closure_id, employee_id)", "La persona ya está en este cierre.")

    def _apply(self, state):
        """Carga, mueve o quita las vacaciones de estos renglones.

        Prueba con todos juntos. Si Odoo rechaza alguno, parte el grupo al medio hasta aislarlo: ese queda para
        revisar con el motivo y los demás se cargan igual.

        @param state "ready", "move" o "remove".
        @return Cuántos renglones se aplicaron.
        """
        try:
            with self.env.cr.savepoint():
                getattr(self, f"_apply_{state}")()
                self.env.flush_all()
            return len(self)
        except AccessError:
            raise
        except (UserError, ValidationError, DatabaseError) as error:
            self.env.invalidate_all(flush=False)
            if len(self) > 1:
                half = len(self) // 2
                return self[:half]._apply(state) + self[half:]._apply(state)
            reason = str(error).strip() if isinstance(error, UserError) else self.env._("Odoo no pudo cargarla")
            self.sudo().write({"state": "review", "reason": " ".join(reason.split())})
            return 0

    def _apply_ready(self):
        """Crea las vacaciones, aprobadas, y controla que hayan descontado del año del cierre.

        Sin el envío de mensajes persona por persona (`leave_fast_create`), igual que la carga grupal de Odoo.
        """
        Allocation = self.env["hr.leave.allocation"]
        types = {company: Allocation._lct_vacation_type(company) for company in self.company_id}
        leaves = self.env["hr.leave"].with_context(
            leave_fast_create=True, mail_activity_automation_skip=True).create([{
                "name": line.closure_id.name,
                "employee_id": line.employee_id.id,
                "holiday_status_id": types[line.company_id].id,
                "request_date_from": line.date_from,
                "request_date_to": line.date_to,
            } for line in self])
        leaves.filtered(lambda leave: leave.state != "validate").action_approve()
        for line, leave in zip(self, leaves, strict=True):
            line.sudo().write({
                "leave_id": leave.id, "state": "done", "reason": False,
                "loaded_from": leave.request_date_from, "loaded_to": leave.request_date_to})
        allocations = Allocation.sudo().search([
            ("employee_id", "in", self.employee_id.ids), ("lct_year", "=", self.closure_id.year),
            ("state", "=", "validate")])
        allocations.invalidate_recordset(["leaves_taken", "virtual_remaining_leaves"])
        if any(allocation._lct_available() for allocation in allocations):
            raise UserError(self.env._("Los días se descontarían de otro año: revisar sus saldos"))

    def _apply_move(self):
        """Pasa las vacaciones al último día nuevo. El aviso que se haya dado se borra, porque era por otra fecha."""
        for line in self:
            line.leave_id.write({"request_date_from": line.date_from, "request_date_to": line.date_to})
            line.sudo().write({
                "state": "done", "reason": False, "loaded_from": line.date_from, "loaded_to": line.date_to})

    def _apply_remove(self):
        """Rechaza las vacaciones de quien quedó fuera del cierre: le vuelven los días."""
        self.leave_id.action_refuse()
        self.sudo().unlink()
