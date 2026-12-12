"""Extrae nombres de argumentos sin ejecutar ni conservar el código fuente."""

import keyword
import re
from dataclasses import dataclass, field
from typing import Literal, NamedTuple

from rastro.code.models import Language

ArgForm = Literal["arg", "key_arg"]
MESSAGE_CAP = 2048


@dataclass(frozen=True)
class ExtractedName:
    name: str
    context: str | None


@dataclass(frozen=True)
class ExtractedArg:
    names: tuple[ExtractedName, ...]
    whole_object: str | None


class _Token(NamedTuple):
    kind: str
    name: str | None = None


@dataclass(frozen=True)
class _String:
    delimiter: str
    interpolation: str
    key_start: int | None
    raw: bool


@dataclass
class _Field:
    groups: list[str] = field(default_factory=list)
    format_spec: bool = False


def _valid_name(text: str) -> bool:
    normalized = text.replace("$", "_").replace("-", "_")
    return (
        len(text) <= 64
        and not text.startswith("-")
        and normalized.isidentifier()
        and re.search(r"[0-9]{5,}", normalized) is None
    )


def _word_end(text: str, index: int) -> int:
    while index < len(text):
        char = text[index]
        if char != "$" and not ("_" + char).isidentifier():
            break
        index += 1
    return index


def _scan_string(text: str, index: int, string: _String) -> tuple[int, str]:
    while index < len(text):
        if text[index] == "\\":
            if string.interpolation == "{" and text.startswith(("\\{", "\\}"), index):
                index += 1
            elif string.interpolation == "{" and not string.raw and text.startswith("\\N{", index):
                end = text.find("}", index + 3)
                index = len(text) if end == -1 else end + 1
            else:
                index += 2
        elif text.startswith(string.delimiter, index):
            return index, "closed"
        elif string.interpolation == "{" and text.startswith(("{{", "}}"), index):
            index += 2
        elif string.interpolation and text.startswith(string.interpolation, index):
            return index, "field"
        else:
            index += 1
    return len(text), "end"


def _regex_end(text: str, index: int) -> int:
    in_class = False
    while index < len(text) and text[index] not in "\r\n":
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == "/" and not in_class:
            return _word_end(text, index + 1)
        if char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        index += 1
    return index


def _tokens(text: str, python: bool) -> list[_Token]:
    tokens: list[_Token] = []
    # Una pila permite leer interpolaciones anidadas sin recursión.
    frames: list[_String | _Field] = []
    groups = {"(": ")", "[": "]", "{": "}"}
    quote_chars = "'\"" if python else "'\"`"
    regex_operators = set("( [ { , : ; = ? | & ! + - * % ^ ~ < > / field_start".split())
    regex_keywords = {"case", "delete", "return", "throw", "typeof", "void", "yield"}
    number = re.compile(
        r"0(?:[xX][0-9a-fA-F_]+|[bB][01_]+|[oO][0-7_]+)"
        r"|(?:[0-9][0-9_]*(?:\.[0-9_]*)?|\.[0-9][0-9_]*)(?:[eE][+-]?[0-9_]*)?"
    )
    index = 0
    while index < len(text):
        frame = frames[-1] if frames else None
        char = text[index]
        if isinstance(frame, _String):
            index, event = _scan_string(text, index, frame)
            if event == "field":
                tokens.append(_Token("field_start"))
                frames.append(_Field())
                index += len(frame.interpolation)
            elif event == "closed":
                name = text[frame.key_start : index] if frame.key_start is not None else ""
                tokens.append(_Token("string", name) if _valid_name(name) else _Token("literal"))
                frames.pop()
                index += len(frame.delimiter)
            continue
        if isinstance(frame, _Field) and not frame.groups:
            if char == "}":
                tokens.append(_Token("field_end"))
                frames.pop()
                index += 1
                continue
            if frame.format_spec:
                if char == "{":
                    tokens.append(_Token("field_start"))
                    frames.append(_Field())
                index += 1
                continue
            if python and char == ":":
                frame.format_spec = True
                index += 1
                continue
            if python and char == "!" and not text.startswith("!=", index):
                index += 1
                while index < len(text) and text[index] not in ":}":
                    index += 1
                continue
        if char.isspace():
            index += 1
            continue
        if (python and char == "#") or (not python and text.startswith("//", index)):
            end = text.find("\n", index)
            index = len(text) if end == -1 else end + 1
            continue
        if not python and text.startswith("/*", index):
            end = text.find("*/", index + 2)
            index = len(text) if end == -1 else end + 2
            continue
        prefix = ""
        if char == "$" or char.isidentifier():
            end = _word_end(text, index + 1)
            word = text[index:end]
            if python and end < len(text) and text[end] in quote_chars:
                if len(word) <= 2 and word.lower() in {"f", "r", "b", "u", "fr", "rf", "br", "rb"}:
                    prefix = word.lower()
                    index = end
                    char = text[index]
            if not prefix:
                tokens.append(_Token("name", word))
                index = end
                continue
        if char in quote_chars:
            delimiter = char
            if python and text.startswith(char * 3, index):
                delimiter = char * 3
            interpolation = "{" if "f" in prefix else "${" if char == "`" else ""
            index += len(delimiter)
            key_start = None if interpolation or "b" in prefix else index
            frames.append(_String(delimiter, interpolation, key_start, "r" in prefix))
            continue
        numeric = number.match(text, index)
        if numeric is not None:
            tokens.append(_Token("literal"))
            index = _word_end(text, numeric.end())
            continue
        if (
            not python
            and char == "/"
            and (
                not tokens
                or tokens[-1].kind in regex_operators
                or (tokens[-1].kind == "name" and tokens[-1].name in regex_keywords)
            )
        ):
            tokens.append(_Token("literal"))
            index = _regex_end(text, index + 1)
            continue
        if isinstance(frame, _Field):
            if char in groups:
                frame.groups.append(groups[char])
            elif frame.groups and char == frame.groups[-1]:
                frame.groups.pop()
        if text.startswith("...", index):
            char = "..."
        elif text.startswith("?.", index):
            char = "?."
        elif not python and text.startswith(("++", "--"), index):
            char *= 2
        tokens.append(_Token(char))
        index += len(char)
    return tokens


def _member(tokens: list[_Token], index: int) -> tuple[int, str | None] | None:
    """Lee un acceso estático, incluyendo claves que luego se descartan."""
    if tokens[index].kind in {".", "?."} and tokens[index + 1].kind == "name":
        return index + 2, tokens[index + 1].name
    if tokens[index].kind == "?.":
        index += 1
    if (
        tokens[index].kind == "["
        and tokens[index + 1].kind in {"string", "literal"}
        and tokens[index + 2].kind == "]"
    ):
        return index + 3, tokens[index + 1].name
    return None


def _names(tokens: list[_Token], python: bool) -> tuple[ExtractedName, ...]:
    names: list[ExtractedName] = []
    groups: list[str] = []
    closing = {"(": ")", "[": "]", "{": "}", "field_start": "field_end"}
    stop = len(tokens)
    # Los accesos estáticos miran hasta tres tokens por delante.
    tokens.extend([_Token("")] * 3)
    index = 0
    while index < stop:
        token = tokens[index]
        previous = tokens[index - 1].kind
        index += 1
        if token.kind in closing:
            groups.append(closing[token.kind])
        elif groups and token.kind == groups[-1]:
            groups.pop()
        if token.kind not in {"name", "string", "literal"} or previous in {".", "?."}:
            continue
        python_keyword = python and token.kind == "name" and keyword.iskeyword(token.name)
        if (
            groups
            and groups[-1] == "}"
            and previous in {"{", ","}
            and tokens[index].kind == ":"
            and token.name is not None
            and not python_keyword
            and _valid_name(token.name)
        ):
            names.append(ExtractedName(token.name, None))
            continue
        name = token.name if token.kind == "name" else None
        if python_keyword or (not python and name in {"true", "false", "null", "undefined"}):
            name = None
        context = None
        while (member := _member(tokens, index)) is not None:
            index, previous_name = member
            context, name = name, previous_name
        is_call = tokens[index].kind == "(" or (
            tokens[index].kind == "?." and tokens[index + 1].kind == "("
        )
        if not is_call and name is not None and _valid_name(name):
            names.append(ExtractedName(name, context if context and _valid_name(context) else None))
    return tuple(names)


def extract_arg(text: str, language: Language) -> ExtractedArg:
    """Devuelve los nombres reconocibles de un argumento, incluso si está truncado."""
    stripped = text.strip()
    python = language == Language.PYTHON
    names = _names(_tokens(stripped.replace("\r\n", "\n"), python), python)
    whole_object = None
    if stripped in {"req.body", "request.json", "request.data", "request.POST", "request.form"}:
        whole_object = stripped
    elif names == (ExtractedName(stripped, None),):
        whole_object = stripped
    return ExtractedArg(names, whole_object)


def extract_message(message: str, form: ArgForm, language: Language) -> ExtractedArg | None:
    """Interpreta un mensaje de Semgrep hasta el límite de caracteres de T7."""
    text = message[:MESSAGE_CAP]
    key = ""
    if form == "key_arg":
        key, separator, text = text.partition("|")
        if not separator or (key not in {"", "$K"} and not _valid_name(key)):
            return None
    extracted = extract_arg(text, language)
    if key not in {"", "$K"}:
        return ExtractedArg((ExtractedName(key, None), *extracted.names), None)
    return extracted if extracted.names or extracted.whole_object else None
