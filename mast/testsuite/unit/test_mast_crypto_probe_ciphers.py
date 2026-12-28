# -*- coding: utf-8 -*-
# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
Unit tests of the cipher suites that `mast.crypto.probe` finds accepted
(`probe_ciphers`, `probe_port(ciphers=True)`): with synthetic handshakes,
with a TLS server on 127.0.0.1 (no other host is ever contacted), and in
the CBOM. The TLS 1.3 suites need Python 3.15 (`set_ciphersuites`).
"""
import ipaddress
import os
import socket
import ssl
import tempfile
import threading
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from unittest import mock

from mast import registry
from mast.crypto import endpoint, export, probe, suites
from mast.testsuite.cyclonedx import cyclonedx_errors
from mast.testsuite.unit.test_mast_jobs import SqliteCase

V = ssl.TLSVersion
CAN_13 = hasattr(ssl.SSLContext, "set_ciphersuites")
ECDSA_12 = ("ECDHE-ECDSA-AES256-GCM-SHA384", "ECDHE-ECDSA-AES128-GCM-SHA256",
            "ECDHE-ECDSA-CHACHA20-POLY1305")
ECDSA_CBC = ("ECDHE-ECDSA-AES128-SHA", "ECDHE-ECDSA-AES256-SHA")


def _certificate(folder):
    """The paths of a self-signed certificate (a new key, made here) and
    of its key."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    now = datetime.now(timezone.utc)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "port.test")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=30))
            .sign(key, hashes.SHA256()))
    paths = os.path.join(folder, "c.pem"), os.path.join(folder, "k.pem")
    with open(paths[0], "wb") as handle:
        handle.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(paths[1], "wb") as handle:
        handle.write(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
    return paths


class Server(object):
    """A TLS server on 127.0.0.1 that accepts the versions from
    `minimum` to `maximum`, the TLS 1.2 and older suites `ciphers` (a
    list of OpenSSL names) and the TLS 1.3 suites `suites` (a string)."""

    def __init__(self, folder, minimum=V.TLSv1_2, maximum=V.TLSv1_3,
                 ciphers=ECDSA_12, suites="TLS_AES_256_GCM_SHA384"):
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(*_certificate(folder))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            self.context.minimum_version = minimum
            self.context.maximum_version = maximum
        self.context.set_ciphers(":".join(ciphers) + ":@SECLEVEL=0")
        if CAN_13 and suites:
            self.context.set_ciphersuites(suites)
        self.sock = socket.create_server(("127.0.0.1", 0), backlog=128)
        self.port = self.sock.getsockname()[1]
        self.hellos = 0
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                raw, _ = self.sock.accept()
            except OSError:
                return
            self.hellos += 1
            threading.Thread(target=self._serve, args=(raw,),
                             daemon=True).start()

    def _serve(self, raw):
        try:
            raw.settimeout(5)
            with self.context.wrap_socket(raw, server_side=True):
                pass
        except (OSError, ssl.SSLError):
            pass
        finally:
            raw.close()

    def stop(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


def picks(*suites, then=ssl.SSLError("no shared cipher")):
    """A `_handshake` that answers each call with the next suite, then
    raises `then`."""
    answers = list(suites)

    def handshake(context, host, port, timeout, name, address=None):
        if not answers:
            raise then
        return {"cipher": answers.pop(0)}
    return handshake


class TestSyntheticHandshakes(unittest.TestCase):

    def test_each_accepted_suite_is_taken_from_the_list(self):
        offered = []
        answers = iter(ECDSA_12)

        def handshake(context, host, port, timeout, name, address=None):
            names = {c["name"] for c in context.get_ciphers()}
            offered.append(names)
            try:
                return {"cipher": next(answers)}
            except StopIteration:
                raise ssl.SSLError("no shared cipher")
        with mock.patch.object(probe, "_handshake", handshake):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual(found["accepted"], list(ECDSA_12))
        self.assertTrue(found["complete"])
        self.assertEqual(found["unknown"], [])
        self.assertEqual(found["handshakes"], 4)
        # Each handshake offers one suite fewer
        for before, after in zip(offered, offered[1:]):
            self.assertEqual(len(before) - len(after), 1)

    def test_a_refused_list_is_none_accepted_and_complete(self):
        with mock.patch.object(probe, "_handshake", picks()):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual(found, {"accepted": [], "unknown": [],
                                 "complete": True, "note": None,
                                 "handshakes": 1})

    def test_a_timeout_is_unknown_never_refused(self):
        with mock.patch.object(probe, "_handshake", picks(
                ECDSA_12[0], then=socket.timeout("timed out"))):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual(found["accepted"], [ECDSA_12[0]])
        self.assertFalse(found["complete"])
        self.assertGreater(len(found["unknown"]), 50)
        self.assertNotIn(ECDSA_12[0], found["unknown"])
        self.assertIn("timed out", found["note"])

    def test_a_connection_refused_is_unknown(self):
        with mock.patch.object(probe, "_handshake", picks(
                then=ConnectionRefusedError("refused"))):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertFalse(found["complete"])
        self.assertTrue(found["unknown"])

    def test_a_suite_that_was_not_offered_stops_it(self):
        with mock.patch.object(probe, "_handshake",
                               picks("TLS_AES_128_GCM_SHA256")):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual(found["accepted"], [])
        self.assertFalse(found["complete"])
        self.assertIn("not offered", found["note"])

    def test_a_refusal_of_the_whole_list_keeps_what_is_known(self):
        # The version was accepted with the default list, and this list
        # (a large hello) was not: not "no suite accepted"
        with mock.patch.object(probe, "_handshake", picks()):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2,
                                        known=ECDSA_12[0])
        self.assertEqual(found["accepted"], [ECDSA_12[0]])
        self.assertFalse(found["complete"])
        self.assertNotIn(ECDSA_12[0], found["unknown"])

    def test_the_limit_stops_it_and_says_so(self):
        with mock.patch.object(probe, "_handshake",
                               picks(*ECDSA_12)):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2, limit=2)
        self.assertEqual(found["accepted"], list(ECDSA_12[:2]))
        self.assertFalse(found["complete"])
        self.assertIn("stopped after 2", found["note"])

    def test_the_old_versions_have_fewer_candidates(self):
        old = probe.candidate_suites(V.TLSv1)
        new = probe.candidate_suites(V.TLSv1_2)
        self.assertEqual(probe.candidate_suites(V.TLSv1_1), old)
        self.assertLess(len(old), len(new))
        self.assertTrue(set(old) <= set(new))
        # TLS 1.2 only: GCM and SHA-2 suites
        self.assertIn("ECDHE-ECDSA-AES128-GCM-SHA256", new)
        self.assertNotIn("ECDHE-ECDSA-AES128-GCM-SHA256", old)
        self.assertIn("ECDHE-ECDSA-AES128-SHA", old)
        # No suite of TLS 1.3, PSK or SRP
        for name in new:
            self.assertFalse(name.startswith(("TLS_", "PSK", "SRP")), name)

    def test_tls13_without_set_ciphersuites_is_unknown(self):
        with mock.patch.object(probe, "_can_choose_suites",
                               return_value=False), \
                mock.patch.object(probe, "_handshake",
                                  side_effect=AssertionError("no handshake")):
            found = probe.probe_ciphers("h", 1, V.TLSv1_3,
                                        known="TLS_AES_256_GCM_SHA384")
        self.assertEqual(found["accepted"], ["TLS_AES_256_GCM_SHA384"])
        self.assertEqual(len(found["unknown"]), 4)
        self.assertNotIn("TLS_AES_256_GCM_SHA384", found["unknown"])
        self.assertFalse(found["complete"])
        self.assertEqual(found["note"], probe.NO_SUITES)
        # Nothing known: nothing accepted, all five unknown
        with mock.patch.object(probe, "_can_choose_suites",
                               return_value=False):
            found = probe.probe_ciphers("h", 1, V.TLSv1_3)
        self.assertEqual((found["accepted"], len(found["unknown"])),
                         ([], 5))

    def test_a_version_that_is_not_accepted(self):
        calls = []
        refused = probe._version_ciphers(False, "Alert", calls.append)
        self.assertEqual((refused["accepted"], refused["complete"]),
                         ([], True))
        untried = probe._version_ciphers(None, "timed out", calls.append)
        self.assertFalse(untried["complete"])
        self.assertEqual(untried["note"], "timed out")
        self.assertEqual(calls, [])

    def test_probe_port_probes_only_the_accepted_versions(self):
        seen = []

        def handshake(context, host, port, timeout, name, address=None):
            low, high = context.minimum_version, context.maximum_version
            if (high, low) == (V.TLSv1_2, V.TLSv1_2) or \
                    (low, high) == (V.MINIMUM_SUPPORTED, V.MAXIMUM_SUPPORTED):
                seen.append(high)
                return {"protocol": "TLSv1.2", "cipher": ECDSA_12[0],
                        "group": None, "chain": []}
            raise ssl.SSLError("alert")
        with mock.patch.object(probe, "_handshake", handshake), \
                mock.patch.object(probe, "probe_ciphers",
                                  return_value={"accepted": ["x"]}) as pc:
            found = probe.probe_port("h", 1, ciphers=True)
            plain = probe.probe_port("h", 1)
        self.assertEqual([c.args[2] for c in pc.call_args_list],
                         [V.TLSv1_2])
        self.assertEqual(pc.call_args_list[0].args[-1], ECDSA_12[0])
        self.assertEqual(set(found["ciphers"]),
                         {"TLSv1.0", "TLSv1.1", "TLSv1.2", "TLSv1.3"})
        self.assertTrue(found["ciphers"]["TLSv1.0"]["complete"])
        self.assertEqual(found["ciphers"]["TLSv1.2"], {"accepted": ["x"]})
        self.assertEqual(plain["ciphers"], {})


class TestLoopbackServer(unittest.TestCase):
    """A server of this test, on 127.0.0.1 only."""

    def server(self, **kw):
        found = Server(tempfile.mkdtemp(), **kw)
        self.addCleanup(found.stop)
        return found

    def test_the_suites_of_each_version(self):
        server = self.server(
            minimum=V.TLSv1, ciphers=ECDSA_12 + ECDSA_CBC,
            suites="TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256")
        result = probe.probe_port("127.0.0.1", server.port, timeout=5,
                                  ciphers=True)
        ciphers = result["ciphers"]
        self.assertEqual(set(ciphers["TLSv1.0"]["accepted"]),
                         set(ECDSA_CBC))
        self.assertEqual(set(ciphers["TLSv1.1"]["accepted"]),
                         set(ECDSA_CBC))
        self.assertEqual(set(ciphers["TLSv1.2"]["accepted"]),
                         set(ECDSA_12 + ECDSA_CBC))
        for version in ("TLSv1.0", "TLSv1.1", "TLSv1.2"):
            self.assertTrue(ciphers[version]["complete"], version)
        # One handshake for each accepted suite, and one that fails
        self.assertEqual(ciphers["TLSv1.2"]["handshakes"], 6)
        self.assertEqual(ciphers["TLSv1.0"]["handshakes"], 3)
        if CAN_13:
            self.assertEqual(set(ciphers["TLSv1.3"]["accepted"]), {
                "TLS_AES_256_GCM_SHA384", "TLS_CHACHA20_POLY1305_SHA256"})
            self.assertTrue(ciphers["TLSv1.3"]["complete"])
            self.assertEqual(ciphers["TLSv1.3"]["handshakes"], 3)
        else:
            # Never refused: the others are unknown
            self.assertFalse(ciphers["TLSv1.3"]["complete"])
            self.assertEqual(len(ciphers["TLSv1.3"]["unknown"]), 4)

    def test_a_version_that_is_refused_has_none(self):
        server = self.server()
        result = probe.probe_port("127.0.0.1", server.port, timeout=5,
                                  ciphers=True)
        old = result["ciphers"]["TLSv1.0"]
        self.assertEqual((old["accepted"], old["complete"],
                          old["handshakes"]), ([], True, 0))
        self.assertEqual(set(result["ciphers"]["TLSv1.2"]["accepted"]),
                         set(ECDSA_12))

    @unittest.skipUnless(CAN_13, "needs Python 3.15")
    def test_the_tls13_suites_are_chosen_one_by_one(self):
        server = self.server(
            maximum=V.TLSv1_3, minimum=V.TLSv1_3,
            suites="TLS_AES_128_GCM_SHA256:TLS_AES_128_CCM_SHA256")
        result = probe.probe_port("127.0.0.1", server.port, timeout=5,
                                  ciphers=True)
        found = result["ciphers"]["TLSv1.3"]
        self.assertEqual(set(found["accepted"]), {
            "TLS_AES_128_GCM_SHA256", "TLS_AES_128_CCM_SHA256"})
        self.assertEqual(found["handshakes"], 3)
        self.assertEqual(result["ciphers"]["TLSv1.2"]["accepted"], [])

    def test_off_by_default_in_the_library_and_the_flag(self):
        server = self.server()
        self.assertEqual(probe.probe_port(
            "127.0.0.1", server.port, timeout=5)["ciphers"], {})
        self.assertIs(probe.Probe.model_fields["no_ciphers"].default, False)

    def test_the_command_passes_the_flag(self):
        seen = []

        def probe_port(host, port, timeout=10, server_name=None,
                       address=None, ciphers=False):
            seen.append(ciphers)
            return {"ok": False, "error": "refused", "offers": {}}
        patches = (mock.patch.object(probe, "probe_port", probe_port),
                   mock.patch.object(probe, "save"),
                   mock.patch.object(probe, "check_extra",
                                     return_value=None),
                   mock.patch("mast.crypto.posture._principal",
                              return_value=None))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        probe.probe(targets=["192.0.2.1:443"], timeout=1)
        probe.probe(targets=["192.0.2.1:443"], timeout=1, no_ciphers=True)
        self.assertEqual(seen, [True, False])

    def test_many_ports_at_the_worker_limit(self):
        # 8 workers, as the command has: no more than 8 handshakes at
        # one time, and the same result for each port
        server = self.server(suites="TLS_AES_256_GCM_SHA384")
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=8) as pool:
            found = list(pool.map(
                lambda _: probe.probe_port("127.0.0.1", server.port,
                                           timeout=10, ciphers=True),
                range(24)))
        self.assertEqual(len({tuple(r["ciphers"]["TLSv1.2"]["accepted"])
                              for r in found}), 1)
        self.assertEqual(set(found[0]["ciphers"]["TLSv1.2"]["accepted"]),
                         set(ECDSA_12))


class TestCBOM(SqliteCase):

    def setUp(self):
        super().setUp()
        self.server = Server(tempfile.mkdtemp())
        self.addCleanup(self.server.stop)
        patcher = mock.patch("mast.crypto.probe.allowed_networks",
                             return_value=[(ipaddress.ip_network(
                                 "127.0.0.0/8"), None)])
        patcher.start()
        self.addCleanup(patcher.stop)
        registry.add("port1", "endpoint", "127.0.0.1",
                     attributes={"port": self.server.port})

    def document(self, ciphers):
        """The CBOM after a probe with the synthetic result `ciphers`."""
        from sqlalchemy import select
        from mast.crypto.models import CryptoSnapshot
        from mast.jobs import db
        endpoint.collect_endpoint(targets=["port1"])
        with db.session() as session:
            snapshot = session.scalars(select(CryptoSnapshot).order_by(
                CryptoSnapshot.id.desc())).first()
        result = probe.probe_port("127.0.0.1", self.server.port, timeout=5)
        result["ciphers"] = ciphers
        target = registry.get("port1")
        probe.save(target.id, snapshot.id, "127.0.0.1", self.server.port,
                   result, datetime.now(timezone.utc) + timedelta(hours=1))
        document = export.cbom(export.load(snapshot.id))
        self.assertEqual(cyclonedx_errors(document), [])
        return document, result

    def protocol(self, document):
        found = [c for c in document["components"]
                 if c["name"].endswith("(probed)")]
        self.assertEqual(len(found), 1)
        return found[0]

    def test_the_accepted_suites_are_in_the_protocol(self):
        document, result = self.document({
            "TLSv1.0": {"accepted": [], "unknown": [], "complete": True,
                        "note": "the version is refused", "handshakes": 0},
            "TLSv1.2": {"accepted": list(ECDSA_12), "unknown": [],
                        "complete": True, "note": None, "handshakes": 4},
            "TLSv1.3": {"accepted": ["TLS_AES_256_GCM_SHA384"],
                        "unknown": ["TLS_AES_128_GCM_SHA256"],
                        "complete": False, "note": probe.NO_SUITES,
                        "handshakes": 0}})
        component = self.protocol(document)
        names = [s["name"] for s in component["cryptoProperties"][
            "protocolProperties"]["cipherSuites"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("TLS_ECDHE_ECDSA_WITH_AES_256_GCM_SHA384", names)
        self.assertIn("TLS_ECDHE_ECDSA_WITH_CHACHA20_POLY1305_SHA256", names)
        self.assertIn("TLS_AES_256_GCM_SHA384", names)
        # The suite of the default handshake comes first
        self.assertEqual(names[0], suites.iana_name(result["cipher"]))
        properties = {p["name"]: p["value"] for p in component["properties"]}
        self.assertEqual(properties["mast:ciphers.TLSv1.2"].count(","), 2)
        self.assertEqual(properties["mast:ciphers.TLSv1.3"],
                         "TLS_AES_256_GCM_SHA384")
        # Refused and complete: no property. Unknown: said, with why
        self.assertNotIn("mast:ciphers.TLSv1.0", properties)
        self.assertNotIn("mast:ciphers-unknown.TLSv1.0", properties)
        self.assertIn("TLS_AES_128_GCM_SHA256",
                      properties["mast:ciphers-unknown.TLSv1.3"])
        self.assertIn("set_ciphersuites",
                      properties["mast:ciphers-unknown.TLSv1.3"])

    def test_a_probe_without_suites_has_only_the_negotiated_one(self):
        document, result = self.document({})
        component = self.protocol(document)
        self.assertEqual(len(component["cryptoProperties"][
            "protocolProperties"]["cipherSuites"]), 1)
        self.assertFalse([p for p in component["properties"]
                          if p["name"].startswith("mast:ciphers")])
