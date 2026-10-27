"""Port fiel do Painel Econômico do Maranhão: React/Express -> Python/Dash."""
from __future__ import annotations

import io, math, os, sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import requests
from dash import Dash, Input, Output, State, callback, dash_table, dcc, html, no_update
from flask import jsonify, request

ROOT = Path(__file__).parent
DB_FILE = ROOT / "data" / "painel.db"
COLORS = ["#146b61", "#ee744e", "#d6a928", "#357d9c", "#8b567f"]
SOURCES = [
    ("ibge-sidra", "IBGE / SIDRA", "Instituto Brasileiro de Geografia e Estatística", "PIB, população, inflação e mercado de trabalho.", "simulated", "https://sidra.ibge.gov.br/"),
    ("bcb-sgs", "Banco Central / SGS", "Banco Central do Brasil", "Selic, câmbio e operações de crédito.", "simulated", "https://www.bcb.gov.br/estabilidadefinanceira/sgs"),
    ("transparencia", "Portal da Transparência", "Controladoria-Geral da União", "Transferências e convênios federais para o Maranhão.", "pending", "https://portaldatransparencia.gov.br/"),
    ("sefaz-ma", "SEFAZ-MA / IMESC", "Governo do Maranhão", "Arrecadação, atividade econômica e indicadores estaduais.", "simulated", "https://www.sefaz.ma.gov.br/"),
]
INDICATORS = [
    ("pib", "PIB estadual", "Macroeconômico", "R$ bilhões", 108, 2.1, "IBGE / SIDRA", "https://sidra.ibge.gov.br/"),
    ("population", "População estimada", "Social", "milhões de habitantes", 7.1, .035, "IBGE / SIDRA", "https://sidra.ibge.gov.br/"),
    ("unemployment", "Taxa de desocupação", "Social", "%", 9.8, -.08, "IBGE / SIDRA", "https://sidra.ibge.gov.br/"),
    ("selic", "Taxa Selic", "Macroeconômico", "% a.a.", 10.9, .04, "Banco Central / SGS", "https://www.bcb.gov.br/estabilidadefinanceira/sgs"),
    ("exchange", "Câmbio comercial", "Macroeconômico", "R$ / US$", 4.92, .018, "Banco Central / SGS", "https://www.bcb.gov.br/estabilidadefinanceira/sgs"),
    ("transfers", "Transferências federais", "Fiscal", "R$ milhões", 820, 7.5, "Portal da Transparência", "https://portaldatransparencia.gov.br/"),
    ("icms", "Arrecadação de ICMS", "Fiscal", "R$ milhões", 485, 5.4, "SEFAZ-MA / IMESC", "https://www.sefaz.ma.gov.br/"),
    ("roads", "Malha rodoviária pavimentada", "Infraestrutura", "km", 6240, 22, "SEFAZ-MA / IMESC", "https://www.sefaz.ma.gov.br/"),
]

def db():
    DB_FILE.parent.mkdir(exist_ok=True); con=sqlite3.connect(DB_FILE); con.row_factory=sqlite3.Row; return con

def month_ago(number):
    year, month = date.today().year, date.today().month-number
    while month <= 0: year, month = year-1, month+12
    return f"{year:04d}-{month:02d}-01"

def initialize():
    with db() as con:
        con.executescript("""CREATE TABLE IF NOT EXISTS observations(id INTEGER PRIMARY KEY,slug TEXT,name TEXT,category TEXT,date TEXT,value REAL,unit TEXT,source TEXT,source_url TEXT,UNIQUE(slug,date)); CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,name TEXT,organization TEXT,description TEXT,status TEXT,last_collected_at TEXT,observation_count INTEGER,url TEXT); CREATE TABLE IF NOT EXISTS collection_runs(id INTEGER PRIMARY KEY,source TEXT,started_at TEXT,ended_at TEXT,status TEXT,detail TEXT);""")
        if not con.execute("SELECT 1 FROM observations LIMIT 1").fetchone():
            for slug,name,category,unit,base,drift,source,url in INDICATORS:
                for index in range(60):
                    value=round(base+drift*index/12+math.sin(index/3.7)*base*.018,2)
                    con.execute("INSERT INTO observations(slug,name,category,date,value,unit,source,source_url) VALUES(?,?,?,?,?,?,?,?)",(slug,name,category,month_ago(59-index),value,unit,source,url))
        for entry in SOURCES:
            con.execute("INSERT OR IGNORE INTO sources(id,name,organization,description,status,last_collected_at,observation_count,url) VALUES(?,?,?,?,?,?,0,?)",(*entry[:5],date.today().isoformat(),entry[5]))
        for source_id,name,*_ in SOURCES:
            con.execute("UPDATE sources SET observation_count=(SELECT COUNT(*) FROM observations WHERE source=?) WHERE id=?",(name,source_id))

def query_observations(category=None, source=None, start=None, end=None, search=None):
    parts, args=[],[]
    for value,column in [(category,"category"),(source,"source")]:
        if value: parts.append(f"{column}=?"); args.append(value)
    if start: parts.append("date>=?"); args.append(start)
    if end: parts.append("date<=?"); args.append(end)
    if search: parts.append("LOWER(name) LIKE ?");args.append(f"%{search.lower()}%")
    sql="SELECT * FROM observations"+(" WHERE "+" AND ".join(parts) if parts else "")+" ORDER BY date,slug"
    with db() as con: return pd.read_sql_query(sql,con,params=args)

def source_rows():
    with db() as con:return [dict(x) for x in con.execute("SELECT * FROM sources ORDER BY name").fetchall()]

def summary():
    frame=query_observations()
    metrics=[]
    for slug,label in [("pib","PIB estadual"),("population","População estimada"),("unemployment","Taxa de desocupação"),("transfers","Transferências federais")]:
        data=frame[frame.slug==slug].sort_values("date",ascending=False)
        if not data.empty:
            current=data.iloc[0]; prior=data.iloc[1] if len(data)>1 else current; var=0 if prior.value==0 else round((current.value-prior.value)/prior.value*100,1)
            metrics.append(dict(slug=slug,label=label,value=current.value,unit=current.unit,variation=var,trend="up" if var>.05 else "down" if var<-.05 else "stable",date=current.date))
    categories=(frame.groupby("category").agg(indicatorCount=("slug","nunique"),latestDate=("date","max")).reset_index().sort_values("category").to_dict("records"))
    return dict(metrics=metrics,categories=categories,totalObservations=len(frame),lastUpdated=frame.date.max())

initialize()
app=Dash(__name__,title="Painel Econômico do Maranhão",suppress_callback_exceptions=True)
server=app.server

@server.get("/api/healthz")
def api_health(): return jsonify(status="ok")
@server.get("/api/indicators")
def api_indicators(): return jsonify(query_observations(request.args.get("category"),request.args.get("source"),request.args.get("startDate"),request.args.get("endDate"),request.args.get("search")).to_dict("records"))
@server.get("/api/dashboard/summary")
def api_summary(): return jsonify(summary())
@server.get("/api/sources")
def api_sources(): return jsonify(source_rows())

def css_box(children, **style): return html.Div(children, style={"background":"white","border":"1px solid #d9e6df","borderRadius":"12px","padding":"18px",**style})
def nav(): return html.A("M  Painel Econômico",href="/",style={"color":"white","fontWeight":"700","fontSize":"20px","textDecoration":"none"})
def shell(content):
    return html.Div([html.Div([nav(),html.Span("Dados públicos do Maranhão",style={"marginLeft":"30px","opacity":".8"}),html.A("Fontes e transparência",href="/sources",style={"color":"white","marginLeft":"30px"})],style={"background":"#123c31","padding":"18px max(5vw,24px)"}),html.Main(content,style={"maxWidth":"1400px","margin":"auto","padding":"34px 28px"})],style={"fontFamily":"Arial,sans-serif","background":"#f7faf8","minHeight":"100vh","color":"#18352c"})
def metric_card(item):
    arrow="▲" if item["variation"]>0 else "▼" if item["variation"]<0 else "•"
    return css_box([html.Div(item["label"],style={"color":"#5d746a","fontSize":"13px"}),html.Div(f"{item['value']:,.2f} {item['unit']}",style={"color":"#146b61","fontSize":"25px","fontWeight":"700","margin":"10px 0"}),html.Small(f"{arrow} {item['variation']:+.1f}% vs. período anterior")])
def dashboard_page():
    data=summary(); cats=[{"label":"Todas as categorias","value":""}]+[{"label":x["category"],"value":x["category"]} for x in data["categories"]]
    sources=[{"label":"Todas as fontes","value":""}]+[{"label":x["name"],"value":x["name"]} for x in source_rows()]
    return shell([dcc.Interval(id="timer",interval=300000,n_intervals=0,disabled=True),dcc.Download(id="download"),html.Div([html.Div([html.Div("MARANHÃO EM NÚMEROS",style={"color":"#146b61","fontWeight":"700","fontSize":"12px"}),html.H1("O pulso econômico do estado.",style={"fontSize":"48px","margin":"8px 0"}),html.P("Uma leitura pública e contextualizada dos indicadores que ajudam a entender o Maranhão.",style={"color":"#61756b"})]),html.Div([html.Button("Atualizar",id="refresh",n_clicks=0),html.Button("Exportar CSV",id="export",n_clicks=0,style={"marginLeft":"8px"}),dcc.Checklist(id="auto-refresh",options=[{"label":" Atualizar automaticamente (5 min)","value":"on"}],style={"marginTop":"12px"})])],style={"display":"flex","justifyContent":"space-between","gap":"20px","flexWrap":"wrap"}),html.Div([metric_card(x) for x in data["metrics"]],id="metric-cards",style={"display":"grid","gridTemplateColumns":"repeat(auto-fit,minmax(210px,1fr))","gap":"14px","margin":"25px 0"}),css_box([html.H3("Refine a leitura",style={"marginTop":0}),html.Div([dcc.Dropdown(cats,"",id="category",clearable=False,style={"minWidth":"210px"}),dcc.Dropdown(sources,"",id="source",clearable=False,style={"minWidth":"220px"}),dcc.Dropdown([{"label":"Todo o histórico","value":"all"},{"label":"Últimos 3 meses","value":"3"},{"label":"Últimos 12 meses","value":"12"},{"label":"Últimos 24 meses","value":"24"}],"all",id="period",clearable=False,style={"minWidth":"185px"}),dcc.Input(id="search",placeholder="Ex.: emprego, renda...",debounce=True,style={"padding":"10px","minWidth":"200px"})],style={"display":"flex","gap":"10px","flexWrap":"wrap"})]),html.Div([css_box([html.H3("Trajetória dos indicadores"),dcc.Graph(id="series",config={"displaylogo":False})]),css_box([html.H3("Indicadores por categoria"),dcc.Graph(id="category-chart",config={"displaylogo":False})])],style={"display":"grid","gridTemplateColumns":"minmax(0,1.5fr) minmax(320px,1fr)","gap":"18px","marginTop":"20px"}),css_box([html.H3("Últimas observações"),html.Div(id="result-count",style={"color":"#61756b","marginBottom":"8px"}),dash_table.DataTable(id="table",page_size=12,style_table={"overflowX":"auto"},style_header={"fontWeight":"bold","backgroundColor":"#eaf4ee"},style_cell={"textAlign":"left","padding":"10px","fontFamily":"Arial"})],style={"marginTop":"20px"})])
def source_card(item):
    status={"online":"Online","simulated":"Simulada","pending":"Pendente"}[item["status"]]
    color={"online":"#147a48","simulated":"#a66b00","pending":"#65736e"}[item["status"]]
    return css_box([html.Div(status,style={"color":color,"fontWeight":"bold","fontSize":"12px"}),html.H2(item["name"],style={"marginBottom":"5px"}),html.Div(item["organization"],style={"color":"#146b61","fontSize":"12px","fontWeight":"bold"}),html.P(item["description"],style={"color":"#61756b","minHeight":"45px"}),html.Hr(),html.Div(f"Observações: {item['observation_count']:,}"),html.Div(f"Última coleta: {item['last_collected_at']}",style={"fontSize":"12px","margin":"8px 0"}),html.A("Visitar fonte oficial ↗",href=item["url"],target="_blank",style={"color":"#146b61","fontWeight":"bold"})])
def sources_page():
    return shell([html.Div([html.Div("TRANSPARÊNCIA",style={"color":"#146b61","fontWeight":"700","fontSize":"12px"}),html.H1("De onde vêm os dados.",style={"fontSize":"48px","margin":"8px 0"}),html.P("Catálogo das organizações e bases que sustentam o Painel Econômico do Maranhão.",style={"color":"#61756b"})]),html.Div([dcc.Input(id="source-search",placeholder="Buscar fonte, organização...",debounce=True,style={"padding":"10px","minWidth":"280px"}),dcc.Dropdown(id="status-filter",options=[{"label":"Todos os status","value":""},{"label":"Online","value":"online"},{"label":"Simulada","value":"simulated"},{"label":"Pendente","value":"pending"}],value="",clearable=False,style={"width":"200px","display":"inline-block","marginLeft":"10px"})],style={"margin":"24px 0"}),html.Div(id="source-cards",style={"display":"grid","gridTemplateColumns":"repeat(auto-fit,minmax(280px,1fr))","gap":"18px"}),html.P("O painel identifica fontes simuladas ou pendentes. Valide sempre na organização responsável.",style={"color":"#61756b","marginTop":"24px"})])
app.layout=html.Div([dcc.Location(id="url"),html.Div(id="page")])
@callback(Output("page","children"),Input("url","pathname"))
def route(path): return sources_page() if path=="/sources" else dashboard_page()
@callback(Output("timer","disabled"),Input("auto-refresh","value"))
def auto(values): return "on" not in (values or [])
@callback(Output("metric-cards","children"),Output("series","figure"),Output("category-chart","figure"),Output("table","data"),Output("table","columns"),Output("result-count","children"),Input("category","value"),Input("source","value"),Input("period","value"),Input("search","value"),Input("refresh","n_clicks"),Input("timer","n_intervals"))
def update(category,source,period,search,_,__):
    start=None
    if period and period!="all": start=month_ago(int(period))
    frame=query_observations(category,source,start,None,search)
    total=summary(); cards=[metric_card(x) for x in total["metrics"]]
    grouped=frame.groupby("date",as_index=False).value.sum() if not frame.empty else pd.DataFrame({"date":[],"value":[]})
    line=px.line(grouped,x="date",y="value",markers=True,color_discrete_sequence=[COLORS[0]],template="plotly_white")
    cat=(frame.groupby("category").slug.nunique().reset_index(name="Indicadores") if not frame.empty else pd.DataFrame({"category":[],"Indicadores":[]}))
    bar=px.bar(cat,x="Indicadores",y="category",orientation="h",color_discrete_sequence=[COLORS[1]],template="plotly_white")
    cols=[{"name":x,"id":x} for x in ["name","category","date","value","unit","source"]]
    return cards,line,bar,frame.tail(12).iloc[::-1].to_dict("records"),cols,f"{len(frame)} resultados neste recorte"
@callback(Output("download","data"),Input("export","n_clicks"),State("category","value"),State("source","value"),State("period","value"),State("search","value"),prevent_initial_call=True)
def export(_,category,source,period,search):
    return dcc.send_data_frame(query_observations(category,source,month_ago(int(period)) if period!="all" else None,None,search).to_csv,"indicadores-maranhao.csv",index=False,sep=";",encoding="utf-8-sig")
@callback(Output("source-cards","children"),Input("source-search","value"),Input("status-filter","value"))
def filter_sources(search,status):
    items=[]
    for item in source_rows():
        content=" ".join(str(item[x]) for x in ["name","organization","description"]).lower()
        if (not status or item["status"]==status) and (not search or search.lower() in content):items.append(source_card(item))
    return items or [css_box([html.H2("Nenhuma fonte encontrada"),html.P("Tente remover o filtro ou buscar outro termo.")])]

def collect_bcb():
    """Port do collector bcb.ts: atualiza Selic e câmbio pela API SGS."""
    for slug,code in {"selic":432,"exchange":1}.items():
        try:
            url=f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados/ultimos/60?formato=json"; response=requests.get(url,timeout=30);response.raise_for_status(); item=next(x for x in INDICATORS if x[0]==slug)
            with db() as con:
                for row in response.json():
                    day,month,year=row["data"].split("/");con.execute("INSERT INTO observations(slug,name,category,date,value,unit,source,source_url) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(slug,date) DO UPDATE SET value=excluded.value,source_url=excluded.source_url",(slug,item[1],item[2],f"{year}-{month}-{day}",float(row["valor"].replace(",",".")),item[3],item[6],url))
                con.execute("INSERT INTO collection_runs(source,started_at,ended_at,status,detail) VALUES(?,?,?,?,?)",("Banco Central / SGS",datetime.now().isoformat(),datetime.now().isoformat(),"success",""))
        except Exception as error:
            with db() as con:con.execute("INSERT INTO collection_runs(source,started_at,ended_at,status,detail) VALUES(?,?,?,?,?)",("Banco Central / SGS",datetime.now().isoformat(),datetime.now().isoformat(),"failed",str(error)))

if __name__=="__main__": app.run(host="127.0.0.1",port=int(os.getenv("PORT","8051")),debug=True)
