/** @file Botón "Guardar y nuevo" de los formularios de novedades y vacaciones. */
import { registry } from "@web/core/registry";
import { formView } from "@web/views/form/form_view";
import { FormController } from "@web/views/form/form_controller";

export class NovedadFormController extends FormController {
    /**
     * Guarda con el mismo circuito que el botón "Nuevo" y deja el formulario vacío. Si faltan datos no guarda y
     * el formulario queda como estaba. No pasa por el servidor como acción: apilaría una pantalla por novedad.
     */
    async beforeExecuteActionButton(clickParams) {
        if (clickParams.name === "action_save_and_new") {
            await this.create();
            return false;
        }
        return super.beforeExecuteActionButton(...arguments);
    }
}

registry.category("views").add("hr_novedad_form", { ...formView, Controller: NovedadFormController });
