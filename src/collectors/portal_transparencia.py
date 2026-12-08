"""Coleta transferências federais e convênios do Portal da Transparência."""
from datetime import date, datetime
import os

import requests


BASE_URL = "https://api.portaldatransparencia.gov.br"
TRANSFERS_URL = f"{BASE_URL}/api-de-dados/despesas/recursos-recebidos"
CONVENIOS_URL = f"{BASE_URL}/api-de-dados/convenios"
PORTAL_SOURCE_URL = "https://portaldatransparencia.gov.br/"
REQUEST_TIMEOUT = 90


def _headers():
    api_key = os.getenv("PORTAL_TRANSPARENCIA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "Portal da Transparência exige chave API; defina PORTAL_TRANSPARENCIA_API_KEY"
        )
    return {"Authorization": api_key}


def _request(url, params):
    for attempt in range(3):
        response = requests.get(
            url,
            params=params,
            headers=_headers(),
            timeout=REQUEST_TIMEOUT,
        )
        if response.status_code == 429 and attempt < 2:
            continue
        if response.status_code in (401, 403):
            raise RuntimeError(
                "Chave API do Portal da Transparência inválida ou sem autorização"
            )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError("Resposta inesperada do Portal da Transparência")
        return payload
    raise RuntimeError("Portal da Transparência limitou a consulta após novas tentativas")


def _paginate(url, base_params):
    rows = []
    for page in range(1, 101):
        payload = _request(url, {**base_params, "pagina": page})
        if not payload:
            break
        rows.extend(payload)
        if len(payload) < 100:
            break
    return rows


def _month_range(months=24):
    end = date.today().replace(day=1)
    if months < 1:
        raise ValueError("O período deve conter pelo menos um mês")
    offset = months - 1
    raw = end.year * 12 + end.month - 1 - offset
    first_year, month_zero_based = divmod(raw, 12)
    first_month = month_zero_based + 1
    return date(first_year, first_month, 1), end


def _mm_yyyy(value):
    return f"{value.month:02d}/{value.year}"


def fetch_transfers():
    start, end = _month_range()
    rows = _paginate(TRANSFERS_URL, {
        "mesAnoInicio": _mm_yyyy(start),
        "mesAnoFim": _mm_yyyy(end),
        "uf": "MA",
    })
    totals = {}
    for row in rows:
        year_month = str(row.get("anoMes", "")).strip()
        if len(year_month) == 6:
            reference = f"{year_month[:4]}-{year_month[4:]}-01"
        else:
            continue
        try:
            totals[reference] = totals.get(reference, 0.0) + float(row["valor"])
        except (KeyError, TypeError, ValueError):
            continue

    observations = [
        (reference, value / 1_000_000, TRANSFERS_URL)
        for reference, value in sorted(totals.items())
    ]
    if not observations:
        raise ValueError("Portal da Transparência não retornou transferências federais para o Maranhão")
    return observations


def fetch_agreements():
    start, end = _month_range()
    rows = _paginate(CONVENIOS_URL, {
        "dataInicial": start.strftime("%d/%m/%Y"),
        "dataFinal": end.strftime("%d/%m/%Y"),
        "uf": "MA",
    })
    totals = {}
    for row in rows:
        raw_date = row.get("dataReferencia") or row.get("dataInicioVigencia")
        if not isinstance(raw_date, str):
            continue
        try:
            parsed = datetime.strptime(raw_date[:10], "%d/%m/%Y").date()
        except ValueError:
            continue
        reference = parsed.replace(day=1).isoformat()
        try:
            totals[reference] = totals.get(reference, 0.0) + float(row.get("valor", 0))
        except (TypeError, ValueError):
            continue

    observations = [
        (reference, value / 1_000_000, CONVENIOS_URL)
        for reference, value in sorted(totals.items())
    ]
    if not observations:
        raise ValueError("Portal da Transparência não retornou convênios federais para o Maranhão")
    return observations


def fetch_all():
    return {
        "transferencias": fetch_transfers(),
        "convenios": fetch_agreements(),
    }
