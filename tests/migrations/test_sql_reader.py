from dataclasses import asdict
from json import dumps

import pytest

from rastro.migrations.models import ColumnOperation, Dialect, UnrecognizedKind
from rastro.migrations.records import ExtractedColumn, ReadResult, UnrecognizedStatement
from rastro.migrations.sql_reader import read_sql

PG = Dialect.POSTGRES
MY = Dialect.MYSQL
CREATE = ColumnOperation.CREATE_TABLE
ADD = ColumnOperation.ADD_COLUMN
RENAME = ColumnOperation.RENAME_COLUMN
UNPARSED = UnrecognizedKind.UNPARSED


@pytest.mark.parametrize(
    ('dialect', 'sql', 'expected'),
    [
        pytest.param(
            PG,
            'CREATE TABLE clinica.mascotas (id uuid PRIMARY KEY,\n'
            '  diagnostico_mascota TEXT NOT NULL);',
            ReadResult(1, (
                ExtractedColumn(1, 'clinica', 'mascotas', 'id', 'uuid', False, CREATE),
                ExtractedColumn(
                    2, 'clinica', 'mascotas', 'diagnostico_mascota', 'text', True, CREATE
                ),
            ), ()),
            id='create',
        ),
        pytest.param(
            PG,
            'CREATE TABLE IF NOT EXISTS "Pacientes" ("Nombre" varchar(80), '
            'CONSTRAINT pk PRIMARY KEY (id), UNIQUE (x), CHECK (a > 0));',
            ReadResult(1, (
                ExtractedColumn(1, 'public', 'Pacientes', 'Nombre', 'varchar(80)', True, CREATE),
            ), ()),
            id='quoted-and-constraints',
        ),
        pytest.param(
            PG, 'create temp table t (email citext);',
            ReadResult(1, (
                ExtractedColumn(1, 'public', 't', 'email', 'citext', True, CREATE),
            ), ()),
            id='temporary',
        ),
        pytest.param(
            PG,
            'ALTER TABLE IF EXISTS ONLY S.T\n ADD COLUMN IF NOT EXISTS Telefono TEXT, '
            'ADD CONSTRAINT c UNIQUE (x),\n RENAME COLUMN a TO Correo;',
            ReadResult(1, (
                ExtractedColumn(2, 's', 't', 'telefono', 'text', True, ADD),
                ExtractedColumn(3, 's', 't', 'correo', None, False, RENAME),
            ), ()),
            id='alter',
        ),
        pytest.param(
            PG, 'ALTER TABLE t RENAME TO t2;', ReadResult(1, (), ()), id='rename-table',
        ),
        pytest.param(
            MY, 'ALTER TABLE t CHANGE COLUMN a dni varchar(9);',
            ReadResult(1, (
                ExtractedColumn(1, 'public', 't', 'dni', 'varchar(9)', True, RENAME),
            ), ()),
            id='change-column',
        ),
        pytest.param(
            MY,
            "CREATE TABLE `cli`.`p` (`email` varchar(100) CHARACTER SET utf8mb4, "
            "estado enum('a','b') DEFAULT 'a');",
            ReadResult(1, (
                ExtractedColumn(1, 'cli', 'p', 'email', 'varchar(100)', True, CREATE),
                ExtractedColumn(1, 'cli', 'p', 'estado', 'enum(…)', True, CREATE),
            ), ()),
            id='enum-and-character-set',
        ),
        pytest.param(
            PG,
            '-- comentario\nCREATE TABLE a AS SELECT 1;\nCREATE TABLE b (LIKE a);\n'
            'CREATE TABLE c PARTITION OF a FOR VALUES IN (1);',
            ReadResult(3, (), (
                UnrecognizedStatement(2, UnrecognizedKind.CREATE_AS),
                UnrecognizedStatement(3, UnrecognizedKind.CREATE_LIKE),
                UnrecognizedStatement(4, UnrecognizedKind.PARTITION_OF),
            )),
            id='unrecognized-kinds',
        ),
        pytest.param(
            MY,
            '# comentario\r\n  DELIMITER //\r\nCREATE PROCEDURE p() BEGIN\r\n'
            "CREATE TABLE z (secreto text); SELECT 'sin cerrar\r\n"
            'END //\r\n DeLiMiTeR ; \r\nCREATE TABLE t (x int);',
            ReadResult(2, (
                ExtractedColumn(7, 'public', 't', 'x', 'int', False, CREATE),
            ), (UnrecognizedStatement(2, UnrecognizedKind.DELIMITER),)),
            id='delimiter',
        ),
        pytest.param(
            MY, 'DELIMITER //\nCREATE TABLE z (secreto text);',
            ReadResult(1, (), (UnrecognizedStatement(1, UnrecognizedKind.DELIMITER),)),
            id='delimiter-to-eof',
        ),
        pytest.param(
            PG, "INSERT INTO t VALUES ('x; CREATE TABLE z (secreto text)');",
            ReadResult(1, (), ()), id='insert-postgres',
        ),
        pytest.param(
            PG, 'DO $$ BEGIN CREATE TABLE z (secreto text); END $$;',
            ReadResult(1, (), ()), id='empty-dollar-tag',
        ),
        pytest.param(
            MY, r"INSERT INTO t VALUES ('it\'s; CREATE TABLE z (secreto text)');",
            ReadResult(1, (), ()), id='insert-mysql',
        ),
        pytest.param(
            PG, f"CREATE TABLE t (x {'a' * 80});",
            ReadResult(1, (
                ExtractedColumn(1, 'public', 't', 'x', 'a' * 63 + '…', False, CREATE),
            ), ()), id='type-limit',
        ),
    ],
)
def test_t4_cases(dialect, sql, expected):
    assert read_sql(sql, dialect=dialect, default_schema='public') == expected


@pytest.mark.parametrize('dialect', [PG, MY])
@pytest.mark.parametrize(
    'sql',
    [
        'CREATE TABLE a.b.c (x int);',
        f"CREATE TABLE {'a' * 129} (x int);",
        'CREATE TABLE "a\u0007b" (x int);',
        'CREATE TABLE "" (x int);',
        'CREATE TABLE t (ok text, "a\u0085b" int);',
        'CREATE TABLE t (x int;',
        'ALTER TABLE t ADD COLUMN;',
        'ALTER TABLE t ADD x text, ADD COLUMN;',
        'ALTER TABLE t ADD x text CHECK ((x);',
        'ALTER TABLE t RENAME COLUMN x TO "a\u0000b";',
    ],
)
def test_invalid_structure_is_unparsed(dialect, sql):
    result = read_sql('-- comentario\n' + sql, dialect=dialect, default_schema='custom')
    assert result == ReadResult(1, (), (UnrecognizedStatement(2, UNPARSED),))


@pytest.mark.parametrize('dialect', [PG, MY])
def test_only_comments_and_empty_statements(dialect):
    assert read_sql(
        '; /* CREATE TABLE z (x text); */ ; -- ;', dialect=dialect, default_schema='public'
    ) == ReadResult(0, (), ())


@pytest.mark.parametrize(
    ('dialect', 'sql', 'column'),
    [
        (PG, '/* afuera /* adentro */ ;\n fin */\nCREATE TABLE T ("A"";B" TEXT);', 'A";B'),
        (PG, r"SELECT E'it\'s; CREATE TABLE Z (x text)';" '\n\nCREATE TABLE T (X text)', 'x'),
        (PG, 'SELECT $1, $tag_1$a\n; $other$ $tag_1$;\nCREATE TABLE T (X text)', 'x'),
        (PG, "SELECT 'a''; CREATE TABLE Z (x text)';\n\nCREATE TABLE T (X text);", 'x'),
        (MY, '# ; CREATE TABLE z (x int);\n\nCREATE TABLE T (`A``;B` text)', 'A`;B'),
        (MY, r'SELECT "a\"; CREATE TABLE Z (x text)";' '\n\nCREATE TABLE T (X text);', 'x'),
        (MY, '/* /* */\n\nCREATE TABLE T (X text)', 'x'),
    ],
)
def test_lexical_regions(dialect, sql, column):
    result = read_sql(sql, dialect=dialect, default_schema='custom')
    statements = 1 if sql.startswith(('#', '/*')) else 2
    assert result == ReadResult(statements, (
        ExtractedColumn(3, 'custom', 't', column, 'text', True, CREATE),
    ), ())


@pytest.mark.parametrize('dialect', [PG, MY])
@pytest.mark.parametrize('ending', ["'", '/*', '"'])
def test_unterminated_region_stops_at_eof(dialect, ending):
    sql = f'; SELECT 1;\n\nCREATE TABLE t (x text DEFAULT {ending};\nCREATE TABLE z (x text);'
    assert read_sql(sql, dialect=dialect, default_schema='public') == ReadResult(
        2, (), (UnrecognizedStatement(3, UNPARSED),)
    )
    sql = f'INSERT INTO z VALUES ({ending};\nCREATE TABLE z (x text);'
    assert read_sql(sql, dialect=dialect, default_schema='public') == ReadResult(1, (), ())


def test_unterminated_dollar_quote_stops_at_eof():
    sql = 'ALTER TABLE t ADD x text DEFAULT $tag$;\nCREATE TABLE z (x text);'
    assert read_sql(sql, dialect=PG, default_schema='public') == ReadResult(
        1, (), (UnrecognizedStatement(1, UNPARSED),)
    )


@pytest.mark.parametrize('dialect', [PG, MY])
def test_mixed_like_and_typeless_columns(dialect):
    sql = 'CREATE UNLOGGED TABLE t (LIKE u,\n x, "LIKE" CHARACTER VARYING (20)[]);'
    assert read_sql(sql, dialect=dialect, default_schema='public') == ReadResult(1, (
        ExtractedColumn(2, 'public', 't', 'x', None, False, CREATE),
        ExtractedColumn(2, 'public', 't', 'LIKE', 'character varying(20)[]', True, CREATE),
    ), (UnrecognizedStatement(1, UnrecognizedKind.CREATE_LIKE),))


def test_mysql_create_like_without_parentheses():
    assert read_sql('CREATE TABLE t LIKE u;', dialect=MY, default_schema='public') == ReadResult(
        1, (), (UnrecognizedStatement(1, UnrecognizedKind.CREATE_LIKE),)
    )


def test_mysql_delimiter_word_inside_a_definition():
    sql = 'CREATE TABLE t (\n delimiter decimal(10, 2)\n);'
    assert read_sql(sql, dialect=MY, default_schema='public') == ReadResult(1, (
        ExtractedColumn(2, 'public', 't', 'delimiter', 'decimal(10,2)', False, CREATE),
    ), ())


@pytest.mark.parametrize('dialect', [PG, MY])
def test_alter_supported_and_ignored_actions(dialect):
    sql = (
        'ALTER TABLE t OWNER TO u, MODIFY x text, RENAME CONSTRAINT a TO b, '
        'ADD PRIMARY KEY (x), ADD FOREIGN KEY (x) REFERENCES u (x), ADD UNIQUE (x), '
        'ADD CHECK (x > 0), ADD INDEX (x), ADD KEY (x), ADD FULLTEXT (x), ADD SPATIAL (x), '
        'ADD COLUMN x TEXT AFTER y,\n RENAME x TO Y;'
    )
    assert read_sql(sql, dialect=dialect, default_schema='public') == ReadResult(1, (
        ExtractedColumn(1, 'public', 't', 'x', 'text', True, ADD),
        ExtractedColumn(2, 'public', 't', 'y', None, False, RENAME),
    ), ())


@pytest.mark.parametrize('dialect', [PG, MY])
def test_literal_sentinels(dialect, capsys):
    dollar_or_mysql_string = (
        '$safe$CENTINELA_6; CREATE TABLE z (secret text)$safe$' if dialect == PG else
        r'"$safe$CENTINELA_6; \"; CREATE TABLE z (secret text)$safe$"'
    )
    sql = (
        "INSERT INTO t VALUES ('CENTINELA_1', 789321);\n"
        "CREATE TABLE t (a text DEFAULT 'CENTINELA_2',\n"
        "  b int DEFAULT 789322 CHECK (b = 789323 AND b <> 'CENTINELA_3'),\n"
        "  c enum('CENTINELA_5', 'a') COMMENT 'CENTINELA_4',\n"
        f'  d text DEFAULT {dollar_or_mysql_string},\n'
        '  e enum("CENTINELA_7", \'a\'),\n'
        '  f text DEFAULT ARRAY[centinela_8, centinela_9],\n'
        '  g enum(789324));\n'
        "COMMENT ON COLUMN t.a IS 'CENTINELA_4';\n"
        "CREATE TABLE otro (x int DEFAULT 'CENTINELA_10; CREATE TABLE z (secret text);"
    )
    result = read_sql(sql, dialect=dialect, default_schema='public')
    output = repr(result) + dumps(asdict(result)) + ''.join(capsys.readouterr())
    assert 'CENTINELA' not in output.upper()
    assert all(str(number) not in output for number in range(789321, 789325))
    assert result.statements == 4
    assert [(col.column, col.data_type) for col in result.columns] == [
        ('a', 'text'), ('b', 'int'), ('c', 'enum(…)'), ('d', 'text'),
        ('e', 'enum(…)'), ('f', 'text'), ('g', 'enum(…)'),
    ]
    assert result.unrecognized == (UnrecognizedStatement(10, UNPARSED),)


@pytest.mark.parametrize('dialect', [PG, MY])
def test_deep_type_and_default_are_iterative(dialect):
    depth = 20_000
    sql = ('CREATE TABLE t (x varchar' + '(' * depth + "'CENTINELA'" + ')' * depth
           + ', y int DEFAULT ' + '(' * depth + '123456789' + ')' * depth + ');')
    assert read_sql(sql, dialect=dialect, default_schema='public') == ReadResult(1, (
        ExtractedColumn(1, 'public', 't', 'x', 'varchar(…)', True, CREATE),
        ExtractedColumn(1, 'public', 't', 'y', 'int', False, CREATE),
    ), ())
