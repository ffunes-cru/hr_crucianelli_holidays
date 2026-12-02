"""@file
Marca el tipo "Falta injustificada" en las bases ya instaladas (el dato es noupdate), si no hay ninguno marcado.
"""


def migrate(cr, version):
    cr.execute("""
        UPDATE hr_leave_type SET is_unjustified = TRUE
         WHERE id = (SELECT res_id FROM ir_model_data
                      WHERE module = 'hr_crucianelli_holidays' AND name = 'leave_type_falta_injustificada')
           AND NOT EXISTS (SELECT 1 FROM hr_leave_type WHERE is_unjustified)
    """)
