"""@file
Las vacaciones que carga RR. HH. pasan a quedar aprobadas al guardar en las bases ya instaladas: el dato es
noupdate. Sólo se toca el tipo del módulo si seguía con la aprobación que traía.
"""


def migrate(cr, version):
    cr.execute("""
        UPDATE hr_leave_type SET leave_validation_type = 'no_validation'
         WHERE leave_validation_type = 'hr'
           AND id IN (SELECT res_id FROM ir_model_data
                       WHERE module = 'hr_crucianelli_holidays' AND model = 'hr.leave.type'
                         AND name = 'leave_type_vacaciones_lct')
    """)
