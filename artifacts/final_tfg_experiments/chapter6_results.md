# Resultados para el Capítulo 6

## 1. Entorno de ejecución y reproducibilidad

La ejecución se realizó sobre `027baa349af8b93b80b74bbbd89186542df565f9` en `tfg/model-improvements-v2`. El árbol estaba limpio antes de pytest, Ruff y la primera simulación. Python fue 3.14.5; qiskit-qkd, `0.1.dev33+g027baa3`; Qiskit, 2.5.1; y Qiskit Aer, 0.17.2. El gate previo terminó con 588 pruebas superadas, 3 omitidas y Ruff sin incidencias. Evidencia: `tables/01_entorno_reproducibilidad.csv` y `execution_log.txt`.

En `raw_runs.csv`, una QBER sin bits cribados se representa como campo vacío con `qber_defined=False`; el valor numérico heredado permanece sólo en los manifiestos fuente para auditoría. Evidencia: `raw_runs.csv`.

Las entradas históricas exigidas no pertenecen al commit: se recuperaron de forma intacta desde `stash@{0}` hacia un área ignorada y se copiaron con hashes a `configurations/`. No se restauró ninguna modificación bajo `src/`. Evidencia: `configurations/configuration_manifest.json`.

## 2. Resumen general de resultados

| Experimento | Clasificación para el capítulo | Evidencia |
| --- | --- | --- |
| BB84 ideal | superada | manifests/internal_verification/exp01_bb84_ideal_summary.csv |
| Fuente coherente débil | superada | manifests/internal_verification/exp02_fuente_coherente_debil_summary.csv |
| Fibra y detector | superada con limitaciones | manifests/internal_verification/exp03_fibra_detector_summary.csv |
| Ruido cuántico | discrepancia detectada | manifests/supplementary_audits/noise_full_summary.csv |
| Sincronización y detector | superada con limitaciones | manifests/internal_verification/exp05_sincronizacion_summary.csv |
| Interceptar y reenviar | superada con limitaciones | manifests/internal_verification/exp06_eve_interceptar_reenviar_summary.csv |
| Señuelos y PNS | no concluyente | manifests/internal_verification/exp07_senuelo_pns_summary.csv |
| E91 y CHSH | superada con limitaciones | manifests/internal_verification/exp08_e91_summary.csv |
| Zhao | superada con limitaciones | tables/03_comparacion_zhao.csv |
| Guan | discrepancia detectada | tables/04_comparacion_guan.csv |

## 3. BB84 ideal

**Objetivo e hipótesis.** Comprobar QBER ideal nula, coincidencia de bases 1/2 y contracción de la incertidumbre al aumentar N.

**Configuración.** Veinte semillas comunes; N=256, 1.024 y 4.096 pulsos por semilla; fuente, canal y detector ideales. En N=4.096 la fracción de bases fue 0.500293 con IC 95 % 0.496869–0.503717; la QBER fue 0 con IC 0–9.37219e-05. Los conteos fueron 40984/81920 para coincidencias y 0/40984 para errores. Evidencia: `manifests/internal_verification/exp01_bb84_ideal_raw.csv` y `_summary.csv`.

**Interpretación y clasificación.** La banda Wilson se contrajo monótonamente y la predicción 1/2 quedó cubierta: **superada**. La variabilidad entre semillas está conservada en el CSV crudo; no se usaron percentiles ni suavizado.

Figura: `figures/svg/01_bb84_ideal_convergence.svg`. Título recomendado: “Convergencia de BB84 ideal”. Pie recomendado: “Fracción cribada y QBER con IC Wilson del 95 % frente a N; líneas discontinuas: predicciones ideales”. Tabla recomendada: `tables/02_resumen_verificaciones_internas.csv`.

## 4. Fuente coherente débil

**Objetivo e hipótesis.** Contrastar P(n=0), P(n=1) y P(n≥2) con una Poisson para μ=0,1; 0,5 y 1,0.

**Configuración.** Veinte semillas, 20.000 emisiones por semilla y μ; 400.000 conteos agrupados por punto. Se conservaron numeradores, denominadores, diferencias absolutas e IC Wilson del 95 %. Evidencia: `manifests/internal_verification/exp02_fuente_coherente_debil_raw.csv` y `_summary.csv`.

| Comprobación | Caso | Predicción | Resultado | IC 95 % | Clasificación |
| --- | --- | --- | --- | --- | --- |
| frecuencia de fotones | mu=0.1; n=0 | 0.904837 | 0.904637 | 0.903723–0.905544 | superada |
| frecuencia de fotones | mu=0.1; n=1 | 0.0904837 | 0.090525 | 0.0896397–0.0914181 | superada |
| frecuencia de fotones | mu=0.1; n>=2 | 0.00467884 | 0.0048375 | 0.00462719–0.00505733 | superada |
| frecuencia de fotones | mu=0.5; n=0 | 0.606531 | 0.606755 | 0.60524–0.608268 | superada |
| frecuencia de fotones | mu=0.5; n=1 | 0.303265 | 0.303092 | 0.30167–0.304519 | superada |
| frecuencia de fotones | mu=0.5; n>=2 | 0.090204 | 0.0901525 | 0.0892689–0.091044 | superada |
| frecuencia de fotones | mu=1.0; n=0 | 0.367879 | 0.368578 | 0.367084–0.370074 | superada |
| frecuencia de fotones | mu=1.0; n=1 | 0.367879 | 0.368268 | 0.366774–0.369764 | superada |
| frecuencia de fotones | mu=1.0; n>=2 | 0.264241 | 0.263155 | 0.261793–0.264522 | superada |

**Interpretación, limitaciones y clasificación.** Las nueve probabilidades cubren la predicción de Poisson bajo el criterio simultáneo: **superada**. La conclusión se limita a la distribución de número de fotones del modelo, no a una caracterización experimental de una fuente real.

Figura: `figures/svg/02_poisson_source.svg`. Título recomendado: “Distribución de la fuente coherente débil”. Pie recomendado: “Probabilidades Poisson teóricas y frecuencias simuladas con IC Wilson del 95 %”. Tabla recomendada: `aggregated_results.csv` filtrada por `exp02_fuente_coherente_debil`.

## 5. Atenuación, sincronización y detector

**Objetivo e hipótesis.** Verificar η=10^(-L/10), P(click|K)=1-(1-ηd)^K, P_dark=1-exp(-rΔt) y la integral normal de aceptación temporal.

**Configuración.** Fibra: L=0, 3, 10 y 20 dB, 20.000 ensayos por semilla; detector ηd=0,3 y K=1,2,5; oscuros con (10⁶ Hz, 1 ns), (10⁶ Hz, 10 ns) y (10⁷ Hz, 1 ns), 50.000 ventanas por semilla. Sincronización: 10.000 pulsos por semilla y cinco casos de jitter, anchura, offset y deriva. Evidencia: `manifests/internal_verification/exp03_fibra_detector_*.csv`, `exp05_sincronizacion_*.csv` y `configurations/internal_verification.py`.

| Comprobación | Caso | Predicción | Resultado | IC 95 % | Clasificación |
| --- | --- | --- | --- | --- | --- |
| aceptación temporal | jitter | 0.595343 | 0.595745 | 0.593592–0.597894 | superada |
| contabilidad de descartes | jitter | 1 | 1 | —–— | superada |
| aceptación temporal | ventana estrecha | 0.323078 | 0.323625 | 0.321578–0.325679 | superada |
| contabilidad de descartes | ventana estrecha | 1 | 1 | —–— | superada |
| aceptación temporal | ventana ancha | 0.904419 | 0.90539 | 0.9041–0.906665 | superada |
| contabilidad de descartes | ventana ancha | 1 | 1 | —–— | superada |
| aceptación temporal | offset | 0.691459 | 0.69135 | 0.689322–0.693371 | superada |
| contabilidad de descartes | offset | 1 | 1 | —–— | superada |
| aceptación temporal | deriva | 0.499648 | 0.49891 | 0.496719–0.501101 | superada |
| contabilidad de descartes | deriva | 1 | 1 | —–— | superada |

**Interpretación y clasificación.** Las comprobaciones ejecutadas fueron compatibles con sus predicciones. Clasificación para el capítulo: **superada con limitaciones**. No existe configuración validada en las entradas para postpulso, tiempo muerto o luz de fondo, ni un barrido integral que conserve simultáneamente ganancia, QBER, tasa cribada y tasa asintótica; esos números no se inventaron.

Figuras: `03_fiber_gain_qber` en el cuerpo y `05_timing_detector` en el apéndice. Títulos recomendados: “Ganancia y QBER frente a pérdida” y “Aceptación y descarte temporal”. Tablas: `tables/02_resumen_verificaciones_internas.csv` y `tables/05_limitaciones_amenazas.csv`.

## 6. Ruido cuántico

**Objetivo e hipótesis.** Comparar QBER con las cinco predicciones existentes: p/2, [1-sqrt(1-p)]/4, p_readout, sin²(θ/2) y sin²(θ/2)/2.

**Configuración.** Veinte semillas y 4.096 pulsos por caso; p_dep=0,2; p_phase=0,36; p_readout=0,15; θy=0,6 rad; θz=0,8 rad. El suplemento continuó el mismo barrido después de la primera discrepancia sin cambiar la corrección Bonferroni ni las fórmulas. Evidencia: `manifests/supplementary_audits/configuration.json` y `noise_full_raw.csv`.

| Comprobación | Caso | Predicción | Resultado | IC 95 % | Clasificación |
| --- | --- | --- | --- | --- | --- |
| despolarización | channel.depolarizing_probability=0.2 | 0.1 | 0.0990142 | 0.0961601–0.101944 | superada |
| amortiguamiento de fase | channel.phase_damping_probability=0.36 | 0.05 | 0.0458716 | 0.0438883–0.0479399 | discrepancia detectada |
| error de lectura | detector.readout_error_probability=0.15 | 0.15 | 0.155378 | 0.151903–0.158917 | discrepancia detectada |
| rotación Ry | channel.polarization_rotation_y_rad=0.6 | 0.0873322 | 0.0895715 | 0.0868452–0.0923748 | superada |
| rotación Rz | channel.polarization_rotation_z_rad=0.8 | 0.0758233 | 0.0769325 | 0.074392–0.0795523 | superada |

**Interpretación y clasificación.** Despolarización, Ry y Rz fueron compatibles; amortiguamiento de fase y error de lectura quedaron fuera del criterio simultáneo predefinido. La discrepancia de fase permanece visible. Clasificación: **discrepancia detectada**.

Figura: `figures/svg/04_quantum_noise.svg`. Título recomendado: “QBER bajo ruido cuántico”. Pie recomendado: “Simulación con IC Wilson del 95 % y predicciones analíticas; los marcadores rojos señalan discrepancias”. Tabla recomendada: `manifests/supplementary_audits/noise_full_summary.csv`.

## 7. Interceptar y reenviar

**Objetivo e hipótesis.** Comprobar QBER=p/4 para p=0; 0,25; 0,5; 0,75 y 1, manteniendo separados observables y diagnósticos de Eve.

**Configuración y resultado.** Veinte semillas y 4.096 pulsos por p. En p=1 la QBER agrupada fue 0.250959, IC 0.246795–0.255169, frente a 0,25. La información diagnóstica media de Eve fue 0.501432, IC Student 0.496653–0.506211. Evidencia observable: `exp06_eve_interceptar_reenviar_raw.csv`; evidencia interna separada: `_diagnostics.csv`.

**Interpretación y clasificación.** Los cinco puntos cubrieron p/4: **superada con limitaciones**. El runner histórico no persistió la tasa estimada ni la decisión de aborto por repetición, de modo que esas dos magnitudes quedan sin resultado en esta batería.

Figura: `figures/svg/06_intercept_resend.svg`. Título recomendado: “Ataque de interceptar y reenviar”. Pie recomendado: “QBER observable y recta p/4; diagnósticos internos de Eve en panel independiente”. Tabla recomendada: `aggregated_results.csv` filtrada por `exp06`.

## 8. Estados señuelo y PNS

**Objetivo e hipótesis.** Comparar sin Eve, PNS pre_loss, PNS post_loss y bloqueo monofotónico 0,5 con μ=(0,6; 0,2; 0), probabilidades (0,7; 0,2; 0,1), 15 km y 0,2 dB/km.

**Configuración.** Veinte semillas y 10.000 pulsos por escenario. Los CSV conservan pulsos, detecciones, cribados, errores, vacíos, monofotones, multifotones, Y1, Q1, e1 y diagnósticos de Eve. Evidencia: `manifests/internal_verification/exp07_senuelo_pns_raw.csv`, `_diagnostics.csv` y `_summary.csv`.

| Escenario | Tasa media (bit/s) | IC Student 95 % |
| --- | --- | --- |
| sin Eve | 53709.6 | 50385.9–57033.3 |
| PNS pre_loss | 53754.1 | 50740.2–56768 |
| PNS post_loss | 53709.6 | 50385.9–57033.3 |
| PNS pre_loss + bloqueo mono 0.5 | 26513.5 | 23576.7–29450.4 |

**Auditoría de tasa.** La reconstrucción manual de los términos privacidad y fuga reprodujo exactamente la tasa en 80/80 ejecuciones, con diferencia máxima 0 bit/s. Sin embargo, `security.rate_breakdown` no existe en este commit (0/80), por lo que el criterio literal de presencia y reconstrucción de ese campo no se cumple. Evidencia: `manifests/supplementary_audits/decoy_rate_audit.csv`.

**Interpretación y clasificación.** La ganancia y los diagnósticos se conservaron, pero la QBER de vacío es indefinida sin bits y el campo contractual solicitado falta: **no concluyente**. Las tasas son diagnósticos asintóticos, no cotas finite-key.

Figura: `figures/svg/07_decoy_pns.svg`. Título recomendado: “Ganancia y tasa decoy bajo PNS”. Pie recomendado: “Ganancias por intensidad con IC Wilson y tasas asintóticas con IC Student del 95 %”. Tabla recomendada: `manifests/supplementary_audits/decoy_rate_audit.csv`.

## 9. E91 y CHSH

**Objetivo e hipótesis.** Contrastar QBER y S para estado ideal, error de preparación 0,15 y despolarización 0,2; comprobar ausencia de conclusión sin coincidencias.

**Configuración.** Veinte semillas y 4.096 pulsos por caso principal; detector de eficiencia cero con 256 pulsos para el caso sin coincidencias. Se guardaron errores, bits de clave, S, tamaño CHSH total y tamaño por término. Evidencia: `manifests/internal_verification/exp08_e91_raw.csv`, `_diagnostics.csv` y `_summary.csv`.

| Comprobación | Caso | Predicción | Resultado | IC 95 % | Clasificación |
| --- | --- | --- | --- | --- | --- |
| QBER de clave | ideal | 0 | 0 | 2.71051e-20–0.000283778 | superada |
| CHSH | ideal | 2.82843 | 2.83056 | 2.80881–2.85232 | superada |
| muestra por término CHSH | ideal | — | 13587 | —–— | superada |
| QBER de clave | ruido de fuente | 0.1 | 0.10419 | 0.0991544–0.10945 | superada |
| CHSH | ruido de fuente | 2.26274 | 2.25904 | 2.23442–2.28366 | superada |
| muestra por término CHSH | ruido de fuente | — | 13587 | —–— | superada |
| QBER de clave | ruido de canal | 0.1 | 0.100717 | 0.095759–0.105901 | superada |
| CHSH | ruido de canal | 2.26274 | 2.2885 | 2.26363–2.31338 | superada con limitaciones |
| muestra por término CHSH | ruido de canal | — | 13587 | —–— | superada |
| ausencia de conclusión | eficiencia detector=0 | 0 | 0 | —–— | superada |

**Interpretación y clasificación.** Los casos ejecutados son compatibles con las predicciones, pero S se interpreta bajo fair sampling y sin significación ni cierre de loopholes: **superada con limitaciones**. Las entradas no contienen configuraciones validadas para rotación del brazo de Bob, pérdida gradual, detector no ideal distinto de eficiencia cero ni modelo multipar; tampoco persisten correlaciones firmadas por ajuste, sólo tamaños por término.

Figura: `figures/svg/08_e91_chsh.svg`. Título recomendado: “QBER y CHSH en E91”. Pie recomendado: “QBER y S observados con IC del 95 %; S>2 no constituye una prueba Bell sin lagunas”. Tabla recomendada: `aggregated_results.csv` filtrada por `exp08_e91`.

## 10. Validación externa de Zhao

**Objetivo y configuración.** Reproducción sin ajuste con 20 semillas, 250.000 pulsos por semilla y 5.000.000 totales. Los ocho archivos numéricos/configuración comparados con el artefacto previo tuvieron hashes idénticos. 5/5 magnitudes directas publicadas quedaron dentro de los IC 95 %. Evidencia: `manifests/zhao_validation/provenance.json`, `article_vs_simulator.csv` y `execution_log.txt`.

| Magnitud | Tipo | Publicada | Simulada | IC 95 % |
| --- | --- | --- | --- | --- |
| gain_signal | directa | 0.00181 | 0.00180742 | 0.0017613–0.00185474 |
| gain_decoy | directa | 0.000547 | 0.000553566 | 0.000509663–0.000601249 |
| gain_vacuum | directa | 6.02e-05 | 5.18828e-05 | 3.83865e-05–7.0124e-05 |
| qber_signal | directa | 0.0305 | 0.0300444 | 0.0244512–0.0368687 |
| qber_decoy | directa | 0.0778 | 0.0649819 | 0.041496–0.100369 |
| qber_vacuum | aproximada | 0.51 | 0.631579 | 0.410395–0.808505 |
| y1_lower | aproximada | 0.00241139 | 0.00324854 | 0.00269703–0.00380006 |
| e1_upper | aproximada | 0.0565427 | 0.0692018 | 0.0257605–0.112643 |
| signal_sifted_rate_bps | aproximada | 2886.95 | 2929 | 2808.84–3049.16 |
| estimated_rate_bps | aproximada | 422.5 | 667.879 | 318.702–1017.06 |
| q_factor | aproximada | 0.319 | 0.317525 | 0.317293–0.317756 |

La sustitución literal de las ecuaciones produce 144.302 bit/s; no se ajustaron N, f, Y0 ni ganancias para forzar el valor publicado. La tasa Monte Carlo es aproximada porque el artículo usa una receta finite-size distinta del diagnóstico asintótico. Clasificación: **superada con limitaciones**. Evidencia: `article_formula_checks.csv` y `sensitivity.csv`.

Figura: `figures/svg/09_zhao_validation.svg`. Título recomendado: “Validación externa frente a Zhao et al.” Pie recomendado: “Ganancias y QBER publicadas frente a simulación con IC del 95 %”. Tabla: `tables/03_comparacion_zhao.csv`.

## 11. Validación externa de Guan

**Objetivo y configuración.** Tres pérdidas (18, 30 y 40 dB), cinco semillas comunes y un millón de pulsos por semilla y punto: 15.000.000 totales, sin parámetros ajustados. Los CSV de ejecución, resumen y sensibilidad son idénticos a los artefactos previos. Sólo 0/6 ganancias publicadas quedaron dentro del IC directo.

| Pérdida (dB) | Intensidad | Magnitud | Tipo | Publicada | Simulada | IC 95 % |
| --- | --- | --- | --- | --- | --- | --- |
| 18.0 | decoy | gain | directa | 0.000542757 | 0.00117247 | 0.00111269–0.00123545 |
| 18.0 | decoy | qber | aproximada | 0.00975486 | 0.0014556 | 0.000256996–0.00819857 |
| 18.0 | signal | gain | directa | 0.00204226 | 0.00443827 | 0.00437198–0.00450557 |
| 18.0 | signal | qber | aproximada | 0.00917508 | 0 | 0–0.000451732 |
| 30.0 | decoy | gain | directa | 3.44939e-05 | 7.11274e-05 | 5.7529e-05–8.79398e-05 |
| 30.0 | decoy | qber | aproximada | 0.0122892 | 0 | 0–0.0770736 |
| 30.0 | signal | gain | directa | 0.000129786 | 0.000270699 | 0.000254667–0.000287741 |
| 30.0 | signal | qber | aproximada | 0.0113921 | 0 | 0–0.00749054 |
| 40.0 | decoy | gain | directa | 4.1716e-06 | 8.37044e-06 | 4.54682e-06–1.54095e-05 |
| 40.0 | decoy | qber | aproximada | 0.0282769 | 0 | 5.55112e-17–0.35433 |
| 40.0 | signal | gain | directa | 1.52014e-05 | 2.28627e-05 | 1.85369e-05–2.8198e-05 |
| 40.0 | signal | qber | aproximada | 0.0167989 | 0 | 0–0.0820098 |
| 18.0 | all | finite_key_skr_bps | no_comparable | 26600 | — | —–— |
| 30.0 | all | finite_key_skr_bps | no_comparable | 1480 | — | —–— |
| 40.0 | all | finite_key_skr_bps | no_comparable | 115 | — | —–— |

**Interpretación y clasificación.** Las ganancias directas conservan una discrepancia sistemática; las QBER son aproximadas porque el simulador no reproduce toda la cadena experimental; las tasas finite-key publicadas de 26.600, 1.480 y 115 bit/s son no comparables con el diagnóstico asintótico. Clasificación: **discrepancia detectada**. Evidencia: `manifests/guan_validation/validation_report.md`, `summary.csv` y `sensitivity.csv`.

Figura: `figures/svg/10_guan_validation.svg`. Título recomendado: “Validación externa frente a Guan et al.” Pie recomendado: “Ganancias directas y QBER aproximadas para 18, 30 y 40 dB; IC del 95 % de la simulación”. Tabla: `tables/04_comparacion_guan.csv`.

## 12. Amenazas a la validez

| Limitación | Impacto |
| --- | --- |
| El commit no versiona la infraestructura experimental | Las entradas se recuperaron del stash y sus hashes se conservan en configurations/configuration_manifest.json. |
| security.rate_breakdown ausente | La reconstrucción manual coincide en 80/80 ejecuciones, pero no satisface la presencia del campo solicitado. |
| Barridos físicos incompletos | No hay configuración validada para postpulso, tiempo muerto, fondo, rotación/pérdida E91 o multipar; no se inventaron parámetros. |
| Tasas asintóticas | No son cotas finite-key ni componibles. |
| CHSH postseleccionado | No cierra loopholes ni aporta seguridad independiente del dispositivo. |
| Guan no ajustado | Las ganancias publicadas quedan fuera de los IC directos; la QBER es aproximada y la tasa finite-key no comparable. |

## 13. Conclusiones permitidas

- “La fracción cribada de BB84 ideal converge hacia 1/2; para N=4.096 se obtuvo 0.500293, IC 95 % 0.496869–0.503717.”
- “Las nueve frecuencias de número de fotones evaluadas son compatibles con la distribución de Poisson bajo el criterio simultáneo predefinido.”
- “La discrepancia de amortiguamiento de fase persiste y el barrido completo detecta además una discrepancia para el error de lectura en esta muestra.”
- “En Zhao, 5/5 valores directamente comparables se encuentran dentro de los IC 95 % simulados.”
- “La comparación de Guan sólo puede considerarse aproximada para QBER porque faltan componentes no identificables de la cadena experimental.”
- “Las 80 tasas decoy se reconstruyen exactamente a partir de los términos disponibles, aunque el campo `security.rate_breakdown` no está implementado en el commit.”
- “El CHSH observado supera 2 en los escenarios indicados bajo la interpretación fair-sampling del simulador.”

## 14. Resultados que no deben afirmarse

- “El simulador está completamente validado.”
- “Se ha demostrado seguridad.”
- “La tasa es una cota finite-key.”
- “La validación de Guan coincide exactamente.”
- “S>2 demuestra seguridad independiente del dispositivo.”
- “La campaña verificó postpulso, tiempo muerto, fondo, rotación/pérdida E91 o multipar.”
- “`security.rate_breakdown` está presente en el commit evaluado.”

## 15. Inventario de figuras y tablas

| Figura | Ubicación | Título recomendado | Pie recomendado | SVG | PNG |
| --- | --- | --- | --- | --- | --- |
| 01_bb84_ideal_convergence | cuerpo | Convergencia de BB84 ideal | Fracción cribada y QBER frente al número de pulsos; puntos con IC Wilson del 95 % y predicciones teóricas. | figures/svg/01_bb84_ideal_convergence.svg | figures/png/01_bb84_ideal_convergence.png |
| 02_poisson_source | cuerpo | Distribución de la fuente coherente débil | Probabilidades de vacío, un fotón y multifotón frente a μ; líneas de Poisson y simulación con IC Wilson del 95 %. | figures/svg/02_poisson_source.svg | figures/png/02_poisson_source.png |
| 03_fiber_gain_qber | cuerpo | Ganancia y QBER frente a pérdida | Resultados de señal en los puntos de pérdida de Guan; la QBER es una comparación aproximada. | figures/svg/03_fiber_gain_qber.svg | figures/png/03_fiber_gain_qber.png |
| 04_quantum_noise | cuerpo | QBER bajo ruido cuántico | Barrido completo con predicciones analíticas; los círculos rojos marcan discrepancias según el criterio predefinido. | figures/svg/04_quantum_noise.svg | figures/png/04_quantum_noise.png |
| 05_timing_detector | apéndice | Aceptación y descarte temporal | Fracciones aceptada y descartada para las configuraciones validadas de jitter, ventana, offset y deriva. | figures/svg/05_timing_detector.svg | figures/png/05_timing_detector.png |
| 06_intercept_resend | cuerpo | Ataque de interceptar y reenviar | QBER observable frente a p junto a p/4; los diagnósticos internos de Eve se muestran en un panel separado. | figures/svg/06_intercept_resend.svg | figures/png/06_intercept_resend.png |
| 07_decoy_pns | cuerpo | Ganancia y tasa decoy bajo PNS | Ganancia por intensidad y tasa asintótica diagnóstica para los cuatro escenarios PNS. | figures/svg/07_decoy_pns.svg | figures/png/07_decoy_pns.png |
| 08_e91_chsh | cuerpo | QBER y CHSH en E91 | Resultados ideales y con ruido de fuente/canal; S es un diagnóstico observado bajo fair sampling. | figures/svg/08_e91_chsh.svg | figures/png/08_e91_chsh.png |
| 09_zhao_validation | cuerpo | Validación externa frente a Zhao et al. | Ganancias y QBER publicadas frente a simulación con IC del 95 %. | figures/svg/09_zhao_validation.svg | figures/png/09_zhao_validation.png |
| 10_guan_validation | cuerpo | Validación externa frente a Guan et al. | Ganancias directas y QBER aproximadas en 18, 30 y 40 dB. | figures/svg/10_guan_validation.svg | figures/png/10_guan_validation.png |

Tablas: `tables/01_entorno_reproducibilidad.csv`, `02_resumen_verificaciones_internas.csv`, `03_comparacion_zhao.csv`, `04_comparacion_guan.csv` y `05_limitaciones_amenazas.csv`. Los datos consolidados se encuentran en `raw_runs.csv`, `aggregated_results.csv` y `verification_summary.csv`.
