import sqlite3
import tempfile
import unittest
import zipfile
from io import BytesIO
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
from src.collectors.energy import DATASET_URL, SHEET_NAME, _parse_workbook, latest_version
from src.collectors.fpm import (
    SOURCE_PAGE_URL as FPM_SOURCE_PAGE_URL,
    _parse_csv as _parse_fpm_csv,
    latest_version as fpm_latest_version,
)
from src.collectors.imesc import BASE_URL as IMESC_BASE_URL, fetch as fetch_idhm
from src.collectors.portal_transparencia import (
    CONVENIOS_URL,
    TRANSFERS_URL,
    fetch_agreements,
    fetch_transfers,
)
from src.collectors.transport import _decode_csv_text, _parse_infractions_matrix, fetch_infractions
from src.collectors.transport import _latest_resource, _parse_fleet_archive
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


class TransportCollectorTests(unittest.TestCase):
    def test_selects_latest_active_monthly_fleet_resource(self):
        resource = _latest_resource({
            "success": True,
            "result": {"resources": [
                {
                    "id": "old", "state": "active", "format": "ZIP",
                    "description": "Quantidade de veículos no mês de Agosto de 2026",
                    "url": "https://dados.transportes.gov.br/old.zip",
                },
                {
                    "id": "new", "state": "active", "format": "ZIP",
                    "description": "Quantidade de veículos no mês de Setembro de 2026",
                    "url": "https://dados.transportes.gov.br/new.zip",
                },
                {
                    "id": "inactive", "state": "inactive", "format": "ZIP",
                    "description": "Quantidade de veículos no mês de Outubro de 2026",
                    "url": "https://dados.transportes.gov.br/inactive.zip",
                },
            ]},
        })
        self.assertEqual(resource["id"], "new")

    def test_aggregates_official_fleet_for_state_and_municipality(self):
        with tempfile.TemporaryDirectory() as directory:
            archive_path = Path(directory) / "fleet.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr(
                    "fleet.txt",
                    "UF;Município;Marca Modelo;Ano Fabricação Veículo CRV;Qtd. Veículos\n"
                    "MARANHAO;SAO LUIS;MODEL A;2020;10.0\n"
                    "MARANHAO;SAO LUIS;MODEL B;2021;5.0\n"
                    "MARANHAO;ALCANTARA;MODEL C;2022;2.0\n"
                    "PIAUI;TERESINA;MODEL D;2022;100.0\n",
                )
            observations = _parse_fleet_archive(
                archive_path,
                "https://dados.transportes.gov.br/frota.zip",
                (2026, 9),
            )

        by_municipality = {row[3]: row for row in observations}
        self.assertEqual(by_municipality["São Luís - MA"][1], 15.0)
        self.assertEqual(by_municipality["Maranhão"][1], 17.0)
        self.assertEqual(by_municipality["São Luís - MA"][0], "2026-09-01")
        self.assertEqual(by_municipality["São Luís - MA"][4], "2111300")

    def test_fleet_is_listed_as_an_active_municipal_public_series(self):
        fleet = next(indicator for indicator in CATALOG if indicator["id"] == "frota")
        self.assertIn("frota", ACTIVE_INDICATORS)
        self.assertIn("municípios", fleet["coverage"])
        self.assertEqual(fleet["source"], "SENATRAN/RENAVAM")


class EnergyCollectorTests(unittest.TestCase):
    def _workbook(self, rows):
        buffer = BytesIO()
        pd.DataFrame(
            rows,
            columns=["Data", "UF", "Classe", "TipoConsumidor", "Consumo"],
        ).to_excel(buffer, sheet_name=SHEET_NAME, index=False)
        return buffer.getvalue()

    def test_aggregates_monthly_consumption_for_maranhao_only(self):
        workbook = self._workbook([
            [20250201, "MA", "Residencial", "Cativo", 120.5],
            [20250201, "ma", "Industrial", "Livre", 30.25],
            [20250201, "MA", "Comercial", "Cativo", -9.0],
            [20250301, "MA", "Comercial", "Cativo", 45.0],
            [20250201, "PI", "Residencial", "Cativo", 999.0],
        ])

        observations = _parse_workbook(workbook)

        self.assertEqual(observations, [
            ("2025-02-01", 141.75, DATASET_URL),
            ("2025-03-01", 45.0, DATASET_URL),
        ])

    def test_rejects_missing_maranhao_data_and_invalid_consumption(self):
        no_state_data = self._workbook([
            [20250201, "PI", "Residencial", "Cativo", 100.0],
        ])
        invalid_value = self._workbook([
            [20250201, "MA", "Residencial", "Cativo", float("inf")],
        ])

        with self.assertRaisesRegex(ValueError, "não contém consumo"):
            _parse_workbook(no_state_data)
        with self.assertRaisesRegex(ValueError, "Consumo inválido"):
            _parse_workbook(invalid_value)

    def test_reads_file_version_from_etag_for_checkpointing(self):
        response = unittest.mock.Mock()
        response.headers = {"ETag": '"epe-version"'}
        with patch("src.collectors.energy.requests.head", return_value=response):
            version = latest_version()

        self.assertEqual(version, 'etag:"epe-version"')

    def test_energy_series_is_active_and_defined_for_maranhao(self):
        energy = next(indicator for indicator in CATALOG if indicator["id"] == "energia")

        self.assertIn("energia", ACTIVE_INDICATORS)
        self.assertIn("Maranhão (estadual)", energy["coverage"])
        self.assertEqual(energy["source"], "EPE")
        self.assertEqual(energy["unit"], "MWh")
        self.assertIn("SAM UF", energy["series_reference"])


class FpmCollectorTests(unittest.TestCase):
    def _csv(self, missing_value=None):
        lines = ["COD_MUN;Município;UF;Município - UF;Mês;2025;2026"]
        for municipality in range(217):
            code = f"{municipality + 1:04d}"
            for month in range(1, 13):
                amount_2025 = "1.000,00"
                if missing_value == (municipality, month):
                    amount_2025 = "-"
                amount_2026 = "2.000,00" if month == 1 else "-"
                lines.append(
                    f"{code};Município {code};MA;Município {code} - MA;"
                    f"{month};{amount_2025};{amount_2026}"
                )
        return "\r\n".join(lines).encode("cp1252")

    def test_sums_complete_months_for_all_maranhao_municipalities_in_millions(self):
        observations = _parse_fpm_csv(self._csv())

        self.assertEqual(len(observations), 13)
        self.assertEqual(observations[0][0], "2025-01-01")
        self.assertAlmostEqual(observations[0][1], 0.217)
        self.assertEqual(observations[-1][0], "2026-01-01")
        self.assertAlmostEqual(observations[-1][1], 0.434)
        self.assertTrue(all(row[2] == FPM_SOURCE_PAGE_URL for row in observations))

    def test_rejects_month_with_incomplete_municipal_coverage(self):
        with self.assertRaisesRegex(ValueError, "Cobertura municipal incompleta"):
            _parse_fpm_csv(self._csv(missing_value=(0, 1)))

    def test_uses_dataset_etag_for_checkpointing(self):
        response = unittest.mock.Mock()
        response.headers = {"ETag": '"fpm-version"'}
        with patch("src.collectors.fpm.requests.head", return_value=response):
            version = fpm_latest_version()

        self.assertEqual(version, 'etag:"fpm-version"')

    def test_fpm_is_active_with_official_municipal_coverage(self):
        fpm = next(indicator for indicator in CATALOG if indicator["id"] == "fpm")

        self.assertIn("fpm", ACTIVE_INDICATORS)
        self.assertEqual(fpm["source"], "Tesouro Transparente")
        self.assertEqual(fpm["frequency"], "Mensal")
        self.assertEqual(fpm["unit"], "R$ mi")
        self.assertIn("217 municípios", fpm["context"])


class FapemaCnpqCatalogTests(unittest.TestCase):
    def test_research_indicators_remain_unvalidated(self):
        for indicator_id in ("pd_projetos", "bolsas"):
            indicator = next(item for item in CATALOG if item["id"] == indicator_id)
            self.assertNotIn(indicator_id, ACTIVE_INDICATORS)
            self.assertEqual(indicator["frequency"], "A validar")
            self.assertEqual(indicator["collection_status"], "Sem coleta automática validada")


class TourismCatalogTests(unittest.TestCase):
    def test_tourism_indicators_remain_unvalidated(self):
        for indicator_id in ("turistas", "receita_turismo"):
            indicator = next(item for item in CATALOG if item["id"] == indicator_id)
            self.assertNotIn(indicator_id, ACTIVE_INDICATORS)
            self.assertEqual(indicator["frequency"], "A validar")
            self.assertEqual(indicator["collection_status"], "Sem coleta automática validada")

    def test_tourist_count_distinguishes_air_traffic_from_visitors(self):
        tourists = next(item for item in CATALOG if item["id"] == "turistas")
        self.assertIn("ANAC", tourists["series_reference"])
        self.assertIn("não", tourists["context"].lower())
        self.assertIn("pesquisa", tourists["context"].lower())

    def test_tourism_revenue_requires_a_complete_official_series(self):
        revenue = next(item for item in CATALOG if item["id"] == "receita_turismo")
        self.assertIn("não há", revenue["context"].lower())
        self.assertIn("amostrais", revenue["context"].lower())


class UnvalidatedPublicHealthCatalogTests(unittest.TestCase):
    def test_official_health_and_sanitation_indicators_are_active(self):
        for indicator_id in ("mortalidade_infantil", "saneamento"):
            indicator = next(item for item in CATALOG if item["id"] == indicator_id)
            self.assertIn(indicator_id, ACTIVE_INDICATORS)
            self.assertEqual(indicator["collection_status"], "Coleta automática ativa")

    def test_unresolved_leitos_indicator_remains_unvalidated(self):
        indicator = next(item for item in CATALOG if item["id"] == "leitos")
        self.assertNotIn("leitos", ACTIVE_INDICATORS)
        self.assertEqual(indicator["collection_status"], "Sem coleta automática validada")

    def test_datasus_mortality_catalog_requires_compatible_sim_sinasc_series(self):
        indicator = next(item for item in CATALOG if item["id"] == "mortalidade_infantil")
        self.assertIn("3834", indicator["series_reference"])
        self.assertIn("1940", indicator["series_reference"])
        self.assertIn("SIDRA", indicator["source"])

    def test_snis_sanitation_catalog_distinguishes_confirmed_coverage_from_pending_formula(self):
        indicator = next(item for item in CATALOG if item["id"] == "saneamento")
        self.assertIn("saneamento", ACTIVE_INDICATORS)
        self.assertEqual(indicator["collection_status"], "Coleta automática ativa")
        self.assertIn("6835", indicator["series_reference"])
        self.assertIn("10107", indicator["series_reference"])


class RenainfCollectorTests(unittest.TestCase):
    def test_decodes_utf16_csv_from_the_renainf_resource(self):
        text = "UF;Quantidade\nMARANHÃO;10\n"
        self.assertEqual(_decode_csv_text(text.encode("utf-16")), text)

    def test_sums_maranhao_column_from_current_matrix_format(self):
        text = (
            '"UF","MARANHAO","SAO PAULO"\r\n'
            '"Infração","Qt Infração c/ NP","Qt Infração c/ NP"\r\n'
            '"5002","1.234","10.000"\r\n'
            '"5010","56","700"\r\n'
        )
        self.assertEqual(_parse_infractions_matrix(text), 1290)

    @patch("src.collectors.transport.requests.get")
    def test_fetch_infractions_sums_maranhao_rows(self, get):
        package_response = unittest.mock.Mock()
        package_response.raise_for_status.return_value = None
        package_response.json.return_value = {
            "success": True,
            "result": {
                "resources": [{
                    "id": "resource-202312",
                    "name": "Quantidade de infrações - Mensal - 12-2023",
                    "format": "CSV",
                    "state": "active",
                    "url": "https://dados.transportes.gov.br/infracoes.csv",
                }]
            },
        }
        csv_response = unittest.mock.MagicMock()
        csv_response.raise_for_status.return_value = None
        csv_response.content = (
            b"UF;Cod_Infracao;Quantidade\n"
            b"MARANHAO;5002;4934\n"
            b"MARANHAO;5010;624\n"
            b"SAO PAULO;5002;70282\n"
        )
        csv_response.__enter__.return_value = csv_response
        get.side_effect = [package_response, csv_response]

        resource_id, reference, total, source_url = fetch_infractions()

        self.assertEqual(resource_id, "resource-202312")
        self.assertEqual(reference, "2023-12-01")
        self.assertEqual(total, 5558)
        self.assertEqual(source_url, "https://dados.transportes.gov.br/infracoes.csv")

    def test_infractions_indicator_is_active(self):
        indicator = next(item for item in CATALOG if item["id"] == "infracoes")
        self.assertIn("infracoes", ACTIVE_INDICATORS)
        self.assertEqual(indicator["source"], "SENATRAN/RENAINF")
        self.assertEqual(indicator["frequency"], "Mensal")
        self.assertEqual(indicator["unit"], "infrações")


class PortalTransparenciaCollectorTests(unittest.TestCase):
    def test_month_range_returns_exactly_requested_months(self):
        from src.collectors.portal_transparencia import _month_range
        from datetime import date

        class FixedDate(date):
            @classmethod
            def today(cls):
                return cls(2026, 11, 25)

        with patch("src.collectors.portal_transparencia.date", FixedDate):
            start, end = _month_range(24)

        self.assertEqual(start.isoformat(), "2024-12-01")
        self.assertEqual(end.isoformat(), "2026-11-01")

    @patch.dict("os.environ", {"PORTAL_TRANSPARENCIA_API_KEY": "test-key"})
    @patch("src.collectors.portal_transparencia.requests.get")
    def test_fetch_transfers_sums_monthly_values_for_maranhao(self, get):
        get.side_effect = [
            unittest.mock.Mock(
                status_code=200,
                json=lambda: [
                    {"anoMes": 202601, "valor": 1000000},
                    {"anoMes": 202601, "valor": 2500000},
                ],
            ),
            unittest.mock.Mock(status_code=200, json=lambda: []),
        ]
        observations = fetch_transfers()

        self.assertEqual(observations, [("2026-01-01", 3.5, TRANSFERS_URL)])
        self.assertEqual(get.call_args_list[0].kwargs["headers"], {"Authorization": "test-key"})

    @patch.dict("os.environ", {"PORTAL_TRANSPARENCIA_API_KEY": "test-key"})
    @patch("src.collectors.portal_transparencia.requests.get")
    def test_fetch_agreements_sums_monthly_reference_values(self, get):
        get.side_effect = [
            unittest.mock.Mock(
                status_code=200,
                json=lambda: [
                    {"dataReferencia": "31/01/2026", "valor": 1500000},
                    {"dataReferencia": "15/01/2026", "valor": 500000},
                ],
            ),
            unittest.mock.Mock(status_code=200, json=lambda: []),
        ]
        observations = fetch_agreements()

        self.assertEqual(observations, [("2026-01-01", 2.0, CONVENIOS_URL)])

    @patch.dict("os.environ", {}, clear=True)
    def test_requires_api_key(self):
        with self.assertRaisesRegex(RuntimeError, "PORTAL_TRANSPARENCIA_API_KEY"):
            fetch_transfers()

    def test_portal_indicators_are_active(self):
        for indicator_id in ("transferencias", "convenios"):
            indicator = next(item for item in CATALOG if item["id"] == indicator_id)
            self.assertIn(indicator_id, ACTIVE_INDICATORS)
            self.assertEqual(indicator["source"], "Portal da Transparência")
            self.assertEqual(indicator["frequency"], "Mensal")
            self.assertEqual(indicator["unit"], "R$ mi")


class ImescCollectorTests(unittest.TestCase):
    def _response(self, payload, url):
        response = unittest.mock.Mock()
        response.json.return_value = payload
        response.url = url
        return response

    def _responses(self, missing_municipality=None):
        codes = ["2111300"] + [str(2100000 + index) for index in range(216)]
        if missing_municipality is not None:
            codes.remove(missing_municipality)
        details = {
            "id": 875,
            "name": "Índice de Desenvolvimento Humano Municipal (IDHM)",
            "frequency_name": "Decenal",
            "years": ["2000", "2010"],
        }
        state = {"values": {"MA": {"2000": 0.476, "2010": 0.639}}}
        municipalities = {
            "values": {
                code: {"2000": 0.4, "2010": 0.5}
                for code in codes
            },
            "geocode": {
                code: "São Luís" if code == "2111300" else f"Município {code}"
                for code in codes
            },
        }
        return [
            self._response(details, f"{IMESC_BASE_URL}/getDetailsIndicators?id=875"),
            self._response(state, f"{IMESC_BASE_URL}/getData?id=875&scope=3"),
            self._response(municipalities, f"{IMESC_BASE_URL}/getData?id=875&scope=4"),
        ]

    def test_fetches_state_and_all_municipal_decennial_idhm_values(self):
        responses = self._responses()
        with patch("src.collectors.imesc.requests.get", side_effect=responses):
            observations = fetch_idhm()

        self.assertEqual(len(observations), 436)
        state_2010 = next(row for row in observations if row[3] == "Maranhão" and row[0] == "2010-01-01")
        city_2010 = next(row for row in observations if row[3] == "São Luís - MA" and row[0] == "2010-01-01")
        self.assertEqual(state_2010[1], 0.639)
        self.assertEqual(state_2010[4], "21")
        self.assertEqual(city_2010[1], 0.5)
        self.assertEqual(city_2010[4], "2111300")

    def test_rejects_incomplete_municipal_idhm_coverage(self):
        responses = self._responses(missing_municipality="2100000")
        with patch("src.collectors.imesc.requests.get", side_effect=responses):
            with self.assertRaisesRegex(ValueError, "Cobertura municipal inesperada"):
                fetch_idhm()

    def test_rejects_idhm_values_outside_the_official_scale(self):
        responses = self._responses()
        responses[1].json.return_value = {"values": {"MA": {"2000": 0.476, "2010": 1.01}}}
        with patch("src.collectors.imesc.requests.get", side_effect=responses):
            with self.assertRaisesRegex(ValueError, "fora do intervalo 0-1"):
                fetch_idhm()

    def test_idhm_is_active_and_explicitly_decennial(self):
        idhm = next(indicator for indicator in CATALOG if indicator["id"] == "idh")

        self.assertIn("idh", ACTIVE_INDICATORS)
        self.assertIn("municípios", idhm["coverage"])
        self.assertEqual(idhm["frequency"], "Decenal")
        self.assertIn("indicador 875", idhm["series_reference"])
        self.assertNotIn("desenvolvimento", {indicator["id"] for indicator in CATALOG})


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

    def test_transport_dataset_is_recognized_as_public_source(self):
        self.assertIn(
            "URL de fonte pública",
            app.observation_status("https://dados.transportes.gov.br/dataset/frota.csv"),
        )
        self.assertIn(
            "URL de fonte pública",
            app.observation_status(FPM_SOURCE_PAGE_URL),
        )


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

    def test_collection_checkpoint_remembers_processed_source_resource(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "panel.db")
            database.initialize()
            self.assertIsNone(database.collection_checkpoint("RENAVAM"))
            database.set_collection_checkpoint("RENAVAM", "resource-123")
            self.assertEqual(database.collection_checkpoint("RENAVAM"), "resource-123")

    def test_latest_public_observation_ignores_demo_and_returns_latest_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "panel.db")
            database.initialize()
            run_id = database.start_run("test")
            database.upsert("pib", "2024-01-01", 100, "https://official.example/data", run_id)
            database.upsert("pib", "2025-01-01", 120, "https://official.example/data", run_id)
            database.upsert("pib", "2026-01-01", 999, "demo://seed", run_id)

            latest = database.latest_public_observation("pib")

        self.assertEqual(latest["reference_date"], "2025-01-01")
        self.assertEqual(latest["municipality"], "Maranhão")


class DashboardTests(unittest.TestCase):
    def test_collection_sources_cover_energy_and_portal_indicators(self):
        energy = next(item for item in CATALOG if item["id"] == "energia")
        transfers = next(item for item in CATALOG if item["id"] == "transferencias")
        agreements = next(item for item in CATALOG if item["id"] == "convenios")

        self.assertEqual(app.collection_sources(energy), ("EPE: energia", "EPE"))
        self.assertEqual(
            app.collection_sources(transfers),
            ("Portal da Transparência: transferencias, convenios", "Portal da Transparência"),
        )
        self.assertEqual(app.collection_sources(agreements), app.collection_sources(transfers))

    def test_public_update_rows_show_frequency_reference_and_brasilia_time(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "panel.db")
            database.initialize()
            run_id = database.start_run("Banco Central do Brasil: selic")
            database.upsert(
                "selic", "2026-11-17", 14.5, "https://api.bcb.gov.br/dados", run_id,
                municipality="Brasil",
            )
            with database.connection() as connection:
                connection.execute(
                    "UPDATE collection_runs SET started_at=?,ended_at=? WHERE id=?",
                    ("2026-11-17 09:00:00", "2026-11-17 09:00:00", run_id),
                )

            rows = app.public_update_rows(database, today=date(2026, 11, 17))

        selic = next(row for row in rows if row["indicator"] == "Taxa Selic")
        fpm = next(row for row in rows if row["indicator"] == "FPM")
        self.assertEqual(selic["frequency"], "Diária")
        self.assertEqual(selic["reference"], "17/11/2026")
        self.assertEqual(selic["municipality"], "Brasil")
        self.assertEqual(selic["last_attempt"], "17/11/2026 06:00")
        self.assertIn("dentro da janela", selic["freshness"])
        self.assertEqual(fpm["frequency"], "Mensal")
        self.assertEqual(fpm["collection_result"], "Aguardando primeira tentativa")

    def test_idhm_public_update_row_uses_state_observation(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "panel.db")
            database.initialize()
            run_id = database.start_run("SEPLAN-MA/IMESC: IDHM")
            database.upsert(
                "idh", "2010-01-01", 0.639,
                "https://dataimesc.imesc.ma.gov.br/getData?id=875&scope=3",
                run_id, municipality="Maranhão", municipality_code="21",
            )
            database.upsert(
                "idh", "2010-01-01", 0.768,
                "https://dataimesc.imesc.ma.gov.br/getData?id=875&scope=4",
                run_id, municipality="São Luís - MA", municipality_code="2111300",
            )

            rows = app.public_update_rows(database, today=date(2026, 11, 17))

        idhm = next(
            row for row in rows
            if row["indicator"] == "Índice de Desenvolvimento Humano Municipal (IDHM)"
        )
        self.assertEqual(idhm["frequency"], "Decenal")
        self.assertEqual(idhm["reference"], "2010")
        self.assertEqual(idhm["municipality"], "Maranhão")

    def test_fleet_dashboard_uses_renavam_collection_status(self):
        run = {"started_at": "2026-11-17 06:00:00", "status": "success", "detail": ""}
        with patch.object(app.db, "observations", return_value=pd.DataFrame()), \
                patch.object(app.db, "latest_run", return_value=run) as latest_run:
            result = app.update_dashboard("frota", "Maranhão", 0, False)

        latest_run.assert_called_once_with("SENATRAN/RENAVAM: frota")
        self.assertIn("success", result[19])

    def test_energy_dashboard_displays_series_and_collection_status(self):
        source_url = (
            "https://www.epe.gov.br/pt/publicacoes-dados-abertos/dados-abertos/"
            "dados-do-consumo-mensal-de-energia-eletrica"
        )
        observations = pd.DataFrame([
            {
                "municipality": "Maranhão", "reference_date": reference_date, "value": value,
                "source_url": source_url, "collected_at": "2026-11-17 16:00:00",
                "municipality_code": "21",
            }
            for reference_date, value in [
                ("2026-07-01", 1430000.0), ("2026-08-01", 1455856.244),
            ]
        ])
        run = {"started_at": "2026-11-17 16:00:00", "status": "success", "detail": ""}
        with patch.object(app.db, "observations", return_value=observations), \
                patch.object(app.db, "latest_run", return_value=run) as latest_run:
            result = app.update_dashboard("energia", "Maranhão", 0, False)

        latest_run.assert_called_once_with("EPE: energia")
        self.assertEqual(result[0], "1.455.856,24 MWh")
        self.assertEqual(result[1], "Referência: 08/2026")
        self.assertEqual(result[2], "1.430.000,00 MWh")
        self.assertIn("+25.856,24 MWh", result[3])
        self.assertEqual(result[4][0]["reference"], "08/2026")
        self.assertEqual(result[7], "EPE")
        self.assertIn("success", result[19])
        self.assertIn("URL de fonte pública", app.observation_status(source_url))

    def test_fpm_dashboard_uses_tesouro_collection_status(self):
        run = {"started_at": "2026-11-17 16:00:00", "status": "success", "detail": ""}
        with patch.object(app.db, "observations", return_value=pd.DataFrame()), \
                patch.object(app.db, "latest_run", return_value=run) as latest_run:
            result = app.update_dashboard("fpm", "Maranhão", 0, False)

        latest_run.assert_called_once_with("Tesouro Transparente: FPM")
        self.assertIn("success", result[19])

    def test_comex_indicator_uses_public_source_and_collection_health(self):
        run = {"started_at": "2026-11-04 06:00:00", "status": "success", "detail": ""}
        with patch.object(app.db, "observations", return_value=pd.DataFrame()), \
                patch.object(app.db, "latest_run", return_value=run) as latest_run:
            result = app.update_dashboard("exportacoes", "Maranhão", 0, False)
        latest_run.assert_called_once_with(
            "Comex Stat: exportacoes, importacoes, saldo_comercial",
        )
        self.assertIn("success", result[20])
        self.assertIn(
            "URL de fonte pública",
            app.observation_status("https://api-comexstat.mdic.gov.br/general"),
        )

    def test_geography_options_only_offer_state_and_available_municipalities(self):
        municipal = pd.DataFrame({"municipality": ["São Luís - MA"]})
        with patch.object(app.db, "municipal_observations", return_value=municipal):
            options, selected = app.update_geography_options("pib", False, "Brasil")
        self.assertEqual([option["value"] for option in options], ["Maranhão", "São Luís - MA"])
        self.assertEqual(selected, "Maranhão")

    def test_national_indicator_geography_uses_brazil(self):
        options, selected = app.update_geography_options("credito_pf", False, "Maranhão")
        self.assertEqual([option["value"] for option in options], ["Brasil"])
        self.assertEqual(selected, "Brasil")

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
        self.assertEqual([option["value"] for option in options], ["frota", "infracoes", "saneamento", "energia"])
        self.assertEqual(selected, "frota")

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

    def test_comparison_source_info_identifies_synthetic_series(self):
        data = pd.DataFrame([{
            "municipality": "São Luís - MA",
            "municipality_code": "2111300",
            "reference_date": "2023-01-01",
            "value": 120.0,
            "source_url": "demo://dados-sinteticos",
        }])
        with patch.object(app, "municipal_indicator_data", return_value=data):
            result = app.update_comparison_source_info("pib", True)
        rendered = " ".join(str(component) for component in result)
        self.assertIn("IBGE/SIDRA", rendered)
        self.assertIn("Dados sintéticos de demonstração", rendered)

    def test_comparison_description_uses_dynamic_source_and_synthetic_warning(self):
        data = pd.DataFrame([
            {
                "municipality": "São Luís - MA", "municipality_code": "2111300",
                "reference_date": "2022-01-01", "value": 100.0,
                "source_url": "demo://dados-sinteticos",
            },
            {
                "municipality": "São Luís - MA", "municipality_code": "2111300",
                "reference_date": "2023-01-01", "value": 120.0,
                "source_url": "demo://dados-sinteticos",
            },
        ])
        with patch.object(app, "municipal_indicator_data", return_value=data):
            _, description, _, _ = app.update_municipal_comparison(
                "pib", ["São Luís - MA"], None, "levels", None, None, True,
            )
        self.assertIn("Fonte: IBGE/SIDRA", description)
        self.assertIn("Série sintética incluída", description)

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
        self.assertEqual(len(result), 21)
        self.assertIn("atrasada", result[16])
        self.assertIn("timeout", result[19])
        self.assertIn("quality-warning", result[20])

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
