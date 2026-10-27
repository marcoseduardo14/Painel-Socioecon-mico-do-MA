"""Interface pública do Painel Econômico do Maranhão."""
from pathlib import Path

import dash_bootstrap_components as dbc
import pandas as pd
import plotly.express as px
from dash import Dash, Input, Output, State, dcc, html, dash_table

from src.catalog import CATALOG, catalog_frame
from src.database import Database

BASE_DIR = Path(__file__).parent
db = Database(BASE_DIR / "data" / "painel.db")
db.initialize()

app = Dash(__name__, external_stylesheets=[dbc.themes.FLATLY], title="Painel Socioeconômico do Maranhão")
server = app.server

THEMES = {
    "Economia e comércio": {"selic", "cambio_usd", "credito_pf", "pib", "ipca", "exportacoes", "importacoes", "saldo_comercial"},
    "Trabalho e renda": {"desemprego", "empregos_formais", "renda"},
    "População e desenvolvimento": {"populacao", "idh", "desenvolvimento", "pobreza", "escolaridade", "mortalidade_infantil"},
    "Finanças públicas": {"arrecadacao", "icms", "fpm", "transferencias", "convenios"},
    "Infraestrutura e serviços": {"frota", "infracoes", "leitos", "saneamento", "energia"},
    "Turismo e ciência": {"pd_projetos", "bolsas", "turistas", "receita_turismo"},
}


def format_value(value):
    return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

def format_reference(reference_date, frequency):
    parsed = pd.to_datetime(reference_date, errors="coerce")
    if pd.isna(parsed):
        return "-"
    if frequency == "Anual":
        return str(parsed.year)
    if frequency == "Trimestral":
        return f"{parsed.quarter}º tri/{parsed.year}"
    if frequency == "Mensal":
        return parsed.strftime("%m/%Y")
    return parsed.strftime("%d/%m/%Y")


def sparkline_figure(data):
    recent = data.tail(12)
    fig = px.line(recent, x="reference_date", y="value") if not recent.empty else px.line()
    fig.update_traces(line={"color": "#17624f", "width": 2}, hovertemplate="%{y:,.2f}<extra></extra>")
    fig.update_layout(
        template="plotly_white", height=58, margin=dict(l=0, r=0, t=4, b=4),
        showlegend=False, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(visible=False, fixedrange=True)
    fig.update_yaxes(visible=False, fixedrange=True)
    return fig


def indicator_options(theme):
    indicator_ids = THEMES.get(theme)
    return [
        {"label": f"{indicator['name']} - {indicator['source']}", "value": indicator["id"]}
        for indicator in CATALOG
        if indicator_ids is None or indicator["id"] in indicator_ids
    ]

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
                    options=[{"label": "Maranhão", "value": "Maranhão"}, {"label": "Brasil", "value": "Brasil"}],
                ),
            ], md=2),
            dbc.Col(dbc.Button("Atualizar painel", id="refresh", color="success", className="w-100"), md=2),
        ], className="filter-panel g-2 mb-3 align-items-center"),
        html.H2("Resumo do Maranhão", className="section-title mt-4 mb-2"),
        dbc.Row([
            dbc.Col(dbc.Card(dbc.CardBody([
                html.Small("PIB estadual"), html.H3(id="summary-pib", className="mb-0"), html.Small("R$ milhões"),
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
        ], className="g-3 mb-3"),
        dbc.Row([
            dbc.Col(dcc.Graph(id="series-chart", responsive=True), lg=8),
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
                    html.Small("Método: "), html.Span(id="method"),
                ], className="text-muted mt-3"),
                dbc.Button("Exportar série CSV", id="export-series", color="success", outline=True, size="sm", className="mt-3"),
            ], lg=4),
        ], className="g-3"),
        dbc.Accordion([
            dbc.AccordionItem([
                dbc.Row(dbc.Col(dcc.DatePickerRange(
                    id="series-period", start_date_placeholder_text="Data inicial",
                    end_date_placeholder_text="Data final", display_format="DD/MM/YYYY",
                    minimum_nights=0, clearable=True,
                ), width="auto"), className="mb-3"),
                dash_table.DataTable(
                    id="recent-observations", columns=[
                        {"name": "Referência", "id": "reference_date"},
                        {"name": "Valor", "id": "value"},
                        {"name": "Fonte", "id": "source_url"},
                        {"name": "Coletado em", "id": "collected_at"},
                    ], data=[], page_size=8,
                    style_table={"overflowX": "auto"},
                    style_cell={"textAlign": "left", "padding": "7px", "fontSize": "0.85rem", "maxWidth": "160px", "overflow": "hidden", "textOverflow": "ellipsis"},
                    style_header={"fontWeight": "bold", "backgroundColor": "#e9f5ee"},
                ),
            ], title="Período e observações detalhadas", item_id="series-details"),
            dbc.AccordionItem([
                html.P("Compare os dois períodos mais recentes do PIB ou da população estimada.", className="section-caption"),
                dbc.Row([
                    dbc.Col(dcc.Dropdown(
                        id="compare-indicator", value="pib", clearable=False,
                        options=[
                            {"label": "PIB municipal (R$ milhões)", "value": "pib"},
                            {"label": "População estimada", "value": "populacao"},
                        ],
                    ), md=3),
                    dbc.Col(dcc.Dropdown(
                        id="compare-municipalities", multi=True, options=[], value=[],
                        placeholder="Selecione municípios para comparar",
                    ), md=9),
                ], className="g-2"),
                dbc.Row([
                    dbc.Col(dcc.RadioItems(
                        id="compare-mode", value="values", inline=True,
                        options=[
                            {"label": "Valores por período", "value": "values"},
                            {"label": "Variação percentual", "value": "change"},
                        ], className="my-3",
                        inputClassName="me-1", labelClassName="me-3",
                    ), md=8),
                    dbc.Col(dbc.Button("Exportar histórico CSV", id="export-comparison", color="success", outline=True, className="w-100"), md=4),
                ], className="g-2 align-items-center"),
                dbc.Row(dbc.Col(dcc.DatePickerRange(
                    id="compare-period", start_date_placeholder_text="Período inicial",
                    end_date_placeholder_text="Período final", display_format="DD/MM/YYYY",
                    minimum_nights=0, clearable=True,
                ), width="auto"), className="mb-2"),
                html.Div(id="comparison-period", className="small text-muted mt-2"),
                dcc.Graph(id="municipal-comparison-chart", responsive=True),
            ], title="Comparar municípios", item_id="municipal-comparison"),
            dbc.AccordionItem([
                html.P("Veja quais municípios têm os maiores ou menores valores.", className="section-caption"),
                dbc.Row([
                    dbc.Col(dcc.Dropdown(
                        id="ranking-indicator", value="pib", clearable=False,
                        options=[
                            {"label": "PIB municipal (R$ milhões)", "value": "pib"},
                            {"label": "População estimada", "value": "populacao"},
                        ],
                    ), md=3),
                    dbc.Col(dcc.Dropdown(
                        id="ranking-period", options=[], value=None, clearable=False,
                        placeholder="Ano de referência",
                    ), md=2),
                    dbc.Col(html.Div([
                        html.Label("Buscar município", htmlFor="ranking-search", className="visually-hidden"),
                        dcc.Input(
                            id="ranking-search", type="search", value="", debounce=True,
                            placeholder="Buscar município", className="form-control",
                        ),
                    ]), md=4),
                    dbc.Col(dcc.RadioItems(
                        id="ranking-direction", value="maiores", inline=True,
                        options=[
                            {"label": "Maiores", "value": "maiores"},
                            {"label": "Menores", "value": "menores"},
                        ], className="my-2",
                        inputClassName="me-1", labelClassName="me-3",
                    ), md=3),
                ], className="g-2 align-items-center mt-3"),
                html.Div(id="ranking-period-label", className="small text-muted mt-3"),
                dcc.Graph(id="municipal-ranking-chart", responsive=True),
            ], title="Ranking municipal", item_id="municipal-ranking"),
            dbc.AccordionItem([
                html.Div([
                    html.Span("Nota sobre os dados", className="disclaimer-label"),
                    html.Span("Séries sintéticas estão identificadas no status de qualidade e não representam valores oficiais."),
                ], className="disclaimer-note"),
                html.P("Consulte a fonte, a frequência e o método de coleta de cada indicador.", className="section-caption"),
                dash_table.DataTable(
                    data=catalog_frame().to_dict("records"),
                    columns=[{"name": x, "id": x} for x in ["Indicador", "Fonte", "Frequência", "Método"]],
                    page_size=10, style_table={"overflowX": "auto"}, style_cell={"textAlign": "left", "padding": "8px"},
                    style_header={"fontWeight": "bold", "backgroundColor": "#e9f5ee"},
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
    Output("series-chart", "figure"), Output("recent-observations", "data"),
    Output("frequency", "children"), Output("source", "children"), Output("method", "children"),
    Output("data-quality", "children"), Output("data-quality", "className"),
    Output("latest-reference", "children"), Output("latest-collection", "children"),
    Output("observation-count", "children"),
    Input("indicator", "value"), Input("municipality", "value"), Input("refresh", "n_clicks"),
    Input("series-period", "start_date"), Input("series-period", "end_date"),
)
def update_dashboard(indicator_id, municipality, _, start_date, end_date):
    indicator = next(i for i in CATALOG if i["id"] == indicator_id)
    data = db.observations(indicator_id, municipality)
    if not data.empty:
        data["reference_date"] = pd.to_datetime(data["reference_date"])
        if start_date:
            data = data[data["reference_date"] >= pd.Timestamp(start_date)]
        if end_date:
            data = data[data["reference_date"] <= pd.Timestamp(end_date)]
    if data.empty:
        fig = px.line(title="Sem dados no período selecionado")
        return fig, [], indicator["frequency"], indicator["source"], indicator["method"], "Sem observações disponíveis.", "quality-note quality-neutral", "-", "-", "0"
    fig = px.line(data, x="reference_date", y="value", markers=True, title=indicator["name"], labels={"value": indicator["unit"], "reference_date": "Referência"})
    fig.update_layout(template="plotly_white", margin=dict(l=20, r=20, t=55, b=20))
    recent = data.tail(8).iloc[::-1].copy()
    recent["reference_date"] = recent["reference_date"].dt.strftime("%d/%m/%Y")
    recent["value"] = recent["value"].map(format_value)
    is_demo = data["source_url"].str.startswith("demo://")
    official_hosts = (
        "https://apisidra.ibge.gov.br/",
        "https://api.bcb.gov.br/",
        "https://apidatalake.tesouro.gov.br/",
    )
    if is_demo.all():
        quality, quality_style = "Dados sintéticos de demonstração; não são valores oficiais.", "quality-warning"
    elif is_demo.any():
        quality, quality_style = "Série mista: contém dados sintéticos e coletados; use com cautela.", "quality-warning"
    elif data["source_url"].map(lambda url: url.startswith(official_hosts)).all():
        quality, quality_style = "Fonte oficial reconhecida; consulte os períodos de referência abaixo.", "quality-success"
    else:
        quality, quality_style = "Fonte registrada; validação oficial pendente.", "quality-neutral"
    latest = data.iloc[-1]
    latest_collection = pd.to_datetime(data["collected_at"], errors="coerce").max()
    collection_label = latest_collection.strftime("%d/%m/%Y %H:%M") if pd.notna(latest_collection) else "-"
    return (
        fig, recent[["reference_date", "value", "source_url", "collected_at"]].to_dict("records"),
        indicator["frequency"], indicator["source"], indicator["method"], quality, f"quality-note {quality_style}",
        pd.to_datetime(latest["reference_date"]).strftime("%d/%m/%Y"), collection_label, str(len(data)),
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
    Input("municipality", "value"), Input("refresh", "n_clicks"),
)
def update_summary(municipality, _):
    summary_ids = ("pib", "populacao", "desemprego", "renda")
    values = []
    for indicator_id in summary_ids:
        observations = db.observations(indicator_id, municipality)
        if observations.empty:
            values.extend(("-", "Sem período disponível", "Variação indisponível", sparkline_figure(observations)))
            continue

        latest = observations.iloc[-1]
        indicator = next(item for item in CATALOG if item["id"] == indicator_id)
        reference = format_reference(latest["reference_date"], indicator["frequency"])
        if str(latest["source_url"]).startswith("demo://"):
            reference += " - demonstração"
        if len(observations) > 1 and float(observations.iloc[-2]["value"]) != 0:
            change = (float(latest["value"]) / float(observations.iloc[-2]["value"]) - 1) * 100
            change_label = f"{change:+.1f}".replace(".", ",") + "% vs. período anterior"
        else:
            change_label = "Sem período anterior para comparar"
        values.extend((
            format_value(float(latest["value"])), f"Referência: {reference}",
            change_label, sparkline_figure(observations),
        ))
    return values


@app.callback(
    Output("compare-municipalities", "options"), Output("compare-municipalities", "value"),
    Input("compare-indicator", "value"), State("compare-municipalities", "value"),
)
def update_municipality_options(indicator_id, selected_municipalities):
    data = db.municipal_observations(indicator_id)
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


@app.callback(
    Output("municipal-comparison-chart", "figure"), Output("comparison-period", "children"),
    Input("compare-indicator", "value"), Input("compare-municipalities", "value"),
    Input("refresh", "n_clicks"), Input("compare-mode", "value"),
    Input("compare-period", "start_date"), Input("compare-period", "end_date"),
)
def update_municipal_comparison(indicator_id, selected_municipalities, _, compare_mode, start_date, end_date):
    data = db.municipal_observations(indicator_id)
    if not selected_municipalities or data.empty:
        return px.bar(title="Selecione municípios com dados disponíveis"), ""

    data = data[data["municipality"].isin(selected_municipalities)]
    if start_date:
        data = data[data["reference_date"] >= start_date]
    if end_date:
        data = data[data["reference_date"] <= end_date]
    if data.empty:
        return px.bar(title="Sem dados no período selecionado"), ""
    periods = sorted(data["reference_date"].unique())[-2:]
    if len(periods) < 2:
        return px.bar(title="São necessários dois períodos para comparar"), ""
    data = data[data["reference_date"].isin(periods)].copy()
    indicator = next(item for item in CATALOG if item["id"] == indicator_id)
    period_labels = [period[:4] for period in periods]
    if compare_mode == "change":
        values = data.pivot(index="municipality", columns="reference_date", values="value")
        values = values.dropna(subset=periods)
        if values.empty:
            return px.bar(title="Não há dois períodos completos para os municípios selecionados"), ""
        change = ((values[periods[-1]] / values[periods[-2]]) - 1) * 100
        comparison = change.rename("change").reset_index()
        comparison["municipality"] = comparison["municipality"].str.removesuffix(" - MA")
        comparison = comparison.sort_values("change")
        fig = px.bar(
            comparison, x="change", y="municipality", orientation="h", text="change",
            title=f"Variação de {indicator['name']}", labels={"change": "%", "municipality": "Município"},
        )
        fig.update_traces(texttemplate="%{x:+.1f}%", textposition="outside", cliponaxis=False)
        description = f"Variação percentual entre {period_labels[-2]} e {period_labels[-1]}. Fonte: IBGE/SIDRA."
    else:
        data["period"] = data["reference_date"].str[:4]
        data["municipality"] = data["municipality"].str.removesuffix(" - MA")
        fig = px.bar(
            data, x="value", y="municipality", color="period", barmode="group",
            orientation="h", text="value", hover_data={"reference_date": True, "value": ":,.2f"},
            title=indicator["name"], labels={"value": indicator["unit"], "municipality": "Município", "period": "Ano"},
        )
        fig.update_traces(texttemplate="%{x:,.0f}", textposition="outside", cliponaxis=False)
        description = f"Valores de {period_labels[-2]} e {period_labels[-1]}. Fonte: IBGE/SIDRA."
    fig.update_layout(template="plotly_white", margin=dict(l=20, r=45, t=55, b=20), yaxis_title=None)
    return fig, description


@app.callback(
    Output("ranking-period", "options"), Output("ranking-period", "value"),
    Input("ranking-indicator", "value"), State("ranking-period", "value"),
)
def update_ranking_period_options(indicator_id, selected_period):
    data = db.municipal_observations(indicator_id)
    periods = sorted(data["reference_date"].dropna().unique())
    options = [{"label": period[:4], "value": period} for period in periods]
    if not periods:
        return options, None
    period = selected_period if selected_period in periods else periods[-1]
    return options, period


@app.callback(
    Output("municipal-ranking-chart", "figure"), Output("ranking-period-label", "children"),
    Input("ranking-indicator", "value"), Input("ranking-period", "value"),
    Input("ranking-search", "value"), Input("ranking-direction", "value"),
    Input("refresh", "n_clicks"),
)
def update_municipal_ranking(indicator_id, reference_period, municipality_search, direction, _):
    data = db.municipal_observations(indicator_id)
    indicator = next(item for item in CATALOG if item["id"] == indicator_id)
    if not reference_period or data.empty:
        return px.bar(title="Sem dados municipais disponíveis para este indicador"), "Sem período de referência disponível."

    data = data[data["reference_date"] == reference_period].copy()
    search = (municipality_search or "").strip()
    if search:
        data = data[data["municipality"].str.contains(search, case=False, regex=False, na=False)]
    if data.empty:
        fig = px.bar(title="Nenhum município encontrado para os filtros selecionados")
        return fig, f"Referência: {reference_period[:4]} | Nenhum município corresponde à busca."

    data["municipality"] = data["municipality"].str.removesuffix(" - MA")
    data = data.sort_values(
        ["value", "municipality"],
        ascending=[direction == "menores", True],
    ).head(10)
    title = "10 menores valores" if direction == "menores" else "10 maiores valores"
    fig = px.bar(
        data, x="value", y="municipality", orientation="h", text="value",
        title=f"{title} de {indicator['name']} - {reference_period[:4]}",
        labels={"value": indicator["unit"], "municipality": "Município"},
        hover_data={"value": ":,.2f"},
    )
    fig.update_traces(texttemplate="%{x:,.2f}", textposition="outside", cliponaxis=False)
    fig.update_layout(
        template="plotly_white", margin=dict(l=20, r=65, t=55, b=20),
        yaxis={"categoryorder": "array", "categoryarray": data["municipality"].tolist()[::-1]},
    )
    shown = len(data)
    match_text = f" | Busca: {search}" if search else ""
    status = f"Referência: {reference_period[:4]} | Exibindo {shown} município(s) no recorte{match_text}."
    return fig, status


@app.callback(
    Output("download-series", "data"), Input("export-series", "n_clicks"),
    State("indicator", "value"), State("municipality", "value"),
    State("series-period", "start_date"), State("series-period", "end_date"), prevent_initial_call=True,
)
def export_series(_, indicator_id, municipality, start_date, end_date):
    data = db.observations(indicator_id, municipality).copy()
    if start_date:
        data = data[data["reference_date"] >= start_date]
    if end_date:
        data = data[data["reference_date"] <= end_date]
    indicator = next(item for item in CATALOG if item["id"] == indicator_id)
    data.insert(0, "indicator", indicator["name"])
    data.insert(1, "unit", indicator["unit"])
    data.insert(2, "geography", municipality)
    return dcc.send_data_frame(
        data.to_csv, f"serie_{indicator_id}.csv", index=False, sep=";", decimal=",", encoding="utf-8-sig",
    )


@app.callback(
    Output("download-comparison", "data"), Input("export-comparison", "n_clicks"),
    State("compare-indicator", "value"), State("compare-municipalities", "value"),
    State("compare-period", "start_date"), State("compare-period", "end_date"), prevent_initial_call=True,
)
def export_comparison(_, indicator_id, selected_municipalities, start_date, end_date):
    data = db.municipal_observations(indicator_id)
    if selected_municipalities:
        data = data[data["municipality"].isin(selected_municipalities)].copy()
    else:
        data = data.iloc[0:0].copy()
    if start_date:
        data = data[data["reference_date"] >= start_date]
    if end_date:
        data = data[data["reference_date"] <= end_date]
    indicator = next(item for item in CATALOG if item["id"] == indicator_id)
    data.insert(0, "indicator", indicator["name"])
    data.insert(1, "unit", indicator["unit"])
    data["municipality"] = data["municipality"].str.removesuffix(" - MA")
    return dcc.send_data_frame(
        data.to_csv, f"municipios_{indicator_id}.csv", index=False, sep=";", decimal=",", encoding="utf-8-sig",
    )


if __name__ == "__main__":
    app.run(debug=True)
