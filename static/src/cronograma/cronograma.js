/** @file Cronograma de vacaciones por sector: una fila por persona, una columna por día. */
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Layout } from "@web/search/layout";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

const { DateTime } = luxon;
const MODEL = "hr.vacation.schedule";

export class CronogramaVacaciones extends Component {
    static template = "hr_crucianelli_holidays.CronogramaVacaciones";
    static components = { Layout };
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.display = { controlPanel: {} };
        this.state = useState({
            start: DateTime.local().startOf("month"),
            months: 1,
            department: false,
            departments: [],
            days: [],
            sectors: [],
        });
        onWillStart(async () => {
            this.state.departments = await this.orm.call(MODEL, "get_departments", []);
            await this.load();
        });
    }

    get end() {
        return this.state.start.plus({ months: this.state.months }).minus({ days: 1 });
    }

    get title() {
        const { start, months } = this.state;
        const name = (date) => date.setLocale("es").toFormat("LLLL yyyy");
        return months === 1 ? name(start) : `${name(start)} a ${name(this.end)}`;
    }

    /** Meses del encabezado, con cuántas columnas ocupa cada uno. */
    get monthHeaders() {
        return Array.from({ length: this.state.months }, (_, index) => {
            const month = this.state.start.plus({ months: index });
            return { key: index, name: month.setLocale("es").toFormat("LLLL yyyy"), span: month.daysInMonth };
        });
    }

    async load() {
        const { days, sectors } = await this.orm.call(MODEL, "get_schedule", [
            this.state.start.toISODate(),
            this.end.toISODate(),
            this.state.department,
        ]);
        Object.assign(this.state, { days, sectors });
    }

    async move(step) {
        this.state.start = this.state.start.plus({ months: step * this.state.months });
        await this.load();
    }

    async today() {
        this.state.start = DateTime.local().startOf("month");
        await this.load();
    }

    async onDepartment(ev) {
        this.state.department = Number(ev.target.value) || false;
        await this.load();
    }

    async onMonths(ev) {
        this.state.months = Number(ev.target.value);
        await this.load();
    }

    dayNumber(day) {
        return Number(day.date.slice(-2));
    }

    leaveOn(person, day) {
        return person.leaves.find((leave) => leave.date_from <= day.date && day.date <= leave.date_to);
    }

    cellClass(person, day) {
        const leave = this.leaveOn(person, day);
        const classes = day.weekend ? ["o_cronograma_finde"] : [];
        if (leave) {
            classes.push("o_cronograma_dia", `o_cronograma_aviso_${leave.notice}`);
        }
        return classes.join(" ");
    }

    cellTitle(person, day) {
        const leave = this.leaveOn(person, day);
        if (!leave) {
            return "";
        }
        const format = (date) => DateTime.fromISO(date).toFormat("dd/MM/yyyy");
        return `${person.name}: ${format(leave.date_from)} al ${format(leave.date_to)} (${leave.days} días)\n${leave.notice_label}`;
    }

    async open(person, day) {
        const leave = this.leaveOn(person, day);
        if (leave) {
            await this.action.doAction("hr_crucianelli_holidays.hr_leave_action_vacaciones", {
                viewType: "form",
                props: { resId: leave.id },
            });
        }
    }
}

registry.category("actions").add("hr_crucianelli_holidays.cronograma", CronogramaVacaciones);
