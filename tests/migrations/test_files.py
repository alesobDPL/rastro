import os
import subprocess

import pytest

from rastro.migrations.files import PathError, collect_files, matches_include, parse_files_from
from rastro.migrations.models import FileStatus, MigrationFile
from rastro.migrations.records import CollectedFile


@pytest.fixture
def collect(tmp_path):
    def collect_and_check_contract(paths, include=("**/*.sql",), **limits):
        files = collect_files(paths, root=tmp_path, include=include, **limits)
        for file in files:
            MigrationFile(
                path=file.path, status=file.status, statements=0, unrecognized=[]
            ).model_dump_json()
            assert (file.text is not None) == (file.status == FileStatus.ANALYZED)
        return files

    return collect_and_check_contract


def _unexpected_access(*args, **kwargs):
    pytest.fail("La ruta no debe consultarse en el disco.")


@pytest.mark.parametrize(
    "path",
    [
        ".",
        "",
        "./",
        ".//.",
        "/x.sql",
        r"\x.sql",
        r"\\srv\x.sql",
        r"C:\x.sql",
        "C:x.sql",
        "c:/x.sql",
        "./C:x.sql",
        "../x.sql",
        "a/../b.sql",
        r"a\..\b.sql",
    ],
)
def test_invalid_path_is_rejected_before_filtering_or_disk_access(collect, monkeypatch, path):
    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", _unexpected_access)
        patch.setattr(os, "open", _unexpected_access)
        with pytest.raises(PathError) as exc_info:
            collect(["ok.sql", path], include=["ok.sql"])

    message = "Ruta no válida: usa rutas relativas dentro del directorio actual."
    assert str(exc_info.value) == message


def test_canonical_paths_are_filtered_deduplicated_and_sorted(tmp_path, collect):
    (tmp_path / "db").mkdir()
    (tmp_path / "a.sql").write_bytes(b"A")
    (tmp_path / "db" / "b.sql").write_bytes(b"B")
    (tmp_path / "db" / "c.txt").write_bytes(b"C")

    assert collect(["db//./b.sql", "./a.sql", "db//b.sql", "a.sql", "db/c.txt"]) == [
        CollectedFile("a.sql", FileStatus.ANALYZED, "A"),
        CollectedFile("db/b.sql", FileStatus.ANALYZED, "B"),
    ]


def test_parse_files_from_preserves_paths_and_ignores_empty_entries():
    assert parse_files_from(b"\0a.sql\0\0b c.sql\0") == ["a.sql", "b c.sql"]
    assert parse_files_from(b"./a.sql\0../b.sql\0") == ["./a.sql", "../b.sql"]
    assert parse_files_from(b"") == []


def test_files_from_decodes_with_surrogateescape(tmp_path, collect):
    (tmp_path / "ok.sql").write_bytes(b"OK")
    paths = parse_files_from(b"ok.sql\0a\xff.sql\0")

    assert paths == ["ok.sql", "a\udcff.sql"]
    assert collect(paths) == [
        CollectedFile("a\ufffd.sql", FileStatus.UNREADABLE, None),
        CollectedFile("ok.sql", FileStatus.ANALYZED, "OK"),
    ]


def test_unrepresentable_paths_are_filtered_and_sorted_before_replacement(collect, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", _unexpected_access)
        patch.setattr(os, "open", _unexpected_access)
        files = collect(
            ["\udfff.sql", "./\ud800.sql", "\ud800.sql", "\ufffd.sql"],
            include=["\ud800.sql", "\udfff.sql"],
            max_files=1,
        )

    assert files == [
        CollectedFile("\ufffd.sql", FileStatus.UNREADABLE, None),
        CollectedFile("\ufffd.sql", FileStatus.SKIPPED_LIMIT, None),
    ]


@pytest.mark.skipif(os.sep == "\\", reason="Windows usa la barra inversa como separador.")
def test_literal_backslash_does_not_open_either_file(tmp_path, collect, monkeypatch):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b.sql").write_bytes(b"NESTED")
    (tmp_path / "a\\b.sql").write_bytes(b"LITERAL")

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", _unexpected_access)
        patch.setattr(os, "open", _unexpected_access)
        files = collect([r"a\b.sql"], include=[r"a\b.sql"])

    assert files == [CollectedFile("a\ufffdb.sql", FileStatus.UNREADABLE, None)]


@pytest.mark.skipif(os.sep != "\\", reason="El separador de barra inversa es propio de Windows.")
def test_windows_backslashes_are_separators(tmp_path, collect):
    folder = tmp_path / "db" / "m"
    folder.mkdir(parents=True)
    (folder / "001.sql").write_bytes(b"CREATE")

    assert collect([r"db\m\001.sql"], include=["db/m/*.sql"]) == [
        CollectedFile("db/m/001.sql", FileStatus.ANALYZED, "CREATE"),
    ]


@pytest.mark.parametrize(
    ("path", "patterns", "expected"),
    [
        ("a.sql", ["**/*.sql"], True),
        ("db/m/001.sql", ["**/*.sql"], True),
        ("db/m/001.SQL", ["**/*.sql"], True),
        ("db/migrations/V1__x.SQL", ["**/*.sql"], True),
        ("migrations/A.Sql", ["**/*.sql"], True),
        ("x.sqlx", ["**/*.sql"], False),
        ("db/a.sql", ["db/*.sql"], True),
        ("db/a.sql", ["DB/*.sql"], True),
        ("db/m/a.sql", ["db/*.sql"], False),
        ("db/a.sql", ["db/**/*.sql"], True),
        ("db/m/a.sql", ["db/**/*.sql"], True),
        ("db/m/n/a.sql", ["db/**/**/a.sql"], True),
        ("a.sql", [], False),
        ("[a].sql", ["[a].sql"], True),
        ("a.sql", ["[a].sql"], False),
        ("a.sql", ["?.sql"], True),
        ("x/.sql", ["??.sql"], False),
        ("db/m/a.sql", ["db/**.sql"], False),
        ("a.sql", ["*.txt", "*.sql"], True),
    ],
)
def test_matches_include(path, patterns, expected):
    assert matches_include(path, patterns) is expected


def test_limit_is_applied_after_filter_and_deduplication(tmp_path, collect, monkeypatch):
    paths = [f"migration_{index:03}.sql" for index in range(501)]
    for path in paths:
        (tmp_path / path).write_bytes(b"CREATE")
    original_lstat = os.lstat

    def lstat(path, *args, **kwargs):
        assert os.path.basename(path) != paths[-1]
        return original_lstat(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", lstat)
        files = collect([*reversed(paths), "./migration_000.sql", "000.txt"])

    assert files == [
        *(CollectedFile(path, FileStatus.ANALYZED, "CREATE") for path in paths[:500]),
        CollectedFile(paths[-1], FileStatus.SKIPPED_LIMIT, None),
    ]


def test_missing_file_and_directory_are_unreadable(tmp_path, collect):
    (tmp_path / "d.sql").mkdir()

    assert collect(["d.sql/", "missing.sql", "ignored.txt"]) == [
        CollectedFile("d.sql", FileStatus.UNREADABLE, None),
        CollectedFile("missing.sql", FileStatus.UNREADABLE, None),
    ]


@pytest.mark.parametrize(
    ("data", "status", "text"),
    [
        (b"a" * 1_048_577, FileStatus.SKIPPED_TOO_LARGE, None),
        (b"\xff\xfe", FileStatus.SKIPPED_ENCODING, None),
        (b"\xef\xbb\xbfCREATE", FileStatus.ANALYZED, "CREATE"),
        (b"", FileStatus.ANALYZED, ""),
    ],
)
def test_read_content(tmp_path, collect, data, status, text):
    (tmp_path / "a.sql").write_bytes(data)

    assert collect(["a.sql"]) == [CollectedFile("a.sql", status, text)]


def test_byte_limit_counts_raw_bom_and_accepts_exact_size(tmp_path, collect):
    (tmp_path / "a.sql").write_bytes(b"\xef\xbb\xbfA")

    assert collect(["a.sql"], max_bytes=4) == [CollectedFile("a.sql", FileStatus.ANALYZED, "A")]
    assert collect(["a.sql"], max_bytes=3) == [
        CollectedFile("a.sql", FileStatus.SKIPPED_TOO_LARGE, None),
    ]


def test_open_error_is_unreadable(tmp_path, collect, monkeypatch, capsys):
    (tmp_path / "a.sql").write_bytes(b"CREATE")

    def deny_open(*args, **kwargs):
        raise PermissionError("a.sql")

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", deny_open)
        files = collect(["a.sql"])

    assert files == [CollectedFile("a.sql", FileStatus.UNREADABLE, None)]
    assert capsys.readouterr() == ("", "")


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="El sistema no ofrece O_NOFOLLOW.")
def test_open_uses_no_follow(tmp_path, collect, monkeypatch):
    (tmp_path / "a.sql").write_bytes(b"CREATE")
    original_open = os.open
    opened_flags = []

    def record_open(path, flags, *args, **kwargs):
        opened_flags.append(flags)
        return original_open(path, flags, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", record_open)
        assert collect(["a.sql"]) == [CollectedFile("a.sql", FileStatus.ANALYZED, "CREATE")]

    assert opened_flags
    assert all(flags & os.O_NOFOLLOW for flags in opened_flags)


@pytest.mark.parametrize("is_directory", [False, True])
def test_symlink_in_any_component_is_skipped(tmp_path, collect, monkeypatch, is_directory):
    (tmp_path / "target").mkdir()
    target_file = tmp_path / "target" / "a.sql"
    target_file.write_bytes(b"CREATE")
    path = "link/a.sql" if is_directory else "link.sql"
    link = tmp_path / ("link" if is_directory else path)
    try:
        os.symlink(target_file.parent if is_directory else target_file, link, is_directory)
    except OSError as exc:
        pytest.skip(f"El sistema no permite crear enlaces simbólicos ({exc.strerror}).")

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", _unexpected_access)
        files = collect([path])

    assert files == [CollectedFile(path, FileStatus.SKIPPED_SYMLINK, None)]


@pytest.mark.skipif(os.name != "nt", reason="Las uniones de directorio son propias de Windows.")
def test_windows_junction_is_skipped(tmp_path, collect, monkeypatch):
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "a.sql").write_bytes(b"CREATE")
    try:
        subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", "junction", "target"],
            cwd=tmp_path,
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("El sistema no permite crear una unión de directorio.")

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", _unexpected_access)
        files = collect(["junction/a.sql"])

    assert files == [CollectedFile("junction/a.sql", FileStatus.SKIPPED_SYMLINK, None)]
