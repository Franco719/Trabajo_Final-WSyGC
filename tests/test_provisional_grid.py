"""
Suite de integración para RDFClient + GraphDB.

IMPORTANTE:
- Ejecutar contra un repositorio GraphDB de pruebas, NO contra el grafo de producción.
- Ajustar la importación de RDFClient si el módulo no es src.rdf_builder.
- Las pruebas insertan recursos sintéticos con prefijo "__test_grid_integration__".
- Requiere pytest y que GraphDB esté disponible mediante la configuración de GraphDBClient.

Ejecución:
    pytest -v tests/test_provisional_grid.py

Estas pruebas consultan el grafo real: no reemplazan GraphDB por mocks.
"""

from datetime import datetime
import os

import pytest

from src import rdf_builder
from src import graphdb_client


YEAR = 2025
BASE_NAME = "__test_grid_integration__"
XSD = "http://www.w3.org/2001/XMLSchema#"


@pytest.fixture
def rdf():
    """Cliente real de GraphDB. Puede configurarse el endpoint mediante el GraphDBClient del proyecto."""
    gdb_client = graphdb_client.GraphDBClient("http://localhost:7200/repositories/Test-F1-Ontology")
    client = rdf_builder.RDFClient(gdb_client)
    yield client
    # La limpieza se hace por escenario en el fixture scenario.


@pytest.fixture
def scenario(rdf):
    """
    Factory para preparar escenarios aislados.

    drivers:
        lista de (abreviatura, nombre, posición). posición=None representa
        una participación sin qualifyingPosition.
    """
    created = []

    def _create(drivers, incidents=None, suffix="case", create_session=True):
        gp_name = f"{BASE_NAME}_{suffix}"
        gp_id = rdf.make_gp_iri_id(gp_name, YEAR)
        qualy_id = rdf.make_qualy_iri_id(gp_name, YEAR)
        gp_uri = f"{rdf.ONTO}{gp_id}"
        qualy_uri = f"{rdf.ONTO}{qualy_id}"

        # Limpiar primero por si quedó algo de una ejecución interrumpida.
        _cleanup(rdf, gp_name)

        triples = []
        if create_session:
            triples.append(
                f"<{gp_uri}> a <{rdf.SPORT}CompetitionPhase> ."
                f"<{qualy_uri}> a <{rdf.SPORT}Event>, "
                f"<{rdf.SPORT}ParticipatableThing> ; "
                f"<{rdf.SPORT}eventInCompetitionPhase> <{gp_uri}> ."
            )

        abbreviation_to_driver_id = {}
        participation_by_abbreviation = {}

        for abbreviation, driver_name, position in drivers:
            driver_id = rdf.make_iri_id(f"{gp_name}_{driver_name}")
            participation_id = rdf.make_driver_qualy_participation_iri_id(
                driver_id, qualy_id
            )
            driver_uri = f"{rdf.ONTO}{driver_id}"
            participation_uri = f"{rdf.ONTO}{participation_id}"

            abbreviation_to_driver_id[abbreviation] = driver_id
            participation_by_abbreviation[abbreviation] = participation_uri

            driver_triples = (
                f"<{driver_uri}> a <{rdf.ONTO}F1Driver> ; "
                f"<http://www.w3.org/2000/01/rdf-schema#label> "
                f"{_literal(driver_name)} . "
            )
            participation_triples = (
                f"<{participation_uri}> a <{rdf.SPORT}IndividualParticipation> ; "
                f"<{rdf.SPORT}participationBy> <{driver_uri}> . "
                f"<{qualy_uri}> <{rdf.SPORT}participation> "
                f"<{participation_uri}> . "
            )
            if position is not None:
                participation_triples += (
                    f"<{participation_uri}> <{rdf.ONTO}qualifyingPosition> "
                    f"\"{int(position)}\"^^<{XSD}integer> . "
                )

            triples.append(driver_triples + participation_triples)

        if triples:
            rdf.graphdb_client.update_graphdb(
                f"INSERT DATA {{ {' '.join(triples)} }}"
            )

        # add_infringements toma la abreviatura desde drivers_dict.
        # Se reemplaza el diccionario por el conjunto sintético de este escenario.
        rdf.clear_drivers_dict()
        rdf.drivers_dict.update(abbreviation_to_driver_id)

        if incidents:
            errors = rdf.add_infringements(incidents, gp_name, YEAR)
            # Si se desean probar sanciones inválidas, el caller puede inspeccionar
            # el retorno de add_infringements por separado.
        else:
            errors = []

        created.append(gp_name)
        return {
            "gp_name": gp_name,
            "gp_id": gp_id,
            "qualy_id": qualy_id,
            "participations": participation_by_abbreviation,
            "errors": errors,
        }

    yield _create

    for gp_name in reversed(created):
        _cleanup(rdf, gp_name)


def _literal(value):
    """Literal RDF string con escape básico para etiquetas sintéticas."""
    value = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{value}"'


def _cleanup(rdf, gp_name):
    """Elimina los triples sintéticos cuyo sujeto comienza con el prefijo del escenario."""
    prefix = f"{rdf.ONTO}{rdf.make_iri_id(gp_name)}"
    escaped_prefix = prefix.replace("\\", "\\\\").replace('"', '\\"')
    query = f"""
        DELETE {{ ?s ?p ?o }}
        WHERE {{
            ?s ?p ?o .
            FILTER(STRSTARTS(STR(?s), "{escaped_prefix}"))
        }}
    """
    rdf.graphdb_client.update_graphdb(query)


def _grid(rdf, scenario_data):
    """Devuelve la parrilla real leída desde GraphDB como abreviaturas ordenadas."""
    rows = rdf.get_provisional_grid(scenario_data["gp_name"], YEAR)
    rows.sort(key=lambda row: row["provisional_position"])
    uri_to_abbr = {
        uri: abbreviation
        for abbreviation, uri in scenario_data["participations"].items()
    }
    return [
        uri_to_abbr[row["driver_participation"]]
        for row in rows
    ]


def _assert_contiguous_grid(rdf, scenario_data, expected_size):
    rows = rdf.get_provisional_grid(scenario_data["gp_name"], YEAR)
    positions = sorted(row["provisional_position"] for row in rows)
    assert positions == list(range(1, expected_size + 1))
    assert len(rows) == expected_size
    assert len({row["driver_participation"] for row in rows}) == expected_size


def _incident(
    driver,
    incident="TestQualifyingIncident",
    decision="Infringement",
    sanction=None,
    time_issued="2099-10-10T10:00:00",
):
    return {
        "driver": driver,
        "qualy_session": None,
        "incident": incident,
        "label": f"Incidente sintético de prueba para {driver}",
        "decision": decision,
        "timeIssued": time_issued,
        "sanction": sanction,
    }


def _standard_drivers(n=5):
    return [
        (chr(ord("A") + i), f"Test Driver {chr(ord('A') + i)}", i + 1)
        for i in range(n)
    ]


# ---------------------------------------------------------------------------
# Parrilla provisional: orden base, límites, sanciones e idempotencia
# ---------------------------------------------------------------------------

def test_sin_sanciones_conserva_el_orden_clasificatorio(rdf, scenario):
    data = scenario(_standard_drivers(5), suffix="no_penalties")
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    assert _grid(rdf, data) == ["A", "B", "C", "D", "E"]
    _assert_contiguous_grid(rdf, data, 5)


def test_penalizacion_de_una_posicion(rdf, scenario):
    data = scenario(
        _standard_drivers(5),
        incidents=[
            _incident("B", sanction={"type": "GridDropPositionsPenalty", "positions": 1})
        ],
        suffix="one_place",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    assert _grid(rdf, data) == ["A", "C", "B", "D", "E"]
    _assert_contiguous_grid(rdf, data, 5)


def test_penalizacion_al_ultimo_piloto_no_lo_saca_de_la_lista(rdf, scenario):
    data = scenario(
        _standard_drivers(5),
        incidents=[
            _incident("E", sanction={"type": "GridDropPositionsPenalty", "positions": 2})
        ],
        suffix="last_driver_penalty",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    assert _grid(rdf, data) == ["A", "B", "C", "D", "E"]
    _assert_contiguous_grid(rdf, data, 5)


def test_penalizacion_mayor_que_el_tamano_de_la_parrilla(rdf, scenario):
    data = scenario(
        _standard_drivers(5),
        incidents=[
            _incident("B", sanction={"type": "GridDropPositionsPenalty", "positions": 99})
        ],
        suffix="oversized_penalty",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    assert _grid(rdf, data) == ["A", "C", "D", "E", "B"]
    _assert_contiguous_grid(rdf, data, 5)


def test_dos_sanciones_a_distintos_pilotos_en_orden_cronologico(rdf, scenario):
    data = scenario(
        _standard_drivers(6),
        incidents=[
            _incident(
                "B",
                sanction={"type": "GridDropPositionsPenalty", "positions": 2},
                time_issued="2099-10-10T10:00:00",
            ),
            _incident(
                "D",
                sanction={"type": "GridDropPositionsPenalty", "positions": 1},
                time_issued="2099-10-10T11:00:00",
            ),
        ],
        suffix="chronological_penalties",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    # Primero B retrocede dos puestos; luego D retrocede uno desde su posición vigente.
    assert _grid(rdf, data) == ["A", "C", "B", "D", "E", "F"]
    _assert_contiguous_grid(rdf, data, 6)


def test_dos_sanciones_sucesivas_al_mismo_piloto(rdf, scenario):
    data = scenario(
        _standard_drivers(6),
        incidents=[
            _incident(
                "B",
                sanction={"type": "GridDropPositionsPenalty", "positions": 1},
                time_issued="2099-10-10T10:00:00",
            ),
            _incident(
                "B",
                sanction={"type": "GridDropPositionsPenalty", "positions": 2},
                time_issued="2099-10-10T11:00:00",
            ),
        ],
        suffix="same_driver_two_penalties",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    # B pasa de 2.º a 3.º y luego retrocede dos puestos más.
    assert _grid(rdf, data) == ["A", "C", "D", "E", "B", "F"]
    _assert_contiguous_grid(rdf, data, 6)


def test_sanciones_con_mismo_instante_no_generan_posiciones_duplicadas(rdf, scenario):
    data = scenario(
        _standard_drivers(6),
        incidents=[
            _incident(
                "B",
                sanction={"type": "GridDropPositionsPenalty", "positions": 2},
                time_issued="2099-10-10T10:00:00",
            ),
            _incident(
                "D",
                sanction={"type": "GridDropPositionsPenalty", "positions": 2},
                time_issued="2099-10-10T10:00:00",
            ),
        ],
        suffix="same_timestamp",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    # No se impone un orden entre sanciones simultáneas: SPARQL no garantiza
    # orden entre filas con el mismo timeIssued. Sí exigimos integridad de la grilla.
    _assert_contiguous_grid(rdf, data, 6)


def test_descalificado_termina_al_final(rdf, scenario):
    data = scenario(
        _standard_drivers(5),
        incidents=[
            _incident("B", sanction={"type": "DisqualificationPenalty"})
        ],
        suffix="disqualification",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    assert _grid(rdf, data) == ["A", "C", "D", "E", "B"]
    _assert_contiguous_grid(rdf, data, 5)


def test_descalificacion_prevalece_sobre_penalizacion_de_puestos(rdf, scenario):
    data = scenario(
        _standard_drivers(5),
        incidents=[
            _incident(
                "B",
                sanction={"type": "GridDropPositionsPenalty", "positions": 2},
                time_issued="2099-10-10T10:00:00",
            ),
            _incident(
                "B",
                sanction={"type": "DisqualificationPenalty"},
                time_issued="2099-10-10T11:00:00",
            ),
        ],
        suffix="dsq_and_grid_drop",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    assert _grid(rdf, data)[-1] == "B"
    _assert_contiguous_grid(rdf, data, 5)


def test_piloto_sin_posicion_por_regla_107_se_agrega_despues_de_clasificados(rdf, scenario):
    drivers = _standard_drivers(4) + [("N", "Test Driver N", None)]
    data = scenario(
        drivers,
        incidents=[
            _incident(
                "N",
                incident="FailedToAccomplish107Rule",
                decision="NotInfringement",
                time_issued="2099-10-10T12:00:00",
            )
        ],
        suffix="107_rule",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    assert _grid(rdf, data) == ["A", "B", "C", "D", "N"]
    _assert_contiguous_grid(rdf, data, 5)


def test_varios_pilotos_sin_posicion_se_ordenan_por_decision(rdf, scenario):
    drivers = _standard_drivers(3) + [
        ("X", "Test Driver X", None),
        ("Y", "Test Driver Y", None),
    ]
    data = scenario(
        drivers,
        incidents=[
            _incident(
                "Y",
                incident="FailedToAccomplish107Rule",
                decision="NotInfringement",
                time_issued="2099-10-10T12:00:00",
            ),
            _incident(
                "X",
                incident="FailedToAccomplish107Rule",
                decision="NotInfringement",
                time_issued="2099-10-10T11:00:00",
            ),
        ],
        suffix="multiple_107",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    assert _grid(rdf, data) == ["A", "B", "C", "X", "Y"]
    _assert_contiguous_grid(rdf, data, 5)


def test_recalcular_la_parrilla_es_idempotente(rdf, scenario):
    data = scenario(
        _standard_drivers(5),
        incidents=[
            _incident("B", sanction={"type": "GridDropPositionsPenalty", "positions": 2})
        ],
        suffix="idempotence",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    first = _grid(rdf, data)
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    second = _grid(rdf, data)
    assert second == first
    _assert_contiguous_grid(rdf, data, 5)


def test_eliminar_parrilla_borra_solo_posiciones_provisionales(rdf, scenario):
    data = scenario(_standard_drivers(4), suffix="delete_grid")
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    assert rdf.check_provisional_grid(data["gp_name"], YEAR) is True

    rdf.delete_provisional_grid(data["gp_name"], YEAR)

    assert rdf.check_provisional_grid(data["gp_name"], YEAR) is False
    assert rdf.get_qualy_positions(data["gp_name"], YEAR)
    assert rdf.qualy_results_exists(data["gp_name"], YEAR) is True


def test_escenarios_de_dos_gp_no_se_mezclan(rdf, scenario):
    first = scenario(_standard_drivers(3), suffix="gp_isolation_a")
    second = scenario(
        _standard_drivers(3),
        incidents=[
            _incident("A", sanction={"type": "GridDropPositionsPenalty", "positions": 1})
        ],
        suffix="gp_isolation_b",
    )
    rdf.add_provisional_grid(first["gp_name"], YEAR)
    rdf.add_provisional_grid(second["gp_name"], YEAR)

    assert _grid(rdf, first) == ["A", "B", "C"]
    assert _grid(rdf, second) == ["B", "A", "C"]


# ---------------------------------------------------------------------------
# Precondiciones de add_provisional_grid
# ---------------------------------------------------------------------------

def test_falla_si_no_existe_la_sesion_de_clasificacion(rdf, scenario):
    data = scenario(
        _standard_drivers(2),
        suffix="missing_qualy_session",
        create_session=False,
    )
    with pytest.raises(ValueError):
        rdf.add_provisional_grid(data["gp_name"], YEAR)


def test_falla_si_hay_sesion_pero_no_resultados_clasificatorios(rdf, scenario):
    data = scenario([], suffix="missing_qualy_results")
    with pytest.raises(ValueError):
        rdf.add_provisional_grid(data["gp_name"], YEAR)


# ---------------------------------------------------------------------------
# add_infringements y add_sanction: validación e inserción en RDF
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "sanction",
    [
        {"type": "GridDropPositionsPenalty", "positions": 0},
        {"type": "GridDropPositionsPenalty", "positions": -1},
        {"type": "GridDropPositionsPenalty", "positions": "abc"},
    ],
)
def test_penalizacion_de_puestos_invalida_no_se_inserta(rdf, scenario, sanction):
    data = scenario(_standard_drivers(2), suffix="invalid_grid_penalty")
    errors = rdf.add_infringements(
        [_incident("A", sanction=sanction)],
        data["gp_name"],
        YEAR,
    )
    assert errors, "Se esperaba que add_infringements devolviera el error de validación"
    result = rdf.get_drivers_with_grid_penalty(data["gp_name"], YEAR)
    assert result == []


@pytest.mark.parametrize(
    "sanction",
    [
        {"type": "TimePenalty", "seconds": 0},
        {"type": "TimePenalty", "seconds": -1},
        {"type": "SuperlicensePointsPenalty", "points": 0},
        {"type": "SuperlicensePointsPenalty", "points": -1},
    ],
)
def test_sanciones_con_valores_no_positivos_se_rechazan(rdf, scenario, sanction):
    data = scenario(_standard_drivers(2), suffix="invalid_other_penalty")
    errors = rdf.add_infringements(
        [_incident("A", sanction=sanction)],
        data["gp_name"],
        YEAR,
    )
    assert errors


def test_inserta_penalizacion_de_tiempo_sin_confundirla_con_penalizacion_de_grilla(
    rdf, scenario
):
    data = scenario(
        _standard_drivers(2),
        incidents=[
            _incident("A", sanction={"type": "TimePenalty", "seconds": 5.0})
        ],
        suffix="time_penalty",
    )
    # TimePenalty no debe aparecer en la consulta que recupera penalizaciones de grilla.
    assert rdf.get_drivers_with_grid_penalty(data["gp_name"], YEAR) == []

    query = f"""
        PREFIX : <{rdf.ONTO}>
        PREFIX sport: <{rdf.SPORT}>
        ASK {{
            :{data['qualy_id']} sport:participation ?p .
            ?p :involvedInA ?incident .
            ?incident :stewardsDecision ?decision .
            ?decision :imposes ?sanction .
            ?sanction a :TimePenalty ;
                      :penaltySeconds ?seconds .
        }}
    """
    assert rdf.graphdb_client.query_graphdb(query)["boolean"] is True


def test_inserta_superlicencia_sin_confundirla_con_penalizacion_de_grilla(rdf, scenario):
    data = scenario(
        _standard_drivers(2),
        incidents=[
            _incident("A", sanction={"type": "SuperlicensePointsPenalty", "points": 2})
        ],
        suffix="superlicense_penalty",
    )
    assert rdf.get_drivers_with_grid_penalty(data["gp_name"], YEAR) == []

    query = f"""
        PREFIX : <{rdf.ONTO}>
        PREFIX sport: <{rdf.SPORT}>
        ASK {{
            :{data['qualy_id']} sport:participation ?p .
            ?p :involvedInA ?incident .
            ?incident :stewardsDecision ?decision .
            ?decision :imposes ?sanction .
            ?sanction a :SuperlicensePointsPenalty ;
                      :penaltyPoints 2 .
        }}
    """
    assert rdf.graphdb_client.query_graphdb(query)["boolean"] is True


def test_rechaza_abreviatura_de_piloto_desconocida(rdf, scenario):
    data = scenario(_standard_drivers(2), suffix="unknown_driver")
    with pytest.raises(ValueError, match="No se encontró el piloto"):
        rdf.add_infringements(
            [_incident("UNKNOWN", sanction=None)],
            data["gp_name"],
            YEAR,
        )


def test_sancion_desconocida_debe_generar_error_de_validacion(rdf, scenario):
    """
    Prueba de contrato: un tipo desconocido debería rechazarse.
    Si falla porque add_sanction lo ignora silenciosamente, hay que añadir
    un case _ / validación explícita al RDF builder.
    """
    data = scenario(_standard_drivers(2), suffix="unknown_sanction")
    errors = rdf.add_infringements(
        [_incident("A", sanction={"type": "UnknownPenaltyType"})],
        data["gp_name"],
        YEAR,
    )
    assert errors, "El tipo de sanción desconocido fue ignorado sin informar error"


def test_incidente_107_tiene_decision_y_fecha_legible_por_la_consulta(rdf, scenario):
    data = scenario(
        _standard_drivers(1) + [("N", "Test Driver N", None)],
        incidents=[
            _incident(
                "N",
                incident="FailedToAccomplish107Rule",
                decision="NotInfringement",
                time_issued="2099-10-10T12:34:56",
            )
        ],
        suffix="107_timestamp",
    )
    results = rdf.get_drivers_out_107_rule(data["gp_name"], YEAR)
    assert len(results) == 1
    assert results[0]["participation"] == data["participations"]["N"]
    assert results[0]["timeIssued"] == datetime.fromisoformat("2099-10-10T12:34:56")


def test_decision_de_infraccion_y_sancion_se_consultan_desde_graphdb(rdf, scenario):
    data = scenario(
        _standard_drivers(3),
        incidents=[
            _incident(
                "B",
                sanction={"type": "GridDropPositionsPenalty", "positions": 3},
                time_issued="2099-10-10T10:00:00",
            )
        ],
        suffix="rdf_query_path",
    )
    penalties = rdf.get_drivers_with_grid_penalty(data["gp_name"], YEAR)
    assert len(penalties) == 1
    assert penalties[0]["driver_participation"] == data["participations"]["B"]
    assert penalties[0]["penalty_positions"] == 3
    assert penalties[0]["timeIssued"] == "2099-10-10T10:00:00"


def test_decision_de_descalificacion_se_consulta_desde_graphdb(rdf, scenario):
    data = scenario(
        _standard_drivers(3),
        incidents=[
            _incident(
                "B",
                sanction={"type": "DisqualificationPenalty"},
                time_issued="2099-10-10T10:00:00",
            )
        ],
        suffix="dsq_query_path",
    )
    dsqs = rdf.get_drivers_with_disqualified_penalty(data["gp_name"], YEAR)
    assert len(dsqs) == 1
    assert dsqs[0]["driver_participation"] == data["participations"]["B"]


# ---------------------------------------------------------------------------
# Funciones auxiliares deterministas (no necesitan GraphDB)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Franco Colapinto", "franco_colapinto"),
        ("São Paulo Grand Prix", "sao_paulo_grand_prix"),
        ("  Test---Driver  ", "test_driver"),
        ("F1 2026", "f1_2026"),
    ],
)
def test_make_iri_id_normaliza_identificadores(rdf, raw, expected):
    assert rdf.make_iri_id(raw) == expected


def test_make_qualy_iri_id_genera_ids_de_sesion(rdf):
    assert rdf.make_qualy_iri_id("Spanish Grand Prix", 2099) == (
        "spanish_grand_prix_2099_qualy"
    )
    assert rdf.make_qualy_iri_id("Spanish Grand Prix", 2099, 1) == (
        "spanish_grand_prix_2099_qualy_q1"
    )
    assert rdf.make_qualy_iri_id("Spanish Grand Prix", 2099, 3) == (
        "spanish_grand_prix_2099_qualy_q3"
    )



# ---------------------------------------------------------------------------
# Parrilla definitiva / starting grid
# ---------------------------------------------------------------------------

def test_add_starting_grid_copia_las_posiciones_provisionales(rdf, scenario):
    data = scenario(
        _standard_drivers(4),
        incidents=[
            _incident("B", sanction={"type": "GridDropPositionsPenalty", "positions": 1})
        ],
        suffix="starting_grid_copy",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    provisional = _grid(rdf, data)

    rdf.add_starting_grid(data["gp_name"], YEAR)

    query = f"""
        PREFIX : <{rdf.ONTO}>
        PREFIX sport: <{rdf.SPORT}>
        SELECT ?participation ?position
        WHERE {{
            :{data['qualy_id']} sport:participation ?participation .
            ?participation :startingPosition ?position .
        }}
    """
    result = rdf.graphdb_client.query_graphdb(query)["results"]["bindings"]
    result.sort(key=lambda row: int(row["position"]["value"]))
    uri_to_abbr = {
        uri: abbreviation
        for abbreviation, uri in data["participations"].items()
    }
    starting = [uri_to_abbr[row["participation"]["value"]] for row in result]

    assert starting == provisional
    assert rdf.check_starting_grid(data["gp_name"], YEAR) is True
    assert [int(row["position"]["value"]) for row in result] == [1, 2, 3, 4]


def test_parrillas_de_gp_distintos_no_comparten_posiciones_de_salida(rdf, scenario):
    first = scenario(_standard_drivers(3), suffix="starting_isolation_a")
    second = scenario(
        _standard_drivers(3),
        incidents=[
            _incident("A", sanction={"type": "GridDropPositionsPenalty", "positions": 1})
        ],
        suffix="starting_isolation_b",
    )

    rdf.add_provisional_grid(first["gp_name"], YEAR)
    rdf.add_provisional_grid(second["gp_name"], YEAR)
    rdf.add_starting_grid(first["gp_name"], YEAR)
    rdf.add_starting_grid(second["gp_name"], YEAR)

    def read_starting(data):
        query = f"""
            PREFIX : <{rdf.ONTO}>
            PREFIX sport: <{rdf.SPORT}>
            SELECT ?participation ?position
            WHERE {{
                :{data['qualy_id']} sport:participation ?participation .
                ?participation :startingPosition ?position .
            }}
        """
        rows = rdf.graphdb_client.query_graphdb(query)["results"]["bindings"]
        rows.sort(key=lambda row: int(row["position"]["value"]))
        mapping = {uri: abbr for abbr, uri in data["participations"].items()}
        return [mapping[row["participation"]["value"]] for row in rows]

    assert read_starting(first) == ["A", "B", "C"]
    assert read_starting(second) == ["B", "A", "C"]


def test_calcular_grilla_provisional_no_modifica_una_grilla_de_salida_ya_generada(
    rdf, scenario
):
    data = scenario(
        _standard_drivers(4),
        incidents=[
            _incident("B", sanction={"type": "GridDropPositionsPenalty", "positions": 1})
        ],
        suffix="provisional_after_starting",
    )
    rdf.add_provisional_grid(data["gp_name"], YEAR)
    rdf.add_starting_grid(data["gp_name"], YEAR)

    query = f"""
        PREFIX : <{rdf.ONTO}>
        PREFIX sport: <{rdf.SPORT}>
        SELECT ?participation ?position
        WHERE {{
            :{data['qualy_id']} sport:participation ?participation .
            ?participation :startingPosition ?position .
        }}
    """
    before = sorted(
        (
            row["participation"]["value"],
            int(row["position"]["value"]),
        )
        for row in rdf.graphdb_client.query_graphdb(query)["results"]["bindings"]
    )

    rdf.add_provisional_grid(data["gp_name"], YEAR)

    after = sorted(
        (
            row["participation"]["value"],
            int(row["position"]["value"]),
        )
        for row in rdf.graphdb_client.query_graphdb(query)["results"]["bindings"]
    )
    assert after == before
