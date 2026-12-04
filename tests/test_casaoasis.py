"""Pruebas del lector CSV y del mapeador de CasaOasis.

Todas las pruebas generan CSV sintéticos en directorios temporales. No se
utiliza ni se copia el archivo real de CasaOasis.
"""

import csv
import json
import sys
from dataclasses import replace

import pytest

sys.path.insert(0, "src")

import sources.casaoasis as casaoasis
from data.almacenamiento_anuncios import leer_captura
from data.normalization import normalizar_municipio, normalizar_municipio_canonico
from sources.casaoasis import (
    COLUMNAS_ESPERADAS,
    FECHA_CAPTURA,
    FECHA_EXPORTACION,
    anotar_calidad_casaoasis,
    calcular_hash_archivo,
    detectar_duplicados_casaoasis,
    guardar_captura_casaoasis,
    leer_anuncios_casaoasis,
    leer_csv_casaoasis,
    leer_y_procesar_casaoasis,
    mapear_anuncio_casaoasis,
    procesar_anuncios_casaoasis,
    resolver_rutas_captura_casaoasis,
)

CABECERA = list(COLUMNAS_ESPERADAS)


def _escribir_csv(ruta, filas, cabecera=None, encoding="utf-8-sig"):
    """Escribe un CSV sintético con la cabecera indicada."""
    cabecera = CABECERA if cabecera is None else cabecera
    with open(ruta, "w", encoding=encoding, newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(cabecera)
        escritor.writerows(filas)
    return ruta


def _fila(
    id_csv="1",
    operacion="venta",
    precio="50000",
    moneda="USD",
    area_m2="100",
    habitaciones="3",
    banos="2",
    tipo="Casa",
    municipio="Playa",
    barrio="Miramar",
    fecha_publicacion="2026-10-01",
):
    """Construye una fila con el orden de columnas del archivo."""
    return [
        id_csv,
        operacion,
        precio,
        moneda,
        area_m2,
        habitaciones,
        banos,
        tipo,
        municipio,
        barrio,
        fecha_publicacion,
    ]


# --- Lectura y estructura ---


def test_lectura_utf8_con_bom(tmp_path):
    """El BOM inicial no contamina la primera columna."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    filas = leer_csv_casaoasis(ruta)

    assert len(filas) == 1
    assert filas[0]["id"] == "1"
    assert filas[0]["tipo"] == "Casa"


def test_filas_leidas_no_contienen_hash(tmp_path):
    """Las filas contienen solo las 11 columnas originales del CSV."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    filas = leer_csv_casaoasis(ruta)

    assert len(filas) == 1
    assert len(filas[0]) == 11
    assert set(filas[0]) == set(COLUMNAS_ESPERADAS)
    assert "_hash12" not in filas[0]


def test_cabecera_valida(tmp_path):
    """Una cabecera completa se acepta."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    assert len(leer_csv_casaoasis(ruta)) == 1


def test_cabecera_a_falta_columna(tmp_path):
    """Si falta una columna esperada, se lanza un error claro."""
    cabecera = [columna for columna in CABECERA if columna != "barrio"]
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [[valor for valor in _fila()[:9]]],
        cabecera=cabecera,
    )

    with pytest.raises(ValueError, match="Faltan"):
        leer_csv_casaoasis(ruta)


def test_cabecera_con_columna_extra(tmp_path):
    """Si sobra una columna, se lanza un error claro."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [_fila() + ["extra"]],
        cabecera=CABECERA + ["extra"],
    )

    with pytest.raises(ValueError, match="Sobran"):
        leer_csv_casaoasis(ruta)


def test_cabecera_duplicada(tmp_path):
    """Una cabecera con columnas duplicadas se rechaza."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [_fila()],
        cabecera=CABECERA + ["id"],
    )

    with pytest.raises(ValueError, match="duplicadas"):
        leer_csv_casaoasis(ruta)


def test_archivo_inexistente(tmp_path):
    """Un archivo inexistente produce FileNotFoundError."""
    with pytest.raises(FileNotFoundError, match="No se encontró"):
        leer_csv_casaoasis(tmp_path / "no_existe.csv")


def test_fila_corta_lanza_error(tmp_path):
    """Una fila con menos columnas no se descarta en silencio."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()[:10]])

    with pytest.raises(ValueError, match="menos columnas"):
        leer_csv_casaoasis(ruta)


def test_fila_larga_lanza_error(tmp_path):
    """Una fila con más columnas no se descarta en silencio."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila() + ["extra"]])

    with pytest.raises(ValueError, match="más columnas"):
        leer_csv_casaoasis(ruta)


# --- Identificador y hash ---


def test_identificador_reproducible(tmp_path):
    """El mismo archivo produce los mismos identificadores."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(), _fila(id_csv="2")])

    ids_1 = [anuncio.id_fuente for anuncio in leer_anuncios_casaoasis(ruta)]
    ids_2 = [anuncio.id_fuente for anuncio in leer_anuncios_casaoasis(ruta)]

    assert ids_1 == ids_2
    assert len(ids_1) == 2


def test_hash_cambia_cuando_cambia_el_archivo(tmp_path):
    """Un cambio de contenido cambia el prefijo hash del identificador."""
    ruta_a = _escribir_csv(tmp_path / "a.csv", [_fila(precio="50000")])
    ruta_b = _escribir_csv(tmp_path / "b.csv", [_fila(precio="50001")])

    hash_a = calcular_hash_archivo(ruta_a)
    hash_b = calcular_hash_archivo(ruta_b)

    assert hash_a != hash_b

    id_a = leer_anuncios_casaoasis(ruta_a)[0].id_fuente
    id_b = leer_anuncios_casaoasis(ruta_b)[0].id_fuente

    assert id_a.split(":")[1] != id_b.split(":")[1]


def test_formato_identificador(tmp_path):
    """El identificador tiene el formato acordado y no colisiona con otras fuentes."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(id_csv="42")])

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    partes = anuncio.id_fuente.split(":")
    assert partes[0] == "casasoasis"
    assert partes[1].startswith(FECHA_EXPORTACION.replace("-", "") + "-")
    assert len(partes[1].split("-")[1]) == 12
    assert partes[2] == "42"
    assert not anuncio.id_fuente.startswith("gaos:")
    assert not anuncio.id_fuente.startswith("revolico:")


def test_mapear_sin_hash_lanza_error():
    """El mapeador exige el hash del archivo para construir el identificador."""
    with pytest.raises(ValueError, match="hash"):
        mapear_anuncio_casaoasis({"id": "1"})


def test_hash_se_calcula_una_sola_vez_por_archivo(tmp_path, monkeypatch):
    """En el flujo normal, el hash del archivo se calcula una sola vez."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(), _fila(id_csv="2")])

    llamadas = []
    original = casaoasis.calcular_hash_archivo

    def contador(ruta_archivo):
        llamadas.append(ruta_archivo)
        return original(ruta_archivo)

    monkeypatch.setattr(casaoasis, "calcular_hash_archivo", contador)

    anuncios = casaoasis.leer_anuncios_casaoasis(ruta)

    assert len(anuncios) == 2
    assert len(llamadas) == 1


def test_cambiar_fecha_captura_no_cambia_identificador(tmp_path):
    """La fecha de captura no interviene en el identificador."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    id_a = leer_anuncios_casaoasis(ruta, fecha_captura="2026-11-08")[0].id_fuente
    id_b = leer_anuncios_casaoasis(ruta, fecha_captura="2025-01-01")[0].id_fuente

    assert id_a == id_b


def test_cambiar_fecha_exportacion_cambia_identificador(tmp_path):
    """La fecha de exportación sí interviene en el identificador."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    id_a = leer_anuncios_casaoasis(
        ruta, fecha_exportacion="2026-11-08"
    )[0].id_fuente
    id_b = leer_anuncios_casaoasis(
        ruta, fecha_exportacion="2026-11-09"
    )[0].id_fuente

    assert id_a != id_b
    assert id_a.split(":")[1].startswith("20261108-")
    assert id_b.split(":")[1].startswith("20261109-")


def test_fecha_captura_personalizada_llega_al_modelo(tmp_path):
    """La fecha de captura se registra en el anuncio aunque cambie el ID no."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    anuncio = leer_anuncios_casaoasis(ruta, fecha_captura="2026-12-01")[0]

    assert anuncio.fecha_captura == "2026-12-01"


def test_filas_originales_no_se_modifican_al_mapear(tmp_path):
    """El mapeo no altera las filas leídas ni añade columnas."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(area_m2="")])

    filas = leer_csv_casaoasis(ruta)
    copia = [dict(fila) for fila in filas]
    hash12 = calcular_hash_archivo(ruta)[:12]

    mapear_anuncio_casaoasis(filas[0], hash12=hash12)

    assert filas == copia
    assert len(filas[0]) == 11
    assert set(filas[0]) == set(COLUMNAS_ESPERADAS)


def test_mapear_con_hash_y_fechas_explicitas():
    """El identificador usa la fecha de exportación y el hash recibidos."""
    fila = {columna: "" for columna in COLUMNAS_ESPERADAS}
    fila.update(
        {
            "id": "7",
            "operacion": "venta",
            "precio": "1000",
            "moneda": "USD",
            "tipo": "Casa",
            "municipio": "Playa",
        }
    )

    anuncio = mapear_anuncio_casaoasis(
        fila,
        fecha_captura="2026-11-08",
        fecha_exportacion="2026-11-08",
        hash12="abcdef123456",
    )

    assert anuncio.id_fuente == "casasoasis:20261108-abcdef123456:7"


def test_fecha_exportacion_invalida_lanza_error():
    """Una fecha de exportación con formato o calendario inválido se rechaza."""
    for invalida in ("2026/11/08", "2026-13-45", "no-es-fecha"):
        with pytest.raises(ValueError, match="fecha_exportacion"):
            mapear_anuncio_casaoasis(
                {"id": "1"},
                hash12="abcdef123456",
                fecha_exportacion=invalida,
            )


# --- Mapeo de tipos ---


@pytest.mark.parametrize(
    "tipo_original,tipo_esperado",
    [
        ("Apartamento", "apartamento"),
        ("Casa", "casa"),
        ("Casa Independiente", "casa"),
        ("Biplanta", "casa"),
        ("Colonial", "casa"),
        ("Casa de Campo", "casa"),
        ("Chalet", "casa"),
        ("Terreno", "solar"),
        ("Local", "otro"),
    ],
)
def test_tipos_originales_y_normalizados(tmp_path, tipo_original, tipo_esperado):
    """Los nueve tipos aprobados se mapean correctamente y conservan el original."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(tipo=tipo_original)])

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.tipo_inmueble == tipo_esperado
    assert anuncio.tipo_inmueble_original == tipo_original
    assert anuncio.estado_parseo == "ok"


def test_tipo_desconocido_no_se_asigna_arbitrariamente(tmp_path):
    """Un tipo desconocido deja tipo_inmueble=None, conserva el original y la fila."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(tipo="Palacio")])

    anuncios = leer_anuncios_casaoasis(ruta)

    assert len(anuncios) == 1
    assert anuncios[0].tipo_inmueble is None
    assert anuncios[0].tipo_inmueble_original == "Palacio"
    assert anuncios[0].estado_parseo == "parcial"


def test_terrenos_y_locales_se_conservan_como_no_residenciales(tmp_path):
    """Terrenos y locales no se descartan ni se clasifican como viviendas."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [_fila(id_csv="1", tipo="Terreno"), _fila(id_csv="2", tipo="Local")],
    )

    anuncios = leer_anuncios_casaoasis(ruta)

    assert len(anuncios) == 2
    assert anuncios[0].tipo_inmueble == "solar"
    assert anuncios[1].tipo_inmueble == "otro"
    assert anuncios[0].tipo_inmueble not in ("casa", "apartamento")
    assert anuncios[1].tipo_inmueble not in ("casa", "apartamento")


# --- Precio, moneda y campos opcionales ---


def test_precio_y_moneda_originales(tmp_path):
    """El precio y la moneda se conservan sin conversión."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(precio="87500", moneda="USD")]
    )

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.precio == 87500.0
    assert anuncio.moneda == "USD"
    assert anuncio.precio_usd is None


def test_eur_no_se_convierte(tmp_path):
    """Un precio en EUR se conserva como EUR, sin conversión a USD."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(precio="12000", moneda="EUR")]
    )

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.precio == 12000.0
    assert anuncio.moneda == "EUR"
    assert anuncio.precio_usd is None
    assert anuncio.tasa_conversion_usd is None
    assert anuncio.tasa_fecha is None
    assert anuncio.tasa_fuente is None
    assert anuncio.tasa_id is None


def test_url_none_y_fecha_captura_exacta(tmp_path):
    """Los anuncios no tienen URL y la fecha de captura es solo el día."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.url is None
    assert anuncio.fecha_captura == "2026-11-08"
    assert anuncio.fecha_captura == FECHA_CAPTURA
    assert "T" not in anuncio.fecha_captura


def test_area_ausente_y_tipo_area_none(tmp_path):
    """Un área vacía queda como None y nunca se inventa el tipo de área."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(area_m2="")])

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.area_m2 is None
    assert anuncio.tipo_area is None
    assert anuncio.precio_m2_usd is None


def test_habitaciones_y_banos_cero_se_conservan(tmp_path):
    """El cero es un valor válido y no se convierte en ausente."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(habitaciones="0", banos="0")]
    )

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.habitaciones == 0
    assert anuncio.banos == 0


def test_campos_opcionales_ausentes_quedan_en_none(tmp_path):
    """Los campos opcionales vacíos quedan como None."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [
            _fila(
                area_m2="",
                habitaciones="",
                banos="",
                barrio="",
                fecha_publicacion="",
            )
        ],
    )

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.area_m2 is None
    assert anuncio.habitaciones is None
    assert anuncio.banos is None
    assert anuncio.reparto is None
    assert anuncio.fecha_publicacion is None


def test_fecha_publicacion_y_operacion_se_normalizan(tmp_path):
    """La operación se normaliza y la fecha de publicación se conserva."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [_fila(operacion="Venta", fecha_publicacion="2026-10-01")],
    )

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.tipo_operacion == "venta"
    assert anuncio.fecha_publicacion == "2026-10-01"


# --- Municipios ---


@pytest.mark.parametrize(
    "valor_csv,municipio_esperado",
    [
        ("Playa", "Playa"),
        ("Plaza de la Revolución", "Plaza de la Revolución"),
        ("Centro Habana", "Centro Habana"),
        ("Habana Vieja", "Habana Vieja"),
        ("Regla", "Regla"),
        ("Habana del Este", "La Habana del Este"),
        ("Guanabacoa", "Guanabacoa"),
        ("San Miguel del Padrón", "San Miguel del Padrón"),
        ("Diez de Octubre", "Diez de Octubre"),
        ("Cerro", "Cerro"),
        ("Marianao", "Marianao"),
        ("La Lisa", "La Lisa"),
        ("Boyeros", "Boyeros"),
        ("Arroyo Naranjo", "Arroyo Naranjo"),
        ("Cotorro", "Cotorro"),
    ],
)
def test_normalizacion_de_los_15_municipios(
    tmp_path, valor_csv, municipio_esperado
):
    """Los 15 municipios del CSV se resuelven al nombre canónico."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(municipio=valor_csv)]
    )

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.municipio == municipio_esperado


def test_alias_habana_del_este(tmp_path):
    """El alias `Habana del Este` se resuelve a `La Habana del Este`."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(municipio="  habana   del  este  ")]
    )

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.municipio == "La Habana del Este"


def test_municipio_desconocido_devuelve_none(tmp_path):
    """Un municipio fuera de La Habana no se adivina."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(municipio="Matanzas")])

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.municipio is None


def test_barrio_vacio_y_unspecified(tmp_path):
    """El barrio vacío o `unspecified` se convierte en None."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [
            _fila(id_csv="1", barrio=""),
            _fila(id_csv="2", barrio="unspecified"),
            _fila(id_csv="3", barrio="  UNSPECIFIED  "),
        ],
    )

    anuncios = leer_anuncios_casaoasis(ruta)

    assert [anuncio.reparto for anuncio in anuncios] == [None, None, None]


def test_barrio_se_conserva_como_reparto(tmp_path):
    """El barrio se asigna al campo territorial `reparto`."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(barrio="Vedado")])

    anuncio = leer_anuncios_casaoasis(ruta)[0]

    assert anuncio.reparto == "Vedado"
    assert anuncio.municipio == "Playa"


def test_normalizar_municipio_canonico_no_altera_normalizar_municipio():
    """La función nueva no cambia el comportamiento de la existente."""
    assert normalizar_municipio("  Plaza de la Revolución  ") == "Plaza De La Revolución"
    assert normalizar_municipio_canonico("  Plaza de la Revolución  ") == "Plaza de la Revolución"


def test_normalizar_municipio_canonico_sin_tildes_y_mayusculas():
    """La comparación ignora mayúsculas y tildes."""
    assert normalizar_municipio_canonico("PLAZA DE LA REVOLUCION") == "Plaza de la Revolución"
    assert normalizar_municipio_canonico("san miguel del padron") == "San Miguel del Padrón"
    assert normalizar_municipio_canonico("  ") is None
    assert normalizar_municipio_canonico(None) is None
    assert normalizar_municipio_canonico("Matanzas") is None


# --- Duplicados candidatos ---


def _procesar(tmp_path, filas, **kwargs):
    """Escribe un CSV sintético y devuelve los anuncios procesados."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", filas)
    return leer_y_procesar_casaoasis(ruta, **kwargs)


def _grupo(anuncio):
    """Devuelve la etiqueta de grupo o None."""
    return anuncio.duplicado_grupo


def test_duplicados_exactos(tmp_path):
    """Dos filas idénticas en los campos comparables forman un grupo exacto."""
    anuncios = _procesar(
        tmp_path,
        [_fila(id_csv="1"), _fila(id_csv="2")],
    )

    assert len(anuncios) == 2
    assert all(anuncio.es_posible_duplicado for anuncio in anuncios)
    assert _grupo(anuncios[0]) == _grupo(anuncios[1])
    assert _grupo(anuncios[0]).startswith("casasoasis-dup-exacto-")


def test_duplicados_ignoran_el_id_correlativo_y_el_hash(tmp_path):
    """Dos filas iguales de archivos distintos se agrupan pese al id y el hash."""
    ruta_a = _escribir_csv(tmp_path / "a.csv", [_fila(id_csv="1")])
    ruta_b = _escribir_csv(tmp_path / "b.csv", [_fila(id_csv="99")])

    anuncios = leer_anuncios_casaoasis(ruta_a) + leer_anuncios_casaoasis(ruta_b)
    resultado = detectar_duplicados_casaoasis(anuncios)

    assert anuncios[0].id_fuente != anuncios[1].id_fuente
    assert resultado[0].duplicado_grupo == resultado[1].duplicado_grupo
    assert resultado[0].duplicado_grupo.startswith("casasoasis-dup-exacto-")


def test_duplicados_posibles(tmp_path):
    """Una coincidencia específica sin todos los campos forma un candidato."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", habitaciones="3", banos="2", area_m2="100"),
            _fila(id_csv="2", habitaciones="4", banos="2", area_m2="100"),
        ],
    )

    assert all(anuncio.es_posible_duplicado for anuncio in anuncios)
    assert _grupo(anuncios[0]) == _grupo(anuncios[1])
    assert _grupo(anuncios[0]).startswith("casasoasis-dup-posible-")


def test_registros_parecidos_no_se_agrupan(tmp_path):
    """Mismo precio y municipio, pero distinto barrio, no son candidatos."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", barrio="Miramar"),
            _fila(id_csv="2", barrio="Vedado"),
        ],
    )

    assert not any(anuncio.es_posible_duplicado for anuncio in anuncios)
    assert all(_grupo(anuncio) is None for anuncio in anuncios)


def test_mismo_barrio_con_areas_distintas_no_se_agrupa(tmp_path):
    """Un área muy distinta impide proponer el mismo inmueble."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", area_m2="60"),
            _fila(id_csv="2", area_m2="600"),
        ],
    )

    assert not any(anuncio.es_posible_duplicado for anuncio in anuncios)
    assert all(_grupo(anuncio) is None for anuncio in anuncios)


def test_informacion_insuficiente_no_se_marca(tmp_path):
    """Sin barrio ni área no hay evidencia suficiente para proponer un grupo."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", habitaciones="2", barrio="", area_m2=""),
            _fila(id_csv="2", habitaciones="3", barrio="", area_m2=""),
        ],
    )

    assert not any(anuncio.es_posible_duplicado for anuncio in anuncios)
    assert all(_grupo(anuncio) is None for anuncio in anuncios)


def test_grupo_candidato_de_tres(tmp_path):
    """Tres registros iguales comparten la misma etiqueta de grupo."""
    anuncios = _procesar(
        tmp_path,
        [_fila(id_csv="1"), _fila(id_csv="2"), _fila(id_csv="3")],
    )

    grupos = {_grupo(anuncio) for anuncio in anuncios}
    assert len(grupos) == 1
    assert None not in grupos
    assert grupos.pop().startswith("casasoasis-dup-exacto-")


def test_tercer_registro_parecido_se_marca_como_posible(tmp_path):
    """Un registro cercano a un grupo exacto recibe su propia etiqueta posible."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", habitaciones="3"),
            _fila(id_csv="2", habitaciones="3"),
            _fila(id_csv="3", habitaciones="4"),
        ],
    )

    assert _grupo(anuncios[0]).startswith("casasoasis-dup-exacto-")
    assert _grupo(anuncios[1]).startswith("casasoasis-dup-exacto-")
    assert _grupo(anuncios[2]).startswith("casasoasis-dup-posible-")


def test_deteccion_de_duplicados_reproducible(tmp_path):
    """La misma entrada produce las mismas etiquetas en cada ejecución."""
    filas = [_fila(id_csv="1"), _fila(id_csv="2"), _fila(id_csv="3", area_m2="120")]
    anuncios = _procesar(tmp_path, filas)

    primera = [(_grupo(anuncio), anuncio.es_posible_duplicado) for anuncio in anuncios]
    segunda = [
        (_grupo(anuncio), anuncio.es_posible_duplicado)
        for anuncio in detectar_duplicados_casaoasis(anuncios)
    ]

    assert primera == segunda


def test_duplicados_conservan_todos_los_anuncios(tmp_path):
    """La detección no elimina, fusiona ni reordena anuncios."""
    anuncios = _procesar(
        tmp_path,
        [_fila(id_csv="1"), _fila(id_csv="2"), _fila(id_csv="3", precio="90000")],
    )

    assert len(anuncios) == 3
    assert [anuncio.id_fuente.split(":")[-1] for anuncio in anuncios] == [
        "1",
        "2",
        "3",
    ]
    assert anuncios[0].precio == anuncios[1].precio == 50000.0
    assert anuncios[2].precio == 90000.0


def test_deteccion_no_modifica_los_anuncios_originales(tmp_path):
    """El mapeo y la detección trabajan sobre copias."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(id_csv="1"), _fila(id_csv="2")]
    )
    originales = leer_anuncios_casaoasis(ruta)

    resultado = detectar_duplicados_casaoasis(originales)

    assert all(not anuncio.es_posible_duplicado for anuncio in originales)
    assert all(anuncio.duplicado_grupo is None for anuncio in originales)
    assert all(anuncio.es_posible_duplicado for anuncio in resultado)
    assert resultado is not originales


# --- Calidad de los datos ---


def test_precio_no_interpretable(tmp_path):
    """Un precio no numérico se anota y deja el campo como None."""
    anuncio = _procesar(tmp_path, [_fila(precio="no disponible")])[0]

    assert anuncio.precio is None
    assert anuncio.estado_parseo == "parcial"
    assert "Precio no interpretable" in anuncio.notas_calidad


def test_precio_cero_o_negativo(tmp_path):
    """Un precio no positivo se anota sin corregirse."""
    anuncios = _procesar(
        tmp_path,
        [_fila(id_csv="1", precio="0"), _fila(id_csv="2", precio="-100")],
    )

    assert [anuncio.precio for anuncio in anuncios] == [0.0, -100.0]
    assert all("Precio no positivo" in anuncio.notas_calidad for anuncio in anuncios)


def test_area_no_interpretable(tmp_path):
    """Un área no numérica se anota y deja el campo como None."""
    anuncio = _procesar(tmp_path, [_fila(area_m2="cien")])[0]

    assert anuncio.area_m2 is None
    assert anuncio.estado_parseo == "parcial"
    assert "Área no interpretable" in anuncio.notas_calidad


def test_area_cero_o_negativa(tmp_path):
    """Un área no positiva se anota sin inventar un valor."""
    anuncios = _procesar(
        tmp_path,
        [_fila(id_csv="1", area_m2="0"), _fila(id_csv="2", area_m2="-10")],
    )

    assert [anuncio.area_m2 for anuncio in anuncios] == [0.0, -10.0]
    assert all("Área no positiva" in anuncio.notas_calidad for anuncio in anuncios)


def test_habitaciones_y_banos_negativos(tmp_path):
    """Los valores negativos se conservan y se anotan."""
    anuncio = _procesar(
        tmp_path, [_fila(habitaciones="-1", banos="-2")]
    )[0]

    assert anuncio.habitaciones == -1
    assert anuncio.banos == -2
    assert "Habitaciones negativas" in anuncio.notas_calidad
    assert "Baños negativos" in anuncio.notas_calidad


def test_ceros_en_habitaciones_y_banos_se_anotan_sin_error(tmp_path):
    """El cero no es un error de parseo: se conserva y se anota como contexto."""
    anuncio = _procesar(tmp_path, [_fila(habitaciones="0", banos="0")])[0]

    assert anuncio.habitaciones == 0
    assert anuncio.banos == 0
    assert anuncio.estado_parseo == "ok"
    assert "Habitaciones iguales a cero" in anuncio.notas_calidad
    assert "Baños iguales a cero" in anuncio.notas_calidad


def test_municipio_desconocido(tmp_path):
    """Un municipio no reconocido se anota y no se sustituye."""
    anuncio = _procesar(tmp_path, [_fila(municipio="Matanzas")])[0]

    assert anuncio.municipio is None
    assert anuncio.estado_parseo == "parcial"
    assert "Municipio desconocido: Matanzas" in anuncio.notas_calidad


def test_barrio_ausente_no_es_error_de_parseo(tmp_path):
    """La ausencia de barrio es una anomalía contextual, no un parseo parcial."""
    anuncio = _procesar(tmp_path, [_fila(barrio="")])[0]

    assert anuncio.reparto is None
    assert anuncio.estado_parseo == "ok"
    assert "Barrio ausente" in anuncio.notas_calidad


def test_tipo_original_desconocido(tmp_path):
    """Un tipo no reconocido se anota y deja tipo_inmueble como None."""
    anuncio = _procesar(tmp_path, [_fila(tipo="Palacio")])[0]

    assert anuncio.tipo_inmueble is None
    assert anuncio.tipo_inmueble_original == "Palacio"
    assert anuncio.estado_parseo == "parcial"
    assert "Tipo original desconocido: Palacio" in anuncio.notas_calidad


def test_terrenos_y_locales_se_identifican_como_no_residenciales(tmp_path):
    """Terrenos y locales se conservan y se marcan como no residenciales."""
    anuncios = _procesar(
        tmp_path,
        [_fila(id_csv="1", tipo="Terreno"), _fila(id_csv="2", tipo="Local")],
    )

    assert anuncios[0].tipo_inmueble == "solar"
    assert anuncios[1].tipo_inmueble == "otro"
    assert "no residencial" in anuncios[0].notas_calidad
    assert "terreno (solar)" in anuncios[0].notas_calidad
    assert "no residencial" in anuncios[1].notas_calidad
    assert "local (otro)" in anuncios[1].notas_calidad
    assert all(anuncio.estado_parseo == "ok" for anuncio in anuncios)


def test_fecha_ausente_o_invalida(tmp_path):
    """La fecha ausente es contextual; la no interpretable es parcial."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", fecha_publicacion=""),
            _fila(id_csv="2", fecha_publicacion="no-es-fecha"),
        ],
    )

    assert anuncios[0].fecha_publicacion is None
    assert anuncios[0].estado_parseo == "ok"
    assert "Fecha de publicación ausente" in anuncios[0].notas_calidad

    assert anuncios[1].fecha_publicacion is None
    assert anuncios[1].estado_parseo == "parcial"
    assert "Fecha de publicación no interpretable" in anuncios[1].notas_calidad


def test_fecha_posterior_a_la_exportacion(tmp_path):
    """Una fecha futura respecto a la exportación se anota sin corregirse."""
    anuncio = _procesar(
        tmp_path, [_fila(fecha_publicacion="2026-12-01")]
    )[0]

    assert anuncio.fecha_publicacion == "2026-12-01"
    assert anuncio.estado_parseo == "ok"
    assert "posterior a la exportación" in anuncio.notas_calidad


def test_moneda_ausente_o_desconocida(tmp_path):
    """La moneda ausente es contextual; la desconocida es parcial."""
    anuncios = _procesar(
        tmp_path,
        [_fila(id_csv="1", moneda=""), _fila(id_csv="2", moneda="XYZ")],
    )

    assert anuncios[0].moneda is None
    assert anuncios[0].estado_parseo == "ok"
    assert "Moneda ausente" in anuncios[0].notas_calidad

    assert anuncios[1].moneda is None
    assert anuncios[1].estado_parseo == "parcial"
    assert "Moneda desconocida: XYZ" in anuncios[1].notas_calidad


def test_anomalia_contextual_frente_a_error_de_parseo(tmp_path):
    """Barrio ausente y terreno no son errores; el tipo desconocido sí."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", barrio="", tipo="Terreno"),
            _fila(id_csv="2", tipo="Palacio"),
        ],
    )

    assert anuncios[0].estado_parseo == "ok"
    assert anuncios[1].estado_parseo == "parcial"


def test_anotar_calidad_conserva_los_datos(tmp_path):
    """La anotación no modifica precios, monedas, áreas, tipos ni municipios."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [_fila(precio="0", area_m2="cien", habitaciones="-1", moneda="XYZ")],
    )
    filas = leer_csv_casaoasis(ruta)
    anuncios = leer_anuncios_casaoasis(ruta)
    campos = (
        "fuente",
        "id_fuente",
        "precio",
        "moneda",
        "area_m2",
        "habitaciones",
        "banos",
        "municipio",
        "reparto",
        "tipo_inmueble",
        "tipo_inmueble_original",
        "fecha_publicacion",
    )
    antes = [tuple(getattr(anuncio, campo) for campo in campos) for anuncio in anuncios]

    anotados = anotar_calidad_casaoasis(anuncios, filas=filas)

    assert [
        tuple(getattr(anuncio, campo) for campo in campos) for anuncio in anuncios
    ] == antes
    assert [
        tuple(getattr(anuncio, campo) for campo in campos) for anuncio in anotados
    ] == antes
    assert anotados[0].precio == 0.0
    assert anotados[0].area_m2 is None
    assert anotados[0].moneda is None


def test_anotar_calidad_sin_filas(tmp_path):
    """La anotación funciona sin las filas originales."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(barrio="")])
    anuncios = leer_anuncios_casaoasis(ruta)

    anotados = anotar_calidad_casaoasis(anuncios)

    assert "Barrio ausente" in anotados[0].notas_calidad


def test_anotar_calidad_exige_longitudes_iguales(tmp_path):
    """Si las filas no corresponden a los anuncios, se lanza un error."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])
    anuncios = leer_anuncios_casaoasis(ruta)

    with pytest.raises(ValueError, match="misma longitud"):
        anotar_calidad_casaoasis(anuncios, filas=[])


def test_anotar_calidad_conserva_notas_previas(tmp_path):
    """Las notas existentes se conservan y las nuevas se añaden."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(barrio="")])
    anuncios = leer_anuncios_casaoasis(ruta)
    anuncios[0] = replace(anuncios[0], notas_calidad="Nota previa")

    anotados = anotar_calidad_casaoasis(anuncios)

    assert anotados[0].notas_calidad.startswith("Nota previa; ")
    assert "Barrio ausente" in anotados[0].notas_calidad


def test_procesar_anuncios_anota_y_detecta_en_una_llamada(tmp_path):
    """El flujo completo anota la calidad y marca duplicados."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [_fila(id_csv="1", barrio=""), _fila(id_csv="2", barrio="")],
    )
    filas = leer_csv_casaoasis(ruta)
    anuncios = leer_anuncios_casaoasis(ruta)

    procesados = procesar_anuncios_casaoasis(anuncios, filas=filas)

    assert len(procesados) == 2
    assert all("Barrio ausente" in anuncio.notas_calidad for anuncio in procesados)
    assert all(anuncio.es_posible_duplicado for anuncio in procesados)
    assert procesados[0].duplicado_grupo == procesados[1].duplicado_grupo


# --- B41.1: evidencia mínima en duplicados exactos ---


def test_sin_area_barrio_ni_fecha_no_es_duplicado_exacto(tmp_path):
    """La coincidencia de campos ausentes no basta para un duplicado exacto."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(
                id_csv="1",
                precio="30000",
                barrio="",
                area_m2="",
                fecha_publicacion="",
            ),
            _fila(
                id_csv="2",
                precio="30000",
                barrio="",
                area_m2="",
                fecha_publicacion="",
            ),
        ],
    )

    assert not any(anuncio.es_posible_duplicado for anuncio in anuncios)
    assert all(anuncio.duplicado_grupo is None for anuncio in anuncios)


def test_evidencia_suficiente_permite_duplicado_exacto(tmp_path):
    """Barrio y área presentes y coincidentes sí justifican un grupo exacto."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(
                id_csv="1",
                barrio="Vedado",
                area_m2="100",
                habitaciones="",
                banos="",
                fecha_publicacion="",
            ),
            _fila(
                id_csv="2",
                barrio="Vedado",
                area_m2="100",
                habitaciones="",
                banos="",
                fecha_publicacion="",
            ),
        ],
    )

    assert all(anuncio.es_posible_duplicado for anuncio in anuncios)
    assert anuncios[0].duplicado_grupo == anuncios[1].duplicado_grupo
    assert anuncios[0].duplicado_grupo.startswith("casasoasis-dup-exacto-")


def test_falta_de_informacion_reduce_la_evidencia(tmp_path):
    """Con solo barrio no se agrupa; al añadir área aparece el grupo exacto."""
    sin_area = _procesar(
        tmp_path,
        [
            _fila(
                id_csv="1",
                barrio="Vedado",
                area_m2="",
                habitaciones="",
                banos="",
                fecha_publicacion="",
            ),
            _fila(
                id_csv="2",
                barrio="Vedado",
                area_m2="",
                habitaciones="",
                banos="",
                fecha_publicacion="",
            ),
        ],
    )

    assert not any(anuncio.es_posible_duplicado for anuncio in sin_area)

    con_area = _procesar(
        tmp_path,
        [
            _fila(
                id_csv="1",
                barrio="Vedado",
                area_m2="100",
                habitaciones="",
                banos="",
                fecha_publicacion="",
            ),
            _fila(
                id_csv="2",
                barrio="Vedado",
                area_m2="100",
                habitaciones="",
                banos="",
                fecha_publicacion="",
            ),
        ],
    )

    assert all(anuncio.es_posible_duplicado for anuncio in con_area)
    assert con_area[0].duplicado_grupo == con_area[1].duplicado_grupo


def test_areas_distintas_sin_barrio_impiden_agrupar(tmp_path):
    """Si ambas áreas están disponibles y difieren, no se propone el grupo."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", barrio="", area_m2="100"),
            _fila(id_csv="2", barrio="", area_m2="120"),
        ],
    )

    assert not any(anuncio.es_posible_duplicado for anuncio in anuncios)
    assert all(anuncio.duplicado_grupo is None for anuncio in anuncios)


def test_cada_anuncio_pertenece_a_un_solo_grupo(tmp_path):
    """Cada anuncio recibe como máximo una etiqueta de grupo."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", precio="50000"),
            _fila(id_csv="2", precio="50000"),
            _fila(id_csv="3", precio="70000"),
            _fila(id_csv="4", precio="70000"),
            _fila(id_csv="5", precio="50000", habitaciones="4"),
        ],
    )

    etiquetas = [anuncio.duplicado_grupo for anuncio in anuncios]

    assert all(etiqueta is not None for etiqueta in etiquetas)
    assert etiquetas[0] == etiquetas[1]
    assert etiquetas[2] == etiquetas[3]
    assert etiquetas[0] != etiquetas[2]
    assert etiquetas[4].startswith("casasoasis-dup-posible-")
    assert len(set(etiquetas)) == 3


def test_numeracion_de_grupos_sigue_el_orden_de_aparicion(tmp_path):
    """La numeración depende del orden de aparición, no del diccionario interno."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", precio="50000"),
            _fila(id_csv="2", precio="50000"),
            _fila(id_csv="3", precio="70000"),
            _fila(id_csv="4", precio="70000"),
        ],
    )

    assert anuncios[0].duplicado_grupo.endswith("-001")
    assert anuncios[2].duplicado_grupo.endswith("-002")


# --- B41.1: idempotencia de las anotaciones ---


def test_anotar_calidad_es_idempotente(tmp_path):
    """La segunda ejecución conserva exactamente las mismas notas."""
    ruta = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(barrio="", area_m2="cien")]
    )
    filas = leer_csv_casaoasis(ruta)
    anuncios = leer_anuncios_casaoasis(ruta)
    original = replace(anuncios[0])

    primera = anotar_calidad_casaoasis(anuncios, filas=filas)
    copia_primera = replace(primera[0])
    segunda = anotar_calidad_casaoasis(primera, filas=filas)

    assert segunda[0].notas_calidad == primera[0].notas_calidad
    assert segunda[0].estado_parseo == primera[0].estado_parseo
    assert segunda[0].notas_calidad.count("Área no interpretable") == 1
    assert segunda[0].notas_calidad.count("Barrio ausente") == 1
    assert anuncios[0] == original
    assert primera[0] == copia_primera
    assert primera[0] is not anuncios[0]
    assert segunda[0] is not primera[0]


def test_idempotencia_conserva_notas_previas(tmp_path):
    """Las notas previas se conservan y no se duplican al repetir."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(barrio="")])
    anuncios = leer_anuncios_casaoasis(ruta)
    anuncios[0] = replace(anuncios[0], notas_calidad="Nota previa")

    primera = anotar_calidad_casaoasis(anuncios)
    segunda = anotar_calidad_casaoasis(primera)

    assert segunda[0].notas_calidad == primera[0].notas_calidad
    assert segunda[0].notas_calidad.startswith("Nota previa; ")
    assert segunda[0].notas_calidad.count("Nota previa") == 1
    assert segunda[0].notas_calidad.count("Barrio ausente") == 1


# --- B41.1: comparación de fechas ---


def test_fecha_anterior_a_la_exportacion_no_es_anomala(tmp_path):
    """Una fecha válida anterior se conserva sin marcarse por antigüedad."""
    anuncio = _procesar(tmp_path, [_fila(fecha_publicacion="2020-01-01")])[0]

    assert anuncio.fecha_publicacion == "2020-01-01"
    assert anuncio.estado_parseo == "ok"
    assert anuncio.notas_calidad is None


def test_fecha_exportacion_invalida_en_calidad(tmp_path):
    """Una fecha de exportación no real produce un error claro."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])
    anuncios = leer_anuncios_casaoasis(ruta)

    for invalida in ("2026-13-45", "no-es-fecha", "2026/11/08"):
        with pytest.raises(ValueError, match="fecha_exportacion"):
            anotar_calidad_casaoasis(anuncios, fecha_exportacion=invalida)

    with pytest.raises(ValueError, match="fecha_exportacion"):
        anotar_calidad_casaoasis([], fecha_exportacion="2026-13-45")


def test_comparacion_cronologica_de_fechas(tmp_path):
    """La comparación usa fechas reales y acepta la exportación compacta."""
    filas = [
        _fila(id_csv="1", barrio="Miramar", fecha_publicacion="2026-11-09"),
        _fila(id_csv="2", barrio="Vedado", fecha_publicacion="2026-11-07"),
    ]

    anuncios = _procesar(tmp_path, filas, fecha_exportacion="2026-11-08")

    assert "posterior a la exportación" in anuncios[0].notas_calidad
    assert anuncios[1].notas_calidad is None

    compactos = _procesar(tmp_path, filas, fecha_exportacion="20261108")

    assert "posterior a la exportación" in compactos[0].notas_calidad
    assert compactos[1].notas_calidad is None


# --- B41.1: área ausente ---


def test_area_ausente_sin_nota_individual(tmp_path):
    """El área ausente se conserva como None y no se anota individualmente."""
    anuncios = _procesar(
        tmp_path,
        [
            _fila(id_csv="1", area_m2=""),
            _fila(id_csv="2", area_m2="", barrio=""),
        ],
    )

    assert anuncios[0].area_m2 is None
    assert anuncios[0].notas_calidad is None
    assert anuncios[1].area_m2 is None
    assert "Área" not in anuncios[1].notas_calidad
    assert "Barrio ausente" in anuncios[1].notas_calidad


def test_area_ausente_sin_filas_tampoco_se_anota(tmp_path):
    """Sin las filas originales, el área ausente tampoco genera nota."""
    ruta = _escribir_csv(tmp_path / "casaoasis.csv", [_fila(area_m2="")])
    anuncios = leer_anuncios_casaoasis(ruta)

    anotados = anotar_calidad_casaoasis(anuncios)

    assert anotados[0].area_m2 is None
    assert anotados[0].notas_calidad is None


# --- B42: integración con el almacenamiento ---


def _configurar_datos(tmp_path, monkeypatch, nombre="privado"):
    """Crea la carpeta externa de prueba y configura la variable de entorno."""
    base = tmp_path / nombre
    base.mkdir()
    monkeypatch.setenv(casaoasis.VARIABLE_ENTORNO_DATOS, str(base))
    return base


def _leer_json(ruta):
    with open(ruta, encoding="utf-8") as archivo:
        return json.load(archivo)


def _archivo_captura(base, tipo):
    """Devuelve el único archivo de captura de un tipo, o falla."""
    archivos = list(
        (base / "capturas" / tipo).glob(f"casasoasis_{tipo}_*.json")
    )
    assert len(archivos) == 1
    return archivos[0]


def test_guardar_captura_casaoasis_integra_almacenamiento(tmp_path, monkeypatch):
    """El flujo completo guarda crudos y procesados en las carpetas externas."""
    base = _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [
            _fila(id_csv="1", tipo="Casa Independiente"),
            _fila(id_csv="2", tipo="Apartamento", barrio="Vedado"),
            _fila(
                id_csv="3",
                tipo="Terreno",
                barrio="",
                area_m2="200",
                habitaciones="",
                banos="",
            ),
            _fila(
                id_csv="4",
                tipo="Local",
                barrio="Centro",
                area_m2="",
                habitaciones="",
                banos="",
            ),
        ],
    )

    id_captura = guardar_captura_casaoasis(ruta_csv)

    crudo = _leer_json(_archivo_captura(base, "crudo"))
    procesado = _leer_json(_archivo_captura(base, "procesado"))

    assert crudo["id_captura"] == id_captura
    assert procesado["id_captura"] == id_captura
    assert crudo["fuente"] == "casasoasis"
    assert procesado["fuente"] == "casasoasis"
    assert crudo["fecha_captura"] == FECHA_CAPTURA
    assert procesado["fecha_captura"] == FECHA_CAPTURA
    assert crudo["cantidad"] == 4
    assert procesado["cantidad"] == 4
    assert crudo["url_fuente"] is None
    assert procesado["url_fuente"] is None


def test_crudos_conservan_columnas_originales_sin_hash(tmp_path, monkeypatch):
    """Los crudos conservan las 11 columnas y no incorporan el hash."""
    base = _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [_fila(id_csv="1"), _fila(id_csv="2", tipo="Terreno", barrio="")],
    )

    guardar_captura_casaoasis(ruta_csv)

    crudo = _leer_json(_archivo_captura(base, "crudo"))

    for registro in crudo["datos"]:
        assert list(registro) == list(COLUMNAS_ESPERADAS)
        assert "_hash12" not in registro
        assert "id_fuente" not in registro

    # Los valores originales se conservan tal cual, sin normalizar.
    assert crudo["datos"][0]["precio"] == "50000"
    assert crudo["datos"][0]["moneda"] == "USD"


def test_procesados_conservan_campos_y_tipo_original(tmp_path, monkeypatch):
    """Los procesados conservan tipo original, ubicación, precio y notas."""
    base = _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [
            _fila(id_csv="1", tipo="Casa Independiente"),
            _fila(
                id_csv="2",
                tipo="Terreno",
                barrio="",
                area_m2="200",
                habitaciones="",
                banos="",
            ),
            _fila(
                id_csv="3",
                tipo="Local",
                barrio="Centro",
                area_m2="",
                habitaciones="",
                banos="",
            ),
        ],
    )

    guardar_captura_casaoasis(ruta_csv)

    datos = _leer_json(_archivo_captura(base, "procesado"))["datos"]

    assert datos[0]["tipo_inmueble_original"] == "Casa Independiente"
    assert datos[0]["tipo_inmueble"] == "casa"
    assert datos[0]["municipio"] == "Playa"
    assert datos[0]["reparto"] == "Miramar"
    assert datos[0]["precio"] == 50000
    assert datos[0]["moneda"] == "USD"
    assert datos[0]["area_m2"] == 100
    assert datos[0]["tipo_area"] is None
    assert datos[0]["estado_parseo"] == "ok"
    assert datos[0]["precio_usd"] is None
    assert datos[0]["tasa_id"] is None
    assert datos[0]["id_fuente"].startswith("casasoasis:20261108-")

    assert datos[1]["tipo_inmueble"] == "solar"
    assert "terreno (solar)" in datos[1]["notas_calidad"]

    assert datos[2]["tipo_inmueble"] == "otro"
    assert "local (otro)" in datos[2]["notas_calidad"]


def test_fechas_explicitas_se_conservan_separadas(tmp_path, monkeypatch):
    """La captura se guarda explícita y la exportación solo va en el ID."""
    base = _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    guardar_captura_casaoasis(
        ruta_csv,
        fecha_captura="2026-11-08",
        fecha_exportacion="2026-11-08",
    )

    procesado = _leer_json(_archivo_captura(base, "procesado"))
    anuncio = procesado["datos"][0]

    assert procesado["fecha_captura"] == "2026-11-08"
    assert anuncio["fecha_captura"] == "2026-11-08"
    assert anuncio["id_fuente"].startswith("casasoasis:20261108-")
    assert "20261108" not in anuncio["fecha_captura"]


def test_hash_se_calcula_una_sola_vez(tmp_path, monkeypatch):
    """El hash del archivo se calcula una vez y se reutiliza en el mapeo."""
    _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(id_csv="1"), _fila(id_csv="2")]
    )

    llamadas = []
    original = casaoasis.calcular_hash_archivo

    def contar(ruta):
        llamadas.append(ruta)
        return original(ruta)

    monkeypatch.setattr(casaoasis, "calcular_hash_archivo", contar)
    guardar_captura_casaoasis(ruta_csv)

    assert len(llamadas) == 1


def test_marcas_de_duplicados_se_guardan(tmp_path, monkeypatch):
    """Las marcas y los grupos de duplicados llegan al JSON procesado."""
    base = _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(id_csv="1"), _fila(id_csv="2")]
    )

    guardar_captura_casaoasis(ruta_csv)

    datos = _leer_json(_archivo_captura(base, "procesado"))["datos"]

    assert all(anuncio["es_posible_duplicado"] for anuncio in datos)
    assert datos[0]["duplicado_grupo"] == datos[1]["duplicado_grupo"]
    assert datos[0]["duplicado_grupo"].startswith(
        "casasoasis-dup-exacto-"
    )


def test_privacidad_limpia_notas_con_contacto(tmp_path, monkeypatch):
    """La sanitización existente elimina teléfonos de las notas procesadas."""
    base = _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [_fila(municipio="55500000", barrio="")],
    )

    guardar_captura_casaoasis(ruta_csv)

    datos = _leer_json(_archivo_captura(base, "procesado"))["datos"]

    assert "55500000" not in json.dumps(datos, ensure_ascii=False)
    assert datos[0]["municipio"] is None


def test_guardar_captura_casaoasis_se_lee_con_el_almacenamiento(
    tmp_path, monkeypatch
):
    """La captura guardada se puede recuperar con el lector existente."""
    base = _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(id_csv="1"), _fila(id_csv="2")]
    )

    id_captura = guardar_captura_casaoasis(ruta_csv)

    captura = leer_captura(
        id_captura,
        ruta_crudo=base / "capturas" / "crudo",
        ruta_procesado=base / "capturas" / "procesado",
        prefijo_archivo="casasoasis",
    )

    assert captura is not None
    assert len(captura["crudo"]["datos"]) == 2
    assert len(captura["procesado"]["datos"]) == 2


def test_guardar_captura_casaoasis_conserva_todos_los_registros(
    tmp_path, monkeypatch
):
    """Se conservan todos los registros, incluidos terrenos y locales."""
    base = _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(
        tmp_path / "casaoasis.csv",
        [
            _fila(id_csv="1", tipo="Casa"),
            _fila(id_csv="2", tipo="Apartamento"),
            _fila(id_csv="3", tipo="Terreno", barrio="", area_m2="200"),
            _fila(id_csv="4", tipo="Local", barrio="Centro", area_m2=""),
        ],
    )

    guardar_captura_casaoasis(ruta_csv)

    datos = _leer_json(_archivo_captura(base, "procesado"))["datos"]

    assert [anuncio["id_fuente"].split(":")[-1] for anuncio in datos] == [
        "1",
        "2",
        "3",
        "4",
    ]
    assert [anuncio["tipo_inmueble"] for anuncio in datos] == [
        "casa",
        "apartamento",
        "solar",
        "otro",
    ]


def test_guardar_captura_casaoasis_sin_configuracion_error(
    tmp_path, monkeypatch
):
    """Sin la variable de entorno se produce un error claro y no se escribe."""
    monkeypatch.delenv(casaoasis.VARIABLE_ENTORNO_DATOS, raising=False)
    ruta_csv = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    with pytest.raises(ValueError, match=casaoasis.VARIABLE_ENTORNO_DATOS):
        guardar_captura_casaoasis(ruta_csv)

    assert not (tmp_path / "capturas").exists()


def test_guardar_captura_casaoasis_rechaza_ruta_dentro_del_repositorio(
    tmp_path, monkeypatch
):
    """Una carpeta dentro del repositorio se rechaza antes de escribir."""
    dentro = casaoasis.RAIZ_REPOSITORIO / "data"
    assert dentro.is_dir()
    monkeypatch.setenv(casaoasis.VARIABLE_ENTORNO_DATOS, str(dentro))
    ruta_csv = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    with pytest.raises(ValueError, match="repositorio"):
        guardar_captura_casaoasis(ruta_csv)


def test_guardar_captura_casaoasis_ruta_inexistente_error(
    tmp_path, monkeypatch
):
    """Una carpeta que no existe se rechaza con un error claro."""
    inexistente = tmp_path / "no_existe"
    monkeypatch.setenv(casaoasis.VARIABLE_ENTORNO_DATOS, str(inexistente))
    ruta_csv = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    with pytest.raises(ValueError, match="no existe"):
        guardar_captura_casaoasis(ruta_csv)


def test_resolver_rutas_rechaza_ruta_relativa(monkeypatch):
    """La configuración debe ser una ruta absoluta."""
    monkeypatch.setenv(casaoasis.VARIABLE_ENTORNO_DATOS, "datos_privados")

    with pytest.raises(ValueError, match="absoluta"):
        resolver_rutas_captura_casaoasis()


def test_resolver_rutas_deriva_subcarpetas(tmp_path, monkeypatch):
    """Las rutas de crudos y procesados se derivan de la carpeta base."""
    base = _configurar_datos(tmp_path, monkeypatch)

    ruta_crudo, ruta_procesado = resolver_rutas_captura_casaoasis()

    assert ruta_crudo == (base / "capturas" / "crudo").resolve()
    assert ruta_procesado == (base / "capturas" / "procesado").resolve()


def test_guardar_captura_casaoasis_precio_invalido_no_guarda(
    tmp_path, monkeypatch
):
    """Si el almacenamiento rechaza un precio, no se escribe nada y se avisa."""
    base = _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(
        tmp_path / "casaoasis.csv", [_fila(precio="")]
    )

    with pytest.raises(ValueError, match="precio"):
        guardar_captura_casaoasis(ruta_csv)

    assert list((base / "capturas").rglob("*.json")) == []


def test_no_crea_datos_casaoasis_dentro_del_repositorio(
    tmp_path, monkeypatch
):
    """La captura se escribe fuera del repositorio, no en data/raw ni data/processed."""
    _configurar_datos(tmp_path, monkeypatch)
    ruta_csv = _escribir_csv(tmp_path / "casaoasis.csv", [_fila()])

    guardar_captura_casaoasis(ruta_csv)

    for sub in ("raw", "processed"):
        ruta = (
            casaoasis.RAIZ_REPOSITORIO
            / "data"
            / sub
            / "anuncios"
            / "casasoasis"
        )
        assert not ruta.exists()


