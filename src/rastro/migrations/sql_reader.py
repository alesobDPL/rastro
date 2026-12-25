from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from rastro.migrations.models import ColumnOperation, Dialect, UnrecognizedKind
from rastro.migrations.records import ExtractedColumn, ReadResult, UnrecognizedStatement

_NEWLINE = re.compile(r"\r\n?|\n")
_PSQL_COMMAND = re.compile(r"[^\S\r\n]*\\")
_DELIMITER = re.compile(r"[^\S\r\n]*delimiter[^\S\r\n]+(?=\S)", re.IGNORECASE | re.ASCII)
_RESET_DELIMITER = re.compile(r"[^\S\r\n]*;[^\S\r\n]*")
_DOLLAR = re.compile(r"\$(?:[^\W\d][\w]*)?\$")
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_MYSQL_QUOTE_ESCAPE = re.compile(r'\\(.)|""', re.DOTALL)
# Comentario que MySQL o MariaDB ejecutan; los que empiezan por SET se ignoran.
_EXECUTABLE_COMMENT = re.compile(r"/\*M?!(?![0-9]*\s*[Ss][Ee][Tt](?![\w$]))")

_TABLE_MODIFIERS = {"temp", "temporary", "unlogged", "global", "local"}
_CONSTRAINTS = {
    "constraint", "primary", "foreign", "unique", "check", "exclude",
    "index", "key", "fulltext", "spatial",
}
_RENAME_OBJECTS = {"to", "as", "constraint", "index", "key"}
_ADD_NON_COLUMNS = _CONSTRAINTS | {"partition"}
_TYPE_END = {
    "not", "null", "default", "constraint", "primary", "references", "check", "unique",
    "generated", "collate", "comment", "auto_increment", "on", "as", "stored", "virtual",
    "charset", "key", "visible", "invisible", "first", "after", "using",
}
_TEXT_TYPES = (
    "text", "varchar", "character varying", "char", "character", "citext", "tinytext",
    "mediumtext", "longtext", "json", "jsonb", "enum",
)
_GROUPS = {"(": ")", "[": "]"}


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str
    line: int
    value: str = ""
    start: int = 0
    end: int = 0


def _quote_end(text: str, start: int, backslash: bool) -> int | None:
    quote = text[start]
    i = start + 1
    while i < len(text):
        char = text[i]
        if backslash and char == "\\":
            i += 2
        elif char == quote:
            if not text.startswith(quote, i + 1):
                return i + 1
            i += 2
        else:
            i += 1
    return None


def _comment_end(text: str, start: int, nested: bool) -> int | None:
    depth = 1
    i = start + 2
    while i < len(text):
        if text.startswith("*/", i):
            depth -= 1
            i += 2
            if depth == 0:
                return i
        elif nested and text.startswith("/*", i):
            depth += 1
            i += 2
        else:
            i += 1
    return None


def _after_delimiter(text: str, start: int) -> int:
    newline = _NEWLINE.search(text, start)
    while newline:
        start = newline.end()
        newline = _NEWLINE.search(text, start)
        end = newline.start() if newline else len(text)
        directive = _DELIMITER.match(text, start, end)
        if directive and _RESET_DELIMITER.fullmatch(text, directive.end(), end):
            return newline.end() if newline else len(text)
    return len(text)


def _line_breaks(text: str, start: int, end: int) -> int:
    return (text.count("\n", start, end) + text.count("\r", start, end)
            - text.count("\r\n", start, end))


def _tokens(text: str, dialect: Dialect) -> Iterator[_Token]:
    mysql = dialect == Dialect.MYSQL
    postgres = dialect == Dialect.POSTGRES
    i = 0
    line = 1
    at_boundary = True
    while i < len(text):
        char = text[i]
        end = i + 1
        token = None
        line_start = i == 0 or text[i - 1] in "\r\n"
        directive = (
            _DELIMITER.match(text, i)
            if mysql and at_boundary and line_start
            else None
        )
        if directive:
            token = _Token("delimiter", line)
            end = _after_delimiter(text, directive.end())
        elif postgres and line_start and (command := _PSQL_COMMAND.match(text, i)):
            token = _Token(";", line)
            newline = _NEWLINE.search(text, command.end())
            end = newline.end() if newline else len(text)
        elif char.isspace():
            if text.startswith("\r\n", i):
                end += 1
        elif text.startswith("--", i) or (mysql and char == "#"):
            newline = _NEWLINE.search(text, i + 1)
            end = newline.end() if newline else len(text)
        elif text.startswith("/*", i):
            end = _comment_end(text, i, nested=postgres)
            if end is None:
                yield _Token("broken", line)
                return
            if mysql and _EXECUTABLE_COMMENT.match(text, i):
                token = _Token("executable", line)
        elif char in "'\"" or (mysql and char == "`") or (
            postgres and char in "eE" and text.startswith("'", i + 1)
        ):
            escape_string = char in "eE"
            quote_pos = i + 1 if escape_string else i
            end = _quote_end(text, quote_pos, escape_string or (mysql and char != "`"))
            if end is None:
                yield _Token("broken", line)
                return
            if text[quote_pos] == "'":
                token = _Token("literal", line)
            else:
                token = _Token("quoted", line, start=quote_pos, end=end)
        elif postgres and char == "$" and (tag := _DOLLAR.match(text, i)):
            delimiter = tag[0]
            close = text.find(delimiter, tag.end())
            if close == -1:
                yield _Token("broken", line)
                return
            token = _Token("literal", line)
            end = close + len(delimiter)
        elif char.isalpha() or char == "_":
            while end < len(text) and (text[end].isalnum() or text[end] in "_$"):
                end += 1
            token = _Token("word", line, text[i:end].lower())
        elif number := _NUMBER.match(text, i):
            end = number.end()
            token = _Token("number", line, start=i, end=end)
        else:
            token = _Token(char if char in ";.,()[]" else "other", line)
        if token is not None:
            yield token
            # Un comentario no cambia dónde puede ir una directiva DELIMITER.
            if token.kind != "executable":
                at_boundary = token.kind in {";", "delimiter"}
        line += _line_breaks(text, i, end)
        i = end


def _statements(text: str, dialect: Dialect) -> Iterator[tuple[list[_Token], bool, int | None]]:
    """Agrupa los tokens; el último valor es la línea del primer comentario ejecutable."""
    tokens: list[_Token] = []
    executable: int | None = None
    for token in _tokens(text, dialect):
        if token.kind in {";", "delimiter"}:
            if tokens or executable is not None:
                yield tokens, True, executable
                tokens, executable = [], None
            if token.kind == "delimiter":
                yield [token], True, None
        elif token.kind == "broken":
            yield tokens or [token], False, executable
            return
        elif token.kind == "executable":
            if executable is None:
                executable = token.line
        else:
            tokens.append(token)
    if tokens or executable is not None:
        yield tokens, True, executable


class _ParseError(Exception):
    pass


class _StatementReader:
    def __init__(self, text: str, tokens: list[_Token], dialect: Dialect, default_schema: str):
        self.text = text
        self.tokens = tokens
        self.mysql = dialect == Dialect.MYSQL
        self.default_schema = default_schema
        self.groups: dict[int, int] = {}

    def _word(self, index: int) -> str:
        if index < len(self.tokens) and self.tokens[index].kind == "word":
            return self.tokens[index].value
        return ""

    def _kind(self, index: int) -> str:
        return self.tokens[index].kind if index < len(self.tokens) else ""

    def _skip(self, index: int, *words: str) -> int:
        if all(self._word(index + offset) == word for offset, word in enumerate(words)):
            return index + len(words)
        return index

    def _identifier(self, index: int) -> str:
        if self._kind(index) == "quoted":
            token = self.tokens[index]
            quote = self.text[token.start]
            value = self.text[token.start + 1:token.end - 1]
            if self.mysql and quote == '"':
                value = _MYSQL_QUOTE_ESCAPE.sub(lambda match: match[1] or '"', value)
            else:
                value = value.replace(quote * 2, quote)
        else:
            value = self._word(index)
        if not value or len(value) > 128 or _CONTROL.search(value):
            raise _ParseError
        return value

    def _table(self, index: int) -> tuple[str, str, int]:
        first = self._identifier(index)
        if self._kind(index + 1) != ".":
            return self.default_schema, first, index + 1
        table = self._identifier(index + 2)
        if self._kind(index + 3) == ".":
            raise _ParseError
        return first, table, index + 3

    def _match_groups(self) -> None:
        stack: list[int] = []
        for i, token in enumerate(self.tokens):
            if token.kind in _GROUPS:
                stack.append(i)
            elif token.kind in {")", "]"}:
                if not stack or _GROUPS[self.tokens[stack[-1]].kind] != token.kind:
                    raise _ParseError
                self.groups[stack.pop()] = i
        if stack:
            raise _ParseError

    def _top_level(self, start: int, end: int) -> Iterator[int]:
        while start < end:
            yield start
            start = self.groups.get(start, start) + 1

    def _parts(self, start: int, end: int) -> Iterator[tuple[int, int]]:
        part = start
        for i in self._top_level(start, end):
            if self._kind(i) == ",":
                yield part, i
                part = i + 1
        if start < end:
            yield part, end

    def _type(self, start: int, end: int) -> str | None:
        if start >= end or self._kind(start) != "word":
            return None

        parts: list[str] = []
        i = start
        group_end = -1
        is_enum = self._word(start) == "enum"
        while i < end:
            token = self.tokens[i]
            if self._word(i) in _TYPE_END or self._skip(i, "character", "set") != i:
                break
            if token.kind == "(" and i > group_end:
                group_end = self.groups[i]
                # Se revisa cada grupo exterior una sola vez, también si hay anidamiento.
                if is_enum or any(
                    self._kind(j) in {"literal", "quoted"} for j in range(i + 1, group_end)
                ):
                    parts.append("(…)")
                    i = group_end + 1
                    continue
            if token.kind in {"word", "number"}:
                if parts and parts[-1] not in {"(", "[", ","}:
                    parts.append(" ")
                value = token.value if token.kind == "word" else self.text[token.start:token.end]
                parts.append(value)
            elif token.kind in {"(", ")", ",", "[", "]"}:
                parts.append(token.kind)
            else:
                break
            i += 1
        return "".join(parts) or None

    def _column(
        self, index: int, end: int, schema: str, table: str, operation: ColumnOperation,
        *, has_type: bool = True,
    ) -> ExtractedColumn:
        if index >= end:
            raise _ParseError
        name = self._identifier(index)
        data_type = self._type(index + 1, end) if has_type else None
        is_text = data_type is not None and data_type.startswith(_TEXT_TYPES)
        if data_type is not None and len(data_type) > 64:
            data_type = data_type[:63] + "…"
        return ExtractedColumn(
            self.tokens[index].line, schema, table, name, data_type, is_text, operation
        )

    def _create(
        self, index: int, schema: str, table: str,
    ) -> tuple[list[ExtractedColumn], UnrecognizedKind | None]:
        if self._word(index) == "as":
            return [], UnrecognizedKind.CREATE_AS
        if self._skip(index, "partition", "of") != index:
            return [], UnrecognizedKind.PARTITION_OF
        if self.mysql and self._word(index) == "like":
            return [], UnrecognizedKind.CREATE_LIKE
        if self._kind(index) != "(":
            raise _ParseError

        close = self.groups[index]
        if any(self._word(i) == "as" for i in self._top_level(close + 1, len(self.tokens))):
            return [], UnrecognizedKind.CREATE_AS
        columns = []
        kind = None
        for start, end in self._parts(index + 1, close):
            word = self._word(start)
            if word == "like":
                kind = UnrecognizedKind.CREATE_LIKE
            elif word not in _CONSTRAINTS:
                columns.append(
                    self._column(start, end, schema, table, ColumnOperation.CREATE_TABLE)
                )
        return columns, kind

    def _alter(
        self, index: int, schema: str, table: str,
    ) -> tuple[list[ExtractedColumn], UnrecognizedKind | None]:
        columns = []
        kind = None
        for start, end in self._parts(index, len(self.tokens)):
            if self._kind(start) != "word":
                kind = UnrecognizedKind.UNPARSED
                continue
            word = self._word(start)
            target = self._skip(start + 1, "column")
            explicit_column = target != start + 1
            if word == "add":
                if not explicit_column and self._word(target) in _ADD_NON_COLUMNS:
                    continue
                if self._word(target) == "if":
                    after_if = self._skip(target, "if", "not", "exists")
                    if after_if == target:
                        raise _ParseError
                    target = after_if
                columns.append(self._column(target, end, schema, table, ColumnOperation.ADD_COLUMN))
            elif word == "rename":
                if not explicit_column and self._word(target) in _RENAME_OBJECTS:
                    continue
                if self._word(target + 1) != "to":
                    if explicit_column:
                        raise _ParseError
                    continue
                self._identifier(target)
                columns.append(self._column(target + 2, end, schema, table,
                                            ColumnOperation.RENAME_COLUMN, has_type=False))
            elif word == "change" and self.mysql:
                self._identifier(target)
                columns.append(self._column(target + 1, end, schema, table,
                                            ColumnOperation.RENAME_COLUMN))
        return columns, kind

    def _selects_into(self) -> bool:
        depth = 0
        for i, token in enumerate(self.tokens):
            if token.kind == "(":
                depth += 1
            elif token.kind == ")":
                depth = max(depth - 1, 0)
            elif depth == 0 and self._word(i) == "into":
                if self._word(i - 1) not in {"insert", "merge"}:
                    return True
        return False

    def _creates_composite_type(self) -> bool:
        if self._word(0) != "create" or self._word(1) != "type":
            return False
        names = {"word", "quoted"}
        if self._kind(2) not in names:
            return False
        index = 3
        if self._kind(index) == "." and self._kind(index + 1) in names:
            index += 2
        return self._word(index) == "as" and self._kind(index + 1) == "("

    def _is_unread(self) -> bool:
        """SQL que puede crear columnas y cuyo contenido no se analiza."""
        first = self._word(0)
        if self.mysql:
            return first == "prepare" and self._word(2) == "from"
        return (
            first == "do"
            or (first in {"select", "with"} and self._selects_into())
            or self._creates_composite_type()
        )

    def read(self, complete: bool) -> tuple[list[ExtractedColumn], UnrecognizedKind | None]:
        if not complete:
            return [], UnrecognizedKind.UNPARSED
        if self._kind(0) == "delimiter":
            return [], UnrecognizedKind.DELIMITER
        if self._is_unread():
            return [], UnrecognizedKind.UNPARSED
        create = self._word(0) == "create"
        if not create and self._word(0) != "alter":
            return [], None
        if self._word(1) == "publication" or (not create and self._word(1) == "extension"):
            return [], None
        index = 1
        unknown_modifier = False
        while (word := self._word(index)) and word != "table":
            if word not in _TABLE_MODIFIERS:
                unknown_modifier = True
            index += 1
        if word != "table":
            return [], None
        if unknown_modifier:
            raise _ParseError

        self._match_groups()
        index += 1
        if self._word(index) == "if":
            words = ("if", "not", "exists") if create else ("if", "exists")
            after_if = self._skip(index, *words)
            if after_if == index:
                raise _ParseError
            index = after_if
        if not create:
            index = self._skip(index, "only")
        schema, table, index = self._table(index)
        if create:
            return self._create(index, schema, table)
        return self._alter(index, schema, table)


def read_sql(text: str, *, dialect: Dialect, default_schema: str) -> ReadResult:
    """Extrae las definiciones de columnas del subconjunto de SQL admitido."""
    statements = 0
    columns: list[ExtractedColumn] = []
    unrecognized: list[UnrecognizedStatement] = []
    for tokens, complete, executable in _statements(text, dialect):
        statements += 1
        try:
            extracted, kind = _StatementReader(text, tokens, dialect, default_schema).read(complete)
        except _ParseError:
            kind = UnrecognizedKind.UNPARSED
        else:
            columns.extend(extracted)
        line = tokens[0].line if tokens else executable
        if executable is not None:
            kind = kind or UnrecognizedKind.UNPARSED
            line = min(line, executable)
        if kind is not None:
            unrecognized.append(UnrecognizedStatement(line, kind))
    return ReadResult(statements, tuple(columns), tuple(unrecognized))
