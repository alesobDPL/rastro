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
_HEADINGS = frozenset("""
avenida av avda pasaje psje camino ruta carretera paseo callejon poblacion condominio parcela
sector km
sociedad comercial comercializadora inversiones empresa empresas compania corporacion fundacion
instituto laboratorio laboratorios clinica centro colegio club grupo holding industrias industrial
constructora inmobiliaria servicios transportes distribuidora importadora exportadora consultora
consultores estudio despacho agricola proyectos asesorias ingenieria
tarjeta efectivo transferencia cheque debito credito
don dona senor senora doctor doctora
""".split())
_PROPAGATION_EXCLUDED = _EXCLUDED | _HEADINGS
_PARTICLES = (
    "del", "de la", "de las", "de los", "van der", "van den", "van", "von",
    "da", "das", "do", "dos", "di", "du", "le", "mac", "mc",
)
_CORPORATE_SUFFIXES = frozenset("spa sa ltda limitada eirl cia".split())
_NEXT_WORD = re.compile(r"[ \t]+(?:(?:" + "|".join(_PARTICLES) + r")[ \t]+)?(\S+)")
_PARTS = re.compile(r"[\s'-]")
_EDGES = """.,;:!?¡¿()[]{}"'«»"""
_URL_TRAILING = _EDGES + "…“”‘’"
_LIMIT = 300
# Letras de los escapes de JSON de un carácter (`\n`, `\r`, `\t`, `\b`, `\f`).
_ESCAPE_LETTERS = frozenset("nrtbf")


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
_MARKER_PATTERN = re.compile("|".join(re.escape(marker) for marker in _MARKERS))
_LETTERS = re.compile(r"[^\W\d_]+")
_CREDENTIAL_PREFIX = re.compile(
    r"(?<![^\W_])(?:sk-|sk_|pk_|rk_|ghp_|gho_|ghs_|ghu_|github_pat_|glpat-|xoxa-|xoxb-|xoxp-"
    r"|xoxr-|xoxs-|hf_|npm_|AKIA|ASIA|AIza|eyJ|SG\.)"
)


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


def _name_parts(core: str) -> list[str]:
    return _PARTS.split(unicodedata.normalize("NFC", core))


def _is_acronym(core: str) -> bool:
    return len(core) in (2, 3) and core.isalpha() and core.isupper()


def _mask_whole_token(token: str, core: str, sentence_start: bool) -> str:
    parts = _name_parts(core)
    if all(part.isalpha() for part in parts):
        if ((core[0].isupper() and not sentence_start and not _is_acronym(core))
                or any(_fold(part) in name_dictionary() for part in parts)):
            return token.replace(core, "<NOMBRE>", 1)
    masked = "".join("#" if c.isdigit() else c for c in core)
    if len(masked) >= 8 and ("@" in masked or ("#" in masked and any(c.isalpha() for c in masked))):
        masked = "<CODIGO>"
    return token.replace(core, masked, 1)


def _camel_chunks(sequence: str) -> list[str]:
    """Divide en minúscula→Mayúscula y en sigla→palabra (`IDPedro` da `ID` y `Pedro`)."""
    chunks = []
    start = 0
    for i in range(1, len(sequence)):
        if not sequence[i].isupper():
            continue
        previous = sequence[i - 1]
        if previous.islower() or (previous.isupper() and i + 1 < len(sequence)
                                  and sequence[i + 1].islower()):
            chunks.append(sequence[start:i])
            start = i
    chunks.append(sequence[start:])
    return chunks


def _anomalous_case(sequence: str) -> bool:
    if sequence.islower() or sequence.isupper() or not any(c.isupper() for c in sequence):
        return False
    if sequence[0].isupper() and not any(c.isupper() for c in sequence[1:]):
        return False
    # Cada tramo es una letra (la única que puede ser mayúscula) seguida de no mayúsculas.
    chunks = 1 + sum(1 for c in sequence[1:] if c.isupper())
    return len(sequence) / chunks < 3


def _is_consonant_run(sequence: str) -> bool:
    folded = _fold(sequence)
    vowels = sum(folded.count(v) for v in "aeiou")
    return len(set(folded)) >= 8 and vowels / len(folded) < 0.25


def _is_opaque(core: str) -> bool:
    for match in _CREDENTIAL_PREFIX.finditer(core):
        if len(core) - match.start() >= 12:
            return True
    for match in _LETTERS.finditer(core):
        sequence = match[0]
        if len(sequence) >= 8 and _anomalous_case(sequence):
            return True
        if len(sequence) >= 16 and _is_consonant_run(sequence):
            return True
    return False


def _is_name(word: str, words: frozenset[str]) -> bool:
    return len(word) >= 2 and _fold(word) in words


def _mask_sequence(sequence: str, words: frozenset[str], after_backslash: bool) -> str:
    if _fold(sequence) in words:
        return "<NOMBRE>"
    chunks = _camel_chunks(sequence)
    if after_backslash and sequence[0] in _ESCAPE_LETTERS:
        # La primera letra puede ser la de un escape pegado al nombre: se busca también sin ella.
        head = chunks[0]
        head_is_name = _is_name(head, words)
        if _is_name(sequence[1:], words):
            return "<NOMBRE>" if head_is_name else f"{sequence[0]}<NOMBRE>"
        if not head_is_name and len(head) > 1:
            chunks[:1] = head[0], head[1:]
    if len(chunks) == 1:
        return sequence
    return "".join("<NOMBRE>" if _is_name(chunk, words) else chunk for chunk in chunks)


def _mask_names_in(core: str) -> str:
    words = name_dictionary()

    def mask_text(text: str) -> str:
        return _LETTERS.sub(
            lambda match: _mask_sequence(
                match[0], words, text.endswith("\\", 0, match.start())
            ),
            text,
        )

    pieces = []
    start = 0
    for marker in _MARKER_PATTERN.finditer(core):
        pieces.append(mask_text(core[start:marker.start()]))
        pieces.append(marker[0])
        start = marker.end()
    pieces.append(mask_text(core[start:]))
    return "".join(pieces)


def _mask_token(token: str, sentence_start: bool) -> str:
    core = token.strip(_EDGES)
    if not core:
        return token
    result = _mask_whole_token(token, core, sentence_start)
    if _name_markers(result) > _name_markers(token):
        return result
    normalized = unicodedata.normalize("NFC", core)
    if _is_opaque(normalized):
        return token.replace(core, "<CODIGO>", 1)
    names_masked = _mask_names_in(normalized)
    if names_masked == normalized:
        return result
    digits_masked = "".join("#" if c.isdigit() else c for c in names_masked)
    return token.replace(core, digits_masked, 1)


def _name_markers(text: str) -> int:
    return text.count("<NOMBRE>") + text.count("<CODIGO>")


def _propagate_name(token: str, fragment: str, end: int) -> str:
    core = token.strip(_EDGES)
    if not core or not core[0].isupper() or _is_acronym(core):
        return token
    if (token.lstrip(_EDGES)[len(core):] not in ("", ",")
            or _fold(core) in _PROPAGATION_EXCLUDED
            or not all(part.isalpha() for part in _name_parts(core))):
        return token
    match = _NEXT_WORD.match(fragment, end)
    if match is None:
        return token
    neighbor = match[1]
    neighbor_core = neighbor.strip(_EDGES)
    if not neighbor_core or not neighbor_core[0].isupper():
        return token
    if (_fold(neighbor_core.replace(".", "")) in _CORPORATE_SUFFIXES
            or _mask_token(neighbor, sentence_start=False).strip(_EDGES) == "<NOMBRE>"):
        return token.replace(core, "<NOMBRE>", 1)
    return token


def semantic_mask(value: str) -> str:
    pieces = []
    sentence_start = True
    for fragment, is_marker in _fragments(value):
        if is_marker:
            pieces.append(fragment)
            sentence_start = False
            continue
        for match in re.finditer(r"\s+|\S+", fragment):
            token = match[0]
            if token.isspace():
                pieces.append(token)
                if "\n" in token or "\r" in token:
                    sentence_start = True
            else:
                masked = _mask_token(token, sentence_start)
                if sentence_start and "<CODIGO>" not in masked:
                    # Sobre el token original: puede venir ya enmascarado solo en parte.
                    propagated = _propagate_name(token, fragment, match.end())
                    if propagated != token:
                        masked = propagated
                pieces.append(masked)
                sentence_start = token.endswith((".", "!", "?"))
    result = "".join(pieces)
    if len(result) > _LIMIT:
        start = result.rfind("<", 0, _LIMIT)
        if start >= 0 and any(result.startswith(m, start) and start + len(m) > _LIMIT
                              for m in _MARKERS):
            return result[:start]
    return result[:_LIMIT]
