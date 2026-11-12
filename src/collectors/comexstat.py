"""Coleta exportações e importações estaduais pela API pública do Comex Stat."""
from datetime import date
import time

import requests

API_URL = "https://api-comexstat.mdic.gov.br/general"
STATE_CODE = 21
FIRST_PERIOD = "1997-01"
REQUEST_INTERVAL_SECONDS = 60


def _request_flow(flow, end_period):
    payload = {
        "flow": flow,
        "monthDetail": True,
        "period": {"from": FIRST_PERIOD, "to": end_period},
        "filters": [{"filter": "state", "values": [STATE_CODE]}],
        "details": ["state"],
        "metrics": ["metricFOB"],
    }

    for attempt in range(3):
        response = requests.post(API_URL, json=payload, timeout=90)
        if response.status_code == 429 and attempt < 2:
            retry_after = response.headers.get("Retry-After")
            try:
                delay = float(retry_after) if retry_after else 60 * (2 ** attempt)
            except ValueError:
                delay = 60 * (2 ** attempt)
            time.sleep(max(0, min(delay, 120)))
            continue
        response.raise_for_status()
        return response.json(), response.url

    raise RuntimeError(f"Comex Stat limitou a consulta de {flow} após novas tentativas")


def _parse_flow(payload, source_url):
    if not payload.get("success"):
        raise ValueError(f"Comex Stat não confirmou a consulta: {payload.get('message')}")
    rows = (payload.get("data") or {}).get("list")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Comex Stat não retornou dados mensais")

    observations = []
    for row in rows:
        year = int(row["year"])
        month = int(row["monthNumber"])
        if not 1 <= month <= 12:
            raise ValueError(f"Mês inválido retornado pelo Comex Stat: {month}")
        value = float(row["metricFOB"]) / 1_000_000
        observations.append((f"{year:04d}-{month:02d}-01", value, source_url))
    return sorted(observations, key=lambda observation: observation[0])


def _fetch_flow(flow, end_period):
    payload, source_url = _request_flow(flow, end_period)
    return _parse_flow(payload, source_url)


def fetch_all():
    """Retorna valores mensais em US$ milhões para os três indicadores de comércio."""
    end_period = date.today().strftime("%Y-%m")
    exports = _fetch_flow("export", end_period)
    time.sleep(REQUEST_INTERVAL_SECONDS)
    imports = _fetch_flow("import", end_period)

    export_values = {period: value for period, value, _ in exports}
    import_values = {period: value for period, value, _ in imports}
    source_url = exports[0][2]
    common_periods = sorted(export_values.keys() & import_values.keys())
    if not common_periods:
        raise ValueError("Comex Stat não retornou meses comuns para exportação e importação")

    return {
        "exportacoes": exports,
        "importacoes": imports,
        "saldo_comercial": [
            (period, export_values[period] - import_values[period], source_url)
            for period in common_periods
        ],
    }
