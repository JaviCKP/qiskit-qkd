# Notas de fuente: Zhao et al. (quant-ph/0601168v2)

## Alcance y edición consultada

Se leyó completa la versión original `quant-ph/0601168v2`, de 12 de octubre de
2006 (5 páginas), descargada de arXiv. Las páginas citadas son las páginas del
PDF, no una numeración inferida de la conversión HTML. La validación usa el
segundo de los dos experimentos: BB84 con vacío más señuelo débil sobre 60 km.

Etiquetas empleadas en estas notas:

- **[reportado]**: aparece explícitamente en el artículo.
- **[derivado]**: se calcula sólo a partir de valores reportados y una fórmula
  indicada.
- **[supuesto]**: no está en el artículo y se fija sin optimizar contra el
  resultado.
- **[ajustado]**: obtenido mediante ajuste a datos. En esta validación no se usa
  ningún valor ajustado.

## Parámetros y resultados extraídos

| Magnitud | Valor | Estado | Localización exacta | Nota |
| --- | ---: | --- | --- | --- |
| Protocolo | BB84, weak+vacuum (señal, señuelo débil y vacío) | reportado | p. 1, resumen; p. 3, sec. II-B | El otro experimento del artículo es one-decoy a 15 km y queda fuera del caso principal. |
| Distancia | 60 km | reportado | p. 3, sec. II-B; Fig. 2 | Fibra telecom estándar SMF28 según el pie de la Fig. 2. |
| Longitud de onda | 1550 nm | reportado | p. 2, sec. II-A | El mismo sistema comercial se reutiliza en II-B con el detector reajustado. |
| Atenuación | 0.21 dB/km | reportado | p. 5, sec. III, párrafo que define la transmitancia | Pérdida de fibra total derivada: 12.6 dB. |
| Eficiencia global de Bob, `eta_Bob` | 5.82e-2 | reportado | p. 2, Tabla I, fila Weak+Vacuum | El artículo la llama “Bob's quantum efficiency”; su modelo usa directamente `eta = eta_Bob ...`, por lo que incluye la respuesta global en Bob que es identificable. |
| Pérdidas internas separadas | no reportadas | reportado (ausencia) | p. 2, Tabla I; p. 5, ecuación de transmitancia | No se dan transmisión óptica interna y eficiencia APD por separado. No pueden inferirse individualmente. |
| Frecuencia de reloj | 5 MHz | reportado | p. 2, sec. II-A, párrafo anterior a Tabla I | Tasa de repetición de pulsos del sistema a 1550 nm. |
| Intensidad de señal `mu` | 0.55 fotones/pulso | reportado | p. 4, sec. II-B, primer párrafo | Elegida por la simulación previa de los autores. |
| Intensidad de señuelo `nu` | 0.152 fotones/pulso | reportado | p. 4, sec. II-B, primer párrafo | Elegida por la simulación previa de los autores. |
| Intensidad de vacío | nominalmente 0 fotones/pulso | reportado | p. 3, sec. II-B; p. 4, sec. II-B | El artículo advierte de la razón de extinción finita, pero no informa la intensidad residual. |
| Probabilidad de señal | 0.635 | reportado | p. 4, sec. II-B, `N_mu=0.635N` | Se implementa como probabilidad de selección. |
| Probabilidad de señuelo | 0.203 | reportado | p. 4, sec. II-B, `N_nu=0.203N` | Se implementa como probabilidad de selección. |
| Probabilidad de vacío | 0.162 | reportado | p. 4, sec. II-B, `N_0=0.162N` | Las tres fracciones suman 1. |
| Conteo oscuro intrínseco `Y0` | 6.14e-5 por pulso/ventana | reportado | p. 2, Tabla I, fila Weak+Vacuum | Aunque el texto dice “dark count rate”, la variable es un rendimiento/probabilidad por pulso en las ecuaciones. |
| Ganancia de vacío observada | 6.02e-5 por pulso | reportado | p. 4, Tabla III | Es distinta del `Y0` intrínseco de Tabla I y compatible con él estadísticamente. |
| Error óptico/del detector `e_detector` | 1.38e-2 | reportado | p. 2, Tabla I, fila Weak+Vacuum | En la Ec. (7) sólo afecta a detecciones debidas a señal. |
| Pulsos totales `N` | 105 Mbit = 105,000,000 pulsos | reportado | p. 3, sec. II-A; p. 4, sec. II-B | “Mbit” se usa como número de señales/pulsos. |
| Ganancia de señal `Q_mu` | 1.81e-3 | reportado | p. 4, Tabla III | Detecciones por pulso de señal. |
| Ganancia de señuelo `Q_nu` | 5.47e-4 | reportado | p. 4, Tabla III | Detecciones por pulso de señuelo. |
| QBER de señal `E_mu` | 3.05e-2 | reportado | p. 4, Tabla III | Error entre detecciones cribadas de señal. |
| QBER de señuelo `E_nu` | 7.78e-2 | reportado | p. 4, Tabla III | Error entre detecciones cribadas de señuelo. |
| Error del vacío `e0` | 0.51 observado; 1/2 teórico | reportado | p. 4, Tabla III; p. 3, texto bajo Ec. (3) | La Ec. (5) usa `e0=1/2`; 0.51 es sólo la observación experimental. |
| Factor `q=N_mu^S/N` | 0.319 | reportado | p. 3, definición bajo Tabla II; p. 4, Tabla III | Incluye selección de señal y coincidencia de base; `0.319/0.635=0.50236`. |
| Eficiencia de corrección `f(E_mu)` | <= 1.22 | reportado | p. 4, Tabla III | Para reproducir la cifra publicada se usa 1.22, el extremo conservador comunicado. |
| Tasa cribada de señal | 5.7739e-4 bit/pulso = 2886.95 bit/s | derivado | `q Q_mu`, a partir de Tabla III y 5 MHz de p. 2 | No aparece tabulada como tasa; no incluye señuelos ni vacío. |
| Cota de tasa final `R^L` | 8.45e-5 bit/pulso = 422.5 bit/s | reportado y conversión derivada | p. 4, texto bajo Ecs. (5)-(6) | El artículo informa `R^L`; la conversión a bit/s usa 5 MHz. |
| Longitud final | aproximadamente 9 kbit | reportado | p. 4, texto bajo Ecs. (5)-(6) | `N R^L=8872.5 bit`, consistente con el redondeo. |
| Fluctuaciones estadísticas | `u_alpha=10`; confianza `1-1.5e-23` | reportado | p. 4, texto bajo Ec. (6) | Las Ecs. (3) y (6) corrigen `Q_nu` y `Y0`; no es una prueba moderna de clave finita/componible. |

## Fórmulas empleadas por el artículo

La tasa GLLP escrita en la Ec. (1), p. 1, y especializada en la Ec. (4), p. 3,
es

```text
R >= R^L = q {-Q_mu f(E_mu) H2(E_mu) + Q1^L [1-H2(e1^U)]}.
```

Para vacío más señuelo débil, el artículo usa en la Ec. (5), p. 4:

```text
Q1^L = mu^2 exp(-mu)/(mu*nu-nu^2)
       * [Q_nu^L exp(nu) - Q_mu exp(mu) nu^2/mu^2
          - Y0^U (mu^2-nu^2)/mu^2],

e1^U = [E_mu Q_mu - e0 Y0^L exp(-mu)] / Q1^L.
```

Las correcciones de diez desviaciones estándar son, Ecs. (3) y (6), pp. 3-4:

```text
Q_nu^L = Q_nu [1-u_alpha/sqrt(N_nu Q_nu)],
Y0^L/U = Y0 [1-/+ u_alpha/sqrt(N_0 Y0)].
```

El modelo esperado para ganancias y QBER aparece en la Ec. (7), p. 4:

```text
Q_x = Y0 + 1 - exp(-eta*x),
E_x = [e0 Y0 + e_detector (1-exp(-eta*x))] / Q_x.
```

En p. 5 el PDF imprime `eta=eta_Bob exp(-alpha*l)` mientras asigna a `alpha`
unidades dB/km. Para respetar esas unidades, el escenario usa la conversión
equivalente en dB `eta=eta_Bob 10^(-alpha*l/10)`. Esta lectura reproduce las
ganancias que los propios autores calculan con la Ec. (7); usar literalmente
una exponencial con 0.21 como número adimensional no lo haría.

## Límites de extracción y datos ausentes

- No se reportan por separado la transmisión óptica interna de Bob y la
  eficiencia cuántica del APD. Sólo es identificable su producto `eta_Bob`.
- No se reporta el ancho físico de la ventana de detección. `Y0` sí fija la
  probabilidad efectiva por pulso, que es lo necesario para la comparación.
- No se reportan dead time, afterpulsing, jitter o intensidad residual exacta
  del vacío. El escenario principal no los inventa: usa cero para efectos no
  cuantificados y analiza por separado las sensibilidades representables.
- La tasa cribada se deriva; no está presentada por los autores como una fila
  independiente.
- El artículo proporciona `Q1`, no `Y1`. Cuando se muestre `Y1`, se derivará
  como `Y1=Q1/[mu exp(-mu)]` y se etiquetará como derivado.

