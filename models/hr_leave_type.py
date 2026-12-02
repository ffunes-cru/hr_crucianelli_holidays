"""@file
Tipo de novedad: código para la liquidación, si cuenta para el ausentismo y sus parámetros (certificado, tope).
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
