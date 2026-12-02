import random
import unicodedata
from collections.abc import Iterator

import pytest

from rastro.masking import mask
from rastro.models import ValueKind


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("O+", "**"),
        ("AB+", "***"),
        ("N/A", "***"),
        ("O+ Rh", "** **"),
        ("7", "#"),
        ("Q", "*"),
        ("12", "##"),
        ("Juan P.", "J*** *."),
        ("J. Pérez", "*. P****"),
        ("paciente con diabetes", "p******* c** d*******"),
        ("½ taza de", "# t*** d*"),
        ("Ju\u200ban Soto", "J**** S***"),
        ("----------", "**********"),
        ("+-*/+", "*****"),
        ("#####", "*****"),
        ("", ""),
        ("   ", "   "),
        ("*****", "*****"),
        ("x,y", "***"),
        ("S.A.", "****"),
        ("a b c", "* * *"),
        ("Ñuñoa Peñalolén", "Ñ**** P********"),
        ("\u202eabcdef", "*******"),
    ],
)
def test_mask_generic_examples(value: str, expected: str) -> None:
    assert mask(value, ValueKind.GENERIC) == expected


@pytest.mark.parametrize(
    ("value", "kind", "expected"),
    [
        ("O+", ValueKind.RUT, "**"),
        ("12345@x.cl", ValueKind.EMAIL, "#####@*.c*"),
        ("1@23.io", ValueKind.EMAIL, "*@##.i*"),
        ("12.345.678-5", ValueKind.EMAIL, "##.###.###-#"),
    ],
)
def test_mask_generic_fallback(value: str, kind: ValueKind, expected: str) -> None:
    assert mask(value, kind) == expected


def _generic_values() -> Iterator[str]:
    yield from map(chr, range(0x110000))

    generator = random.Random(40)
    printable_ascii = "".join(map(chr, range(32, 127)))
    alphabet = printable_ascii + "áéíóúñÑ٠٩Ⅻ½一\u0301\u200b\u202e\x00\t\u00a0"
    for length in range(10):
        for _ in range(10_000):
            yield "".join(generator.choices(alphabet, k=length))

    yield from (
        "",
        "   ",
        "\t\n",
        "*",
        "* *",
        "*****",
        "#",
        "#####",
        "**#**",
        "e\u0301",
        "\x00\x01\x02\x03\x04",
        "一二三四五六",
        "♂",
        "+",
    )


def _is_letter(char: str) -> bool:
    return (
        not char.isspace()
        and not char.isnumeric()
        and (char.isalpha() or unicodedata.category(char)[0] in "MC")
    )


def _assert_guarantees(value: str, masked: str) -> None:
    assert len(masked) == len(value), repr(value)
    for index, (original, output) in enumerate(zip(value, masked, strict=True)):
        if original.isspace():
            assert output == original, repr(value)
            continue

        assert not output.isnumeric() and unicodedata.category(output)[0] not in "MC", repr(value)
        assert output in ("*", "#", original), repr(value)
        if output == original and _is_letter(original):
            assert original.isalpha(), repr(value)
            assert index == 0 or not _is_letter(value[index - 1]), repr(value)
            assert index + 1 < len(value) and _is_letter(value[index + 1]), repr(value)


def test_mask_generic_guarantees() -> None:
    for value in _generic_values():
        _assert_guarantees(value, mask(value, ValueKind.GENERIC))


def test_mask_generic_changes_values_with_non_mask_characters() -> None:
    for value in _generic_values():
        only_stars_and_spaces = all(char == "*" or char.isspace() for char in value)
        assert (mask(value, ValueKind.GENERIC) == value) == only_stars_and_spaces, repr(value)
