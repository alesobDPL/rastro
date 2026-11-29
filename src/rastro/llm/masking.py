import csv
import re
import unicodedata
from collections.abc import Iterator
from functools import cache
from importlib.resources import files

from rastro.detection.validators import _EMAIL, _PHONE, _PLATE

_MIN_GIVEN_FREQUENCY = 100
_MIN_SURNAME_FREQUENCY = 500
_EXCLUDED = frozenset("""
a al con da das de del den der di do dos du e el en la las le lo los mac mas mc mi o para por
que san santa santo se sin su u van villa von y calle plaza
""".split())
_PARTS = re.compile(r"[\s'-]")
_EDGES = """.,;:!?¡¿()[]{}"'«»"""
_URL_TRAILING = _EDGES + "…“”‘’"
_LIMIT = 300


def _fold(word: str) -> str:
    letters = unicodedata.normalize("NFKD", word)
    return "".join(c for c in letters if not unicodedata.combining(c)).casefold()


@cache
def name_dictionary() -> frozenset[str]:
    words: set[str] = set()
    for filename, field in (("ine_nombres.csv", "nombre"), ("ine_apellidos.csv", "apellido")):
        path = files("rastro.llm").joinpath("names", filename)
        with path.open("r", encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                if field == "nombre":
                    if int(row["frecuencia"]) < _MIN_GIVEN_FREQUENCY:
                        continue
                else:
                    total = (int(row["primer_apellido"] or 0) + int(row["segundo_apellido"] or 0)
                             - int(row["ambos"] or 0))
                    if total < _MIN_SURNAME_FREQUENCY:
                        continue
                for part in _PARTS.split(row[field]):
                    word = _fold(part)
                    if len(word) >= 2 and word not in _EXCLUDED:
                        words.add(word)
    return frozenset(words)


_ENTITIES = [
    (marker, re.compile(rf"(?<!\w)(?:{pattern})(?!\w)"))
    for marker, pattern in (
        ("<URL>", rf"(?:https?://|www\.)\S*[^\s{re.escape(_URL_TRAILING)}]"),
        ("<EMAIL>", _EMAIL.pattern),
        ("<TARJETA>", r"[0-9](?:[ -]?[0-9]){12,18}"),
        ("<RUT>", r"(?:[0-9]{7,8}|[0-9]{1,2}\.[0-9]{3}\.[0-9]{3})-[0-9Kk]"),
        ("<TELEFONO>", _PHONE.pattern),
        ("<PATENTE>", _PLATE.pattern),
    )
]
_MARKERS = tuple(marker for marker, _ in _ENTITIES) + ("<NOMBRE>", "<CODIGO>")


def _fragments(text: str, level: int = 0) -> Iterator[tuple[str, bool]]:
    """Busca la siguiente entidad solo en el texto que sigue sin enmascarar."""
    if not text:
        return
    if level == len(_ENTITIES):
        yield text, False
        return
    marker, pattern = _ENTITIES[level]
    start = 0
    for match in pattern.finditer(text):
        entity_start = match.start()
        if marker == "<EMAIL>":
            # La parte local permisiva también puede capturar puntuación envolvente.
            local = match.group().partition("@")[0]
            stripped = local.lstrip(_EDGES)
            if stripped:
                entity_start += len(local) - len(stripped)
        yield from _fragments(text[start:entity_start], level + 1)
        yield marker, True
        start = match.end()
    yield from _fragments(text[start:], level + 1)


def _mask_token(token: str, sentence_start: bool) -> str:
    core = token.strip(_EDGES)
    if not core:
        return token
    parts = _PARTS.split(unicodedata.normalize("NFC", core))
    if all(part.isalpha() for part in parts):
        acronym = len(core) in (2, 3) and core.isalpha() and core.isupper()
        if ((core[0].isupper() and not sentence_start and not acronym)
                or any(_fold(part) in name_dictionary() for part in parts)):
            return token.replace(core, "<NOMBRE>", 1)
    masked = "".join("#" if c.isdigit() else c for c in core)
    if len(masked) >= 8 and ("@" in masked or ("#" in masked and any(c.isalpha() for c in masked))):
        masked = "<CODIGO>"
    return token.replace(core, masked, 1)


def semantic_mask(value: str) -> str:
    pieces = []
    sentence_start = True
    for fragment, is_marker in _fragments(value):
        if is_marker:
            pieces.append(fragment)
            sentence_start = False
            continue
        for token in re.findall(r"\s+|\S+", fragment):
            if token.isspace():
                pieces.append(token)
                if "\n" in token or "\r" in token:
                    sentence_start = True
            else:
                pieces.append(_mask_token(token, sentence_start))
                sentence_start = token.endswith((".", "!", "?"))
    result = "".join(pieces)
    if len(result) > _LIMIT:
        start = result.rfind("<", 0, _LIMIT)
        if start >= 0 and any(result.startswith(m, start) and start + len(m) > _LIMIT
                              for m in _MARKERS):
            return result[:start]
    return result[:_LIMIT]
