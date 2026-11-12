"""Validation rules for observations before they are persisted."""
from datetime import date
from math import isfinite


def validate_observations(observations):
    if not observations:
        raise ValueError("A fonte não retornou observações")

    seen = set()
    parsed_by_municipality = {}
    for observation in observations:
        series_key = (observation.get("indicator_id", ""), observation.get("municipality", "Maranhão"))
        reference = observation["date"]
        try:
            parsed_date = date.fromisoformat(reference)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Data de referência inválida: {reference!r}") from exc

        try:
            value = float(observation["value"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Valor inválido para {reference}") from exc
        if not isfinite(value):
            raise ValueError(f"Valor não finito para {reference}")
        key = (*series_key, reference)
        if key in seen:
            raise ValueError(f"Data duplicada na resposta da fonte: {reference} ({series_key[0]}, {series_key[1]})")

        seen.add(key)
        parsed_by_municipality.setdefault(series_key, []).append((parsed_date, value))

    warnings = []
    for series_key, parsed in parsed_by_municipality.items():
        parsed.sort()
        for (previous_date, previous_value), (current_date, current_value) in zip(parsed, parsed[1:]):
            if previous_value and abs(current_value / previous_value) >= 5:
                warnings.append(
                    f"{series_key[0]} ({series_key[1]}): variação superior a 5x entre {previous_date.isoformat()} e "
                    f"{current_date.isoformat()}; revisar unidade e tabela de origem."
                )
    return warnings
