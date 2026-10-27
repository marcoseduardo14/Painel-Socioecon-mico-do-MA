# Painel Econômico do Maranhão

MVP público, em Python/Dash, do projeto de extensão **Painel Econômico do Maranhão**.
Ele reúne indicadores socioeconômicos, preserva a procedência de cada observação e oferece
gráficos temporais, mapa municipal e tabela comparativa.

## Executar localmente

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m src.seed_demo
python app.py
```

Abra `http://127.0.0.1:8050`. O banco SQLite é criado em `data/painel.db`.

## Atualização automática

Os conectores ficam em `src/collectors/`. O comando abaixo coleta todas as séries oficiais
ativas, registra cada execução e continua as demais fontes se uma delas falhar:

```powershell
py -m src.collect
```

O comando retorna código de erro se alguma fonte falhar, para que o Agendador de Tarefas
identifique execuções incompletas. Para repetição diária no Windows, crie uma tarefa no
Agendador de Tarefas usando `py -m src.collect` como programa/script, a pasta do projeto como
diretório inicial e o intervalo desejado. No Linux, agende o mesmo comando com cron. A
frequência deve respeitar os limites de cada API.

## Fontes e cobertura

O catálogo (`src/catalog.py`) contém 31 indicadores. Onze têm coleta oficial ativa:

- BCB: Selic, câmbio e IPCA, todos nacionais e armazenados como `Brasil`.
- IBGE/SIDRA: PIB e população para o estado e municípios; desocupação e rendimento para o
	estado e os municípios que o SIDRA publica (atualmente São Luís); pobreza e analfabetismo
	para o estado.
- Tesouro Nacional/SICONFI: receita estadual acumulada por bimestre e ICMS mensal, com dados
	do RREO estadual. O coletor respeita o limite de uma requisição por segundo da API.

Vinte indicadores continuam sem coleta ativa: crédito de pessoa física, FPM, IDH,
desenvolvimento, transferências, convênios, P&D, bolsas, frota, infrações, turismo, receitas
de turismo, exportações, importações, saldo comercial, empregos formais, mortalidade infantil,
leitos, saneamento e energia. Alguns exigem credencial, arquivos oficiais periódicos ou uma
definição melhor de série e abrangência. Eles permanecem identificados como sintéticos até
que uma fonte oficial seja validada; não use esses valores como estatística oficial.

O IPCA disponível é nacional, não uma taxa exclusiva do Maranhão. Não confunda frequência de
coleta com período de referência: por exemplo, o PIB mais recente pode ser de anos anteriores
ao dia em que foi coletado. Antes de ativar novas fontes, valide endpoint, unidade, geografia,
período e termos de uso.

## Arquitetura

`app.py` → interface Dash · `src/database.py` → SQLite/auditoria · `src/collectors` → fontes
oficiais · `src/catalog.py` → metadados e frequência · `data/` → dados locais, não versionados.

## Próximas entregas recomendadas

1. Confirmar as tabelas SIDRA e URLs oficiais estaduais com os órgãos responsáveis.
2. Trocar SQLite por PostgreSQL antes da implantação multiusuário.
3. Implantar em servidor público com variáveis de ambiente, backups e monitoramento.
