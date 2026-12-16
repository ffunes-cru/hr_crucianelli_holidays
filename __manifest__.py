{
    "name": "Novedades y Vacaciones LCT Crucianelli",
    "version": "19.0.1.4.0",
    "category": "Human Resources/Time Off",
    "summary": "Tipos de novedad con código, vacaciones según la LCT e indicador de ausentismo",
    "author": "Franco Funes",
    "license": "AGPL-3",
    "depends": [
        "hr_holidays",
        "hr_holidays_natural_period",
        "hr_crucianelli",
    ],
    "assets": {
        "web.assets_backend": [
            "hr_crucianelli_holidays/static/src/novedades_inicio/novedades_inicio.js",
            "hr_crucianelli_holidays/static/src/novedades_inicio/novedades_inicio.xml",
        ],
    },
    "data": [
        "security/ir.model.access.csv",
        "data/hr_leave_type_data.xml",
        "data/ir_cron_data.xml",
        "views/menus.xml",
        "views/hr_leave_type_views.xml",
        "views/hr_leave_views.xml",
        "views/novedades_inicio_views.xml",
        "views/hr_leave_allocation_views.xml",
        "views/hr_employee_views.xml",
        "wizard/hr_lct_vacation_wizard_views.xml",
        "wizard/hr_absenteeism_report_views.xml",
    ],
    "application": False,
    "installable": True,
}
