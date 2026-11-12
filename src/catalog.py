"""Catálogo público de indicadores e seus contratos de atualização."""
import pandas as pd

ACTIVE_INDICATORS = {
    "selic", "cambio_usd", "credito_pf", "pib", "ipca", "desemprego", "populacao",
    "arrecadacao", "icms", "renda", "pobreza", "escolaridade",
    "exportacoes", "importacoes", "saldo_comercial",
}
NATIONAL_INDICATORS = {"selic", "cambio_usd", "credito_pf", "ipca"}
MUNICIPAL_INDICATORS = {"pib", "populacao", "desemprego", "renda"}
STATE_ONLY_INDICATORS = {
    "pobreza", "escolaridade", "arrecadacao", "icms",
    "exportacoes", "importacoes", "saldo_comercial",
}
SERIES_REFERENCES = {
    "selic": "BCB SGS série 432",
    "cambio_usd": "BCB SGS série 1",
    "credito_pf": "BCB SGS série 20542",
    "pib": "SIDRA tabela 5938, variável 37",
    "ipca": "BCB SGS série 433",
    "desemprego": "SIDRA tabela 4099, variável 4099",
    "populacao": "SIDRA tabela 6579, variável 9324",
    "arrecadacao": "SICONFI/RREO, Anexo 01",
    "icms": "SICONFI/RREO, Anexo 03",
    "renda": "SIDRA tabela 5436, variável 5932",
    "pobreza": "SIDRA tabela 5877, variável 9948",
    "escolaridade": "SIDRA tabela 7113, variável 10267",
    "exportacoes": "Comex Stat API, fluxo de exportação, métrica FOB",
    "importacoes": "Comex Stat API, fluxo de importação, métrica FOB",
    "saldo_comercial": "Comex Stat API, exportações FOB menos importações FOB",
}

SOURCE_URLS = {
    "Banco Central do Brasil": "https://www.bcb.gov.br/estabilidadefinanceira/seriestemporais",
    "IBGE/SIDRA": "https://sidra.ibge.gov.br/",
    "IBGE/PNAD": "https://sidra.ibge.gov.br/",
    "Tesouro Nacional/SICONFI": "https://siconfi.tesouro.gov.br/",
    "SEFAZ-MA": "https://www.sefaz.ma.gov.br/",
    "SEPLAN-MA/IMESC": "https://imesc.ma.gov.br/",
    "Portal da Transparência": "https://portaldatransparencia.gov.br/",
    "FAPEMA/CNPq": "https://www.fapema.br/",
    "DETRAN-MA": "https://www.detran.ma.gov.br/",
    "SETUR-MA": "https://www.turismo.ma.gov.br/",
    "Comex Stat": "https://comexstat.mdic.gov.br/",
    "Novo Caged": "https://www.gov.br/trabalho-e-emprego/pt-br/assuntos/estatisticas-trabalho",
    "DATASUS": "https://datasus.saude.gov.br/",
    "CNES": "https://cnes.datasus.gov.br/",
    "SNIS": "https://www.gov.br/cidades/pt-br/acesso-a-informacao/acoes-e-programas/saneamento/snis",
    "ANEEL/EPE": "https://www.gov.br/aneel/pt-br",
}


def item(id, name, source, frequency, method, unit="", context=""):
    if id in NATIONAL_INDICATORS:
        coverage = "Brasil (série nacional; não representa exclusivamente o Maranhão)"
    elif id in MUNICIPAL_INDICATORS:
        coverage = "Maranhão; municípios conforme disponibilidade da fonte"
    elif id in STATE_ONLY_INDICATORS or id in {"arrecadacao", "icms"}:
        coverage = "Maranhão (estadual)"
    else:
        coverage = "A validar antes da coleta"

    return {
        "id": id,
        "name": name,
        "source": source,
        "source_url": SOURCE_URLS.get(source, ""),
        "frequency": frequency,
        "method": method,
        "series_reference": SERIES_REFERENCES.get(id, "Identificador da série a validar"),
        "unit": unit,
        "context": context or f"Unidade de medida: {(unit or 'a validar').rstrip('.')}.",
        "coverage": coverage,
        "collection_status": "Coleta automática ativa" if id in ACTIVE_INDICATORS else "Sem coleta automática validada",
    }

CATALOG = [
    item("selic", "Taxa Selic", "Banco Central do Brasil", "Diária", "API BCB", "% a.a."),
    item("cambio_usd", "Câmbio - dólar", "Banco Central do Brasil", "Diária", "API BCB", "R$"),
    item(
        "credito_pf", "Crédito para pessoas físicas", "Banco Central do Brasil",
        "Mensal", "API BCB", "R$ mi",
        "Saldo nacional da carteira de crédito para pessoas físicas, em valores nominais.",
    ),
    item("pib", "PIB", "IBGE/SIDRA", "Anual", "API SIDRA", "R$ mi", "Valores a preços correntes; período de referência anual."),
    item("ipca", "IPCA", "Banco Central do Brasil", "Mensal", "API BCB/Séries SGS", "%", "Índice nacional de preços; não é uma taxa específica do Maranhão."),
    item("desemprego", "Taxa de desocupação", "IBGE/SIDRA", "Trimestral", "API SIDRA", "%", "Taxa percentual; diferenças entre períodos devem ser expressas em pontos percentuais."),
    item("populacao", "População estimada", "IBGE/SIDRA", "Anual", "API SIDRA", "pessoas"),
    item("arrecadacao", "Receita estadual realizada acumulada", "Tesouro Nacional/SICONFI", "Bimestral", "API SICONFI/RREO", "R$ mi"),
    item("icms", "ICMS estadual realizado", "Tesouro Nacional/SICONFI", "Mensal", "API SICONFI/RREO", "R$ mi"),
    item("fpm", "FPM", "SEFAZ-MA", "Mensal", "Portal/API a validar", "R$ mi"),
    item("idh", "Índice de Desenvolvimento Humano", "SEPLAN-MA/IMESC", "Anual", "Coleta direta", "índice"),
    item("desenvolvimento", "Índice de desenvolvimento", "SEPLAN-MA/IMESC", "Anual", "Coleta direta", "índice"),
    item("transferencias", "Transferências federais", "Portal da Transparência", "Diária", "API REST", "R$ mi"),
    item("convenios", "Convênios federais", "Portal da Transparência", "Diária", "API REST", "R$ mi"),
    item("pd_projetos", "Projetos de P&D", "FAPEMA/CNPq", "Mensal", "Portal/API a validar", "projetos"),
    item("bolsas", "Bolsas de pesquisa", "FAPEMA/CNPq", "Mensal", "Portal/API a validar", "bolsas"),
    item("frota", "Frota de veículos", "DETRAN-MA", "Mensal", "Portal/API a validar", "veículos"),
    item("infracoes", "Infrações de trânsito", "DETRAN-MA", "Mensal", "Portal/API a validar", "infrações"),
    item("turistas", "Visitantes turísticos", "SETUR-MA", "Mensal", "Portal público a validar", "visitantes"),
    item("receita_turismo", "Receita do turismo", "SETUR-MA", "Mensal", "Portal público a validar", "R$ mi"),
    item("exportacoes", "Exportações", "Comex Stat", "Mensal", "API pública Comex Stat", "US$ mi", "Valor FOB em milhões de dólares; comércio atribuído ao Maranhão pela UF informada à fonte."),
    item("importacoes", "Importações", "Comex Stat", "Mensal", "API pública Comex Stat", "US$ mi", "Valor FOB em milhões de dólares; comércio atribuído ao Maranhão pela UF informada à fonte."),
    item("saldo_comercial", "Saldo da balança comercial", "Comex Stat", "Mensal", "Derivado da API Comex Stat", "US$ mi", "Exportações FOB menos importações FOB; calculado apenas nos meses retornados para ambos os fluxos."),
    item("empregos_formais", "Saldo de empregos formais", "Novo Caged", "Mensal", "Download/API", "vagas"),
    item("renda", "Rendimento médio", "IBGE/PNAD", "Trimestral", "API SIDRA", "R$", "Valor nominal; consulte a tabela de origem para definição e período de referência."),
    item("pobreza", "População abaixo da linha de pobreza nacional", "IBGE/SIDRA", "Anual", "API SIDRA", "%"),
    item("escolaridade", "Taxa de analfabetismo (15 anos ou mais)", "IBGE/SIDRA", "Anual", "API SIDRA", "%"),
    item("mortalidade_infantil", "Mortalidade infantil", "DATASUS", "Anual", "API/Download", "por mil"),
    item("leitos", "Leitos hospitalares", "CNES", "Mensal", "API/Download", "leitos"),
    item("saneamento", "Cobertura de saneamento", "SNIS", "Anual", "Download/API", "%"),
    item("energia", "Consumo de energia", "ANEEL/EPE", "Mensal", "API/Download", "MWh"),
]

def catalog_frame():
    return pd.DataFrame([{
        "Indicador": x["name"],
        "Fonte": x["source"],
        "Abrir fonte": f"[Acessar]({x['source_url']})" if x["source_url"] else "A validar",
        "Cobertura geográfica": x["coverage"],
        "Situação da coleta": x["collection_status"],
        "Unidade e contexto": x["context"],
        "Frequência": x["frequency"],
        "Método": x["method"],
        "Identificação da série": x["series_reference"],
    } for x in CATALOG])
