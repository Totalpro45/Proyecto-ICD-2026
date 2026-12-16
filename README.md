# ¿Es asequible el precio de la vivienda para el cubano promedio?

**Proyecto académico — ICD 2026**
**Caso de estudio:** La Habana, Cuba
**Estado:** análisis cerrado; listo para entrega académica

Trabajo de la asignatura **Introducción a la Ciencia de Datos**, primer año de Ciencias de Datos. No es una
aplicación comercial ni un servicio web: es un proyecto de análisis de datos con
fines exclusivamente académicos.

## Objetivo

Analizar si el precio de la vivienda en La Habana es asequible para el cubano
promedio. Para ello se estudian anuncios de venta de casas y apartamentos y,
cuando los datos disponibles lo permiten, se comparan sus precios con el salario
mínimo legal de 3.210 CUP mensuales (Resolución 14/2026), el referente de
ingreso que utiliza el análisis actual.

El análisis incluye:

- la distribución de precios por tipo de inmueble;
- las características de las viviendas (área, habitaciones, estado, etc.);
- la relación entre los precios anunciados y los ingresos disponibles.

Los precios que se analizan son **precios anunciados**, no precios de
transacción. Esa diferencia se explicará en todos los resultados.

## Fuentes de anuncios

El análisis integra **tres fuentes**:

- **GAOS** — extracción implementada (`src/sources/gaos.py`); 200 anuncios en la base actual.
- **Revolico** — extracción implementada (`src/sources/revolico.py`); 107 anuncios.
- **CasasOasis** — lector del CSV exportado implementado (`src/sources/casaoasis.py`); 983 anuncios. Sitio web oficial: https://casasoasis.com/es. Los anuncios de venta de viviendas en La Habana se extrajeron el 8 de noviembre de 2026 y los datos fueron facilitados para uso académico. El CSV original y la base protegida se mantienen **fuera del repositorio**.
- **Mambbu** — no integrada: sus términos de uso prohíben la extracción automatizada sin autorización (ver `docs/decisiones.md` §8.3 y §10).

Cada portal se transforma a un **esquema de datos común** que permite
consolidar y comparar la información (ver `docs/decisiones.md`). La base
unificada y protegida de tres fuentes reúne **1 290 anuncios** y es la que
utiliza el cuaderno narrativo. De esos 1 290 registros, el análisis principal
utiliza **1 210 viviendas con precio válido en USD** (759 casas y 451
apartamentos); el resto se descarta por tipo de inmueble, moneda, importe
ausente o precios incompatibles con una vivienda.

No se intenta eludir mecanismos de protección anti automatización. El detalle
de acceso, autorización y límites de cada portal está en `docs/decisiones.md`
§8 y §10.

## Tasas de cambio

Los anuncios inmobiliarios cubanos se publican en distintas monedas (CUP, USD,
MLC y EUR). Para compararlos y agregarlos hace falta una referencia común.

En Cuba coexisten dos referencias cambiarias que **no son equivalentes**:

- la **tasa oficial**, publicada por el Banco Central de Cuba (BCC);
- la **tasa del mercado informal**, documentada por elTOQUE.

El proyecto las conserva por separado, cada una con su procedencia y su fecha.
No se mezclan, no se promedian y no se presentan como si fueran la misma cosa.

El sistema de tasas de cambio está implementado (`src/exchange_rates/`). Existe
un historial de cotizaciones, y el repositorio incorpora una automatización
diaria mediante GitHub Actions que actualiza el historial con las cotizaciones
de elTOQUE y del BCC.

Las tasas no son el objeto de estudio: son un insumo para expresar los precios
inmobiliarios en una unidad comparable y para interpretar el contexto cambiario
en el que se anuncian.

## Uso de los datos

Los datos se utilizarán **exclusivamente con fines académicos y de análisis
estadístico**, en el marco de la asignatura Introducción a la Ciencia de Datos.

- No hay uso comercial.
- No se redistribuirán los datos de elTOQUE ni se publicarán volcados de su API.
- No se recopilan datos personales de los anunciantes.
- En el informe se citará la fuente y la fecha de cada dato utilizado.

Este proyecto no está afiliado a elTOQUE ni al Banco Central de Cuba.

## Tecnologías y herramientas

- **Python** — lenguaje principal.
- `requests` y `BeautifulSoup` / `lxml` — descarga y parseo de HTML.
- `pandas` — limpieza, consolidación y análisis.
- `matplotlib` — visualización.
- **Jupyter** — exploración y análisis exploratorio.
- `python-dotenv` — carga de variables de entorno desde `.env`.
- **JSON** — formato del historial de tasas de cambio.
- **Git y GitHub** — control de versiones y documentación.

`spaCy` se valoró como opción para el análisis de texto, pero no se instaló ni se
usa: no está en `requirements.txt` y la clasificación se resuelve con reglas.

## Estado actual

El análisis está **cerrado** y el repositorio queda listo para la entrega
académica. Cuenta con el código fuente, el sistema de pruebas funcionando y
datos capturados de las fuentes implementadas.

| Etapa | Estado |
|---|---|
| Estructura del repositorio | Hecha |
| Esquema de datos común | Documentado e implementado (`src/data/models.py`) |
| Plan de análisis | Documentado |
| Normalización y clasificación | Implementado (`src/data/normalization.py`, `src/data/mapper.py`) |
| Almacenamiento de capturas | Implementado (`src/data/almacenamiento_anuncios.py`) |
| Unificación de capturas | Implementado (`src/data/unificacion.py`) |
| Extracción de anuncios | Implementado para GAOS, Revolico y CasasOasis (`src/sources/gaos.py`, `src/sources/revolico.py`, `src/sources/casaoasis.py`) |
| Extracción de Mambbu | Pendiente (sujeta a autorización; ver `docs/decisiones.md` §8.3 y §10) |
| CasasOasis | Integrado mediante lector de CSV (`src/sources/casaoasis.py`); datos privados fuera del repositorio |
| Sistema de tasas de cambio | Implementado (`src/exchange_rates/`) |
| Automatización de tasas (elTOQUE y BCC) | Implementada y ejecutada mediante GitHub Actions |
| Identificación de municipios | Implementada (basada en texto; tests de normalización en verde; cobertura limitada y resultados no completamente validados) |
| Datos salariales (Resoluciones 14 y 15) | Salario mínimo y escalas integrados (`data/reference/salarios/`); análisis implementado en ambos cuadernos |
| Análisis exploratorio de precios | Ejecutado en ambos cuadernos; no es un análisis definitivo de todo el mercado |
| Comparación salarial | Implementada en ambos cuadernos |
| Análisis municipal | Implementado en el cuaderno narrativo con cobertura limitada (15 municipios; umbral n ≥ 5) |
| Análisis de características | Implementado en ambos cuadernos |
| Precio por metro cuadrado | Pendiente (cobertura de superficie insuficiente para análisis general) |
| Notebook narrativo (entrega) | Implementado y ejecutado (`notebooks/analisis_vivienda_narrativo.ipynb`) |
| Notebook técnico (exploración) | Implementado (`notebooks/analisis_vivienda.ipynb`) |

## Datos salariales

Para la comparación de precios con ingresos se usa el **salario mínimo legal**
de 3.210 CUP mensuales (Resolución 14/2026). Además, en
`data/reference/salarios/` se conservan datos salariales de referencia:

- `escala_general.csv` — escala salarial única del sector presupuestado (Resolución 15/2026).
- `cargos_sectoriales.csv` — cargos de distintas fuentes sectoriales.
- `pagos_adicionales.csv` — bonificaciones y coeficientes de ajuste.

El análisis salarial actual compara los precios inmobiliarios con el
**salario mínimo legal** de 3.210 CUP mensuales (Resolución 14/2026) y está
implementado en ambos cuadernos. Las escalas salariales por oficio y la
escala general están disponibles como datos de referencia, pero no se utilizan
en el análisis actual; tampoco se usa un salario medio, porque el proyecto no
dispone de una fuente documentada de salario medio nacional. No se presentan,
por tanto, tres referentes salariales como si el análisis los combinara.

## Identificación municipal

Se ha implementado una función (`src/data/normalization.py`) para identificar
los municipios de La Habana a partir de títulos y direcciones de los
anuncios, mediante normalización y búsqueda de texto (sin distinción de
mayúsculas ni tildes). No se utiliza spaCy y no se ha considerado necesario
para esta primera solución.

La identificación todavía requiere auditoría: no todos los anuncios tienen
municipio asignado, y los resultados no están completamente validados.

## Estructura del repositorio

```text
.
├── docs/                  Documentación del proyecto
│   ├── decisiones.md
│   ├── especificacion_analisis.md
│   ├── sistema_tasas_cambio.md
│   ├── contexto_narrativo_base.md
│   ├── informe_narrativo.md
│   └── referencias/       PDF y hojas de cálculo de las fuentes citadas
├── notebooks/             Cuadernos de análisis
│   ├── analisis_vivienda_narrativo.ipynb   (principal, para la entrega)
│   └── analisis_vivienda.ipynb             (técnico y exploratorio)
├── src/                   Código fuente
│   ├── data/              Modelo, normalización, mapeo, almacenamiento, unificación y privacidad
│   │   ├── almacenamiento_anuncios.py
│   │   ├── models.py
│   │   ├── mapper.py
│   │   ├── normalization.py
│   │   ├── privacidad.py
│   │   └── unificacion.py
│   ├── sources/           Extractores de fuentes inmobiliarias
│   │   ├── gaos.py        (extracción de GAOS)
│   │   ├── revolico.py    (extracción de Revolico)
│   │   └── casaoasis.py   (lector del CSV de CasasOasis)
│   └── exchange_rates/    Sistema de tasas de cambio
├── tests/                 Pruebas del proyecto
├── outputs/               Resultados locales de análisis (no versionados)
├── data/                  Datos locales (con excepciones versionadas)
│   ├── raw/exchange_rates/  Historial de tasas (versionado)
│   ├── processed/anuncios/  Base unificada saneada (versionada)
│   └── reference/salarios/  Datos salariales de referencia
├── .env.example           Plantilla de variables de entorno
├── requirements.txt
└── README.md
```

La mayor parte de `data/raw/`, `data/processed/` y `outputs/` contiene datos y
resultados locales que **no deben publicarse en Git**. No toda la carpeta `data/`
se versiona: las excepciones son el historial de tasas
(`data/raw/exchange_rates/historial_tasas.json`), el archivo unificado de
anuncios saneado (`data/processed/anuncios/`) y los tres CSV de referencia
salarial (`data/reference/salarios/`). El resto de los datos locales sigue
excluido.

## Requisitos e instalación

- Python 3.12 o 3.13 **recomendado** (la 3.14 es muy reciente y algunas
  dependencias pueden no tener binarios precompilados).
- En Windows, usar el lanzador `py` (`python`/`pip` pueden no estar en el PATH).

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py -m pip install pytest
```

## Cuadernos

El repositorio incluye dos cuadernos:

- **`notebooks/analisis_vivienda_narrativo.ipynb`** — cuaderno principal para la
  presentación y la entrega. Recorre la pregunta, los datos, los precios, el
  territorio, las características y la distancia salarial. Usa la **base
  protegida de tres fuentes**, que no se distribuye con el repositorio. Está
  guardado con sus salidas (figuras y tablas), por lo que puede leerse sin
  volver a ejecutarlo.
- **`notebooks/analisis_vivienda.ipynb`** — cuaderno técnico y exploratorio.
  Trabaja con el archivo unificado versionado de GAOS y Revolico y puede
  ejecutarse solo con los datos del repositorio.

Ambos cuadernos usan referencias de tasas distintas. El cuaderno narrativo fija
las dos tasas de referencia como constantes documentadas: elTOQUE 985 CUP/USD y
BCC 879 CUP/USD (Segmento III), ambas consultadas el 30/11/2026. No las
promedia; las presenta por separado.

El cuaderno técnico trabaja con la versión anterior de **307 anuncios** (GAOS y
Revolico) y con las tasas del 16/11/2026: elTOQUE 925 CUP/USD y BCC 832 CUP/USD
(Segmento III). Son referencias de fechas distintas y no deben compararse como
si fueran una misma medición.

La base protegida de 1 290 registros **se entrega por separado**, fuera del
repositorio, y no se versiona en Git. El CSV original de CasasOasis tampoco se
redistribuye. Sin esa base, el cuaderno narrativo conserva sus salidas
guardadas y puede leerse, pero no puede reproducirse por completo.

Para ejecutarlo con la base:

1. Copiar `.env.example` a `.env`.
2. Colocar la base en la subcarpeta `unificado/` de una carpeta privada, de modo
   que la ruta quede `<carpeta-privada>/unificado/unificado_protegido_3fuentes_*.json`.
3. Indicar esa carpeta privada en `CASASOASIS_DATA_DIR` (ruta absoluta de tu
   equipo; no la subas al repositorio).
4. Abrir el cuaderno y ejecutar las celdas en orden.

La celda de configuración comprueba que la variable existe y que la huella
SHA-256 del archivo coincide con la base auditada. Si no coincide, se detiene
con un mensaje explicativo. Para verificarla manualmente en PowerShell:

```powershell
Get-FileHash .\unificado\unificado_protegido_3fuentes_20261129.json -Algorithm SHA256
```

La huella esperada para el archivo auditado (`..._20261129.json`) es
`f632a481769440da31007875e652278b5af72dec188d46614eedbb7fd8857fea`. Ni el CSV
original ni la base protegida deben copiarse al repositorio.

## Consulta visual del análisis

El cuaderno definitivo
([`notebooks/analisis_vivienda_narrativo.ipynb`](notebooks/analisis_vivienda_narrativo.ipynb))
está incluido en el repositorio. Su ejecución completa requiere la base de datos
original, que permanece fuera del repositorio por motivos de protección. La
carpeta [`imagenes/`](imagenes/) contiene capturas del cuaderno como alternativa
para consultar visualmente el análisis, sus tablas y visualizaciones.

## Uso

El proyecto cuenta con pruebas automatizadas (`pytest`). Para ejecutarlas:

```powershell
py -m pytest tests/ -q
```

El extractor de GAOS (`src/sources/gaos.py`) permite obtener anuncios de
viviendas en venta de La Habana mediante el Edge Function público de Supabase
utilizado por el portal. Requiere la `apikey` pública de Supabase (rol `anon`)
que se configura en el propio módulo.

El extractor de Revolico (`src/sources/revolico.py`) permite obtener anuncios
de viviendas en venta de La Habana desde el portal de Revolico. No recopila
datos personales de vendedores (nombres, teléfonos, WhatsApp).

El módulo de almacenamiento (`src/data/almacenamiento_anuncios.py`) guarda
capturas crudas y procesadas por fuente, con metadatos de `fuente` y
`url_fuente`. La función de unificación (`src/data/unificacion.py`) combina
capturas de GAOS, Revolico y CasasOasis en un único archivo JSON, manteniendo
la procedencia de cada anuncio mediante el campo `fuente` en cada registro.
Cuando la salida incluye CasasOasis, la función exige que la entrada y la
salida estén fuera del repositorio.

## Automatización de tasas de cambio (GitHub Actions)

El proyecto incluye un workflow de GitHub Actions (`tasas-cambio.yml`) que
consulta cada día las dos fuentes de tasas y guarda las cotizaciones en el
historial de tasas de cambio (`data/raw/exchange_rates/historial_tasas.json`):

- **elTOQUE:** API del mercado informal, con autenticación mediante token.
- **BCC:** API pública de tasas oficiales (Segmento III), sin autenticación.

La credencial de elTOQUE se administra mediante los secretos del repositorio;
quien clone el proyecto no necesita obtener una clave propia para ejecutar las
pruebas ni trabajar con los análisis.

El workflow:

1. Descarga el repositorio e instala Python y las dependencias.
2. Ejecuta `src/exchange_rates/capturar.py`, que consulta elTOQUE y el BCC y
   guarda las cotizaciones nuevas en el historial.
3. Si hay cambios, los commitea y sube a la rama principal.
4. Si no hay novedad (misma cotización que la anterior), no crea commit.

El historial de tasas es una de las excepciones versionadas de `data/`; las
otras son el archivo unificado de anuncios saneado y los tres CSV de referencia
salarial. El resto de los datos locales no se sube a GitHub.

## Documentación

- [`docs/decisiones.md`](docs/decisiones.md): esquema de datos común, políticas y
  decisiones del proyecto, incluidas las pruebas de acceso a los portales y el
  diseño del almacenamiento y unificación de capturas.
- [`docs/especificacion_analisis.md`](docs/especificacion_analisis.md): plan de
  análisis, variables, cálculos y limitaciones.
- [`docs/sistema_tasas_cambio.md`](docs/sistema_tasas_cambio.md): diseño del
  registro de tasas de cambio.
- [`docs/contexto_narrativo_base.md`](docs/contexto_narrativo_base.md): contexto
  histórico, demográfico y monetario que alimenta el cuaderno narrativo.
- [`docs/informe_narrativo.md`](docs/informe_narrativo.md): versión anterior del
  informe, conservada como registro del desarrollo. La versión vigente es el
  cuaderno narrativo.
- [`docs/referencias/`](docs/referencias/): PDF y hojas de cálculo de las fuentes
  citadas (Decreto-Ley 288, Censo 2012, AEC 2025, Decreto-Ley 17/2020 y Gaceta
  Oficial n.º 60/2026).

## Alcance y limitaciones

- Es un trabajo de primer año: prioriza la claridad y la trazabilidad sobre la
  complejidad técnica.
- La muestra procede de GAOS, Revolico y CasasOasis y no representa
  necesariamente todo el mercado inmobiliario de La Habana. CasasOasis aporta la
  mayor parte de los anuncios, por lo que su peso debe tenerse en cuenta al leer
  los resultados.
- Los precios son precios anunciados, no precios finales de compraventa.
- Existen valores ausentes en las características de los inmuebles.
- La identificación de municipios se basa en texto y todavía requiere auditoría.
- Los datos de área son incompletos y sus unidades deben verificarse antes de
  calcular precios por metro cuadrado.
- Las tasas oficiales e informales representan referencias distintas.
- La equivalencia entre precios y meses de salario no representa el tiempo real
  necesario para comprar una vivienda.
- Revolico y GAOS presentan restricciones de acceso (HTTP 403 y 429
  respectivamente desde `requests`). Mambbu prohíbe la extracción automatizada
  en sus términos de uso. CasasOasis se integra a partir de un CSV exportado y
  sus datos se mantienen fuera del repositorio. Consulte `docs/decisiones.md`
  §8 y §10 para detalles.
