"""Read-only REST API for historical panel observations."""
import re

from flask import Blueprint, jsonify, request

from src.catalog import CATALOG


def create_api_blueprint(database):
    api = Blueprint("panel_api", __name__, url_prefix="/api/v1")
    indicators_by_id = {indicator["id"]: indicator for indicator in CATALOG}

    @api.get("/indicators")
    def indicators():
        return jsonify({
            "data": [
                {
                    "id": indicator["id"],
                    "name": indicator["name"],
                    "source": indicator["source"],
                    "source_url": indicator["source_url"],
                    "frequency": indicator["frequency"],
                    "unit": indicator["unit"],
                    "coverage": indicator["coverage"],
                    "series_reference": indicator["series_reference"],
                    "collection_status": indicator["collection_status"],
                }
                for indicator in CATALOG
            ],
            "count": len(CATALOG),
        })

    @api.get("/observations")
    def observations():
        raw_year = request.args.get("year", "")
        if not re.fullmatch(r"\d{4}", raw_year) or not 1 <= int(raw_year) <= 9999:
            return jsonify({"error": "Informe year com quatro dígitos, por exemplo 2023."}), 400
        year = int(raw_year)

        indicator_id = request.args.get("indicator")
        if indicator_id and indicator_id not in indicators_by_id:
            return jsonify({"error": f"Indicador desconhecido: {indicator_id}"}), 404

        municipality = request.args.get("municipality")
        if municipality == "":
            return jsonify({"error": "O parâmetro municipality não pode ser vazio."}), 400

        try:
            limit = int(request.args.get("limit", "1000"))
            offset = int(request.args.get("offset", "0"))
        except ValueError:
            return jsonify({"error": "limit e offset devem ser números inteiros."}), 400
        if not 1 <= limit <= 5000:
            return jsonify({"error": "limit deve estar entre 1 e 5000."}), 400
        if offset < 0:
            return jsonify({"error": "offset não pode ser negativo."}), 400

        include_demo = request.args.get("include_demo", "false").lower()
        if include_demo not in {"true", "false"}:
            return jsonify({"error": "include_demo deve ser true ou false."}), 400

        data, total = database.query_observations(
            year=year,
            indicator_id=indicator_id,
            municipality=municipality,
            include_demo=include_demo == "true",
            limit=limit,
            offset=offset,
        )
        return jsonify({
            "data": data,
            "pagination": {
                "year": year,
                "limit": limit,
                "offset": offset,
                "total": total,
                "has_more": offset + len(data) < total,
            },
        })

    return api
