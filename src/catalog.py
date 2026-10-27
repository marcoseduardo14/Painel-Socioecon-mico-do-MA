"""Catálogo público de indicadores e seus contratos de atualização."""
import pandas as pd

def item(id, name, source, frequency, method, unit=""):
    return {"id": id, "name": name, "source": source, "frequency": frequency, "method": method, "unit": unit}

CATALOG = [
    item("selic", "Taxa Selic", "Banco Central do Brasil", "Diária", "API BCB", "% a.a."),
    item("cambio_usd", "Câmbio - dólar", "Banco Central do Brasil", "Diária", "API BCB", "R$"),
    item("credito_pf", "Crédito para pessoas físicas", "Banco Central do Brasil", "Mensal", "API BCB", "R$ mi"),
    item("pib", "PIB", "IBGE/SIDRA", "Anual", "API SIDRA", "R$ mi"),
    item("ipca", "IPCA", "Banco Central do Brasil", "Mensal", "API BCB/Séries SGS", "%"),
    item("desemprego", "Taxa de desocupação", "IBGE/SIDRA", "Trimestral", "API SIDRA", "%"),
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
    item("exportacoes", "Exportações", "Comex Stat", "Mensal", "API REST", "US$ mi"),
    item("importacoes", "Importações", "Comex Stat", "Mensal", "API REST", "US$ mi"),
    item("saldo_comercial", "Saldo da balança comercial", "Comex Stat", "Mensal", "API REST", "US$ mi"),
    item("empregos_formais", "Saldo de empregos formais", "Novo Caged", "Mensal", "Download/API", "vagas"),
    item("renda", "Rendimento médio", "IBGE/PNAD", "Trimestral", "API SIDRA", "R$"),
    item("pobreza", "População abaixo da linha de pobreza nacional", "IBGE/SIDRA", "Anual", "API SIDRA", "%"),
    item("escolaridade", "Taxa de analfabetismo (15 anos ou mais)", "IBGE/SIDRA", "Anual", "API SIDRA", "%"),
    item("mortalidade_infantil", "Mortalidade infantil", "DATASUS", "Anual", "API/Download", "por mil"),
    item("leitos", "Leitos hospitalares", "CNES", "Mensal", "API/Download", "leitos"),
    item("saneamento", "Cobertura de saneamento", "SNIS", "Anual", "Download/API", "%"),
    item("energia", "Consumo de energia", "ANEEL/EPE", "Mensal", "API/Download", "MWh"),
]

def catalog_frame():
    return pd.DataFrame([{"Indicador": x["name"], "Fonte": x["source"], "Frequência": x["frequency"], "Método": x["method"]} for x in CATALOG])
