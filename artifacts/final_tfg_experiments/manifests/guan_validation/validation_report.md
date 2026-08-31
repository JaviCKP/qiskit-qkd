# Segunda validación externa parcial: Guan et al. (2026)

## Alcance y conclusión

Esta es una **validación externa parcial** de BB84 polarizado con un estado 
señuelo sobre fibra para pérdidas de 18, 30 y 40 dB. Se comparan ganancias 
por intensidad de forma directa y QBER por intensidad de forma aproximada. 
La tasa finita del artículo se conserva como no comparable: qiskit-qkd no 
implementa la fórmula finita de Rusca et al. usada por los autores.

Se ejecutaron 5 semillas comunes por punto y 1,000,000 pulsos 
por semilla. No se ajustó pérdida interna ni error óptico para forzar la 
concordancia.

## Resultado principal

La razón simulación/artículo de las seis ganancias directas abarca 1.504–2.173. El modelo nominal sobrestima 
sistemáticamente la ganancia porque el artículo publica 18/30/40 dB de 
pérdida de enlace y 60 % de eficiencia SNSPD, pero no descompone las pérdidas 
de acoplo, análisis polarimétrico y óptica interna del receptor. Esa pérdida 
faltante se explora en sensibilidad; no se incorpora al escenario principal.

La QBER simulada nominal contiene solo ruido oscuro y por ello queda por 
debajo de los valores experimentales. El control de polarización residual, 
la perturbación urbana y la asimetría de bases no son representables por el 
modelo BB84 uniforme actual. `assumptions.md` y `parameter_mapping.csv` 
distinguen parámetros publicados, derivados, supuestos y no representables.

## Trazabilidad

Los parámetros provienen de las páginas 3–7, la ecuación (2) y la tabla 1 
de [Field-trial quantum key distribution with qubit-based frame synchronization](https://doi.org/10.1364/OE.593410). `raw_results.csv` conserva cada semilla; 
`summary.csv` usa proporciones agrupadas e intervalos Wilson del 95 %. El 
manifiesto enlaza escenario, semilla, commit, versiones y hashes.

## Limitaciones

- El enlace físico siempre fue 30,7 km; 30 y 40 dB añaden VOA, no fibra.
- El artículo usa bases asimétricas de Alice y Bob pasivo; el simulador usa 
  bases uniformes. Las ganancias se derivan sumando bases y usando el 0,5 
  publicado/explicado para Bob.
- La sincronización por qubits (1:7 o 1:3) se elimina del denominador 
  publicado antes de comparar; no se simula como tráfico.
- No se reproduce el control activo de polarización, cuatro SNSPD, DWDM, 
  TDC ni la dinámica urbana.
- No se afirma clave finita, seguridad componible ni reproducción integral 
  del montaje.
