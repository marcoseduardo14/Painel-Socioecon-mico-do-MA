"""Coleta a frota mensal publicada pelo Ministério dos Transportes."""
import csv
import io
import json
import re
import tempfile
import unicodedata
import zipfile
from collections import defaultdict
from datetime import date
from math import isfinite
from pathlib import Path

import requests

PACKAGE_URL = "https://dados.transportes.gov.br/api/3/action/package_show"
PACKAGE_ID = "registro-nacional-de-veiculos-automotores-renavam"
INFRACTIONS_PACKAGE_ID = "registro-nacional-de-infracoes-de-transito-renainf"
ASSET_PATH = Path(__file__).parents[2] / "assets" / "ma_municipalities.geojson"
MONTHS = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4,
    "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
    "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}


def _normalize(value):
    normalized = unicodedata.normalize("NFKD", value)
    return "".join(char for char in normalized if not unicodedata.combining(char)).strip().casefold()


def _decode_csv_text(content):
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("csv", content, 0, len(content), "codificacao nao suportada")


def _parse_infractions_matrix(text):
    rows = csv.reader(io.StringIO(text), delimiter=",")
    try:
        state_headers = next(rows)
    except StopIteration:
        return 0
    state_index = None
    for index, header in enumerate(state_headers):
        if _normalize(header) == "maranhao":
            state_index = index
            break
    if state_index is None:
        return 0

    total = 0
    next(rows, None)
    for row in rows:
        if len(row) <= state_index:
            continue
        raw_quantity = row[state_index].strip()
        if not raw_quantity:
            continue
        try:
            total += int(raw_quantity.replace(".", "").replace(",", "").replace("-", ""))
        except ValueError:
            continue
    return total


def _resource_period(resource):
    description = _normalize(resource.get("description", ""))
    match = re.search(r"\bmes de ([a-z]+) de (\d{4})\b", description)
    if not match or match.group(1) not in MONTHS:
        return None
    return int(match.group(2)), MONTHS[match.group(1)]


def _latest_resource(payload):
    if not payload.get("success"):
        raise ValueError(f"RENAVAM não confirmou a consulta: {payload.get('error')}")
    resources = payload.get("result", {}).get("resources", [])
    dated_resources = [
        (period, resource)
        for resource in resources
        if resource.get("state") == "active"
        and str(resource.get("format", "")).upper() == "ZIP"
        and (period := _resource_period(resource)) is not None
    ]
    if not dated_resources:
        raise ValueError("RENAVAM não publicou arquivo ZIP mensal identificável")
    _, resource = max(dated_resources, key=lambda item: item[0])
    if not resource.get("id") or not resource.get("url"):
        raise ValueError("Recurso mais recente do RENAVAM sem identificador ou URL")
    return resource


def _municipalities():
    geojson = json.loads(ASSET_PATH.read_text(encoding="utf-8"))
    return {
        _normalize(feature["properties"]["name"]): (
            feature["properties"]["name"],
            str(feature["properties"]["code"]),
        )
        for feature in geojson["features"]
    }


def _parse_fleet_archive(archive_path, source_url, period):
    municipalities = _municipalities()
    totals = defaultdict(float)
    municipality_names = {}
    expected_headers = {
        "UF", "Município", "Marca Modelo", "Ano Fabricação Veículo CRV", "Qtd. Veículos",
    }

    with zipfile.ZipFile(archive_path) as archive:
        text_files = [
            member for member in archive.infolist()
            if member.filename.lower().endswith((".txt", ".csv"))
        ]
        if len(text_files) != 1:
            raise ValueError("Arquivo RENAVAM deve conter exatamente uma tabela TXT/CSV")
        with archive.open(text_files[0]) as binary_stream:
            text_stream = io.TextIOWrapper(binary_stream, encoding="utf-8-sig", newline="")
            reader = csv.DictReader(text_stream, delimiter=";")
            if set(reader.fieldnames or []) != expected_headers:
                raise ValueError("Cabeçalho do arquivo RENAVAM mudou; coleta interrompida")
            for row in reader:
                if _normalize(row["UF"]) != "maranhao":
                    continue
                municipality = row["Município"].strip()
                municipality_key = _normalize(municipality)
                try:
                    quantity = float(row["Qtd. Veículos"].strip().replace(",", "."))
                except (AttributeError, ValueError) as exc:
                    raise ValueError("Quantidade inválida no arquivo RENAVAM") from exc
                if not isfinite(quantity) or quantity < 0:
                    raise ValueError("Quantidade inválida no arquivo RENAVAM")
                municipality_names.setdefault(municipality_key, municipality)
                totals[municipality_key] += quantity

    if not totals:
        raise ValueError("Arquivo RENAVAM não contém veículos para o Maranhão")

    if period is None:
        raise ValueError("Não foi possível identificar o mês de referência do arquivo RENAVAM")
    year, month = period
    reference_date = date(year, month, 1).isoformat()
    observations = []
    for municipality_key, quantity in sorted(totals.items()):
        name, code = municipalities.get(
            municipality_key,
            (municipality_names[municipality_key], None),
        )
        observations.append(
            (reference_date, quantity, source_url, f"{name} - MA", code)
        )
    observations.append((reference_date, sum(totals.values()), source_url, "Maranhão", "21"))
    return observations


def fetch_fleet():
    response = requests.get(
        PACKAGE_URL, params={"id": PACKAGE_ID}, timeout=30,
    )
    response.raise_for_status()
    resource = _latest_resource(response.json())
    return str(resource["id"]), resource


def download_fleet(resource):
    """Baixa e agrega o arquivo mensal mais recente para o estado e municípios."""
    period = _resource_period(resource)
    with tempfile.TemporaryDirectory(prefix="painel-renavam-") as temporary_directory:
        archive_path = Path(temporary_directory) / "renavam.zip"
        with requests.get(resource["url"], stream=True, timeout=(15, 300)) as response:
            response.raise_for_status()
            with archive_path.open("wb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        output.write(chunk)
        return _parse_fleet_archive(archive_path, resource["url"], period)


def _infractions_resource_period(resource):
    name = _normalize(str(resource.get("name", "")))
    match = re.search(r"\b(\d{1,2})[- ](\d{4})\b", name)
    if match:
        month = int(match.group(1))
        year = int(match.group(2))
    else:
        match = re.search(r"\b(janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)\s+(?:de\s+)?(\d{4})\b", name)
        if not match:
            return None
        month = MONTHS[match.group(1)]
        year = int(match.group(2))
    if not 1 <= month <= 12:
        return None
    return year, month


def fetch_infractions():
    response = requests.get(PACKAGE_URL, params={"id": INFRACTIONS_PACKAGE_ID}, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if not payload.get("success"):
        raise ValueError(f"RENAINF não confirmou a consulta: {payload.get('error')}")

    dated_resources = []
    for resource in payload.get("result", {}).get("resources", []):
        if (
            resource.get("state") == "active"
            and str(resource.get("format", "")).upper() == "CSV"
            and "Quantidade" in str(resource.get("name", ""))
            and (period := _infractions_resource_period(resource)) is not None
        ):
            dated_resources.append((period, resource))
    if not dated_resources:
        raise ValueError("RENAINF não publicou CSV mensal identificável")

    _, resource = max(dated_resources, key=lambda item: item[0])
    if not resource.get("id") or not resource.get("url"):
        raise ValueError("Recurso mais recente do RENAINF sem identificador ou URL")

    with requests.get(resource["url"], timeout=(15, 120)) as csv_response:
        csv_response.raise_for_status()
        text = _decode_csv_text(csv_response.content)

    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    normalized_headers = {_normalize(header): header for header in (reader.fieldnames or [])}
    uf_header = normalized_headers.get("uf")
    quantity_header = normalized_headers.get("quantidade")
    total = 0
    if uf_header and quantity_header:
        for row in reader:
            if _normalize(row[uf_header]) != "maranhao":
                continue
            try:
                quantity = int(str(row[quantity_header]).strip())
            except (TypeError, ValueError) as exc:
                raise ValueError("Quantidade inválida no arquivo RENAINF") from exc
            if quantity < 0:
                raise ValueError("Quantidade inválida no arquivo RENAINF")
            total += quantity
    else:
        total = _parse_infractions_matrix(text)

    if total == 0:
        raise ValueError("Arquivo RENAINF não contém infrações para o Maranhão")
    year, month = _infractions_resource_period(resource)
    return str(resource["id"]), date(year, month, 1).isoformat(), total, resource["url"]
