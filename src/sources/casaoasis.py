"""Lector del CSV exportado de CasaOasis.

Lee un archivo CSV de anuncios de venta en La Habana y lo convierte al
esquema común del proyecto. No descarga datos ni accede al portal: trabaja
solo con una exportación local cuyo nombre y ruta se pasan como argumento.

El identificador ``id`` del CSV es correlativo y pertenece al archivo; no es
un identificador del portal. Para distinguir exportaciones se construye un
``id_fuente`` con la fecha de exportación y un hash del contenido:

    casasoasis:20261108-<hash12>:<id_csv>

El módulo también anota anomalías de calidad y marca duplicados candidatos.
No elimina, fusiona ni corrige anuncios: solo añade etiquetas para que el
análisis posterior pueda decidir qué hacer con ellos.

No se recopilan datos personales de vendedores.
"""

from __future__ import annotations

import csv
import hashlib
import os
from dataclasses import replace
from datetime import date
from pathlib import Path

from data.almacenamiento_anuncios import guardar_captura_completa
from data.models import AnuncioInmobiliario
from data.normalization import (
    normalizar_fecha,
    normalizar_moneda,
    normalizar_municipio_canonico,
    normalizar_tipo_operacion,
)

# Identificador de la fuente en el esquema común.
FUENTE = "casasoasis"

# Fecha de la exportación y fecha de captura (ISO 8601, solo día). Son
# conceptos distintos: la exportación identifica el archivo; la captura se
# registra en cada anuncio.
FECHA_EXPORTACION = "2026-11-08"
FECHA_CAPTURA = "2026-11-08"

# Variable de entorno que apunta a la carpeta privada externa de CasaOasis.
# Las capturas se guardan en <CASASOASIS_DATA_DIR>/capturas/{crudo,procesado}.
VARIABLE_ENTORNO_DATOS = "CASASOASIS_DATA_DIR"
SUBCARPETA_CAPTURAS = Path("capturas")
SUBCARPETA_CRUDO = SUBCARPETA_CAPTURAS / "crudo"
SUBCARPETA_PROCESADO = SUBCARPETA_CAPTURAS / "procesado"

# Raíz del repositorio, para impedir que las capturas se escriban dentro.
RAIZ_REPOSITORIO = Path(__file__).resolve().parents[2]

# El CSV exportado no documenta una URL del portal, así que no se inventa:
# el metadato de origen queda como None.
URL_FUENTE = None

# Columnas que debe contener la cabecera del CSV.
COLUMNAS_ESPERADAS = (
    "id",
    "operacion",
    "precio",
    "moneda",
    "area_m2",
    "habitaciones",
    "banos",
    "tipo",
    "municipio",
    "barrio",
    "fecha_publicacion",
)

# Correspondencia aprobada entre el tipo original y el vocabulario común.
TIPOS_INMUEBLE = {
    "apartamento": "apartamento",
    "casa": "casa",
    "casa independiente": "casa",
    "biplanta": "casa",
    "colonial": "casa",
    "casa de campo": "casa",
    "chalet": "casa",
    "terreno": "solar",
    "local": "otro",
}


def calcular_hash_archivo(ruta: str | Path) -> str:
    """Devuelve el SHA-256 (hexadecimal) de los bytes de un archivo.

    Se calcula en bloques para no cargar el archivo completo en memoria. El
    resultado es reproducible: el mismo contenido produce el mismo hash.
    """
    ruta = Path(ruta)
    hasher = hashlib.sha256()

    with open(ruta, "rb") as archivo:
        for bloque in iter(lambda: archivo.read(65536), b""):
            hasher.update(bloque)

    return hasher.hexdigest()


def _esta_dentro_del_repositorio(ruta: Path) -> bool:
    """Indica si una ruta resuelta está dentro del repositorio del proyecto."""
    try:
        Path(ruta).resolve().relative_to(RAIZ_REPOSITORIO)
    except ValueError:
        return False
    return True


def _validar_directorio_externo(ruta: Path) -> Path:
    """Valida que sea un directorio absoluto y externo al repositorio."""
    ruta = Path(ruta).expanduser()

    if not ruta.is_absolute():
        raise ValueError(
            "La carpeta de datos de CasaOasis debe ser una ruta absoluta."
        )

    ruta = ruta.resolve()

    if not ruta.is_dir():
        raise ValueError(
            "La carpeta de datos de CasaOasis no existe o no es un "
            f"directorio: {ruta}"
        )

    if _esta_dentro_del_repositorio(ruta):
        raise ValueError(
            "La carpeta de datos de CasaOasis no puede estar dentro del "
            f"repositorio: {ruta}"
        )

    return ruta


def resolver_rutas_captura_casaoasis(directorio_datos=None):
    """Devuelve las rutas externas de crudos y procesados de CasaOasis.

    La carpeta base se toma de la variable de entorno
    ``CASASOASIS_DATA_DIR``. Dentro de ella se usan ``capturas/crudo`` y
    ``capturas/procesado``. Se exige una ruta absoluta, existente y fuera del
    repositorio; no hay una ruta de respaldo dentro del proyecto.

    Args:
        directorio_datos: ruta base opcional. Si se omite, se lee de la
            variable de entorno. Sirve para pruebas y usos explícitos.

    Returns:
        Una tupla ``(ruta_crudo, ruta_procesado)``.

    Raises:
        ValueError: si falta la configuración, la ruta no es válida o está
            dentro del repositorio.
    """
    if directorio_datos is None:
        valor = os.environ.get(VARIABLE_ENTORNO_DATOS, "").strip()
        if not valor:
            raise ValueError(
                f"Falta la variable de entorno {VARIABLE_ENTORNO_DATOS}. "
                "Debe apuntar a la carpeta privada externa de CasaOasis."
            )
        directorio_datos = valor

    base = _validar_directorio_externo(Path(directorio_datos))

    ruta_crudo = (base / SUBCARPETA_CRUDO).resolve()
    ruta_procesado = (base / SUBCARPETA_PROCESADO).resolve()

    for ruta in (ruta_crudo, ruta_procesado):
        if _esta_dentro_del_repositorio(ruta):
            raise ValueError(
                "Las capturas de CasaOasis no pueden escribirse dentro del "
                f"repositorio: {ruta}"
            )

    return ruta_crudo, ruta_procesado


def _validar_cabecera(cabecera) -> None:
    """Comprueba que la cabecera tenga exactamente las columnas esperadas."""
    if cabecera is None:
        raise ValueError(
            "El archivo de CasaOasis está vacío o no tiene cabecera."
        )

    if len(cabecera) != len(set(cabecera)):
        raise ValueError(
            "La cabecera de CasaOasis contiene columnas duplicadas."
        )

    faltantes = [columna for columna in COLUMNAS_ESPERADAS if columna not in cabecera]
    sobrantes = [columna for columna in cabecera if columna not in COLUMNAS_ESPERADAS]

    if faltantes or sobrantes:
        raise ValueError(
            "Cabecera de CasaOasis incorrecta. "
            f"Faltan: {faltantes or 'ninguna'}. "
            f"Sobran: {sobrantes or 'ninguna'}."
        )


def leer_csv_casaoasis(ruta: str | Path) -> list[dict]:
    """Lee un CSV de CasaOasis y devuelve sus filas como diccionarios.

    Abre el archivo como UTF-8 con BOM (``utf-8-sig``) y valida la cabecera y
    la estructura de cada fila. Cada registro contiene únicamente las 11
    columnas originales del CSV, con sus valores tal como aparecen en el
    archivo.

    El hash del archivo no se incluye en las filas: se calcula aparte y se
    transmite al mapeador como argumento.

    No descarta filas: cualquier problema estructural lanza una excepción con
    el número de línea para poder corregirlo.

    Args:
        ruta: ruta del archivo CSV exportado.

    Returns:
        Lista de diccionarios, uno por fila, en el orden del archivo.

    Raises:
        FileNotFoundError: si el archivo no existe.
        ValueError: si la cabecera o alguna fila tienen una estructura
            incorrecta, o si el archivo no puede leerse como UTF-8.
    """
    ruta = Path(ruta)

    if not ruta.is_file():
        raise FileNotFoundError(
            f"No se encontró el archivo de CasaOasis: {ruta}"
        )

    try:
        with open(ruta, "r", encoding="utf-8-sig", newline="") as archivo:
            lector = csv.DictReader(archivo)
            _validar_cabecera(lector.fieldnames)

            filas = []
            for fila in lector:
                if None in fila:
                    raise ValueError(
                        f"La fila {lector.line_num} de CasaOasis tiene más "
                        "columnas de las esperadas."
                    )

                faltantes = [
                    columna
                    for columna in COLUMNAS_ESPERADAS
                    if fila.get(columna) is None
                ]
                if faltantes:
                    raise ValueError(
                        f"La fila {lector.line_num} de CasaOasis tiene menos "
                        f"columnas de las esperadas. Faltan: {faltantes}."
                    )

                filas.append(
                    {columna: fila[columna] for columna in COLUMNAS_ESPERADAS}
                )
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"No se pudo leer el archivo de CasaOasis como UTF-8: {ruta}"
        ) from exc

    return filas


def _texto_opcional(valor):
    """Devuelve el texto limpio, o None si está vacío o es ``unspecified``."""
    if valor is None or not isinstance(valor, str):
        return None

    texto = " ".join(valor.split())

    if not texto or texto.lower() == "unspecified":
        return None

    return texto


def _decimal_opcional(valor):
    """Convierte un valor numérico a float.

    Devuelve una tupla ``(numero, valido)``. ``valido`` es False solo cuando
    el valor no está vacío y no puede interpretarse como número.
    """
    if valor is None:
        return None, True

    if isinstance(valor, bool):
        return None, False

    if isinstance(valor, (int, float)):
        return float(valor), True

    if isinstance(valor, str):
        texto = valor.strip()
        if not texto:
            return None, True
        try:
            return float(texto), True
        except ValueError:
            return None, False

    return None, False


def _entero_opcional(valor):
    """Convierte un valor numérico a int, conservando el cero.

    Devuelve una tupla ``(numero, valido)``. ``valido`` es False solo cuando
    el valor no está vacío y no es un entero interpretable.
    """
    if valor is None:
        return None, True

    if isinstance(valor, bool):
        return None, False

    if isinstance(valor, int):
        return valor, True

    if isinstance(valor, float):
        if valor.is_integer():
            return int(valor), True
        return None, False

    if isinstance(valor, str):
        texto = valor.strip()
        if not texto:
            return None, True
        try:
            numero = float(texto)
        except ValueError:
            return None, False
        if numero.is_integer():
            return int(numero), True
        return None, False

    return None, False


def _normalizar_tipo_casaoasis(tipo_original):
    """Traduce el tipo original de CasaOasis al vocabulario común."""
    if tipo_original is None:
        return None

    clave = " ".join(tipo_original.split()).lower()
    return TIPOS_INMUEBLE.get(clave)


def _parsear_fecha_exportacion(fecha_exportacion) -> date:
    """Convierte la fecha de exportación a ``date`` o lanza un error claro.

    Acepta ``YYYY-MM-DD`` y ``YYYYMMDD``. No usa la fecha actual ni inventa
    una fecha: si el valor no es una fecha real, lanza ``ValueError`` para no
    construir identificadores ni comparaciones engañosas.
    """
    if not isinstance(fecha_exportacion, str):
        raise ValueError("fecha_exportacion debe ser una cadena")

    texto = fecha_exportacion.strip()

    if len(texto) == 8 and texto.isdigit():
        texto = f"{texto[:4]}-{texto[4:6]}-{texto[6:]}"

    try:
        return date.fromisoformat(texto)
    except ValueError as exc:
        raise ValueError(
            "fecha_exportacion no es una fecha válida: "
            f"{fecha_exportacion!r}"
        ) from exc


def _fecha_exportacion_compacta(fecha_exportacion: str) -> str:
    """Convierte una fecha de exportación al formato ``YYYYMMDD``.

    Acepta ``YYYY-MM-DD`` y ``YYYYMMDD`` y exige que sea una fecha real.
    """
    return _parsear_fecha_exportacion(fecha_exportacion).strftime("%Y%m%d")


def mapear_anuncio_casaoasis(
    dato: dict,
    fecha_captura: str = FECHA_CAPTURA,
    fecha_exportacion: str = FECHA_EXPORTACION,
    hash12: str | None = None,
) -> AnuncioInmobiliario:
    """Mapea una fila de CasaOasis al esquema común.

    Args:
        dato: diccionario devuelto por ``leer_csv_casaoasis``. Contiene solo
            las columnas originales del CSV.
        fecha_captura: fecha de captura en formato ISO 8601. Se registra en
            el anuncio y no interviene en el identificador.
        fecha_exportacion: fecha de la exportación del archivo, en formato
            ``YYYY-MM-DD`` o ``YYYYMMDD``. Se usa en el identificador.
        hash12: primeros 12 caracteres del SHA-256 del archivo. Se calcula
            una vez por archivo y se transmite por separado.

    Returns:
        Un objeto ``AnuncioInmobiliario`` con los valores originales de
        precio y moneda.

    Raises:
        ValueError: si ``dato`` no es un diccionario, falta ``hash12`` o la
            fecha de exportación no tiene un formato válido.
    """
    if not isinstance(dato, dict):
        raise ValueError("dato debe ser un diccionario")

    if not hash12:
        raise ValueError(
            "Falta el hash del archivo CasaOasis para construir id_fuente."
        )

    fecha_exportacion_compacta = _fecha_exportacion_compacta(fecha_exportacion)

    id_csv = _texto_opcional(dato.get("id")) or ""
    id_fuente = f"{FUENTE}:{fecha_exportacion_compacta}-{hash12}:{id_csv}"

    tipo_original = _texto_opcional(dato.get("tipo"))
    tipo_inmueble = _normalizar_tipo_casaoasis(tipo_original)

    precio, precio_valido = _decimal_opcional(dato.get("precio"))
    area_m2, area_valida = _decimal_opcional(dato.get("area_m2"))
    habitaciones, habitaciones_validas = _entero_opcional(dato.get("habitaciones"))
    banos, banos_validos = _entero_opcional(dato.get("banos"))

    moneda_raw = _texto_opcional(dato.get("moneda"))
    moneda = normalizar_moneda(moneda_raw)

    estado_parseo = "ok"

    # Un tipo desconocido no se asigna a casa ni a apartamento: se deja el
    # tipo normalizado como None y se marca el anuncio como parcial.
    if tipo_original is not None and tipo_inmueble is None:
        estado_parseo = "parcial"

    # Un valor numérico no vacío que no se puede interpretar también se
    # registra como parcial, en lugar de perderse en silencio.
    if not all(
        (precio_valido, area_valida, habitaciones_validas, banos_validos)
    ):
        estado_parseo = "parcial"

    if moneda_raw is not None and moneda is None:
        estado_parseo = "parcial"

    return AnuncioInmobiliario(
        fuente=FUENTE,
        id_fuente=id_fuente,
        url=None,
        fecha_captura=fecha_captura,
        fecha_publicacion=normalizar_fecha(dato.get("fecha_publicacion")),
        fecha_actualizacion=None,
        provincia="La Habana",
        municipio=normalizar_municipio_canonico(dato.get("municipio")),
        reparto=_texto_opcional(dato.get("barrio")),
        direccion_texto=None,
        tipo_operacion=normalizar_tipo_operacion(dato.get("operacion")),
        tipo_inmueble=tipo_inmueble,
        tipo_inmueble_original=tipo_original,
        area_m2=area_m2,
        tipo_area=None,
        habitaciones=habitaciones,
        banos=banos,
        planta=None,
        estado_conservacion=None,
        amueblado=None,
        precio=precio,
        moneda=moneda,
        precio_usd=None,
        tasa_conversion_usd=None,
        tasa_fecha=None,
        tasa_fuente=None,
        precio_m2_usd=None,
        tasa_id=None,
        titulo=None,
        descripcion=None,
        vendedor_tipo=None,
        estado_parseo=estado_parseo,
        notas_calidad=None,
        es_posible_duplicado=False,
        duplicado_grupo=None,
    )


# --- Duplicados candidatos y calidad de los datos ---

# Campos que deben coincidir para considerar dos registros duplicados exactos.
CAMPOS_CLAVE_EXACTA = (
    "tipo_operacion",
    "precio",
    "moneda",
    "tipo_inmueble",
    "tipo_inmueble_original",
    "municipio",
    "reparto",
    "area_m2",
    "habitaciones",
    "banos",
    "fecha_publicacion",
)


def _valor_clave(valor):
    """Normaliza un valor para compararlo sin distinguir mayúsculas ni espacios.

    Un texto vacío o compuesto solo por espacios se trata como ``None`` para
    que no cuente como una coincidencia positiva.
    """
    if isinstance(valor, str):
        texto = " ".join(valor.split())
        return texto.casefold() if texto else None
    return valor


def _texto_presente(valor):
    """Indica si un texto tiene contenido real (no vacío ni solo espacios)."""
    return isinstance(valor, str) and bool(valor.strip())


# Campos que aportan evidencia específica más allá de operación, precio,
# moneda, tipo y municipio, que ya son obligatorios para comparar. No se
# cuentan los valores ausentes ni los inválidos: dos anuncios no son
# duplicados solo porque ambos carezcan de los mismos campos.
CAMPOS_EVIDENCIA = (
    "reparto",
    "area_m2",
    "habitaciones",
    "banos",
    "fecha_publicacion",
)

# Sin barrio ni área, la coincidencia se apoyaría solo en precio, tipo,
# municipio y valores ausentes. Al menos uno de estos dos debe estar presente.
CAMPOS_EVIDENCIA_FUERTE = ("reparto", "area_m2")

# Mínimo de campos informativos presentes. El área falta en cerca del 86 %
# del CSV, así que exigir siempre área sería demasiado estricto; en cambio,
# barrio (presente en cerca del 70 %) más un segundo campo (área, habitaciones,
# baños o fecha) sí aporta una coincidencia efectiva.
MIN_CAMPOS_EVIDENCIA = 2


def _campos_informativos(anuncio: AnuncioInmobiliario) -> set:
    """Devuelve los campos de evidencia con un valor presente y utilizable."""
    presentes = set()

    for campo in CAMPOS_EVIDENCIA:
        valor = getattr(anuncio, campo)

        if campo == "area_m2":
            valido = valor is not None and valor > 0
        elif campo in ("habitaciones", "banos"):
            valido = valor is not None and valor >= 0
        elif campo == "fecha_publicacion":
            valido = normalizar_fecha(valor) is not None
        else:
            valido = _texto_presente(valor)

        if valido:
            presentes.add(campo)

    return presentes


def _evidencia_suficiente(anuncio: AnuncioInmobiliario) -> bool:
    """Indica si hay suficientes campos informativos para comparar de verdad.

    Se exigen al menos dos campos de ``CAMPOS_EVIDENCIA`` y que uno de ellos
    sea barrio o área. Los valores ausentes o inválidos no cuentan.
    """
    presentes = _campos_informativos(anuncio)

    return (
        len(presentes) >= MIN_CAMPOS_EVIDENCIA
        and any(campo in presentes for campo in CAMPOS_EVIDENCIA_FUERTE)
    )


def _anuncio_comparable(anuncio: AnuncioInmobiliario) -> bool:
    """Indica si un anuncio tiene datos mínimos y evidencia suficiente.

    Se exige operación, precio positivo, moneda, tipo normalizado, municipio
    y evidencia efectiva en los campos específicos. Sin ellos, una
    coincidencia no sería una evidencia razonable.
    """
    return (
        _texto_presente(anuncio.tipo_operacion)
        and anuncio.precio is not None
        and anuncio.precio > 0
        and _texto_presente(anuncio.moneda)
        and _texto_presente(anuncio.tipo_inmueble)
        and _texto_presente(anuncio.municipio)
        and _evidencia_suficiente(anuncio)
    )


def _clave_exacta(anuncio: AnuncioInmobiliario) -> tuple:
    """Clave con todos los campos relevantes para un duplicado exacto."""
    return tuple(
        _valor_clave(getattr(anuncio, campo)) for campo in CAMPOS_CLAVE_EXACTA
    )


def _clave_posible(anuncio: AnuncioInmobiliario):
    """Clave de un candidato posible, o None si no hay discriminante suficiente.

    Solo incluye barrio y área cuando están presentes y son utilizables. Así
    un valor ausente no se compara como si fuera una coincidencia positiva y
    dos anuncios con áreas distintas no se agrupan por compartir el precio.
    """
    clave = [
        _valor_clave(anuncio.tipo_operacion),
        anuncio.precio,
        _valor_clave(anuncio.moneda),
        _valor_clave(anuncio.tipo_inmueble),
        _valor_clave(anuncio.municipio),
    ]

    if _texto_presente(anuncio.reparto):
        clave.append(("reparto", _valor_clave(anuncio.reparto)))
    if anuncio.area_m2 is not None and anuncio.area_m2 > 0:
        clave.append(("area_m2", anuncio.area_m2))

    if len(clave) == 5:
        return None

    return tuple(clave)


def detectar_duplicados_casaoasis(
    anuncios: list[AnuncioInmobiliario],
) -> list[AnuncioInmobiliario]:
    """Marca duplicados exactos y candidatos sin eliminar ni fusionar anuncios.

    Devuelve una lista nueva de anuncios. Los originales no se modifican.
    Los grupos exactos tienen prioridad: un anuncio ya marcado como exacto no
    recibe además una etiqueta de posible, aunque comparta grupo posible con
    otros registros.

    Las etiquetas son ``casasoasis-dup-exacto-NNN`` y
    ``casasoasis-dup-posible-NNN``, numeradas por orden de aparición. La
    detección es reproducible para el mismo conjunto y el mismo orden.

    "Exacto" significa que coinciden todos los campos comparables, no que se
    haya confirmado que sea el mismo inmueble: dos anuncios distintos pueden
    publicarse con los mismos datos. Para evitar coincidencias basadas solo en
    valores ausentes, se exige evidencia efectiva en barrio o área y al menos
    dos campos informativos.
    """
    resultado = [replace(anuncio) for anuncio in anuncios]
    asignados = set()

    grupos_exactos = {}
    for indice, anuncio in enumerate(resultado):
        if not _anuncio_comparable(anuncio):
            continue
        grupos_exactos.setdefault(_clave_exacta(anuncio), []).append(indice)

    contador = 0
    # Se ordena por el primer índice para que la numeración dependa solo del
    # orden de aparición, no del orden interno de un diccionario.
    for indices in sorted(grupos_exactos.values(), key=min):
        if len(indices) < 2:
            continue
        contador += 1
        etiqueta = f"casasoasis-dup-exacto-{contador:03d}"
        for indice in indices:
            resultado[indice] = replace(
                resultado[indice],
                es_posible_duplicado=True,
                duplicado_grupo=etiqueta,
            )
            asignados.add(indice)

    grupos_posibles = {}
    for indice, anuncio in enumerate(resultado):
        if not _anuncio_comparable(anuncio):
            continue
        clave = _clave_posible(anuncio)
        if clave is None:
            continue
        grupos_posibles.setdefault(clave, []).append(indice)

    contador = 0
    for indices in sorted(grupos_posibles.values(), key=min):
        if len(indices) < 2:
            continue
        # Los miembros de un grupo exacto ya están marcados; se cuentan para
        # decidir si el grupo posible tiene algún registro pendiente.
        pendientes = [indice for indice in indices if indice not in asignados]
        if not pendientes:
            continue
        contador += 1
        etiqueta = f"casasoasis-dup-posible-{contador:03d}"
        for indice in pendientes:
            resultado[indice] = replace(
                resultado[indice],
                es_posible_duplicado=True,
                duplicado_grupo=etiqueta,
            )

    return resultado


def _texto_bruto(fila, campo):
    """Devuelve el valor textual no vacío de una fila, o None."""
    if not fila:
        return None

    valor = fila.get(campo)

    if isinstance(valor, str):
        texto = valor.strip()
        return texto or None

    return valor


def _notas_y_estado(anuncio, fila, fecha_exportacion):
    """Calcula las notas de calidad y el estado de parseo de un anuncio.

    ``fecha_exportacion`` debe ser un objeto ``date`` ya validado.
    """
    notas = []
    estado = anuncio.estado_parseo

    # --- Precio ---
    if fila is not None:
        _, valido = _decimal_opcional(fila.get("precio"))
        if not valido:
            notas.append("Precio no interpretable")
            estado = "parcial"

    if anuncio.precio is None:
        if fila is None or _texto_bruto(fila, "precio") is None:
            notas.append("Precio ausente")
    elif anuncio.precio <= 0:
        notas.append("Precio no positivo")

    # --- Área ---
    if fila is not None:
        _, valido = _decimal_opcional(fila.get("area_m2"))
        if not valido:
            notas.append("Área no interpretable")
            estado = "parcial"

    # La ausencia de área es una limitación general del CSV y no se anota
    # individualmente. Solo se registran los valores presentes no positivos.
    if anuncio.area_m2 is not None and anuncio.area_m2 <= 0:
        notas.append("Área no positiva")

    # --- Habitaciones ---
    if fila is not None:
        _, valido = _entero_opcional(fila.get("habitaciones"))
        if not valido:
            notas.append("Habitaciones no interpretables")
            estado = "parcial"

    if anuncio.habitaciones is None:
        if fila is None or _texto_bruto(fila, "habitaciones") is None:
            notas.append("Habitaciones ausentes")
    elif anuncio.habitaciones < 0:
        notas.append("Habitaciones negativas")
    elif anuncio.habitaciones == 0:
        notas.append("Habitaciones iguales a cero")

    # --- Baños ---
    if fila is not None:
        _, valido = _entero_opcional(fila.get("banos"))
        if not valido:
            notas.append("Baños no interpretables")
            estado = "parcial"

    if anuncio.banos is None:
        if fila is None or _texto_bruto(fila, "banos") is None:
            notas.append("Baños ausentes")
    elif anuncio.banos < 0:
        notas.append("Baños negativos")
    elif anuncio.banos == 0:
        notas.append("Baños iguales a cero")

    # --- Municipio ---
    if anuncio.municipio is None:
        bruto = _texto_bruto(fila, "municipio") if fila is not None else None
        if bruto is not None:
            notas.append(f"Municipio desconocido: {bruto}")
            estado = "parcial"
        else:
            notas.append("Municipio ausente")

    # --- Barrio ---
    if anuncio.reparto is None:
        notas.append("Barrio ausente")

    # --- Tipo de inmueble ---
    if anuncio.tipo_inmueble is None:
        if anuncio.tipo_inmueble_original:
            notas.append(
                f"Tipo original desconocido: {anuncio.tipo_inmueble_original}"
            )
            estado = "parcial"
        else:
            notas.append("Tipo de inmueble ausente")
    elif anuncio.tipo_inmueble == "solar":
        notas.append("Registro no residencial: terreno (solar)")
    elif anuncio.tipo_inmueble == "otro":
        original = (anuncio.tipo_inmueble_original or "").casefold()
        if original == "local":
            notas.append("Registro no residencial: local (otro)")
        else:
            notas.append("Registro no residencial (otro)")

    # --- Fecha de publicación ---
    fecha_publicacion = normalizar_fecha(anuncio.fecha_publicacion)

    if fecha_publicacion is None:
        bruto = (
            _texto_bruto(fila, "fecha_publicacion") if fila is not None else None
        )
        if bruto is not None or anuncio.fecha_publicacion is not None:
            notas.append("Fecha de publicación no interpretable")
            estado = "parcial"
        else:
            notas.append("Fecha de publicación ausente")
    else:
        fecha_publicacion_date = date.fromisoformat(fecha_publicacion)
        if fecha_publicacion_date > fecha_exportacion:
            notas.append(
                "Fecha de publicación posterior a la exportación "
                f"({fecha_publicacion} > {fecha_exportacion.isoformat()})"
            )

    # --- Moneda ---
    if anuncio.moneda is None:
        bruto = _texto_bruto(fila, "moneda") if fila is not None else None
        if bruto is not None:
            notas.append(f"Moneda desconocida: {bruto}")
            estado = "parcial"
        else:
            notas.append("Moneda ausente")

    return notas, estado


def _combinar_notas(notas_previas, notas_nuevas):
    """Añade notas nuevas sin duplicar las que ya están presentes.

    Las notas existentes se conservan tal cual. Si una nota nueva ya aparece
    (ignorando espacios en los extremos), no se vuelve a añadir. Esto hace
    que ``anotar_calidad_casaoasis`` sea idempotente.
    """
    partes = notas_previas.split("; ") if notas_previas else []
    vistas = {parte.strip() for parte in partes}

    for nota in notas_nuevas:
        if nota not in vistas:
            partes.append(nota)
            vistas.add(nota)

    return "; ".join(partes) if partes else None


def anotar_calidad_casaoasis(
    anuncios: list[AnuncioInmobiliario],
    filas: list[dict] | None = None,
    fecha_exportacion: str = FECHA_EXPORTACION,
) -> list[AnuncioInmobiliario]:
    """Añade notas de calidad a copias de los anuncios.

    Si se proporcionan las filas originales del CSV (misma longitud y orden),
    se distingue entre un valor ausente y uno no interpretable. Sin ellas,
    los ``None`` del modelo se tratan como ausentes y solo se detectan los
    valores no positivos, los ceros y las anomalías territoriales o de tipo.

    La función es idempotente: volver a ejecutarla sobre su propio resultado
    no duplica las notas. Las notas existentes se conservan y las nuevas se
    añaden separadas por ``"; "``. La ausencia de área no se anota
    individualmente porque es una limitación general del CSV.

    No elimina anuncios ni modifica precios, monedas, áreas, fechas ni
    municipios.

    Args:
        anuncios: anuncios ya mapeados.
        filas: filas originales del CSV, en el mismo orden (opcional).
        fecha_exportacion: fecha de la exportación para comparar fechas. Debe
            ser una fecha real en formato ``YYYY-MM-DD`` o ``YYYYMMDD``.

    Returns:
        Una lista nueva de anuncios anotados.

    Raises:
        ValueError: si ``filas`` no tiene la misma longitud que ``anuncios`` o
            si ``fecha_exportacion`` no es una fecha válida.
    """
    if filas is not None and len(filas) != len(anuncios):
        raise ValueError(
            "filas y anuncios deben tener la misma longitud"
        )

    fecha_exportacion_date = _parsear_fecha_exportacion(fecha_exportacion)

    resultado = []

    for indice, anuncio in enumerate(anuncios):
        fila = filas[indice] if filas is not None else None
        notas_nuevas, estado = _notas_y_estado(
            anuncio, fila, fecha_exportacion_date
        )

        resultado.append(
            replace(
                anuncio,
                estado_parseo=estado,
                notas_calidad=_combinar_notas(
                    anuncio.notas_calidad, notas_nuevas
                ),
            )
        )

    return resultado


def procesar_anuncios_casaoasis(
    anuncios: list[AnuncioInmobiliario],
    filas: list[dict] | None = None,
    fecha_exportacion: str = FECHA_EXPORTACION,
) -> list[AnuncioInmobiliario]:
    """Anota la calidad y marca duplicados candidatos en una sola llamada."""
    anotados = anotar_calidad_casaoasis(
        anuncios,
        filas=filas,
        fecha_exportacion=fecha_exportacion,
    )
    return detectar_duplicados_casaoasis(anotados)


def _mapear_filas(
    filas: list[dict],
    fecha_captura: str,
    fecha_exportacion: str,
    hash12: str,
) -> list[AnuncioInmobiliario]:
    """Mapea una lista de filas ya leídas, sin volver a calcular el hash."""
    return [
        mapear_anuncio_casaoasis(
            fila,
            fecha_captura,
            fecha_exportacion,
            hash12,
        )
        for fila in filas
    ]


def leer_anuncios_casaoasis(
    ruta: str | Path,
    fecha_captura: str = FECHA_CAPTURA,
    fecha_exportacion: str = FECHA_EXPORTACION,
) -> list[AnuncioInmobiliario]:
    """Lee un CSV de CasaOasis y devuelve los anuncios ya mapeados.

    Conserva todas las filas, incluidos terrenos y locales, y mantiene el
    orden del archivo. El hash del archivo se calcula una sola vez y se
    transmite al mapeador sin incorporarlo a las filas.
    """
    filas = leer_csv_casaoasis(ruta)
    hash12 = calcular_hash_archivo(ruta)[:12]

    return _mapear_filas(filas, fecha_captura, fecha_exportacion, hash12)


def leer_y_procesar_casaoasis(
    ruta: str | Path,
    fecha_captura: str = FECHA_CAPTURA,
    fecha_exportacion: str = FECHA_EXPORTACION,
) -> list[AnuncioInmobiliario]:
    """Lee, mapea, anota la calidad y marca duplicados candidatos.

    Es la forma completa de procesar una exportación sin integrarla todavía
    con el almacenamiento. Las filas originales se pasan a la anotación para
    distinguir un valor ausente de uno no interpretable.
    """
    filas = leer_csv_casaoasis(ruta)
    hash12 = calcular_hash_archivo(ruta)[:12]
    anuncios = _mapear_filas(filas, fecha_captura, fecha_exportacion, hash12)

    return procesar_anuncios_casaoasis(
        anuncios,
        filas=filas,
        fecha_exportacion=fecha_exportacion,
    )


def guardar_captura_casaoasis(
    ruta_csv: str | Path,
    fecha_captura: str = FECHA_CAPTURA,
    fecha_exportacion: str = FECHA_EXPORTACION,
) -> str:
    """Lee un CSV de CasaOasis y guarda la captura en las carpetas externas.

    Sigue el flujo completo: leer el CSV, calcular el hash una sola vez,
    mapear, anotar la calidad, detectar duplicados candidatos y guardar los
    crudos y los procesados mediante ``guardar_captura_completa``.

    Las rutas de destino se derivan de ``CASASOASIS_DATA_DIR`` y nunca se
    escriben dentro del repositorio. La fecha de captura se pasa
    explícitamente; no se usa la fecha actual.

    Args:
        ruta_csv: ruta del CSV exportado de CasaOasis.
        fecha_captura: fecha de captura explícita, en formato ISO 8601.
        fecha_exportacion: fecha de la exportación, en formato ``YYYY-MM-DD``
            o ``YYYYMMDD``.

    Returns:
        El id_captura asignado por el almacenamiento.

    Raises:
        ValueError: si falta o no es válida la configuración de rutas, si la
            fecha de exportación no es real o si el almacenamiento rechaza
            los registros.
        FileNotFoundError: si el CSV no existe.
    """
    filas = leer_csv_casaoasis(ruta_csv)
    hash12 = calcular_hash_archivo(ruta_csv)[:12]
    ruta_crudo, ruta_procesado = resolver_rutas_captura_casaoasis()

    def mapear(dato, fecha_captura_mapeo):
        return mapear_anuncio_casaoasis(
            dato,
            fecha_captura=fecha_captura_mapeo,
            fecha_exportacion=fecha_exportacion,
            hash12=hash12,
        )

    def procesar(anuncios):
        return procesar_anuncios_casaoasis(
            anuncios,
            filas=filas,
            fecha_exportacion=fecha_exportacion,
        )

    id_captura = guardar_captura_completa(
        filas,
        ruta_crudo=ruta_crudo,
        ruta_procesado=ruta_procesado,
        mapear_func=mapear,
        procesar_func=procesar,
        prefijo_archivo=FUENTE,
        fuente=FUENTE,
        url_fuente=URL_FUENTE,
        fecha_captura=fecha_captura,
    )

    if id_captura is None:
        raise ValueError(
            "El almacenamiento rechazó la captura de CasaOasis porque algún "
            "registro tiene un precio ausente o no numérico. No se guardó nada."
        )

    return id_captura

