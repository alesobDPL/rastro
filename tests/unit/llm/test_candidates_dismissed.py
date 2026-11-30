from rastro.llm.candidates import select_candidates
from rastro.models import Dismissal, Table
from tests.unit.llm.test_candidates import make_column


def test_dismissed_columns_are_excluded_from_every_status():
    dismissal = Dismissal(scope="column", reason="Metadato del material")
    columns = [
        make_column("veta", "ambiguous", dismissal=dismissal),
        make_column("perfilado", "not_personal", dismissal=dismissal),
        make_column("perfil", "personal", dismissal=dismissal),
        make_column("cuarzo", "ambiguous"),
        make_column("opalo"),
    ]
    table = Table(schema="muestrario", name="rocas", estimated_rows=None, sampled_rows=0,
                  error=None, columns=columns)

    assert select_candidates(table, set()) == columns[3:]
