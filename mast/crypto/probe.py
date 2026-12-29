# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
_module_: `mast.crypto.probe`

`mast crypto probe`: connect to the TLS ports of the targets, as a peer
would, and record what they accept. It needs no credential: it logs in
to nothing, and sends nothing but TLS handshakes.

**What it probes** (`targets_of`): the ports of the listeners of the
newest snapshot of each target (those that the collector of its kind
names, `mast.plugins.Collector.ports`: for DataPower, the front side
handlers that use a server profile, the management services and the
WebGUI), the TLS endpoints of its kind at the ports of the registry
(the XML management interface of DataPower), and any `host:port` given
with `--targets`.

**What it records** for each port, in `crypto_probe_results`:

* the protocol, cipher and group that a default client negotiates, and
the certificate chain (SHA-256, subject, key);
* whether each of these offers is accepted: TLS 1.0, TLS 1.1, TLS 1.2,
TLS 1.3, each hybrid group (`X25519MLKEM768`, `SecP256r1MLKEM768`,
`SecP384r1MLKEM1024`), `MLKEM768` alone, and the classical groups alone
on TLS 1.3.

* with `ciphers` (the default of the command; `--no-ciphers` turns it
off), every cipher suite that the port accepts, for each version that
it accepts (`probe_ciphers`).

It uses the `ssl` module only, with one context for each offer. Python
3.15 can choose the groups to offer (`SSLContext.set_groups`) and read
the one negotiated (`SSLSocket.group`); on an older Python the group
checks are reported as not available, and the rest is done. If the
OpenSSL that Python links does not know a group, that check is
reported as not supported. Certificates are not checked: the probe
reports what is there, and sends no secret.

After the probe of a target, the posture rules of its newest snapshot
run again, so that `datapower.pqc-probe-mismatch` sees the new results.
"""
import ipaddress
import socket
import ssl
import sys
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from pydantic import field_validator, model_validator
from sqlalchemy import select

from mast.cli import Option, Params, Table, say
from mast.plugins import COLLECT_CRYPTO
from mast.logging import make_logger

from mast.crypto.cli import section as cli
from mast.crypto.models import CryptoAsset, CryptoEndpoint

from mast.crypto.models import CryptoProbeResult

__all__ = ["probe_port", "handshake", "targets_of", "host_of", "probe", "OFFERS", "save",
           "latest_results"]

# The offers, in order: (name, minimum and maximum version, groups)
_V = ssl.TLSVersion
OFFERS = (
    ("TLSv1.0", _V.TLSv1, None),
    ("TLSv1.1", _V.TLSv1_1, None),
    ("TLSv1.2", _V.TLSv1_2, None),
    ("TLSv1.3", _V.TLSv1_3, None),
    ("X25519MLKEM768", _V.TLSv1_3, "X25519MLKEM768"),
    ("SecP256r1MLKEM768", _V.TLSv1_3, "SecP256r1MLKEM768"),
    ("SecP384r1MLKEM1024", _V.TLSv1_3, "SecP384r1MLKEM1024"),
    ("MLKEM768", _V.TLSv1_3, "MLKEM768"),
    ("classical", _V.TLSv1_3, "X25519:P-256:P-384:X448"),
)
NO_GROUPS = "not available on this Python (needs 3.15)"
NO_OPENSSL = "not supported by this OpenSSL"
NO_SUITES = ("the TLS 1.3 suites cannot be chosen on this Python "
             "(needs 3.15: SSLContext.set_ciphersuites)")

# The suites to try on TLS 1.0 to 1.2: all that this OpenSSL has, at
# security level 0, with the ones that have no certificate (anonymous)
# or no encryption (NULL); not the pre-shared key and SRP suites, which
# a client cannot finish without a secret.
CIPHER_SPEC = "ALL:COMPLEMENTOFALL:!PSK:!SRP:@SECLEVEL=0"
# The TLS 1.3 suites. OpenSSL offers the first three by default; the two
# CCM suites are for the servers that a constrained device talks to.
SUITES_13 = ("TLS_AES_256_GCM_SHA384", "TLS_CHACHA20_POLY1305_SHA256",
             "TLS_AES_128_GCM_SHA256", "TLS_AES_128_CCM_SHA256",
             "TLS_AES_128_CCM_8_SHA256")
# Versions whose suites are probed, in order
CIPHER_VERSIONS = (("TLSv1.0", _V.TLSv1), ("TLSv1.1", _V.TLSv1_1),
                   ("TLSv1.2", _V.TLSv1_2), ("TLSv1.3", _V.TLSv1_3))


def _now():
    return datetime.now(timezone.utc)


def _context(version=None, groups=None):
    """A client context that checks nothing, for one offer. Raises
    `LookupError` (with the reason) if this Python or OpenSSL cannot
    make the offer."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    if version is not None:
        try:
            with warnings.catch_warnings():
                # TLS 1.0 and 1.1 are deprecated: offering them is the
                # point, to see whether the appliance still accepts them
                warnings.simplefilter("ignore", DeprecationWarning)
                context.minimum_version = version
                context.maximum_version = version
        except (ValueError, ssl.SSLError):
            raise LookupError(NO_OPENSSL)
        if version < _V.TLSv1_2:
            # OpenSSL 3 does not offer TLS 1.0 and 1.1 at the default
            # security level
            try:
                context.set_ciphers("ALL:@SECLEVEL=0")
            except ssl.SSLError:
                raise LookupError(NO_OPENSSL)
    if groups is not None:
        if not hasattr(context, "set_groups"):
            raise LookupError(NO_GROUPS)
        try:
            context.set_groups(groups)
        except (ValueError, ssl.SSLError):
            raise LookupError(NO_OPENSSL)
    return context


def _connect(host, port, timeout, address):
    """A TCP connection to `host:port`, or to the first of the
    addresses `address` (a list, as checked) that answers: the name is
    not resolved again, so that it cannot answer another address the
    second time (DNS rebinding)."""
    if not address:
        return socket.create_connection((host, port), timeout=timeout)
    error = None
    for one in address:
        try:
            return socket.create_connection((str(one), port), timeout=timeout)
        except OSError as exc:
            error = exc
    raise error


def _handshake(context, host, port, timeout, server_name, address=None):
    with _connect(host, port, timeout, address) as raw:
        with context.wrap_socket(raw, server_hostname=server_name) as tls:
            group = tls.group() if hasattr(tls, "group") else None
            chain = []
            if hasattr(tls, "get_unverified_chain"):
                try:
                    chain = [bytes(c) for c in tls.get_unverified_chain() or ()]
                except Exception:
                    chain = []
            if not chain:
                der = tls.getpeercert(binary_form=True)
                chain = [der] if der else []
            cipher = tls.cipher()
            return {"protocol": tls.version(),
                    "cipher": cipher[0] if cipher else None,
                    "group": group, "chain": chain}


def _error(exc):
    text = "{}: {}".format(type(exc).__name__, exc).strip()
    return text.splitlines()[0][:300]


def _certificate(der):
    from mast.crypto.certificates import parse
    try:
        parsed = parse(der)
    except Exception as exc:
        import hashlib
        return {"sha256": hashlib.sha256(der).hexdigest(),
                "error": _error(exc)}
    return {key: parsed.get(key) for key in (
        "sha256", "subject", "issuer", "key_alg", "key_bits", "curve",
        "sig_alg", "not_after", "self_signed")}


def _server_name(host):
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        return host


def handshake(host, port, server_name=None, timeout=10, address=None):
    """
    _function_: `mast.crypto.probe.handshake(host, port,
    server_name=None, timeout=10, address=None)`

    One TLS handshake of a default client that checks nothing, with the
    SNI `server_name` (default: `host` if it is not an IP address).
    `address` is a list of the addresses of `host` that were checked
    (`check_extra`, `check_endpoint`): the connection goes to one of
    them, and the name is not resolved again.
    Returns `{protocol, cipher, group, chain}`, where `chain` is the DER
    of each certificate that the server sent. Raises `OSError` or
    `ssl.SSLError`.
    """
    return _handshake(_context(), host, port, timeout,
                      server_name or _server_name(host), address)


def _can_choose_suites():
    return hasattr(ssl.SSLContext, "set_ciphersuites")


def candidate_suites(version):
    """The OpenSSL names of the cipher suites that this OpenSSL can
    offer on `version` (an `ssl.TLSVersion` from TLS 1.0 to 1.2), in its
    own order."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.set_ciphers(CIPHER_SPEC)
    # The protocol of a suite is the oldest version that has it
    oldest = {"SSLv3": 0, "TLSv1.0": 0, "TLSv1.1": 1, "TLSv1.2": 2}
    rank = {_V.TLSv1: 0, _V.TLSv1_1: 1, _V.TLSv1_2: 2}[version]
    return [c["name"] for c in context.get_ciphers()
            if oldest.get(c["protocol"], 99) <= rank]


def _suite_context(version, suites):
    """A context that offers `version` only, and `suites` only (a list
    of names)."""
    context = _context(version)
    if version == _V.TLSv1_3:
        context.set_ciphersuites(":".join(suites))
    else:
        context.set_ciphers(":".join(suites) + ":@SECLEVEL=0")
    return context


# What a server that has no suite of the list to pick says: a TLS alert
# (handshake_failure, protocol_version, insufficient_security). A closed
# connection, a reset and a timeout could be a refusal, a firewall or a
# crash: they say nothing about the suites.
_REFUSAL_ALERTS = ("HANDSHAKE_FAILURE", "PROTOCOL_VERSION",
                   "INSUFFICIENT_SECURITY")


def is_refusal(exc):
    """Whether `exc` (from a handshake) is a TLS alert of the server
    that says it has no version or suite to pick. Nothing else is: not
    an error of the local setup, not a reset or a timeout."""
    if not isinstance(exc, ssl.SSLError) or isinstance(
            exc, (ssl.SSLEOFError, ssl.SSLZeroReturnError)):
        return False
    text = str(exc).upper()
    return "ALERT" in text and any(w in text for w in _REFUSAL_ALERTS)


def is_no_cipher(exc):
    """Whether `exc` is the alert of a server that has none of the suites
    that it was offered (`handshake_failure`). The other alerts of
    `is_refusal` say that the server refuses the version, and they do not
    say that it refuses each suite that is left."""
    return is_refusal(exc) and "HANDSHAKE_FAILURE" in str(exc).upper()


def refusal_kind(exc):
    """How a handshake that the server refused failed: `alert` (a TLS
    alert of `is_refusal`), `reset` (a reset of the connection) or
    `close` (a close with no alert); None for anything else (a timeout,
    an error of the local setup, a failure to connect, a server that does
    not speak TLS)."""
    if is_refusal(exc):
        return "alert"
    if isinstance(exc, (ConnectionResetError, ConnectionAbortedError,
                        BrokenPipeError)):
        return "reset"
    if isinstance(exc, (ssl.SSLEOFError, ssl.SSLZeroReturnError)):
        return "close"
    return None


def _suites_of(accepted, unknown, candidates, handshakes, note=None,
               status=None, tried=None):
    """The result for one version. `status` is `complete` (each suite is
    in `accepted` or the server answered the list that held it with the
    alert that it has none), `refused` (the server refused the version
    or every suite, with an alert), `refused (connection closed)` (the
    same, by a reset or a close: the usual way of an old server, but
    not proof), `partial` (some suites are unknown) or `unknown` (none
    could be tried). `candidates` is the number of suites in the sweep:
    `tried` is how many of them were tried: `candidates - len(unknown)`,
    unless no sweep ran (a version refused by a reset or a close has no
    unknown suite and none tried), and only `complete` and `refused` mean
    that every candidate got a definite answer."""
    if status is None:
        if unknown:
            status = "partial" if accepted or handshakes else "unknown"
            if not accepted and len(unknown) == candidates:
                status = "unknown"
        else:
            status = "complete" if accepted else "refused"
    return {"status": status, "accepted": list(accepted),
            "unknown": list(unknown),
            "complete": status in ("complete", "refused"),
            "candidates": candidates,
            "tried": candidates - len(unknown) if tried is None else tried,
            "note": note,
            "handshakes": handshakes}


def probe_ciphers(host, port, version, timeout=10, server_name=None,
                  address=None, known=None, limit=None, deadline=None):
    """
    _function_: `mast.crypto.probe.probe_ciphers(host, port, version,
    timeout=10, server_name=None, address=None, known=None,
    limit=None, deadline=None)`

    Every cipher suite that the port accepts on `version` (an
    `ssl.TLSVersion`). The port has to accept the version: this does
    not check it. A handshake offers all the suites that are left, and
    the server picks one; the suite that it picks is accepted, and is
    taken from the list for the next handshake, until the server answers
    with an alert that it has none to pick. That is one handshake for
    each accepted suite, and one more that fails, in place of one for
    each suite that OpenSSL has (27 for TLS 1.0 and 1.1, 89 for TLS 1.2,
    with OpenSSL 3.5; not the PSK and SRP suites).

    `known` is the suite that an earlier handshake of this version
    negotiated, if any. `limit` is the most handshakes (default: one for
    each candidate and one more). `deadline` is the time
    (`time.monotonic`) after which no new handshake starts and the suites
    that are left are unknown; a handshake that has started can still
    run to `timeout`.

    Returns `{status, accepted, unknown, complete, candidates, note,
    handshakes}`: `accepted` is the suites that the server picked, in the
    order that it picked them (OpenSSL names; the IANA names for TLS
    1.3); `unknown` is the suites that could not be tried; `status` is
    `complete` (each suite is accepted or was refused by an alert),
    `refused` (a `handshake_failure` for the first list, and nothing
    accepted), `partial` or `unknown` (see `_suites_of`); `complete` is
    true for `complete` and `refused` only: every candidate got a
    definite answer. Any other alert leaves the suites that are left
    unknown. A timeout, a reset or a close
    without an alert, an error of the local setup and the deadline leave
    the suites unknown: never refused, never complete. On a Python
    without `SSLContext.set_ciphersuites`, the TLS 1.3 suites cannot be
    chosen: only `known` is accepted, and the other four are unknown.
    """
    name = server_name or _server_name(host)
    try:
        left = list(SUITES_13) if version == _V.TLSv1_3 \
            else candidate_suites(version)
    except (ssl.SSLError, ValueError, LookupError) as exc:
        # Our own setup: the suite that the version offer agreed is still
        # accepted, and nothing else is known
        return _suites_of([known] if known else [], (), 0, 0,
                          "cannot make the list of suites: " + _error(exc),
                          "partial" if known else "unknown",
                          tried=1 if known else 0)
    total = len(left)
    if version == _V.TLSv1_3 and not _can_choose_suites():
        return _suites_of([known] if known else [],
                          [s for s in left if s != known], total, 0,
                          NO_SUITES)
    limit = limit or total + 1
    accepted, handshakes = [], 0

    def partial(note):
        # What the suites that are left could not say: the suite that the
        # version offer agreed is accepted all the same
        got = accepted + ([known] if known and known not in accepted
                          else [])
        return _suites_of(got, [s for s in left if s not in got], total,
                          handshakes, note)
    while left:
        if handshakes >= limit:
            return partial("stopped after {} handshakes".format(limit))
        try:
            context = _suite_context(version, left)
        except (ssl.SSLError, ValueError, LookupError, AttributeError) \
                as exc:
            # Our own setup, not the server
            return partial("cannot offer these suites: " + _error(exc))
        # Checked after everything that can take time, right before the
        # handshake: none starts after the deadline. One that has started
        # runs to its own timeout.
        if deadline is not None and time.monotonic() >= deadline:
            return partial("the deadline for the port ended")
        handshakes += 1
        try:
            suite = _handshake(context, host, port, timeout, name,
                               address)["cipher"]
        except OSError as exc:
            # ssl.SSLError is an OSError. Only the alert that says "none
            # of these" answers for the suites that are left; another
            # alert (a version, a security level) is no answer for them
            if is_no_cipher(exc):
                if accepted:
                    return _suites_of(accepted, (), total, handshakes)
                if known:
                    # The version was accepted with the default list,
                    # and this list was not: keep what is known
                    return partial(
                        "refused the list of {} suites that it was "
                        "offered (a hello that is too large?): {}".format(
                            len(left), _error(exc)))
                return _suites_of((), (), total, handshakes,
                                  _error(exc), "refused")
            # A timeout, a reset, a close, a failure to connect, or an
            # alert that is not "no cipher"
            return partial(_error(exc))
        if suite not in left:
            # A server that picks what it was not offered
            return partial("picked {}, which was not offered".format(
                suite))
        accepted.append(suite)
        left.remove(suite)
    return _suites_of(accepted, (), total, handshakes)


DEADLINE = 120


def probe_port(host, port, timeout=10, server_name=None, address=None,
               ciphers=False, deadline=DEADLINE):
    """
    _function_: `mast.crypto.probe.probe_port(host, port,
    timeout=10, server_name=None, address=None, ciphers=False,
    deadline=120)`

    Probe one port, with the SNI `server_name` (default: `host` if it
    is not an IP address), at one of the checked addresses `address`
    (as `handshake`). Returns a dict:

    * `ok`: a default client could connect; else `error` says why.
    * `protocol`, `cipher`, `group` (None on a Python without
    `SSLSocket.group`), `chain` (the certificates, parsed).
    * `offers`: `{name: True | False | None}` for each of `OFFERS`; None
    if it could not be tried, and `notes[name]` says why.
    * `ciphers`: with `ciphers`, `{version: probe_ciphers(...)}` for
    each of TLS 1.0 to 1.3, each with its `status`: `refused` when the
    port answered the version with a TLS alert; `refused (connection
    closed)` when it reset or closed the connection (as old servers do
    to a version they do not have: `notes` says which); `unknown` when
    it could not be tried (a timeout, a failure to connect, a setup
    error, the first handshake failing); `partial` when some suites
    were not tried; `complete`. TLS 1.2 and 1.3 that an offer of the
    default suites did not get are tried again with the whole list.
    * `deadline`: the seconds after which no new handshake of this port
    starts (None: no limit). It is not a limit on the time of the
    probe: a handshake that has started runs to `timeout`. An offer that
    was not started is None, and the suites that were not tried are
    unknown.
    * `python`, `openssl`: what made the offers.
    """
    name = server_name or _server_name(host)
    found = {"ok": False, "error": None, "protocol": None, "cipher": None,
             "group": None, "chain": [], "offers": {}, "notes": {},
             "ciphers": {}, "deadline": deadline,
             "python": "{}.{}.{}".format(*sys.version_info[:3]),
             "openssl": ssl.OPENSSL_VERSION}
    end = None if not deadline else time.monotonic() + deadline
    silent = False
    try:
        context = _context()
    except (ssl.SSLError, ValueError, LookupError) as exc:
        # Our own setup, not the server: a result is still saved, with
        # nothing tried
        return _nothing_tried(found, ciphers,
                              "cannot make the TLS context: " + _error(exc))
    # Right before the first handshake starts, after the context is made
    if end is not None and time.monotonic() >= end:
        return _nothing_tried(found, ciphers,
                              DEADLINE_NOTE.format(deadline))
    try:
        first = _handshake(context, host, port, timeout, name, address)
    except ssl.SSLError as exc:
        # TLS, but not what a default client offers (TLS 1.0 only, for
        # example): the offers say more. An end of the stream or a close
        # with no alert is not that: nothing shows that the server speaks
        # TLS, until an offer is accepted
        found["error"] = _error(exc)
        first = None
        silent = refusal_kind(exc) == "close"
    except OSError as exc:
        # Nothing to talk to: no version or suite could be tried, which
        # is not the same as the port refusing them
        found["error"] = _error(exc)
        if ciphers:
            for offer, version in CIPHER_VERSIONS:
                found["ciphers"][offer] = _version_ciphers(
                    version, None, None, "the first handshake failed: "
                    + found["error"], None)
        return found
    if first is not None:
        found.update(ok=True, protocol=first["protocol"],
                     cipher=first["cipher"], group=first["group"],
                     chain=[_certificate(der) for der in first["chain"]])
    negotiated, kinds = {}, {}
    for offer, version, groups in OFFERS:
        try:
            context = _context(version, groups)
        except (LookupError, ssl.SSLError, ValueError) as exc:
            found["offers"][offer] = None
            found["notes"][offer] = str(exc)
            continue
        # Right before the handshake starts, after the context is made
        if end is not None and time.monotonic() >= end:
            found["offers"][offer] = None
            found["notes"][offer] = DEADLINE_NOTE.format(deadline)
            continue
        try:
            negotiated[offer] = _handshake(
                context, host, port, timeout, name, address)["cipher"]
            found["offers"][offer] = True
        except socket.timeout as exc:
            found["offers"][offer] = None
            found["notes"][offer] = _error(exc)
        except ConnectionRefusedError as exc:
            found["offers"][offer] = None
            found["notes"][offer] = _error(exc)
        except (OSError, ssl.SSLError) as exc:
            # Refused by the server: an alert, a reset, a close. Any
            # other failure (an unreachable network, an answer that is
            # no TLS, an error of the local setup) says nothing about the
            # offer: unknown, never refused
            kind = refusal_kind(exc)
            if kind:
                found["offers"][offer] = False
                kinds[offer] = kind
                found["notes"][offer] = "refused ({}): {}".format(
                    kind, _error(exc))
            else:
                found["offers"][offer] = None
                found["notes"][offer] = "unknown: " + _error(exc)
    if silent and not any(v is True for v in found["offers"].values()):
        # The first handshake ended with no alert, and no offer was
        # accepted: a reset or a close of an offer is not shown to be a
        # refusal by a server that speaks TLS. The offer is unknown (None,
        # not False), so it is neither refused nor accepted anywhere
        for offer in kinds:
            if kinds[offer] in ("reset", "close"):
                kinds[offer] = None
                found["offers"][offer] = None
                found["notes"][offer] = (
                    "unknown: the first handshake and this one ended with "
                    "no alert, so nothing shows that the server speaks TLS "
                    "({})".format(found["notes"][offer]))
    if ciphers:
        for offer, version in CIPHER_VERSIONS:
            found["ciphers"][offer] = _version_ciphers(
                version, found["offers"].get(offer), kinds.get(offer),
                found["notes"].get(offer),
                lambda: probe_ciphers(
                    host, port, version, timeout, name, address,
                    negotiated.get(offer), deadline=end))
    return found


def _nothing_tried(found, ciphers, note):
    """`found` for a probe that could not start (a setup error, the
    deadline): `note` is its error and the note of every offer, and every
    suite is unknown."""
    found["error"] = note
    for offer, _, _ in OFFERS:
        found["offers"][offer] = None
        found["notes"][offer] = note
    if ciphers:
        for offer, version in CIPHER_VERSIONS:
            found["ciphers"][offer] = _version_ciphers(
                version, None, None, note, None)
    return found


DEADLINE_NOTE = ("not tried: the deadline of {} seconds for the port "
                 "had ended, so no new handshake started")


def _version_ciphers(version, accepted, kind, note, probe):
    """The suites of one `version`, from whether the port accepts it
    (`accepted`: True, False or None for not tried), `kind` (how a
    refusal failed: `refusal_kind`), the `note` of the offer and
    `probe()` (the sweep). A refusal by an alert is a refusal; by a reset
    or a close it is one too (that is how many servers refuse a version
    that they do not have), and the status says so. Anything else,
    and a version that was not tried, is unknown. The offer of TLS 1.2
    and 1.3 has the default suites only, so an alert to it is not an
    answer for the others: they are swept with the whole list, and TLS
    1.3 stays unknown on a Python that cannot choose its suites."""
    candidates = _candidates(version)
    unknown = _suites_of((), candidates, len(candidates), 0,
                         note or "the version could not be tried",
                         "unknown")
    if accepted:
        return probe()
    if version == _V.TLSv1_3 and not _can_choose_suites():
        # The offer had the default suites only: a server that has only
        # another one (TLS_AES_128_CCM_SHA256) would have refused it,
        # and this Python cannot try the others
        unknown["note"] = "{}; {}".format(unknown["note"], NO_SUITES)
        return unknown
    if accepted is False and kind == "alert":
        if version not in (_V.TLSv1_2, _V.TLSv1_3):
            return _suites_of((), (), len(candidates), 0, note, "refused")
        return probe()
    if accepted is False and kind in ("reset", "close"):
        # No sweep ran: the server did not answer for any suite, so none
        # counts as tried
        return _suites_of((), (), len(candidates), 0, note,
                          "refused (connection closed)", tried=0)
    return unknown


def _candidates(version):
    """The suites that a sweep of `version` would try, or [] if this
    OpenSSL cannot list them."""
    try:
        return list(SUITES_13) if version == _V.TLSv1_3 \
            else candidate_suites(version)
    except (ssl.SSLError, ValueError, LookupError):
        return []


# What to probe
# =============

def targets_of(target, snapshot_id=None):
    """
    _function_: `mast.crypto.probe.targets_of(target, snapshot_id=None)`

    The ports to probe for one registered target (a
    `mast.registry.Target`), and the snapshot that they come from:
    `([(host, port, what)], snapshot_id)`, where `what` says what the
    port is (`kind` is `listener`, with the `domain`, `class` and `name`
    of the asset, or `management`), and may have the `server_name` to
    send (SNI). A port is probed once for each SNI name, with the first
    `what` given for it.

    The listeners come from the snapshot `snapshot_id` (the newest that
    worked if None; there may be none): those that the collector of the
    target's kind names (`mast.plugins.Collector.ports`), or else each
    endpoint of a listener with a TLS server. Then every TLS endpoint of
    the target and of each entry of its extensions, at its own port
    (`mast.trust.port_of`).
    """
    from mast.jobs import db
    from mast.trust import port_of

    from .inventory import collector_of
    from .posture import latest_snapshots
    if snapshot_id is None:
        with db.session(write=False) as session:
            snapshot_id = latest_snapshots(session, [target.id]).get(
                target.id)
    found = {}
    collector = collector_of(target)
    if collector is not None and collector[1].ports:
        from mast import roots
        listed = roots.load(collector[1].ports)(target, snapshot_id)
    else:
        listed = _listeners(target, snapshot_id) \
            if snapshot_id is not None else []
    for host, port, what in listed:
        found.setdefault((host, port, what.get("server_name")), what)
    # Every TLS endpoint of the target and of each entry of its
    # extensions, at its own port
    for trust in target.trust:
        port = port_of(target, trust) if trust.protocol == "tls" else None
        if not port:
            continue
        name = trust.title or trust.endpoint
        found.setdefault((target.address, port, None), {
            "kind": "management",
            "name": "{} ({})".format(name, trust.scope) if trust.scope
            else name})
    return [(host, port, what) for (host, port, _), what in found.items()], \
        snapshot_id


def _listeners(target, snapshot_id):
    """The endpoints of the snapshot whose listener has a TLS server,
    and listens (not disabled, not down; `mast.crypto.listening`): at the
    address of the target, unless the endpoint has an IP address of its
    own."""
    from mast.crypto.listening import network_of, verdict
    from mast.jobs import db
    found = []
    network = network_of(target.id)
    with db.session(write=False) as session:
        assets = {a.id: a for a in session.scalars(select(CryptoAsset).where(
            CryptoAsset.snapshot_id == snapshot_id))}
        for endpoint in session.scalars(select(CryptoEndpoint).where(
                CryptoEndpoint.snapshot_id == snapshot_id).order_by(
                    CryptoEndpoint.asset_id)):
            asset = assets.get(endpoint.asset_id)
            if asset is None or endpoint.tls_id is None or \
                    endpoint.port is None or asset.state == "disabled":
                continue
            # Nothing listens there (mast.crypto.listening)
            if verdict(asset.state, asset.state_reason, endpoint.address,
                       endpoint.port, network)[0] is False:
                continue
            found.append((host_of(endpoint.address, target.address),
                          endpoint.port, {
                              "kind": "listener", "domain": asset.scope,
                              "class": asset.native_class,
                              "name": asset.name}))
    return found


def host_of(address, target_address):
    """
    _function_: `mast.crypto.probe.host_of(address, target_address)`

    The host to connect to for a listener on `address`: the address of
    the target, unless the listener has an IP address of its own.
    """
    try:
        if address and not ipaddress.ip_address(address).is_unspecified:
            return address
    except ValueError:
        # A host alias: the target's own address
        pass
    return target_address


def _target(text):
    host, _, port = (text or "").strip().rpartition(":")
    host = host.strip("[]")
    if not host or not port.isdigit() or not 0 < int(port) < 65536:
        raise ValueError("{!r} is not host:port".format(text))
    return host, int(port)


# Who may probe what
# ==================

# x on this path lets a user probe any host:port that is not a target
ANY_HOST_PATH = "mast/core/crypto-probe-any-host"


def allowed_networks(text=None):
    """
    _function_: `mast.crypto.probe.allowed_networks(text=None)`

    `[(network, port or None)]` of `[probe] allow` in crypto.conf (or
    `text`): networks (CIDR or one address), each with `:port` to allow
    only that port, separated by commas. Raises `ValueError` for one
    that is not.
    """
    import ipaddress
    if text is None:
        from mast.config import get_config
        config = get_config("crypto.conf")
        text = config.get("probe", "allow", raw=True, fallback="")
    found = []
    for item in (part.strip() for part in text.split(",")):
        if not item:
            continue
        network, port = item, None
        head, sep, tail = item.rpartition(":")
        if sep and tail.isdigit() and ("." in head or head.endswith("]")):
            network, port = head.strip("[]"), int(tail)
        found.append((ipaddress.ip_network(network.strip("[]"),
                                           strict=False), port))
    return found


def _addresses(host):
    import ipaddress
    import socket
    try:
        return [ipaddress.ip_address(host)]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError) as exc:
        raise ValueError("{} cannot be resolved: {}".format(host, exc))
    return sorted({ipaddress.ip_address(i[4][0].split("%")[0])
                   for i in infos}, key=str)


def _special(address):
    return (address.is_loopback or address.is_link_local
            or address.is_multicast or address.is_unspecified)


def _listed(networks, address, port):
    return any(address in network and (only is None or only == port)
               for network, only in networks)


def check_endpoint(host, port, networks=None, unresolved_ok=False):
    """
    _function_: `mast.crypto.probe.check_endpoint(host, port,
    networks=None, unresolved_ok=False)`

    Return the addresses of `host` for an `endpoint` target on `port`.
    Raises `ValueError` if one is a loopback, link-local, multicast or
    unspecified address that `[probe] allow` of crypto.conf does not
    name: an endpoint target may not reach the MAST host itself or the
    metadata service of a cloud. Any other address is allowed. A name
    that cannot be resolved raises `ValueError`, or with `unresolved_ok`
    returns `[]` (it is checked again when it is collected).
    """
    try:
        addresses = _addresses(host)
    except ValueError:
        if unresolved_ok:
            return []
        raise
    networks = allowed_networks() if networks is None else networks
    for address in addresses:
        if _special(address) and not _listed(networks, address, port):
            raise ValueError(
                "{}:{} ({}) is a loopback, link-local, multicast or "
                "unspecified address, and not in [probe] allow of "
                "crypto.conf".format(host, port, address))
    return addresses


def check_extra(principal, host, port, networks=None):
    """
    _function_: `mast.crypto.probe.check_extra(principal, host, port,
    networks=None)`

    Raise `mast.jobs.auth.Denied` unless `principal` may probe
    `host:port`, which belongs to no target (MAST itself may): every address of the host
    is in `[probe] allow` of crypto.conf (with its port, if the entry
    names one), or the user has `x` on `ANY_HOST_PATH`. A loopback,
    link-local, multicast or unspecified address needs an entry of the
    allow list in either case: the MAST host and its cloud metadata are
    not for probing. A port scan from MAST, on the network of the
    appliances, was what any operator could do before (a review).

    Returns the addresses that were checked, for `probe_port`
    (`address`), so that the probe goes to one of them: or None for MAST
    itself, which is not checked.
    """
    from mast import permissions
    from mast.jobs.auth import Denied
    if principal is None or getattr(principal, "system", False):
        return None
    networks = allowed_networks() if networks is None else networks
    anywhere = permissions.decide(principal.acts_for, "x",
                                  ANY_HOST_PATH).allowed
    addresses = _addresses(host)
    for address in addresses:
        special = _special(address)
        if _listed(networks, address, port) or (anywhere and not special):
            continue
        raise Denied(
            "{}:{} ({}) is no registered target and not in [probe] allow "
            "of crypto.conf{}".format(
                host, port, address,
                "" if anywhere or special else
                "; probing any host needs x on " + ANY_HOST_PATH))
    return addresses


# Keeping it
# ==========

def save(target_id, snapshot_id, host, port, result, now, job_id=None):
    """Keep one probe result. Returns its id."""
    from mast.jobs import db
    with db.session() as session:
        row = CryptoProbeResult(
            target_id=target_id, snapshot_id=snapshot_id,
            job_id=job_id, host=host, port=port, probed_at=now,
            result=result)
        session.add(row)
        session.flush()
        return row.id


def latest_results(target_ids=None):
    """
    _function_: `mast.crypto.probe.latest_results(
    target_ids=None)`

    The results of the newest probe of each appliance (all of its ports
    have the time of that run, so a port that is no longer probed is
    left out), and the newest result of each port that belongs to no
    appliance: dicts with `id`, `target_id`, `host`, `port`,
    `probed_at`, `job_id` and `result`.
    """
    from sqlalchemy import and_, func

    from mast.jobs import db
    with db.session(write=False) as session:
        runs = select(CryptoProbeResult.target_id,
                      func.max(CryptoProbeResult.probed_at).label("at")) \
            .where(CryptoProbeResult.target_id.is_not(None)) \
            .group_by(CryptoProbeResult.target_id).subquery()
        query = select(CryptoProbeResult).join(runs, and_(
            runs.c.target_id == CryptoProbeResult.target_id,
            runs.c.at == CryptoProbeResult.probed_at))
        if target_ids is not None:
            query = query.where(
                CryptoProbeResult.target_id.in_(list(target_ids)))
        rows = list(session.scalars(query))
        if target_ids is None:
            newest = select(func.max(CryptoProbeResult.id)) \
                .where(CryptoProbeResult.target_id.is_(None)) \
                .group_by(CryptoProbeResult.host, CryptoProbeResult.port)
            rows += list(session.scalars(select(CryptoProbeResult).where(
                CryptoProbeResult.id.in_(newest))))
        found = {}
        for row in sorted(rows, key=lambda r: r.id):
            # Two results of one port (and SNI name) at the same time:
            # the later one
            name = ((row.result or {}).get("target") or {}).get(
                "server_name")
            found[(row.target_id, row.host, row.port, name)] = {
                "id": row.id, "target_id": row.target_id,
                "host": row.host, "port": row.port,
                "probed_at": row.probed_at, "job_id": row.job_id,
                "result": row.result or {}}
        return sorted(found.values(), key=lambda r: (
            r["target_id"] is None, r["target_id"] or 0, r["host"],
            r["port"]))


# The command
# ===========

class Probe(Params):
    appliances: list[str] = Option(
        default_factory=list, short="a", target=True,
        help="The registered targets or fleets to probe. The default is "
             "every registered target that has a crypto collector.")
    targets: list[str] = Option(
        default_factory=list, short="t",
        help="More ports to probe, as host:port. They belong to no "
             "registered target.")
    timeout: int = Option(10, help="The seconds to wait for each handshake.")
    workers: int = Option(8, short="w",
                          help="How many ports to probe at the same time. "
                               "Each port is probed one handshake at a "
                               "time, so this is also the most handshakes "
                               "in flight.")
    no_ciphers: bool = Option(
        False, help="Do not look for the cipher suites that a port "
                    "accepts (one more handshake for each suite that it "
                    "accepts, and one for each version). Faster.")
    deadline: int = Option(
        DEADLINE, help="The seconds after which no new handshake of one "
                       "port starts. A handshake that has started can "
                       "still run to its own --timeout, so this is not a "
                       "limit on the time of the probe. What was not "
                       "started is recorded as unknown.")

    @model_validator(mode="before")
    @classmethod
    def _every_appliance(cls, data):
        """With no appliances and no targets, every registered target
        that has a crypto collector."""
        if isinstance(data, dict) and not data.get("appliances") and \
                not data.get("targets"):
            from mast import registry
            from .inventory import collector_of
            found = [t.name for t in registry.list_targets()
                     if collector_of(t) is not None]
            if not found:
                raise ValueError("there is no registered target with a "
                                 "crypto collector; give the appliances "
                                 "or the targets")
            data = dict(data, appliances=found)
        return data

    @field_validator("targets")
    @classmethod
    def _targets(cls, value):
        for text in value:
            _target(text)
        return value

    @field_validator("workers", "timeout", "deadline")
    @classmethod
    def _at_least_one(cls, value):
        if value < 1:
            raise ValueError("must be 1 or more")
        return value


def _summary(result):
    if not result.get("ok"):
        return result.get("error") or "no TLS"
    offers = result.get("offers") or {}
    hybrid = [g for g in ("X25519MLKEM768", "SecP256r1MLKEM768",
                          "SecP384r1MLKEM1024") if offers.get(g)]
    old = [p for p in ("TLSv1.0", "TLSv1.1") if offers.get(p)]
    parts = ["hybrid: " + (", ".join(hybrid) if hybrid else
                           "not available" if offers.get("X25519MLKEM768")
                           is None else "none")]
    if old:
        parts.append("old: " + ", ".join(old))
    return "; ".join(parts)


@cli.command("probe", effect="read", needs=(COLLECT_CRYPTO,),
             id="crypto-probe", group="probes", exclusive=False,
             passive=True)
def probe(params: Probe):
    """Probe the TLS ports of the targets as a peer would: the
listeners of the newest crypto inventory, the TLS management ports of
the kind (the XML management and WebGUI ports of DataPower), and any
host:port given. Records the protocol, cipher, group and
certificates, which of TLS 1.0 to 1.3 and the hybrid PQC groups each
port accepts, and (not with --no-ciphers) the cipher suites that it
accepted on each version it accepts, out of the suites that this Python
and OpenSSL can offer (not the PSK and SRP suites). A suite that could
not be tried (a timeout, a failure to connect, a close without an alert
in a sweep, --deadline, TLS 1.3 on a Python before 3.15) is recorded as
unknown. A version that the port answers with a TLS alert is refused; one
that it resets or closes is "refused (connection closed)", as old servers
do. --deadline stops new handshakes of a port; one that has started runs
to --timeout. Needs no credential. The group checks and the TLS
1.3 suites need Python 3.15."""
    from mast import registry
    from mast.jobs.runner import current_job

    from .posture import evaluate
    job_id = current_job()
    work = []
    snapshots = {}
    for appliance in registry.resolve(params.appliances):
        if appliance.id is None:
            raise ValueError("{} is not registered: give it as a target "
                             "(host:port)".format(appliance.name))
        targets, snapshot_id = targets_of(appliance)
        snapshots[appliance.id] = snapshot_id
        work += [(appliance, snapshot_id, host, port, target)
                 for host, port, target in targets]
    from .posture import _principal
    principal = _principal()
    networks = allowed_networks() if params.targets else []
    # The addresses that were checked, for each host:port given
    pinned = {}
    for text in params.targets:
        host, port = _target(text)
        pinned[host, port] = check_extra(principal, host, port, networks)
        work.append((None, None, host, port, {"kind": "extra",
                                              "name": text.strip()}))
    say("Probing {} port(s)".format(len(work)))
    # Every port of a run has the time of the run: the newest run of an
    # appliance is what it is now (latest_results)
    run_at = _now()

    def one(item):
        appliance, snapshot_id, host, port, target = item
        address = pinned.get((host, port)) if appliance is None else None
        if appliance is not None and _is_endpoint(appliance):
            # As endpoint.collect: the name may resolve to another
            # address now, so it is checked again before the first
            # handshake (the default one, each offer, each cipher suite),
            # and all of them go to an address that was checked
            try:
                address = check_endpoint(host, port)
            except ValueError as exc:
                result = {"ok": False, "error": _error(exc), "offers": {},
                          "notes": {}, "ciphers": {}, "chain": [],
                          "protocol": None, "cipher": None, "group": None,
                          "target": target}
                save(appliance.id, snapshot_id, host, port, result, run_at,
                     job_id=job_id)
                return item, result
        result = probe_port(host, port, timeout=params.timeout,
                            server_name=target.get("server_name"),
                            address=address, ciphers=not params.no_ciphers,
                            deadline=params.deadline)
        result["target"] = target
        save(appliance.id if appliance else None, snapshot_id, host, port,
             result, run_at, job_id=job_id)
        return item, result

    with ThreadPoolExecutor(max_workers=params.workers) as pool:
        done = list(pool.map(one, work))
    for snapshot_id in filter(None, set(snapshots.values())):
        try:
            evaluate(snapshot_id)
        except Exception:
            make_logger("mast.crypto").exception(
                "The posture rules failed on snapshot {}".format(snapshot_id))
    rows, oks = [], []
    for (appliance, _, host, port, target), result in done:
        what = target.get("name", "")
        if target.get("kind") == "listener":
            what = "{} {} ({})".format(target["class"], target["name"],
                                       target["domain"])
        rows.append([appliance.name if appliance else "", host, str(port),
                     what, result.get("protocol") or "",
                     result.get("group") or "", _summary(result)])
        # Saved either way (a port that does not answer is a finding);
        # the job says whether the ports answered: partial, or failed.
        # One that only an explicit offer reached (TLS 1.0 only) answered.
        oks.append(_answered(result))
    return _Probed(rows, oks)


def _is_endpoint(target):
    """Whether `target` (a `mast.registry.Target`) is an `endpoint`, or
    of a kind that extends it: a host that its owner names, which may
    resolve to another address by the time of the probe."""
    from mast import plugins
    return "endpoint" in plugins.lineage(target.kind)


def _answered(result):
    """Whether the port answered the probe: the default handshake, or
    one of the explicit offers, was accepted."""
    return bool(result.get("ok")) or any(
        v is True for v in (result.get("offers") or {}).values())


class _Probed(Table):
    HEADER = ("Appliance", "Host", "Port", "What", "Protocol", "Group",
              "Summary")

    def __init__(self, rows, oks):
        super().__init__(self.HEADER, rows)
        self._oks = oks

    def outcomes(self):
        return list(self._oks)
