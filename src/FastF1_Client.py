import fastf1
from fastf1.core import Session, Laps
#from fastf1.utils import pd

class FastF1QualifyClient:
    qualy_session: Session


    def __init__(self, gp: str, year: int):
        self.qualy_session = fastf1.get_session(year, gp, "Q")
        #print(fastf1.Cache.get_cache_info())
        if not self.qualy_session:
            self = None


    def get_event_name(self) -> str:
        return self.qualy_session.event.EventName


    def get_event_year(self) -> int:
        return self.qualy_session.event.year


    def get_qualy_laps(self, qualy: int = None):
        """Returns Q1, Q2, Q3 laps, or all classification laps."""
        self.qualy_session.load()
        if qualy in (1, 2, 3):

            q1, q2, q3 = self.qualy_session.laps.split_qualifying_sessions()
            match qualy:
                case 1:
                    laps = q1
                case 2:
                    laps = q2
                case 3:
                    laps = q3

            laps = laps.copy() # Hago que sea una copia para que no tire un warning de pandas, porque sino modifica el dataframe original
            laps.loc[:, "LapTime(s)"] = laps["LapTime"].dt.total_seconds()

            return laps

        return self.qualy_session.laps


    def get_final_classification(self):
        """Returns a Pandas table with the Position, Abbreviation, Full Name and Team Name of the qualifying classification"""
        self.qualy_session.load()
        return self.qualy_session.results.copy()[["Position", "Abbreviation", "Q1", "Q2", "Q3", "FullName", "TeamName"]]
    
"""   
client = FastF1QualifyClient("Brasil", 2025)

print(client.get_final_classification())"""