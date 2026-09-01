# Campaña exploratoria del TFG

Perfil `thesis` con 10 semillas comunes por punto. Commit `f0ede8f661b2dec4d0b91e3fafc5713927c8e6d4`; estado dirty: `false`.

Las proporciones se agrupan por numeradores y denominadores y usan intervalos de Wilson del 95 %. Las medias entre semillas usan intervalos de Student del 95 %. Estos intervalos cuantifican la variación Monte Carlo, no incertidumbre de hardware ni seguridad finite-key.

| Experimento | Ejecuciones | Celdas | Figura |
| --- | ---: | ---: | --- |
| Distancia y cuentas oscuras | 250 | 25 | `figures/11_distance_dark_counts.svg` |
| Ventana temporal y jitter | 250 | 25 | `figures/12_timing_window_jitter.svg` |
| Memoria del detector | 240 | 24 | `figures/13_detector_memory.svg` |
| Mismo QBER y causas diferentes | 60 | 6 | `figures/14_same_qber_different_causes.svg` |
| Intensidad, distancia y PNS | 500 | 50 | `figures/15_decoy_mu_distance.svg` |
| Transición de E91 bajo ruido | 80 | 8 | `figures/16_e91_noise_transition.svg` |

## Distancia y cuentas oscuras

Se publicaron 250 ejecuciones y 25 puntos agregados.

Limitaciones:

- El mapa usa una fibra homogénea de 0,2 dB/km y un detector efectivo de eficiencia 0,25.
- Las tasas oscuras altas son puntos de estrés del modelo, no la ficha de un detector comercial concreto.
- La tasa es un diagnóstico pedagógico asintótico y no una cota finite-key.

## Ventana temporal y jitter

Se publicaron 250 ejecuciones y 25 puntos agregados.

Limitaciones:

- La política temporal es discard y los puntos son escenarios estáticos independientes.
- La tasa de fondo de 5 MHz fuerza a que una ventana ancha tenga un coste visible; no representa por sí sola un montaje concreto.
- El barrido no conserva memoria del detector entre celdas.

## Memoria del detector

Se publicaron 240 ejecuciones y 24 puntos agregados.

Limitaciones:

- El tiempo muerto es de 1 microsegundo y el postpulso parte de 0,12 con decaimiento de 2 microsegundos en los casos correspondientes.
- Se mantienen constantes la fuente, el canal y la eficiencia; la comparación describe el detector efectivo de la librería.
- La saturación observada no se generaliza a toda arquitectura de detector.

## Mismo QBER y causas diferentes

Se publicaron 60 ejecuciones y 6 puntos agregados.

Limitaciones:

- Los parámetros se escogieron para producir cerca de un 10 % de QBER agregada bajo las fórmulas del modelo.
- La información de Eve es un diagnóstico interno y no una variable observada directamente por Alice y Bob.
- La comparación demuestra no identificabilidad dentro de este conjunto; no enumera todas las causas posibles de una QBER dada.

## Intensidad, distancia y PNS

Se publicaron 500 ejecuciones y 50 puntos agregados.

Limitaciones:

- El estimador es el diagnóstico asintótico vacuum+weak implementado por la librería.
- Las celdas sin estimación disponible se conservan como datos ausentes y no se reemplazan por cero.
- El ataque PNS con bloqueo 0,5 es un caso de estrés parametrizado, no una estrategia óptima universal.

## Transición de E91 bajo ruido

Se publicaron 80 ejecuciones y 8 puntos agregados.

Limitaciones:

- CHSH se calcula sobre coincidencias postseleccionadas bajo fair sampling.
- La fracción de semillas con S mayor que 2 es descriptiva y no sustituye un test de significación.
- El barrido no cierra las lagunas de detección o localidad ni demuestra seguridad independiente del dispositivo.

## Alcance

Los barridos son verificaciones de sensibilidad y pruebas de estrés del modelo. No validan un dispositivo comercial, no producen cotas de clave finita y no convierten CHSH en una prueba de Bell sin lagunas.
