"""Coleta a série decenal do IDHM publicada no portal Data IMESC."""
import math

import requests

BASE_URL = "https://dataimesc.imesc.ma.gov.br"
INDICATOR_ID = 875
EXPECTED_MUNICIPALITIES = 217


def _get_json(endpoint, params):
    response = requests.get(
        f"{BASE_URL}/{endpoint}",
        params=params,
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError(f"Resposta inválida do Data IMESC em {endpoint}")
    return payload, response.url


def _index_value(values, year, geography):
    try:
        value = float(values[year])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"IDHM sem valor válido para {geography} em {year}") from exc
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError(f"IDHM fora do intervalo 0-1 para {geography} em {year}")
    return value


def fetch():
    details, _ = _get_json("getDetailsIndicators", {"id": INDICATOR_ID})
    name = details.get("name")
    raw_years = details.get("years")
    if (
        str(details.get("id")) != str(INDICATOR_ID)
        or not isinstance(name, str)
        or "IDHM" not in name
        or details.get("frequency_name") != "Decenal"
    ):
        raise ValueError("A definição do indicador IDHM no Data IMESC mudou")
    if not isinstance(raw_years, list) or not raw_years:
        raise ValueError("Anos de referência inválidos para o IDHM no Data IMESC")
    years = {str(year) for year in raw_years}
    if any(not year.isdigit() or len(year) != 4 for year in years):
        raise ValueError("Anos de referência inválidos para o IDHM no Data IMESC")
    years = sorted(years, key=int)

    first_year, last_year = years[0], years[-1]
    state_params = {
        "id": INDICATOR_ID,
        "scope": 3,
        "from": first_year,
        "to": last_year,
    }
    municipal_params = {**state_params, "scope": 4}
    state_data, state_url = _get_json("getData", state_params)
    municipal_data, municipal_url = _get_json("getData", municipal_params)

    state_series = state_data.get("values")
    state_values = state_series.get("MA") if isinstance(state_series, dict) else None
    if not isinstance(state_values, dict):
        raise ValueError("O Data IMESC não retornou o IDHM estadual do Maranhão")

    geocodes = municipal_data.get("geocode")
    municipal_values = municipal_data.get("values")
    if not isinstance(geocodes, dict) or not isinstance(municipal_values, dict):
        raise ValueError("O Data IMESC não retornou a abrangência municipal do IDHM")
    if (
        len(geocodes) != EXPECTED_MUNICIPALITIES
        or set(geocodes) != set(municipal_values)
    ):
        raise ValueError(
            "Cobertura municipal inesperada no IDHM do Data IMESC: "
            f"{len(municipal_values)} códigos; esperados {EXPECTED_MUNICIPALITIES}"
        )

    observations = []
    for year in years:
        reference_date = f"{year}-01-01"
        state_value = _index_value(state_values, year, "Maranhão")
        observations.append(
            (reference_date, state_value, state_url, "Maranhão", "21")
        )
        for code in sorted(geocodes):
            municipality_name = geocodes[code]
            if not isinstance(municipality_name, str) or not municipality_name.strip():
                raise ValueError(f"Nome ausente no código municipal {code} do IDHM")
            value = _index_value(municipal_values[code], year, municipality_name.strip())
            observations.append(
                (
                    reference_date, value, municipal_url,
                    f"{municipality_name.strip()} - MA", str(code),
                )
            )
    return observations
