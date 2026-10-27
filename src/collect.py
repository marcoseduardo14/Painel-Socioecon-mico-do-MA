"""Executa os coletores ativos e registra sucessos e falhas."""
from src.collectors.bcb import SERIES, fetch
from src.collectors.sidra import SERIES as SIDRA_SERIES, fetch as fetch_sidra, fetch_municipalities
from src.collectors.siconfi import fetch_all as fetch_siconfi
from src.database import Database
from pathlib import Path

def main():
    db = Database(Path(__file__).parents[1] / "data" / "painel.db"); db.initialize()
    failures = []
    for indicator in SERIES:
        run_id = db.start_run("Banco Central do Brasil")
        try:
            observations = fetch(indicator)
            if not observations:
                raise ValueError("A API não retornou observações")
            db.delete_observations(indicator, "Maranhão")
            db.delete_demo_observations(indicator, "Brasil")
            for raw_date, value, url in observations:
                day, month, year = raw_date.split("/")
                db.upsert(indicator, f"{year}-{month}-{day}", value, url, run_id, municipality="Brasil")
            db.finish_run(run_id, "success")
            print(f"[OK] BCB {indicator}: {len(observations)} observações")
        except Exception as exc:
            db.finish_run(run_id, "failed", str(exc))
            failures.append((indicator, exc))
            print(f"[FALHA] BCB {indicator}: {exc}")

    for indicator in SIDRA_SERIES:
        run_id = db.start_run("IBGE/SIDRA")
        try:
            observations = fetch_sidra(indicator)
            if not observations:
                raise ValueError("A API não retornou observações estaduais")
            municipal_observations = fetch_municipalities(indicator) if SIDRA_SERIES[indicator].get("municipal", True) else []
            db.delete_demo_observations(indicator, "Maranhão")
            for reference_date, value, url in observations:
                db.upsert(indicator, reference_date, value, url, run_id, municipality="Maranhão")
            for reference_date, value, url, municipality in municipal_observations:
                db.upsert(indicator, reference_date, value, url, run_id, municipality=municipality)
            db.finish_run(run_id, "success")
            print(f"[OK] SIDRA {indicator}: {len(observations)} estaduais, {len(municipal_observations)} municipais")
        except Exception as exc:
            db.finish_run(run_id, "failed", str(exc))
            failures.append((indicator, exc))
            print(f"[FALHA] SIDRA {indicator}: {exc}")

    run_id = db.start_run("Tesouro Nacional/SICONFI")
    try:
        financial_series = fetch_siconfi()
        for indicator, observations in financial_series.items():
            db.delete_demo_observations(indicator, "Maranhão")
            for reference_date, value, url in observations:
                db.upsert(indicator, reference_date, value, url, run_id, municipality="Maranhão")
        db.finish_run(run_id, "success")
        print(f"[OK] SICONFI arrecadação: {len(financial_series['arrecadacao'])} bimestres; ICMS: {len(financial_series['icms'])} meses")
    except Exception as exc:
        db.finish_run(run_id, "failed", str(exc))
        failures.append(("siconfi", exc))
        print(f"[FALHA] SICONFI: {exc}")

    if failures:
        print(f"Coleta concluída com {len(failures)} falha(s); as demais fontes foram processadas.")
        raise SystemExit(1)
    else:
        print("Coleta oficial concluída sem falhas.")

if __name__ == "__main__": main()
