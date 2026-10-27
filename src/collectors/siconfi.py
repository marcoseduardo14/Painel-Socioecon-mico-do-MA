"""Coleta receita e ICMS estaduais na API oficial do SICONFI/RREO."""
from datetime import date
from time import monotonic, sleep

import requests

BASE_URL = "https://apidatalake.tesouro.gov.br/ords/cdwhprd/siconfi/tt/rreo"
STATE_CODE = 21
REQUEST_INTERVAL = 1.0
_last_request = 0.0


def _report(year, period, annex):
	global _last_request
	wait = REQUEST_INTERVAL - (monotonic() - _last_request)
	if wait > 0:
		sleep(wait)
	response = requests.get(BASE_URL, params={
		"an_exercicio": year,
		"nr_periodo": period,
		"co_tipo_demonstrativo": "RREO",
		"co_esfera": "E",
		"id_ente": STATE_CODE,
		"no_anexo": annex,
	}, timeout=60)
	_last_request = monotonic()
	response.raise_for_status()
	return response.json().get("items", []), response.url


def _latest_report(annex):
	today = date.today()
	first_year = today.year
	last_period = min(6, (today.month + 1) // 2)
	for year in range(first_year, first_year - 3, -1):
		period_limit = last_period if year == first_year else 6
		for period in range(period_limit, 0, -1):
			items, url = _report(year, period, annex)
			if items:
				return year, period, items, url
	raise ValueError(f"SICONFI não publicou {annex} para o Maranhão nos últimos três exercícios")


def _period_reference(year, period):
	return date(year, period * 2, 1).isoformat()


def _month_reference(year, period, offset):
	month_index = year * 12 + period * 2 - 1 - offset
	year, month_index = divmod(month_index, 12)
	return date(year, month_index + 1, 1).isoformat()


def fetch_all():
	"""Retorna receita acumulada por bimestre e ICMS por mês."""
	year, latest_period, latest_items, latest_url = _latest_report("RREO-Anexo 01")
	revenue = []
	for period in range(1, latest_period + 1):
		if period == latest_period:
			items, url = latest_items, latest_url
		else:
			items, url = _report(year, period, "RREO-Anexo 01")
		row = next((item for item in items if
			item.get("cod_conta") == "ReceitasExcetoIntraOrcamentarias" and
			item.get("coluna") == "Até o Bimestre (c)"), None)
		if row and row.get("valor") is not None:
			revenue.append((_period_reference(year, period), float(row["valor"]) / 1_000_000, url))

	icms_items, icms_url = _report(year, latest_period, "RREO-Anexo 03")
	icms = []
	for row in icms_items:
		if row.get("cod_conta") != "ICMSLiquidoExcetoTransferenciasEFUNDEB":
			continue
		column = row.get("coluna", "")
		if column == "<MR>":
			offset = 0
		elif column.startswith("<MR-") and column.endswith(">"):
			offset = int(column[4:-1])
		else:
			continue
		if row.get("valor") is not None:
			icms.append((_month_reference(year, latest_period, offset), float(row["valor"]) / 1_000_000, icms_url))

	revenue.sort(key=lambda observation: observation[0])
	icms.sort(key=lambda observation: observation[0])
	if not revenue or not icms:
		raise ValueError("SICONFI não retornou receita e ICMS realizados para o Maranhão")
	return {"arrecadacao": revenue, "icms": icms}