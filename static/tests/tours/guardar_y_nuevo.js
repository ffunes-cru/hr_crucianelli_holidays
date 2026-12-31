/** @file Carga unas vacaciones y otra novedad seguidas con "Guardar y nuevo" y comprueba que el formulario vuelve vacío. */
import { registry } from "@web/core/registry";

const cargar = (legajo, persona, tipo) => [
    {
        content: "El formulario está vacío",
        trigger: ".o_field_widget[name=employee_id] input:value(/^$/)",
    },
    {
        content: "Buscar por legajo",
        trigger: ".o_field_widget[name=employee_id] input",
        run: `edit ${legajo}`,
    },
    {
        content: "Elegir a la persona",
        trigger: `.o-autocomplete--dropdown-item:contains('${persona}')`,
        run: "click",
    },
    {
        content: "Los datos de la persona se completaron",
        trigger: `.o_field_widget[name=employee_legajo]:contains('${legajo}')`,
    },
    {
        content: "Buscar el tipo",
        trigger: ".o_field_widget[name=holiday_status_id] input",
        run: `edit ${tipo}`,
    },
    {
        content: "Elegir el tipo",
        trigger: `.o-autocomplete--dropdown-item:contains('${tipo}')`,
        run: "click",
    },
    {
        content: "El tipo quedó elegido",
        trigger: `.o_field_widget[name=holiday_status_id] input:value('${tipo}')`,
    },
    {
        content: "Guardar y nuevo",
        trigger: "button[name=action_save_and_new]",
        run: "click",
    },
];

registry.category("web_tour.tours").add("hr_crucianelli_guardar_y_nuevo", {
    steps: () => [
        { trigger: ".o_list_button_add", run: "click" },
        ...cargar("9101", "Persona Tour Uno", "Vacaciones LCT"),
        ...cargar("9102", "Persona Tour Dos", "Suspensión"),
        {
            content: "Vuelve vacío",
            trigger: ".o_field_widget[name=employee_id] input:value(/^$/)",
        },
        {
            content: "Un solo paso para volver a la planilla",
            trigger: ".o_breadcrumb .o_back_button, .breadcrumb-item a",
            run: "click",
        },
        { trigger: ".o_data_row:contains('Persona Tour Uno')" },
        { trigger: ".o_data_row:contains('Persona Tour Dos')" },
    ],
});
