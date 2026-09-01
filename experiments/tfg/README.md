# Infraestructura de experimentos del TFG

Esta carpeta es el punto único de entrada para los experimentos reproducibles
de BB84 y E91. El simulador se usa mediante `Scenario`, `BB84Protocol`,
`E91Protocol`, `backend_from_scenario`, los extractores autoritativos/observables
y `write_artifact`. No modifica fórmulas ni interpreta un resultado como prueba
de seguridad.

## Ejecutar un experimento

Desde la raíz del checkout congelado y con el entorno de `uv.lock`:

```powershell
uv run python -m experiments.tfg.exp00_smoke
```

El humo ejecuta un BB84 ideal y un E91 ideal pequeños. No lanza la batería
científica. Se puede seleccionar otra raíz sin permitir sobrescrituras:

```powershell
uv run python -m experiments.tfg.exp00_smoke --output-root D:\resultados-tfg
```

La batería de verificación interna completa exige exactamente 20 semillas y
se niega a arrancar si hay cambios bajo `src/`. Debe ejecutarse desde un
worktree limpio del commit congelado, con los extras Aer y plot del lockfile:

```powershell
uv run --locked --extra aer --extra plot python -m experiments.tfg.internal_verification
```

Publica `artifacts/internal_verification/` de forma atómica, con una figura
SVG/PNG, tabla de repeticiones, tabla resumen e intervalos por experimento,
además de `internal_verification_report.md`. Si una predicción queda fuera de
la banda simultánea predefinida, esa familia se detiene y las demás continúan.

## Campaña exploratoria del capítulo 6

La ampliación experimental cruza distancia y cuentas oscuras, ventana y
`jitter`, frecuencia y memoria del detector, mecanismos con QBER semejante,
intensidad y distancia con estados señuelo, y ruido despolarizante en E91. El
perfil reducido sirve para comprobar el flujo completo antes de comprometer la
ejecución de tesis:

```powershell
uv run --locked --extra aer --extra plot python -m experiments.tfg.exploratory_campaign --profile quick --output-dir scratch/tfg-exploratory-quick
```

El perfil utilizado en la memoria emplea diez semillas comunes por celda y
completa 1380 ejecuciones:

```powershell
uv run --locked --extra aer --extra plot python -m experiments.tfg.exploratory_campaign --profile thesis --output-dir artifacts/tfg_exploratory_campaign
```

Como el resto de la infraestructura, el comando rechaza un destino existente y
publica el paquete de una vez. Si el árbol contiene cambios bajo
`src/qiskit_qkd`, se detiene salvo que se añada `--allow-source-dirty`; esta
opción no oculta el estado, sino que conserva en la configuración y el
manifiesto la revisión y las rutas modificadas. El paquete final contiene los
CSV crudos y agregados, los JSON por familia, las seis figuras en SVG y PNG, un
informe de alcance y los hashes SHA-256 de todos los archivos.

## Campaña de Eve adaptativa

El estudio de aprendizaje por refuerzo entrena una política tabular, persiste y
vuelve a cargar su artefacto versionado y, después, la evalúa congelada frente a
ausencia de ataque, intercepción fija, PNS completa, selección aleatoria y una
heurística pública. Las semillas del entorno están emparejadas entre políticas
y son distintas de las empleadas durante el entrenamiento.

El perfil reducido comprueba el recorrido completo:

```powershell
uv run --locked --extra aer --extra plot python -m experiments.tfg.adaptive_eve_campaign --profile quick --output-dir scratch/tfg-adaptive-quick --allow-source-dirty
```

El perfil utilizado en la memoria realiza 1200 pasos de aprendizaje y evalúa
la política en 50 episodios reservados de diez bloques:

```powershell
uv run --locked --extra aer --extra plot python -m experiments.tfg.adaptive_eve_campaign --profile thesis --output-dir artifacts/tfg_adaptive_eve_campaign --allow-source-dirty
```

La unidad independiente es el episodio, porque los bloques posteriores
dependen de las observaciones anteriores. El paquete conserva las trayectorias
de entrenamiento, las filas por episodio y bloque, los intervalos de Student,
las diferencias emparejadas, la tabla Q, el digest de la política y una figura
en PNG y SVG. La estimación de información de Eve es un diagnóstico interno
para entrenamiento fuera de línea y no una observación de un enlace físico.

### Contraste en fibra y con cuentas oscuras

La segunda campaña evita trasladar una tabla Q aprendida en condiciones
ideales a un entorno distinto. Entrena dos políticas independientes con la
misma escala y los mismos hiperparámetros: una en el escenario ideal y otra en
20 km de fibra, con 0,2 dB/km de atenuación, un detector umbral del 25 % de
eficiencia y una probabilidad declarada de clic oscuro por puerta. Después
congela cada artefacto y repite la comparación emparejada con las cinco líneas
base. Un barrido adicional, ejecutado sin Eve, separa el crecimiento de la
QBER debido al receptor de los cambios provocados por la política.

El perfil de tesis utiliza 4096 pulsos por bloque, 100 episodios de
entrenamiento y 50 episodios reservados de ocho bloques:

```powershell
uv run --locked --extra aer --extra plot python -m experiments.tfg.adaptive_eve_physical_campaign --profile thesis --output-dir ..\tfg_adaptive_eve_physical_run
```

El paquete contiene las dos campañas completas, los datos crudos y agregados
del barrido de cuentas oscuras, una comparación gráfica en PNG y SVG y un
manifiesto recursivo con los hashes de todos los archivos. La configuración del
detector se plantea como una condición de esfuerzo explícita; no pretende
describir por sí sola el rendimiento de cualquier receptor comercial.
Para una ejecución final, el comando exige que el árbol de Git esté limpio y
sitúa la salida fuera del checkout, de modo que los propios artefactos no
alteren el estado registrado. La opción `--allow-source-dirty` queda reservada
para pruebas exploratorias y conserva en el manifiesto las rutas modificadas.

## Añadir un experimento

1. Cree `experiments/tfg/expNN_nombre.py` con una función `main()`.
2. Parta de `DEFAULT_CONFIG.bb84` o `DEFAULT_CONFIG.e91`.
3. Cambie una variable con `modify_scenario_parameter`, o construya un barrido
   con `run_sweep`. No edite diccionarios de escenario sin revalidarlos.
4. Use `run_experiment` con una lista de `ExperimentCase`. Todos los casos y
   puntos del barrido recibirán, en el mismo orden, `repetition_seeds`; así las
   comparaciones quedan emparejadas.
5. Para inspeccionar datos internos del simulador, cree una configuración con
   `diagnostic_view=True`. La vista normal no exporta campos observables de Eve.

Las semillas, repeticiones, tamaños de muestra, rutas, formatos de nombres,
nivel de confianza y escenarios base están en `configuration.py`. Un
experimento puede crear una copia inmutable de `TFGExperimentConfig` con valores
pequeños para sus pruebas, pero debe quedar registrada en `configuration.json`.

## Resultados

Cada ejecución aparece en `experiments/tfg/outputs/<experimento>_<UTC>/` (o en
la raíz indicada) y se publica de una vez. Si el destino ya existe, la ejecución
falla; nunca se reemplaza silenciosamente. El directorio contiene:

- `<experimento>.json`: manifiesto canónico de las ejecuciones;
- `<experimento>.csv`: filas sin procesar;
- `<experimento>_aggregate.csv`: agregados e intervalos configurados;
- `<experimento>_aggregate.json`: manifiesto canónico del CSV agregado;
- `figure.svg` y `figure.png`;
- `summary.md`, sin conclusiones científicas;
- `configuration.json`, con la configuración y escenarios solicitados.

Una cancelación cooperativa se solicita con `CancellationToken` y su método
`check`. El runner no publica el directorio final si la cancelación o cualquier
otro error ocurre antes de completar todos los archivos.

## Campos para la memoria

Para QBER use conjuntamente `qber_defined`, `qber_value`,
`qber_error_count`, `qber_bit_count`, `qber_evidence_method` y el intervalo
basado en conteos del CSV agregado. Una QBER sin bits cribados es `null`, no
cero. `qber_count_source` distingue el conteo agregado directo de un numerador
reconstruido exactamente a partir de la proporción autoritativa y su tamaño de
muestra. Para decisiones use `threshold_decision` y
`threshold_decision_origin`; para tasas use `rate_estimate_bps`, `rate_status`
y `rate_applicable`; para verificación use `verification_status`. En E91,
acompañe `chsh_s` con los conteos de `bell_counts` y las limitaciones científicas
documentadas por el simulador.

Los campos `legacy_qber`, `legacy_abort` y
`legacy_secret_key_rate_bps` existen solo para auditoría y no deben ser la única
base de una interpretación. Conserve además `scenario`, los digest solicitado y
efectivo, semilla, repetición, commit, versiones y configuración utilizada.
