# Painel Econômico do Maranhão

MVP público, em Python/Dash, do projeto de extensão **Painel Econômico do Maranhão**.
Ele reúne indicadores socioeconômicos, preserva a procedência de cada observação e oferece
gráficos temporais, consulta histórica por tema e período, comparação municipal, ranking,
mapa coroplético e tabela de fontes e metodologia.

## Executar localmente

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m src.seed_demo
python app.py
```

Abra `http://127.0.0.1:8050`. O banco SQLite é criado em `data/painel.db`.
O modo de depuração fica desativado por padrão. Para ativá-lo localmente, defina
`DASH_DEBUG=true` antes de iniciar o aplicativo; não habilite essa opção em produção.
Dados sintéticos são ocultos por padrão. A opção de demonstração na interface os inclui
explicitamente, sempre identificados como não oficiais. Executar novamente a carga de
demonstração não substitui observações oficiais já armazenadas para a mesma referência.

## API para consulta histórica

O mesmo servidor do painel disponibiliza uma API REST somente de leitura, usando as
observações históricas já guardadas no SQLite:

- `GET /api/v1/indicators` lista indicadores, fontes, unidades e situação da coleta.
- `GET /api/v1/observations?year=2023` consulta todas as observações oficiais daquele ano.
- `GET /api/v1/observations?year=2023&indicator=pib&municipality=Maranhão` filtra por série e local.

As respostas são JSON e incluem paginação (`limit`, padrão 1000 e máximo 5000; `offset`).
Dados sintéticos são excluídos por padrão; use `include_demo=true` para solicitá-los
explicitamente. O parâmetro `year` é obrigatório. A API fica disponível localmente em
`http://127.0.0.1:8050/api/v1/`; para acesso externo, o aplicativo precisa ser hospedado em
um servidor acessível pela internet e o banco precisa estar disponível e com backups. Esta API
não cria uma hospedagem pública por si só.

Para executar os testes locais:

```powershell
python -m unittest discover -s tests
```

## Atualização automática

Os conectores ficam em `src/collectors/`. O comando abaixo coleta todas as séries oficiais
ativas, registra cada execução e continua as demais fontes se uma delas falhar:

```powershell
py -m src.collect
```

O comando retorna código de erro se alguma fonte falhar, para que o Agendador de Tarefas
identifique execuções incompletas. No Windows, instale a tarefa diária às 06:00 (horário local)
com:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_collection_task.ps1
```

O instalador configura a tarefa para iniciar quando possível após uma execução perdida, executar
com o usuário atual conectado e não sobrepor uma coleta ainda em andamento. Se existir, usa o
Python do ambiente `.venv`; caso contrário, usa o Python Launcher. Para escolher outro horário,
informe `-DailyAt "HH:mm"`. Para iniciar uma coleta logo após instalar, acrescente `-RunNow`.
As saídas ficam em `logs\collection-AAAA-MM-DD.log`, e os resultados detalhados por fonte ficam
no banco e são mostrados no painel. O computador precisa estar ligado e o usuário conectado para
a tarefa executar; a tarefa não exige privilégios de administrador.

O painel exibe a última tentativa registrada, o horário convertido para Brasília, a referência
mais recente disponível e a periodicidade publicada de cada série. A coleta diária não significa
que a fonte publique dados diariamente. A janela de frescor é uma heurística interna: 14 dias
para séries diárias, 75 para mensais, 150 para bimestrais/trimestrais e 900 para anuais; não é um
prazo de atualização garantido pelas fontes. A referência passa a “atrasada” quando supera 1,5
vez a janela esperada.

Para remover a tarefa:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_collection_task.ps1 -Unregister
```

No Linux, agende `python -m src.collect` com cron. Ajuste a frequência para respeitar os limites
de cada API e lembre-se de que a periodicidade da coleta não altera a data de referência publicada
pela fonte.

## Fontes e cobertura

O catálogo (`src/catalog.py`) contém 30 indicadores. Vinte e dois têm coleta oficial ativa:

- BCB: Selic, câmbio, crédito para pessoas físicas (saldo da carteira, SGS série 20542) e
  IPCA, todos nacionais e armazenados como `Brasil`. Crédito PF é um saldo nominal nacional,
  não representa exclusivamente o Maranhão. O painel está
  recortado para o Maranhão, então essas séries nacionais não aparecem como indicadores
  estaduais; o catálogo sinaliza sua abrangência.
- IBGE/SIDRA: PIB e população para o estado e municípios; desocupação e rendimento para o
	estado e os municípios que o SIDRA publica (atualmente São Luís); pobreza e analfabetismo
	para o estado.
- Tesouro Nacional/SICONFI: receita estadual acumulada por bimestre e ICMS mensal, com dados
	do RREO estadual. O coletor respeita o limite de uma requisição por segundo da API.
- Comex Stat: exportações e importações mensais do Maranhão, em valor FOB (US$ milhões), e
	saldo comercial derivado da diferença entre os dois fluxos. A coleta consulta o histórico
	mensal desde 1997 e respeita os limites temporários da API.
- SENATRAN/RENAVAM: frota mensal por município, agregada do arquivo oficial do Ministério dos
	Transportes. O arquivo compactado mais recente tem aproximadamente 137 MB; o coletor guarda
	o identificador do recurso e só baixa novamente quando uma nova publicação é disponibilizada.
- SENATRAN/RENAINF: quantidade mensal de infrações de trânsito com Notificação de Penalidade
	emitidas no Maranhão, agregada pela UF de jurisdição do veículo. A série é estadual e não
	representa todas as ocorrências registradas pelo Detran-MA. O coletor utiliza os CSVs mensais
	oficiais e evita repetir o mesmo recurso.
- EPE: consumo mensal de energia elétrica agregado diretamente por UF na tabela
  `CONSUMO E NUMCONS SAM UF`; o coletor soma as categorias de consumo do Maranhão em MWh e usa
  o ETag do arquivo para evitar novos downloads quando a publicação não muda. A tabela cobre
  janeiro de 2004 até o penúltimo mês publicado.
- Tesouro Transparente: FPM mensal somado para os 217 municípios do Maranhão a partir do CSV
  oficial “FPM por município”. Os valores são nominais distribuídos, em R$; não representam o
  saldo líquido após retenções. O coletor verifica ETag/Last-Modified antes de baixar o arquivo.
- Portal da Transparência: transferências federais recebidas e convênios vinculados ao Maranhão.
  A coleta exige `PORTAL_TRANSPARENCIA_API_KEY` no ambiente, consulta os endpoints oficiais
  mensais em uma janela móvel de 24 meses e agrega os valores em milhões de reais. Transferências
  usam `anoMes`; convênios usam `dataReferencia` ou, na ausência desta, `dataInicioVigencia`.
  Chaves inválidas ou indisponibilidade da API são registradas como falha, sem apagar dados
  anteriormente coletados.
- Data IMESC: IDHM estadual e municipal via indicador 875; valores de 2000 e 2010, periodicidade
  decenal, escala de 0 a 1. O portal não publica valor de 2020. A coleta consulta os escopos
  estadual e municipal e valida os 217 códigos municipais.

Oito indicadores continuam sem coleta ativa: P&D, bolsas, turismo,
receitas de turismo, empregos formais, mortalidade infantil, leitos e saneamento.
Alguns exigem credencial, arquivos oficiais periódicos ou uma definição melhor de série e
abrangência. A validação do FAPEMA/CNPq confirmou que o portal da FAPEMA oferece editais,
notícias e calendários de pagamento, mas não uma série agregada por mês de projetos ou bolsas;
por isso essas duas séries permanecem sem coleta automática validada. O catálogo identifica os
indicadores sem coleta automatizada validada. Quando houver dados de demonstração, eles são
rotulados como sintéticos e não devem ser usados como estatística oficial.

DATASUS, CNES e SNIS também continuam sem coleta ativa neste painel. Mortalidade infantil exige
uma definição consistente de taxa e período no SIM/TABNET; leitos exige separar estoque,
habilitação e tipo de leito no CNES. No SNIS, a cobertura anual e a disponibilidade de dados
municipais consolidados estão confirmadas, mas a definição única de saneamento ainda não está
homologada: é necessário escolher o indicador oficial de água, esgoto ou ambos e validar seu código,
fórmula, período e tratamento dos municípios sem declaração. Os dados oficiais existem, mas não
havia, nesta validação, um contrato estável já comprovado para ativar as séries sem risco de
unidade ou cobertura incorreta.

O IPCA disponível é nacional, não uma taxa exclusiva do Maranhão. Não confunda frequência de
coleta com período de referência: por exemplo, o PIB mais recente pode ser de anos anteriores
ao dia em que foi coletado. Antes de ativar novas fontes, valide endpoint, unidade, geografia,
período e termos de uso.

A aba **Consultar por período** mostra somente indicadores com coleta automática oficial ativa.
Ela usa os registros gravados pelos conectores BCB, IBGE/SIDRA, SICONFI, Comex Stat,
SENATRAN/RENAVAM e EPE, informa a fonte, o identificador da série e a última tentativa de coleta,
e permite abrir o endereço oficial da consulta quando disponível. Essa aba não consulta as fontes
em tempo real: os dados refletem a última coleta gravada; séries nacionais do BCB são consultadas
para o Brasil.

O mapa usa as malhas municipais e códigos IBGE obtidos do serviço oficial de malhas do IBGE
(`assets/ma_municipalities.geojson`). A coleta grava os códigos municipais quando disponíveis
e a inicialização preenche códigos de observações antigas usando essa malha. O PIB por habitante
é calculado apenas quando há PIB e população do mesmo município e ano. É uma medida nominal:
não aplicamos correção inflacionária, pois o IPCA disponível é nacional e não substitui um
deflator estadual/municipal validado.

As coletas validam data, valor finito e duplicidade antes de persistir cada série em lote. Uma
falha não apaga observações anteriormente válidas. Variações superiores a cinco vezes entre
observações retornadas são registradas como alertas para revisão, não descartadas
automaticamente. A interface indica a idade da referência e o resultado da tentativa de coleta
mais recente para a série selecionada.

## Arquitetura

`app.py` → interface Dash · `src/database.py` → SQLite/auditoria · `src/quality.py` → validação
de observações · `src/collectors` → fontes oficiais · `src/catalog.py` → metadados e frequência ·
`assets/ma_municipalities.geojson` → malhas IBGE · `data/` → dados locais, não versionados.

## Próximas entregas recomendadas

1. Validar tabela, unidade, cobertura e período de referência dos indicadores com os órgãos
   responsáveis; o domínio oficial da URL, isoladamente, não valida uma série.
2. Obter um deflator adequado para análises reais de valores monetários no Maranhão.
3. Trocar SQLite por PostgreSQL antes da implantação multiusuário.
4. Implantar em servidor público com variáveis de ambiente, backups e monitoramento.
