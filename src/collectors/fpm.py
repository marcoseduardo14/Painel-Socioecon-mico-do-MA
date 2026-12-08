"""Coleta a distribuição mensal do FPM por município publicada pelo Tesouro."""
from decimal import Decimal, InvalidOperation
from io import BytesIO

import pandas as pd
import requests

DATASET_URL = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/"
    "3b5a779d-78f5-4602-a6b7-23ece6d60f27/resource/"
    "d69ff32a-6681-4114-81f0-233bb6b17f58/download/fpm-por-municipio.csv"
)
SOURCE_PAGE_URL = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/"
    "transferencias-obrigatorias-da-uniao-por-municipio/resource/"
    "d69ff32a-6681-4114-81f0-233bb6b17f58"
)
EXPECTED_MUNICIPALITIES = 217


def latest_version():
    response = requests.head(DATASET_URL, allow_redirects=True, timeout=30)
    response.raise_for_status()
    etag = response.headers.get("ETag")
    if etag:
        return f"etag:{etag}"
    last_modified = response.headers.get("Last-Modified")
    return f"last-modified:{last_modified}" if last_modified else None


def _parse_amount(raw_value):
    value = str(raw_value).strip()
    if value in {"", "-", "–", "—"}:
        return None
    normalized = value.replace("\xa0", "").replace(".", "").replace(",", ".")
    try:
        amount = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"Valor inválido no CSV do FPM: {raw_value!r}") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError(f"Valor inválido no CSV do FPM: {raw_value!r}")
    return amount


def _parse_csv(content):
    frame = pd.read_csv(
        BytesIO(content),
        sep=";",
        encoding="cp1252",
        dtype=str,
        keep_default_na=False,
    )
    required_columns = {"COD_MUN", "UF", "Mês"}
    if not required_columns.issubset(frame.columns):
        raise ValueError("Cabeçalho do CSV do FPM mudou; coleta interrompida")
    year_columns = sorted(
        (column for column in frame.columns if column.isdigit() and len(column) == 4),
        key=int,
    )
    if not year_columns:
        raise ValueError("CSV do FPM não contém colunas anuais")

    maranhao = frame.loc[frame["UF"].str.strip().str.upper() == "MA"].copy()
    if maranhao.empty:
        raise ValueError("CSV do FPM não contém municípios do Maranhão")

    maranhao["COD_MUN"] = maranhao["COD_MUN"].str.strip()
    if maranhao["COD_MUN"].eq("").any():
        raise ValueError("CSV do FPM contém município sem código")
    municipalities = set(maranhao["COD_MUN"])
    if len(municipalities) != EXPECTED_MUNICIPALITIES:
        raise ValueError(
            "Cobertura municipal inesperada no CSV do FPM: "
            f"{len(municipalities)} códigos; esperados {EXPECTED_MUNICIPALITIES}"
        )
    months = pd.to_numeric(maranhao["Mês"], errors="coerce")
    if months.isna().any() or not months.between(1, 12).all():
        raise ValueError("CSV do FPM contém mês de referência inválido")
    maranhao["_month"] = months.astype(int)
    if maranhao.duplicated(["COD_MUN", "_month"]).any():
        raise ValueError("CSV do FPM contém município e mês duplicados")

    totals = []
    available_years = []
    for year in year_columns:
        monthly = {}
        for month in range(1, 13):
            rows = maranhao.loc[maranhao["_month"] == month, ["COD_MUN", year]]
            amounts = [
                (code, _parse_amount(value))
                for code, value in rows.itertuples(index=False, name=None)
            ]
            valid = [(code, amount) for code, amount in amounts if amount is not None]
            if not valid:
                continue
            monthly[month] = (
                frozenset(code for code, _ in valid),
                sum((amount for _, amount in valid), Decimal(0)),
            )

        if not monthly:
            continue
        available_years.append(int(year))
        municipality_sets = {codes for codes, _ in monthly.values()}
        if len(municipality_sets) != 1:
            raise ValueError(f"Cobertura municipal incompleta no FPM de {year}")
        available_months = sorted(monthly)
        if available_months != list(range(1, available_months[-1] + 1)):
            raise ValueError(f"Meses de referência incompletos no FPM de {year}")
        if len(available_months) < 12 and year != year_columns[-1]:
            raise ValueError(f"Ano incompleto no CSV do FPM: {year}")

        for month, (_, total) in monthly.items():
            totals.append(
                (f"{year}-{month:02d}-01", float(total / Decimal("1000000")))
            )

    if not totals:
        raise ValueError("CSV do FPM não contém valores mensais para o Maranhão")
    if available_years != list(range(available_years[0], available_years[-1] + 1)):
        raise ValueError("CSV do FPM contém lacunas entre anos publicados")
    return [
        (reference_date, value, SOURCE_PAGE_URL)
        for reference_date, value in sorted(totals)
    ]


def fetch():
    response = requests.get(DATASET_URL, timeout=(15, 120))
    response.raise_for_status()
    return _parse_csv(response.content)
