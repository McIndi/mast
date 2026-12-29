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
from types import SimpleNamespace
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


ALERT = ssl.SSLError(1, "[SSL: SSLV3_ALERT_HANDSHAKE_FAILURE] "
                        "sslv3 alert handshake failure")


def picks(*suites, then=ALERT):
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
                raise ALERT
        with mock.patch.object(probe, "_handshake", handshake):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual(found["accepted"], list(ECDSA_12))
        self.assertTrue(found["complete"])
        self.assertEqual(found["status"], "complete")
        self.assertEqual(found["candidates"], 89)
        self.assertEqual(found["unknown"], [])
        self.assertEqual(found["handshakes"], 4)
        # Each handshake offers one suite fewer
        for before, after in zip(offered, offered[1:]):
            self.assertEqual(len(before) - len(after), 1)

    def test_a_refused_list_is_none_accepted_and_complete(self):
        with mock.patch.object(probe, "_handshake", picks()):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual((found["status"], found["accepted"],
                          found["unknown"], found["complete"],
                          found["handshakes"]),
                         ("refused", [], [], True, 1))

    def test_a_timeout_is_unknown_never_refused(self):
        with mock.patch.object(probe, "_handshake", picks(
                ECDSA_12[0], then=socket.timeout("timed out"))):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual(found["accepted"], [ECDSA_12[0]])
        self.assertFalse(found["complete"])
        self.assertEqual(found["status"], "partial")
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
        self.assertEqual(found["status"], "partial")
        # Nothing known: nothing accepted, all five unknown
        with mock.patch.object(probe, "_can_choose_suites",
                               return_value=False):
            found = probe.probe_ciphers("h", 1, V.TLSv1_3)
        self.assertEqual((found["accepted"], len(found["unknown"])),
                         ([], 5))
        self.assertEqual(found["status"], "unknown")

    def test_tls13_failing_without_set_ciphersuites_stays_unknown(self):
        # The offer of TLS 1.3 has the default suites only: a server that
        # has only a CCM suite refuses it. Whatever the failure (a reset,
        # a close, an alert), on a Python that cannot choose the suites
        # the TLS 1.3 suites are unknown, all five, with the reason
        for failure in (ConnectionResetError("reset"), ALERT,
                        ssl.SSLEOFError(8, "EOF")):
            with self.subTest(failure=type(failure).__name__):
                def handshake(context, host, port, timeout, name,
                              address=None, failure=failure):
                    if (context.minimum_version, context.maximum_version) \
                            == (V.TLSv1_3, V.TLSv1_3):
                        raise failure
                    raise ALERT
                with mock.patch.object(probe, "_handshake", handshake), \
                        mock.patch.object(probe, "_can_choose_suites",
                                          return_value=False):
                    found = probe.probe_port("h", 1, ciphers=True)
                item = found["ciphers"]["TLSv1.3"]
                self.assertEqual(item["status"], "unknown")
                self.assertFalse(item["complete"])
                self.assertEqual(len(item["unknown"]), 5)
                self.assertEqual(item["tried"], 0)
                self.assertIn("set_ciphersuites", item["note"])

    def test_tls13_alert_is_tried_again_with_all_suites(self):
        # With set_ciphersuites (said to be there, and the context a stub,
        # so this does not depend on the Python), an alert to the default
        # offer is not an answer for the CCM suites: the whole list is
        # tried, and its alert is the answer
        offered = []

        def suite_context(version, left):
            offered.append(list(left))
            return SimpleNamespace(minimum_version=version,
                                   maximum_version=version)

        def handshake(context, host, port, timeout, name, address=None):
            if isinstance(context, SimpleNamespace):
                raise ALERT
            if (context.minimum_version, context.maximum_version) \
                    == (V.TLSv1_3, V.TLSv1_3):
                raise ALERT
            return {"protocol": "TLSv1.2", "cipher": ECDSA_12[0],
                    "group": None, "chain": []}
        with mock.patch.object(probe, "_handshake", handshake), \
                mock.patch.object(probe, "_can_choose_suites",
                                  return_value=True), \
                mock.patch.object(probe, "_suite_context", suite_context):
            found = probe.probe_port("h", 1, ciphers=True)
        item = found["ciphers"]["TLSv1.3"]
        self.assertEqual((item["status"], item["tried"], item["candidates"]),
                         ("refused", 5, 5))
        self.assertIn(list(probe.SUITES_13), offered)

    def test_the_first_handshake_failing_makes_every_version_unknown(self):
        with mock.patch.object(probe, "_handshake", side_effect=
                               TimeoutError("timed out")):
            found = probe.probe_port("h", 1, ciphers=True)
        self.assertFalse(found["ok"])
        self.assertEqual(set(found["ciphers"]),
                         {"TLSv1.0", "TLSv1.1", "TLSv1.2", "TLSv1.3"})
        for version, item in found["ciphers"].items():
            self.assertEqual(item["status"], "unknown", version)
            self.assertFalse(item["complete"])
            self.assertEqual(item["accepted"], [])
            self.assertEqual(item["tried"], 0)
            self.assertEqual(len(item["unknown"]), item["candidates"])
            self.assertIn("first handshake failed", item["note"])
            self.assertIn("timed out", item["note"])
        # Without the sweep there is nothing to say
        with mock.patch.object(probe, "_handshake", side_effect=
                               TimeoutError("timed out")):
            self.assertEqual(probe.probe_port("h", 1)["ciphers"], {})

    def test_a_reset_or_close_of_a_version_is_refused_with_its_kind(self):
        cases = ((ConnectionResetError("reset"), "reset"),
                 (ssl.SSLEOFError(8, "EOF occurred in violation"), "close"),
                 (ALERT, "alert"))
        for failure, kind in cases:
            with self.subTest(kind=kind):
                def handshake(context, host, port, timeout, name,
                              address=None, failure=failure):
                    if (context.minimum_version, context.maximum_version) \
                            == (V.TLSv1, V.TLSv1):
                        raise failure
                    return {"protocol": "TLSv1.2", "cipher": ECDSA_12[0],
                            "group": None, "chain": []}
                with mock.patch.object(probe, "_handshake", handshake), \
                        mock.patch.object(probe, "probe_ciphers",
                                          return_value={"status": "complete"}):
                    found = probe.probe_port("h", 1, ciphers=True)
                self.assertFalse(found["offers"]["TLSv1.0"])
                self.assertTrue(found["notes"]["TLSv1.0"].startswith(
                    "refused ({}):".format(kind)))
                item = found["ciphers"]["TLSv1.0"]
                if kind == "alert":
                    self.assertEqual((item["status"], item["complete"]),
                                     ("refused", True))
                else:
                    self.assertEqual(item["status"],
                                     "refused (connection closed)")
                    # Not proof: not complete
                    self.assertFalse(item["complete"])
                self.assertEqual((item["accepted"], item["unknown"]),
                                 ([], []))
                # An alert answered for the whole list; a reset or a close
                # answered for none, and no sweep ran: nothing was tried
                self.assertEqual(item["tried"], item["candidates"]
                                 if kind == "alert" else 0)
                self.assertGreater(item["candidates"], 0)

    def test_another_failure_of_an_offer_is_unknown(self):
        # A reset is a refusal; a failure to connect or an odd answer is
        # not: the offer is None with an unknown note, never False
        for failure in (OSError("network unreachable"),
                        ssl.SSLError(1, "[SSL: WRONG_VERSION_NUMBER] x")):
            with self.subTest(failure=type(failure).__name__):
                def handshake(context, host, port, timeout, name,
                              address=None, failure=failure):
                    if (context.minimum_version, context.maximum_version) \
                            == (V.TLSv1, V.TLSv1):
                        raise failure
                    return {"protocol": "TLSv1.2", "cipher": ECDSA_12[0],
                            "group": None, "chain": []}
                with mock.patch.object(probe, "_handshake", handshake), \
                        mock.patch.object(probe, "probe_ciphers",
                                          return_value={"status": "complete"}):
                    found = probe.probe_port("h", 1, ciphers=True)
                self.assertEqual(found["ciphers"]["TLSv1.0"]["status"],
                                 "unknown")
                self.assertIsNone(found["offers"]["TLSv1.0"])
                self.assertTrue(
                    found["notes"]["TLSv1.0"].startswith("unknown: "))
                # What was accepted stays True
                self.assertIs(found["offers"]["TLSv1.2"], True)

    def test_another_alert_in_a_sweep_leaves_the_rest_unknown(self):
        # An alert that is not "no cipher" (the version, the security
        # level) says nothing about the suites that are left
        other = ssl.SSLError(1, "[SSL: TLSV1_ALERT_PROTOCOL_VERSION] "
                                "tlsv1 alert protocol version")
        self.assertTrue(probe.is_refusal(other))
        self.assertFalse(probe.is_no_cipher(other))
        with mock.patch.object(probe, "_handshake", picks(
                ECDSA_12[0], then=other)):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual((found["status"], found["complete"]),
                         ("partial", False))
        self.assertEqual(found["tried"], found["candidates"]
                         - len(found["unknown"]))
        self.assertEqual(found["tried"], 1)
        # Nothing accepted: unknown, not refused
        with mock.patch.object(probe, "_handshake", picks(then=other)):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual((found["status"], found["tried"]),
                         ("unknown", 0))

    def test_complete_needs_every_candidate_answered(self):
        with mock.patch.object(probe, "_handshake", picks(*ECDSA_12)):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual((found["status"], found["tried"],
                          found["candidates"]), ("complete", 89, 89))
        with mock.patch.object(probe, "_handshake", picks(*ECDSA_12)):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2, limit=2)
        self.assertEqual((found["status"], found["complete"]),
                         ("partial", False))
        self.assertEqual(found["tried"], 2)

    def test_the_deadline_stops_new_handshakes_only(self):
        # A handshake that started is not cut short by the deadline: it
        # gets its own timeout
        import time
        timeouts = []

        def handshake(context, host, port, timeout, name, address=None):
            timeouts.append(timeout)
            return {"protocol": "TLSv1.2", "cipher": ECDSA_12[0],
                    "group": None, "chain": []}
        with mock.patch.object(probe, "_handshake", handshake):
            probe.probe_port("h", 1, timeout=7, deadline=1)
        self.assertEqual(set(timeouts), {7})
        # The help says so, and claims no wall-clock limit
        help_text = str(probe.Probe.model_fields["deadline"])
        self.assertIn("no new handshake", help_text)
        self.assertIn("not a limit on the time", help_text)

    def test_a_setup_error_is_unknown_not_refused(self):
        # The local OpenSSL cannot make the context: not the server. With
        # the suite that the version offer agreed, that one is accepted
        # and the rest partial; without one, nothing is known
        for failure in (ssl.SSLError("No cipher can be selected."),
                        AttributeError("set_ciphersuites")):
            for known in (None, ECDSA_12[0]):
                with self.subTest(failure=failure, known=known), \
                        mock.patch.object(probe, "_suite_context",
                                          side_effect=failure), \
                        mock.patch.object(probe, "_handshake",
                                          side_effect=AssertionError("none")):
                    found = probe.probe_ciphers("h", 1, V.TLSv1_2,
                                                known=known)
                self.assertFalse(found["complete"])
                self.assertEqual(found["handshakes"], 0)
                self.assertIn("cannot offer", found["note"])
                if known:
                    self.assertEqual((found["status"], found["accepted"],
                                      found["tried"]),
                                     ("partial", [known], 1))
                    self.assertNotIn(known, found["unknown"])
                else:
                    self.assertEqual(found["status"], "unknown")
                    self.assertEqual(len(found["unknown"]),
                                     found["candidates"])

    def test_an_inconclusive_alert_in_the_first_sweep_keeps_the_known_suite(
            self):
        # The version offer got ECDSA_12[0]; the sweep then ends on an
        # alert that is not "no cipher" (and by a reset, a timeout)
        other = ssl.SSLError(1, "[SSL: TLSV1_ALERT_PROTOCOL_VERSION] "
                                "tlsv1 alert protocol version")
        for failure in (other, ConnectionResetError("reset"),
                        socket.timeout("timed out")):
            with self.subTest(failure=type(failure).__name__), \
                    mock.patch.object(probe, "_handshake",
                                      picks(then=failure)):
                found = probe.probe_ciphers("h", 1, V.TLSv1_2,
                                            known=ECDSA_12[0])
            self.assertEqual((found["status"], found["accepted"]),
                             ("partial", [ECDSA_12[0]]))
            self.assertNotIn(ECDSA_12[0], found["unknown"])
            self.assertEqual(found["tried"], 1)
            self.assertFalse(found["complete"])

    def test_a_silent_first_handshake_does_not_prove_a_refusal(self):
        # The first handshake ends with no alert (EOF or a zero return),
        # and so does every offer: nothing shows that the server speaks
        # TLS, so a close of a version is unknown here, not a refusal
        for failure in (ssl.SSLEOFError(8, "EOF occurred in violation"),
                        ssl.SSLZeroReturnError(6, "closed")):
            with self.subTest(failure=type(failure).__name__), \
                    mock.patch.object(probe, "_handshake",
                                      side_effect=failure):
                found = probe.probe_port("h", 1, ciphers=True)
            self.assertFalse(found["ok"])
            self.assertIn("EOF" if "EOF" in str(failure) else "closed",
                          found["error"])
            for version, item in found["ciphers"].items():
                self.assertEqual(item["status"], "unknown", version)
                self.assertFalse(item["complete"])
                self.assertEqual(item["tried"], 0)
                self.assertEqual(len(item["unknown"]), item["candidates"])
            self.assertIn("no alert", found["notes"]["TLSv1.2"])
            # The offers are unknown, not refused, with or without the
            # sweep: nothing shows that the server speaks TLS
            for offer in ("TLSv1.0", "TLSv1.2", "TLSv1.3"):
                self.assertIsNone(found["offers"][offer], offer)
                self.assertTrue(found["notes"][offer].startswith("unknown:"))
            with mock.patch.object(probe, "_handshake", side_effect=failure):
                plain = probe.probe_port("h", 1)
            self.assertIsNone(plain["offers"]["TLSv1.2"])
            self.assertFalse([k for k, v in plain["offers"].items()
                              if v is False])

    def test_a_silent_first_handshake_with_an_accepted_offer(self):
        # A server that closes the default hello but accepts TLS 1.2
        # does speak TLS: its close of TLS 1.0 is the agreed refusal
        eof = ssl.SSLEOFError(8, "EOF occurred in violation")

        def handshake(context, host, port, timeout, name, address=None):
            if (context.minimum_version, context.maximum_version) \
                    == (V.TLSv1_2, V.TLSv1_2):
                return {"protocol": "TLSv1.2", "cipher": ECDSA_12[0],
                        "group": None, "chain": []}
            raise eof
        with mock.patch.object(probe, "_handshake", handshake), \
                mock.patch.object(probe, "probe_ciphers",
                                  return_value={"status": "complete"}):
            found = probe.probe_port("h", 1, ciphers=True)
        self.assertEqual(found["ciphers"]["TLSv1.0"]["status"],
                         "refused (connection closed)")
        # Here the offer is refused, as agreed: one offer was accepted
        self.assertIs(found["offers"]["TLSv1.0"], False)

    def test_a_failed_list_of_candidates_keeps_the_known_suite(self):
        with mock.patch.object(probe, "candidate_suites",
                               side_effect=ssl.SSLError("no list")), \
                mock.patch.object(probe, "_handshake",
                                  side_effect=AssertionError("none")):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2,
                                        known=ECDSA_12[0])
            nothing = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual((found["status"], found["accepted"],
                          found["complete"]),
                         ("partial", [ECDSA_12[0]], False))
        self.assertIn("cannot make the list", found["note"])
        self.assertEqual((nothing["status"], nothing["accepted"]),
                         ("unknown", []))

    def test_the_first_handshake_does_not_start_after_the_deadline(self):
        # The deadline passes while the first context is made
        import time
        real_context = probe._context

        def slow_context(version=None, groups=None):
            time.sleep(0.3)
            return real_context(version, groups)
        with mock.patch.object(probe, "_context", slow_context), \
                mock.patch.object(probe, "_handshake",
                                  side_effect=AssertionError("none")):
            found = probe.probe_port("h", 1, ciphers=True, deadline=0.1)
        self.assertFalse(found["ok"])
        self.assertIn("no new handshake started", found["error"])
        self.assertEqual({v for v in found["offers"].values()}, {None})
        for version, item in found["ciphers"].items():
            self.assertEqual((item["status"], item["tried"]),
                             ("unknown", 0), version)

    def test_no_handshake_starts_after_the_deadline(self):
        # The deadline passes while the context is made, after the old
        # check and before the handshake: none starts
        import time
        started = []

        def handshake(context, host, port, timeout, name, address=None):
            started.append(context)
            return {"protocol": "TLSv1.2", "cipher": ECDSA_12[0],
                    "group": None, "chain": []}
        real_context = probe._suite_context

        def slow_context(version, left):
            time.sleep(0.3)
            return real_context(version, left)
        with mock.patch.object(probe, "_handshake", handshake), \
                mock.patch.object(probe, "_suite_context", slow_context):
            found = probe.probe_ciphers(
                "h", 1, V.TLSv1_2, deadline=time.monotonic() + 0.1,
                known=ECDSA_12[0])
        self.assertEqual(started, [])
        self.assertEqual(found["handshakes"], 0)
        self.assertIn("deadline", found["note"])
        self.assertEqual((found["status"], found["accepted"]),
                         ("partial", [ECDSA_12[0]]))

    def test_an_offer_does_not_start_after_the_deadline(self):
        import time
        started = []

        def handshake(context, host, port, timeout, name, address=None):
            started.append(1)
            return {"protocol": "TLSv1.2", "cipher": ECDSA_12[0],
                    "group": None, "chain": []}
        real_context = probe._context
        calls = []

        def slow_context(version=None, groups=None):
            calls.append(version)
            if len(calls) == 2:
                # The first offer's context: the deadline passes in it
                time.sleep(1.2)
            return real_context(version, groups)
        with mock.patch.object(probe, "_handshake", handshake), \
                mock.patch.object(probe, "_context", slow_context):
            found = probe.probe_port("h", 1, deadline=1)
        # The first handshake only; no offer started
        self.assertEqual(len(started), 1)
        self.assertEqual({v for v in found["offers"].values()}, {None})
        self.assertIn("no new handshake started",
                      found["notes"]["TLSv1.0"])

    def test_a_setup_error_after_some_suites_is_partial(self):
        calls = []

        def suite_context(version, left):
            calls.append(left)
            if len(calls) > 1:
                raise ssl.SSLError("No cipher can be selected.")
            return probe._context(version)
        with mock.patch.object(probe, "_suite_context", suite_context), \
                mock.patch.object(probe, "_handshake", picks(ECDSA_12[0])):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2)
        self.assertEqual((found["status"], found["accepted"]),
                         ("partial", [ECDSA_12[0]]))
        self.assertFalse(found["complete"])

    def test_only_an_alert_ends_a_sweep_as_complete(self):
        for failure in (ConnectionResetError("reset"),
                        ssl.SSLEOFError(8, "EOF occurred in violation"),
                        ssl.SSLError(1, "[SSL: WRONG_VERSION_NUMBER] x"),
                        BrokenPipeError("pipe")):
            with self.subTest(failure=type(failure).__name__), \
                    mock.patch.object(probe, "_handshake", picks(
                        ECDSA_12[0], then=failure)):
                found = probe.probe_ciphers("h", 1, V.TLSv1_2)
            self.assertEqual((found["status"], found["complete"]),
                             ("partial", False))
            self.assertEqual(found["accepted"], [ECDSA_12[0]])
            self.assertEqual(len(found["unknown"]), found["candidates"] - 1)
        self.assertTrue(probe.is_refusal(ALERT))
        self.assertFalse(probe.is_refusal(ssl.SSLError("no ciphers")))
        self.assertFalse(probe.is_refusal(OSError("alert")))

    def test_the_deadline_leaves_the_rest_unknown(self):
        import time
        with mock.patch.object(probe, "_handshake",
                               side_effect=AssertionError("none")):
            found = probe.probe_ciphers("h", 1, V.TLSv1_2,
                                        deadline=time.monotonic() - 1)
        self.assertEqual((found["status"], found["handshakes"]),
                         ("unknown", 0))
        self.assertIn("deadline", found["note"])

    def test_the_deadline_of_a_port_stops_every_handshake(self):
        # Each handshake takes 0.3 s, the port has 1 s: the handshakes
        # that were not started are unknown, the offers that were not
        # tried are None, nothing is refused
        import time

        def slow(context, host, port, timeout, name, address=None):
            time.sleep(0.3)
            return {"protocol": "TLSv1.2", "cipher": ECDSA_12[0],
                    "group": None, "chain": []}
        started = time.monotonic()
        with mock.patch.object(probe, "_handshake", slow):
            found = probe.probe_port("h", 1, ciphers=True, deadline=1)
        self.assertLess(time.monotonic() - started, 2)
        untried = [k for k, v in found["offers"].items() if v is None]
        self.assertTrue(untried)
        self.assertIn("deadline", found["notes"][untried[0]])
        self.assertIn(False, {v["complete"]
                              for v in found["ciphers"].values()})
        for version, item in found["ciphers"].items():
            self.assertNotEqual(item["status"], "refused", version)

    def test_a_version_that_is_not_accepted(self):
        calls = []
        refused = probe._version_ciphers(V.TLSv1, False, "alert", "Alert",
                                         calls.append)
        self.assertEqual((refused["status"], refused["accepted"],
                          refused["complete"]), ("refused", [], True))
        # A failure of another kind is no refusal
        other = probe._version_ciphers(V.TLSv1, False, None, "unreachable",
                                       calls.append)
        self.assertEqual((other["status"], other["complete"]),
                         ("unknown", False))
        untried = probe._version_ciphers(V.TLSv1, None, None, "timed out",
                                         calls.append)
        self.assertEqual((untried["status"], untried["complete"]),
                         ("unknown", False))
        self.assertIn("timed out", untried["note"])
        self.assertEqual(calls, [])

    def probe_port_with(self, can_choose):
        """probe_port against a stub that accepts TLS 1.2 only, with
        `set_ciphersuites` said to be there or not (whatever this Python
        has), and the sweep stubbed. Returns (found, plain, versions
        swept)."""
        def handshake(context, host, port, timeout, name, address=None):
            low, high = context.minimum_version, context.maximum_version
            if (high, low) == (V.TLSv1_2, V.TLSv1_2) or \
                    (low, high) == (V.MINIMUM_SUPPORTED, V.MAXIMUM_SUPPORTED):
                return {"protocol": "TLSv1.2", "cipher": ECDSA_12[0],
                        "group": None, "chain": []}
            raise ALERT
        with mock.patch.object(probe, "_handshake", handshake), \
                mock.patch.object(probe, "_can_choose_suites",
                                  return_value=can_choose), \
                mock.patch.object(probe, "probe_ciphers",
                                  return_value={"accepted": ["x"]}) as pc:
            found = probe.probe_port("h", 1, ciphers=True)
            plain = probe.probe_port("h", 1)
        return found, plain, pc

    def test_probe_port_probes_the_accepted_versions_and_tls13_if_it_can(
            self):
        # With set_ciphersuites: TLS 1.2 is swept, and TLS 1.3, which the
        # alert to the default suites did not settle, is swept with all
        # of its suites
        found, plain, pc = self.probe_port_with(True)
        self.assertEqual([c.args[2] for c in pc.call_args_list],
                         [V.TLSv1_2, V.TLSv1_3])
        self.assertEqual(pc.call_args_list[0].args[-1], ECDSA_12[0])
        self.assertEqual(set(found["ciphers"]),
                         {"TLSv1.0", "TLSv1.1", "TLSv1.2", "TLSv1.3"})
        self.assertEqual(found["ciphers"]["TLSv1.0"]["status"], "refused")
        self.assertEqual(found["ciphers"]["TLSv1.2"], {"accepted": ["x"]})
        self.assertEqual(found["ciphers"]["TLSv1.3"], {"accepted": ["x"]})
        self.assertEqual(plain["ciphers"], {})

    def test_probe_port_leaves_tls13_unknown_without_set_ciphersuites(self):
        # Without it: only TLS 1.2 is swept, and TLS 1.3 is unknown
        found, plain, pc = self.probe_port_with(False)
        self.assertEqual([c.args[2] for c in pc.call_args_list],
                         [V.TLSv1_2])
        self.assertEqual(found["ciphers"]["TLSv1.0"]["status"], "refused")
        self.assertEqual(found["ciphers"]["TLSv1.2"], {"accepted": ["x"]})
        item = found["ciphers"]["TLSv1.3"]
        self.assertEqual((item["status"], item["complete"]),
                         ("unknown", False))
        self.assertEqual(len(item["unknown"]), 5)
        self.assertIn("set_ciphersuites", item["note"])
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
        if probe._can_choose_suites():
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
        # The server and the probe both use the real set_ciphersuites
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
                       address=None, ciphers=False, deadline=None):
            seen.append((ciphers, deadline))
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
        probe.probe(targets=["192.0.2.1:443"], timeout=1, no_ciphers=True,
                    deadline=7)
        self.assertEqual(seen, [(True, probe.DEADLINE), (False, 7)])
        with self.assertRaises(ValueError):
            probe.Probe(targets=["192.0.2.1:443"], deadline=0)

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

    def document(self, ciphers, offers=None, whole=None):
        """The CBOM after a probe with the synthetic result `ciphers`
        (and `offers`, if given), or with `whole` for the result."""
        from sqlalchemy import select
        from mast.crypto.models import CryptoSnapshot
        from mast.jobs import db
        endpoint.collect_endpoint(targets=["port1"])
        with db.session() as session:
            snapshot = session.scalars(select(CryptoSnapshot).order_by(
                CryptoSnapshot.id.desc())).first()
        result = probe.probe_port("127.0.0.1", self.server.port, timeout=5)
        result["ciphers"] = ciphers
        if whole is not None:
            result = dict(whole, target={"kind": "management",
                                         "name": "port"})
        if offers is not None:
            result["offers"] = offers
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

    def versions(self):
        return {
            "TLSv1.0": {"status": "refused", "accepted": [], "unknown": [],
                        "complete": True, "candidates": 0,
                        "note": "the version is refused: alert",
                        "handshakes": 0},
            "TLSv1.1": {"status": "unknown", "accepted": [], "unknown": [],
                        "complete": False, "candidates": 0,
                        "note": "the version could not be tried: reset",
                        "handshakes": 0},
            "TLSv1.2": {"status": "complete", "accepted": list(ECDSA_12),
                        "unknown": [], "complete": True, "candidates": 89,
                        "note": None, "handshakes": 4},
            "TLSv1.3": {"status": "partial",
                        "accepted": ["TLS_AES_256_GCM_SHA384"],
                        "unknown": ["TLS_AES_128_GCM_SHA256"],
                        "complete": False, "candidates": 5,
                        "note": probe.NO_SUITES, "handshakes": 0}}

    def test_each_version_has_its_status_and_boundary(self):
        document, result = self.document(self.versions())
        component = self.protocol(document)
        properties = {p["name"]: p["value"] for p in component["properties"]}
        self.assertTrue(properties["mast:ciphers-status.TLSv1.0"]
                        .startswith("refused"))
        self.assertTrue(properties["mast:ciphers-status.TLSv1.1"]
                        .startswith("unknown"))
        self.assertTrue(properties["mast:ciphers-status.TLSv1.2"]
                        .startswith("complete: 89 of 89 suites tried"))
        self.assertIn("4 of 5 suites tried",
                      properties["mast:ciphers-status.TLSv1.3"])
        self.assertIn("partial", properties["mast:ciphers-status.TLSv1.3"])
        self.assertIn("set_ciphersuites",
                      properties["mast:ciphers-status.TLSv1.3"])
        self.assertEqual(properties["mast:ciphers.TLSv1.2"].count(","), 2)
        self.assertEqual(properties["mast:ciphers.TLSv1.3"],
                         "TLS_AES_256_GCM_SHA384")
        self.assertEqual(properties["mast:ciphers-unknown.TLSv1.3"],
                         "TLS_AES_128_GCM_SHA256")
        # Nothing accepted or unknown: no list, only the status
        for name in ("mast:ciphers.TLSv1.0", "mast:ciphers.TLSv1.1",
                     "mast:ciphers-unknown.TLSv1.0",
                     "mast:ciphers-unknown.TLSv1.1"):
            self.assertNotIn(name, properties)

    def test_a_version_refused_by_a_close_says_so(self):
        versions = self.versions()
        versions["TLSv1.1"] = {
            "status": "refused (connection closed)", "accepted": [],
            "unknown": [], "complete": False, "candidates": 27, "tried": 0,
            "note": "refused (reset): ConnectionResetError", "handshakes": 0}
        versions["TLSv1.0"].update(candidates=27, tried=27)
        versions["TLSv1.2"]["tried"] = 89
        # A version that was not tried at all: a count, not 89 names
        versions["TLSv1.3"] = {
            "status": "unknown", "accepted": [],
            "unknown": ["s{}".format(i) for i in range(89)],
            "complete": False, "candidates": 89, "tried": 0,
            "note": "the first handshake failed: timed out",
            "handshakes": 0}
        document, _ = self.document(versions)
        properties = {p["name"]: p["value"]
                      for p in self.protocol(document)["properties"]}
        self.assertTrue(properties["mast:ciphers-status.TLSv1.1"]
                        .startswith("refused (connection closed): "
                                    "0 of 27 suites tried"))
        self.assertIn("reset", properties["mast:ciphers-status.TLSv1.1"])
        # The count of tried suites is there in every state
        self.assertIn("27 of 27 suites tried",
                      properties["mast:ciphers-status.TLSv1.0"])
        self.assertIn("89 of 89 suites tried",
                      properties["mast:ciphers-status.TLSv1.2"])
        self.assertIn("0 of 89 suites tried",
                      properties["mast:ciphers-status.TLSv1.3"])
        self.assertEqual(properties["mast:ciphers-unknown.TLSv1.3"],
                         "89 suites")

    def test_the_suites_of_other_versions_are_not_under_the_negotiated(self):
        # The default client got TLS 1.3: the TLS 1.2 suites are not
        # suites of that protocol
        document, result = self.document(self.versions())
        self.assertEqual(result["protocol"], "TLSv1.3")
        component = self.protocol(document)
        protocol = component["cryptoProperties"]["protocolProperties"]
        self.assertEqual(protocol["version"], "1.3")
        names = [s["name"] for s in protocol["cipherSuites"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(names[0], suites.iana_name(result["cipher"]))
        self.assertEqual(names, ["TLS_AES_256_GCM_SHA384"])

    def test_a_probe_without_suites_has_only_the_negotiated_one(self):
        document, result = self.document({})
        component = self.protocol(document)
        self.assertEqual(len(component["cryptoProperties"][
            "protocolProperties"]["cipherSuites"]), 1)
        self.assertFalse([p for p in component["properties"]
                          if p["name"].startswith("mast:ciphers")])

    def test_an_unknown_offer_is_not_a_refusal_in_the_cbom(self):
        # Offers: TLS 1.0 unknown (None), TLS 1.1 refused (False)
        document, _ = self.document({}, offers={
            "TLSv1.0": None, "TLSv1.1": False, "TLSv1.2": True})
        properties = {p["name"]: p["value"]
                      for p in self.protocol(document)["properties"]}
        self.assertEqual(properties["mast:refuses"], "TLSv1.1")
        self.assertEqual(properties["mast:accepts"], "TLSv1.2")
        self.assertNotIn("TLSv1.0", properties["mast:refuses"])

    def test_an_inconclusive_error_is_unknown_in_the_cbom(self):
        # A probe whose TLS 1.0 offer failed with an unreachable network
        # (no refusal kind): the result has None, and the CBOM says
        # neither accepts nor refuses it
        def handshake(context, host, port, timeout, name, address=None):
            if (context.minimum_version, context.maximum_version) \
                    == (V.TLSv1, V.TLSv1):
                raise OSError("network unreachable")
            raise ALERT
        with mock.patch.object(probe, "_handshake", handshake):
            result = probe.probe_port("h", 1, ciphers=True)
        self.assertIsNone(result["offers"]["TLSv1.0"])
        self.assertIs(result["offers"]["TLSv1.1"], False)
        document, _ = self.document({}, whole=result)
        properties = {p["name"]: p["value"]
                      for p in self.protocol(document)["properties"]}
        self.assertNotIn("TLSv1.0", properties.get("mast:refuses", ""))
        self.assertNotIn("TLSv1.0", properties.get("mast:accepts", ""))
        self.assertIn("TLSv1.1", properties["mast:refuses"])
        self.assertTrue(properties["mast:ciphers-status.TLSv1.0"]
                        .startswith("unknown"))

    def test_an_old_result_without_status_is_not_refused(self):
        self.assertEqual(export.cipher_status(
            {"accepted": [], "unknown": [], "complete": True}), "complete")
        self.assertEqual(export.cipher_status(
            {"accepted": [], "unknown": ["x"], "complete": False}),
            "unknown")
        self.assertEqual(export.cipher_status(
            {"accepted": ["y"], "unknown": ["x"], "complete": False}),
            "partial")


class TestStatusEndToEnd(SqliteCase):

    def setUp(self):
        super().setUp()
        self.server = Server(tempfile.mkdtemp())
        self.addCleanup(self.server.stop)

    def test_the_api_keeps_the_status_of_each_version(self):
        import flask
        from mast.crypto import page
        saved = {"TLSv1.2": {"status": "partial", "accepted": [],
                             "unknown": ["x"], "complete": False,
                             "candidates": 89, "note": "reset",
                             "handshakes": 1}}
        item = {"target_id": None, "host": "h", "port": 1,
                "probed_at": datetime.now(timezone.utc), "job_id": None,
                "result": {"ok": False, "error": "no TLS", "offers": {},
                           "ciphers": saved}}
        with mock.patch("mast.crypto.probe.latest_results",
                        return_value=[item]), \
                mock.patch.object(page, "_names", return_value={}), \
                mock.patch.object(page, "_schedules", return_value=[]), \
                mock.patch.object(page, "_may", return_value=False), \
                flask.Flask("t").test_request_context():
            answer = page.probes().get_json()
        # A port that no offer reached keeps what could not be tried
        self.assertEqual(answer["results"][0]["ciphers"], saved)
        # An unknown offer stays unknown (null), not false
        item["result"]["offers"] = {"TLSv1.0": None}
        with mock.patch("mast.crypto.probe.latest_results",
                        return_value=[item]), \
                mock.patch.object(page, "_names", return_value={}), \
                mock.patch.object(page, "_schedules", return_value=[]), \
                mock.patch.object(page, "_may", return_value=False), \
                flask.Flask("t").test_request_context():
            answer = page.probes().get_json()
        self.assertEqual(answer["results"][0]["offers"], {"TLSv1.0": None})

    def test_the_javascript_shows_a_row_that_was_not_reached(self):
        text = open(os.path.join(os.path.dirname(probe.__file__), "static",
                                 "crypto.js"), encoding="utf-8").read()
        self.assertIn("el(\"td\", {className: \"mast-cell\"}, "
                      "cipherCell(row))", text)
        self.assertNotIn("reached ? cipherCell", text)
        self.assertIn("cipherStatus", text)
        # The count of tried suites is shown in every state
        self.assertIn("suites tried", text)
        self.assertNotIn('status === "refused") text', text)

    def endpoint(self, allow):
        patcher = mock.patch("mast.crypto.probe.allowed_networks",
                             return_value=allow)
        patcher.start()
        self.addCleanup(patcher.stop)
        registry.add("port1", "endpoint", "127.0.0.1",
                     attributes={"port": self.server.port})

    def test_a_registered_endpoint_is_pinned_before_the_sweep(self):
        self.endpoint([(ipaddress.ip_network("127.0.0.0/8"), None)])
        seen = []

        def probe_port(host, port, timeout=10, server_name=None,
                       address=None, ciphers=False, deadline=None):
            seen.append(address)
            return {"ok": False, "error": "x", "offers": {}}
        checked = [ipaddress.ip_address("127.0.0.1")]
        with mock.patch.object(probe, "check_endpoint",
                               return_value=checked) as check, \
                mock.patch.object(probe, "probe_port", probe_port):
            probe.probe(appliances=["port1"], timeout=1)
        self.assertEqual(check.call_args.args,
                         ("127.0.0.1", self.server.port))
        self.assertEqual(seen, [checked])

    def test_a_registered_endpoint_that_is_no_longer_allowed(self):
        # The allow list lost the address after the target was added:
        # no handshake at all, and the reason is saved
        self.endpoint([(ipaddress.ip_network("127.0.0.0/8"), None)])
        with mock.patch.object(probe, "allowed_networks", return_value=[]), \
                mock.patch.object(probe, "_handshake",
                                  side_effect=AssertionError("no hello")):
            result = probe.probe(appliances=["port1"], timeout=1)
        self.assertEqual(result.outcomes(), [False])
        latest = probe.latest_results([registry.by_name("port1").id])
        self.assertIn("not in [probe] allow", latest[0]["result"]["error"])
        self.assertEqual(self.server.hellos, 0)

    def test_the_sweep_goes_to_the_checked_address_only(self):
        self.endpoint([(ipaddress.ip_network("127.0.0.0/8"), None)])
        connected = []
        real = socket.create_connection

        def create_connection(address, timeout=None):
            connected.append(address)
            return real(address, timeout=timeout)
        with mock.patch("socket.create_connection", create_connection):
            probe.probe(appliances=["port1"], timeout=5)
        self.assertGreater(len(connected), 5)
        self.assertEqual({a[0] for a in connected}, {"127.0.0.1"})

    def rebinding_endpoint(self, check):
        """A registered endpoint whose name is checked to be 127.0.0.1
        and, once `check` has run, resolves to 10.0.0.9. Returns the
        addresses that were connected to."""
        patcher = mock.patch("mast.crypto.probe.allowed_networks",
                             return_value=[(ipaddress.ip_network(
                                 "127.0.0.0/8"), None)])
        patcher.start()
        self.addCleanup(patcher.stop)
        rebound = []

        def getaddrinfo(host, port, *args, **kw):
            address = "10.0.0.9" if rebound else "127.0.0.1"
            if host[0].isdigit():
                # An address is not resolved
                address = host
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "",
                     (address, port or 0))]
        connected = []
        real = socket.create_connection

        def create_connection(address, timeout=None):
            # What the real one does with a name: resolve it
            where = getaddrinfo(*address)[0][4][0] \
                if address[0] == "rebind.test" else address[0]
            connected.append(where)
            if where != "127.0.0.1":
                raise ConnectionRefusedError("not the checked address")
            return real((where, address[1]), timeout=timeout)

        def checked(host, port, *args, **kw):
            found = check(host, port, *args, **kw)
            rebound.append(1)
            return found
        with mock.patch("socket.getaddrinfo", getaddrinfo):
            registry.add("rebind1", "endpoint", "rebind.test",
                         attributes={"port": self.server.port})
        return connected, getaddrinfo, create_connection, checked

    def test_every_handshake_of_a_registered_endpoint_is_pinned(self):
        # The default handshake, each offer and each cipher suite go to
        # the address that was checked, not to a new answer of DNS
        connected, getaddrinfo, create_connection, checked = \
            self.rebinding_endpoint(probe.check_endpoint)
        with mock.patch("socket.getaddrinfo", getaddrinfo), \
                mock.patch("socket.create_connection", create_connection), \
                mock.patch.object(probe, "check_endpoint", checked):
            probe.probe(appliances=["rebind1"], timeout=5)
        latest = probe.latest_results([registry.by_name("rebind1").id])
        result = latest[0]["result"]
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["offers"]["TLSv1.2"])
        self.assertTrue(result["ciphers"]["TLSv1.2"]["accepted"])
        self.assertGreater(len(connected), 5)
        self.assertEqual(set(connected), {"127.0.0.1"})

    def test_without_the_recheck_the_name_is_resolved_again(self):
        # The test can tell: with no checked address, the handshakes go
        # to what DNS answers now
        connected, getaddrinfo, create_connection, checked = \
            self.rebinding_endpoint(lambda host, port: [])
        with mock.patch("socket.getaddrinfo", getaddrinfo), \
                mock.patch("socket.create_connection", create_connection), \
                mock.patch.object(probe, "check_endpoint", checked):
            probe.probe(appliances=["rebind1"], timeout=5)
        self.assertIn("10.0.0.9", connected)

    def test_a_name_that_now_resolves_to_a_special_address(self):
        # Checked again at the probe: a name that was fine when it was
        # registered and now answers 169.254.169.254 gets no handshake
        self.endpoint([(ipaddress.ip_network("127.0.0.0/8"), None)])
        with mock.patch("socket.getaddrinfo", return_value=[(
                socket.AF_INET, socket.SOCK_STREAM, 6, "",
                ("169.254.169.254", 0))]), \
                mock.patch.object(probe, "allowed_networks",
                                  return_value=[]), \
                mock.patch.object(probe, "_handshake",
                                  side_effect=AssertionError("no hello")):
            probe.probe(appliances=["port1"], timeout=1)
        latest = probe.latest_results([registry.by_name("port1").id])
        self.assertIn("allow", latest[0]["result"]["error"])

    def test_a_setup_error_gives_a_result_with_nothing_tried(self):
        # The local TLS context cannot be made: probe_port answers, with
        # every offer and suite unknown, and does not raise
        with mock.patch.object(probe, "_context",
                               side_effect=ssl.SSLError("no context")), \
                mock.patch.object(probe, "_handshake",
                                  side_effect=AssertionError("none")):
            found = probe.probe_port("h", 1, ciphers=True)
        self.assertFalse(found["ok"])
        self.assertIn("cannot make the TLS context", found["error"])
        self.assertEqual({v for v in found["offers"].values()}, {None})
        for version, item in found["ciphers"].items():
            self.assertEqual((item["status"], item["tried"]),
                             ("unknown", 0), version)

    def test_a_setup_error_is_saved_by_the_command(self):
        self.endpoint([(ipaddress.ip_network("127.0.0.0/8"), None)])
        with mock.patch.object(probe, "_context",
                               side_effect=ssl.SSLError("no context")):
            result = probe.probe(appliances=["port1"], timeout=1)
        self.assertEqual(result.outcomes(), [False])
        latest = probe.latest_results([registry.by_name("port1").id])
        self.assertEqual(len(latest), 1)
        self.assertIn("cannot make the TLS context",
                      latest[0]["result"]["error"])
        self.assertEqual({v for v in latest[0]["result"]["offers"].values()},
                         {None})

