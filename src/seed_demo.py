"""Preenche o MVP com séries sintéticas claramente identificadas.

Estes dados existem apenas para permitir que todas as telas e filtros sejam avaliados
antes da ativação dos conectores oficiais. Coletas reais substituem a mesma chave
(indicador, município, data) quando estiverem disponíveis.
"""
from calendar import monthrange
from datetime import date, timedelta
from pathlib import Path

from src.catalog import CATALOG, NATIONAL_INDICATORS
from src.database import Database

BASE_VALUES = {
    "selic": 11.5, "cambio_usd": 5.1, "credito_pf": 28500, "pib": 145000,
    "ipca": 0.45, "desemprego": 8.6, "populacao": 7080000, "arrecadacao": 1800,
    "icms": 950, "fpm": 420, "idh": 0.64, "desenvolvimento": 0.58,
    "transferencias": 870, "convenios": 110, "pd_projetos": 230, "bolsas": 1700,
    "frota": 1980000, "infracoes": 10400, "turistas": 168000, "receita_turismo": 290,
    "exportacoes": 350, "importacoes": 92, "saldo_comercial": 258,
    "empregos_formais": 2100, "renda": 1920, "pobreza": 49.0, "escolaridade": 42.0,
    "mortalidade_infantil": 16.5, "leitos": 13400, "saneamento": 37.0, "energia": 680000,
}

def shift_months(base: date, months: int) -> date:
    raw = base.year * 12 + base.month - 1 + months
    year, month = divmod(raw, 12)
    month += 1
    return date(year, month, min(base.day, monthrange(year, month)[1]))

def timeline(frequency: str):
    today = date.today()
    if frequency == "Diária":
        return [today - timedelta(days=index * 7) for index in range(52)][::-1]
    if frequency == "Mensal":
        return [shift_months(today.replace(day=1), -index) for index in range(36)][::-1]
    if frequency == "Trimestral":
        return [shift_months(today.replace(day=1), -index * 3) for index in range(20)][::-1]
    return [date(today.year - index, 1, 1) for index in range(8)][::-1]

def main():
    db = Database(Path(__file__).parents[1] / "data" / "painel.db")
    db.initialize()
    run = db.start_run("demonstração local")
    try:
        for position, indicator in enumerate(CATALOG):
            base = BASE_VALUES[indicator["id"]]
            points = timeline(indicator["frequency"])
            municipality = "Brasil" if indicator["id"] in NATIONAL_INDICATORS else "Maranhão"
            if municipality == "Brasil":
                db.delete_demo_observations(indicator["id"], "Maranhão")
            for index, reference in enumerate(points):
                # Tendência suave + sazonalidade, sem pretensão de representar valores oficiais.
                rate = 0.006 + (position % 5) * 0.002
                seasonality = base * 0.025 * __import__("math").sin(index / 3.3 + position)
                value = max(0, base * (1 + rate * index) + seasonality)
                db.upsert_demo(
                    indicator["id"], reference.isoformat(), round(value, 4), run,
                    municipality=municipality,
                )
        db.finish_run(run, "success", "Séries sintéticas para os 31 indicadores; não são dados oficiais")
    except Exception as exc:
        db.finish_run(run, "failed", str(exc))
        raise
if __name__ == "__main__": main()
