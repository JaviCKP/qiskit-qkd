# Selección y extracción de la segunda referencia externa

## Tabla de compatibilidad previa

| Referencia primaria | Protocolo/codificación | Señuelos e intensidades | Detectores/frecuencia | Datos multipunto | Fórmula de tasa | Elementos no representables | Decisión |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Guan et al., *Optics Express* 34, 16677 (2026) | BB84, cuatro polarizaciones | Un señuelo; `mu`, `nu` y probabilidades por punto | Cuatro SNSPD, 60 %, 100 MHz | Conteos por intensidad/base para 18, 30 y 40 dB | Finita, un señuelo, Ec. (2) | Bases asimétricas, sincronización con qubits, control activo de polarización, receptor multicanal | **Seleccionada** para ganancias directas y QBER aproximada; tasa no comparable |
| Dixon et al., *Optics Express* 16, 18790 (2008) | BB84 de fase | Señal, señuelo y vacío | InGaAs auto-diferenciados, 1.036 GHz | Curvas a varias distancias, pero sin tabla de ganancias/QBER por intensidad | Finita con fluctuaciones estadísticas | Afterpulsing rápido, limitación electrónica y puntos principalmente digitalizables | Rechazada: la comparación dependería demasiado de digitalizar figuras |
| Peng et al., *Physical Review Letters* 98, 010505 (2007) | BB84 polarizado | Señuelos débiles | Un detector InGaAs | Demostración principal a 75 km | Tasa decoy del artículo | Compensación polarimétrica y arquitectura de un detector | Rechazada: no proporciona varios puntos comparables con el mismo nivel de detalle |

La selección se hizo antes de construir escenarios. Guan et al. aporta tres condiciones de
enlace y conteos tabulados suficientes para derivar ganancias y QBER sin digitalizar una
figura. La discrepancia sistemática de ganancia no se corrige ajustando una pérdida interna.

## Fuente primaria seleccionada

- Rui Guan et al., “Field-trial quantum key distribution with qubit-based frame
  synchronization”, *Optics Express* 34, 16677-16686 (2026), DOI
  `10.1364/OE.593410`.
- Preprint consultado: `arXiv:2510.17659`.
- PDF primario: <https://arxiv.org/pdf/2510.17659>.

## Extracción con localización

| Parámetro o dato | Localización en PDF | Extracción |
| --- | --- | --- |
| Protocolo y codificación | pp. 1-3 | BB84 polarizado de cuatro estados con un señuelo |
| Reloj y longitud de onda | p. 3, sección 2 | 100 MHz, 1550 nm |
| Pérdida del enlace desplegado | p. 3, sección 2 | aproximadamente 18 dB |
| SNSPD | p. 4, sección 2 | eficiencia aproximada 60 %, dead time 40 ns, jitter <=70 ps, ruido ~40 Hz tras DWDM |
| Puntos de pérdida | pp. 5-7, figura 4 y tabla 1 | 18 dB; 30 y 40 dB obtenidos añadiendo VOA al mismo enlace |
| `mu`, `nu`, `P_mu`, `P_nu`, `P_z` | p. 7, tabla 1 | valores específicos para cada pérdida |
| Conteos `n` y errores `m` | p. 7, tabla 1 | señal/señuelo separados en Z/X |
| Duración, QBER Z y SKR | p. 7, tabla 1 | tres valores por condición |
| Fórmula de tasa | pp. 5-6, ecuación (2) | cota finite-key de un señuelo; `f_e=1.16` |

## Derivaciones usadas

El artículo publica conteos solo para coincidencias de base. Bob selecciona Z/X con
probabilidad fija e igual (p. 5), por lo que la probabilidad de coincidencia agregada es
`0.5`. La fracción de pulsos aleatorios es `q=M/(M+1)`: `7/8` en 18/30 dB y
`3/4` en 40 dB. Para cada intensidad `i`:

```text
N_total = 100e6 * duration_s
Q_i = (n_Z,i + n_X,i) / (N_total * q * P_i * 0.5)
E_i = (m_Z,i + m_X,i) / (n_Z,i + n_X,i)
```

Estas magnitudes son derivadas directamente de tabla 1. No se deriva ni ajusta una
eficiencia efectiva del receptor a partir de ellas.

## Clasificación de comparaciones

- **Directa:** ganancias por intensidad, porque numerador y denominador observados se
  reconstruyen de la tabla y el simulador publica la misma probabilidad detección/pulso.
- **Aproximada:** QBER por intensidad, porque el simulador no reproduce la selección
  asimétrica de Alice, el control polarimétrico ni las perturbaciones urbanas.
- **No comparable:** SKR finite-key de la ecuación (2), fase, conteos monofotónicos
  finitos y sincronización por qubits. La tasa decoy de `qiskit-qkd` es asintótica y no
  se presenta como sustituta.
