from domain.exceptions import DomainError


class GetPuntualSubconceptosUseCase:
    def __init__(self, repository):
        self.repository = repository

    def execute(self, account_id: str) -> dict:
        movements = self.repository.load(account_id)
        puntual = self.repository.list_puntual_subconceptos(account_id)
        catalog = sorted({
            (movement.concept, movement.subconcept)
            for movement in movements
            if movement.type in ("Gasto", "Devolución") and movement.subconcept
        })
        return {"subconceptos": [
            {"concepto": concept, "subconcepto": subconcept, "puntual": (concept, subconcept) in puntual}
            for concept, subconcept in catalog
        ]}


class SetPuntualSubconceptosUseCase:
    def __init__(self, repository):
        self.repository = repository

    def execute(self, account_id: str, data: dict) -> dict:
        raw = data.get("subconceptos")
        if not isinstance(raw, list) or any(
            not isinstance(pair, list) or len(pair) != 2
            or not isinstance(pair[0], str) or not isinstance(pair[1], str)
            or not pair[0] or not pair[1]
            for pair in raw
        ):
            raise DomainError("subconceptos debe ser una lista de pares [concepto, subconcepto]")
        pairs = sorted({(pair[0], pair[1]) for pair in raw})
        self.repository.replace_puntual_subconceptos(account_id, pairs)
        return {"ok": True, "puntualSubconceptos": [list(pair) for pair in pairs]}
