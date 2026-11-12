import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from flask import Flask

import app
from src.collect import _records, _store_series
from src.catalog import ACTIVE_INDICATORS, CATALOG, NATIONAL_INDICATORS
from src.collectors.bcb import SERIES as BCB_SERIES, fetch as fetch_bcb
from src.collectors.comexstat import _parse_flow, fetch_all
from src.api import create_api_blueprint
from src.database import Database
from src.quality import validate_observations


class HistoricalApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = Database(Path(self.directory.name) / "panel.db")
        self.database.initialize()
        run_id = self.database.start_run("test")
        self.database.upsert_many([
            {
                "indicator_id": "pib", "municipality": "Maranhão", "date": "2023-01-01",
                "value": 100.0, "source_url": "https://apisidra.ibge.gov.br/query",
                "run_id": run_id,
            },
            {
                "indicator_id": "pib", "municipality": "Maranhão", "date": "2024-01-01",
                "value": 120.0, "source_url": "https://apisidra.ibge.gov.br/query",
                "run_id": run_id,
            },
            {
                "indicator_id": "pib", "municipality": "Maranhão", "date": "2023-02-01",
                "value": 999.0, "source_url": "demo://seed", "run_id": run_id,
            },
            {
                "indicator_id": "populacao", "municipality": "São Luís", "date": "2023-01-01",
                "value": 1000.0, "source_url": "https://apisidra.ibge.gov.br/query",
                "run_id": run_id,
            },
        ])
        flask_app = Flask(__name__)
        flask_app.register_blueprint(create_api_blueprint(self.database))
        self.client = flask_app.test_client()

    def tearDown(self):
        self.directory.cleanup()

    def test_returns_public_observations_for_requested_year(self):
        response = self.client.get("/api/v1/observations?year=2023&indicator=pib")
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual([row["reference_date"] for row in result["data"]], ["2023-01-01"])
        self.assertEqual(result["pagination"]["total"], 1)
        self.assertFalse(result["pagination"]["has_more"])

    def test_can_filter_municipality_include_demo_and_paginate(self):
        response = self.client.get(
            "/api/v1/observations?year=2023&municipality=Maranh%C3%A3o"
            "&include_demo=true&limit=1",
        )
        result = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(result["data"]), 1)
        self.assertEqual(result["pagination"]["total"], 2)
        self.assertTrue(result["pagination"]["has_more"])

    def test_rejects_missing_or_invalid_year_and_unknown_indicator(self):
        self.assertEqual(self.client.get("/api/v1/observations").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/observations?year=20x3").status_code, 400)
        self.assertEqual(
            self.client.get("/api/v1/observations?year=2023&indicator=missing").status_code,
            404,
        )

    def test_lists_indicator_metadata(self):
        response = self.client.get("/api/v1/indicators")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["count"], len(app.CATALOG))


class ComexStatTests(unittest.TestCase):
    def test_parses_monthly_values_as_sorted_usd_millions(self):
        observations = _parse_flow({
            "success": True,
            "data": {"list": [
                {"year": "2025", "monthNumber": "02", "state": "Maranhão", "metricFOB": "2500000"},
                {"year": "2025", "monthNumber": "01", "state": "Maranhão", "metricFOB": "1000000"},
            ]},
        }, "https://api-comexstat.mdic.gov.br/general")
        self.assertEqual(
            [(row[0], row[1]) for row in observations],
            [("2025-01-01", 1.0), ("2025-02-01", 2.5)],
        )

    def test_derives_balance_only_for_months_available_in_both_flows(self):
        exports = [
            ("2025-01-01", 10.0, "https://api-comexstat.mdic.gov.br/general"),
            ("2025-02-01", 12.0, "https://api-comexstat.mdic.gov.br/general"),
        ]
        imports = [
            ("2025-02-01", 5.0, "https://api-comexstat.mdic.gov.br/general"),
            ("2025-03-01", 7.0, "https://api-comexstat.mdic.gov.br/general"),
        ]
        with patch("src.collectors.comexstat._fetch_flow", side_effect=[exports, imports]), \
                patch("src.collectors.comexstat.time.sleep"):
            result = fetch_all()
        self.assertEqual(result["saldo_comercial"], [
            ("2025-02-01", 7.0, "https://api-comexstat.mdic.gov.br/general"),
        ])


class BcbTests(unittest.TestCase):
    def test_fetches_credit_pf_from_public_sgs_series(self):
        response = unittest.mock.Mock()
        response.url = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.20542/dados"
        response.json.return_value = [{"data": "01/10/2025", "valor": "2500000"}]
        with patch("src.collectors.bcb.requests.get", return_value=response) as get:
            observations = fetch_bcb("credito_pf")

        self.assertEqual(BCB_SERIES["credito_pf"], 20542)
        self.assertEqual(observations, [
            ("01/10/2025", 2500000.0, response.url),
        ])
        self.assertEqual(get.call_args.args[0], response.url)
        self.assertEqual(get.call_args.kwargs["params"]["formato"], "json")

    def test_credit_pf_is_active_and_described_as_national(self):
        credit = next(indicator for indicator in CATALOG if indicator["id"] == "credito_pf")
        self.assertIn("credito_pf", ACTIVE_INDICATORS)
        self.assertIn("credito_pf", NATIONAL_INDICATORS)
        self.assertEqual(credit["series_reference"], "BCB SGS série 20542")
        self.assertIn("nacional", credit["coverage"])


class ObservationQualityTests(unittest.TestCase):
    def test_rejects_invalid_and_duplicate_observations(self):
        cases = [
            [{"date": "2025-02-30", "value": 1}],
            [{"date": "2025-01-01", "value": float("inf")}],
            [
                {"indicator_id": "pib", "municipality": "São Luís - MA", "date": "2025-01-01", "value": 1},
                {"indicator_id": "pib", "municipality": "São Luís - MA", "date": "2025-01-01", "value": 2},
            ],
        ]
        for observations in cases:
            with self.subTest(observations=observations), self.assertRaises(ValueError):
                validate_observations(observations)

    def test_large_change_is_flagged_without_dropping_data(self):
        warnings = validate_observations([
            {"indicator_id": "pib", "municipality": "Maranhão", "date": "2024-01-01", "value": 10},
            {"indicator_id": "pib", "municipality": "Maranhão", "date": "2025-01-01", "value": 60},
        ])
        self.assertEqual(len(warnings), 1)
        self.assertIn("revisar unidade", warnings[0])

    def test_sidra_rows_keep_municipality_codes(self):
        rows = _records(
            "pib", [("2025-01-01", 100, "https://apisidra.ibge.gov.br/query", "São Luís", "2111300")],
            "IBGE/SIDRA", "Maranhão",
        )
        self.assertEqual(rows[0]["municipality"], "São Luís")
        self.assertEqual(rows[0]["municipality_code"], "2111300")


class DatabaseTests(unittest.TestCase):
    def test_migrates_existing_database_and_hides_demo_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "panel.db"
            connection = sqlite3.connect(path)
            connection.execute(
                "CREATE TABLE observations (id INTEGER PRIMARY KEY, indicator_id TEXT NOT NULL, "
                "municipality TEXT NOT NULL, reference_date TEXT NOT NULL, value REAL NOT NULL, "
                "source_url TEXT NOT NULL, collected_at TEXT NOT NULL, run_id INTEGER, "
                "UNIQUE(indicator_id, municipality, reference_date))"
            )
            connection.commit()
            connection.close()

            database = Database(path)
            database.initialize()
            with database.connection() as connection:
                columns = {row["name"] for row in connection.execute("PRAGMA table_info(observations)")}
            self.assertIn("municipality_code", columns)
            run_id = database.start_run("demo")
            database.upsert("pib", "2024-01-01", 1, "demo://seed", run_id)
            database.upsert("populacao", "2024-01-01", 10, "https://sidra.ibge.gov.br/data", run_id)
            database.upsert_demo("populacao", "2024-01-01", 999, run_id)
            self.assertTrue(database.observations("pib", "Maranhão").empty)
            self.assertEqual(len(database.observations("pib", "Maranhão", include_demo=True)), 1)
            official = database.observations("populacao", "Maranhão")
            self.assertEqual(official.iloc[0]["value"], 10)

    def test_failed_validation_preserves_existing_series(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "panel.db")
            database.initialize()
            run_id = database.start_run("SIDRA")
            database.upsert("pib", "2024-01-01", 100, "https://old.example/data", run_id)
            with self.assertRaises(ValueError):
                _store_series(database, run_id, [
                    {
                        "indicator_id": "pib", "date": "not-a-date", "value": 200,
                        "source_url": "https://new.example/data", "municipality": "Maranhão",
                        "run_id": run_id,
                    },
                ])
            rows = database.observations("pib", "Maranhão")
            self.assertEqual(rows.iloc[0]["value"], 100)


class DashboardTests(unittest.TestCase):
    def test_comex_indicator_uses_public_source_and_collection_health(self):
        run = {"started_at": "2026-11-04 06:00:00", "status": "success", "detail": ""}
        with patch.object(app.db, "observations", return_value=pd.DataFrame()), \
                patch.object(app.db, "latest_run", return_value=run) as latest_run:
            result = app.update_dashboard("exportacoes", "Maranhão", 0, False)
        latest_run.assert_called_once_with(
            "Comex Stat: exportacoes, importacoes, saldo_comercial",
        )
        self.assertIn("success", result[15])
        self.assertIn(
            "URL de fonte pública",
            app.observation_status("https://api-comexstat.mdic.gov.br/general"),
        )

    def test_map_geojson_uses_plotly_ring_orientation(self):
        for feature in app.MAP_GEOJSON["features"]:
            geometry = feature["geometry"]
            polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
            for polygon in polygons:
                self.assertLess(app._ring_signed_area(polygon[0]), 0)
                for hole in polygon[1:]:
                    self.assertGreater(app._ring_signed_area(hole), 0)

    def test_geography_options_only_offer_state_and_available_municipalities(self):
        municipal = pd.DataFrame({"municipality": ["São Luís - MA"]})
        with patch.object(app.db, "municipal_observations", return_value=municipal):
            options, selected = app.update_geography_options("pib", False, "Brasil")
        self.assertEqual([option["value"] for option in options], ["Maranhão", "São Luís - MA"])
        self.assertEqual(selected, "Maranhão")

    def test_period_query_filters_observations_by_selected_date_range(self):
        observations = pd.DataFrame([
            {
                "municipality": "Maranhão", "reference_date": reference_date, "value": value,
                "source_url": "https://apisidra.ibge.gov.br/query",
                "collected_at": "2025-01-01 00:00:00", "municipality_code": "21",
            }
            for reference_date, value in [("2022-01-01", 90.0), ("2023-01-01", 100.0), ("2024-01-01", 120.0)]
        ])
        with patch.object(app.db, "observations", return_value=observations):
            figure, rows, status, latest, latest_reference, first, first_reference, count, api_details = app.update_period_query(
                "pib", "Maranhão", "2023-01-01", "2023-12-31",
            )
        self.assertEqual(len(figure.data[0].x), 1)
        self.assertEqual([row["reference_date"] for row in rows], ["01/01/2023"])
        self.assertIn("1 observação", status)
        self.assertEqual(latest, "100,00 R$ mi")
        self.assertEqual(latest_reference, "Referência: 2023")
        self.assertEqual(first, "100,00 R$ mi")
        self.assertEqual(first_reference, "Referência: 2023")
        self.assertEqual(count, "1")
        self.assertIn("IBGE/SIDRA", str(api_details))
        self.assertIn("Abrir fonte/API pública", str(api_details))

    def test_period_query_explains_when_data_exists_outside_selected_range(self):
        observations = pd.DataFrame([
            {
                "municipality": "Maranhão", "reference_date": reference_date, "value": value,
                "source_url": "https://apisidra.ibge.gov.br/query",
                "collected_at": "2025-01-01 00:00:00", "municipality_code": "21",
            }
            for reference_date, value in [("2019-01-01", 90.0), ("2023-01-01", 100.0)]
        ])
        with patch.object(app.db, "observations", return_value=observations):
            result = app.update_period_query("pib", "Maranhão", "2025-01-01", "2025-12-31")

        self.assertEqual(result[1], [])
        self.assertIn("2 observação(ões)", result[2])
        self.assertIn("01/01/2019 e 01/01/2023", result[2])
        self.assertIn("Exibir histórico disponível", result[2])

    def test_clear_query_period_removes_both_date_limits(self):
        self.assertEqual(app.clear_query_period(1), (None, None))

    def test_query_theme_selects_only_indicators_in_theme(self):
        options, selected = app.update_query_indicator_options("Trabalho e renda", "pib")
        self.assertIn(selected, {option["value"] for option in options})
        self.assertIn(selected, {"desemprego", "renda"})
        self.assertNotIn("empregos_formais", {option["value"] for option in options})
        options, selected = app.update_query_indicator_options("Infraestrutura e serviços", "pib")
        self.assertEqual(options, [])
        self.assertIsNone(selected)

    def test_query_national_indicators_offer_brazil_as_geography(self):
        options, selected = app.update_query_geography_options("selic", "Maranhão")
        self.assertEqual(options, [{"label": "Brasil (série nacional)", "value": "Brasil"}])
        self.assertEqual(selected, "Brasil")

    def test_per_capita_joins_matching_municipality_and_year(self):
        pib = pd.DataFrame([{
            "municipality": "São Luís - MA", "municipality_code": "2111300",
            "reference_date": "2023-01-01", "value": 1200.0,
            "source_url": "https://apisidra.ibge.gov.br/pib", "collected_at": "2025-01-01",
        }])
        population = pd.DataFrame([{
            "municipality": "São Luís - MA", "municipality_code": "2111300",
            "reference_date": "2023-01-01", "value": 1000000.0,
            "source_url": "https://apisidra.ibge.gov.br/pop", "collected_at": "2025-01-01",
        }])
        with patch.object(app.db, "municipal_observations", side_effect=[pib, population]):
            result = app.municipal_indicator_data("pib_per_capita")
        self.assertEqual(result.iloc[0]["value"], 1200.0)
        self.assertIn(" | ", result.iloc[0]["source_url"])

    def test_map_uses_ibge_codes_and_filters_period(self):
        data = pd.DataFrame([{
            "municipality": "São Luís - MA", "municipality_code": "2111300",
            "reference_date": "2023-01-01", "value": 10.0,
        }])
        with patch.object(app, "municipal_indicator_data", return_value=data):
            figure, status = app.update_municipal_map("pib", "2023-01-01", "", False, None)
        self.assertEqual(list(figure.data[0].locations), ["2111300"])
        self.assertIn("Referência: 2023", status)
        feature_codes = {
            feature["properties"]["code"] for feature in figure.data[0].geojson["features"]
        }
        self.assertIn("2111300", feature_codes)

    def test_plotly_callbacks_are_safe_when_invoked_concurrently(self):
        data = pd.DataFrame([
            {
                "municipality": municipality, "municipality_code": code,
                "reference_date": period, "value": value,
                "source_url": "https://apisidra.ibge.gov.br/query",
                "collected_at": "2025-01-01 00:00:00",
            }
            for municipality, code, period, value in [
                ("São Luís - MA", "2111300", "2022-01-01", 100.0),
                ("São Luís - MA", "2111300", "2023-01-01", 120.0),
                ("Imperatriz - MA", "2105302", "2022-01-01", 80.0),
                ("Imperatriz - MA", "2105302", "2023-01-01", 90.0),
            ]
        ])
        data["reference_date"] = data["reference_date"].astype(str)
        callbacks = [
            lambda: app.update_dashboard("pib", "Maranhão", 0, False),
            lambda: app.update_summary("Maranhão", 0, False),
            lambda: app.update_municipal_comparison(
                "pib", ["São Luís - MA", "Imperatriz - MA"], 0, "levels", None, None, False,
            ),
            lambda: app.update_municipal_ranking("pib", "2023-01-01", "", "maiores", 0, False),
            lambda: app.update_municipal_map("pib", "2023-01-01", "", False, 0),
        ]
        with patch.object(app.db, "observations", side_effect=lambda *args: data.copy()), \
                patch.object(app.db, "latest_run", return_value=None), \
                patch.object(app, "municipal_indicator_data", side_effect=lambda *args: data.copy()):
            with ThreadPoolExecutor(max_workers=10) as executor:
                results = list(executor.map(lambda index: callbacks[index % len(callbacks)](), range(20)))
        self.assertEqual(len(results), 20)

    def test_reference_freshness_is_explicit(self):
        self.assertIn("atrasada", app.reference_freshness("2025-01-01", "Mensal", date(2026, 1, 1)))

    def test_dashboard_shows_reference_and_last_collection_failure(self):
        observations = pd.DataFrame([{
            "municipality": "Maranhão",
            "reference_date": "2022-01-01", "value": 100.0,
            "source_url": "https://apisidra.ibge.gov.br/query",
            "collected_at": "2025-01-02 00:00:00", "municipality_code": "21",
        }])
        failed_run = {
            "started_at": "2025-02-01 10:00:00", "status": "failed",
            "detail": "timeout",
        }
        with patch.object(app.db, "observations", return_value=observations), \
                patch.object(app.db, "latest_run", return_value=failed_run):
            result = app.update_dashboard("pib", "Maranhão", None, False)
        self.assertEqual(len(result), 16)
        self.assertIn("atrasada", result[11])
        self.assertIn("timeout", result[14])
        self.assertIn("quality-warning", result[15])

    def test_summary_includes_full_trend_charts_for_highlighted_indicators(self):
        observations = pd.DataFrame([
            {
                "municipality": "Maranhão", "reference_date": reference_date, "value": value,
                "source_url": "https://apisidra.ibge.gov.br/query",
                "collected_at": "2026-11-12 00:00:00", "municipality_code": "21",
            }
            for reference_date, value in [("2022-01-01", 100.0), ("2023-01-01", 120.0)]
        ])
        with patch.object(app.db, "observations", side_effect=[observations.copy() for _ in range(4)]):
            result = app.update_summary("Maranhão", 0, False)

        self.assertEqual(len(result), 20)
        for chart in result[16:]:
            self.assertEqual(len(chart.data[0].x), 2)
            self.assertEqual(list(chart.data[0].y), [100.0, 120.0])

    def test_public_csv_export_excludes_demo_observations(self):
        rows = pd.DataFrame([
            {
                "reference_date": "2025-01-01", "value": 10.0,
                "source_url": "demo://synthetic", "collected_at": "2025-01-02", "municipality_code": "21",
            },
            {
                "reference_date": "2025-01-02", "value": 20.0,
                "source_url": "https://apisidra.ibge.gov.br/query",
                "collected_at": "2025-01-03", "municipality_code": "21",
            },
        ])
        def capture_csv_frame(writer, *args, **kwargs):
            self.assertTrue(args[0].startswith("serie_"))
            self.assertIn("sep", kwargs)
            return writer.__self__

        with patch.object(app.db, "observations", return_value=rows) as observations_mock, \
                patch.object(app.dcc, "send_data_frame", side_effect=capture_csv_frame):
            exported = app.export_series(1, "pib", "Maranhão", None, None)
        observations_mock.assert_called_once_with("pib", "Maranhão", include_demo=False)
        self.assertEqual(len(exported), 1)
        self.assertIn("series_reference", exported.columns)
        self.assertTrue(exported.iloc[0]["source_status"].startswith("URL de fonte pública"))


if __name__ == "__main__":
    unittest.main()
