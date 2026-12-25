import csv
from pathlib import Path

import pytest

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


CREDENTIAL_NAMES = [
    # token de credencial
    "password", "PasswordHash", "client_secret", "codigo_pin", "Contraseña", "CONTRASEÑA",
    "cvv", "one_time_otp", "passwords", "user_hash", "db_salt", "passphrase", "pwd",
    "secreto", "apikey", "ApiKeys",
    # token que contiene password, passwd o contrasena
    "userpassword", "dbpasswd", "UserContraseña",
    # secuencias con key
    "api_key", "privateKey", "secret_key", "accessKey", "encryption_key", "api_keys",
    # token
    "token", "api_token", "token_acceso", "sessionToken", "reset_token", "tokens",
    "token_usuario", "csrfToken", "refresh_token", "bearer_token",
    # clave
    "clave", "Clave", "clave_acceso", "usuario_clave", "clave_secreta", "claveApi",
    "clave_sesion",
    # pass, passcode y credential como token entero
    "user_pass", "USER_PASS", "UserPass", "passcode", "passcodes", "PASSCODE",
    "aws_credential", "aws_credentials", "AwsCredentials", "CREDENTIALS",
    # prefijo y token pegados
    "accesstoken", "accesstokens", "ACCESSTOKEN", "refreshtoken", "refreshtokens",
    "authtoken", "authtokens", "apitoken", "apitokens", "sessiontoken", "SESSIONTOKEN",
    "sessiontokens", "bearertoken", "bearertokens", "resettoken", "resettokens",
    "csrftoken", "csrftokens", "user_accesstoken",
    # prefijo y key pegados
    "secretkey", "secretkeys", "SECRETKEY", "privatekey", "privatekeys", "accesskey",
    "accesskeys", "encryptionkey", "encryptionkeys", "APIKEY", "aws_secretkey",
    # secret pegado
    "clientsecret", "clientsecrets", "CLIENTSECRET", "apisecret", "apisecrets",
    "appsecret", "appsecrets",
    # formas pegadas en español
    "claveacceso", "claveaccesos", "claveusuario", "claveusuarios", "clavesecreta",
    "clavesecretas", "claveprivada", "claveprivadas", "claveapi", "claveapis",
    "clavesesion", "clavesesiones", "claveunica", "claveunicas", "CLAVEUNICA", "clavesii",
    "CLAVESII", "tokenacceso", "tokenaccesos", "tokensesion", "tokensesiones",
    # clave con unica o sii
    "clave_unica", "Clave_Única", "ClaveUnica", "clave_sii", "ClaveSII", "claves_sii",
    "clave_del_sii",
]

NOT_CREDENTIAL_NAMES = [
    "clave_campana", "token_retorno", "llave_ingreso", "credencial_entregada",
    "spin", "pinza", "hashtag", "secretaria", "asalto",
    "passport", "pasaporte", "compass", "bypass", "pasajero", "clave_producto",
    "id", "email", "tinta",
]


@pytest.mark.parametrize("name", CREDENTIAL_NAMES)
def test_credential_names_are_detected(name):
    from rastro.llm.candidates import _is_credential_name

    assert _is_credential_name(name)


@pytest.mark.parametrize("name", NOT_CREDENTIAL_NAMES)
def test_non_credential_names_are_not_detected(name):
    from rastro.llm.candidates import _is_credential_name

    assert not _is_credential_name(name)


def _table(columns):
    return Table(schema_name="atlas", name="lamina", estimated_rows=None, sampled_rows=0,
                 error=None, columns=columns)


@pytest.mark.parametrize("status", ["not_personal", "ambiguous"])
def test_credential_columns_are_never_candidates(status):
    from rastro.llm.candidates import select_candidates

    columns = [make_column(name, status) for name in CREDENTIAL_NAMES]
    assert select_candidates(_table(columns), set()) == []


def test_non_credential_columns_stay_candidates():
    from rastro.llm.candidates import select_candidates

    names = [n for n in NOT_CREDENTIAL_NAMES if n not in ("id",)]
    columns = [make_column(name) for name in names]
    assert [c.name for c in select_candidates(_table(columns), set())] == names


def test_credential_samples_never_reach_the_payload():
    from rastro.llm.candidates import select_candidates
    from rastro.llm.payload import build_requests

    sentinels = ["CENTINELA-ALFA-0001", "CENTINELA-BETA-0002"]
    columns = [make_column("password"), make_column("api_token"), make_column("tinta")]
    table = _table(columns)
    samples = {
        "password": [sentinels[0], None],
        "api_token": [sentinels[1]],
        "tinta": ["pigmento azul", "pigmento rojo"],
    }

    candidates = select_candidates(table, set())
    requests = build_requests(table, samples, candidates)
    payloads = [request.to_payload() for request in requests]

    assert [c.name for c in candidates] == ["tinta"]
    assert payloads and all(s not in p for p in payloads for s in sentinels)
    for request in requests:
        assert {"password", "api_token", "tinta"} == {c.name for c in request.columns}
        assert [c.name for c in request.candidates] == ["tinta"]
    assert all('"name":"password"' in p for p in payloads)


def test_no_dev_column_is_a_credential():
    from rastro.llm.candidates import _is_credential_name

    path = Path(__file__).parents[3] / "eval" / "dataset" / "labels.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        dev_columns = [row["column"] for row in csv.DictReader(handle) if row["split"] == "dev"]

    assert dev_columns
    assert [name for name in dev_columns if _is_credential_name(name)] == []
