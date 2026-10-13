import json
from src.rdf_builder import RDFClient
from src.FastF1_Client import FastF1QualifyClient
from src.graphdb_client import GraphDBClient
from pathlib import Path
import json


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
rdf_client = RDFClient()

def load_grid(season: int):

    """Load a JSON with drivers and teams info of a F1 Season"""

    try:
        with open(
            DATA_DIR / f"parrilla_f1_{season}.json",
            encoding="utf-8"
        ) as file:
            parrilla = json.load(file)

    except FileNotFoundError:
        raise ValueError(
            f"No existe la parrilla correspondiente a la temporada {season}"
        )

    except json.JSONDecodeError as error:
        raise ValueError(
            f"El JSON de la temporada {season} no es válido "
            f"(línea {error.lineno}, columna {error.colno})"
        )

    for team in parrilla["teams"]:
        for driver in team["drivers"]:
            rdf_client.add_driver_with_team(
                driver["name"],
                team["name"],
                parrilla["season"]
            )

    return f"La parrila inicial para la temporada {season} de la Formula 1 fue añadida al grafo"


def load_infringements(file_name: str):
    """Load a JSON with infringements for a Grand Prix Qualyfing"""
    try:
        with open(DATA_DIR / file_name, encoding="utf-8") as file:
            return json.load(file)

    except FileNotFoundError:
        raise ValueError(f"No existe el archivo {file_name}")

    except json.JSONDecodeError as error:
        raise ValueError(
            f"El archivo {file_name} no contiene un JSON válido "
            f"(línea {error.lineno}, columna {error.colno})"
        )


def add_driver(driver_name: str):
    """Add a driver in the graph if it does not exist"""
    driver = rdf_client.search_driver(driver_name)
    if not driver["results"]["bindings"]:
        driver_id = rdf_client.add_driver(driver_name)
        return f"El piloto {driver_name} ha sido agregado al grafo bajo el ID {driver_id}"
    else:
        return f"El piloto {driver_name} ya existe en el grafo bajo el ID {rdf_client.make_iri_id(driver_name)}"


def add_team(team_name: str):
    """Add a team in the graph if does not exist"""
    team = rdf_client.search_team(team_name)
    if not team["results"]["bindings"]:
        team_id = rdf_client.add_team(team_name)
        return f"La escuderia {team_name} ha sido agregada al grafo bajo el ID {team_id}"
    else:
        return f"La escuderia {team_name} ya existe en el grafo bajo el ID {rdf_client.make_iri_id(team_name)}"


def add_membresy_with_team(driver_name: str, team_name: str, year: int):
    """Add a membresy that associate a driver with a team for a specific year"""
    team = rdf_client.search_team(team_name)
    
    if not team["results"]["bindings"]:
        return f"La escuderia {team_name} no existe en el grafo"

    driver = rdf_client.search_driver(driver_name)

    if not driver["results"]["bindings"]:
        return f"El piloto {driver_name} no existe en el grafo"

    membresy = rdf_client.search_driver_membresy_to_team(driver_name, team_name, year)
    
    if membresy["results"]["bindings"]:
        return f"La asociacion de {driver_name} con la escuderia {team_name} para el año {year} ya se encuentra en el grafo, bajo el id {rdf_client.make_membresy_iri_id(driver_name, team_name, year)}"
    else:
        membership_id = rdf_client.add_membresy(driver_name, team_name, year)
        return f"La asociacion de {driver_name} con la escuderia {team_name} para el año {year} ha sido agregada al grafo con el ID {membership_id}"


def add_season(year: int):
    """Add a F1 season for his year"""
    try:
        season_id = rdf_client.add_f1_season(year)
        return f"Se ha añadido la temporada {year} de la Formula 1 bajo el ID {season_id}"
    except ValueError as error:
        return f"No se ha añadido la temporada {year} de la Formula 1 por la siguiente razón: {error.args}"


# Basicamente, esta funcion es una recopìlacion de todas las anteriores, añade todo si no existe, obviamente bajo las reglas
def add_driver_with_team(driver_name: str, team_name: str, year: int):
    """Add a driver, a team and his association, even if any of them not exist"""
    membership_id = rdf_client.add_driver_with_team(driver_name, team_name, year)
    return f"Se ha añadido el piloto {driver_name}, la escuderia {team_name} y su asociacion, bajo el ID {membership_id}"


def add_grand_prix(gp_name: str, year: int):
    """Add a Grand Prix of the Formula 1 by the name of it and it's season"""
    fastf1_client = FastF1QualifyClient(gp_name, year)

    if not fastf1_client:
        return f"No existe un Gran Premio o Grand Prix de Formula 1 con el nombre {gp_name} o la temporada {year}"

    if not rdf_client.f1_season_exists(year):
        return f"No se ha añadido el Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, debido a que no existe la temporada {fastf1_client.get_event_year()} de la Formula 1 en el grafo"
    
    if rdf_client.search_competition_phase(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha añadido el Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que el mismo ya existe en el grafo, su ID es {rdf_client.make_gp_iri_id(fastf1_client.get_event_name(), fastf1_client.get_event_year())}"

    gp_id = rdf_client.add_competition_phase(fastf1_client.get_event_name(), fastf1_client.get_event_year())
    return f"Se ha añadido el Gran Premio o Grand Prix {fastf1_client.get_event_name()} de la Formula 1 bajo el ID {gp_id}"


def add_qualy(gp_name: str, year: int):
    """Add the qualy event, sessions, final resutls, and all the laps of the drivers for a Grand Prix already in the graph, if there aren't already qualy event and sessions for the Grand Prix"""
    fastf1_client = FastF1QualifyClient(gp_name, year)

    if not fastf1_client:
        return f"No existe un Gran Premio o Grand Prix de Formula 1 con el nombre {gp_name} o la temporada {year}"
    
    if not rdf_client.f1_season_exists(fastf1_client.get_event_year()):
        return f"No se ha añadido el evento y sesiones de clasificación al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, debido a que no existe la temporada {fastf1_client.get_event_year()} de la Formula 1 en el grafo"

    if not rdf_client.search_competition_phase(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha añadido el evento y sesiones de clasificación al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que el Gran Premio o Grand Prix no existe en el grafo"

    if rdf_client.qualy_session_exists(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha añadido el evento y sesiones de clasificación al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que existe en el grafo un evento de clasificación para dicho Gran Premio o Grand Prix"

    if rdf_client.qualy_results_exists(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha añadido el evento y sesiones de clasificación al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que existen las sesiones y resultados de clasificación para dicho Gran Premio o Grand Prix"


    grid = fastf1_client.get_final_classification()
    rdf_client.add_qualy_result(grid, fastf1_client.get_event_name(), fastf1_client.get_event_year())
    """rdf_client.add_qualy_sessions(fastf1_client.get_event_name(), fastf1_client.get_event_year())

    q1_laps = fastf1_client.get_qualy_laps(1)
    q2_laps = fastf1_client.get_qualy_laps(2)
    q3_laps = fastf1_client.get_qualy_laps(3)

    rdf_client.add_qualy_session_laps(q1_laps, fastf1_client.get_event_name(), fastf1_client.get_event_year(), 1)
    rdf_client.add_qualy_session_laps(q2_laps, fastf1_client.get_event_name(), fastf1_client.get_event_year(), 2)
    rdf_client.add_qualy_session_laps(q3_laps, fastf1_client.get_event_name(), fastf1_client.get_event_year(), 3)"""

    #return f"Se han añadido el evento de clasificación, los resultados finales, las sesiones y las vueltas dadas por los pilotos para la clasificacion al Grand Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}"
    return f"Se han añadido el evento de clasificación y los resultados finales de los pilotos para la clasificacion al Grand Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}"


def add_infringments_in_qualy(gp_name: str, year: int):
    """Add the infringments ocurred during a qualy event (Note: the ingringements are loaded bia JSON in the 
    'data' directory, it must be created a JSON by the format 'infringements_{gp_name_id}_{year}.json' and following 
    the format. Example for spanish grand prix 2026: infringements_spanish_grand_prix_2026.json)"""

    fastf1_client = FastF1QualifyClient(gp_name, year)
    
    if not fastf1_client:
        return f"No existe un Gran Premio o Grand Prix de Formula 1 con el nombre {gp_name} o la temporada {year}"
    
    if not rdf_client.f1_season_exists(fastf1_client.get_event_year()):
        return f"No se han añadido las infracciones de la clasificación al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, debido a que no existe la temporada {fastf1_client.get_event_year()} de la Formula 1 en el grafo"

    if not rdf_client.search_competition_phase(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se han añadido las infracciones de la clasificación al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que el Gran Premio o Grand Prix no existe en el grafo"

    if not rdf_client.qualy_session_exists(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se han añadido las infracciones de la clasificación al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que no existe en el grafo un evento de clasificación para dicho Gran Premio o Grand Prix"

    if not rdf_client.qualy_results_exists(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se han añadido las infracciones de la clasificación al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que no existen las sesiones y resultados de clasificación para dicho Gran Premio o Grand Prix"


    file_name = f"infringements_{rdf_client.make_gp_iri_id(fastf1_client.get_event_name(), fastf1_client.get_event_year())}.json"
    infringements = load_infringements(file_name)

    result = rdf_client.add_infringements(infringements, fastf1_client.get_event_name(), fastf1_client.get_event_year())

    if len(result) > 0:
        return f"Han ocurrido errores al ingresar las infracciones: {"".join(result)}"

    return f"Se han añadido las infracciones del archivo {file_name}"


def add_provisional_grid(gp_name: str, year: int):
    """Add the provisional grid for a Grand Prix having in count the track incidents and their penalties in the qualyfing"""
    fastf1_client = FastF1QualifyClient(gp_name, year)
            
    if not fastf1_client:
        return f"No existe un Gran Premio o Grand Prix de Formula 1 con el nombre {gp_name} o la temporada {year}"
    
    if not rdf_client.f1_season_exists(fastf1_client.get_event_year()):
        return f"No se ha calculado la grilla de partida provisional al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, debido a que no existe la temporada {fastf1_client.get_event_year()} de la Formula 1 en el grafo"

    if not rdf_client.search_competition_phase(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha calculado la grilla de partida provisional al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que el Gran Premio o Grand Prix no existe en el grafo"

    if not rdf_client.qualy_session_exists(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha calculado la grilla de partida provisional al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que no existe en el grafo un evento de clasificación para dicho Gran Premio o Grand Prix"

    if not rdf_client.qualy_results_exists(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha calculado la grilla de partida provisional al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que no existen las sesiones y resultados de clasificación para dicho Gran Premio o Grand Prix"

    if rdf_client.check_starting_grid(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha calculado la grilla de partida provisional al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que se ha definido una grilla de partida definitiva"


    rdf_client.add_provisional_grid(fastf1_client.get_event_name(), fastf1_client.get_event_year())

    return f"Se ha añadido la grilla provisional para el Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}"


def add_starting_grid(gp_name: str, year: int):
    """Add the starting grid for a Grand Prix if the provisional postions have been calculated"""
    fastf1_client = FastF1QualifyClient(gp_name, year)
        
    if not fastf1_client:
        return f"No existe un Gran Premio o Grand Prix de Formula 1 con el nombre {gp_name} o la temporada {year}"
    
    if not rdf_client.f1_season_exists(fastf1_client.get_event_year()):
        return f"No se ha calculado la grilla de partida al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, debido a que no existe la temporada {fastf1_client.get_event_year()} de la Formula 1 en el grafo"

    if not rdf_client.search_competition_phase(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha calculado la grilla de partida al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que el Gran Premio o Grand Prix no existe en el grafo"

    if not rdf_client.qualy_session_exists(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha calculado la grilla de partida al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que no existe en el grafo un evento de clasificación para dicho Gran Premio o Grand Prix"

    if not rdf_client.qualy_results_exists(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha calculado la grilla de partida al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, ya que no existen las sesiones y resultados de clasificación para dicho Gran Premio o Grand Prix"

    if not rdf_client.check_provisional_grid(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"No se ha calculado la grilla de partida al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, debido a que no se han calculado las posiciones provisionales"

    if rdf_client.check_starting_grid(fastf1_client.get_event_name(), fastf1_client.get_event_year()):
        return f"Ya existe una grilla de partida al Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}, por lo que no es posible recalcularla"

    rdf_client.add_starting_grid(fastf1_client.get_event_name(), fastf1_client.get_event_year())

    return f"Se ha agregado la grilla de salida para el Gran Premio o Grand Prix {fastf1_client.get_event_name()} para la temporada {fastf1_client.get_event_year()}"

def show_menu():
    while True:
        print("\n===== F1 KNOWLEDGE GRAPH =====")
        print("1. Temporadas")
        print("2. Pilotos y equipos")
        print("3. Grandes Premios")
        print("4. Clasificación")
        print("0. Salir")

        option = input("Seleccione una opción: ")

        if option == "1":
            season_menu()

        elif option == "2":
            driver_team_menu()

        elif option == "3":
            grand_prix_menu()

        elif option == "4":
            qualifying_menu()

        elif option == "0":
            print("Saliendo...")
            break

        else:
            print("Opción inválida.")


def season_menu():
    while True:
        print("\n===== TEMPORADAS =====")
        print("1. Agregar temporada")
        print("2. Cargar parrilla de una temporada")
        print("0. Volver")

        option = input("Seleccione una opción: ")

        try:
            if option == "1":
                year = int(input("Año de la temporada: "))
                print(add_season(year))

            elif option == "2":
                year = int(input("Año de la temporada: "))
                print(load_grid(year))

            elif option == "0":
                break

            else:
                print("Opción inválida.")

        except (ValueError, FileNotFoundError, json.JSONDecodeError) as error:
            print(f"Error: {error}")


def driver_team_menu():
    while True:
        print("\n===== PILOTOS Y EQUIPOS =====")
        print("1. Agregar piloto")
        print("2. Agregar equipo")
        print("3. Agregar membresía")
        #print("4. Agregar piloto con equipo")
        print("0. Volver")

        option = input("Seleccione una opción: ")

        try:
            if option == "1":
                driver = input("Nombre del piloto: ")
                print(add_driver(driver))

            elif option == "2":
                team = input("Nombre del equipo: ")
                print(add_team(team))

            elif option == "3":
                driver = input("Nombre del piloto: ")
                team = input("Nombre del equipo: ")
                year = int(input("Año: "))

                print(add_membresy_with_team(driver, team, year))

            elif option == "0":
                break

            else:
                print("Opción inválida.")

        except ValueError as error:
            print(f"Error: {error}")


def grand_prix_menu():
    while True:
        print("\n===== GRANDES PREMIOS =====")
        print("1. Agregar Grand Prix")
        print("0. Volver")

        option = input("Seleccione una opción: ")

        try:
            if option == "1":
                gp = input("Grand Prix: ")
                year = int(input("Año: "))

                print(add_grand_prix(gp, year))

            elif option == "0":
                break

            else:
                print("Opción inválida.")

        except Exception as error:
            print(f"Error: {error}")


def qualifying_menu():
    while True:
        print("\n===== CLASIFICACIÓN =====")
        print("1. Cargar clasificación completa")
        print("2. Cargar infracciones de clasificación")
        print("3. Calcular posiciones provisionales de largada")
        print("4. Confirmar posiciones de largada")
        print("0. Volver")

        option = input("Seleccione una opción: ")

        try:
            if option == "1":
                gp = input("Grand Prix: ")
                year = int(input("Año: "))

                print(add_qualy(gp, year))

            elif option == "2":
                gp = input("Grand Prix: ")
                year = int(input("Año: "))

                print(add_infringments_in_qualy(gp, year))

            elif option =="3":
                print("Aviso: al confirmar la acción, la grilla provisional será creada para el Grand Prix o Gran Premio que ingrese en base a las penalizaciones ocurridas durante la clasifiación al mismo. Esta es posible de recalcular en caso de que se añadan nuevas infracciones")
                print("¿Desea proseguir?")

                confirmacion = input("Si/No: ")

                if confirmacion == "Si":
                    gp = input("Grand Prix: ")
                    year = int(input("Año: "))

                    print(add_provisional_grid(gp, year))

            elif option == "4":
                print("ADVERTENCIA: al confirmar la acción, la grilla de largada será creada para el Grand Prix o Gran Premio que ingrese y NO se podrá modificar")
                print("¿Desea proseguir?")

                confirmacion = input("Si/No: ")

                if confirmacion == "Si":
                    gp = input("Grand Prix: ")
                    year = int(input("Año: "))

                    print(add_starting_grid(gp, year))

                else:
                    print("Cancelando acción ...")

            elif option == "0":
                break

            else:
                print("Opción inválida.")

        except (ValueError, FileNotFoundError, json.JSONDecodeError) as error:
            print(f"Error: {error}")

        except Exception as error:
            print(f"Error inesperado: {error}")


def main():

    while True:
        show_menu()

        option = input("Seleccione una opción: ").strip()

        match option:

            case "1":
                season_menu()

            case "2":
                driver_team_menu()

            case "3":
                grand_prix_menu()

            case "4":
                qualifying_menu()

            case "5":
                # Más adelante:
                # infringement_menu()
                print("Gestión de infracciones.")

            case "0":
                print("Saliendo...")
                break

            case _:
                print("Opción inválida.")


main()

"""

            elif option == "4":
                driver = input("Nombre del piloto: ")
                team = input("Nombre del equipo: ")
                year = int(input("Año: "))

                print(add_driver_with_team(driver, team, year))


#load_data(2024)
#load_data(2025)
#load_data(2026)

if not rdf_client.qualy_session_exists("Spanish Grand Prix", 2026):
    gp = rdf_client.add_competition_phase("Spanish Grand Prix", 2026)
    gp = rdf_client.add_qualy_sessions("Spanish Grand Prix", 2026)
    print("Se añadio la qualy al GP")
else:
    print("La qualy al GP ya existe")


fastf1_client = FastF1QualifyClient(gp="Spanish Grand Prix", year=2026)
rdf_client.add_qualy_result(fastf1_client.get_final_classification(), "Spanish Grand Prix", 2026)
q1_laps = fastf1_client.get_qualy_laps(1)
rdf_client.add_qualy_session_laps(q1_laps, "Spanish Grand Prix", 2026, 1)
q2_laps = fastf1_client.get_qualy_laps(2)
rdf_client.add_qualy_session_laps(q2_laps, "Spanish Grand Prix", 2026, 2)
q3_laps = fastf1_client.get_qualy_laps(3)
rdf_client.add_qualy_session_laps(q3_laps, "Spanish Grand Prix", 2026, 3)

infragements = [
    {
        "driver": "SAI",
        "qualy_session": "1",
        "infringement": "YellowFlagInfringement",
        "label": "Yellow flag infringement",
        "decision": "NotInfringement",
        "sanction": None
    },
    {
        "driver": "NOR",
        "qualy_session": "3",
        "infringement": "RedFlagInfringement",
        "label": "Red flag infringement",
        "decision": "Infringement",
        "sanction": {
            "type": "GridDropPositionsPenalty",
            "positions": 3
        }
    },
    {
        "driver": "LEC",
        "qualy_session": "2",
        "infringement": "ImpedingInfringement",
        "label": "Impeding another driver during a qualifying lap",
        "decision": "Infringement",
        "sanction": {
            "type": "GridDropPositionsPenalty",
            "positions": 3
        }
    },
    {
        "driver": "HAM",
        "qualy_session": "1",
        "infringement": "TrackLimitsInfringement",
        "label": "Exceeding track limits during a qualifying lap",
        "decision": "Infringement",
        "sanction": None
    },
    {
        "driver": "VER",
        "qualy_session": "3",
        "infringement": "ImpedingInfringement",
        "label": "Alleged impeding during a qualifying lap",
        "decision": "NotInfringement",
        "sanction": None
    },
    {
        "driver": "ALO",
        "qualy_session": "2",
        "infringement": "UnsafeReleaseInfringement",
        "label": "Unsafe release in the pit lane during qualifying",
        "decision": "Infringement",
        "sanction": {
            "type": "TimePenalty",
            "seconds": 5
        }
    },
    {
        "driver": "PIA",
        "qualy_session": "3",
        "infringement": "PitLaneSpeedingInfringement",
        "label": "Exceeding the pit lane speed limit",
        "decision": "Infringement",
        "sanction": {
            "type": "TimePenalty",
            "seconds": 5
        }
    },
    {
        "driver": "RUS",
        "qualy_session": "1",
        "infringement": "UnsportingBehaviourInfringement",
        "label": "Alleged unsporting behaviour during qualifying",
        "decision": "Infringement",
        "sanction": {
            "type": "SuperlicensePointsPenalty",
            "points": 1
        }
    }
]

rdf_client.add_infringements(infragements, "Spanish Grand Prix", 2026)












Este fragmento estaba en rdfclient, pero le corresponde a main estp

def verify_driver_in_graph(self):
    qualy_results = self.fastf1_client.get_final_classification()

        for result in qualy_results:
            driver_team_association = self.graphdb_client.verify_driver_with_team(result["FullName"], result["TeamName"])

            if not driver_team_association:
                self.add_driver_with_team(result["FullName"], result["TeamName"])

            self.add_qualy_participation(result["TeamName"])
            self.add_qualy_result(result["FullName"])
"""

"""
Este fragmento corresponde a la adicion de las clasificaciones (add_qualy_sessions), estaba en rdfclient, pero le corresponde a main

        # 1. Temporada
        season_uri = self.search_f1_season(year)

        if not season_uri:
            season_uri = self.add_f1_season(year)

        # 2. Evento
        event_uri = self.search_event(event_name, season_uri)

        if not event_uri:
            event_uri = self.add_event(event_name, season_uri)

        # 3. Sesión de clasificación
        qualy_exists = self.qualy_session_exists(event_uri)

        if qualy_exists:
            raise ValueError(
                f"Ya existe una sesión de clasificación para {event_name} {year}"
            )

"""