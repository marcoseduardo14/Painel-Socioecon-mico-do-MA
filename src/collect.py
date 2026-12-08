"""Executa os coletores ativos e registra sucessos e falhas."""
from pathlib import Path

from src.collectors.bcb import SERIES, fetch
from src.collectors.comexstat import fetch_all as fetch_comexstat
from src.collectors.energy import fetch as fetch_energy, latest_version as energy_latest_version
from src.collectors.fpm import fetch as fetch_fpm, latest_version as fpm_latest_version
from src.collectors.imesc import fetch as fetch_idhm
from src.collectors.portal_transparencia import fetch_all as fetch_portal
from src.collectors.sidra import SERIES as SIDRA_SERIES, fetch as fetch_sidra, fetch_municipalities
from src.collectors.siconfi import fetch_all as fetch_siconfi
from src.collectors.transport import download_fleet, fetch_fleet, fetch_infractions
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

    fleet_source = "SENATRAN/RENAVAM: frota"
    fleet_run_id = db.start_run(fleet_source)
    try:
        resource_id, resource = fetch_fleet()
        if db.collection_checkpoint(fleet_source) == resource_id:
            db.finish_run(fleet_run_id, "success")
            print(f"[OK] RENAVAM frota: sem nova publicação; recurso {resource_id} já coletado.")
        else:
            observations = download_fleet(resource)
            rows = _records("frota", observations, "SENATRAN/RENAVAM", "Maranhão")
            warnings = _store_series(db, fleet_run_id, rows)
            db.set_collection_checkpoint(fleet_source, resource_id)
            detail = " ".join(warnings)
            db.finish_run(fleet_run_id, "success", detail)
            print(f"[OK] RENAVAM frota: {len(observations)} locais; recurso {resource_id}")
    except Exception as exc:
        db.finish_run(fleet_run_id, "failed", str(exc))
        failures.append(("renavam", exc))
        print(f"[FALHA] RENAVAM frota: {exc}")

    infractions_source = "SENATRAN/RENAINF: infracoes"
    infractions_run_id = db.start_run(infractions_source)
    try:
        resource_id, reference_date, total, source_url = fetch_infractions()
        if db.collection_checkpoint(infractions_source) == resource_id:
            db.finish_run(infractions_run_id, "success")
            print(f"[OK] RENAINF infrações: sem nova publicação; recurso {resource_id} já coletado.")
        else:
            rows = _records(
                "infracoes",
                [(reference_date, float(total), source_url)],
                "SENATRAN/RENAINF",
                "Maranhão",
            )
            warnings = _store_series(db, infractions_run_id, rows)
            db.set_collection_checkpoint(infractions_source, resource_id)
            db.finish_run(infractions_run_id, "success", " ".join(warnings))
            print(f"[OK] RENAINF infrações: {total} ocorrências em {reference_date[:7]}")
    except Exception as exc:
        db.finish_run(infractions_run_id, "failed", str(exc))
        failures.append(("renainf", exc))
        print(f"[FALHA] RENAINF infrações: {exc}")

    energy_source = "EPE: energia"
    energy_run_id = db.start_run(energy_source)
    try:
        version = energy_latest_version()
        if version and db.collection_checkpoint(energy_source) == version:
            db.finish_run(energy_run_id, "success")
            print("[OK] EPE energia: sem nova publicação.")
        else:
            observations = fetch_energy()
            rows = _records("energia", observations, "EPE", "Maranhão")
            warnings = _store_series(db, energy_run_id, rows)
            if version:
                db.set_collection_checkpoint(energy_source, version)
            db.finish_run(energy_run_id, "success", " ".join(warnings))
            print(f"[OK] EPE energia: {len(observations)} meses")
    except Exception as exc:
        db.finish_run(energy_run_id, "failed", str(exc))
        failures.append(("energia", exc))
        print(f"[FALHA] EPE energia: {exc}")

    imesc_source = "SEPLAN-MA/IMESC: IDHM"
    imesc_run_id = db.start_run(imesc_source)
    try:
        observations = fetch_idhm()
        rows = _records("idh", observations, "SEPLAN-MA/IMESC", "Maranhão")
        warnings = _store_series(db, imesc_run_id, rows)
        db.finish_run(imesc_run_id, "success", " ".join(warnings))
        print(f"[OK] Data IMESC IDHM: {len(observations)} observações estaduais e municipais")
    except Exception as exc:
        db.finish_run(imesc_run_id, "failed", str(exc))
        failures.append(("idh", exc))
        print(f"[FALHA] Data IMESC IDHM: {exc}")

    fpm_source = "Tesouro Transparente: FPM"
    fpm_run_id = db.start_run(fpm_source)
    try:
        version = fpm_latest_version()
        if version and db.collection_checkpoint(fpm_source) == version:
            db.finish_run(fpm_run_id, "success")
            print("[OK] Tesouro Transparente FPM: sem nova publicação.")
        else:
            observations = fetch_fpm()
            rows = _records("fpm", observations, "Tesouro Transparente", "Maranhão")
            warnings = _store_series(db, fpm_run_id, rows)
            if version:
                db.set_collection_checkpoint(fpm_source, version)
            db.finish_run(fpm_run_id, "success", " ".join(warnings))
            print(f"[OK] Tesouro Transparente FPM: {len(observations)} meses")
    except Exception as exc:
        db.finish_run(fpm_run_id, "failed", str(exc))
        failures.append(("fpm", exc))
        print(f"[FALHA] Tesouro Transparente FPM: {exc}")

    portal_source = "Portal da Transparência: transferencias, convenios"
    portal_run_id = db.start_run(portal_source)
    try:
        portal_series = fetch_portal()
        rows = []
        for indicator, observations in portal_series.items():
            rows.extend(_records(indicator, observations, "Portal da Transparência", "Maranhão"))
        warnings = _store_series(db, portal_run_id, rows)
        db.finish_run(portal_run_id, "success", " ".join(warnings))
        print(
            f"[OK] Portal da Transparência transferências: {len(portal_series['transferencias'])} meses; "
            f"convênios: {len(portal_series['convenios'])} meses"
        )
    except Exception as exc:
        db.finish_run(portal_run_id, "failed", str(exc))
        failures.append(("portal_transparencia", exc))
        print(f"[FALHA] Portal da Transparência: {exc}")

    if failures:
        print(f"Coleta concluída com {len(failures)} falha(s); as demais fontes foram processadas.")
        raise SystemExit(1)
    else:
        print("Coleta oficial concluída sem falhas.")

if __name__ == "__main__": main()
