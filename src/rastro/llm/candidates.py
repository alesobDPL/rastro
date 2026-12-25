from rastro.detection.normalize import normalize_name
from rastro.models import Column, Detector, Status, Table


def _with_plurals(words: set[str]) -> frozenset[str]:
    return frozenset(w + suffix for w in words for suffix in ("", "s", "es"))


# Los tokens cortos se comparan enteros (no por subcadena): "spin" o "hashtag" no son credenciales.
_CREDENTIAL_WORDS = _with_plurals({
    "password", "passwd", "pwd", "passphrase", "contrasena", "secret", "secreto", "hash", "salt",
    "pin", "cvv", "cvc", "otp", "apikey",
})
_CREDENTIAL_SUBSTRINGS = ("password", "passwd", "contrasena")
_KEY_PREFIXES = frozenset({"api", "private", "secret", "access", "encryption"})
_KEY_WORDS = frozenset({"key", "keys"})
_TOKEN_WORDS = frozenset({"token", "tokens"})
_TOKEN_CONTEXT = frozenset({
    "access", "refresh", "auth", "api", "session", "bearer", "reset", "csrf", "acceso", "sesion",
    "usuario",
})
_CLAVE_CONTEXT = frozenset({
    "acceso", "usuario", "secreta", "privada", "api", "sesion", "unica", "sii",
})
# PostgreSQL pasa a minúsculas los nombres sin comillas ("accessToken" queda como un solo token),
# así que las formas pegadas se enumeran y se comparan como token entero.
_TOKEN_PREFIXES = ("access", "refresh", "auth", "api", "session", "bearer", "reset", "csrf")
_WHOLE_CREDENTIAL_TOKENS = (
    frozenset({"pass", "passcode", "passcodes", "credential", "credentials"})
    | frozenset(prefix + word for prefix in _TOKEN_PREFIXES for word in _TOKEN_WORDS)
    | frozenset(prefix + word for prefix in _KEY_PREFIXES for word in _KEY_WORDS)
    | _with_plurals({
        "clientsecret", "apisecret", "appsecret", "claveacceso", "claveusuario", "clavesecreta",
        "claveprivada", "claveapi", "clavesesion", "claveunica", "clavesii", "tokenacceso",
        "tokensesion",
    })
)


def _is_credential_name(name: str) -> bool:
    tokens = normalize_name(name)
    if any(token in _CREDENTIAL_WORDS or token in _WHOLE_CREDENTIAL_TOKENS for token in tokens):
        return True
    if any(sub in token for token in tokens for sub in _CREDENTIAL_SUBSTRINGS):
        return True
    pairs = zip(tokens, tokens[1:], strict=False)
    if any(a in _KEY_PREFIXES and b in _KEY_WORDS for a, b in pairs):
        return True
    if any(token in _TOKEN_WORDS for token in tokens) and (
        tokens[-1] in _TOKEN_WORDS or any(token in _TOKEN_CONTEXT for token in tokens)
    ):
        return True
    if "clave" in tokens and (
        tokens == ["clave"] or any(token in _CLAVE_CONTEXT for token in tokens)
    ):
        return True
    return False


def select_candidates(table: Table, primary_keys: set[str]) -> list[Column]:
    candidates = []
    for column in table.columns:
        if column.dismissal is not None or _is_credential_name(column.name):
            continue
        if column.status == Status.AMBIGUOUS:
            candidates.append(column)
        elif column.status == Status.NOT_PERSONAL and not column.suppressed:
            if any(f.detector in (Detector.NAME, Detector.PATTERN) for f in column.findings):
                continue
            tokens = normalize_name(column.name)
            if column.name not in primary_keys and not (tokens and tokens[-1] in ("id", "uuid")):
                candidates.append(column)
    return candidates
