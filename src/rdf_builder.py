from rdflib import Namespace, Literal, Graph,  URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD
from src.FastF1_Client import FastF1QualifyClient
from src.graphdb_client import GraphDBClient
from datetime import datetime
import re
import unicodedata
import pandas as pd
import requests


class RDFClient:
    #fastf1_client = FastF1QualifyClient
    graphdb_client = GraphDBClient()
    drivers_dict = {} # Guarda por cada abreviacion de piloto, el id del mismo en la ontología.
                      # Esto para no hacer una consulta a GraphDB por el piloto
                      # EJ: {"COL": "franco_colapinto", "GAS": pierre_gasly}

    ONTO = Namespace("http://www.semanticweb.org/user/ontologies/2026/8/untitled-ontology-9/")
    SPORT = Namespace("https://sportschema.org/ontologies/main/")
    WIKIDATA_API = "https://www.wikidata.org/w/api.php"

    # Etiquetas aceptadas para las ocupaciones de un piloto.
    DRIVER_OCCUPATIONS = {
        "formula one driver",
        "racing driver",
        "racing automobile driver",
    }

    # Etiqueta aceptada para el tipo de un equipo.
    TEAM_TYPES = {
        "formula one team",
    }


    def __init__(self, gdb_client = None):
        if gdb_client:
            self.graphdb_client = gdb_client


    def clear_drivers_dict(self):
        self.drivers_dict = {}


    def normalize_label(self, value: str) -> str:
        value = unicodedata.normalize("NFKD", value.casefold())
        value = "".join(
            char for char in value
            if not unicodedata.combining(char)
        )
        return " ".join(value.split())


    def find_wikidata_reference(self, name: str, entity_type: str) -> str | None:
        """
        Busca una entidad en Wikidata y devuelve su URI si encuentra
        un candidato único cuyo nombre y propiedades sean compatibles.

        entity_type: 'driver' o 'team'
        """
        if entity_type not in {"driver", "team"}:
            raise ValueError("Tipo de entidad desconocido.")

        expected_labels = (
            self.DRIVER_OCCUPATIONS
            if entity_type == "driver"
            else self.TEAM_TYPES
        )

        try:
            # 1. Buscar candidatos por nombre.
            response = requests.get(
                self.WIKIDATA_API,
                params={
                    "action": "wbsearchentities",
                    "search": name,
                    "language": "en",
                    "uselang": "en",
                    "type": "item",
                    "limit": 10,
                    "format": "json",
                },
                headers={
                    "User-Agent": "F1SemanticWebProject/1.0"
                },
                timeout=15,
            )
            response.raise_for_status()

            candidates = response.json().get("search", [])
            expected_name = self.normalize_label(name)

            # Solo consideramos coincidencias exactas de etiqueta.
            candidates = [
                item for item in candidates
                if self.normalize_label(item.get("label", "")) == expected_name
            ]

            if not candidates:
                return None

            valid_candidates = []

            # 2. Recuperar las propiedades de los candidatos.
            for candidate in candidates:
                qid = candidate["id"]

                response = requests.get(
                    self.WIKIDATA_API,
                    params={
                        "action": "wbgetentities",
                        "ids": qid,
                        "props": "labels|claims",
                        "languages": "en",
                        "format": "json",
                    },
                    headers={
                        "User-Agent": "F1SemanticWebProject/1.0"
                    },
                    timeout=15,
                )
                response.raise_for_status()

                entity = response.json().get("entities", {}).get(qid)

                if not entity or "missing" in entity:
                    continue

                claims = entity.get("claims", {})

                # P106 = occupation; P31 = instance of.
                property_id = "P106" if entity_type == "driver" else "P31"

                referenced_qids = {
                    statement["mainsnak"]["datavalue"]["value"]["id"]
                    for statement in claims.get(property_id, [])
                    if statement.get("mainsnak", {}).get("snaktype") == "value"
                    and statement.get("mainsnak", {}).get("datavalue", {}).get("type")
                        == "wikibase-entityid"
                }

                if not referenced_qids:
                    continue

                # 3. Consultar las etiquetas de las ocupaciones o tipos.
                response = requests.get(
                    self.WIKIDATA_API,
                    params={
                        "action": "wbgetentities",
                        "ids": "|".join(referenced_qids),
                        "props": "labels",
                        "languages": "en",
                        "format": "json",
                    },
                    headers={
                        "User-Agent": "F1SemanticWebProject/1.0"
                    },
                    timeout=15,
                )
                response.raise_for_status()

                referenced_entities = response.json().get("entities", {})

                labels = {
                    self.normalize_label(
                        data.get("labels", {}).get("en", {}).get("value", "")
                    )
                    for data in referenced_entities.values()
                }

                # 4. Verificar que sea un piloto o un equipo de F1.
                if labels & expected_labels:
                    valid_candidates.append(qid)

            # No elegir arbitrariamente si hay varios candidatos.
            valid_candidates = list(dict.fromkeys(valid_candidates))

            if len(valid_candidates) != 1:
                return None

            return (
                f"https://www.wikidata.org/entity/"
                f"{valid_candidates[0]}"
            )

        except requests.RequestException as error:
            print(f"No se pudo consultar Wikidata para '{name}': {error}")
            return None


    # PROBADO: FUNCIONA
    def make_iri_id(self, value: str) -> str:
        """Make a IRI ID with the value sended, and return it"""
        value = unicodedata.normalize("NFKD", value)
        value = value.encode("ascii", "ignore").decode("ascii")

        value = value.lower()
        value = re.sub(r"[^a-z0-9]+", "_", value)
        value = value.strip("_")

        return value


    def make_qualy_iri_id(self, gp_name: str, year: int, qualy_session: int = None):
        """Makes the IRI ID for a Grand Prix Qualy. Receives the Grand Prix name, the year of the season and the number of qualy session if the id
        is for a Q1, a Q2 or a Q3 qualy_session, and returns the IRI ID"""
        if qualy_session and 1 <= int(qualy_session) <= 3:
            return f"{self.make_iri_id(gp_name)}_{year}_qualy_q{qualy_session}"
        else:
            return f"{self.make_iri_id(gp_name)}_{year}_qualy"


    def make_membresy_iri_id(self, driver_name: str, team_name: str, year: int):
        """Makes the IRI ID for a Driver-Team membresy. Receives the driver name, the team name and the year of the season, and returns the IRI ID"""
        return f"{self.make_iri_id(driver_name)}_{self.make_iri_id(team_name)}_{year}_membership"


    def make_season_iri_id(self, year: int):
        """Makes the IRI ID for a F1 season. Receives the year of the season, and returns the IRI ID"""
        return f"F1_{year}_season"


    def make_qualy_event_iri_id(self, gp_name: str, year: int):
        """Makes the IRI ID for a Qualyfing event. Receives the Grand Prix name and the year of the season, and returns the IRI ID"""
        return f"{self.make_gp_iri_id(gp_name, year)}_qualy"


    def make_gp_iri_id(self, gp_name: str, year: int):
        """Makes the IRI ID for a Grand Prix. Receives the Grand Prix name and the year of the season, and returns the IRI ID"""
        return f"{self.make_iri_id(gp_name)}_{year}"


    def make_driver_qualy_participation_iri_id(self, driver_id, qualy_id: str, qualy_session: int = None):
        """Makes the IRI ID for a Grand Prix Qualy PArticipation. Receives the Driver IRI ID, the Qualy IRI ID and 
        the number of qualy session if the id is for a Q1, a Q2 or a Q3 qualy session, and returns the IRI ID"""
        if qualy_session and 1 <= qualy_session <= 3:
            return f"{driver_id}_participation_in_{qualy_id}_q{qualy_session}"

        return f"{driver_id}_participation_in_{qualy_id}"


    def make_lap_iri_id(self, driver_id: str, qualy_id: int, qualy_session: int, lap_number: int):
        """Make the IRI ID for a lap completed by a driver. Receives the driver IRI ID, de number of qualy session, and the lap number of the session completed by the driver"""
        if qualy_session and 1 <= qualy_session <= 3:
            return f"{driver_id}_{qualy_id}_q{qualy_session}_lap_{lap_number}"
        else:
            return f"{driver_id}_{qualy_id}_lap_{lap_number}"


    def make_incident_iri_id(self, qualy_id: str, driver_id: str, incident_number: int):
        """Makes the IRI ID for an incident ocurred in a qualy event. Receices the qualy event IRI ID, the driver IRI ID, 
        and the incident number for the on-going qualy, and returns the incident IRI ID"""
        return f"{qualy_id}_{driver_id}_incident_{incident_number}"


    def make_infrigement_iri_id(self, incident_id: str):
        """Makes the IRI ID for an infringement. Receives the incident IRI ID that commited the infragement, and returns the infragement IRI ID"""
        return f"{incident_id}_infringement"


    def make_decision_iri_id(self, incident_id: str):
        """Makes the IRI ID for an decision. Receives the incident IRI ID that invoqued a decision of the stewards about it, and returns the decision IRI ID"""    
        return f"{incident_id}_decision"


    def make_sanction_iri_id(self, incident_id: str):
        """Makes the IRI ID for a sanction. Receives the incident IRI ID that ended in the sanction, and returns the sanction IRI ID"""    
        return f"{incident_id}_sanction"


    def build_same_as_triples(self, resource_id: str, wikidata_iri: str = None, dbpedia_iri: str = None):
        """Build the same_as triples between the resource in the ontology and the same resource in WikiData and/or DBPedia, and return the query result from GraphDB"""
        triples = []

        if wikidata_iri:
            triples.append(
                f":{resource_id} owl:sameAs <{wikidata_iri}> ."
            )

        if dbpedia_iri:
            triples.append(
                f":{resource_id} owl:sameAs <{dbpedia_iri}> ."
            )

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            PREFIX owl: <http://www.w3.org/2002/07/owl#>

            INSERT DATA {{
                {"".join(triples)}
            }}
        """

        self.graphdb_client.update_graphdb(query)

    # PROBADO: FUNCIONA
    def verify_driver_with_team(self, driver_name: str, team_name: str, season: int):
        """Checks if a driver has a membership with a team in a season, returning True if it already exist a membership, or Flase if not"""

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            ASK {{
                ?driver a :F1Driver ;
                        rdfs:label ?driverName ;
                        sport:membershipOf ?membership .

                ?membership a sport:TeamMembership ;
                            sport:member ?team ;
                            sport:competitionMembership :F1_{season}_season .

                ?team rdfs:label ?teamName .

                FILTER(LCASE(STR(?driverName)) = LCASE("{driver_name}"))
                FILTER(LCASE(STR(?teamName)) = LCASE("{team_name}"))
            }}
            """

        query_result = self.graphdb_client.query_graphdb(query)

        return query_result["boolean"] 


    def same_as_exists(self, local_id: str, wd_uri: str):
        """Checks if a owl:sameAs triple already exists for the value sended"""
        query = f"""
            PREFIX owl: <http://www.w3.org/2002/07/owl#>

            ASK {{
                <{self.ONTO}{local_id}> owl:sameAs <{wd_uri}>
            }}
        """

        query_result = self.graphdb_client.query_graphdb(query)
        
        return query_result["boolean"] 



    def add_driver(self, driver_name: str, wikidata_uri: str | None = None):
        """Insert a driver and optionally link it to Wikidata."""
        driver_id = self.make_iri_id(driver_name)
        same_as = ""

        # Si no se proporciona la URI, intentar buscarla.
        if wikidata_uri is None:
            wikidata_uri = self.find_wikidata_reference(
                driver_name,
                "driver",
            )

            if wikidata_uri:

                if not self.same_as_exists(driver_id, wikidata_uri):
                    same_as = f"""
                        <{self.ONTO}{driver_id}>
                            <http://www.w3.org/2002/07/owl#sameAs>
                            <{wikidata_uri}> .
                    """
                else:
                    return None      

        else:
            if not wikidata_uri.startswith(
                "https://www.wikidata.org/entity/Q"
            ):
                raise ValueError("URI de Wikidata inválida.")

            if not self.same_as_exists(driver_id, wikidata_uri):
                same_as = f"""
                    <{self.ONTO}{driver_id}>
                        <http://www.w3.org/2002/07/owl#sameAs>
                        <{wikidata_uri}> .
                """
            else:
                return None

        insert_driver = f"""
            PREFIX : <{self.ONTO}>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            INSERT DATA {{
                :{driver_id} a :F1Driver ;
                            rdfs:label {Literal(driver_name).n3()} .

                {same_as}
            }}
        """

        self.graphdb_client.update_graphdb(insert_driver)

        return driver_id


    def add_team(self, team_name: str, wikidata_uri: str | None = None):
        """Insert a team and optionally link it to Wikidata."""
        team_id = self.make_iri_id(team_name)
        same_as = ""

        if wikidata_uri is None:
            wikidata_uri = self.find_wikidata_reference(
                team_name,
                "team",
            )

            if wikidata_uri:

                if not self.same_as_exists(team_id, wikidata_uri):
                    same_as = f"""
                        <{self.ONTO}{team_id}>
                            <http://www.w3.org/2002/07/owl#sameAs>
                            <{wikidata_uri}> .
                    """
                else:
                    return None
                

        else:
            if not wikidata_uri.startswith(
                "https://www.wikidata.org/entity/Q"
            ):
                raise ValueError("URI de Wikidata inválida.")

            if not self.same_as_exists(team_id, wikidata_uri):
                same_as = f"""
                    <{self.ONTO}{team_id}>
                        <http://www.w3.org/2002/07/owl#sameAs>
                        <{wikidata_uri}> .
                """
            else:
                return None

        insert_team = f"""
            PREFIX : <{self.ONTO}>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            PREFIX sport: <https://sportschema.org/ontologies/main/>

            INSERT DATA {{
                :{team_id} a sport:Team ;
                        rdfs:label {Literal(team_name).n3()} .

                {same_as}
            }}
        """

        self.graphdb_client.update_graphdb(insert_team)

        return team_id

    """# PROBADO: FUNCIONA
    def add_driver(self, driver_name: str):
        "Insert a driver in the graph and returns the id generated to insert it in the graph"
        driver_id = self.make_iri_id(driver_name)
        #driver_iri = f"{self.ONTO}{driver_id}"

        insert_driver = f"
            PREFIX : <{self.ONTO}>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            INSERT DATA {{
                :{driver_id} a :F1Driver ;
                                rdfs:label "{driver_name}" .
            }}
        "

        self.graphdb_client.update_graphdb(insert_driver)

        return driver_id

    # PROBADO: FUNCIONA
    def add_team(self, team_name: str):
        "Insert a team in the graph and returns the id generated to insert it in the graph"
        team_id = self.make_iri_id(team_name)
        #team_iri = f"{self.ONTO}{team_id}"

        insert_team = f"
            PREFIX : <{self.ONTO}>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            PREFIX sport: <https://sportschema.org/ontologies/main/>

            INSERT DATA {{
                :{team_id} a sport:Team ;
                                rdfs:label "{team_name}" .
            }}
        "

        self.graphdb_client.update_graphdb(insert_team)

        return team_id"""

    # PROBADO: FUNCIONA
    def search_driver(self, driver_name: str, driver_wd: str = None):
        """Searchs for a driver by his name in the graph and returns the query result from GraphDB"""
        wd_triple = ""
        if driver_wd:
            wd_triple = f"?driver_iri owl:sameAs <{driver_wd}> ."
        
        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            PREFIX owl: <http://www.w3.org/2002/07/owl#>

            SELECT ?driver_iri
            WHERE {{
                ?driver_iri a :F1Driver ;
                            rdfs:label ?driver_name .

                {wd_triple}

                FILTER(LCASE(STR(?driver_name)) = LCASE("{driver_name}"))
            }}
            LIMIT 1
        """

        return self.graphdb_client.query_graphdb(query)

    # PROBADO: FUNCIONA
    def search_team(self, team_name: str, team_wd: str = None):
        """Searchs for a team by his name in the graph and returns the query result from GraphDB"""
        wd_triple = ""
        if team_wd:
            wd_triple = f"?team_iri owl:sameAs <{team_wd}> ."

        query = f"""
            PREFIX sport: <{self.SPORT}>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
            PREFIX owl: <http://www.w3.org/2002/07/owl#>

            SELECT ?team_iri
            WHERE {{
                ?team_iri a sport:Team ;
                            rdfs:label ?team_name .

                {wd_triple}

                FILTER(LCASE(STR(?team_name)) = LCASE("{team_name}"))
            }}
            LIMIT 1
        """

        return self.graphdb_client.query_graphdb(query)

    # PROBADO: FUNCIONA
    def search_driver_membresy_to_team(self, driver_name: str, team_name: str, season: int):
        """Searchs for a membresy for a driver with a team in a season in the graph and returns the query result from GraphDB. Uses only IRI's"""
        driver_iri = f"{self.ONTO}{self.make_iri_id(driver_name)}"
        team_iri = f"{self.ONTO}{self.make_iri_id(team_name)}"
        season_iri = f"{self.ONTO}{self.make_season_iri_id(season)}"
        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>

            SELECT ?membership
            WHERE {{
                <{driver_iri}> sport:membershipOf ?membership .

                ?membership a sport:TeamMembership ;
                            sport:member <{team_iri}> ;
                            sport:competitionMembership <{season_iri}> .
            }}
            LIMIT 1
        """

        return self.graphdb_client.query_graphdb(query)

    # PROBADO: FUNCIONA
    def add_membresy(self, driver_name: str, team_name: str, season: int):
        """Create a membresy with a driver and a team for a season. Uses the name of the driver and the team and the year of the season and returns the id generated to insert it in the graph"""
        membership_id = self.make_membresy_iri_id(driver_name, team_name, season)

        insert_membership = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>

            INSERT DATA {{
                :{self.make_iri_id(driver_name)} sport:membershipOf sport:{membership_id} .

                :{membership_id} a sport:TeamMembership ;
                                    sport:member :{self.make_iri_id(team_name)} ;
                                    sport:competitionMembership :{self.make_season_iri_id(season)} . 
            }}
        """

        self.graphdb_client.update_graphdb(insert_membership)

        return membership_id
          
    # PROBADO: FUNCIONA
    # DEBERIA ESTAR EN MAIN, PERO BUENO, "COSAS QUE PASAN"
    def add_driver_with_team(self, driver_name: str, team_name: str , season: int, driver_wd_uri: str = None, team_wd_uri: str = None):
        """Insert a driver, a team and the membership between them for a season, even if neither the driver, the team or the season exists in the graph.
            Returns the IRI of the driver, the team, and the membership
        """
        # 1. Buscar el equipo existente
        result = self.search_team(team_name, team_wd_uri)

        if not result["results"]["bindings"]:
            self.add_team(team_name, team_wd_uri)

        # 2. Buscar si ya existe el piloto
        result = self.search_driver(driver_name, driver_wd_uri)

        if not result["results"]["bindings"]:
            self.add_driver(driver_name, driver_wd_uri)

        # 3. Verificar si ya existe la temporada
        if not self.f1_season_exists(season):
            self.add_f1_season(season)
        
        # 4. Verificar si ya existe la membresía
        result = self.search_driver_membresy_to_team(driver_name, team_name, season)

        if result["results"]["bindings"]:
            return self.make_membresy_iri_id(driver_name, team_name, season)

        # 5. No existe la membresía -> crearla
        membership_id = self.add_membresy(driver_name, team_name, season)

        return membership_id 
     
    # PROBADO: FUNCIONA
    def add_f1_season(self, year: int):
        """Insert a F1 season by the year, if it's not a season with the same year already"""
        if not (1950 <= year <= datetime.today().year):
            raise ValueError(f"No es posible crear una temporada de Formula 1 en el año {year}")

        if self.f1_season_exists(year):
            raise ValueError(f"Ya existe una temporada de Formula 1 en el año {year} en el grafo")

        season_id = self.make_season_iri_id(year)

        insert_f1_season = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>

            INSERT DATA {{
                :{season_id} a sport:Competition .
            }}
        """

        self.graphdb_client.update_graphdb(insert_f1_season)

        return season_id

    # PROBADO: FUNCIONA
    def f1_season_exists(self, year: int):
        """Checks if a season with the year received exists in the graph. Returns True if it exists, False if not"""
        season_id = self.make_season_iri_id(year)
        query = f"""
            PREFIX sport: <{self.SPORT}>
            PREFIX : <{self.ONTO}>

            ASK {{
                :{season_id} a sport:Competition .
            }}
        """

        result = self.graphdb_client.query_graphdb(query)

        return result["boolean"]

    # PROBADO: FUNCIONA
    def search_competition_phase(self, gp_name: str, season: int):
        """Search for a Grand Prix Event in the season received. Receives the Gran Prix name, and the season IRI, and returns True if it already exists, False if not"""
        gp_iri = f"{self.ONTO}{self.make_gp_iri_id(gp_name, season)}"
        season_id = self.make_season_iri_id(season)
        query = f"""
            PREFIX sport: <{self.SPORT}>
            PREFIX : <{self.ONTO}>

            ASK {{
                <{gp_iri}> a sport:CompetitionPhase ;
                            sport:phaseInCompetition :{season_id} .
            }}
        """

        result = self.graphdb_client.query_graphdb(query)

        return result["boolean"]


    # PROBADO: FUNCIONA
    def add_competition_phase(self, gp_name: str, season: int):
        """Insert a Grand Prix event in the season received. Receives the Grand Prix name and the season IRI, and returns the Grand Prix ID"""
        gp_id = self.make_gp_iri_id(gp_name, season)

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>

            INSERT DATA {{
                :{gp_id} a sport:CompetitionPhase ;
                            sport:phaseInCompetition :{self.make_season_iri_id(season)}.
            }}
        """

        self.graphdb_client.update_graphdb(query)

        return gp_id

    # PROBADO: FUNCIONA BAJO LA SUPOSICION
    def qualy_session_exists(self, gp_name: str, year: int):
        """Checks if a qualy session already exists in the Graph. Returns True if it exists, False if not
            WARNING: this method only works if it's only Qualy events as an Event of IPTC owl in a Grand Prix (modeled as a Competition Phase by IPTC OWL).
            If it there were Races or even Free Practices, this method will not work properly, because these will be modeled the same way as a Qualy, it would be necesary a distinction between them
        """
        # Esta query funcionara mientras SOLO tenga clasificaciones, de lo contrario, puede responder a otro evento
        gp_iri = f"{self.ONTO}{self.make_gp_iri_id(gp_name, year)}"
        query = f"""
            PREFIX sport: <{self.SPORT}>

            ASK {{
                ?qualy a sport:Event ,
                        sport:ParticipatableThing ;
                    sport:eventInCompetitionPhase <{gp_iri}> .
            }}
        """

        result = self.graphdb_client.query_graphdb(query)

        return result["boolean"]

    # PROBADO: FUNCIONA
    def add_qualy_sessions(self, gp_name: str, year: int):
        """Insert the Qualy event, and the Q1, Q2 and Q3 sessions for a Grand Prix (Competition Phase).
            Receives the Grand Prix name and the year of the season, and returns the Qualy event ID of the IRI.
        """
        #gp_iri = f"{self.ONTO}{self.make_gp_iri_id(gp_name, year)}"
        qualy_id = self.make_qualy_iri_id(gp_name, year)
        q1 = f"{qualy_id}_q1"
        q2 = f"{qualy_id}_q2"
        q3 = f"{qualy_id}_q3"

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>

            INSERT DATA {{
                :{q1} a sport:Action ;
                        a sport:ParticipatableThing ;
                        sport:actionInEvent :{qualy_id} .

                :{q2} a sport:Action ;
                        a sport:ParticipatableThing ;
                        sport:actionInEvent :{qualy_id} .

                :{q3} a sport:Action ;
                        a sport:ParticipatableThing ;
                        sport:actionInEvent :{qualy_id} .
            }}
        """

        self.graphdb_client.update_graphdb(query)

        return qualy_id

    # PROBADO: FUNCIONA
    def check_driver(self, driver: str, team: str, season: int):
        """Checks if the driver exsits, if not, add him with his team, and returns the driver id"""
        membresy = self.search_driver_membresy_to_team(driver, team, season)
        if not membresy["results"]["bindings"]:
            self.add_driver_with_team(driver, team, season)

        return self.make_iri_id(driver)
          
    # PROBADO: FUNCIONA
    def qualy_results_exists(self, gp_name: str, year: int):
        qualy_iri = f"{self.ONTO}{self.make_qualy_iri_id(gp_name, year)}"
        query = f"""
            PREFIX sport: <{self.SPORT}>
            PREFIX : <{self.ONTO}>

            ASK {{
                ?participation a sport:IndividualParticipation ;
                    :qualifyingPosition ?position ;
                    sport:participationBy ?driver .

                <{qualy_iri}> sport:participation ?participation .
            }}
        """

        result = self.graphdb_client.query_graphdb(query)

        return result["boolean"]
        """ Tipos que tenia que ?participation, son superclases de IndividualParticipation
        sport:CompetitorParticipation ,
            sport:Participation ;"""

    # PROBADO: FUNCIONA
    def add_qualy_result(self, grid, gp_name: str, year: int):
        """Insert a Qualyfing final result in the graph, inserting the drivers result for a Qualy event. Receives the qualyfing result from FastF1_Client, and the GP name.
            Returns the query result from GraphDB
        """
        if self.qualy_results_exists(gp_name, year):
            raise ValueError(
                f"El resultado de la clasificaion al {gp_name} de la temporada {year} ya se encuentra en el grafo"
            )
        
        qualy_id = f"{self.make_qualy_iri_id(gp_name, year)}"
        gp_iri = f"{self.ONTO}{self.make_gp_iri_id(gp_name, year)}"
        triples = []
        cases_107 = []
        self.clear_drivers_dict()

        for _, row in grid.iterrows():
            driver_id = self.check_driver(
                row["FullName"],
                row["TeamName"],
                year
            )

            participation_id = self.make_driver_qualy_participation_iri_id(driver_id, qualy_id)

            self.drivers_dict[row["Abbreviation"]] = driver_id

            #driver_iri = f"<{self.ONTO}{driver_id}>"
            participation_iri = f"{self.ONTO}{participation_id}"
            qualy_iri = f"{self.ONTO}{qualy_id}"
            position = row["Position"]

            participation_triples = f"""
                <{participation_iri}> a sport:IndividualParticipation ;
                                 sport:participationBy :{driver_id} .

                <{qualy_iri}> sport:participation <{participation_iri}> .
            """

            """ Tipos que tenia <{participation_iri}>, los saque porque son superclase de IndividualParticipation
            sport:CompetitorParticipation ,
            sport:IndividualParticipation ;"""

            # Si no tiene una posicion, quiere decir que no pudo participar de la clasificacion, lo que conlleva a 
            # que este piloto no cumple la regla del 107%. Esto lo modelo como un TrackIncident para luego tratarlo
            # con el grafo sombra: Asi, si no tiene posicion, hago la infraccion y paso al siguiente piloto
            if pd.isna(position):
                cases_107.append({
                    "driver": row["Abbreviation"],
                    "incident": "FailedToAccomplish107Rule",
                    "label": "Failed to reach a lap under 107 percent of fastest lap",
                    "timeIssued": "2026-10-09T10:05:00",
                    "decision": None
                })

            else:
                participation_triples += f"""
                    <{participation_iri}> :qualifyingPosition "{int(position)}"^^xsd:integer .
                """

            triples.append(participation_triples)

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

            INSERT DATA {{
                :{qualy_id} a sport:Event ;
                        a sport:ParticipatableThing ;
                        sport:eventInCompetitionPhase <{gp_iri}> .

                {"".join(triples)}
            }}
        """

        self.add_infringements(cases_107, gp_name, year)
        self.graphdb_client.update_graphdb(query)


    # PROBADO: FUNCIONA (NOTA: COMO SABEMOS, FUNCIONARA BIEN SI SE EJECUTA DESPUES DE CARGAR QUALY RESULT, YA QUE
    # PRECISA EL DICCIONARIO CON LOS NOMBRES DE LOS PILOTOS)
    def add_qualy_session_laps(self, laps, gp_name: str, year: int, qualy_session: int):
        """Insert the laps completed by the drivers in a qualy session (Q1, Q2 o Q3). Receives the laps given by FastF1_Client, the Qualy event id, 
            and the number or Qualy Session (1, 2 or 3). Returns the query result from GraphDB
        """
        triples = []

        for driver in laps["Driver"].unique(): # driver es una abreviacion del pilot (ej. COL para Franco Colapinto)

            driver_id = self.drivers_dict.get(driver)

            #if driver_id is None:
            #    continue
            
            
            gp_id = self.make_gp_iri_id(gp_name, year)
            qualy_id = self.make_qualy_iri_id(gp_name, year)
            participation_id = self.make_driver_qualy_participation_iri_id(driver_id, gp_id, qualy_session)

            # ---------------------------------
            # Participación del piloto
            # ---------------------------------

            triples.append(f"""
                :{participation_id} a sport:Participation,
                                        sport:CompetitorParticipation,
                                        sport:IndividualParticipation ;
                    sport:participationBy :{driver_id} .

                :{qualy_id} sport:participation :{participation_id} .
            """)

            # ---------------------------------
            # Vueltas del piloto
            # ---------------------------------

            driver_laps = laps[laps["Driver"] == driver]

            for _, lap in driver_laps.iterrows():

                lap_number = lap["LapNumber"]
                lap_time = 0 if pd.isna(lap["LapTime(s)"]) else lap["LapTime(s)"] 

                lap_id = self.make_lap_iri_id(driver, qualy_id, qualy_session, int(lap_number))

                triples.append(f"""
                    :{lap_id} a :Lap ;
                        :lapNumber "{lap_number}"^^xsd:decimal ;
                        :lapTime "{lap_time}"^^xsd:decimal .

                    :{participation_id}
                        :completesA :{lap_id} .
                """)

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

            INSERT DATA {{
                {"".join(triples)}
            }}
        """

        self.graphdb_client.update_graphdb(query)

    # PROBADO: FUNCIONA
    def add_infringements(self, infringements, gp_name: str, year: int, execute: bool = True):
        """Insert infrigements commited by drivers in a Qualy event. Receives the infragements and the Qualy id 
        where there where commited. Returns the query result from GraphDB"""
        triples = []
        qualy_id = self.make_qualy_iri_id(gp_name, year)
        errors = []

        for index, infringement_data in enumerate(infringements):

            driver_abbreviation = infringement_data["driver"]
            driver_id = self.drivers_dict.get(driver_abbreviation)

            if driver_id is None:
                raise ValueError(
                    f"No se encontró el piloto {driver_abbreviation}"
                )

            session = infringement_data.get("qualy_session")
            incident_type = infringement_data.get("incident")

            incident_id = self.make_incident_iri_id(qualy_id, driver_id, index + 1)
            infringement_id = self.make_infrigement_iri_id(incident_id)
            decision_id = self.make_decision_iri_id(incident_id)

            # Participación en la clasificación
            participation_id = self.make_driver_qualy_participation_iri_id(driver_id, qualy_id)

            # -----------------------------
            # TrackIncident
            # -----------------------------

            triples.append(f"""
                :{incident_id} a :TrackIncident ,
                                :{incident_type} ;
                            rdfs:label "{infringement_data.get("label")}" .

                :{participation_id} :involvedInA :{incident_id} .
            """)

            # -----------------------------
            # occurredIn
            # -----------------------------

            if session is not None and 1 <= int(session) <= 3:
                session_id = self.make_qualy_iri_id(gp_name, year, session)

                triples.append(f"""
                    :{incident_id}
                        :occurredIn :{session_id} .
                """)
            else:
                triples.append(f"""
                    :{incident_id}
                        :occurredIn :{qualy_id} .
                """)

            # -----------------------------
            # Decision
            # -----------------------------

            triples.append(f"""
                :{decision_id} a :Decision ;
                    :determines :{infringement_id} ;
                    :timeIssued "{infringement_data["timeIssued"]}"^^xsd:dateTime .

                :{infringement_id} a :DecisionOutcome .

                :{incident_id}
                    :stewardsDecision :{decision_id} .

            """)

            # -----------------------------
            # DecisionOutcome and Infringement
            # -----------------------------
            
            if infringement_data.get("decision") == f"Infringement":
                triples.append(f"""
                    :{infringement_id} a :Infringement ;
                        :committedBy :{participation_id} .
                """)

            elif infringement_data.get("decision") == f"NotInfringement":
                triples.append(f"""
                    :{infringement_id} a :NotInfringement .
                """)

            # -----------------------------
            # Sanction
            # -----------------------------

            sanction_data = infringement_data.get("sanction")

            if sanction_data is not None:
                sanction_id = self.make_sanction_iri_id(incident_id)
                try:
                    self.add_sanction(triples, sanction_id, decision_id, sanction_data)
                except ValueError as error:
                    errors.append(error)

        # INSERT DATA
        # El execute, es para el test en la netbook (en la de escritorio funciono siempre)
        # En "prod" anduvo en las dos, pero no asi el test
        if execute:
            query = f"""
                PREFIX : <{self.ONTO}>
                PREFIX sport: <{self.SPORT}>
                PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

                INSERT DATA {{
                    {"".join(triples)}
                }}
            """

            self.graphdb_client.update_graphdb(query)

            return errors
        
        return "".join(triples), errors


    def add_sanction(self, triples, sanction_id: str, decision_id: str, sanction_data: dict):
        """Insert a sanction if it one of the allowed. Receives the triples collection where to add the sanctions, 
        the decision over the track incident involved, and the sanction data."""
        sanction_type = sanction_data["type"]

        match sanction_type: 
            case "GridDropPositionsPenalty":
                try:
                    positions = int(sanction_data["positions"])
                except (ValueError, TypeError):
                    raise ValueError(
                        "Las posiciones de penalización deben estar expresadas numéricamente"
                    )

                if positions <= 0:
                    raise ValueError(
                        "Las posiciones de penalización deben ser un número positivo mayor a 0"
                    )

                triples.append(f"""
                    :{sanction_id} a :GridDropPositionsPenalty ;
                        :penaltyPositions "{positions}"^^xsd:integer .

                    :{decision_id}
                        :imposes :{sanction_id} .
                """)

            case "TimePenalty":
                try:
                    seconds = int(sanction_data["seconds"])
                except (ValueError, TypeError):
                    raise ValueError(
                        "Los segundos de penalización deben estar expresados numéricamente"
                    )
                    
                if seconds <= 0:
                    raise ValueError(
                        "Los segundos de penalización deben ser un número positivo mayor a 0"
                    )
                
                triples.append(f"""
                    :{sanction_id} a :TimePenalty ;
                        :penaltySeconds "{seconds}"^^xsd:decimal .

                    :{decision_id}
                        :imposes :{sanction_id} .
                """)

            case "SuperlicensePointsPenalty":
                try:
                    points = int(sanction_data["points"])
                    expires = datetime.fromisoformat(sanction_data["expires"])
                except (ValueError, TypeError):
                    raise ValueError(
                        "Los puntos de penalización en la superlicencia deben estar expresados numéricamente, y la fecha debe estar en formato ISO"
                    )
                    
                if points <= 0:
                    raise ValueError(
                        "Los puntos de penalización en la superlicencia deben ser un número positivo mayor a 0"
                    )
                
                triples.append(f"""
                    :{sanction_id} a :SuperlicensePointsPenalty ;
                        :penaltyPoints "{points}"^^xsd:integer ;
                        :penaltyExpires "{expires}"^^xsd:dateTime .

                    :{decision_id} :imposes :{sanction_id} .
                """)
                    
            case "DisqualificationPenalty":
                triples.append(f"""
                    :{sanction_id} a :DisqualificationPenalty .

                    :{decision_id}
                        :imposes :{sanction_id} .
                """)
            
            case _:
                raise ValueError(
                    f"Tipo de sanción desconocido: {sanction_type}"
                )


    def get_drivers_with_grid_penalty(self, gp_name: str, year: int):
        """Obtains the drivers that gained a grid drop penalty in the qualyfing for the Grand Prix received. Returns
        the query result"""
        qualy_id = self.make_qualy_event_iri_id(gp_name, year)

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>

            SELECT ?driver_participation ?qualy_position ?penalty_positions ?timeIssued
            WHERE {{
                :{qualy_id} sport:participation ?driver_participation .

                ?driver_participation a sport:IndividualParticipation ;
                    :qualifyingPosition ?qualy_position ;
                    :involvedInA ?track_incident .

                ?track_incident :stewardsDecision ?decision .

                ?decision :determines ?outcome ;
                    :imposes ?penalty ;
                    :timeIssued ?timeIssued .

                ?outcome a :Infringement ;
                    :committedBy ?driver_participation .

                ?penalty a :GridDropPositionsPenalty ;
                    :penaltyPositions ?penalty_positions .
            }}
            ORDER BY ASC(?timeIssued)

        """
        
        result = self.graphdb_client.query_graphdb(query)

        return [
            {
                "driver_participation": row["driver_participation"]["value"],
                "qualy_position": int(row["qualy_position"]["value"]),
                "penalty_positions": int(row["penalty_positions"]["value"]),
                "timeIssued": row["timeIssued"]["value"],
            }
            for row in result["results"]["bindings"]
        ]


    def get_drivers_with_disqualified_penalty(self, gp_name: str, year: int):
        """Obtains the drivers that gained a disqualified penalty in the qualyfing for the Grand Prix received. Returns
        the query result"""
        qualy_id = self.make_qualy_event_iri_id(gp_name, year)

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>

            SELECT ?driver_participation ?timeIssued
            WHERE {{
                :{qualy_id} sport:participation ?driver_participation .

                ?driver_participation a sport:IndividualParticipation ;
                    :involvedInA ?track_incident .

                ?track_incident :stewardsDecision ?decision .

                ?decision :determines ?outcome ;
                    :imposes ?penalty ;
                    :timeIssued ?timeIssued .

                ?outcome a :Infringement ;
                    :committedBy ?driver_participation .

                ?penalty a :DisqualificationPenalty .
            }}
            ORDER BY ASC(?timeIssued)

        """
        
        result = self.graphdb_client.query_graphdb(query)

        return [
            {
                "driver_participation": row["driver_participation"]["value"],
                "timeIssued": row["timeIssued"]["value"],
            }
            for row in result["results"]["bindings"]
        ]


    def get_qualy_positions(self, gp_name: str, year: int):
        """Obtains the local drivers and their qualifying positions."""
        qualy_id = self.make_qualy_event_iri_id(gp_name, year)

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            SELECT DISTINCT ?driver_participation ?driver_iri ?driver ?qualy_position
            WHERE {{
                :{qualy_id} sport:participation ?driver_participation .

                ?driver_participation a sport:IndividualParticipation ;
                    :qualifyingPosition ?qualy_position ;
                    sport:participationBy ?driver_iri .

                ?driver_iri a :F1Driver ;
                    rdfs:label ?driver .

                FILTER(
                    STRSTARTS(STR(?driver_iri), "{self.ONTO}")
                )
            }}
            ORDER BY ASC(?qualy_position)
        """

        result = self.graphdb_client.query_graphdb(query)

        return [
            {
                "driver_participation": row["driver_participation"]["value"],
                "driver_iri": row["driver_iri"]["value"],
                "driver": row["driver"]["value"],
                "qualy_position": int(row["qualy_position"]["value"]),
            }
            for row in result["results"]["bindings"]
        ]

    """
    def get_qualy_positions(self, gp_name: str, year: int):
        "Obtains the drivers and his positions in a qualyfing"
        qualy_id = self.make_qualy_event_iri_id(gp_name, year)

        query = f"
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            SELECT ?driver_participation ?driver ?qualy_position
            WHERE {{
                :{qualy_id} sport:participation ?driver_participation .

                ?driver_participation a sport:IndividualParticipation ;
                    :qualifyingPosition ?qualy_position ;
                    sport:participationBy ?driver_iri .

                ?driver_iri a :F1Driver ;
                    rdfs:label ?driver .
            }}
            ORDER BY ASC(?qualy_position)
        "

        result = self.graphdb_client.query_graphdb(query)

        return [
            {
                "driver_participation": row["driver_participation"]["value"],
                "driver": row["driver"]["value"],
                "qualy_position": int(row["qualy_position"]["value"]),
            }
            for row in result["results"]["bindings"]
        ]"""


    def get_drivers_out_107_rule(self, gp_name: str, year: int):
        """Obtains the drivers that couldn't reach a lap under 107% rule, or without a lap during qualyfing"""
        qualy_id = self.make_qualy_event_iri_id(gp_name, year)

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

            SELECT ?driver_participation ?timeIssued ?decision_outcome
            WHERE {{
                :{qualy_id} sport:participation ?driver_participation .

                ?driver_participation :involvedInA ?trackIncident .

                ?trackIncident a :FailedToAccomplish107Rule ;
                        :stewardsDecision ?decision .

                ?decision :timeIssued ?timeIssued ;
                    :determines ?decision_outcome .
            }}
        """

        result = self.graphdb_client.query_graphdb(query)

        return [
            {
                "participation": row["driver_participation"]["value"],
                "timeIssued": datetime.fromisoformat(row["timeIssued"]["value"]),
                "decision_outcome": row["decision_outcome"]["value"],
            }
            for row in result["results"]["bindings"]
        ]
        
    
    def delete_provisional_grid(self, gp_name: str, year: int):
        """Deletes the provisionalPosition property and value for a given Grand Prix"""
        qualy_id = self.make_qualy_event_iri_id(gp_name, year)
        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport:<{self.SPORT}>

            DELETE {{
                ?driver_participation :provisionalPosition ?position .
            }}    
            WHERE {{
                :{qualy_id} sport:participation ?driver_participation .
                ?driver_participation :provisionalPosition ?position .
            }}
        """

        self.graphdb_client.update_graphdb(query)


    def check_provisional_grid(self, gp_name: str, year: int):
        """Verify if it's been already calculated the provisional grid for a given Grand Prix"""
        qualy_id = self.make_qualy_event_iri_id(gp_name, year)
        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport:<{self.SPORT}>

            ASK {{
                :{qualy_id} sport:participation ?driver_participation .
                ?driver_participation :provisionalPosition ?position .
            }}
        """

        result = self.graphdb_client.query_graphdb(query)

        return result["boolean"]


    def get_provisional_grid(self, gp_name: str, year: int):
        """Obtains the provisional grid for a Grand Prix"""
        qualy_id = self.make_qualy_event_iri_id(gp_name, year)
        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport:<{self.SPORT}>

            SELECT ?driver_participation ?provisional_position 
            WHERE {{
                :{qualy_id} sport:participation ?driver_participation .
                ?driver_participation :provisionalPosition ?provisional_position .
            }}
        """
        
        result = self.graphdb_client.query_graphdb(query)

        return [{
                "driver_participation": row["driver_participation"]["value"],
                "provisional_position": int(row["provisional_position"]["value"]),
            }
            for row in result["results"]["bindings"]
        ]

     # Por ahora los pilotos que no cumplen la regla los agrego, ya que generalmente los dejan largar
    def add_provisional_grid(self, gp_name: str, year: int, add_107: bool = True):
        """Adds the provisional grid for a given Grand Prix"""
        if not self.qualy_session_exists(gp_name, year):
            raise ValueError(
                f"No se puede calcular la grilla provisional al Grand Prix o Gran Premio {gp_name} de la temporada {year}, ya que no existe una clasificacion a dicho evento"
            )

        if not self.qualy_results_exists(gp_name, year):
            raise ValueError(
                f"No se puede calcular la grilla provisional al Grand Prix o Gran Premio {gp_name} de la temporada {year}, ya que no hay resultados de la clasificacion al mimso aún"
            )

        if self.check_provisional_grid(gp_name, year):
            self.delete_provisional_grid(gp_name, year)

        triples = []
        qualifying_results = self.get_qualy_positions(gp_name, year)
        penalties = self.get_drivers_with_grid_penalty(gp_name, year)
        disqualified_drivers = self.get_drivers_with_disqualified_penalty(gp_name, year)
        drivers_without_position = self.get_drivers_out_107_rule(gp_name, year)
                
        # 1. Identificar las participaciones descalificadas
        disqualified_ids = {
            driver["driver_participation"]
            for driver in disqualified_drivers
        }

        # 2. Acumular las penalizaciones por piloto
        penalty_totals = {}

        for penalty in penalties:
            participation = penalty["driver_participation"]

            # La descalificación prevalece sobre las penalizaciones de puestos
            if participation in disqualified_ids:
                continue

            positions = int(penalty["penalty_positions"])

            penalty_totals[participation] = (
                penalty_totals.get(participation, 0) + positions
            )

        # 3. Construir los grupos a partir de los resultados de clasificación
        normal_grid = []
        major_penalties = []

        for row in qualifying_results:
            participation = row["driver_participation"]

            if participation in disqualified_ids:
                continue

            positions = penalty_totals.get(participation, 0)

            driver = {
                "participation": participation,
                "driver": row["driver"],
                "qualifying_position": row["qualy_position"],
                "penalty_positions": positions,
            }

            if positions >= 15:
                major_penalties.append(driver)
            else:
                normal_grid.append(driver)

        # 4. Separar pilotos penalizados y no penalizados
        reserved_drivers = []
        without_penalty = []

        for driver in normal_grid:

            if driver["penalty_positions"] > 0:
                driver["target_position"] = (
                    driver["qualifying_position"]
                    + driver["penalty_positions"]
                )
                reserved_drivers.append(driver)

            else:
                without_penalty.append(driver)


        # 5. Ordenar los penalizados por posición virtual
        # En caso de empate, prevalece quien clasificó mejor
        reserved_drivers.sort(
            key=lambda driver: (
                driver["target_position"],
                driver["qualifying_position"],
            )
        )


        # 6. Reservar posiciones para los penalizados
        reserved_positions = {}
        previous_position = 0

        for driver in reserved_drivers:

            target_position = max(
                driver["target_position"],
                previous_position + 1
            )

            reserved_positions[target_position] = driver
            previous_position = target_position


        # 7. Ordenar los no penalizados según su clasificación
        without_penalty.sort(
            key=lambda driver: driver["qualifying_position"]
        )


        # 8. Distribuir los no penalizados en las posiciones disponibles
        grid_positions = {}
        available_position = 1

        for driver in without_penalty:

            while available_position in reserved_positions:
                available_position += 1

            grid_positions[available_position] = driver
            available_position += 1


        # 9. Incorporar las posiciones reservadas
        grid_positions.update(reserved_positions)


        # 10. Construir la grilla definitiva
        grid = [
            grid_positions[position]
            for position in sorted(grid_positions)
        ]


        # 11. Agregar los pilotos con 15 o más posiciones de penalización
        major_penalties.sort(
            key=lambda driver: driver["qualifying_position"]
        )

        grid.extend(major_penalties)

        # 12. Agregar los pilotos sin posición por el 107 % o falta de tiempo 
        # Evitar duplicados si ya aparecen en otra consulta
        existing_ids = {driver["participation"] for driver in grid}

        drivers_without_position.sort(key=lambda driver: driver["timeIssued"])

        for driver in drivers_without_position:

            if add_107:
                participation = driver["participation"]

                decision_outcome = driver["decision_outcome"]
                triples.append(f"""
                    <{decision_outcome}> a :NotInfringement .
                """)

                if participation not in existing_ids and participation not in disqualified_ids:
                    grid.append({
                        "participation": participation,
                        "driver": driver.get("driver"),
                    })
                    existing_ids.add(participation)
            else:
                decision_outcome = driver["decision_outcome"]
                triples.append(f"""
                    <{decision_outcome}> a :Infringement .
                """)

        # 13. Agregar al final los descalificados que pueden largar
        for driver in disqualified_drivers:
            participation = driver["driver_participation"]

            if participation not in existing_ids:
                grid.append({
                    "participation": participation,
                    "driver": driver.get("driver"),
                })
                existing_ids.add(participation)

        # 14. Asignar posiciones consecutivas a la lista completa
        for position, driver in enumerate(grid, start=1):
            driver["provisional_position"] = position

            triples.append(f"""
                <{driver["participation"]}> :provisionalPosition"{position}"^^xsd:integer .
            """)

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            
            INSERT DATA {{
                {"".join(triples)}
            }}
        """

        return self.graphdb_client.update_graphdb(query)


    def check_starting_grid(self, gp_name: str, year: int):
        """Checks if there is already a starting"""
        qualy_id = self.make_qualy_event_iri_id(gp_name, year)
        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>

            ASK {{
                :{qualy_id} sport:participation ?driver_participation .
                ?driver_participation :finalPosition ?position .
            }}
        """

        result = self.graphdb_client.query_graphdb(query)
        
        return result["boolean"]


    def add_starting_grid(self, gp_name: str, year: int):
        """Add the definitive position where each driver will start a Grand Prix"""
        provisional_grid = self.get_provisional_grid(gp_name, year)
        triples = []

        for driver in provisional_grid:
            triples.append(f"""
                <{driver["driver_participation"]}> :finalPosition "{driver["provisional_position"]}"^^xsd:integer .
            """)

        query = f"""
            PREFIX : <{self.ONTO}>
            PREFIX sport: <{self.SPORT}>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            
            INSERT DATA {{
                {"".join(triples)}
            }}
        """

        return self.graphdb_client.update_graphdb(query)
