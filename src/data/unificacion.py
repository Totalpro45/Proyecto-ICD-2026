"""Unificación de capturas de anuncios de GAOS, Revolico y CasaOasis.

Combina los anuncios procesados de las fuentes indicadas en un solo archivo
JSON, conservando la procedencia de cada registro sin modificar las capturas
originales. Las tres fuentes son opcionales, pero debe indicarse al menos una.

Las capturas de CasaOasis y cualquier salida que las incluya son datos
privados y deben permanecer fuera del repositorio.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from data.almacenamiento_anuncios import (
    generar_id_captura,
    obtener_fecha_captura,
    _escribir_json_atomico,
)
from sources.revolico import _clasificar_tipo_inmueble, REVOLICO_URL


# Raíz del repositorio. Las capturas de CasaOasis y las salidas que las
# incluyen no pueden estar dentro.
RAIZ_REPOSITORIO = Path(__file__).resolve().parents[2]

# Fuentes que puede declarar el envoltorio de una captura. Las capturas
# históricas de Revolico se guardaron con ``fuente: "gaos"`` por un error
# anterior; se aceptan para no romper archivos válidos existentes.
FUENTES_ACEPTADAS = {
    "gaos": {"gaos"},
    "revolico": {"revolico", "gaos"},
    "casasoasis": {"casasoasis"},
}

# Orden en que se combinan las fuentes.
ORDEN_FUENTES = ("gaos", "revolico", "casasoasis")


def _esta_dentro_del_repositorio(ruta) -> bool:
    """Indica si una ruta ya normalizada está dentro del repositorio."""
    try:
        Path(ruta).relative_to(RAIZ_REPOSITORIO)
    except ValueError:
        return False
    return True


def _normalizar_ruta_casaoasis(ruta) -> tuple[Path, Path]:
    """Devuelve la ruta absoluta y su destino resuelto.

    La primera conserva el nombre original de la ruta, sin seguir enlaces
    simbólicos. Sirve para rechazar una salida cuyo propio nombre esté dentro
    del repositorio, aunque el enlace apunte fuera. La segunda sigue enlaces
    y sirve para detectar destinos que terminen dentro del repositorio.
    """
    try:
        ruta = Path(ruta).expanduser()
    except (OSError, RuntimeError) as exc:
        raise ValueError(
            "No se pudo expandir la ruta de CasaOasis de forma segura."
        ) from exc

    ruta_absoluta = Path(os.path.abspath(os.fspath(ruta)))

    try:
        ruta_resuelta = ruta.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError(
            "No se pudo resolver la ruta de CasaOasis de forma segura."
        ) from exc

    return ruta_absoluta, ruta_resuelta


def _validar_privacidad_casaoasis(ruta_entrada, ruta_salida) -> tuple[Path, Path]:
    """Comprueba la privacidad y devuelve las rutas normalizadas.

    Expande ``~`` y resuelve la entrada y la salida antes de compararlas.
    También comprueba la ruta absoluta sin resolver enlaces: así rechaza una
    salida cuyo nombre esté dentro del repositorio aunque el enlace final
    apunte fuera. No escribe nada.

    Returns:
        Una tupla ``(ruta_entrada, ruta_salida)`` ya normalizadas y resueltas,
        que deben usarse para leer y escribir.
    """
    entrada_absoluta, entrada_resuelta = _normalizar_ruta_casaoasis(
        ruta_entrada
    )
    if (
        _esta_dentro_del_repositorio(entrada_absoluta)
        or _esta_dentro_del_repositorio(entrada_resuelta)
    ):
        raise ValueError(
            "La captura procesada de CasaOasis debe estar fuera del "
            "repositorio."
        )

    if ruta_salida is None:
        raise ValueError(
            "Cuando se incluye CasaOasis, debe indicarse una ruta de salida "
            "fuera del repositorio."
        )

    salida_absoluta, salida_resuelta = _normalizar_ruta_casaoasis(
        ruta_salida
    )
    if (
        _esta_dentro_del_repositorio(salida_absoluta)
        or _esta_dentro_del_repositorio(salida_resuelta)
    ):
        raise ValueError(
            "La salida unificada que incluye CasaOasis no puede estar dentro "
            "del repositorio."
        )

    return entrada_resuelta, salida_resuelta


def _leer_procesado(ruta, fuente_esperada: str) -> dict:
    """Lee y valida un archivo procesado de una fuente.

    Comprueba que sea un objeto JSON con ``datos`` en forma de lista, que
    cada registro sea un diccionario con ``id_fuente`` y ``fecha_captura``
    válidos y que el envoltorio declare la fuente esperada. La presencia de
    esos dos campos distingue un procesado de un crudo.

    Args:
        ruta: ruta del archivo procesado.
        fuente_esperada: ``gaos``, ``revolico`` o ``casasoasis``.

    Returns:
        El contenido del archivo ya validado.

    Raises:
        ValueError: si el archivo no existe, no es un JSON válido o no tiene
            la estructura de un procesado de esa fuente.
    """
    ruta = Path(ruta)
    nombre = ruta.name

    try:
        with open(ruta, encoding="utf-8") as archivo:
            contenido = json.load(archivo)
    except FileNotFoundError:
        raise ValueError(
            f"No se encontró el archivo procesado de {fuente_esperada}: "
            f"{nombre}"
        ) from None
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(
            f"El archivo de {fuente_esperada} no es un JSON válido: {nombre}"
        ) from exc
    except OSError as exc:
        raise ValueError(
            f"No se pudo leer el archivo de {fuente_esperada}: {nombre}"
        ) from exc

    if not isinstance(contenido, dict):
        raise ValueError(
            f"El archivo de {fuente_esperada} no contiene un objeto JSON: "
            f"{nombre}"
        )

    fuente_declarada = contenido.get("fuente")
    aceptadas = FUENTES_ACEPTADAS[fuente_esperada]
    if not isinstance(fuente_declarada, str) or fuente_declarada not in aceptadas:
        raise ValueError(
            f"El archivo de {fuente_esperada} no declara la fuente esperada "
            f"({', '.join(sorted(aceptadas))}): {nombre}"
        )

    if "datos" not in contenido:
        raise ValueError(
            f"El archivo de {fuente_esperada} no contiene la clave 'datos': "
            f"{nombre}"
        )

    registros = contenido["datos"]
    if not isinstance(registros, list):
        raise ValueError(
            f"El campo 'datos' de {fuente_esperada} no es una lista: {nombre}"
        )

    for posicion, registro in enumerate(registros):
        if not isinstance(registro, dict):
            raise ValueError(
                f"El registro {posicion} de {fuente_esperada} no es un "
                f"objeto: {nombre}"
            )

        id_fuente = registro.get("id_fuente")
        if not isinstance(id_fuente, str) or not id_fuente.strip():
            raise ValueError(
                f"El registro {posicion} de {fuente_esperada} no tiene un "
                f"'id_fuente' válido; ¿se pasó un crudo en lugar de un "
                f"procesado?: {nombre}"
            )

        fecha_captura = registro.get("fecha_captura")
        if not isinstance(fecha_captura, str) or not fecha_captura.strip():
            raise ValueError(
                f"El registro {posicion} de {fuente_esperada} no tiene "
                f"'fecha_captura'; parece un crudo, no un procesado: {nombre}"
            )

    cantidad = contenido.get("cantidad")
    if cantidad is not None:
        if isinstance(cantidad, bool) or not isinstance(cantidad, int):
            raise ValueError(
                f"La 'cantidad' declarada en {fuente_esperada} no es un "
                f"entero: {nombre}"
            )
        if cantidad != len(registros):
            raise ValueError(
                f"La 'cantidad' declarada en {fuente_esperada} ({cantidad}) "
                f"no coincide con los registros ({len(registros)}): {nombre}"
            )

    return contenido


def _entrada_origen(fuente: str, ruta, datos: dict) -> dict:
    """Construye la entrada de ``capturas_origen`` de una fuente."""
    entrada = {
        "fuente": fuente,
        "id_captura": datos.get("id_captura"),
        "fecha_captura": datos.get("fecha_captura"),
        "archivo": Path(ruta).name,
        "cantidad": len(datos["datos"]),
    }

    if fuente == "revolico":
        entrada["url_fuente_correcta"] = REVOLICO_URL
        entrada["nota"] = (
            "En la captura histórica los metadatos decían GAOS; "
            "aquí se corrige a Revolico."
        )

    if fuente == "casasoasis":
        entrada["url_fuente"] = None

    return entrada


def unificar_capturas(
    ruta_gaos=None,
    ruta_revolico=None,
    ruta_salida=None,
    ruta_casaoasis=None,
) -> tuple[str, Path]:
    """Une los anuncios procesados de las fuentes indicadas en un JSON.

    Las tres fuentes son opcionales, pero debe indicarse al menos una. El
    orden de combinación es GAOS, Revolico y CasaOasis.

    Si se incluye CasaOasis, ``ruta_salida`` es obligatoria y tanto la
    captura como la salida deben estar fuera del repositorio. Las rutas se
    expanden y resuelven antes de leer o escribir. También se rechaza una
    salida cuyo nombre esté dentro del repositorio aunque un enlace final
    apunte fuera.

    Args:
        ruta_gaos: ruta al archivo procesado de GAOS (opcional).
        ruta_revolico: ruta al archivo procesado de Revolico (opcional).
        ruta_salida: ruta del archivo unificado. Si se omite y no se incluye
            CasaOasis, se usa ``data/processed/anuncios/``.
        ruta_casaoasis: ruta al archivo procesado de CasaOasis (opcional).
            Debe estar fuera del repositorio. Se expande ``~`` y se resuelve
            antes de leer.

    Returns:
        Tupla con el ``id_captura`` generado y la ruta del archivo guardado.

    Raises:
        ValueError: si no se indica ninguna fuente, si una captura no es un
            procesado válido o si se incumple la protección de CasaOasis.
    """
    rutas = {
        "gaos": ruta_gaos,
        "revolico": ruta_revolico,
        "casasoasis": ruta_casaoasis,
    }
    incluidas = [fuente for fuente in ORDEN_FUENTES if rutas[fuente] is not None]

    if not incluidas:
        raise ValueError(
            "Debe indicarse al menos una fuente: GAOS, Revolico o CasaOasis."
        )

    if ruta_casaoasis is not None:
        ruta_casaoasis, ruta_salida = _validar_privacidad_casaoasis(
            ruta_casaoasis, ruta_salida
        )
        rutas["casasoasis"] = ruta_casaoasis

    # Leer y validar todas las capturas antes de escribir nada.
    capturas = {
        fuente: _leer_procesado(rutas[fuente], fuente) for fuente in incluidas
    }

    todos_anuncios = []
    capturas_origen = []

    for fuente in incluidas:
        datos = capturas[fuente]
        anuncios = datos["datos"]

        for anuncio in anuncios:
            anuncio["fuente"] = fuente
            if fuente == "revolico":
                anuncio["tipo_inmueble"] = _clasificar_tipo_inmueble(
                    anuncio.get("titulo")
                )

        todos_anuncios.extend(anuncios)
        capturas_origen.append(_entrada_origen(fuente, rutas[fuente], datos))

    id_captura = generar_id_captura()
    fecha_captura = obtener_fecha_captura()

    envoltorio = {
        "id_captura": id_captura,
        "fecha_captura": fecha_captura,
        "fuente": "multifuente",
        "url_fuente": None,
        "capturas_origen": capturas_origen,
        "cantidad": len(todos_anuncios),
        "datos": todos_anuncios,
    }

    if ruta_salida is None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        ruta_salida = (
            Path("data/processed/anuncios")
            / f"unificado_procesado_{id_captura[:8]}_{timestamp}.json"
        )

    ruta_salida = Path(ruta_salida)
    ruta_salida.parent.mkdir(parents=True, exist_ok=True)

    _escribir_json_atomico(ruta_salida, envoltorio)

    return id_captura, ruta_salida
