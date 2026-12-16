"""@file
Tipo de novedad: código para la liquidación, si cuenta para el ausentismo y sus parámetros (certificado, tope).
"""
from odoo import api, fields, models

## Menús de Odoo que se renombran: la aplicación se llama "Vacaciones" (o "Time Off") y acá se cargan todas
## las novedades. Sólo se pisan los nombres de origen, no uno que haya puesto RR. HH.
CORE_MENU_NAMES = {
    "hr_holidays.menu_hr_holidays_root": ("Novedades", {"Time Off", "Vacaciones", "Ausencias", "Tiempo personal"}),
    "hr_holidays.menu_open_department_leave_approve": (
        "Todas las novedades", {"Time Off", "Vacaciones", "Ausencias", "Tiempo personal"}),
}

TYPE_CATALOG_XMLIDS = (
    "hr_holidays.hr_holidays_status_menu_configuration",
    "hr_holidays.open_view_holiday_status",
)
TYPE_CATALOG_ORIGINAL_NAMES = {"Time Off Types", "Tipos de ausencia", "Tipos de permiso",
                               "Tipos de permisos", "Tipos de tiempo personal"}


class HrLeaveType(models.Model):
    """Tipo de ausencia con el código que lee la liquidación."""

    _inherit = "hr.leave.type"

    code = fields.Char(
        string="Código", copy=False,
        help="Código corto de la novedad (VAC, ENF, ART...). Es el que usa la liquidación para saber cómo "
        "pagarla o descontarla; no cambiarlo una vez en uso.",
    )
    counts_as_absenteeism = fields.Boolean(
        string="Cuenta para el ausentismo", default=True,
        help="Las horas de este tipo se suman como horas perdidas en el indicador de ausentismo. "
        "Vacaciones y capacitación no cuentan.",
    )
    is_lct_vacation = fields.Boolean(
        string="Vacaciones LCT",
        help="Tipo sobre el que se asignan las vacaciones anuales según la antigüedad (LCT art. 150).",
    )

    is_unjustified = fields.Boolean(
        string="Falta injustificada",
        help="Tipo con el que queda registrada una ausencia no justificada: el que usa el control de fichadas "
        "al regularizar una ausencia como no justificada, y al pasar a injustificada una novedad sin certificado.",
    )
    certificate_deadline_hours = fields.Integer(
        string="Plazo del certificado (h)", default=48,
        help="Horas desde el inicio de la ausencia para presentar el certificado. Vencido el plazo, la novedad "
        "queda marcada con un aviso; RR. HH. decide si la pasa a injustificada. Sólo si el tipo pide certificado.",
    )
    max_days = fields.Float(
        string="Tope de días",
        help="Cantidad máxima de días de una novedad de este tipo. Vacío o cero: sin tope.",
    )

    _certificate_deadline_positive = models.Constraint(
        "CHECK(certificate_deadline_hours >= 0)", "El plazo del certificado no puede ser negativo.")
    _max_days_positive = models.Constraint("CHECK(max_days >= 0)", "El tope de días no puede ser negativo.")
    _code_company_uniq = models.UniqueIndex(
        "(code, COALESCE(company_id, 0)) WHERE code IS NOT NULL AND code <> ''",
        "Ya hay un tipo de novedad con ese código.",
    )

    @api.model
    def _rename_time_off_menus(self):
        """Identifica la aplicación y el catálogo con la terminología de Novedades.

        Corre en cada actualización, porque actualizar `hr_holidays` vuelve a cargar su traducción.
        """
        langs = [code for code, _name in self.env["res.lang"].get_installed() if code.startswith("es")]
        for xmlid, (name, originals) in CORE_MENU_NAMES.items():
            menu = self.env.ref(xmlid, raise_if_not_found=False)
            if not menu:
                continue
            for lang in langs:
                localized = menu.with_context(lang=lang)
                if localized.name in originals:
                    localized.name = name
        for xmlid in TYPE_CATALOG_XMLIDS:
            catalog = self.env.ref(xmlid)
            for lang in ["en_US", *langs]:
                localized = catalog.with_context(lang=lang)
                if localized.name in TYPE_CATALOG_ORIGINAL_NAMES:
                    localized.name = "Tipos de novedad"
