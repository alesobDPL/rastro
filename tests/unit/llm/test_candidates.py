from rastro.models import Column, Finding, Suppression, Table


def make_column(name, status="not_personal", **updates):
    fields = dict(data_type="text", nullable=True, null_ratio=0.1, status=status, sensitive=False,
                  categories=[], masked_samples=[], findings=[])
    return Column(name=name, **(fields | updates))


def finding(detector):
    return Finding(category="identifier", sensitivity="medium", confidence=0.2, detector=detector,
                   rule_id="trazo", evidence="forma")


def test_candidate_selection():
    from rastro.llm.candidates import select_candidates

    suppression = Suppression(rule_id="bruma", context="tinta", detector="name")
    columns = [
        make_column("surco_id", "ambiguous", findings=[finding("pattern")]),
        make_column("capaId"), make_column("grupo_id"), make_column("grupo_uuid"),
        make_column("tinta"), make_column("pincel", findings=[finding("name")]),
        make_column("pigmento", findings=[finding("pattern")]),
        make_column("brillo", findings=[finding("llm")]),
        make_column("linea", suppressed=[suppression]), make_column("nube", "personal"),
        make_column("bruma", data_type="date", null_ratio=None), make_column("sello"),
        make_column("fluido"),
    ]
    table = Table(schema_name="atlas", name="lamina", estimated_rows=None, sampled_rows=0,
                  error=None, columns=columns)
    selected = select_candidates(table, {"sello", "surco_id"})
    assert [c.name for c in selected] == ["surco_id", "tinta", "brillo", "bruma", "fluido"]
