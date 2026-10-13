from SPARQLWrapper import SPARQLWrapper, JSON, POST, POSTDIRECTLY

class GraphDBClient:
    def __init__(self, url=None):
        self.endpoint = url or "http://localhost:7200/repositories/F1-Ontology"
        self.sparql = SPARQLWrapper(self.endpoint)
        self.update_endpoint = self.endpoint + "/statements"

    def query_graphdb(self, query: str):
        """Execute ASK and SELECT queries"""
        self.sparql.setQuery(query)
        self.sparql.setReturnFormat(JSON)
        self.sparql.setMethod(POST)
        self.sparql.setRequestMethod("urlencoded")

        return self.sparql.query().convert()

    def update_graphdb(self, query: str):
        """Execute update queries, like UPDATE, INSERT, etc."""
        updater = SPARQLWrapper(self.update_endpoint)
        updater.setQuery(query)
        updater.setMethod(POST)
        updater.setRequestMethod(POSTDIRECTLY)

        return updater.query().convert()