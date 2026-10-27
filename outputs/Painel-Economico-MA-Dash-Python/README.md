# Painel Econômico do Maranhão - conversão Dash/Python

Esta é uma nova conversão do projeto TypeScript fornecido. Não reutiliza a versão Flask anterior: a interface foi reimplementada com componentes Dash em Python.

## Portabilidade implementada

- React/Wouter: rota `/` (Visão geral) e `/sources` (Fontes e transparência) em Dash.
- React Query/Express: callbacks Dash e API Flask exposta pelo próprio servidor.
- Recharts: gráficos Plotly.
- Drizzle/PostgreSQL: SQLite local com o mesmo modelo de observações, fontes e execuções de coleta.
- `scripts/src/seed.ts`: seed automático com cinco anos de histórico para oito indicadores.
- `collectors/bcb.ts`: função Python `collect_bcb()` equivalente, com rastreabilidade da execução.
- Filtros por categoria, fonte, período e busca; atualização automática a cada 5 minutos; exportação CSV.

## Abrir

```powershell
cd "C:\Users\Uema\Documents\Codex\2026-09-15\files-mentioned-by-the-user-projeto\outputs\Painel-Economico-MA-Dash-Python"
py -m pip install -r requirements.txt
py app.py
```

Abra `http://127.0.0.1:8051`.

## API preservada

- `GET /api/healthz`
- `GET /api/indicators`
- `GET /api/dashboard/summary`
- `GET /api/sources`

As fontes Portal da Transparência e SEFAZ-MA/IMESC permanecem explicitamente pendentes, assim como no projeto original, até a confirmação de credenciais, endpoint ou autorização de coleta.
