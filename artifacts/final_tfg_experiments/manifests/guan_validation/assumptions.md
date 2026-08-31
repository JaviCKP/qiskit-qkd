# Supuestos y elementos no representables

## Escenario nominal

- La pérdida publicada de 18/30/40 dB entra íntegramente como pérdida fija de canal.
- La eficiencia SNSPD del 60 % se usa literalmente. No se introduce pérdida de receptor
  para corregir la ganancia.
- El ancho de puerta efectivo se toma como 10 ns, igual al periodo de Bob de tabla 1.
  El artículo no publica una ventana temporal de aceptación separada.
- El error intrínseco nominal es cero. El artículo no separa desalineación, error del
  codificador, control polarimétrico residual y perturbación del campo.
- Se simulan 1 000 000 pulsos por semilla por defecto, no los hasta ~10^12 pulsos del
  artículo. Los intervalos Monte Carlo reflejan esta reducción.

Ninguno de estos valores se optimiza contra los resultados publicados.

## Sensibilidad obligatoria

`sensitivity.csv` cruza, sin escoger un mejor caso:

- pérdida interna adicional: 0, 3 y 6 dB;
- error intrínseco: 0, 0.5 %, 1 % y 2 %.

La pérdida explora la explicación del exceso sistemático de ganancia. El error explora
la QBER que el modelo nominal no reproduce. Los casos son pruebas de sensibilidad, no
estimaciones del montaje.

## No representable

- probabilidad de base Z de Alice distinta de 0.5;
- cuatro SNSPD y sus eficiencias/canales individuales;
- sincronización distribuida embebida en qubits y sus razones 1:7/1:3;
- control de polarización en bucle cerrado y perturbaciones del enlace urbano;
- DWDM, TDC, análisis polarimétrico y pérdidas internas desglosadas;
- fórmula finite-key de un señuelo, parámetros `epsilon`, fuga exacta y cota de fase;
- garantía finite-key o seguridad componible.

Por estas razones el informe se denomina siempre validación externa parcial.
