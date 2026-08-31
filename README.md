<p align="center">
  <img src="panel/web/public/favicon.svg" width="88" alt="Logotipo de qiskit-qkd">
</p>

<h1 align="center">qiskit-qkd</h1>

<p align="center">
  <strong>Un laboratorio reproducible para estudiar distribución cuántica de claves.</strong><br>
  BB84, E91, canales ópticos, detectores, estados señuelo, Eve y análisis estadístico sobre circuitos reales de Qiskit.
</p>

<p align="center">
  <a href="https://www.python.org/"><img alt="Python 3.12+" src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white"></a>
  <a href="https://www.ibm.com/quantum/qiskit"><img alt="Qiskit 2" src="https://img.shields.io/badge/Qiskit-2.x-6929C4?logo=qiskit&logoColor=white"></a>
  <a href="LICENSE"><img alt="Licencia Apache 2.0" src="https://img.shields.io/badge/licencia-Apache--2.0-2ea44f"></a>
  <img alt="Ámbito educativo y de investigación" src="https://img.shields.io/badge/ámbito-investigación%20y%20docencia-0891b2">
</p>

<p align="center">
  <a href="#inicio-rápido">Inicio rápido</a> ·
  <a href="#panel-visual">Panel visual</a> ·
  <a href="#experimentos-reproducibles">Experimentos</a> ·
  <a href="DOCUMENTACION.md">Documentación técnica</a>
</p>

---

`qiskit-qkd` simula la cadena completa de un enlace QKD: fuente, canal, sincronización, detector, circuito cuántico, criba y postprocesado. Qiskit se ocupa del estado y la medida cuánticos; una capa de eventos modela pérdidas fotónicas, ventanas temporales, cuentas oscuras, tiempo muerto y otros efectos que no deben convertirse artificialmente en estados `|0⟩`.

El mismo núcleo alimenta una API de Python, campañas reproducibles y un panel local para diseñar escenarios, ejecutar experimentos, comparar resultados y exportar curvas.

> [!IMPORTANT]
> Es un simulador educativo y de investigación. Las tasas de clave son diagnósticos asintóticos; el proyecto no genera claves operativas ni constituye una prueba de seguridad finite-key o componible.

## Qué se puede investigar

| Pregunta | Modelos disponibles | Evidencia que produce |
| --- | --- | --- |
| ¿Cómo cambia BB84 con la distancia o la pérdida? | Fibra, espacio libre, satélite, espacio profundo y medio subacuático | Ganancia, QBER, detecciones y tasas estimadas |
| ¿Qué limita al receptor? | Eficiencia, dark counts, fondo, jitter, drift, tiempo muerto y postpulso | Conteos de descarte y trazas temporales |
| ¿Cómo se comportan los estados señuelo? | Fuentes coherentes débiles, intensidades signal/decoy/vacuum y ataque PNS | Ganancias por intensidad, `Y1`, `Q1`, `e1` y tasa diagnóstica |
| ¿Qué revela un ataque? | Intercept-resend, PNS y una Eve adaptativa con Q-learning tabular | QBER público, abortos, acciones y diagnósticos separados de Eve |
| ¿Qué ocurre en E91? | Pares Bell, ruido, pérdidas por brazo y ajustes CHSH | QBER de clave, correlaciones y valor `S` |
| ¿El resultado se puede repetir? | Semillas, digests de escenario, versiones, commit y hashes de artefactos | JSON/CSV, manifiestos y figuras SVG/PNG |

## Un resultado real del repositorio

La campaña de Eve adaptativa conserva la evolución de la recompensa, la exploración y los valores Q aprendidos. La política se congela antes de compararla con estrategias fijas, aleatorias y heurísticas sobre semillas reservadas.

<p align="center">
  <img src="artifacts/tfg_adaptive_eve_campaign/adaptive_eve_learning.png" alt="Evolución del entrenamiento de Eve adaptativa" width="100%">
</p>

La figura no demuestra que un ataque sea seguro u óptimo. Documenta el comportamiento de una política dentro del escenario, catálogo de acciones, recompensa y semillas declarados en el [manifiesto de la campaña](artifacts/tfg_adaptive_eve_campaign/manifest.json).

## Inicio rápido

Requisitos: Python 3.12 o posterior. [`uv`](https://docs.astral.sh/uv/) es la ruta recomendada porque respeta el lockfile del proyecto.

```powershell
git clone https://github.com/JaviCKP/qiskit-qkd.git
cd qiskit-qkd
uv sync --locked --extra aer --extra plot --extra panel --extra dev
uv run python examples/bb84_ideal.py
```

Con `pip`:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[aer,plot,panel,dev]"
python examples\bb84_ideal.py
```

En macOS o Linux, activa el entorno con `source .venv/bin/activate`.

### API mínima

```python
from qiskit_qkd import BB84Protocol, Scenario
from qiskit_qkd.backends import backend_from_scenario

scenario = Scenario(pulses=4_096, clock_rate_hz=1_000_000.0, seed=7)
result = BB84Protocol().run(
    scenario,
    backend=backend_from_scenario(scenario),
)

print(result.summary())
print(result.assessment.qber_value)
```

`result.assessment` es la lectura autoritativa. Por ejemplo, una ejecución sin bits cribados devuelve `qber_value=None`; el `0.0` histórico de `metrics.qber` se conserva únicamente por compatibilidad.

## Panel visual

El panel une una API FastAPI con una interfaz React/Vite. Permite configurar escenarios sin escribir código, lanzar ejecuciones, guardar experimentos, revisar su procedencia y exportar datos o figuras.

```powershell
cd panel\web
npm.cmd install
npm.cmd run build
cd ..\..
uv run python -m panel.api
```

Abre [http://127.0.0.1:8000](http://127.0.0.1:8000). En macOS o Linux usa `npm` en lugar de `npm.cmd`.

El recorrido del panel separa tres operaciones:

1. **Diseñar** fija el protocolo y el escenario físico.
2. **Ejecutar y guardar** crea un resultado inmutable con su semilla y procedencia.
3. **Analizar** construye tablas y gráficas con una definición explícita del eje X, la respuesta y las repeticiones.

Una curva de **sensibilidad** parte del escenario guardado y ejecuta un barrido controlado al variar un parámetro. El snapshot original permanece intacto, aunque los puntos de la curva son nuevas simulaciones. Una curva de **evolución temporal** requiere perfiles dinámicos o datos temporales registrados durante la ejecución. Esta diferencia evita presentar un barrido de distancia como si fuera la historia temporal de un único experimento.

Consulta [la guía del panel](panel/README.md) para el modo de desarrollo, las pruebas de interfaz y el estudio de Eve adaptativa.

## Arquitectura

```mermaid
flowchart LR
    A[Scenario validado] --> B[Fuente y canal]
    B --> C[Timing y detector]
    C --> D[Circuitos Qiskit]
    D --> E[BB84 o E91]
    E --> F[Postprocesado]
    F --> G[Resultado y evaluación]
    G --> H[Panel, CSV, JSON y figuras]
```

La frontera entre capas es deliberada:

- **Qiskit:** preparación, rotaciones, entrelazamiento y medida del estado cuántico.
- **Capa de eventos:** emisión, supervivencia fotónica, pérdida, timing y clicks del detector.
- **Protocolos:** criba, muestreo público de QBER, reconciliación pedagógica y diagnósticos.
- **Análisis:** intervalos de confianza, barridos, filas observables y exportación reproducible.

Los diagnósticos privilegiados de Eve no aparecen en la proyección observable de Alice y Bob. El entrenamiento adaptativo puede usarlos para calcular la recompensa offline, pero la evaluación decide únicamente a partir de información pública.

## Ejemplos ejecutables

| Ejemplo | Comando |
| --- | --- |
| BB84 ideal y primer circuito | `uv run python examples/bb84_ideal.py` |
| Barrido de distancia en fibra | `uv run python examples/bb84_fiber_sweep.py` |
| Ruido de Aer | `uv run --extra aer python examples/bb84_aer_noisy.py` |
| Interceptar y reenviar | `uv run python examples/bb84_eve_intercept_resend.py` |
| Estados señuelo y PNS | `uv run python examples/bb84_decoy.py` |
| Eve adaptativa | `uv run python examples/bb84_adaptive_eve_study.py` |
| E91 y CHSH | `uv run python examples/e91_chsh.py` |
| Figuras listas para exportar | `uv run --extra plot python examples/bb84_visualization.py` |

El [índice de ejemplos](examples/README.md) describe cada escenario y sus dependencias opcionales.

## Experimentos reproducibles

Las campañas del TFG usan configuraciones congeladas, semillas predeclaradas y publicación atómica. Cada paquete conserva los datos crudos y agregados, la configuración, el commit productor, las versiones, el comando y hashes SHA-256.

```powershell
# Comprobación rápida de BB84 y E91
uv run python -m experiments.tfg.exp00_smoke

# Campaña exploratoria reducida
uv run --locked --extra aer --extra plot python -m experiments.tfg.exploratory_campaign `
  --profile quick --output-dir scratch/tfg-exploratory-quick

# Estudio adaptativo reducido
uv run --locked --extra aer --extra plot python -m experiments.tfg.adaptive_eve_campaign `
  --profile quick --output-dir scratch/tfg-adaptive-quick --allow-source-dirty
```

Evidencia incluida:

- [Resultados consolidados del capítulo 6](artifacts/final_tfg_experiments/chapter6_results.md), con verificaciones internas y comparaciones externas.
- [Informe de la campaña exploratoria](artifacts/tfg_exploratory_campaign/report.md), con seis familias de experimentos y sus CSV crudos.
- [Campaña de Eve adaptativa](artifacts/tfg_adaptive_eve_campaign/manifest.json), con política versionada, evaluación emparejada y figura de aprendizaje.
- [Cómo reproducir y ampliar los experimentos](experiments/tfg/README.md).

Los manifiestos identifican el commit que produjo cada resultado. Un paquete histórico sigue siendo auditable, pero no debe presentarse como una ejecución del `HEAD` actual.

## Validación y desarrollo

```powershell
uv run --locked pytest -q
uv run --locked ruff check .
uv build

cd panel\web
npm.cmd test -- --run
npm.cmd run lint
npm.cmd run build
```

La estructura principal es pequeña de recorrer:

```text
src/qiskit_qkd/   núcleo, protocolos, modelos y análisis
panel/            API FastAPI e interfaz React
examples/         ejemplos cortos y ejecutables
experiments/tfg/  campañas reproducibles
artifacts/        evidencia final con manifiestos y hashes
tests/            pruebas unitarias, de integración y científicas
docs/             modelos y guías especializadas
```

## Límites de interpretación

- Las estimaciones de tasa son pedagógicas y asintóticas; no incluyen análisis finite-key, autenticación clásica ni pruebas componibles.
- El valor CHSH se interpreta bajo fair sampling y no cierra loopholes experimentales.
- La información de Eve es un diagnóstico interno del simulador, no una observación disponible en un enlace físico.
- Los modelos de canal y detector son aproximaciones declaradas, no una certificación de hardware.
- Un resultado debe leerse junto con su escenario, semilla, backend, versiones e intervalos de confianza.

La explicación completa de las fórmulas y de estas fronteras está en [DOCUMENTACION.md](DOCUMENTACION.md). La política adaptativa se documenta por separado en [docs/adaptive_eve.md](docs/adaptive_eve.md).

## Licencia

Distribuido bajo [Apache License 2.0](LICENSE).
