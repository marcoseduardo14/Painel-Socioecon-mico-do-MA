"""Interface pública do Painel Econômico do Maranhão."""
import json
import os
import unicodedata
from datetime import date
from functools import wraps
from pathlib import Path
from threading import RLock
from urllib.parse import urlparse

import dash_bootstrap_components as dbc
import pandas as pd
import plotly.express as px
from dash import Dash, Input, Output, State, dcc, html, dash_table

from src.api import create_api_blueprint
from src.catalog import CATALOG, NATIONAL_INDICATORS, catalog_frame
from src.database import Database

BASE_DIR = Path(__file__).parent
db = Database(BASE_DIR / "data" / "painel.db")
db.initialize()


PLOTLY_CALLBACK_LOCK = RLock()
MUNICIPALITY_CODES = {
    f"{feature['properties']['name']} - MA": feature["properties"]["code"]
    for feature in json.loads(
        (BASE_DIR / "assets" / "ma_municipalities.geojson").read_text(encoding="utf-8")
    )["features"]
}
db.backfill_municipality_codes({"Maranhão": "21", **MUNICIPALITY_CODES})

app = Dash(__name__, external_stylesheets=[dbc.themes.FLATLY], title="Painel Socioeconômico do Maranhão")
server = app.server
server.register_blueprint(create_api_blueprint(db))
OFFICIAL_HOSTS = {
    "apisidra.ibge.gov.br",
    "api.bcb.gov.br",
    "api-comexstat.mdic.gov.br",
    "apidatalake.tesouro.gov.br",
    "dados.transportes.gov.br",
    "www.tesourotransparente.gov.br",
    "www.epe.gov.br",
    "dataimesc.imesc.ma.gov.br",
    "api.portaldatransparencia.gov.br",
    "portaldatransparencia.gov.br",
}
FRESHNESS_WINDOWS = {
    "Diária": 14,
    "Mensal": 75,
    "Bimestral": 150,
    "Trimestral": 150,
    "Anual": 900,
    "Decenal": 4000,
}

THEMES = {
    "Economia e comércio": {"selic", "cambio_usd", "credito_pf", "pib", "ipca", "exportacoes", "importacoes", "saldo_comercial"},
    "Trabalho e renda": {"desemprego", "empregos_formais", "renda"},
    "População e desenvolvimento": {"populacao", "idh", "pobreza", "escolaridade", "mortalidade_infantil"},
    "Finanças públicas": {"arrecadacao", "icms", "fpm", "transferencias", "convenios"},
    "Infraestrutura e serviços": {"frota", "infracoes", "leitos", "saneamento", "energia"},
    "Turismo e ciência": {"pd_projetos", "bolsas", "turistas", "receita_turismo"},
}


def format_value(value):
    return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def observation_status(source_url):
    if not isinstance(source_url, str):
        return "Fonte registrada; validação pendente"
    source_urls = source_url.split(" | ")
    if all(url.startswith("demo://") for url in source_urls):
        return "Demonstração sintética (não oficial)"
    if any(url.startswith("demo://") for url in source_urls):
        return "Série derivada contém dados sintéticos; não oficial"
    if all(urlparse(url).hostname in OFFICIAL_HOSTS for url in source_urls):
        return "URL de fonte pública registrada; valide tabela, unidade e cobertura"
    return "Fonte registrada; validação pendente"


def reference_freshness(reference_date, frequency, today=None):
    parsed = pd.to_datetime(reference_date, errors="coerce")
    if pd.isna(parsed):
        return "sem referência válida"
    age_days = ((today or date.today()) - parsed.date()).days
    expected_days = FRESHNESS_WINDOWS.get(frequency, 365)
    if age_days <= expected_days:
        return "dentro da janela esperada"
    if age_days <= expected_days * 1.5:
        return "atenção: referência possivelmente atrasada"
    return "atrasada: referência fora da janela esperada"


def _normalize_municipality(name):
    name = name.removesuffix(" - MA").strip()
    normalized = unicodedata.normalize("NFKD", name)
    return "".join(char for char in normalized if not unicodedata.combining(char)).casefold()


def _serialize_plotly_callback(callback):
    @wraps(callback)
    def wrapped(*args, **kwargs):
        with PLOTLY_CALLBACK_LOCK:
            return callback(*args, **kwargs)
    return wrapped


def municipal_indicator_data(indicator_id, include_demo=False):
    if indicator_id != "pib_per_capita":
        return db.municipal_observations(indicator_id, include_demo)

    pib = db.municipal_observations("pib", include_demo)
    population = db.municipal_observations("populacao", include_demo)
    if pib.empty or population.empty:
        return pd.DataFrame(columns=[
            "municipality", "municipality_code", "reference_date", "value", "source_url", "collected_at",
        ])
    merged = pib.merge(
        population,
        on=["municipality", "reference_date"],
        how="inner",
        suffixes=("_pib", "_population"),
    )
    merged = merged[pd.to_numeric(merged["value_population"], errors="coerce") > 0].copy()
    merged["value"] = (
        pd.to_numeric(merged["value_pib"], errors="coerce") * 1_000_000
        / pd.to_numeric(merged["value_population"], errors="coerce")
    )
    merged["municipality_code"] = merged["municipality_code_pib"].fillna(merged["municipality_code_population"])
    merged["source_url"] = merged["source_url_pib"] + " | " + merged["source_url_population"]
    merged["collected_at"] = merged[["collected_at_pib", "collected_at_population"]].max(axis=1)
    return merged[["municipality", "municipality_code", "reference_date", "value", "source_url", "collected_at"]]


def format_reference(reference_date, frequency):
    parsed = pd.to_datetime(reference_date, errors="coerce")
    if pd.isna(parsed):
        return "-"
    if frequency in {"Anual", "Decenal"}:
        return str(parsed.year)
    if frequency == "Bimestral":
        return f"{(parsed.month + 1) // 2}º bim/{parsed.year}"
    if frequency == "Trimestral":
        return f"{parsed.quarter}º tri/{parsed.year}"
    if frequency == "Mensal":
        return parsed.strftime("%m/%Y")
    return parsed.strftime("%d/%m/%Y")


def sparkline_figure(data):
    recent = data.tail(12)
    fig = px.line(recent, x="reference_date", y="value", template="plotly_white") if not recent.empty else px.line(template="plotly_white")
    fig.update_traces(line={"color": "#17624f", "width": 2}, hovertemplate="%{y:,.2f}<extra></extra>")
    fig.update_layout(
        template="plotly_white", height=58, margin=dict(l=0, r=0, t=4, b=4),
        showlegend=False, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(visible=False, fixedrange=True)
    fig.update_yaxes(visible=False, fixedrange=True)
    return fig


def overview_trend_figure(data, indicator):
    if data.empty:
        fig = px.line(template="plotly_white")
        fig.add_annotation(
            text=f"Sem dados disponíveis para {indicator['name']} neste local.",
            x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False,
        )
    else:
        fig = px.line(
            data, x="reference_date", y="value", markers=True,
            labels={"reference_date": "Referência", "value": indicator["unit"]},
            template="plotly_white",
        )
        fig.update_traces(
            line={"color": "#17624f", "width": 3},
            marker={"size": 7, "color": "#17624f"},
            hovertemplate="%{x|%d/%m/%Y}<br>%{y:,.2f}<extra></extra>",
        )
    fig.update_layout(
        height=280, margin=dict(l=12, r=12, t=10, b=24),
        showlegend=False, hovermode="x unified",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(title_text=indicator["unit"], gridcolor="#e8efeb", rangemode="tozero")
    return fig


def indicator_options(theme):
    indicator_ids = THEMES.get(theme)
    return [
        {"label": f"{indicator['name']} - {indicator['source']}", "value": indicator["id"]}
        for indicator in CATALOG
        if indicator_ids is None or indicator["id"] in indicator_ids
    ]


def public_indicator_options(theme):
    active_ids = {
        indicator["id"] for indicator in CATALOG
        if indicator["collection_status"] == "Coleta automática ativa"
    }
    return [
        option for option in indicator_options(theme)
        if option["value"] in active_ids
    ]


def collection_sources(indicator):
    indicator_id = indicator["id"]
    return {
        "Banco Central do Brasil": (f"Banco Central do Brasil: {indicator_id}", "Banco Central do Brasil"),
        "IBGE/SIDRA": (f"IBGE/SIDRA: {indicator_id}", "IBGE/SIDRA"),
        "IBGE/PNAD": (f"IBGE/SIDRA: {indicator_id}", "IBGE/SIDRA"),
        "Tesouro Nacional/SICONFI": (
            "Tesouro Nacional/SICONFI: arrecadacao, icms", "Tesouro Nacional/SICONFI",
        ),
        "Comex Stat": (
            "Comex Stat: exportacoes, importacoes, saldo_comercial", "Comex Stat",
        ),
        "SENATRAN/RENAVAM": ("SENATRAN/RENAVAM: frota", "SENATRAN/RENAVAM"),
        "SENATRAN/RENAINF": ("SENATRAN/RENAINF: infracoes", "SENATRAN/RENAINF"),
        "EPE": ("EPE: energia", "EPE"),
        "Tesouro Transparente": ("Tesouro Transparente: FPM", "Tesouro Transparente"),
        "SEPLAN-MA/IMESC": ("SEPLAN-MA/IMESC: IDHM", "SEPLAN-MA/IMESC"),
        "Portal da Transparência": (
            "Portal da Transparência: transferencias, convenios", "Portal da Transparência",
        ),
    }.get(indicator["source"])


def _format_brasilia_timestamp(value):
    timestamp = pd.to_datetime(value, errors="coerce", utc=True)
    if pd.isna(timestamp):
        return "-"
    return timestamp.tz_convert("America/Sao_Paulo").strftime("%d/%m/%Y %H:%M")


def public_update_rows(database, today=None):
    today = today or pd.Timestamp.now(tz="America/Sao_Paulo").date()
    rows = []
    for indicator in CATALOG:
        active = indicator["collection_status"] == "Coleta automática ativa"
        if indicator["id"] == "idh":
            observation = database.latest_public_observation(
                indicator["id"], municipality="Maranhão",
            )
        else:
            observation = database.latest_public_observation(indicator["id"])
        run_sources = collection_sources(indicator) if active else None
        latest_run = None
        if run_sources:
            latest_run = database.latest_run(run_sources[0]) or database.latest_run(run_sources[1])

        if not active:
            collection_result = "Sem coleta automática validada"
            frequency = "Não validada"
            freshness = "Não avaliada"
        else:
            collection_result = "Aguardando primeira tentativa"
            frequency = indicator["frequency"]
            expected_days = FRESHNESS_WINDOWS.get(indicator["frequency"], 365)
            freshness = f"Sem observações oficiais (janela interna: {expected_days} dias)"
            if latest_run:
                status_labels = {
                    "success": "Concluída",
                    "failed": "Falhou",
                    "running": "Em andamento",
                }
                collection_result = status_labels.get(latest_run["status"], latest_run["status"])
                if latest_run["status"] == "success" and latest_run["detail"]:
                    collection_result = "Concluída com alerta"
            if observation:
                freshness = reference_freshness(
                    observation["reference_date"], indicator["frequency"], today,
                )
                freshness += f" (janela interna: {expected_days} dias)"

        rows.append({
            "indicator": indicator["name"],
            "source": indicator["source"],
            "frequency": frequency,
            "reference": (
                format_reference(observation["reference_date"], indicator["frequency"])
                if observation else "-"
            ),
            "municipality": observation["municipality"] if observation else "-",
            "last_attempt": (
                _format_brasilia_timestamp(
                    latest_run.get("ended_at") or latest_run.get("started_at")
                )
                if latest_run else "-"
            ),
            "collection_result": collection_result,
            "freshness": freshness,
        })
    return rows


header = dbc.Navbar(
    dbc.Container([
        dbc.NavbarBrand("Painel Econômico do Maranhão", className="fw-bold"),
        html.Span("Dados abertos para decisões mais transparentes", className="navbar-text text-white-50"),
    ], fluid=True, class_name="dashboard-container"), color="success", dark=True, class_name="panel-navbar",
)

app.layout = html.Div([
    dcc.Download(id="download-series"),
    dcc.Download(id="download-comparison"),
    header,
    dbc.Container([
        dbc.Row(dbc.Col(html.Div([
            html.Div("MARANHÃO EM DADOS", className="eyebrow"),
            html.H1("Painel socioeconômico", className="dashboard-title"),
            html.P("Acompanhe os principais números do Maranhão e consulte de onde vêm os dados.", className="dashboard-subtitle"),
        ], className="dashboard-intro"))),
        html.Div([
            html.H2("Indicadores em destaque", className="section-title mb-1"),
            html.P("Últimos valores disponíveis para o local selecionado.", className="section-caption mb-3"),
        ], className="summary-heading"),
        dbc.Row([
            dbc.Col(dbc.Card(dbc.CardBody([
                html.Small("PIB"), html.H3(id="summary-pib", className="mb-0"), html.Small("R$ milhões"),
                html.Div(id="summary-pib-period", className="metric-reference"),
                html.Div(id="summary-pib-change", className="metric-change"),
                dcc.Graph(id="summary-pib-sparkline", responsive=True, config={"displayModeBar": False}, className="metric-sparkline"),
            ]), className="metric-card h-100"), md=3),
            dbc.Col(dbc.Card(dbc.CardBody([
                html.Small("População estimada"), html.H3(id="summary-populacao", className="mb-0"), html.Small("habitantes"),
                html.Div(id="summary-populacao-period", className="metric-reference"),
                html.Div(id="summary-populacao-change", className="metric-change"),
                dcc.Graph(id="summary-populacao-sparkline", responsive=True, config={"displayModeBar": False}, className="metric-sparkline"),
            ]), className="metric-card h-100"), md=3),
            dbc.Col(dbc.Card(dbc.CardBody([
                html.Small("Desocupação"), html.H3(id="summary-desemprego", className="mb-0"), html.Small("percentual"),
                html.Div(id="summary-desemprego-period", className="metric-reference"),
                html.Div(id="summary-desemprego-change", className="metric-change"),
                dcc.Graph(id="summary-desemprego-sparkline", responsive=True, config={"displayModeBar": False}, className="metric-sparkline"),
            ]), className="metric-card h-100"), md=3),
            dbc.Col(dbc.Card(dbc.CardBody([
                html.Small("Rendimento médio"), html.H3(id="summary-renda", className="mb-0"), html.Small("R$"),
                html.Div(id="summary-renda-period", className="metric-reference"),
                html.Div(id="summary-renda-change", className="metric-change"),
                dcc.Graph(id="summary-renda-sparkline", responsive=True, config={"displayModeBar": False}, className="metric-sparkline"),
            ]), className="metric-card h-100"), md=3),
        ], className="g-3 mb-4"),
        html.Div([
            html.H2("Evolução dos principais indicadores", className="section-title mb-1"),
            html.P(
                "Séries históricas oficiais do local selecionado. Os períodos variam conforme a fonte.",
                className="section-caption mb-3",
            ),
        ], className="summary-heading"),
        dbc.Row([
            dbc.Col(dbc.Card(dbc.CardBody([
                html.H3("Produto Interno Bruto", className="overview-chart-title"),
                dcc.Graph(
                    id="overview-pib-chart", responsive=True,
                    config={"displayModeBar": False}, className="overview-chart",
                    style={"height": "280px"},
                ),
            ]), className="overview-chart-card h-100"), lg=6),
            dbc.Col(dbc.Card(dbc.CardBody([
                html.H3("População estimada", className="overview-chart-title"),
                dcc.Graph(
                    id="overview-populacao-chart", responsive=True,
                    config={"displayModeBar": False}, className="overview-chart",
                    style={"height": "280px"},
                ),
            ]), className="overview-chart-card h-100"), lg=6),
            dbc.Col(dbc.Card(dbc.CardBody([
                html.H3("Taxa de desocupação", className="overview-chart-title"),
                dcc.Graph(
                    id="overview-desemprego-chart", responsive=True,
                    config={"displayModeBar": False}, className="overview-chart",
                    style={"height": "280px"},
                ),
            ]), className="overview-chart-card h-100"), lg=6),
            dbc.Col(dbc.Card(dbc.CardBody([
                html.H3("Rendimento médio", className="overview-chart-title"),
                dcc.Graph(
                    id="overview-renda-chart", responsive=True,
                    config={"displayModeBar": False}, className="overview-chart",
                    style={"height": "280px"},
                ),
            ]), className="overview-chart-card h-100"), lg=6),
        ], className="g-3 mb-4"),
        dbc.Row([
            dbc.Col([
                dbc.Label("Assunto", html_for="theme"),
                dcc.Dropdown(id="theme", value="Economia e comércio", clearable=False,
                    options=[{"label": "Todos os temas", "value": "Todos"}] + [{"label": name, "value": name} for name in THEMES]),
            ], md=3),
            dbc.Col([
                dbc.Label("O que você quer acompanhar?", html_for="indicator"),
                dcc.Dropdown(id="indicator", value="pib", clearable=False,
                    options=indicator_options("Economia e comércio")),
            ], md=5),
            dbc.Col([
                dbc.Label("Local", html_for="municipality"),
                dcc.Dropdown(id="municipality", value="Maranhão", clearable=False,
                    options=[{"label": "Maranhão", "value": "Maranhão"}],
                ),
            ], md=2),
            dbc.Col(dbc.Button("Atualizar visualização", id="refresh", color="success", className="w-100"), md=2),
        ], className="filter-panel g-2 mb-3 align-items-center"),
        dbc.Checkbox(
            id="include-demo", value=False,
            label="Incluir séries sintéticas de demonstração (não oficiais)",
            class_name="mb-3",
        ),
        dbc.Tabs([
            dbc.Tab([
                dbc.Row([
                    dbc.Col([
                        dbc.Row([
                            dbc.Col(dbc.Card(dbc.CardBody([
                                html.Small("Valor mais recente"),
                                html.H3(id="series-latest-value", className="mb-1"),
                                html.Div(id="series-latest-reference", className="metric-reference"),
                            ]), className="metric-card h-100"), md=6),
                            dbc.Col(dbc.Card(dbc.CardBody([
                                html.Small("Período anterior"),
                                html.H3(id="series-previous-value", className="mb-1"),
                                html.Div(id="series-previous-detail", className="metric-reference"),
                            ]), className="metric-card h-100"), md=6),
                        ], className="g-3 mb-3"),
                        html.H5("Histórico de valores", className="section-heading"),
                        dash_table.DataTable(
                            id="series-observations",
                            data=[],
                            columns=[
                                {"name": "Referência", "id": "reference"},
                                {"name": "Valor", "id": "value"},
                            ],
                            page_size=12,
                            style_table={"overflowX": "auto"},
                            style_cell={
                                "textAlign": "left", "padding": "8px",
                                "minWidth": "110px", "whiteSpace": "normal",
                            },
                            style_header={"fontWeight": "bold", "backgroundColor": "#e9f5ee"},
                            style_data_conditional=[
                                {"if": {"row_index": "odd"}, "backgroundColor": "#f6faf7"},
                            ],
                        ),
                    ], lg=8),
                    dbc.Col([
                        html.H5("Sobre este indicador", className="section-heading mt-3"),
                        html.Div(id="data-quality", className="quality-note"),
                        html.Div([
                            html.Small("Última referência: "), html.Span(id="latest-reference"), html.Br(),
                            html.Small("Coleta registrada em: "), html.Span(id="latest-collection"), html.Br(),
                            html.Small("Observações na série: "), html.Span(id="observation-count"),
                        ], className="small text-muted mb-2"),
                        html.Div([
                            html.Small("Frequência: "), html.Span(id="frequency"), html.Br(),
                            html.Small("Fonte: "), html.Span(id="source"), html.Br(),
                            html.Small("Cobertura geográfica: "), html.Span(id="coverage"), html.Br(),
                            html.Small("Situação da coleta: "), html.Span(id="collection-status"), html.Br(),
                            html.Small("Unidade e contexto: "), html.Span(id="indicator-context"), html.Br(),
                            html.Small("Método: "), html.Span(id="method"),
                            html.Br(), html.Small("Identificação da série: "), html.Span(id="series-reference"),
                            html.Br(), html.A("Abrir fonte", id="source-link", target="_blank", rel="noopener noreferrer"),
                        ], className="text-muted mt-3"),
                        html.Div(id="collection-health", className="quality-note quality-neutral mt-3"),
                    ], lg=4, className="indicator-info"),
                ], className="g-3"),
            ], label="Visão completa", tab_id="full-view"),
            dbc.Tab([
                html.P(
                    "Consulte indicadores com coleta oficial ativa no BCB, IBGE/SIDRA, SICONFI, "
                    "Comex Stat, SENATRAN/RENAVAM e EPE. Escolha tema, indicador, local e intervalo.",
                    className="section-caption mb-3",
                ),
                dbc.Row([
                    dbc.Col([
                        dbc.Label("Tema", html_for="query-theme"),
                        dcc.Dropdown(
                            id="query-theme", value="Economia e comércio", clearable=False,
                            options=[{"label": "Todos os temas", "value": "Todos"}]
                            + [{"label": name, "value": name} for name in THEMES],
                        ),
                    ], md=3),
                    dbc.Col([
                        dbc.Label("Indicador", html_for="query-indicator"),
                        dcc.Dropdown(
                            id="query-indicator", value="pib", clearable=False,
                            options=public_indicator_options("Economia e comércio"),
                        ),
                    ], md=4),
                    dbc.Col([
                        dbc.Label("Local", html_for="query-municipality"),
                        dcc.Dropdown(
                            id="query-municipality", value="Maranhão", clearable=False,
                            options=[{"label": "Maranhão (estadual)", "value": "Maranhão"}],
                        ),
                    ], md=3),
                    dbc.Col([
                        dbc.Row([
                            dbc.Col(dbc.Label("Intervalo de datas", html_for="query-period"), width="auto"),
                            dbc.Col(dbc.Button(
                                "Exibir histórico disponível", id="clear-query-period",
                                color="success",
                            ), width="auto"),
                        ], class_name="align-items-center justify-content-between"),
                        dcc.DatePickerRange(
                            id="query-period", start_date_placeholder_text="Data inicial",
                            end_date_placeholder_text="Data final", display_format="DD/MM/YYYY",
                            minimum_nights=0, clearable=True,
                        ),
                        html.Small(
                            "Sem datas, exibe todo o histórico disponível.",
                            className="d-block text-muted",
                        ),
                    ], md=5),
                    dbc.Col(dbc.Button(
                        "Exportar consulta CSV", id="export-series", color="success",
                        outline=True, className="w-100 mt-4",
                    ), md=3),
                ], className="filter-panel g-2 align-items-end"),
                dbc.Alert([
                    html.Div(id="query-api-details"),
                    html.Small(
                        "A consulta usa observações oficiais já coletadas e salvas no painel; "
                        "não dispara uma chamada em tempo real a cada filtro.",
                        className="d-block mt-2",
                    ),
                ], color="light", class_name="mt-3 mb-2"),
                html.Div(id="period-query-status", className="small text-muted my-3"),
                dbc.Row([
                    dbc.Col(dbc.Card(dbc.CardBody([
                        html.Small("Valor mais recente"),
                        html.H3(id="query-latest-value", className="mb-0"),
                        html.Div(id="query-latest-reference", className="metric-reference"),
                    ]), className="metric-card h-100"), md=4),
                    dbc.Col(dbc.Card(dbc.CardBody([
                        html.Small("Primeiro valor no intervalo"),
                        html.H3(id="query-first-value", className="mb-0"),
                        html.Div(id="query-first-reference", className="metric-reference"),
                    ]), className="metric-card h-100"), md=4),
                    dbc.Col(dbc.Card(dbc.CardBody([
                        html.Small("Observações no intervalo"),
                        html.H3(id="query-observation-count", className="mb-0"),
                        html.Div("Registros encontrados", className="metric-reference"),
                    ]), className="metric-card h-100"), md=4),
                ], className="g-3 mb-3"),
                dcc.Graph(id="period-query-chart", responsive=True),
                dash_table.DataTable(
                    id="period-query-observations", columns=[
                        {"name": "Local", "id": "municipality"},
                        {"name": "Referência", "id": "reference_date"},
                        {"name": "Valor", "id": "value"},
                        {"name": "Fonte / consulta", "id": "source_url"},
                        {"name": "Coletado em", "id": "collected_at"},
                        {"name": "Código IBGE", "id": "municipality_code"},
                    ], data=[], page_size=10,
                    style_table={"overflowX": "auto", "width": "100%"},
                    style_cell={
                        "textAlign": "left", "padding": "8px", "fontSize": "0.85rem",
                        "minWidth": "100px", "height": "auto", "whiteSpace": "normal",
                        "lineHeight": "1.35",
                    },
                    style_cell_conditional=[
                        {"if": {"column_id": "source_url"}, "minWidth": "240px", "maxWidth": "360px", "wordBreak": "break-all"},
                        {"if": {"column_id": "collected_at"}, "minWidth": "150px"},
                    ],
                    style_header={
                        "fontWeight": "bold", "backgroundColor": "#e9f5ee",
                        "whiteSpace": "normal", "height": "auto", "lineHeight": "1.3",
                    },
                    style_data_conditional=[
                        {"if": {"row_index": "odd"}, "backgroundColor": "#f6faf7"},
                    ],
                ),
            ], label="Consultar por período", tab_id="period-query"),
        ], id="main-tabs", active_tab="full-view", class_name="period-tabs mt-3"),
        dbc.Accordion([
            dbc.AccordionItem([
                html.P(
                    "Compare os dois períodos disponíveis mais recentes para cada indicador municipal. "
                    "Dados sintéticos só aparecem quando a opção correspondente é ativada.",
                    className="section-caption",
                ),
                dbc.Row([
                    dbc.Col([
                        dbc.Label("Indicador", html_for="compare-indicator"),
                        dcc.Dropdown(
                            id="compare-indicator", value="pib", clearable=False,
                            options=[
                                {"label": "PIB municipal (R$ milhões)", "value": "pib"},
                                {"label": "PIB municipal por habitante (R$ correntes)", "value": "pib_per_capita"},
                                {"label": "População estimada", "value": "populacao"},
                            ],
                        ),
                    ], md=3),
                    dbc.Col([
                        dbc.Label("Municípios", html_for="compare-municipalities"),
                        dcc.Dropdown(
                            id="compare-municipalities", multi=True, options=[], value=[],
                            placeholder="Selecione municípios para comparar",
                        ),
                    ], md=9),
                ], className="g-2"),
                dbc.Row([
                    dbc.Col([
                        dbc.Label("Exibição", html_for="compare-mode"),
                        dcc.RadioItems(
                            id="compare-mode", value="values", inline=True,
                            options=[
                                {"label": "Valores por período", "value": "values"},
                                {"label": "Variação percentual", "value": "change"},
                            ], className="my-2",
                            inputClassName="me-1", labelClassName="me-3",
                        ),
                    ], md=8),
                    dbc.Col(dbc.Button("Exportar histórico CSV", id="export-comparison", color="success", outline=True, className="w-100"), md=4),
                ], className="g-2 align-items-center"),
                dbc.Row(dbc.Col([
                    dbc.Label("Filtrar período", html_for="compare-period"),
                    dcc.DatePickerRange(
                        id="compare-period", start_date_placeholder_text="Período inicial",
                        end_date_placeholder_text="Período final", display_format="DD/MM/YYYY",
                        minimum_nights=0, clearable=True,
                    ),
                ], width="auto"), className="mb-2"),
                html.Div(id="comparison-period", className="small text-muted mt-2"),
                html.Div(id="comparison-source-info", className="small text-muted mb-2"),
                dcc.Graph(id="municipal-comparison-chart", responsive=True),
                dash_table.DataTable(
                    id="municipal-comparison-table",
                    columns=[], data=[], page_size=10, sort_action="native",
                    style_table={"overflowX": "auto", "width": "100%"},
                    style_cell={
                        "textAlign": "left", "padding": "8px", "minWidth": "110px",
                        "height": "auto", "whiteSpace": "normal", "lineHeight": "1.35",
                    },
                    style_header={
                        "fontWeight": "bold", "backgroundColor": "#e9f5ee",
                        "whiteSpace": "normal", "height": "auto", "lineHeight": "1.3",
                    },
                    style_data_conditional=[
                        {"if": {"row_index": "odd"}, "backgroundColor": "#f6faf7"},
                    ],
                ),
            ], title="Comparar municípios", item_id="municipal-comparison"),
            dbc.AccordionItem([
                html.P("Veja quais municípios têm os maiores ou menores valores.", className="section-caption"),
                dbc.Row([
                    dbc.Col([
                        dbc.Label("Indicador", html_for="ranking-indicator"),
                        dcc.Dropdown(
                            id="ranking-indicator", value="pib", clearable=False,
                            options=[
                                {"label": "PIB municipal (R$ milhões)", "value": "pib"},
                                {"label": "PIB municipal por habitante (R$ correntes)", "value": "pib_per_capita"},
                                {"label": "População estimada", "value": "populacao"},
                            ],
                        ),
                    ], md=3),
                    dbc.Col([
                        dbc.Label("Ano de referência", html_for="ranking-period"),
                        dcc.Dropdown(
                            id="ranking-period", options=[], value=None, clearable=False,
                            placeholder="Ano de referência",
                        ),
                    ], md=2),
                    dbc.Col(html.Div([
                        dbc.Label("Buscar município", html_for="ranking-search"),
                        dcc.Input(
                            id="ranking-search", type="search", value="", debounce=True,
                            placeholder="Buscar município", className="form-control",
                        ),
                    ]), md=4),
                    dbc.Col([
                        dbc.Label("Ordenação"),
                        dcc.RadioItems(
                            id="ranking-direction", value="maiores", inline=True,
                            options=[
                                {"label": "Maiores", "value": "maiores"},
                                {"label": "Menores", "value": "menores"},
                            ], className="my-2",
                            inputClassName="me-1", labelClassName="me-3",
                        ),
                    ], md=3),
                ], className="g-2 align-items-center mt-3"),
                html.Div(id="ranking-period-label", className="small text-muted mt-3"),
                html.Div(
                    dcc.Graph(id="municipal-ranking-chart", responsive=True),
                    role="group", **{"aria-label": "Gráfico de ranking municipal para o indicador e período selecionados"},
                ),
                dash_table.DataTable(
                    id="municipal-ranking-table",
                    columns=[
                        {"name": "Município", "id": "municipality"},
                        {"name": "Código IBGE", "id": "municipality_code"},
                        {"name": "Referência", "id": "reference_date"},
                        {"name": "Valor", "id": "value"},
                    ],
                    data=[], page_size=10, sort_action="native",
                    style_table={"overflowX": "auto", "width": "100%"},
                    style_cell={
                        "textAlign": "left", "padding": "8px", "minWidth": "110px",
                        "height": "auto", "whiteSpace": "normal", "lineHeight": "1.35",
                    },
                    style_header={
                        "fontWeight": "bold", "backgroundColor": "#e9f5ee",
                        "whiteSpace": "normal", "height": "auto", "lineHeight": "1.3",
                    },
                    style_data_conditional=[
                        {"if": {"row_index": "odd"}, "backgroundColor": "#f6faf7"},
                    ],
                ),
            ], title="Ranking municipal", item_id="municipal-ranking"),
            dbc.AccordionItem([
                html.Div([
                    html.Span("Nota sobre os dados", className="disclaimer-label"),
                    html.Span("Séries sintéticas estão identificadas no status de qualidade e não representam valores oficiais."),
                ], className="disclaimer-note"),
                html.P("Consulte a fonte, a frequência e o método de coleta de cada indicador.", className="section-caption"),
                dash_table.DataTable(
                    data=catalog_frame().to_dict("records"),
                    columns=[
                        {"name": column, "id": column, "presentation": "markdown" if column == "Abrir fonte" else "input"}
                        for column in catalog_frame().columns
                    ],
                    page_size=10, style_table={"overflowX": "auto", "width": "100%"},
                    style_cell={
                        "textAlign": "left", "padding": "8px", "minWidth": "120px",
                        "maxWidth": "320px", "height": "auto", "whiteSpace": "normal",
                        "lineHeight": "1.35",
                    },
                    style_header={
                        "fontWeight": "bold", "backgroundColor": "#e9f5ee",
                        "whiteSpace": "normal", "height": "auto", "lineHeight": "1.3",
                    },
                    style_data_conditional=[
                        {"if": {"row_index": "odd"}, "backgroundColor": "#f6faf7"},
                    ],
                ),
            ], title="Fontes e metodologia", item_id="catalog"),
        ], start_collapsed=True, always_open=True, class_name="advanced-sections mt-4"),
        html.Footer("Projeto de extensão UEMA - dados públicos, sujeitos à validação das fontes.", className="text-muted my-4"),
    ], fluid=True, class_name="dashboard-container dashboard-content"),
])


@app.callback(
    Output("indicator", "options"), Output("indicator", "value"),
    Input("theme", "value"), State("indicator", "value"),
)
def update_indicator_options(theme, selected_indicator):
    options = indicator_options(theme)
    values = {option["value"] for option in options}
    selected = selected_indicator if selected_indicator in values else options[0]["value"]
    return options, selected


@app.callback(
    Output("query-indicator", "options"), Output("query-indicator", "value"),
    Input("query-theme", "value"), State("query-indicator", "value"),
)
def update_query_indicator_options(theme, selected_indicator):
    options = public_indicator_options(theme)
    values = {option["value"] for option in options}
    selected = selected_indicator if selected_indicator in values else (
        options[0]["value"] if options else None
    )
    return options, selected


@app.callback(
    Output("municipality", "options"), Output("municipality", "value"),
    Input("indicator", "value"), Input("include-demo", "value"),
    State("municipality", "value"),
)
def update_geography_options(indicator_id, include_demo, selected_municipality):
    if indicator_id in NATIONAL_INDICATORS:
        options = [{"label": "Brasil (série nacional)", "value": "Brasil"}]
        selected = "Brasil"
        return options, selected

    municipalities = {"Maranhão"}
    data = db.municipal_observations(indicator_id, bool(include_demo))
    municipalities.update(data["municipality"].dropna().unique())
    options = [{"label": "Maranhão (estadual)", "value": "Maranhão"}]
    options.extend(
        {"label": name.removesuffix(" - MA"), "value": name}
        for name in sorted(municipalities - {"Maranhão"})
    )
    available = {option["value"] for option in options}
    selected = selected_municipality if selected_municipality in available else "Maranhão"
    return options, selected


@app.callback(
    Output("query-municipality", "options"), Output("query-municipality", "value"),
    Input("query-indicator", "value"),
    State("query-municipality", "value"),
)
def update_query_geography_options(indicator_id, selected_municipality):
    if not indicator_id:
        return [], None
    if indicator_id in NATIONAL_INDICATORS:
        options = [{"label": "Brasil (série nacional)", "value": "Brasil"}]
        selected = selected_municipality if selected_municipality == "Brasil" else "Brasil"
        return options, selected

    municipalities = {"Maranhão"}
    data = db.municipal_observations(indicator_id, include_demo=False)
    municipalities.update(data["municipality"].dropna().unique())
    options = [{"label": "Maranhão (estadual)", "value": "Maranhão"}]
    options.extend(
        {"label": name.removesuffix(" - MA"), "value": name}
        for name in sorted(municipalities - {"Maranhão"})
    )
    available = {option["value"] for option in options}
    selected = selected_municipality if selected_municipality in available else "Maranhão"
    return options, selected


@app.callback(
    Output("query-period", "start_date"), Output("query-period", "end_date"),
    Input("clear-query-period", "n_clicks"), prevent_initial_call=True,
)
def clear_query_period(_):
    return None, None


@app.callback(
    Output("period-query-chart", "figure"), Output("period-query-observations", "data"),
    Output("period-query-status", "children"),
    Output("query-latest-value", "children"), Output("query-latest-reference", "children"),
    Output("query-first-value", "children"), Output("query-first-reference", "children"),
    Output("query-observation-count", "children"), Output("query-api-details", "children"),
    Input("query-indicator", "value"), Input("query-municipality", "value"),
    Input("query-period", "start_date"), Input("query-period", "end_date"),
)
@_serialize_plotly_callback
def update_period_query(indicator_id, municipality, start_date, end_date):
    if not indicator_id:
        figure = px.line(title="Selecione um indicador com coleta oficial ativa", template="plotly_white")
        return (
            figure, [], "Este tema não tem indicadores com coleta oficial ativa.",
            "-", "-", "-", "-", "0", "",
        )

    indicator = next(item for item in CATALOG if item["id"] == indicator_id)
    if not municipality:
        figure = px.line(title="Selecione o local da consulta", template="plotly_white")
        return figure, [], "Selecione um local para consultar as observações.", "-", "-", "-", "-", "0", ""

    data = db.observations(indicator_id, municipality, include_demo=False).copy()
    data = data[data["source_url"].map(
        lambda source_url: observation_status(source_url).startswith("URL de fonte pública")
    )]
    available_data = data.copy()
    if start_date:
        data = data[data["reference_date"] >= start_date]
    if end_date:
        data = data[data["reference_date"] <= end_date]

    run_sources = collection_sources(indicator)
    latest_run = None
    if run_sources:
        latest_run = db.latest_run(run_sources[0]) or db.latest_run(run_sources[1])
    collection_status = "Nenhuma tentativa de coleta registrada."
    if latest_run:
        collection_status = f"Última tentativa: {latest_run['started_at']} — {latest_run['status']}."
        if latest_run["detail"]:
            collection_status += f" {latest_run['detail']}"

    api_source = indicator["source_url"]
    if not data.empty:
        recorded_url = data.iloc[-1]["source_url"].split(" | ")[0]
        if urlparse(recorded_url).hostname in OFFICIAL_HOSTS:
            api_source = recorded_url
    api_details = html.Div([
        html.Strong(f"Fonte oficial: {indicator['source']}"),
        html.Span(
            f" | API: {indicator['method']} | Série: {indicator['series_reference']} "
            f"| Frequência: {indicator['frequency']} | {collection_status}",
        ),
        html.Br(),
        html.A("Abrir fonte/API pública", href=api_source, target="_blank", rel="noopener noreferrer"),
        html.Span(f" | {indicator['coverage']}"),
    ])

    if data.empty:
        figure = px.line(
            title=f"Sem observações oficiais de {indicator['name']} no intervalo selecionado",
            template="plotly_white",
        )
        status = "Nenhuma observação oficial encontrada para os filtros selecionados."
        if not available_data.empty and "reference_date" in available_data:
            available_dates = pd.to_datetime(available_data["reference_date"], errors="coerce").dropna()
            if not available_dates.empty:
                status = (
                    f"Nenhuma observação no intervalo selecionado. Há {len(available_data)} "
                    f"observação(ões) oficial(is) disponível(is) entre "
                    f"{available_dates.min().strftime('%d/%m/%Y')} e "
                    f"{available_dates.max().strftime('%d/%m/%Y')}. "
                    'Clique em "Exibir histórico disponível" para ver a série.'
                )
        return (
            figure, [], status,
            "-", "-", "-", "-", "0", api_details,
        )

    data["reference_date"] = pd.to_datetime(data["reference_date"], errors="coerce")
    data["value"] = pd.to_numeric(data["value"], errors="coerce")
    data = data.dropna(subset=["reference_date", "value"])
    if data.empty:
        figure = px.line(title="Sem datas ou valores válidos para exibir", template="plotly_white")
        return (
            figure, [], "As observações encontradas não têm datas ou valores válidos.",
            "-", "-", "-", "-", "0", api_details,
        )

    data = data.sort_values("reference_date")
    figure = px.line(
        data, x="reference_date", y="value", markers=True, title=indicator["name"],
        labels={"value": indicator["unit"], "reference_date": "Referência"},
        template="plotly_white",
    )
    figure.update_layout(template="plotly_white", margin=dict(l=20, r=20, t=55, b=20))
    first = data.iloc[0]
    latest = data.iloc[-1]
    table_data = data.sort_values("reference_date", ascending=False).copy()
    table_data["reference_date"] = table_data["reference_date"].dt.strftime("%d/%m/%Y")
    table_data["value"] = table_data["value"].map(format_value)
    status = (
        f"{len(data)} observação(ões) de {indicator['name']} para {municipality}. "
        f"Referências entre {data['reference_date'].min().strftime('%d/%m/%Y')} e "
        f"{data['reference_date'].max().strftime('%d/%m/%Y')}."
    )
    columns = [
        "municipality", "reference_date", "value", "source_url", "collected_at", "municipality_code",
    ]
    return (
        figure, table_data[columns].to_dict("records"), status,
        f"{format_value(latest['value'])} {indicator['unit']}".strip(),
        f"Referência: {format_reference(latest['reference_date'], indicator['frequency'])}",
        f"{format_value(first['value'])} {indicator['unit']}".strip(),
        f"Referência: {format_reference(first['reference_date'], indicator['frequency'])}",
        str(len(data)),
        api_details,
    )


@app.callback(
    Output("series-latest-value", "children"), Output("series-latest-reference", "children"),
    Output("series-previous-value", "children"), Output("series-previous-detail", "children"),
    Output("series-observations", "data"), Output("series-observations", "columns"),
    Output("frequency", "children"), Output("source", "children"), Output("method", "children"),
    Output("coverage", "children"), Output("collection-status", "children"),
    Output("indicator-context", "children"), Output("series-reference", "children"),
    Output("source-link", "href"),
    Output("data-quality", "children"), Output("data-quality", "className"),
    Output("latest-reference", "children"), Output("latest-collection", "children"),
    Output("observation-count", "children"), Output("collection-health", "children"),
    Output("collection-health", "className"),
    Input("indicator", "value"), Input("municipality", "value"), Input("refresh", "n_clicks"),
    Input("include-demo", "value"),
)
@_serialize_plotly_callback
def update_dashboard(indicator_id, municipality, _, include_demo):
    indicator = next(i for i in CATALOG if i["id"] == indicator_id)
    data = db.observations(indicator_id, municipality, bool(include_demo))
    run_sources = {
        "Banco Central do Brasil": (f"Banco Central do Brasil: {indicator_id}", "Banco Central do Brasil"),
        "IBGE/SIDRA": (f"IBGE/SIDRA: {indicator_id}", "IBGE/SIDRA"),
        "IBGE/PNAD": (f"IBGE/SIDRA: {indicator_id}", "IBGE/SIDRA"),
        "Tesouro Nacional/SICONFI": (
            "Tesouro Nacional/SICONFI: arrecadacao, icms", "Tesouro Nacional/SICONFI",
        ),
        "Comex Stat": (
            "Comex Stat: exportacoes, importacoes, saldo_comercial", "Comex Stat",
        ),
        "SENATRAN/RENAVAM": ("SENATRAN/RENAVAM: frota", "SENATRAN/RENAVAM"),
        "SENATRAN/RENAINF": ("SENATRAN/RENAINF: infracoes", "SENATRAN/RENAINF"),
        "EPE": ("EPE: energia", "EPE"),
        "Tesouro Transparente": ("Tesouro Transparente: FPM", "Tesouro Transparente"),
        "SEPLAN-MA/IMESC": ("SEPLAN-MA/IMESC: IDHM", "SEPLAN-MA/IMESC"),
        "Portal da Transparência": (
            "Portal da Transparência: transferencias, convenios", "Portal da Transparência",
        ),
    }.get(indicator["source"])
    latest_run = None
    if run_sources:
        latest_run = db.latest_run(run_sources[0]) or db.latest_run(run_sources[1])
    if latest_run is None:
        collection_health = "Nenhuma tentativa de coleta registrada para esta fonte."
        collection_health_style = "quality-neutral"
    else:
        collection_health = f"Última tentativa: {latest_run['started_at']} — {latest_run['status']}."
        if latest_run["detail"]:
            collection_health += f" {latest_run['detail']}"
        collection_health_style = (
            "quality-warning"
            if latest_run["status"] != "success" or latest_run["detail"]
            else "quality-success"
        )
    table_columns = [
        {"name": "Referência", "id": "reference"},
        {"name": f"Valor ({indicator['unit']})" if indicator["unit"] else "Valor", "id": "value"},
    ]
    if data.empty:
        quality_message = (
            "A série disponível é nacional e não representa exclusivamente o Maranhão."
            if indicator_id in NATIONAL_INDICATORS
            else "Sem observações disponíveis para este recorte. Tente habilitar os dados de demonstração ou aguarde a próxima coleta."
        )
        return (
            "-", "Sem referência disponível", "-", "Sem período anterior para comparação.",
            [], table_columns,
            indicator["frequency"], indicator["source"], indicator["method"],
            indicator["coverage"], indicator["collection_status"], indicator["context"],
            indicator["series_reference"], indicator["source_url"],
            quality_message, "quality-note quality-neutral", "-", "-", "0",
            collection_health, f"quality-note {collection_health_style} mt-3",
        )
    is_demo = data["source_url"].str.startswith("demo://")
    if is_demo.all():
        quality, quality_style = "Dados sintéticos de demonstração; não são valores oficiais.", "quality-warning"
    elif is_demo.any():
        quality, quality_style = "Série mista: contém dados sintéticos e coletados; use com cautela.", "quality-warning"
    elif data["source_url"].map(lambda url: observation_status(url).startswith("URL de fonte pública")).all():
        quality, quality_style = "URL de fonte pública registrada; confira tabela, unidade e cobertura no catálogo.", "quality-success"
    else:
        quality, quality_style = "Fonte registrada; validação oficial pendente.", "quality-neutral"
    latest = data.iloc[-1]
    latest_value = f"{format_value(latest['value'])} {indicator['unit']}".strip()
    latest_reference_label = f"Referência: {format_reference(latest['reference_date'], indicator['frequency'])}"
    previous_value = "-"
    previous_detail = "Sem período anterior para comparação."
    if len(data) > 1:
        previous = data.iloc[-2]
        previous_value = f"{format_value(previous['value'])} {indicator['unit']}".strip()
        difference = float(latest["value"]) - float(previous["value"])
        difference_unit = "p.p." if indicator["unit"] == "%" else indicator["unit"]
        difference_value = f"{format_value(difference)} {difference_unit}".strip()
        if difference >= 0:
            difference_value = f"+{difference_value}"
        previous_reference = format_reference(previous["reference_date"], indicator["frequency"])
        previous_detail = (
            f"Referência: {previous_reference} · Diferença vs. período anterior: {difference_value}"
        )
    table_data = [
        {
            "reference": format_reference(row["reference_date"], indicator["frequency"]),
            "value": format_value(row["value"]),
        }
        for _, row in data.iloc[::-1].iterrows()
    ]
    latest_collection = pd.to_datetime(data["collected_at"], errors="coerce").max()
    collection_label = latest_collection.strftime("%d/%m/%Y %H:%M") if pd.notna(latest_collection) else "-"
    return (
        latest_value, latest_reference_label, previous_value, previous_detail,
        table_data, table_columns,
        indicator["frequency"], indicator["source"], indicator["method"],
        indicator["coverage"], indicator["collection_status"], indicator["context"],
        indicator["series_reference"], indicator["source_url"],
        quality, f"quality-note {quality_style}",
        f"{pd.to_datetime(latest['reference_date']).strftime('%d/%m/%Y')} — {reference_freshness(latest['reference_date'], indicator['frequency'])}",
        collection_label, str(len(data)), collection_health,
        f"quality-note {collection_health_style} mt-3",
    )


@app.callback(
    Output("summary-pib", "children"), Output("summary-pib-period", "children"),
    Output("summary-pib-change", "children"), Output("summary-pib-sparkline", "figure"),
    Output("summary-populacao", "children"), Output("summary-populacao-period", "children"),
    Output("summary-populacao-change", "children"), Output("summary-populacao-sparkline", "figure"),
    Output("summary-desemprego", "children"), Output("summary-desemprego-period", "children"),
    Output("summary-desemprego-change", "children"), Output("summary-desemprego-sparkline", "figure"),
    Output("summary-renda", "children"), Output("summary-renda-period", "children"),
    Output("summary-renda-change", "children"), Output("summary-renda-sparkline", "figure"),
    Output("overview-pib-chart", "figure"),
    Output("overview-populacao-chart", "figure"),
    Output("overview-desemprego-chart", "figure"),
    Output("overview-renda-chart", "figure"),
    Input("municipality", "value"), Input("refresh", "n_clicks"), Input("include-demo", "value"),
)
@_serialize_plotly_callback
def update_summary(municipality, _, include_demo):
    summary_ids = ("pib", "populacao", "desemprego", "renda")
    values = []
    trend_figures = []
    for indicator_id in summary_ids:
        observations = db.observations(indicator_id, municipality, bool(include_demo))
        if not observations.empty:
            observations["reference_date"] = pd.to_datetime(
                observations["reference_date"], format="%Y-%m-%d", errors="coerce",
            )
            observations["value"] = pd.to_numeric(observations["value"], errors="coerce")
            observations = observations.dropna(subset=["reference_date", "value"]).sort_values("reference_date")
        if observations.empty:
            values.extend(("-", "Sem período disponível", "Variação indisponível", sparkline_figure(observations)))
            trend_figures.append(
                overview_trend_figure(observations, next(item for item in CATALOG if item["id"] == indicator_id))
            )
            continue

        latest = observations.iloc[-1]
        indicator = next(item for item in CATALOG if item["id"] == indicator_id)
        freshness = reference_freshness(latest["reference_date"], indicator["frequency"])
        reference = f"{format_reference(latest['reference_date'], indicator['frequency'])} — {freshness}"
        if str(latest["source_url"]).startswith("demo://"):
            reference += " - demonstração"
        if len(observations) > 1:
            previous_value = float(observations.iloc[-2]["value"])
            if indicator_id == "desemprego":
                change = float(latest["value"]) - previous_value
                change_label = f"{change:+.1f}".replace(".", ",") + " p.p. vs. período anterior"
            elif previous_value != 0:
                change = (float(latest["value"]) / previous_value - 1) * 100
                change_label = f"{change:+.1f}".replace(".", ",") + "% vs. período anterior"
            else:
                change_label = "Variação percentual indisponível (base anterior igual a zero)"
        else:
            change_label = "Sem período anterior para comparar"
        values.extend((
            format_value(latest["value"]), f"Referência: {reference}",
            change_label, sparkline_figure(observations),
        ))
        trend_figures.append(overview_trend_figure(observations, indicator))
    return [*values, *trend_figures]


@app.callback(
    Output("compare-municipalities", "options"), Output("compare-municipalities", "value"),
    Input("compare-indicator", "value"), Input("include-demo", "value"),
    State("compare-municipalities", "value"),
)
def update_municipality_options(indicator_id, include_demo, selected_municipalities):
    data = municipal_indicator_data(indicator_id, bool(include_demo))
    municipalities = sorted(data["municipality"].unique())
    options = [
        {"label": municipality.removesuffix(" - MA"), "value": municipality}
        for municipality in municipalities
    ]
    available = set(municipalities)
    selected = [name for name in (selected_municipalities or []) if name in available]
    if not selected:
        preferred = {"São Luís", "Imperatriz", "Caxias", "Timon", "Balsas"}
        selected = [name for name in municipalities if name.removesuffix(" - MA") in preferred]
    return options, selected


def indicator_source_name(indicator_id, indicator):
    if indicator_id == "pib_per_capita":
        return "IBGE/SIDRA"
    return indicator["source"] if indicator is not None else "Fonte não identificada"


@app.callback(
    Output("comparison-source-info", "children"),
    Input("compare-indicator", "value"),
    Input("include-demo", "value"),
)
def update_comparison_source_info(indicator_id, include_demo):
    if indicator_id == "pib_per_capita":
        name = "PIB municipal por habitante"
        unit = "R$ correntes por habitante"
        source = "IBGE/SIDRA"
        coverage = "Municípios do Maranhão com PIB e população no mesmo ano"
        reference = "Derivado: PIB SIDRA 5938/37 dividido por população SIDRA 6579/9324"
    else:
        indicator = next((item for item in CATALOG if item["id"] == indicator_id), None)
        if indicator is None:
            return "Indicador municipal inválido."
        name = indicator["name"]
        unit = indicator["unit"]
        source = indicator["source"]
        coverage = indicator["coverage"]
        reference = indicator["series_reference"]

    data = municipal_indicator_data(indicator_id, bool(include_demo))
    quality = "Sem dados municipais disponíveis."
    if not data.empty:
        source_urls = data["source_url"].dropna().astype(str).unique()
        if all(url.startswith("demo://") for url in source_urls):
            quality = "Dados sintéticos de demonstração; não são valores oficiais."
        elif any(url.startswith("demo://") for url in source_urls):
            quality = "Série contém dados sintéticos; use com cautela."
        else:
            quality = "Observações municipais registradas a partir de fonte pública."

    return [
        html.Strong(f"{name}"),
        html.Span(f" | Fonte: {source}"),
        html.Span(f" | Unidade: {unit}"),
        html.Span(f" | Cobertura: {coverage}"),
        html.Br(),
        html.Span(f"Série: {reference}"),
        html.Br(),
        html.Span(f"Qualidade: {quality}"),
    ]


@app.callback(
    Output("municipal-comparison-chart", "figure"), Output("comparison-period", "children"),
    Output("municipal-comparison-table", "columns"), Output("municipal-comparison-table", "data"),
    Input("compare-indicator", "value"), Input("compare-municipalities", "value"),
    Input("refresh", "n_clicks"), Input("compare-mode", "value"),
    Input("compare-period", "start_date"), Input("compare-period", "end_date"),
    Input("include-demo", "value"),
)
@_serialize_plotly_callback
def update_municipal_comparison(indicator_id, selected_municipalities, _, compare_mode, start_date, end_date, include_demo):
    data = municipal_indicator_data(indicator_id, bool(include_demo))
    empty_columns = []
    def empty_comparison(message):
        return px.bar(title=message, template="plotly_white"), "", empty_columns, []

    if not selected_municipalities or data.empty:
        return empty_comparison("Selecione municípios com dados disponíveis")

    data = data[data["municipality"].isin(selected_municipalities)]
    if start_date:
        data = data[data["reference_date"] >= start_date]
    if end_date:
        data = data[data["reference_date"] <= end_date]
    if data.empty:
        return empty_comparison("Sem dados no período selecionado")
    periods = sorted(data["reference_date"].unique())[-2:]
    if len(periods) < 2:
        return empty_comparison("São necessários dois períodos para comparar")
    data = data[data["reference_date"].isin(periods)].copy()
    indicator = next((item for item in CATALOG if item["id"] == indicator_id), None)
    if indicator_id == "pib_per_capita":
        indicator_name, indicator_unit = "PIB municipal por habitante", "R$ correntes por habitante"
    elif indicator is not None:
        indicator_name, indicator_unit = indicator["name"], indicator["unit"]
    else:
        return empty_comparison("Indicador municipal inválido")
    period_labels = [period[:4] for period in periods]
    if compare_mode == "change":
        values = data.pivot(index="municipality", columns="reference_date", values="value")
        values = values.dropna(subset=periods)
        values = values.loc[values[periods[-2]] != 0]
        if values.empty:
            return empty_comparison("Variação indisponível: sem dois períodos completos ou base anterior igual a zero")
        change = ((values[periods[-1]] / values[periods[-2]]) - 1) * 100
        comparison = change.rename("change").reset_index()
        code_by_name = data.drop_duplicates("municipality").set_index("municipality")["municipality_code"]
        comparison["municipality_code"] = comparison["municipality"].map(code_by_name)
        comparison["municipality_code"] = comparison["municipality_code"].astype("string").str.zfill(7)
        comparison["municipality"] = comparison["municipality"].str.removesuffix(" - MA")
        comparison = comparison.sort_values("change")
        fig = px.bar(
            comparison, x="change", y="municipality", orientation="h", text="change",
            title=f"Variação de {indicator_name}", labels={"change": "%", "municipality": "Município"},
            template="plotly_white",
        )
        fig.update_traces(texttemplate="%{x:+.1f}%", textposition="outside", cliponaxis=False)
        description = (
            f"Variação percentual entre {period_labels[-2]} e {period_labels[-1]}. "
            f"Fonte: {indicator_source_name(indicator_id, indicator)}."
            + (
                " Série sintética incluída; não oficial."
                if data["source_url"].astype(str).str.startswith("demo://").any()
                else ""
            )
        )
        table_columns = [
            {"name": "Município", "id": "municipality"},
            {"name": "Código IBGE", "id": "municipality_code"},
            {"name": f"Variação {period_labels[-2]}–{period_labels[-1]} (%)", "id": "change"},
        ]
        table_data = comparison.to_dict("records")
    else:
        data["period"] = data["reference_date"].str[:4]
        data["municipality"] = data["municipality"].str.removesuffix(" - MA")
        fig = px.bar(
            data, x="value", y="municipality", color="period", barmode="group",
            orientation="h", text="value", hover_data={"reference_date": True, "value": ":,.2f"},
            title=indicator_name, labels={"value": indicator_unit, "municipality": "Município", "period": "Ano"},
            template="plotly_white",
        )
        fig.update_traces(texttemplate="%{x:,.0f}", textposition="outside", cliponaxis=False)
        description = (
            f"Valores de {period_labels[-2]} e {period_labels[-1]}. "
            f"Fonte: {indicator_source_name(indicator_id, indicator)}."
            + (
                " Série sintética incluída; não oficial."
                if data["source_url"].astype(str).str.startswith("demo://").any()
                else ""
            )
        )
        table_columns = [
            {"name": "Município", "id": "municipality"},
            {"name": "Código IBGE", "id": "municipality_code"},
            {"name": "Referência", "id": "reference_date"},
            {"name": f"Valor ({indicator_unit})", "id": "value"},
        ]
        table_data = data[["municipality", "municipality_code", "reference_date", "value"]].to_dict("records")
    fig.update_layout(template="plotly_white", margin=dict(l=20, r=45, t=55, b=20), yaxis_title=None)
    return fig, description, table_columns, table_data


@app.callback(
    Output("ranking-period", "options"), Output("ranking-period", "value"),
    Input("ranking-indicator", "value"), Input("include-demo", "value"),
    State("ranking-period", "value"),
)
def update_ranking_period_options(indicator_id, include_demo, selected_period):
    data = municipal_indicator_data(indicator_id, bool(include_demo))
    periods = sorted(data["reference_date"].dropna().unique())
    options = [{"label": period[:4], "value": period} for period in periods]
    if not periods:
        return options, None
    period = selected_period if selected_period in periods else periods[-1]
    return options, period


@app.callback(
    Output("municipal-ranking-chart", "figure"), Output("ranking-period-label", "children"),
    Output("municipal-ranking-table", "data"),
    Input("ranking-indicator", "value"), Input("ranking-period", "value"),
    Input("ranking-search", "value"), Input("ranking-direction", "value"),
    Input("refresh", "n_clicks"), Input("include-demo", "value"),
)
@_serialize_plotly_callback
def update_municipal_ranking(indicator_id, reference_period, municipality_search, direction, _, include_demo):
    data = municipal_indicator_data(indicator_id, bool(include_demo))
    indicator = next((item for item in CATALOG if item["id"] == indicator_id), None)
    if indicator_id == "pib_per_capita":
        indicator_name, indicator_unit = "PIB municipal por habitante", "R$ correntes por habitante"
    elif indicator is not None:
        indicator_name, indicator_unit = indicator["name"], indicator["unit"]
    else:
        return px.bar(title="Selecione um indicador municipal válido", template="plotly_white"), "Selecione um indicador para exibir o ranking.", []
    if not reference_period or data.empty:
        return px.bar(title="Sem dados municipais disponíveis para este indicador", template="plotly_white"), "Sem período de referência disponível.", []

    data = data[data["reference_date"] == reference_period].copy()
    search = (municipality_search or "").strip()
    if search:
        normalized_search = _normalize_municipality(search)
        normalized_names = data["municipality"].map(_normalize_municipality)
        data = data[normalized_names.str.contains(normalized_search, regex=False, na=False)]
    if data.empty:
        fig = px.bar(title="Nenhum município encontrado para os filtros selecionados", template="plotly_white")
        return fig, f"Referência: {reference_period[:4]} | Nenhum município corresponde à busca.", []

    data["municipality"] = data["municipality"].str.removesuffix(" - MA")
    data = data.sort_values(
        ["value", "municipality"],
        ascending=[direction == "menores", True],
    )
    table_source = data.copy()
    data = data.head(10)
    title = "10 menores valores" if direction == "menores" else "10 maiores valores"
    fig = px.bar(
        data, x="value", y="municipality", orientation="h", text="value",
        title=f"{title} de {indicator_name} - {reference_period[:4]}",
        labels={"value": indicator_unit, "municipality": "Município"},
        hover_data={"value": ":,.2f"},
        template="plotly_white",
    )
    fig.update_traces(texttemplate="%{x:,.2f}", textposition="outside", cliponaxis=False)
    fig.update_layout(
        template="plotly_white", margin=dict(l=20, r=65, t=55, b=20),
        yaxis={"categoryorder": "array", "categoryarray": data["municipality"].tolist()[::-1]},
    )
    shown = len(data)
    match_text = f" | Busca: {search}" if search else ""
    status = f"Referência: {reference_period[:4]} | Exibindo {shown} município(s) no recorte{match_text}."
    table_data = [
        {
            "municipality": name,
            "municipality_code": code,
            "reference_date": reference_period[:4],
            "value": format_value(value),
        }
        for name, code, value in zip(table_source["municipality"], table_source["municipality_code"], table_source["value"])
    ]
    return fig, status, table_data


@app.callback(
    Output("download-series", "data"), Input("export-series", "n_clicks"),
    State("query-indicator", "value"), State("query-municipality", "value"),
    State("query-period", "start_date"), State("query-period", "end_date"),
    prevent_initial_call=True,
)
def export_series(_, indicator_id, municipality, start_date, end_date):
    data = db.observations(indicator_id, municipality, include_demo=False).copy()
    data = data[data["source_url"].map(
        lambda source_url: observation_status(source_url).startswith("URL de fonte pública")
    )]
    if start_date:
        data = data[data["reference_date"] >= start_date]
    if end_date:
        data = data[data["reference_date"] <= end_date]
    indicator = next(item for item in CATALOG if item["id"] == indicator_id)
    data.insert(0, "indicator", indicator["name"])
    data.insert(1, "unit", indicator["unit"])
    data.insert(2, "geography", municipality)
    data.insert(3, "series_reference", indicator["series_reference"])
    data.insert(4, "coverage", indicator["coverage"])
    data.insert(5, "source_page", indicator["source_url"])
    data["source_status"] = data["source_url"].map(observation_status)
    return dcc.send_data_frame(
        data.to_csv, f"serie_{indicator_id}.csv", index=False, sep=";", decimal=",", encoding="utf-8-sig",
    )


@app.callback(
    Output("download-comparison", "data"), Input("export-comparison", "n_clicks"),
    State("compare-indicator", "value"), State("compare-municipalities", "value"),
    State("compare-period", "start_date"), State("compare-period", "end_date"),
    State("include-demo", "value"), prevent_initial_call=True,
)
def export_comparison(_, indicator_id, selected_municipalities, start_date, end_date, include_demo):
    data = municipal_indicator_data(indicator_id, bool(include_demo))
    if selected_municipalities:
        data = data[data["municipality"].isin(selected_municipalities)].copy()
    else:
        data = data.iloc[0:0].copy()
    if start_date:
        data = data[data["reference_date"] >= start_date]
    if end_date:
        data = data[data["reference_date"] <= end_date]
    indicator = next((item for item in CATALOG if item["id"] == indicator_id), None)
    if indicator_id == "pib_per_capita":
        indicator_name, indicator_unit = "PIB municipal por habitante", "R$ correntes por habitante"
        series_reference = "Derivado: PIB SIDRA 5938/37 dividido por população SIDRA 6579/9324"
        source_page = "https://sidra.ibge.gov.br/"
        coverage = "Municípios do Maranhão com PIB e população no mesmo ano"
    elif indicator is not None:
        indicator_name, indicator_unit = indicator["name"], indicator["unit"]
        series_reference = indicator["series_reference"]
        source_page = indicator["source_url"]
        coverage = indicator["coverage"]
    else:
        raise ValueError(f"Indicador municipal inválido para exportação: {indicator_id}")
    data.insert(0, "indicator", indicator_name)
    data.insert(1, "unit", indicator_unit)
    data.insert(2, "series_reference", series_reference)
    data.insert(3, "source_page", source_page)
    data.insert(4, "coverage", coverage)
    data["municipality"] = data["municipality"].str.removesuffix(" - MA")
    data["source_status"] = data["source_url"].map(observation_status)
    return dcc.send_data_frame(
        data.to_csv, f"municipios_{indicator_id}.csv", index=False, sep=";", decimal=",", encoding="utf-8-sig",
    )


if __name__ == "__main__":
    debug = os.getenv("DASH_DEBUG", "").strip().lower() in {"1", "true", "yes", "on"}
    app.run(debug=debug)
