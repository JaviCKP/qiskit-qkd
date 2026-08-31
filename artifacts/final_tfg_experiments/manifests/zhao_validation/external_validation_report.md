# Validación externa parcial frente a Zhao et al. (2006)

## Resumen ejecutivo

Se comparó `qiskit-qkd` con el experimento BB84 de vacío más señuelo débil sobre
60 km de fibra de Zhao et al. La configuración principal usa sólo parámetros
reportados o conversiones dimensionales explícitas; no contiene parámetros
ajustados. Se ejecutaron 20 semillas de 250,000 pulsos,
5,000,000 pulsos Monte Carlo en total, además de conservar un
`scenario_article_scale.json` con los 105,000,000 pulsos del artículo.

Las ganancias y QBER por intensidad son comparaciones directas. `Y1`, `e1`, la
tasa cribada y la tasa estimada son aproximadas porque el artículo y el
simulador aplican convenciones o fórmulas distintas. El resultado constituye
una **validación externa parcial**: prueba coherencia de un subconjunto de
observables agregados bajo un mapeo documentado, no toda la física.

## Fuentes y trazabilidad

La fuente primaria es [Zhao et al., quant-ph/0601168v2](https://arxiv.org/abs/quant-ph/0601168), leída en
su PDF completo de cinco páginas. La formulación de vacío más señuelo débil se
traza también a Ma et al., *Physical Review A* 72, 012326 (2005), DOI
`10.1103/PhysRevA.72.012326`. No se usaron blogs ni resúmenes como fuente de
parámetros. Véanse `source_notes.md`, `parameter_mapping.csv`, `references.bib`
y `hypotheses.md` en este paquete.

## Escenario construido

- BB84 con bases Z/X uniformes y fuente coherente débil aleatorizada en fase.
- Intensidades `mu=0.55`, `nu=0.152`, vacío nominal 0; selección
  `0.635/0.203/0.162`.
- Fibra 60 km a 0.21 dB/km (12.6 dB) y 1550 nm.
- `eta_Bob=0.0582` como eficiencia global efectiva; pérdida interna extra 0.
- `Y0=6.14e-05` por pulso representado mediante una ventana efectiva de
  200 ns y una tasa Poisson derivada de
  `307.009425 Hz`.
- Error simétrico de lectura `0.0138` y `f=1.22`.
- Dead time, afterpulsing, jitter y demás efectos no reportados se fijan a cero,
  se etiquetan como supuestos y no se optimizan.

La transmisión total esperada es `0.00319832789`. La Ec. (7) del
artículo predice `Q_mu=0.00181893406` y
`Q_nu=0.000547427689` antes de cualquier muestreo Monte Carlo.

## Artículo frente a simulador

| Magnitud | Tipo | Artículo | Simulador (IC 95%) | Dif. abs. | Dif. rel. |
| --- | --- | ---: | ---: | ---: | ---: |
| Ganancia señal | directa | 0.00181 | 0.00180742 [0.0017613, 0.00185474] | -2.58155e-06 | -0.14% |
| Ganancia señuelo | directa | 0.000547 | 0.000553566 [0.000509663, 0.000601249] | +6.56587e-06 | +1.20% |
| Ganancia vacío | directa | 6.02e-05 | 5.18828e-05 [3.83865e-05, 7.0124e-05] | -8.31721e-06 | -13.82% |
| QBER señal | directa | 0.0305 | 0.0300444 [0.0244512, 0.0368687] | -0.000455616 | -1.49% |
| QBER señuelo | directa | 0.0778 | 0.0649819 [0.041496, 0.100369] | -0.0128181 | -16.48% |
| QBER vacío | aproximada | 0.51 | 0.631579 [0.410395, 0.808505] | +0.121579 | +23.84% |
| Y1 (cota inferior) | aproximada | 0.00241139 | 0.00324854 [0.00269703, 0.00380006] | +0.000837155 | +34.72% |
| e1 (cota superior) | aproximada | 0.0565427 | 0.0692018 [0.0257605, 0.112643] | +0.012659 | +22.39% |
| Tasa cribada señal | aproximada | 2886.95 | 2929 [2808.84, 3049.16] | +42.05 | +1.46% |
| Tasa estimada | aproximada | 422.5 | 667.879 [318.702, 1017.06] | +245.379 | +58.08% |
| q | aproximada | 0.319 | 0.317525 [0.317293, 0.317756] | -0.0014753 | -0.46% |

Las diferencias son `simulador - artículo`; la diferencia relativa sólo se
calcula con denominador distinto de cero. Los IC de ganancias/QBER son Wilson
agrupados al 95%. Los IC de `Y1`, `e1`, tasas y `q` son intervalos t al 95%
sobre las 20 semillas; `raw_runs.csv` conserva cada repetición.

En las comparaciones clasificadas como directas, 5 de
5 valores publicados caen dentro del IC 95% Monte Carlo. La
estimación de tasa media es `667.879`
bit/s, pero su intervalo es ancho y su compatibilidad numérica no elimina la
diferencia de fórmula. El `q` simulado se deriva como fracción de pulsos de
señal por 0.5: el resultado exportado no conserva coincidencias de base para
pulsos no detectados, así que su intervalo sólo refleja la selección de clase.

![Ganancias y QBER](article_vs_simulator.png)

## Fórmulas y magnitudes no equivalentes

La Ec. (4) del artículo aplica correcciones de diez desviaciones estándar en
las Ecs. (3), (5) y (6). Al sustituir literalmente Tabla III y `N=105,000,000`
se obtiene:

- `Q1^L=0.000765186712` y `Y1^L=0.00241138578`;
- `e1^U=0.056542722`;
- `R=2.88603635e-05` bit/pulso =
  `144.302` bit/s.

Esta sustitución no reproduce el `R^L=8.45e-5` bit/pulso publicado (422.5
bit/s). No se corrigió la discrepancia ajustando `N`, `f`, `Y0` o las ganancias.
El estimador `vacuum_weak_asymptotic` de `qiskit-qkd`, por su parte, no aplica
`u_alpha`, obtiene `e1` desde el QBER del señuelo y declara explícitamente
`finite_key=False`, `composable=False`. Por eso la tasa publicada y la tasa del
simulador son sólo una comparación aproximada.

![Comparación de fórmulas de tasa](rate_formula_comparison.png)

No son comparables como la misma magnitud:

- `metrics.secret_key_rate_bps`, que es la tasa BB84 global heredada basada en
  QBER agregado, frente a la cota decoy del artículo;
- `classical.final_key_length`, del postprocesado pedagógico del simulador,
  frente a los aproximadamente 9 kbit comunicados;
- conteos temporales/eventos APD individuales, porque el montaje Plug & Play,
  sus dos detectores, electrónica, dead time y afterpulsing no están
  reproducidos explícitamente;
- una cota de clave finita o componible: ninguna salida aquí tiene ese alcance.

## Sensibilidad a datos no reportados

`sensitivity.csv` contiene todos los puntos y su etiqueta de procedencia.

1. Repartir el mismo `eta_Bob` entre eficiencia y 0-3 dB de pérdida interna no
   cambia ganancias ni tasa: sólo el producto es identificable.
2. Añadir, como prueba de estrés no principal, 1.5 o 3 dB sin compensar sí reduce
   ganancias y tasa. Esto muestra el efecto de una pérdida adicional, pero no
   implica que el montaje la tuviera: sería doble contabilización si
   `eta_Bob` ya es global.
3. Una intensidad residual de vacío entre 0 y 0.002 fotones/pulso eleva su
   ganancia. `qiskit-qkd` exige intensidad exactamente cero para clasificar una
   clase como vacío; la tasa mostrada para esos puntos es sólo el resultado
   ingenuo de tratar esa ganancia como `Y0`, no una cota de seguridad.
4. Variar la ventana efectiva entre 1 y 200 ns, recalculando la tasa oscura para
   conservar el `Y0` publicado, deja los observables invariantes. El artículo
   identifica la probabilidad por pulso, no la pareja tasa-ancho.

![Sensibilidad](assumption_sensitivity.png)

## Conclusión

Los resultados permiten hablar de **validación externa parcial** de las
ganancias, QBER y tendencias de tasa del simulador para este régimen de BB84
con vacío más señuelo débil. La comparación está limitada por la eficiencia
compuesta de Bob, parámetros temporales no publicados, el menor tamaño Monte
Carlo y, sobre todo, la diferencia entre la receta estadística del artículo y
el estimador asintótico pedagógico del software.

No se ha validado toda la física del simulador, no se ha demostrado seguridad,
no se ha reproducido exactamente el montaje y la tasa obtenida no constituye
una cota de clave finita ni componible.
