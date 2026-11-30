import re
import unicodedata

_ACRONYM_BOUNDARY = re.compile(r"([A-Z])([A-Z][a-z])")
_CASE_BOUNDARY = re.compile(r"([a-z])([A-Z])")
_TOKENS = re.compile(r"[a-z]+|[0-9]+")
_INVARIABLE_WORDS = {
    "alias", "atlas", "diabetes", "estatus", "lunes", "martes", "status", "tesis", "virus",
}


def singular_candidates(token: str) -> list[str]:
    if len(token) <= 3 or token in _INVARIABLE_WORDS or not token.endswith("s"):
        return [token]

    candidates = [token]
    # La regla tras consonante incluye las terminaciones inglesas -ses, -xes, -ches y -shes.
    if token.endswith("es") and token[-3].isalpha() and token[-3] not in "aeiou":
        candidates.append(token[:-2])
    if token.endswith("ces"):
        candidates.append(token[:-3] + "z")
    if token[-2] in "aeiou":
        candidates.append(token[:-1])
    if token.endswith("ies"):
        candidates.append(token[:-3] + "y")
    candidates.append(token[:-1])
    return list(dict.fromkeys(candidates))


def tokenize(name: str) -> list[str]:
    decomposed = unicodedata.normalize("NFKD", name)
    unaccented = "".join(char for char in decomposed if not unicodedata.combining(char))
    separated = _ACRONYM_BOUNDARY.sub(r"\1 \2", unaccented)
    separated = _CASE_BOUNDARY.sub(r"\1 \2", separated)
    return _TOKENS.findall(separated.lower())


def normalize_name(name: str) -> list[str]:
    from rastro.detection.name_rules import canonical_forms

    forms = canonical_forms()
    return [
        next((forms[form] for form in singular_candidates(token) if form in forms), token)
        for token in tokenize(name)
    ]
