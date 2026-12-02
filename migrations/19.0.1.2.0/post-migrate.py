"""@file
Las novedades (todo menos vacaciones) pasan a cargarse sin validación en las bases ya instaladas: el dato es
noupdate. Sólo se tocan los tipos del módulo que seguían con la aprobación de RR. HH. que traían.
"""


def migrate(cr, version):
    cr.execute("""
        UPDATE hr_leave_type SET leave_validation_type = 'no_validation'
         WHERE leave_validation_type = 'hr'
           AND id IN (SELECT res_id FROM ir_model_data
                       WHERE module = 'hr_crucianelli_holidays' AND model = 'hr.leave.type'
                         AND name <> 'leave_type_vacaciones_lct')
    """)
