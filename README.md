# Novedades y Vacaciones LCT Crucianelli (`hr_crucianelli_holidays`)

Fase 2 del reemplazo de la app de Gestión de Personas, sobre el módulo Ausencias de Odoo 19 Community:
tipos de novedad con código, vacaciones según la Ley de Contrato de Trabajo e indicador de ausentismo.

Depende de `hr_holidays`, `hr_crucianelli` y `hr_holidays_natural_period`
([OCA/hr-holidays](https://github.com/OCA/hr-holidays), días corridos).

## Tipos de novedad

Cada novedad de la app es un tipo de ausencia con un **código**, que es lo que usa la liquidación para
reconocerla:

| Código | Tipo | Unidad | Certificado | Cuenta para el ausentismo |
|---|---|---|---|---|
| `VAC` | Vacaciones LCT | Días corridos | No | No |
| `ENF` | Ausencia por enfermedad | Días | Sí | Sí |
| `ART` | Accidente laboral (ART) | Días | Sí | Sí |
| `PERM_MED` | Permiso médico | Horas | Sí | Sí |
| `LIC_ESP` | Licencia especial | Días | No | Sí |
| `SUSP` | Suspensión | Días | No | Sí |
| `FALTA` | Falta injustificada | Días | No | Sí |
| `CAPAC` | Capacitación | Horas | No | No |
| `LIC_NAC` | Licencia por nacimiento (tope 2) | Días corridos | Sí | Sí |
| `LIC_MAT` | Licencia por matrimonio (tope 10) | Días corridos | Sí | Sí |
| `LIC_FALL` | Licencia por fallecimiento de cónyuge, conviviente, hijo o padre (tope 3) | Días corridos | Sí | Sí |
| `LIC_FALL_HNO` | Licencia por fallecimiento de hermano (tope 1) | Días corridos | Sí | Sí |
| `LIC_EXAM` | Licencia por examen (tope 2 por examen) | Días corridos | Sí | Sí |
| `VIAJE` | Viaje de trabajo | Horas | No | No |
| `HO` | Home Office | Horas | No | No |

Las licencias `LIC_*` son las de la LCT (art. 158) con el mínimo legal de días; RR. HH. ajusta los topes si el
convenio da más y agrega las que falten. `LIC_ESP` queda para el resto y para el histórico de la app.
`VIAJE` y `HO` son tiempo trabajado fuera de la planta: justifican el día sin fichadas y no cuentan como
ausencia. El *Trabajo remoto* estándar de Odoo (`hr_homeworking`) sólo muestra dónde trabaja cada uno; el
control de fichadas no lo lee.

Novedades y vacaciones se cargan **sin validación**: quedan aprobadas al guardar, y RR. HH. corrige las fechas
después sin volver a aprobar. Las vacaciones sólo las carga RR. HH. (*Ausencias: Oficial*): el empleado no las pide
y el servidor rechaza que se las cargue. Son de todas las empresas y se ajustan en *Novedades › Configuración › Tipos de permisos*;
una actualización del módulo no pisa los cambios.

La aplicación de Odoo (*Time Off*, "Vacaciones" en castellano) se renombra a **Novedades**. Las vacaciones son un tipo
de novedad más, sobre el mismo modelo `hr.leave`: el control de fichadas, el ausentismo y la liquidación leen de un
solo lugar.

| Menú | Para qué |
|---|---|
| **Novedades** | Cargar y consultar todo, vacaciones incluidas |
| **Novedades por día** | Quién tiene algo vigente en una fecha |
| **Cronograma de vacaciones** | Quién falta cada día, por sector |
| **Saldos de vacaciones** | Días que corresponden, tomados y saldo; asignación anual |
| **Reportes** y **Configuración** | Los del estándar y el indicador de ausentismo |

*Mi tiempo*, *Información general* y *Gestión*, del estándar, quedan archivados en `views/menus.xml`: los empleados no
entran a Odoo y *Gestión* repetía Novedades. Quien no tiene permisos de Novedades no ve la aplicación.

Cada tipo tiene además estos parámetros, para que RR. HH. arme sus propios tipos (por ejemplo, cada licencia
especial):

- **Tope de días** de una novedad de ese tipo (vacío: sin tope).
- **Plazo del certificado**, en horas (48 por defecto), si el tipo pide certificado. Vencido el plazo sin
  adjunto, la novedad muestra un aviso y aparece en el filtro *Certificado vencido*. Es sólo un aviso: RR. HH.
  decide caso por caso, y con *Pasar a injustificada* rechaza la novedad y crea la falta por las mismas fechas.
- **Falta injustificada**: marca el tipo que se usa para eso, acá y en el control de fichadas.

Llegada tarde, salida anticipada, "no trajo tarjeta" y horas extra **no** son ausencias: salen del reloj y están
en `hr_crucianelli_attendance`.

## Consultar las novedades de un día

En la pestaña **Novedades por día**, elegí una fecha en el calendario. La pantalla muestra las novedades
cuyo período incluye ese día, incluidas las vacaciones, con el estado de cada registro. Marcá
**Incluir rechazadas y canceladas** para sumarlas al listado y al total. Con **Tipo de novedad** se deja
uno solo, por ejemplo *Vacaciones LCT* para ver quién está de vacaciones. La consulta respeta las
empresas seleccionadas en Odoo y los permisos de Ausencias.

## Cronograma y aviso de vacaciones

**Novedades → Cronograma de vacaciones** muestra uno o tres meses: una fila por persona, agrupadas por sector, y cuántas
faltan cada día. Se filtra por sector y al hacer clic en unas vacaciones se abren. Cada uno ve ahí las mismas
vacaciones que ya puede ver en la planilla.

La LCT pide avisar las vacaciones con **45 días** de anticipación (art. 154). En cada una se registra *Avisado el*, y
Odoo calcula la anticipación y si el aviso quedó *En término*, con *Menos de 45 días* o *Sin aviso*:

- **De a uno**, en el formulario de las vacaciones, que también muestra hasta qué día se puede avisar.
- **De a varios**, eligiéndolas en la planilla y apretando **Registrar aviso**, que aparece al elegir vacaciones.
- Los filtros *Vacaciones sin aviso* y *Avisadas con menos de 45 días* arman la lista de lo que falta.

Si después cambia el **primer día**, el aviso se borra, porque era por otra fecha, y queda anotado en el historial. El
aviso lo registra RR. HH. (*Ausencias: Oficial*); Odoo no le avisa a la persona.

## Cierre de fábrica

Carga de una vez las vacaciones de todos, para que terminen el mismo día. Se abre desde **Novedades → Saldos de
vacaciones → Cierre de fábrica** y lo usa RR. HH. (*Ausencias: Oficial*). Las reglas salen del issue #12.

1. Se crea con el **último día**, las empresas y a quién dejar afuera (sectores, con sus subsectores, o personas).
2. **Calcular** arma la lista sin cargar nada. El primer día de cada uno sale de los días que le corresponden.
3. **Cargar vacaciones** las crea, aprobadas.

Solo se carga a quien tiene disponibles **todos** los días del año. Los demás quedan en **Para revisar**, con el motivo:
sin asignación, sin saldo, saldo parcial, días de años anteriores, otra novedad en esas fechas o una baja programada.
También va ahí quien Odoo rechace al cargar, sin frenar al resto.

El cierre se puede editar después: se vuelve a calcular y a cargar, y corrige las fechas o quita las vacaciones que él
mismo cargó. Lo que RR. HH. corrigió o rechazó a mano no se toca. No se borra un cierre con vacaciones vigentes.

Los modelos son `hr.vacation.closure` y `hr.vacation.closure.line`; la lista queda guardada para resolver los casos.

## Cargar una novedad

Entrá en **Novedades → Novedades → Nuevo** y elegí al colaborador. RR. HH. puede buscarlo por nombre,
legajo o DNI. Al elegirlo se completa el sector y, en una sesión multiempresa, se muestra su empresa.
Elegí el tipo de novedad (en *Vacaciones LCT* se ve el saldo), indicá las fechas y, si el tipo es por horas, el horario desde y hasta.
Odoo muestra la cantidad calculada según el calendario del empleado y la unidad del tipo.
Agregá observaciones y adjuntá un certificado o comprobante si corresponde.

Para cargar varias seguidas usá **Guardar y nuevo**: guarda la novedad y deja el formulario vacío.

Al guardar volvés a encontrar el registro en la planilla, que muestra primero las novedades más
recientes. Podés consultar o adjuntar documentación después desde el registro. A la izquierda se filtra
por empresa, tipo de novedad y sector.

## Vacaciones LCT

Días corridos que corresponden por año, según la antigüedad **al 31 de diciembre** de ese año (art. 150):

| Antigüedad | Días |
|---|---|
| Hasta 5 años | 14 |
| Más de 5 | 21 |
| Más de 10 | 28 |
| Más de 20 | 35 |

- **Ingreso en el año** (arts. 151 y 153): con al menos la mitad de los días hábiles trabajados, 14 días; si
  no, 1 día cada 20 días hábiles trabajados. Los días hábiles son los del horario de la persona.
- **Antigüedad:** se cuenta desde *Antigüedad reconocida desde* (ficha del empleado) y, si está vacía, desde la
  fecha de ingreso del contrato.
- **Asignación:** una por persona y por año, sobre el tipo *Vacaciones LCT*, válida desde el 1/10. Una tarea
  diaria la crea desde esa fecha para quien le falte; el botón *Asignar vacaciones de un año*, en
  *Novedades › Saldos de vacaciones*, lo hace a mano para cualquier año. No modifica las que ya existen: un
  saldo mal cargado se corrige en la columna *Corresponden* de la misma pantalla.
- **Saldos** (*Novedades › Saldos de vacaciones*): corresponden, tomados, liquidados y saldo, por
  persona y año. Los días liquidados (pagados sin gozar) se cargan a mano y descuentan del saldo.
- **De qué año se descuenta:** primero del más viejo que tenga días, sin contar los liquidados. Odoo, sin este módulo,
  descuenta de la asignación creada última y no conoce los días liquidados.
  La ficha de la persona muestra el mismo saldo: el total en el botón *Vacaciones LCT* y el detalle por año
  en la pestaña del mismo nombre (lo ve quien es *Ausencias: Oficial*).

## Indicador de ausentismo

*Ausencias › Informes › Indicador de ausentismo*: horas perdidas / horas laborables teóricas × 100, por
empresa y sector, con el detalle por tipo de novedad.

- **Horas teóricas:** las del horario de cada persona en el período, sin feriados, desde su ingreso y hasta su
  egreso.
- **Horas perdidas:** las de las ausencias **aprobadas** de los tipos marcados *Cuenta para el ausentismo*.

Las ausencias que detecta el control de fichadas no entran solas: cuentan cuando se cargan como *Falta
injustificada* u otra novedad.

## Con `payroll_arg`

`payroll_arg` paga las vacaciones aprobadas y reconoce el tipo por el código `VAC`, así que lee las de este
módulo. También crea su propio tipo "Licencia por Vacaciones (LCT)", sin asignación: con los dos módulos
instalados conviene archivar ese y usar *Vacaciones LCT*.

## Tests

```sh
.venv/bin/python odoo-bin -d <base_de_prueba> --addons-path=<oca>,addons,odoo/addons \
    -i hr_crucianelli_holidays --test-tags=/hr_crucianelli_holidays --stop-after-init
```

## Licencia

AGPL-3.0. Ver `LICENSE`.
