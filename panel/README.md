# Panel visual QKD

Aplicacion local para explorar simulaciones QKD con una API FastAPI y una web
Vite/React.

## Arranque de desarrollo

Desde la raiz del repositorio:

```powershell
..\.venv\Scripts\python.exe -m uvicorn panel.api.app:create_app --factory --reload --host 127.0.0.1 --port 8000
```

En otra terminal:

```powershell
cd panel\web
npm.cmd install
npm.cmd run dev
```

La web queda disponible en `http://127.0.0.1:5173` y usa el proxy de Vite para
leer la API en `/api`.

## Modo demo

Genera el build y sirve la API + SPA desde un solo proceso:

```powershell
cd panel\web
npm.cmd run build
cd ..\..
..\.venv\Scripts\python.exe -m panel.api
```

El navegador se abre en `http://127.0.0.1:8000`.

## EVE adaptativa

En **Ejecutar experimento**, selecciona **EVE adaptativa** para entrenar una
política Q-learning entre bloques BB84 completos. El panel permite ajustar las
rondas, la semilla de la política y la exploración inicial. Al terminar muestra,
para cada ronda, la estrategia elegida, QBER público, aborto, información del
simulador, recompensa, actualización Q y explicación de la decisión.

El modo requiere BB84, un escenario sin curvas temporales, un umbral QBER y una
muestra pública positiva. Al activarlo sobre el escenario predeterminado, el
panel configura explícitamente una muestra del 25%.

Dentro de ese modo hay dos recorridos: **Traza didáctica** explica cada bloque y
**Estudio comparativo** entrena durante varios episodios, congela la política y
la evalúa contra estrategias fijas, aleatoria y heurística usando las mismas
semillas de entorno. El resultado separa comparación, entrenamiento, política y
método, y permite descargar el artefacto JSON aprendido.

## Verificacion rapida

```powershell
..\.venv\Scripts\python.exe -m pytest tests\panel_api -q
cd panel\web
npm.cmd test
npm.cmd run lint
npm.cmd run build
```
