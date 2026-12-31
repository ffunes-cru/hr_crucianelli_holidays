/** @file Registra el aviso con el botón, como lo hace RR. HH.: aparece al elegir vacaciones, no con otra novedad. */
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("hr_registrar_aviso", {
    steps: () => [
        { trigger: ".o_data_row:contains(Persona Tour Dos) .o_list_record_selector input", run: "click" },
        { trigger: ".o_selection_container:not(:contains(Registrar aviso))" },
        { trigger: ".o_data_row:contains(Persona Tour Uno) .o_list_record_selector input", run: "click" },
        { trigger: ".o_selection_container:not(:contains(Cargar a varios))" },
        { trigger: ".o_selection_container button:contains(Registrar aviso)", run: "click" },
        { trigger: ".modal .o_field_widget[name=leave_count]:contains(1)" },
        { trigger: ".modal footer button.btn-primary", run: "click" },
        { trigger: "body:not(:has(.modal))" },
        { trigger: ".o_data_row:contains(Persona Tour Uno):not(:contains(Sin aviso))" },
    ],
});
