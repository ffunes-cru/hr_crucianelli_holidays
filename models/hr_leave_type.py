"""@file
Tipo de novedad: código para la liquidación y si cuenta para el ausentismo.
"""
from odoo import fields, models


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

    _code_company_uniq = models.UniqueIndex(
        "(code, COALESCE(company_id, 0)) WHERE code IS NOT NULL AND code <> ''",
        "Ya hay un tipo de novedad con ese código.",
    )
