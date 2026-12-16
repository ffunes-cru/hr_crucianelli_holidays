import { Component, onWillStart, useRef, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { Dialog } from "@web/core/dialog/dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

class SaludoCumpleanos extends Component {
    static template = "hr_crucianelli_holidays.SaludoCumpleanos";
    static components = { Dialog };
    static props = { close: Function, name: String };

    setup() {
        this.notification = useService("notification");
        this.messageInput = useRef("message");
        this.state = useState({
            message: `🎉 ¡Feliz cumpleaños, ${this.props.name}! 🎂 De parte de todo el equipo del Grupo Crucianelli, te deseamos un excelente día. ¡Un gran abrazo! 🎈`,
        });
    }

    async copy() {
        try {
            await browser.navigator.clipboard.writeText(this.state.message.trim());
            this.notification.add("Saludo copiado. Ya podés pegarlo en WhatsApp.", { type: "success" });
            this.props.close();
        } catch {
            this.messageInput.el.focus();
            this.messageInput.el.select();
            this.notification.add("Seleccioné el saludo para que lo copies con Ctrl+C.", { type: "warning" });
        }
    }
}

export class NovedadesInicio extends Component {
    static template = "hr_crucianelli_holidays.NovedadesInicio";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.dialog = useService("dialog");
        this.dateFormat = new Intl.DateTimeFormat("es-AR", {
            day: "numeric",
            month: "long",
            timeZone: "UTC",
        });
        onWillStart(async () => {
            this.dashboard = await this.orm.call("hr.employee", "get_novedades_inicio");
        });
    }

    get birthdaySections() {
        return [
            { title: "Hoy", people: this.dashboard.birthdays.filter((person) => person.today) },
            {
                title: `Próximos ${this.dashboard.upcoming_days} días`,
                people: this.dashboard.birthdays.filter((person) => !person.today),
            },
        ];
    }

    openNovedades() {
        return this.action.doAction("hr_crucianelli_holidays.hr_leave_action_novedades");
    }

    prepareGreeting(person) {
        this.dialog.add(SaludoCumpleanos, { name: person.name });
    }
}

registry.category("actions").add("hr_crucianelli_holidays.novedades_inicio", NovedadesInicio);
registry.category("view_widgets").add("hr_novedades_resumen", { component: NovedadesInicio });
