# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
_module_: `mast.crypto.pqc_label`

What a probed port shows of post-quantum cryptography, as two fields and
the dates of NIST IR 8547 that go with them. All of it is worked out
when a probe result (`mast.crypto.probe.probe_port`) is read, and
nothing is stored, so the older results have it too.

The client offers groups, and the server accepts one or refuses all: the
fields say what the server accepts.

**Key exchange** (`key_exchange_of`), from the groups that the server
accepted in the probe:

| Value | When |
|---|---|
| `hybrid` | it accepted a hybrid group (`X25519MLKEM768`, `SecP256r1MLKEM768`, `SecP384r1MLKEM1024`) |
| `ML-KEM only` | it accepted a pure ML-KEM group (`MLKEM768`) and no hybrid group |
| `classical only` | it refused every one of them |
| `unknown` | the port did not answer, or a group check could not be made (Python before 3.15, or an OpenSSL that does not know the group) and no hybrid group was accepted |

**Certificate** (`certificate_of`), from the first certificate that the
server sent: `post-quantum (ML-DSA-65)` if the key and the signature are
ML-DSA or SLH-DSA, with the algorithm of the key; else `classical (RSA)`,
with the classical algorithm (the key's, or the signature's if the key
is the post-quantum one); `unknown` if it sent none.

**Dates** (`transition_of`): NIST IR 8547, final (October 2026). Table 2
(page 15), the quantum-vulnerable digital signature algorithms ECDSA,
EdDSA and RSA: "Deprecated after 2030", "Disallowed after 2035". Table 4
(pages 16 and 17), the quantum-vulnerable key-establishment schemes
(finite-field DH and MQV, elliptic-curve DH and MQV, RSA): "Deprecated
after 2030", "Disallowed after 2035". The years are `[pqc]
deprecated_year` and `disallowed_year` of crypto.conf. A port that
accepts a hybrid or ML-KEM group has a post-quantum component (Table 5)
but also accepts the classical groups unless the server says otherwise;
its row says so.
"""
from mast.crypto.rules.pqc import HYBRID, PURE

__all__ = ["key_exchange_of", "certificate_of", "transition_of", "years",
           "is_pq_key", "is_pq_signature", "KEY_EXCHANGES", "HYBRID_KEX",
           "ML_KEM_ONLY", "CLASSICAL_ONLY", "UNKNOWN"]

HYBRID_KEX = "hybrid"
ML_KEM_ONLY = "ML-KEM only"
CLASSICAL_ONLY = "classical only"
UNKNOWN = "unknown"
KEY_EXCHANGES = (HYBRID_KEX, ML_KEM_ONLY, CLASSICAL_ONLY, UNKNOWN)

_PQ_NAMES = ("ML-DSA", "MLDSA", "SLH-DSA", "SLHDSA")
# The OIDs of ML-DSA (2.16.840.1.101.3.4.3.17 to 19) and SLH-DSA (20 to
# 31), for a key that has no name
_NIST_SIG = "2.16.840.1.101.3.4.3."
# The classical keys and signatures of Tables 2 and 4
_CLASSICAL = ("RSA", "EC", "ECDSA", "ED25519", "ED448", "EDDSA")


def _pq_name(algorithm):
    name = (algorithm or "").upper().replace("_", "-")
    if any(name.startswith(p) for p in _PQ_NAMES):
        return True
    if name.startswith(_NIST_SIG):
        tail = name[len(_NIST_SIG):]
        return tail.isdigit() and 17 <= int(tail) <= 31
    return False


def is_pq_key(key_alg):
    """Whether `key_alg` (`mast.crypto.certificates.parse`: the name of
    the OID, or its dotted form) is an ML-DSA or SLH-DSA key."""
    return _pq_name(key_alg)


def is_pq_signature(sig_alg):
    """Whether `sig_alg` is an ML-DSA or SLH-DSA signature."""
    return _pq_name(sig_alg)


def _classical(algorithm):
    name = (algorithm or "").upper()
    return name in _CLASSICAL or name.startswith("EC") or \
        "RSA" in name or name.startswith("ED")


def key_exchange_of(result):
    """
    _function_: `mast.crypto.pqc_label.key_exchange_of(result)`

    One of `KEY_EXCHANGES` for a probe result (the `result` of
    `probe.latest_results`).
    """
    result = result or {}
    offers = result.get("offers") or {}
    reached = bool(result.get("ok")) or any(
        v is True for v in offers.values())
    if not reached:
        return UNKNOWN
    if any(offers.get(g) is True for g in HYBRID):
        return HYBRID_KEX
    # A check that was not made (None) is not a refusal: unknown, never
    # classical only. MLKEM768 is the pure group that the probe tries
    if any(offers.get(g) is None for g in HYBRID + ("MLKEM768",)):
        return UNKNOWN
    if any(offers.get(g) is True for g in PURE):
        return ML_KEM_ONLY
    return CLASSICAL_ONLY


def _name_of(cert):
    return cert.get("key_alg") or cert.get("sig_alg") or ""


def certificate_of(result):
    """
    _function_: `mast.crypto.pqc_label.certificate_of(result)`

    `post-quantum (ML-DSA-65)`, `classical (RSA)` or `unknown`, for the
    first certificate that the server sent. It is post-quantum only if
    the key and the signature both are; classical only if the key or
    the signature is a classical one that is recognized (RSA, EC,
    EdDSA). Metadata that is missing or not recognized is `unknown`,
    never classical.
    """
    chain = (result or {}).get("chain") or ()
    if not chain or not isinstance(chain[0], dict):
        return UNKNOWN
    leaf = chain[0]
    key, sig = leaf.get("key_alg"), leaf.get("sig_alg")
    if is_pq_key(key) and is_pq_signature(sig):
        return "post-quantum ({})".format(key)
    # A post-quantum key under a classical signature (or the other way
    # round) is classical, named by its classical part
    for algorithm in (key, sig):
        if algorithm and not _pq_name(algorithm) and _classical(algorithm):
            return "classical ({})".format(algorithm)
    return UNKNOWN


def years():
    """`(deprecated_year, disallowed_year)` of `[pqc]` in crypto.conf."""
    from mast.crypto.rules import settings
    found = settings()
    return (found.get("pqc", "deprecated_year"),
            found.get("pqc", "disallowed_year"))


def _dates(first, last):
    return "deprecated after {}, disallowed after {}".format(first, last)


# What a handshake can show of the key exchange that was agreed: the
# groups and the suites that NIST IR 8547 Table 4 dates (finite-field DH
# and elliptic-curve DH). A name that is not in the lists matches
# nothing: it is not guessed from its look.
FFDHE_GROUPS = ("ffdhe2048", "ffdhe3072", "ffdhe4096", "ffdhe6144",
                "ffdhe8192")
ECDHE_GROUPS = ("x25519", "x448", "secp256r1", "secp384r1", "secp521r1",
                "prime256v1", "p-256", "p-384", "p-521")


def agreed_classical(result):
    """`"FFDHE"`, `"ECDHE"` or None: the classical key exchange that the
    handshake of a default client agreed, from its group (`ffdhe2048` to
    `ffdhe8192`, or an elliptic curve of `ECDHE_GROUPS`) or, for TLS 1.2,
    from its suite (`DHE-...` or `ECDHE-...`, OpenSSL or IANA name).
    None for anything else, such as a hybrid group, no group, a
    TLS 1.3 suite alone, or an `ffdhe` name that is not in the list: it
    was not observed."""
    result = result or {}
    group = (result.get("group") or "").lower()
    if group in FFDHE_GROUPS:
        return "FFDHE"
    if group in ECDHE_GROUPS:
        return "ECDHE"
    if group:
        return None
    cipher = (result.get("cipher") or "").upper().replace("_", "-")
    parts = cipher.split("-")
    if "ECDHE" in parts:
        return "ECDHE"
    if "DHE" in parts or "EDH" in parts:
        return "FFDHE"
    return None


def finite_field(result):
    """Whether the agreed key exchange is finite-field DH
    (`agreed_classical`). Table 4 of NIST IR 8547 gives it the dates of
    ECDH."""
    return agreed_classical(result) == "FFDHE"


def transition_of(result, deprecated=2030, disallowed=2035):
    """
    _function_: `mast.crypto.pqc_label.transition_of(result,
    deprecated=2030, disallowed=2035)`

    The NIST IR 8547 dates of a probe result: `(key exchange, certificate
    key, certificate signature)`, each a text or "" if no date applies or
    it is not known. Only what was observed is dated: a negotiated
    FFDHE or ECDHE group or suite (`agreed_classical`) has the dates of
    Table 4, and so has a port whose every group check was refused (a
    measured capability). A capability that was not measured (the group
    checks need Python 3.15) stays "". A port that accepts a hybrid or
    ML-KEM group, and agreed no classical exchange, has no date, as it
    has a post-quantum component (Table 5); a key or signature that is
    ML-DSA or SLH-DSA has none either, and one that is not recognized
    is "".
    """
    result = result or {}
    exchange = {CLASSICAL_ONLY: _dates(deprecated, disallowed),
                HYBRID_KEX: "none (has ML-KEM; classical groups too)",
                ML_KEM_ONLY: "none (ML-KEM)"}.get(key_exchange_of(result), "")
    if agreed_classical(result):
        # A classical exchange was agreed: Table 4, whatever else the
        # port accepts or the checks showed
        exchange = _dates(deprecated, disallowed)
    chain = result.get("chain") or ()
    leaf = chain[0] if chain and isinstance(chain[0], dict) else {}
    found = []
    for algorithm, pq in ((leaf.get("key_alg"), is_pq_key),
                          (leaf.get("sig_alg"), is_pq_signature)):
        if not algorithm:
            found.append("")
        elif pq(algorithm):
            found.append("none ({})".format(algorithm))
        elif _classical(algorithm):
            found.append(_dates(deprecated, disallowed))
        else:
            found.append("")
    return (exchange,) + tuple(found)
