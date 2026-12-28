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
    if any(offers.get(g) is None for g in HYBRID):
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
    first certificate that the server sent.
    """
    chain = (result or {}).get("chain") or ()
    if not chain or not isinstance(chain[0], dict) or not _name_of(chain[0]):
        return UNKNOWN
    leaf = chain[0]
    key, sig = leaf.get("key_alg"), leaf.get("sig_alg")
    if is_pq_key(key) and is_pq_signature(sig):
        return "post-quantum ({})".format(key)
    # A post-quantum key under a classical signature (or the other way
    # round) is named by its classical part
    named = sig if is_pq_key(key) else key or sig
    return "classical ({})".format(named)


def years():
    """`(deprecated_year, disallowed_year)` of `[pqc]` in crypto.conf."""
    from mast.crypto.rules import settings
    found = settings()
    return (found.get("pqc", "deprecated_year"),
            found.get("pqc", "disallowed_year"))


def _dates(first, last):
    return "deprecated after {}, disallowed after {}".format(first, last)


def finite_field(result):
    """Whether the key exchange that the server and a default client
    agreed is finite-field DH: the group is `ffdhe2048` to `ffdhe8192`,
    or the cipher suite of TLS 1.2 is a DHE one (not ECDHE). Table 4 of
    NIST IR 8547 gives it the dates of ECDH."""
    group = ((result or {}).get("group") or "").lower()
    cipher = ((result or {}).get("cipher") or "").upper().replace("_", "-")
    if group.startswith("ffdhe"):
        return True
    return any(part in ("DHE", "EDH") for part in cipher.split("-")) \
        and "ECDHE" not in cipher.split("-")


def transition_of(result, deprecated=2030, disallowed=2035):
    """
    _function_: `mast.crypto.pqc_label.transition_of(result,
    deprecated=2030, disallowed=2035)`

    The NIST IR 8547 dates of a probe result: `(key exchange, certificate
    key, certificate signature)`, each a text or "" if no date applies or
    it is not known. Finite-field DH (`finite_field`) always has the dates. A port that accepts a hybrid or ML-KEM group has no
    date for its key exchange, as it has a post-quantum component
    (Table 5); a key or signature that is ML-DSA or SLH-DSA has none
    either.
    """
    result = result or {}
    exchange = {CLASSICAL_ONLY: _dates(deprecated, disallowed),
                HYBRID_KEX: "none (has ML-KEM; classical groups too)",
                ML_KEM_ONLY: "none (ML-KEM)"}.get(key_exchange_of(result), "")
    if finite_field(result):
        # Finite-field DH was agreed: classical, with the dates of ECDH
        # (Table 4), whatever else the port accepts or the checks showed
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
