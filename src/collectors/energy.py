"""Coleta o consumo mensal por UF publicado pela EPE."""
from datetime import date, datetime
from io import BytesIO
import math

import pandas as pd
import requests

DATASET_URL = (
    "https://www.epe.gov.br/pt/publicacoes-dados-abertos/dados-abertos/"
    "dados-do-consumo-mensal-de-energia-eletrica"
)
WORKBOOK_URL = (
    "https://www.epe.gov.br/_layouts/download.aspx?"
    "sourceURL=%2Fsites-pt%2Fpublicacoes-dados-abertos%2Fdados-abertos%2F"
    "Documents%2FDados_abertos_Consumo_Mensal.xlsx"
)
SHEET_NAME = "CONSUMO E NUMCONS SAM UF"
REQUIRED_COLUMNS = ["Data", "UF", "Consumo"]


def latest_version():
    response = requests.head(WORKBOOK_URL, allow_redirects=True, timeout=30)
    response.raise_for_status()
    etag = response.headers.get("ETag")
    if etag:
        return f"etag:{etag}"
    last_modified = response.headers.get("Last-Modified")
    return f"last-modified:{last_modified}" if last_modified else None


def _reference_date(value):
    if isinstance(value, (date, datetime)):
        parsed = value
    else:
        try:
            numeric_date = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Data inválida na planilha da EPE: {value!r}") from exc
        if not math.isfinite(numeric_date) or not numeric_date.is_integer():
            raise ValueError(f"Data inválida na planilha da EPE: {value!r}")
        try:
            parsed = datetime.strptime(f"{int(numeric_date):08d}", "%Y%m%d")
        except ValueError as exc:
            raise ValueError(f"Data inválida na planilha da EPE: {value!r}") from exc
    if parsed.day != 1:
        raise ValueError(f"Data mensal inválida na planilha da EPE: {value!r}")
    return parsed.strftime("%Y-%m-01")


def _parse_workbook(content):
    frame = pd.read_excel(
        BytesIO(content),
        sheet_name=SHEET_NAME,
        usecols=REQUIRED_COLUMNS,
        engine="openpyxl",
    )
    totals = {}
    for raw_date, state, raw_value in frame.itertuples(index=False, name=None):
        if str(state).strip().upper() != "MA":
            continue
        reference_date = _reference_date(raw_date)
        try:
            value = float(raw_value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Consumo inválido na planilha da EPE") from exc
        if not math.isfinite(value):
            raise ValueError("Consumo inválido na planilha da EPE")
        totals[reference_date] = totals.get(reference_date, 0.0) + value

    if not totals:
        raise ValueError("A planilha da EPE não contém consumo para o Maranhão")
    return [
        (reference_date, value, DATASET_URL)
        for reference_date, value in sorted(totals.items())
    ]


def fetch():
    response = requests.get(WORKBOOK_URL, timeout=(15, 120))
    response.raise_for_status()
    return _parse_workbook(response.content)
