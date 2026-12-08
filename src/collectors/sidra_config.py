"""Configuração das séries estaduais disponíveis na API SIDRA/IBGE."""

SERIES = {
	"pib": {"table": 5938, "variable": 37, "scale": 1000},
	"populacao": {"table": 6579, "variable": 9324, "scale": 1},
	"desemprego": {"table": 4099, "variable": 4099, "scale": 1, "period_type": "quarterly"},
	"renda": {"table": 5436, "variable": 5932, "scale": 1, "period_type": "quarterly"},
	"pobreza": {"table": 5877, "variable": 9948, "scale": 1, "municipal": False},
	"escolaridade": {"table": 7113, "variable": 10267, "scale": 1, "classifications": "c2/6794/c58/2795", "municipal": False},
	"mortalidade_infantil": {"table": 3834, "variable": 1940, "scale": 1, "municipal": False},
	"saneamento": {"table": 6835, "variable": 10107, "scale": 1, "municipal": False},
}

STATE_CODE = "21"
PERIODS = 5
BASE_URL = "https://apisidra.ibge.gov.br/values"
