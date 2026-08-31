# Hipótesis y decisiones de modelado

No se ha estimado ni ajustado ningún parámetro contra las salidas publicadas.

| ID | Decisión | Clase | Justificación | Sensibilidad |
| --- | --- | --- | --- | --- |
| H1 | Usar `eta_Bob=0.0582` como eficiencia de detección efectiva y `fixed_loss_db=0`. | derivado | El modelo del artículo sólo identifica el producto global de Bob. Añadir pérdida interna volvería a contarla. | Se redistribuye el mismo producto entre eficiencia y 0/1.5/3 dB; los resultados esperados deben ser invariantes. |
| H2 | Ventana efectiva `gate_width_s=1/5 MHz=200 ns`; tasa oscura `-ln(1-Y0)/gate`. | supuesto + derivado | El ancho físico no se publica. Esta parametrización conserva exactamente el `Y0` por pulso que sí se publica. | Se muestran 1, 10 y 200 ns con tasa recalculada; el producto y los resultados son invariantes. |
| H3 | Vacío principal exactamente 0 fotones/pulso. | reportado/aproximado | Es el valor nominal del protocolo; la extinción residual no se cuantifica. | Se evalúa analíticamente 0-0.002 fotones/pulso, intervalo basado en unas pocas desviaciones de la ganancia de vacío. El estimador de qiskit-qkd exige una clase de intensidad exactamente cero. |
| H4 | `readout_error_probability=0.0138`. | aproximado | Representa el `e_detector` simétrico de la Ec. (7); qiskit-qkd no posee un campo llamado error óptico agregado. | No se barre: el valor está reportado, no es desconocido. |
| H5 | `double_click_policy="random"`. | aproximado | El artículo declara asignación aleatoria para dobles detecciones en el análisis GLPP. | Se contrasta analíticamente con descarte; la diferencia esperada es pequeña a estas ganancias. |
| H6 | Dead time, afterpulsing, jitter, fondo Raman, PMD, dispersión y Eve en cero. | supuesto | No se cuantifican para este montaje y no se usan como grados de libertad de ajuste. | Se declaran no identificables; no se asignan intervalos arbitrarios que duplicarían efectos ya absorbidos por los parámetros intrínsecos medidos. |
| H7 | Bases Z/X equiprobables. | supuesto respaldado | `Scenario` selecciona uniformemente las bases; el valor publicado `q/0.635=0.50236` es compatible con 1/2. | La diferencia entre 0.50236 observado y 0.5 se informa, no se fuerza. |
| H8 | `f(E_mu)=1.22`. | reportado/conservador | Tabla III da `<=1.22`; se usa el extremo comunicado para la comparación con la tasa publicada. | No se optimiza. |
| H9 | Escenario de escala artículo con 105 millones de pulsos; Monte Carlo con 250.000 por cada una de 20 semillas. | reportado + supuesto computacional | Conserva un escenario fiel y obtiene 5 millones de pulsos simulados sin presentar el resultado como una reproducción exacta del tamaño de bloque. El tamaño se fijó tras un probe de rendimiento de Aer, antes de observar el agregado de producción. | La incertidumbre Monte Carlo se calcula sobre las 20 repeticiones y, para proporciones agrupadas, con intervalo de Wilson. |
| H10 | Comparar la tasa del artículo con dos cálculos distintos: su fórmula con `u_alpha=10` y el estimador asintótico del simulador. | derivado | Evita confundir diferencias de implementación/fórmula con diferencias físicas. | Las tasas se etiquetan aproximadas, no directas. |

## Intervalos declarados para datos ausentes

- Intensidad residual del vacío: `[0, 0.002]` fotones/pulso. Con
  `N0=0.162*105e6`, la desviación estándar binomial de una ganancia de
  aproximadamente `6.1e-5` es `1.9e-6`; unas tres desviaciones corresponden a
  una ganancia adicional de orden `5.7e-6`, o intensidad de orden `0.0018`
  dividida por la eficiencia total aproximada `0.0032`.
- Reparto interno de `eta_Bob`: pérdida interna `[0, 3]` dB, compensada con
  eficiencia de detector `[0.0582, 0.1161]` para mantener fijo el producto.
  Este intervalo no pretende identificar componentes; demuestra la
  degeneración del mapeo.
- Ancho efectivo de ventana: `[1, 200]` ns, siempre recalculando la tasa en Hz
  para conservar `Y0`. El artículo no permite elegir un ancho físico único.

No hay parámetros **ajustados** en el escenario principal ni en las
sensibilidades.
