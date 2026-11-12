"""Executa os coletores ativos e registra sucessos e falhas."""
from pathlib import Path

from src.collectors.bcb import SERIES, fetch
from src.collectors.comexstat import fetch_all as fetch_comexstat
from src.collectors.sidra import SERIES as SIDRA_SERIES, fetch as fetch_sidra, fetch_municipalities
from src.collectors.siconfi import fetch_all as fetch_siconfi
from src.database import Database
from src.quality import validate_observations


def _records(indicator, observations, source, municipality):
    rows = []
    for raw_date, value, url, *extra in observations:
        reference_date = raw_date
        if source == "Banco Central do Brasil":
            day, month, year = raw_date.split("/")
            reference_date = f"{year}-{month}-{day}"
        municipal_name = extra[0] if extra else municipality
        municipality_code = extra[1] if len(extra) > 1 else ("21" if municipality == "Maranhão" else None)
        rows.append({
            "indicator_id": indicator,
            "date": reference_date,
            "value": value,
            "source_url": url,
            "municipality": municipal_name,
            "municipality_code": municipality_code,
        })
    return rows


def _store_series(db, run_id, rows):
    warnings = validate_observations(rows)
    for row in rows:
        row["run_id"] = run_id
    db.upsert_many(rows)
    return warnings


def main():
    db = Database(Path(__file__).parents[1] / "data" / "painel.db")
    db.initialize()
    failures = []
    for indicator in SERIES:
        run_id = db.start_run(f"Banco Central do Brasil: {indicator}")
        try:
            observations = fetch(indicator)
            rows = _records(indicator, observations, "Banco Central do Brasil", "Brasil")
            warnings = _store_series(db, run_id, rows)
            db.finish_run(run_id, "success", " ".join(warnings))
            print(f"[OK] BCB {indicator}: {len(observations)} observações")
        except Exception as exc:
            db.finish_run(run_id, "failed", str(exc))
            failures.append((indicator, exc))
            print(f"[FALHA] BCB {indicator}: {exc}")

    for indicator in SIDRA_SERIES:
        run_id = db.start_run(f"IBGE/SIDRA: {indicator}")
        try:
            observations = fetch_sidra(indicator)
            municipal_observations = fetch_municipalities(indicator) if SIDRA_SERIES[indicator].get("municipal", True) else []
            rows = _records(indicator, observations, "IBGE/SIDRA", "Maranhão")
            rows.extend(_records(indicator, municipal_observations, "IBGE/SIDRA", "Maranhão"))
            warnings = _store_series(db, run_id, rows)
            db.finish_run(run_id, "success", " ".join(warnings))
            print(f"[OK] SIDRA {indicator}: {len(observations)} estaduais, {len(municipal_observations)} municipais")
        except Exception as exc:
            db.finish_run(run_id, "failed", str(exc))
            failures.append((indicator, exc))
            print(f"[FALHA] SIDRA {indicator}: {exc}")

    run_id = db.start_run("Tesouro Nacional/SICONFI: arrecadacao, icms")
    try:
        financial_series = fetch_siconfi()
        rows = []
        for indicator, observations in financial_series.items():
            rows.extend(_records(indicator, observations, "Tesouro Nacional/SICONFI", "Maranhão"))
        warnings = validate_observations(rows)
        for row in rows:
            row["run_id"] = run_id
        db.upsert_many(rows)
        db.finish_run(run_id, "success", " ".join(warnings))
        print(f"[OK] SICONFI arrecadação: {len(financial_series['arrecadacao'])} bimestres; ICMS: {len(financial_series['icms'])} meses")
    except Exception as exc:
        db.finish_run(run_id, "failed", str(exc))
        failures.append(("siconfi", exc))
        print(f"[FALHA] SICONFI: {exc}")

    run_id = db.start_run("Comex Stat: exportacoes, importacoes, saldo_comercial")
    try:
        trade_series = fetch_comexstat()
        rows = []
        for indicator, observations in trade_series.items():
            rows.extend(_records(indicator, observations, "Comex Stat", "Maranhão"))
        warnings = validate_observations(rows)
        for row in rows:
            row["run_id"] = run_id
        db.upsert_many(rows)
        db.finish_run(run_id, "success", " ".join(warnings))
        print(
            f"[OK] Comex Stat exportações: {len(trade_series['exportacoes'])} meses; "
            f"importações: {len(trade_series['importacoes'])}; "
            f"saldo: {len(trade_series['saldo_comercial'])}"
        )
    except Exception as exc:
        db.finish_run(run_id, "failed", str(exc))
        failures.append(("comexstat", exc))
        print(f"[FALHA] Comex Stat: {exc}")

    if failures:
        print(f"Coleta concluída com {len(failures)} falha(s); as demais fontes foram processadas.")
        raise SystemExit(1)
    else:
        print("Coleta oficial concluída sem falhas.")

if __name__ == "__main__": main()
