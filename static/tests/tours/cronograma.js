/** @file Recorre el cronograma: filtrar por sector, pasar de mes y abrir unas vacaciones. */
import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("hr_cronograma_vacaciones", {
    steps: () => [
        {
            content: "Hay siete días pintados, sin aviso",
            trigger: ".o_cronograma_tabla:has(td.o_cronograma_aviso_missing:eq(6)) .o_cronograma_persona:contains(Persona Tour Uno)",
        },
        { trigger: ".o_cronograma select[name=department]", run: "selectByLabel Pintura cronograma" },
        { trigger: ".o_cronograma:contains(No hay vacaciones cargadas)" },
        { trigger: ".o_cronograma select[name=department]", run: "selectByLabel Soldadura cronograma" },
        { trigger: ".o_cronograma select[name=months]", run: "select 3" },
        { trigger: ".o_cronograma_tabla thead tr:nth-child(2)" },
        { trigger: "td.o_cronograma_aviso_missing:first", run: "click" },
        { trigger: ".o_form_view .o_field_widget[name=vacation_notice_state]:contains(Sin aviso)" },
    ],
});
