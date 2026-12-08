"""Catálogo público de indicadores e seus contratos de atualização."""
import pandas as pd

ACTIVE_INDICATORS = {
    "selic", "cambio_usd", "credito_pf", "pib", "ipca", "desemprego", "populacao",
    "arrecadacao", "icms", "renda", "pobreza", "escolaridade",
    "exportacoes", "importacoes", "saldo_comercial", "frota", "energia", "fpm", "idh",
    "transferencias", "convenios", "infracoes", "mortalidade_infantil", "saneamento",
}
NATIONAL_INDICATORS = {"selic", "cambio_usd", "credito_pf", "ipca"}
MUNICIPAL_INDICATORS = {"pib", "populacao", "desemprego", "renda", "frota", "idh"}
STATE_AND_MUNICIPAL_INDICATORS = {"saneamento"}
STATE_ONLY_INDICATORS = {
    "pobreza", "escolaridade", "arrecadacao", "icms",
    "exportacoes", "importacoes", "saldo_comercial", "energia", "fpm",
    "transferencias", "convenios",
    "infracoes",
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
    "energia": "EPE, arquivo Dados do Consumo Mensal de Energia Elétrica, tabela CONSUMO E NUMCONS SAM UF; campos Data, UF=MA e Consumo",
    "fpm": "Tesouro Transparente, recurso FPM por município; UF=MA, soma dos valores mensais distribuídos",
    "idh": "Data IMESC, indicador 875 (IDHM); valores estaduais e municipais",
    "transferencias": "Portal da Transparência, endpoint despesas/recursos-recebidos; UF=MA; janela de 24 meses; soma mensal em R$",
    "convenios": "Portal da Transparência, endpoint convênios; UF=MA; janela de 24 meses; soma mensal do campo valor pela data de referência",
    "infracoes": "SENATRAN/RENAINF, quantidade mensal de infrações com NP por UF",
    "turistas": "Pesquisa de Demanda Turística do Obstur-MA a validar; desembarques aeroportuários da ANAC são um fluxo relacionado, não uma contagem de turistas",
    "receita_turismo": "Definição de receita a validar; não há uma série agregada oficial mensal no catálogo público da SETUR-MA",
    "mortalidade_infantil": "SIDRA tabela 3834, variável 1940",
    "leitos": "Indicador mensal ou estoque CNES a definir",
    "saneamento": "SIDRA tabela 6835, variável 10107",
}

SOURCE_URLS = {
    "Banco Central do Brasil": "https://www.bcb.gov.br/estabilidadefinanceira/seriestemporais",
    "IBGE/SIDRA": "https://sidra.ibge.gov.br/",
    "IBGE/PNAD": "https://sidra.ibge.gov.br/",
    "Tesouro Nacional/SICONFI": "https://siconfi.tesouro.gov.br/",
    "SEFAZ-MA": "https://www.sefaz.ma.gov.br/",
    "SEPLAN-MA/IMESC": "https://dataimesc.imesc.ma.gov.br/",
    "Portal da Transparência": "https://portaldatransparencia.gov.br/",
    "FAPEMA/CNPq": "https://www.fapema.br/",
    "FAPEMA": "https://www.fapema.br/",
    "CNPq": "https://www.gov.br/cnpq/",
    "DETRAN-MA": "https://www.detran.ma.gov.br/",
    "SETUR-MA": "https://www.turismo.ma.gov.br/",
    "SETUR-MA/Obstur-MA": "https://observatorio.turismo.ma.gov.br/o-observatorio/",
    "Comex Stat": "https://comexstat.mdic.gov.br/",
    "Novo Caged": "https://www.gov.br/trabalho-e-emprego/pt-br/assuntos/estatisticas-trabalho",
    "DATASUS": "https://datasus.saude.gov.br/",
    "CNES": "https://cnes.datasus.gov.br/",
    "SNIS": "https://www.gov.br/cidades/pt-br/acesso-a-informacao/acoes-e-programas/saneamento/snis",
    "EPE": "https://www.epe.gov.br/pt/publicacoes-dados-abertos/dados-abertos/dados-do-consumo-mensal-de-energia-eletrica",
    "Tesouro Transparente": "https://www.tesourotransparente.gov.br/ckan/dataset/transferencias-obrigatorias-da-uniao-por-municipio/resource/d69ff32a-6681-4114-81f0-233bb6b17f58",
    "SENATRAN/RENAVAM": "https://dados.transportes.gov.br/dataset/registro-nacional-de-veiculos-automotores-renavam",
    "SENATRAN/RENAINF": "https://dados.transportes.gov.br/dataset/registro-nacional-de-infracoes-de-transito-renainf",
}


def item(id, name, source, frequency, method, unit="", context=""):
    if id in NATIONAL_INDICATORS:
        coverage = "Brasil (série nacional; não representa exclusivamente o Maranhão)"
    elif id in MUNICIPAL_INDICATORS:
        coverage = "Maranhão; municípios conforme disponibilidade da fonte"
    elif id in STATE_AND_MUNICIPAL_INDICATORS:
        coverage = "Maranhão (estadual e municipal); municípios participantes da base consolidada SNIS"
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
    item(
        "fpm", "FPM", "Tesouro Transparente", "Mensal",
        "CSV oficial; soma mensal dos 217 municípios do Maranhão", "R$ mi",
        "Total mensal dos valores de FPM distribuídos aos 217 municípios do Maranhão, em milhões de reais nominais. Não representa o saldo líquido disponível após retenções.",
    ),
    item(
        "idh", "Índice de Desenvolvimento Humano Municipal (IDHM)", "SEPLAN-MA/IMESC",
        "Decenal", "API pública Data IMESC, indicador 875", "índice",
        "IDHM estadual e municipal, em escala de 0 a 1. O portal apresenta os anos de referência 2000 e 2010; não há valor de 2020 publicado.",
    ),
    item(
        "transferencias", "Transferências federais", "Portal da Transparência",
        "Mensal", "API REST de recursos recebidos", "R$ mi",
        "Recursos federais recebidos agregados mensalmente para o Maranhão em uma janela móvel de 24 meses; valores nominais em reais convertidos para milhões. Exige chave API.",
    ),
    item(
        "convenios", "Convênios federais", "Portal da Transparência",
        "Mensal", "API REST de convênios", "R$ mi",
        "Convênios vinculados ao Maranhão agregados mensalmente pela data de referência ou início de vigência em uma janela móvel de 24 meses; valores nominais em reais convertidos para milhões. Exige chave API.",
    ),
    item(
        "pd_projetos", "Projetos de P&D", "FAPEMA", "A validar",
        "Portal público não fornece série agregada validada", "projetos",
        "O portal da FAPEMA publica editais e notícias, mas não uma série histórica verificável de quantidade de projetos por mês. Não há unidade, cobertura temporal ou método de agregação confirmado.",
    ),
    item(
        "bolsas", "Bolsas de pesquisa", "CNPq", "A validar",
        "Calendários de pagamento públicos; sem série de beneficiários ou valores", "bolsas",
        "As páginas da FAPEMA apresentam calendários de pagamento de bolsas, não a quantidade mensal de bolsas ativas nem uma série territorial completa. A fonte CNPq não foi associada a um endpoint aberto e estável.",
    ),
    item(
        "frota", "Frota de veículos", "SENATRAN/RENAVAM", "Mensal",
        "Download mensal do portal de dados abertos", "veículos",
        "Quantidade de veículos registrados por município; o total estadual é a soma dos municípios.",
    ),
    item(
        "infracoes", "Infrações de trânsito", "SENATRAN/RENAINF", "Mensal",
        "CSV mensal RENAINF", "infrações",
        "Quantidade mensal de infrações com Notificação de Penalidade emitidas no Maranhão, agregada pela UF de jurisdição do veículo. Não representa todas as ocorrências registradas pelo Detran-MA.",
    ),
    item(
        "turistas", "Visitantes turísticos", "SETUR-MA/Obstur-MA", "A validar",
        "Pesquisa de Demanda Turística do Obstur-MA; desembarque da ANAC é somente um indicador associado",
        "visitantes",
        "Não existe neste projeto uma série mensal de visitantes validada. A Pesquisa de Demanda Turística do Obstur-MA reúne entrevistas de eventos específicos, e os desembarques aeroportuários da ANAC medem passageiros aéreos, não turistas. Portanto, as duas fontes não devem ser combinadas sem metodologia própria.",
    ),
    item(
        "receita_turismo", "Receita do turismo", "SETUR-MA/Obstur-MA", "A validar",
        "Definição, período, abrangência e agregação ainda não validados",
        "R$ mi",
        "Não há uma série oficial mensal de receita turística confirmada no portal público da SETUR-MA ou no Observatório. Gastos declarados em pesquisas são amostrais e não equivalem à receita do setor.",
    ),
    item("exportacoes", "Exportações", "Comex Stat", "Mensal", "API pública Comex Stat", "US$ mi", "Valor FOB em milhões de dólares; comércio atribuído ao Maranhão pela UF informada à fonte."),
    item("importacoes", "Importações", "Comex Stat", "Mensal", "API pública Comex Stat", "US$ mi", "Valor FOB em milhões de dólares; comércio atribuído ao Maranhão pela UF informada à fonte."),
    item("saldo_comercial", "Saldo da balança comercial", "Comex Stat", "Mensal", "Derivado da API Comex Stat", "US$ mi", "Exportações FOB menos importações FOB; calculado apenas nos meses retornados para ambos os fluxos."),
    item("empregos_formais", "Saldo de empregos formais", "Novo Caged", "Mensal", "Download/API", "vagas"),
    item("renda", "Rendimento médio", "IBGE/PNAD", "Trimestral", "API SIDRA", "R$", "Valor nominal; consulte a tabela de origem para definição e período de referência."),
    item("pobreza", "População abaixo da linha de pobreza nacional", "IBGE/SIDRA", "Anual", "API SIDRA", "%"),
    item("escolaridade", "Taxa de analfabetismo (15 anos ou mais)", "IBGE/SIDRA", "Anual", "API SIDRA", "%"),
    item(
        "mortalidade_infantil", "Mortalidade infantil", "IBGE/SIDRA", "Anual",
        "API SIDRA", "por mil",
        "Taxa oficial de mortalidade infantil publicada pelo IBGE na tabela SIDRA 3834, em óbitos por mil nascidos vivos.",
    ),
    item(
        "leitos", "Leitos hospitalares", "CNES", "A validar",
        "CNES/API ou arquivo mensal a validar", "leitos",
        "O CNES possui dados de estabelecimentos e habilitações, mas o estoque mensal e a classificação dos leitos ainda precisam de tabela, definição e tratamento de duplicidades validados.",
    ),
    item(
        "saneamento", "Cobertura de saneamento seguro", "IBGE/SIDRA", "Anual",
        "API SIDRA", "%",
        "Proporção da população que utiliza serviços de esgotamento sanitário geridos de forma segura, incluindo lavagem das mãos com água e sabão. Série oficial SIDRA 6835.",
    ),
    item(
        "energia", "Consumo de energia elétrica", "EPE", "Mensal",
        "Download XLSX", "MWh",
        "Consumo mensal agregado por classe e ambiente de contratação para a UF Maranhão; a EPE publica a série desde janeiro de 2004 até o penúltimo mês.",
    ),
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
