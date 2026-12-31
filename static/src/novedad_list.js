/** @file Lista de novedades: la de `hr_holidays` más el botón "Registrar aviso" cuando hay vacaciones elegidas. */
import { registry } from "@web/core/registry";
import { HolidaysListController, holidaysListView } from "@hr_holidays/views/list/holidays_list_controller";

export class NovedadListController extends HolidaysListController {
    /**
     * `hr_holidays` esconde todo botón que no sea Aprobar o Rechazar. El del aviso es el único de tipo acción que
     * depende de lo elegido: el de cargar a varios (`display="always"`) ya está siempre arriba.
     */
    displayButton(button) {
        if (button.clickParams.type === "action" && button.display !== "always") {
            return this.model.root.selection.some((record) => record.data.vacation_notice_state);
        }
        return super.displayButton(button);
    }
}

registry.category("views").add("hr_novedad_list", { ...holidaysListView, Controller: NovedadListController });
