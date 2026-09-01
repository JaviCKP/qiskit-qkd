# Informe de verificación interna

Versión congelada: `12c159cf4471a3a13880bb55c84c35bd5090be53`. Estado dirty global durante la campaña: `false`; cambios bajo `src/`: `false`.

Se usaron las mismas 20 semillas en todos los puntos comparables. Las proporciones se agruparon por conteos y se acompañan de intervalos de Wilson al 95 %; las medias entre semillas usan Student al 95 %. Los percentiles no se usan como intervalos de confianza. Para decidir discrepancias en familias con varios puntos se aplicó una banda simultánea Bonferroni al 95 %; un fallo del intervalo individual que aún queda dentro de esa banda se clasifica como ‘superada con limitaciones’.

Este informe valida consistencia interna y predicciones analíticas del modelo educativo. No convierte tasas asintóticas, estimadores señuelo ni CHSH observado en una prueba de seguridad.

## Resumen

| Experimento | Clasificación | Comprobaciones | Ejecución detenida |
| --- | --- | ---: | --- |
| BB84 ideal | superada | 10 | no |
| Fuente coherente débil | superada | 9 | no |
| Fibra y detector | superada | 10 | no |
| Ruido cuántico | superada | 5 | no |
| Sincronización | superada | 10 | no |
| Eve interceptar-reenviar | superada | 5 | no |
| Estados señuelo y PNS | no concluyente | 36 | no |
| E91 | superada | 10 | no |

## BB84 ideal

Clasificación global: **superada**.

| Comprobación | Caso | Predicción | Media | Incertidumbre 95 % | Diferencia | Clasificación |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| QBER cribada | N=256 | 0 | 0 | 0.00074741164 | 0 | superada |
| coincidencia de bases | N=256 | 0.5 | 0.50117188 | 0.013690492 | 0.001171875 | superada |
| QBER definida | N=256 | 1 | 1 | — | 0 | superada |
| QBER cribada | N=1024 | 0 | 0 | 0.00018790444 | 0 | superada |
| coincidencia de bases | N=1024 | 0.5 | 0.49892578 | 0.0068471744 | -0.0010742188 | superada |
| QBER definida | N=1024 | 1 | 1 | — | 0 | superada |
| QBER cribada | N=4096 | 0 | 0 | 4.6860955e-05 | 0 | superada |
| coincidencia de bases | N=4096 | 0.5 | 0.50029297 | 0.0034238353 | 0.00029296875 | superada |
| QBER definida | N=4096 | 1 | 1 | — | 0 | superada |
| convergencia de la fracción de bases | 256→1024→4096 pulsos | 0.25 | 0.25008855 | — | 8.8547884e-05 | superada |

Criterios y observaciones:

- **QBER cribada / N=256:** predicción dentro del intervalo Wilson individual del 95 %. QBER definida por errores/bits cribados; cero no se infiere de ausencia de datos.
- **coincidencia de bases / N=256:** predicción dentro del intervalo Wilson individual del 95 %.
- **QBER definida / N=256:** todas las repeticiones tienen al menos un bit cribado.
- **QBER cribada / N=1024:** predicción dentro del intervalo Wilson individual del 95 %. QBER definida por errores/bits cribados; cero no se infiere de ausencia de datos.
- **coincidencia de bases / N=1024:** predicción dentro del intervalo Wilson individual del 95 %.
- **QBER definida / N=1024:** todas las repeticiones tienen al menos un bit cribado.
- **QBER cribada / N=4096:** predicción dentro del intervalo Wilson individual del 95 %. QBER definida por errores/bits cribados; cero no se infiere de ausencia de datos.
- **coincidencia de bases / N=4096:** predicción dentro del intervalo Wilson individual del 95 %.
- **QBER definida / N=4096:** todas las repeticiones tienen al menos un bit cribado.
- **convergencia de la fracción de bases / 256→1024→4096 pulsos:** la anchura Wilson decrece estrictamente; razón final/inicial ≈ 1/2².

Limitaciones:

- La convergencia se evalúa por contracción del intervalo, no por percentiles.

Figura principal: [exp01_bb84_ideal.svg](exp01_bb84_ideal.svg). Tabla: [exp01_bb84_ideal_summary.csv](exp01_bb84_ideal_summary.csv).

## Fuente coherente débil

Clasificación global: **superada**.

| Comprobación | Caso | Predicción | Media | Incertidumbre 95 % | Diferencia | Clasificación |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| frecuencia de fotones | mu=0.1; n=0 | 0.90483742 | 0.9046375 | 0.00091021937 | -0.00019991804 | superada |
| frecuencia de fotones | mu=0.1; n=1 | 0.090483742 | 0.090525 | 0.00088920093 | 4.1258196e-05 | superada |
| frecuencia de fotones | mu=0.1; n>=2 | 0.0046788402 | 0.0048375 | 0.00021506993 | 0.00015865984 | superada |
| frecuencia de fotones | mu=0.5; n=0 | 0.60653066 | 0.606755 | 0.0015137508 | 0.00022434029 | superada |
| frecuencia de fotones | mu=0.5; n=1 | 0.30326533 | 0.3030925 | 0.0014242675 | -0.00017282986 | superada |
| frecuencia de fotones | mu=0.5; n>=2 | 0.09020401 | 0.0901525 | 0.00088755131 | -5.1510431e-05 | superada |
| frecuencia de fotones | mu=1.0; n=0 | 0.36787944 | 0.3685775 | 0.001494998 | 0.00069805883 | superada |
| frecuencia de fotones | mu=1.0; n=1 | 0.36787944 | 0.3682675 | 0.0014947359 | 0.00038805883 | superada |
| frecuencia de fotones | mu=1.0; n>=2 | 0.26424112 | 0.263155 | 0.0013646161 | -0.0010861177 | superada |

Criterios y observaciones:

- **frecuencia de fotones / mu=0.1; n=0:** predicción dentro del intervalo Wilson individual del 95 %. Predicción Poisson exacta para fuente coherente débil aleatorizada en fase.
- **frecuencia de fotones / mu=0.1; n=1:** predicción dentro del intervalo Wilson individual del 95 %. Predicción Poisson exacta para fuente coherente débil aleatorizada en fase.
- **frecuencia de fotones / mu=0.1; n>=2:** predicción dentro del intervalo Wilson individual del 95 %. Predicción Poisson exacta para fuente coherente débil aleatorizada en fase.
- **frecuencia de fotones / mu=0.5; n=0:** predicción dentro del intervalo Wilson individual del 95 %. Predicción Poisson exacta para fuente coherente débil aleatorizada en fase.
- **frecuencia de fotones / mu=0.5; n=1:** predicción dentro del intervalo Wilson individual del 95 %. Predicción Poisson exacta para fuente coherente débil aleatorizada en fase.
- **frecuencia de fotones / mu=0.5; n>=2:** predicción dentro del intervalo Wilson individual del 95 %. Predicción Poisson exacta para fuente coherente débil aleatorizada en fase.
- **frecuencia de fotones / mu=1.0; n=0:** predicción dentro del intervalo Wilson individual del 95 %. Predicción Poisson exacta para fuente coherente débil aleatorizada en fase.
- **frecuencia de fotones / mu=1.0; n=1:** predicción dentro del intervalo Wilson individual del 95 %. Predicción Poisson exacta para fuente coherente débil aleatorizada en fase.
- **frecuencia de fotones / mu=1.0; n>=2:** predicción dentro del intervalo Wilson individual del 95 %. Predicción Poisson exacta para fuente coherente débil aleatorizada en fase.

Figura principal: [exp02_fuente_coherente_debil.svg](exp02_fuente_coherente_debil.svg). Tabla: [exp02_fuente_coherente_debil_summary.csv](exp02_fuente_coherente_debil_summary.csv).

## Fibra y detector

Clasificación global: **superada**.

| Comprobación | Caso | Predicción | Media | Incertidumbre 95 % | Diferencia | Clasificación |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| transmitancia | L=0 dB | 1 | 1 | 4.8017774e-06 | 0 | superada |
| transmitancia | L=3 dB | 0.50118723 | 0.5001825 | 0.00154948 | -0.0010047336 | superada |
| transmitancia | L=10 dB | 0.1 | 0.0993775 | 0.00092711836 | -0.0006225 | superada |
| transmitancia | L=20 dB | 0.01 | 0.0102975 | 0.00031288397 | 0.0002975 | superada |
| detección K fotones | ηd=0.3; K=1 | 0.3 | 0.299215 | 0.0014190591 | -0.000785 | superada |
| detección K fotones | ηd=0.3; K=2 | 0.51 | 0.5090425 | 0.0015492267 | -0.0009575 | superada |
| detección K fotones | ηd=0.3; K=5 | 0.83193 | 0.831265 | 0.0011606198 | -0.000665 | superada |
| conteo oscuro por ventana | r=1e+06 Hz; Δt=1e-09 s | 0.00099950017 | 0.001019 | 6.2562903e-05 | 1.9499833e-05 | superada |
| conteo oscuro por ventana | r=1e+06 Hz; Δt=1e-08 s | 0.0099501663 | 0.010133 | 0.00019630197 | 0.00018283375 | superada |
| conteo oscuro por ventana | r=1e+07 Hz; Δt=1e-09 s | 0.0099501663 | 0.010133 | 0.00019630197 | 0.00018283375 | superada |

Criterios y observaciones:

- **transmitancia / L=0 dB:** predicción dentro del intervalo Wilson individual del 95 %. η=10^(-L_dB/10).
- **transmitancia / L=3 dB:** predicción dentro del intervalo Wilson individual del 95 %. η=10^(-L_dB/10).
- **transmitancia / L=10 dB:** predicción dentro del intervalo Wilson individual del 95 %. η=10^(-L_dB/10).
- **transmitancia / L=20 dB:** predicción dentro del intervalo Wilson individual del 95 %. η=10^(-L_dB/10).
- **detección K fotones / ηd=0.3; K=1:** predicción dentro del intervalo Wilson individual del 95 %. P(click|K)=1-(1-η_detector)^K.
- **detección K fotones / ηd=0.3; K=2:** predicción dentro del intervalo Wilson individual del 95 %. P(click|K)=1-(1-η_detector)^K.
- **detección K fotones / ηd=0.3; K=5:** predicción dentro del intervalo Wilson individual del 95 %. P(click|K)=1-(1-η_detector)^K.
- **conteo oscuro por ventana / r=1e+06 Hz; Δt=1e-09 s:** predicción dentro del intervalo Wilson individual del 95 %. P_dark=1-exp(-r_dark·Δt).
- **conteo oscuro por ventana / r=1e+06 Hz; Δt=1e-08 s:** predicción dentro del intervalo Wilson individual del 95 %. P_dark=1-exp(-r_dark·Δt).
- **conteo oscuro por ventana / r=1e+07 Hz; Δt=1e-09 s:** predicción dentro del intervalo Wilson individual del 95 %. P_dark=1-exp(-r_dark·Δt).

Figura principal: [exp03_fibra_detector.svg](exp03_fibra_detector.svg). Tabla: [exp03_fibra_detector_summary.csv](exp03_fibra_detector_summary.csv).

## Ruido cuántico

Clasificación global: **superada**.

| Comprobación | Caso | Predicción | Media | Incertidumbre 95 % | Diferencia | Clasificación |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| despolarización | channel.depolarizing_probability=0.2 | 0.1 | 0.10025864 | 0.0029078792 | 0.00025863752 | superada |
| amortiguamiento de fase | channel.phase_damping_probability=0.36 | 0.05 | 0.049507125 | 0.0021004706 | -0.00049287527 | superada |
| error de lectura | detector.readout_error_probability=0.15 | 0.15 | 0.15186414 | 0.0034745619 | 0.0018641421 | superada |
| rotación Ry | channel.polarization_rotation_y_rad=0.6 | 0.087332193 | 0.08957154 | 0.0027648434 | 0.0022393476 | superada |
| rotación Rz | channel.polarization_rotation_z_rad=0.8 | 0.075823323 | 0.076932461 | 0.0025801408 | 0.0011091388 | superada |

Criterios y observaciones:

- **despolarización / channel.depolarizing_probability=0.2:** predicción dentro del intervalo Wilson individual del 95 %. QBER=p/2
- **amortiguamiento de fase / channel.phase_damping_probability=0.36:** predicción dentro del intervalo Wilson individual del 95 %. QBER=[1-sqrt(1-p)]/4 al promediar Z/X
- **error de lectura / detector.readout_error_probability=0.15:** predicción dentro del intervalo Wilson individual del 95 %. QBER=p_readout
- **rotación Ry / channel.polarization_rotation_y_rad=0.6:** predicción dentro del intervalo Wilson individual del 95 %. QBER=sin²(θ/2)
- **rotación Rz / channel.polarization_rotation_z_rad=0.8:** predicción dentro del intervalo Wilson individual del 95 %. QBER=sin²(θ/2)/2 al promediar Z/X

Limitaciones:

- Las fórmulas son para bases Z/X equiprobables y para el orden de operaciones de la implementación congelada.
- La amortiguación de fase de Aer atenúa la coherencia por sqrt(1-p), no por (1-p).

Figura principal: [exp04_ruido_cuantico.svg](exp04_ruido_cuantico.svg). Tabla: [exp04_ruido_cuantico_summary.csv](exp04_ruido_cuantico_summary.csv).

## Sincronización

Clasificación global: **superada**.

| Comprobación | Caso | Predicción | Media | Incertidumbre 95 % | Diferencia | Clasificación |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| aceptación temporal | jitter | 0.59534324 | 0.595745 | 0.0021507354 | 0.00040176193 | superada |
| contabilidad de descartes | jitter | 1 | 1 | — | 0 | superada |
| aceptación temporal | ventana estrecha | 0.32307776 | 0.323625 | 0.002050427 | 0.00054723902 | superada |
| contabilidad de descartes | ventana estrecha | 1 | 1 | — | 0 | superada |
| aceptación temporal | ventana ancha | 0.9044193 | 0.90539 | 0.0012826947 | 0.00097070455 | superada |
| contabilidad de descartes | ventana ancha | 1 | 1 | — | 0 | superada |
| aceptación temporal | offset | 0.69145906 | 0.69135 | 0.0020244719 | -0.0001090636 | superada |
| contabilidad de descartes | offset | 1 | 1 | — | 0 | superada |
| aceptación temporal | deriva | 0.49964824 | 0.49891 | 0.0021912801 | -0.00073824104 | superada |
| contabilidad de descartes | deriva | 1 | 1 | — | 0 | superada |

Criterios y observaciones:

- **aceptación temporal / jitter:** predicción dentro del intervalo Wilson individual del 95 %. Integral normal dentro de cada puerta; para deriva se promedia la predicción dependiente del slot.
- **contabilidad de descartes / jitter:** in_gate + early + late conserva todos los pulsos transmitidos.
- **aceptación temporal / ventana estrecha:** predicción dentro del intervalo Wilson individual del 95 %. Integral normal dentro de cada puerta; para deriva se promedia la predicción dependiente del slot.
- **contabilidad de descartes / ventana estrecha:** in_gate + early + late conserva todos los pulsos transmitidos.
- **aceptación temporal / ventana ancha:** predicción dentro del intervalo Wilson individual del 95 %. Integral normal dentro de cada puerta; para deriva se promedia la predicción dependiente del slot.
- **contabilidad de descartes / ventana ancha:** in_gate + early + late conserva todos los pulsos transmitidos.
- **aceptación temporal / offset:** predicción dentro del intervalo Wilson individual del 95 %. Integral normal dentro de cada puerta; para deriva se promedia la predicción dependiente del slot.
- **contabilidad de descartes / offset:** in_gate + early + late conserva todos los pulsos transmitidos.
- **aceptación temporal / deriva:** predicción dentro del intervalo Wilson individual del 95 %. Integral normal dentro de cada puerta; para deriva se promedia la predicción dependiente del slot.
- **contabilidad de descartes / deriva:** in_gate + early + late conserva todos los pulsos transmitidos.

Limitaciones:

- La política ensayada es discard; assigned_nearest queda fuera de estas predicciones.

Figura principal: [exp05_sincronizacion.svg](exp05_sincronizacion.svg). Tabla: [exp05_sincronizacion_summary.csv](exp05_sincronizacion_summary.csv).

## Eve interceptar-reenviar

Clasificación global: **superada**.

| Comprobación | Caso | Predicción | Media | Incertidumbre 95 % | Diferencia | Clasificación |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| QBER interceptar-reenviar | p=0.0 | 0 | 0 | 4.6860955e-05 | 0 | superada |
| QBER interceptar-reenviar | p=0.25 | 0.0625 | 0.064480078 | 0.0023729749 | 0.0019800777 | superada |
| QBER interceptar-reenviar | p=0.5 | 0.125 | 0.12483903 | 0.0031933847 | -0.00016096897 | superada |
| QBER interceptar-reenviar | p=0.75 | 0.1875 | 0.18534472 | 0.0037570312 | -0.0021552773 | superada |
| QBER interceptar-reenviar | p=1.0 | 0.25 | 0.25095888 | 0.0041866982 | 0.00095887751 | superada |

Criterios y observaciones:

- **QBER interceptar-reenviar / p=0.0:** predicción dentro del intervalo Wilson individual del 95 %. Predicción BB84 sin ruido adicional: QBER=p/4.
- **QBER interceptar-reenviar / p=0.25:** predicción dentro del intervalo Wilson individual del 95 %. Predicción BB84 sin ruido adicional: QBER=p/4.
- **QBER interceptar-reenviar / p=0.5:** predicción dentro del intervalo Wilson individual del 95 %. Predicción BB84 sin ruido adicional: QBER=p/4.
- **QBER interceptar-reenviar / p=0.75:** predicción dentro del intervalo Wilson individual del 95 %. Predicción BB84 sin ruido adicional: QBER=p/4.
- **QBER interceptar-reenviar / p=1.0:** predicción dentro del intervalo Wilson individual del 95 %. Predicción BB84 sin ruido adicional: QBER=p/4.

Limitaciones:

- La información de Eve se archiva en eve_diagnostics.csv, separada de métricas observables.

Figura principal: [exp06_eve_interceptar_reenviar.svg](exp06_eve_interceptar_reenviar.svg). Tabla: [exp06_eve_interceptar_reenviar_summary.csv](exp06_eve_interceptar_reenviar_summary.csv).

## Estados señuelo y PNS

Clasificación global: **no concluyente**.

| Comprobación | Caso | Predicción | Media | Incertidumbre 95 % | Diferencia | Clasificación |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| ganancia por intensidad | sin Eve; signal | 0.25970931 | 0.25928467 | 0.0022963429 | -0.0004246332 | superada |
| QBER por intensidad | sin Eve; signal | 0 | 0 | 0.00010596636 | 0 | superada |
| ganancia por intensidad | sin Eve; decoy | 0.095377407 | 0.093891205 | 0.0028564791 | -0.0014862021 | superada |
| QBER por intensidad | sin Eve; decoy | 0 | 0 | 0.00097014304 | 0 | superada |
| ganancia por intensidad | sin Eve; vacuum | 0 | 0 | 9.5850322e-05 | 0 | superada |
| QBER por intensidad | sin Eve; vacuum | 0 | — | — | — | no concluyente |
| diagnóstico Y1 | sin Eve | — | 0.46671402 | 0.028397596 | — | superada con limitaciones |
| diagnóstico Q1 | sin Eve | — | 0.15368285 | 0.0093509586 | — | superada con limitaciones |
| diagnóstico e1 | sin Eve | — | 0 | 0 | — | superada con limitaciones |
| ganancia por intensidad | PNS pre_loss; signal | 0.23235319 | 0.23131421 | 0.0022097537 | -0.0010389864 | superada |
| QBER por intensidad | PNS pre_loss; signal | 0 | 0 | 0.00011876264 | 0 | superada |
| ganancia por intensidad | PNS pre_loss; decoy | 0.091144182 | 0.089330643 | 0.0027902689 | -0.0018135391 | superada |
| QBER por intensidad | PNS pre_loss; decoy | 0 | 0 | 0.0010695429 | 0 | superada |
| ganancia por intensidad | PNS pre_loss; vacuum | 0 | 0 | 9.6123744e-05 | 0 | superada |
| QBER por intensidad | PNS pre_loss; vacuum | 0 | — | — | — | no concluyente |
| diagnóstico Y1 | PNS pre_loss | — | 0.46721598 | 0.026529429 | — | superada con limitaciones |
| diagnóstico Q1 | PNS pre_loss | — | 0.15384814 | 0.0087357958 | — | superada con limitaciones |
| diagnóstico e1 | PNS pre_loss | — | 0 | 0 | — | superada con limitaciones |
| ganancia por intensidad | PNS post_loss; signal | 0.25970931 | 0.25928467 | 0.0022963429 | -0.0004246332 | superada |
| QBER por intensidad | PNS post_loss; signal | 0 | 0 | 0.00010596636 | 0 | superada |
| ganancia por intensidad | PNS post_loss; decoy | 0.095377407 | 0.093891205 | 0.0028564791 | -0.0014862021 | superada |
| QBER por intensidad | PNS post_loss; decoy | 0 | 0 | 0.00097014304 | 0 | superada |
| ganancia por intensidad | PNS post_loss; vacuum | 0 | 0 | 9.5850322e-05 | 0 | superada |
| QBER por intensidad | PNS post_loss; vacuum | 0 | — | — | — | no concluyente |
| diagnóstico Y1 | PNS post_loss | — | 0.46671402 | 0.028397596 | — | superada con limitaciones |
| diagnóstico Q1 | PNS post_loss | — | 0.15368285 | 0.0093509586 | — | superada con limitaciones |
| diagnóstico e1 | PNS post_loss | — | 0 | 0 | — | superada con limitaciones |
| ganancia por intensidad | PNS pre_loss + bloqueo mono 0.5; signal | 0.14983598 | 0.14962585 | 0.0018699526 | -0.00021013202 | superada |
| QBER por intensidad | PNS pre_loss + bloqueo mono 0.5; signal | 0 | 0 | 0.00018237356 | 0 | superada |
| ganancia por intensidad | PNS pre_loss + bloqueo mono 0.5; decoy | 0.050110442 | 0.0497856 | 0.0021288345 | -0.0003248416 | superada |
| QBER por intensidad | PNS pre_loss + bloqueo mono 0.5; decoy | 0 | 0 | 0.0019020108 | 0 | superada |
| ganancia por intensidad | PNS pre_loss + bloqueo mono 0.5; vacuum | 0 | 0 | 9.5511912e-05 | 0 | superada |
| QBER por intensidad | PNS pre_loss + bloqueo mono 0.5; vacuum | 0 | — | — | — | no concluyente |
| diagnóstico Y1 | PNS pre_loss + bloqueo mono 0.5 | — | 0.22866159 | 0.024373184 | — | superada con limitaciones |
| diagnóstico Q1 | PNS pre_loss + bloqueo mono 0.5 | — | 0.075295284 | 0.0080257722 | — | superada con limitaciones |
| diagnóstico e1 | PNS pre_loss + bloqueo mono 0.5 | — | 0 | 0 | — | superada con limitaciones |

Criterios y observaciones:

- **ganancia por intensidad / sin Eve; signal:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / sin Eve; signal:** predicción dentro del intervalo Wilson individual del 95 %. PNS ideal no cambia la base ni el bit reenviado.
- **ganancia por intensidad / sin Eve; decoy:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / sin Eve; decoy:** predicción dentro del intervalo Wilson individual del 95 %. PNS ideal no cambia la base ni el bit reenviado.
- **ganancia por intensidad / sin Eve; vacuum:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / sin Eve; vacuum:** sin bits cribados: QBER no definida. Esperado para vacío sin conteos oscuros.
- **diagnóstico Y1 / sin Eve:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **diagnóstico Q1 / sin Eve:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **diagnóstico e1 / sin Eve:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **ganancia por intensidad / PNS pre_loss; signal:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / PNS pre_loss; signal:** predicción dentro del intervalo Wilson individual del 95 %. PNS ideal no cambia la base ni el bit reenviado.
- **ganancia por intensidad / PNS pre_loss; decoy:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / PNS pre_loss; decoy:** predicción dentro del intervalo Wilson individual del 95 %. PNS ideal no cambia la base ni el bit reenviado.
- **ganancia por intensidad / PNS pre_loss; vacuum:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / PNS pre_loss; vacuum:** sin bits cribados: QBER no definida. Esperado para vacío sin conteos oscuros.
- **diagnóstico Y1 / PNS pre_loss:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **diagnóstico Q1 / PNS pre_loss:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **diagnóstico e1 / PNS pre_loss:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **ganancia por intensidad / PNS post_loss; signal:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / PNS post_loss; signal:** predicción dentro del intervalo Wilson individual del 95 %. PNS ideal no cambia la base ni el bit reenviado.
- **ganancia por intensidad / PNS post_loss; decoy:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / PNS post_loss; decoy:** predicción dentro del intervalo Wilson individual del 95 %. PNS ideal no cambia la base ni el bit reenviado.
- **ganancia por intensidad / PNS post_loss; vacuum:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / PNS post_loss; vacuum:** sin bits cribados: QBER no definida. Esperado para vacío sin conteos oscuros.
- **diagnóstico Y1 / PNS post_loss:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **diagnóstico Q1 / PNS post_loss:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **diagnóstico e1 / PNS post_loss:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **ganancia por intensidad / PNS pre_loss + bloqueo mono 0.5; signal:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / PNS pre_loss + bloqueo mono 0.5; signal:** predicción dentro del intervalo Wilson individual del 95 %. PNS ideal no cambia la base ni el bit reenviado.
- **ganancia por intensidad / PNS pre_loss + bloqueo mono 0.5; decoy:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / PNS pre_loss + bloqueo mono 0.5; decoy:** predicción dentro del intervalo Wilson individual del 95 %. PNS ideal no cambia la base ni el bit reenviado.
- **ganancia por intensidad / PNS pre_loss + bloqueo mono 0.5; vacuum:** predicción dentro del intervalo Wilson individual del 95 %. Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.
- **QBER por intensidad / PNS pre_loss + bloqueo mono 0.5; vacuum:** sin bits cribados: QBER no definida. Esperado para vacío sin conteos oscuros.
- **diagnóstico Y1 / PNS pre_loss + bloqueo mono 0.5:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **diagnóstico Q1 / PNS pre_loss + bloqueo mono 0.5:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.
- **diagnóstico e1 / PNS pre_loss + bloqueo mono 0.5:** estimador asintótico válido y dentro de [0,1]. Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.

Limitaciones:

- Y1, Q1 y e1 son diagnósticos asintóticos vacuum+weak, no intervalos finite-key ni prueba de seguridad.
- La QBER de vacío es no concluyente cuando no hay conteos oscuros ni bits cribados.

Figura principal: [exp07_senuelo_pns.svg](exp07_senuelo_pns.svg). Tabla: [exp07_senuelo_pns_summary.csv](exp07_senuelo_pns_summary.csv).

## E91

Clasificación global: **superada**.

| Comprobación | Caso | Predicción | Media | Incertidumbre 95 % | Diferencia | Clasificación |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| QBER de clave | ideal | 0 | 0 | 0.00014188904 | 0 | superada |
| CHSH | ideal | 2.8284271 | 2.8305647 | 0.021754259 | 0.0021375902 | superada |
| muestra por término CHSH | ideal | — | 13587 | — | — | superada |
| QBER de clave | ruido de fuente | 0.1 | 0.10418976 | 0.0051477015 | 0.0041897584 | superada |
| CHSH | ruido de fuente | 2.2627417 | 2.2590436 | 0.024619013 | -0.0036980508 | superada |
| muestra por término CHSH | ruido de fuente | — | 13587 | — | — | superada |
| QBER de clave | ruido de canal | 0.1 | 0.10138181 | 0.005085861 | 0.0013818074 | superada |
| CHSH | ruido de canal | 2.2627417 | 2.2670615 | 0.02338589 | 0.0043198428 | superada |
| muestra por término CHSH | ruido de canal | — | 13587 | — | — | superada |
| ausencia de conclusión | eficiencia detector=0 | 0 | 0 | — | 0 | superada |

Criterios y observaciones:

- **QBER de clave / ideal:** predicción dentro del intervalo Wilson individual del 95 %.
- **CHSH / ideal:** predicción dentro del intervalo de Student individual del 95 %. Media entre semillas con intervalo de Student; S ideal=2√2.
- **muestra por término CHSH / ideal:** los cuatro términos tienen coincidencias; mínimos registrados por separado. {"A0/B0": 13685, "A0/B1": 13740, "A1/B0": 13683, "A1/B1": 13587}
- **QBER de clave / ruido de fuente:** predicción dentro del intervalo Wilson individual del 95 %.
- **CHSH / ruido de fuente:** predicción dentro del intervalo de Student individual del 95 %. Media entre semillas con intervalo de Student; S ideal=2√2.
- **muestra por término CHSH / ruido de fuente:** los cuatro términos tienen coincidencias; mínimos registrados por separado. {"A0/B0": 13685, "A0/B1": 13740, "A1/B0": 13683, "A1/B1": 13587}
- **QBER de clave / ruido de canal:** predicción dentro del intervalo Wilson individual del 95 %.
- **CHSH / ruido de canal:** predicción dentro del intervalo de Student individual del 95 %. Media entre semillas con intervalo de Student; S ideal=2√2.
- **muestra por término CHSH / ruido de canal:** los cuatro términos tienen coincidencias; mínimos registrados por separado. {"A0/B0": 13685, "A0/B1": 13740, "A1/B0": 13683, "A1/B1": 13587}
- **ausencia de conclusión / eficiencia detector=0:** observed_chsh_s es null en todas las semillas sin coincidencias.

Limitaciones:

- CHSH es un diagnóstico observado bajo fair sampling, sin test de significación ni cierre de loopholes.
- Las predicciones de ruido usan el canal Pauli/despolarizante exacto de la implementación congelada.

Figura principal: [exp08_e91.svg](exp08_e91.svg). Tabla: [exp08_e91_summary.csv](exp08_e91_summary.csv).

## Interpretación final

Las clasificaciones anteriores describen únicamente las comprobaciones ejecutadas sobre el snapshot congelado. Una comprobación ‘superada’ indica compatibilidad estadística con la predicción especificada; no demuestra completitud del simulador ni seguridad criptográfica. Toda discrepancia se conserva como resultado negativo y no se corrige en esta rama.
