"""Coletor de séries do SGS/BCB usando endpoint público JSON."""
from datetime import date, timedelta
import requests

SERIES = {"selic": 432, "cambio_usd": 1, "ipca": 433, "credito_pf": 20542}
BASE_URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados"

def fetch(indicator_id, days=365):
    code = SERIES[indicator_id]
    start = (date.today() - timedelta(days=days)).strftime("%d/%m/%Y")
    end = date.today().strftime("%d/%m/%Y")
    url = BASE_URL.format(code=code)
    response = requests.get(url, params={"formato": "json", "dataInicial": start, "dataFinal": end}, timeout=30)
    response.raise_for_status()
    return [(row["data"], float(row["valor"].replace(",", ".")), response.url) for row in response.json()]
