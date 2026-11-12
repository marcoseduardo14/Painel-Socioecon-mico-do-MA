"""Coleta indicadores estaduais pela API pública do SIDRA/IBGE."""
from datetime import date

import requests

from src.collectors.sidra_config import BASE_URL, PERIODS, SERIES, STATE_CODE


def _parse_value(raw_value, scale):
	if "," in raw_value:
		raw_value = raw_value.replace(".", "").replace(",", ".")
	return float(raw_value) / scale


def _reference_date(period_code, period_type):
	if period_type == "quarterly":
		year, quarter = int(period_code[:4]), int(period_code[4:])
		return date(year, (quarter - 1) * 3 + 1, 1).isoformat()
	if len(period_code) == 6:
		return date(int(period_code[:4]), int(period_code[4:]), 1).isoformat()
	return date(int(period_code), 1, 1).isoformat()


def fetch(indicator_id):
	series = SERIES[indicator_id]
	classification = f"/{series['classifications']}" if series.get("classifications") else ""
	url = f"{BASE_URL}/t/{series['table']}/n3/{STATE_CODE}/v/{series['variable']}/p/last%20{PERIODS}{classification}"
	response = requests.get(url, timeout=30)
	response.raise_for_status()

	rows = response.json()[1:]
	observations = []
	for row in rows:
		raw_value = row["V"]
		if raw_value == "-":
			continue
		value = _parse_value(raw_value, series["scale"])
		observations.append((_reference_date(row["D3C"], series.get("period_type", "annual")), value, response.url))

	if not observations:
		raise ValueError(f"SIDRA não retornou valores para {indicator_id}")
	return observations


def fetch_municipalities(indicator_id):
	series = SERIES[indicator_id]
	if not series.get("municipal", True):
		return []
	geography = f"in n3 {STATE_CODE}".replace(" ", "%20")
	classification = f"/{series['classifications']}" if series.get("classifications") else ""
	url = f"{BASE_URL}/t/{series['table']}/n6/{geography}/v/{series['variable']}/p/last%20{PERIODS}{classification}"
	response = requests.get(url, timeout=30)
	response.raise_for_status()

	observations = []
	for row in response.json()[1:]:
		raw_value = row["V"]
		if raw_value == "-":
			continue
		value = _parse_value(raw_value, series["scale"])
		observations.append((
			_reference_date(row["D3C"], series.get("period_type", "annual")),
			value, response.url, row["D1N"], row.get("D1C"),
		))

	if not observations:
		raise ValueError(f"SIDRA não retornou dados municipais para {indicator_id}")
	return observations
