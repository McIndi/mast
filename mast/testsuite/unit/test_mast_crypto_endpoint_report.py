# -*- coding: utf-8 -*-
# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
Unit tests of the report of the TLS endpoints: the PQC fields of a probe
result, the sheet and the CSV of one row for each probed host:port, and
the bulk add of endpoint targets from a file of host:port lines. The
results are synthetic. The one live probe is of a TLS server that the
test starts on 127.0.0.1.
"""
import csv
import datetime
import io
import ipaddress
import os
import socket
import ssl
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from mast import registry
from mast.crypto import export, pqc_label as pl, probe
from mast.jobs.auth import SYSTEM
from mast.registry import bulk
from mast.testsuite.unit.test_mast_jobs import SqliteCase

HYBRID = ("X25519MLKEM768", "SecP256r1MLKEM768", "SecP384r1MLKEM1024")
ALL = [name for name, _, _ in probe.OFFERS]


def offers(**given):
    """The offers of a server that accepts TLS 1.2 and 1.3 and classical
    groups only, with the changes in `given`."""
    found = {name: False for name in ALL}
    found.update({"TLSv1.2": True, "TLSv1.3": True, "classical": True})
    found.update(given)
    return found


def result(chain_alg="RSA", sig="sha256WithRSAEncryption", **given):
    found = {"ok": True, "error": None, "protocol": "TLSv1.3",
             "cipher": "TLS_AES_256_GCM_SHA384", "group": "x25519",
             "chain": [{"sha256": "ab" * 32, "subject": "CN=a",
                        "key_alg": chain_alg, "key_bits": 3072,
                        "sig_alg": sig}],
             "offers": offers(), "notes": {},
             "python": "3.15.0", "openssl": "OpenSSL 3.5.0"}
    found.update(given)
    return found


class TestFields(unittest.TestCase):

    def test_classical_only(self):
        self.assertEqual(pl.key_exchange_of(result()), "classical only")
        self.assertEqual(pl.certificate_of(result()), "classical (RSA)")

    def test_hybrid(self):
        found = result(offers=offers(X25519MLKEM768=True))
        self.assertEqual(pl.key_exchange_of(found), "hybrid")
        # One accepted hybrid group is enough, if the others could not be
        # tried
        found = result(offers=offers(SecP256r1MLKEM768=True,
                                     X25519MLKEM768=None))
        self.assertEqual(pl.key_exchange_of(found), "hybrid")

    def test_ml_kem_only(self):
        found = result(offers=offers(MLKEM768=True))
        self.assertEqual(pl.key_exchange_of(found), "ML-KEM only")
        # a hybrid group and a pure one: hybrid
        found = result(offers=offers(MLKEM768=True, X25519MLKEM768=True))
        self.assertEqual(pl.key_exchange_of(found), "hybrid")

    def test_post_quantum_certificate_names_the_algorithm(self):
        found = result("ML-DSA-65", sig="ML-DSA-65")
        self.assertEqual(pl.certificate_of(found),
                         "post-quantum (ML-DSA-65)")
        found = result("SLH-DSA-SHA2-128s", sig="SLH-DSA-SHA2-128s")
        self.assertEqual(pl.certificate_of(found),
                         "post-quantum (SLH-DSA-SHA2-128s)")
        found = result("2.16.840.1.101.3.4.3.18",
                       sig="2.16.840.1.101.3.4.3.18")
        self.assertTrue(pl.certificate_of(found).startswith("post-quantum"))

    def test_a_post_quantum_key_under_a_classical_signature(self):
        found = result("ML-DSA-65")
        self.assertEqual(pl.certificate_of(found),
                         "classical (sha256WithRSAEncryption)")

    def test_no_certificate(self):
        self.assertEqual(pl.certificate_of(result(chain=[])), "unknown")
        self.assertEqual(pl.certificate_of(None), "unknown")

    def test_classical_keys_are_not_pq(self):
        for alg in ("RSA", "EC", "Ed25519", "DSA", None, "2.5.8.1.1",
                    "2.16.840.1.101.3.4.3.2", "Falcon-512"):
            self.assertFalse(pl.is_pq_key(alg), alg)
        for alg in ("ML-DSA-44", "SLH-DSA-SHA2-128s"):
            self.assertTrue(pl.is_pq_key(alg), alg)

    def test_unknown_when_the_group_checks_were_not_available(self):
        # Python before 3.15: no group can be offered by the client
        old = {name: None for name in ALL[4:]}
        found = result(group=None, offers=offers(**old))
        self.assertEqual(pl.key_exchange_of(found), "unknown")
        # the certificate is still read
        self.assertEqual(pl.certificate_of(found), "classical (RSA)")

    def test_a_pure_mlkem_check_that_was_not_made_is_unknown(self):
        # hybrid refused, MLKEM768 not tried: not "classical only"
        found = result(offers=offers(MLKEM768=None))
        self.assertEqual(pl.key_exchange_of(found), "unknown")
        # unless a hybrid group was accepted
        found = result(offers=offers(MLKEM768=None, X25519MLKEM768=True))
        self.assertEqual(pl.key_exchange_of(found), "hybrid")
        # and refused is refused
        self.assertEqual(pl.key_exchange_of(result()), "classical only")
        self.assertEqual(pl.transition_of(result(
            group=None, cipher="TLS_AES_256_GCM_SHA384",
            offers=offers(MLKEM768=None)))[0], "")

    def test_unknown_when_nothing_answered(self):
        self.assertEqual(pl.key_exchange_of(
            {"ok": False, "error": "refused", "offers": {}}), "unknown")
        self.assertEqual(pl.key_exchange_of(None), "unknown")
        silent = {name: None for name in ALL}
        self.assertEqual(pl.key_exchange_of(result(ok=False, offers=silent)),
                         "unknown")

    def test_a_server_that_answers_only_an_explicit_check(self):
        # TLS 1.0 only: no default handshake, every group refused
        only_old = {name: False for name in ALL}
        only_old["TLSv1.0"] = True
        found = {"ok": False, "chain": [], "offers": only_old}
        self.assertEqual(pl.key_exchange_of(found), "classical only")

    def test_the_values_are_the_documented_ones(self):
        for found in (result(), result(offers=offers(MLKEM768=True)),
                      result(offers=offers(X25519MLKEM768=True)), None):
            self.assertIn(pl.key_exchange_of(found), pl.KEY_EXCHANGES)


class TestDates(unittest.TestCase):
    """The dates of NIST IR 8547 (final, October 2026), Tables 2 and 4:
    "Deprecated after 2030", "Disallowed after 2035"."""

    DATES = "deprecated after 2030, disallowed after 2035"

    def test_classical_key_exchange_and_certificate(self):
        self.assertEqual(pl.transition_of(result()),
                         (self.DATES, self.DATES, self.DATES))
        found = result(chain_alg="EC", sig="ecdsa-with-SHA256")
        self.assertEqual(pl.transition_of(found)[1:],
                         (self.DATES, self.DATES))

    def test_every_size_has_the_dates(self):
        # The final has no longer a 128-bit row that is only disallowed
        for bits in (2048, 3072, 4096):
            found = result()
            found["chain"][0]["key_bits"] = bits
            self.assertEqual(pl.transition_of(found)[1], self.DATES)

    def test_post_quantum_has_none(self):
        found = result("ML-DSA-65", sig="ML-DSA-65", group="X25519MLKEM768",
                       offers=offers(X25519MLKEM768=True))
        exchange, key, signature = pl.transition_of(found)
        self.assertTrue(exchange.startswith("none"))
        self.assertEqual((key, signature),
                         ("none (ML-DSA-65)", "none (ML-DSA-65)"))

    def test_finite_field_dh_has_the_dates_of_ecdh(self):
        for group, cipher in (
                ("ffdhe2048", "TLS_AES_128_GCM_SHA256"),
                ("ffdhe3072", None), ("ffdhe4096", None),
                ("ffdhe6144", None), ("ffdhe8192", None),
                (None, "DHE-RSA-AES256-GCM-SHA384"),
                (None, "TLS_DHE_RSA_WITH_AES_128_GCM_SHA256"),
                ("FFDHE2048", None)):
            old = {name: None for name in ALL[4:]}
            for extra in ({}, {"offers": offers(**old)},
                          {"offers": offers(X25519MLKEM768=True)}):
                with self.subTest(group=group, cipher=cipher, extra=bool(extra)):
                    found = result(group=group, cipher=cipher, **extra)
                    self.assertEqual(pl.transition_of(found)[0], self.DATES)
        # Observed ECDHE is dated the same, by group or by suite
        old = {name: None for name in ALL[4:]}
        for group, cipher in (("x25519", None), ("secp256r1", None),
                              (None, "ECDHE-RSA-AES128-GCM-SHA256"),
                              (None, "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256")):
            found = result(group=group, cipher=cipher, offers=offers(**old))
            self.assertEqual(pl.transition_of(found)[0], self.DATES,
                             (group, cipher))
        self.assertEqual(pl.agreed_classical(result(
            group=None, cipher="ECDHE-RSA-AES128-GCM-SHA256")), "ECDHE")

    def test_only_what_was_observed_is_dated(self):
        old = {name: None for name in ALL[4:]}
        # An ffdhe name that is not in the list matches nothing
        for group in ("ffdhe1024", "ffdhe9999", "ffdhe", "ffdheX"):
            found = result(group=group, cipher="TLS_AES_256_GCM_SHA384",
                           offers=offers(**old))
            self.assertIsNone(pl.agreed_classical(found), group)
            self.assertEqual(pl.transition_of(found)[0], "", group)
        # A hybrid group that was negotiated is not classical
        found = result(group="X25519MLKEM768", offers=offers(**old))
        self.assertIsNone(pl.agreed_classical(found))
        self.assertEqual(pl.transition_of(found)[0], "")
        # A TLS 1.3 suite with no group shows no exchange; the
        # capability that was not measured stays unknown
        found = result(group=None, cipher="TLS_AES_256_GCM_SHA384",
                       offers=offers(**old))
        self.assertEqual(pl.key_exchange_of(found), "unknown")
        self.assertEqual(pl.transition_of(found)[0], "")

    def test_certificate_metadata_that_is_missing_is_unknown(self):
        for leaf in ({}, {"key_alg": None, "sig_alg": None},
                     {"key_alg": "2.5.8.1.1", "sig_alg": "1.2.3.4"},
                     {"key_alg": "Falcon-512", "sig_alg": ""},
                     {"key_alg": "ML-DSA-65", "sig_alg": None},
                     {"key_alg": "ML-DSA-65", "sig_alg": "1.2.3.4"}):
            with self.subTest(leaf=leaf):
                found = result(chain=[dict(leaf, sha256="ab" * 32)])
                self.assertEqual(pl.certificate_of(found), "unknown")
                # the key that is post-quantum has no date; the rest is blank
                key = "none (ML-DSA-65)" if leaf.get(
                    "key_alg") == "ML-DSA-65" else ""
                self.assertEqual(pl.transition_of(found)[1:], (key, ""))
        # one classical, recognized part is enough to be classical
        found = result(chain=[{"key_alg": "RSA", "sig_alg": None}])
        self.assertEqual(pl.certificate_of(found), "classical (RSA)")

    def test_a_classical_signature_over_a_post_quantum_key_is_classical(self):
        found = result("ML-DSA-65", sig="sha256WithRSAEncryption")
        self.assertEqual(pl.certificate_of(found),
                         "classical (sha256WithRSAEncryption)")
        key, signature = pl.transition_of(found)[1:]
        self.assertEqual(key, "none (ML-DSA-65)")
        self.assertEqual(signature, self.DATES)
        # and the other way round
        found = result("RSA", sig="ML-DSA-65")
        self.assertEqual(pl.certificate_of(found), "classical (RSA)")
        found = result("SLH-DSA-SHA2-128s", sig="ecdsa-with-SHA256")
        self.assertTrue(pl.certificate_of(found).startswith("classical"))

    def test_unknown_has_no_date(self):
        old = {name: None for name in ALL[4:]}
        # not measured, and no classical exchange observed
        self.assertEqual(pl.transition_of(result(
            group=None, cipher="TLS_AES_256_GCM_SHA384",
            offers=offers(**old)))[0], "")
        self.assertEqual(pl.transition_of(None), ("", "", ""))

    def test_the_years_are_those_of_the_settings(self):
        self.assertEqual(pl.years(), (2030, 2035))
        self.assertEqual(
            pl.transition_of(result(), 2031, 2036)[0],
            "deprecated after 2031, disallowed after 2036")


class TestRule(unittest.TestCase):
    """core.pqc-classical-certificate follows Table 2 of the final."""

    def test_every_classical_key_is_deprecated_after_2030(self):
        from mast.crypto.rules import pqc
        for alg, expected in (("RSA", True), ("EC", True), ("Ed25519", True),
                              ("Ed448", True), ("ML-DSA-65", False),
                              (None, False)):
            cert = SimpleNamespace(key_alg=alg, key_bits=4096)
            self.assertEqual(pqc.quantum_vulnerable(cert), expected, alg)

    def test_the_severity_is_that_of_2030_for_every_size(self):
        from mast.crypto.rules import pqc, Settings
        asset = SimpleNamespace(name="a", id=1)
        far = datetime.datetime(2040, 1, 1, tzinfo=datetime.timezone.utc)
        certs = [(asset, SimpleNamespace(key_alg="RSA", key_bits=bits,
                                         subject="CN=a", not_after=far))
                 for bits in (2048, 4096)]
        for year, severity in ((2026, "info"), (2029, "medium"),
                               (2031, "high")):
            view = SimpleNamespace(
                settings=Settings(),
                now=datetime.datetime(year, 6, 1, tzinfo=datetime.timezone.utc))
            with mock.patch.object(pqc, "certificates",
                                   return_value=certs):
                found = list(pqc.classical_certificate(view))
            self.assertEqual([f.severity for f in found],
                             [severity, severity], year)
            self.assertIn("deprecated by NIST IR 8547 after 2030",
                          found[0].message)
            self.assertIn("disallowed after 2035", found[0].message)


def snapshot(probes, target="edge"):
    return {"snapshot": SimpleNamespace(
                id=7, collected_at=datetime.datetime(2026, 12, 1),
                completeness="complete", problems=[], facts={},
                firmware="", collector="test"),
            "target": target, "kind": None, "assets": {}, "relations": [],
            "certificates": {}, "keys": {}, "tls": {}, "endpoints": {},
            "findings": [], "probes": probes, "network": None}


def one(host, port, res, at=datetime.datetime(2026, 12, 2, 3, 4, 5)):
    return {"id": 1, "target_id": 1, "host": host, "port": port,
            "probed_at": at, "job_id": None, "result": res}


class TestReport(unittest.TestCase):

    COLUMNS = ["Target", "Host", "Port", "Server name", "TLS 1.0", "TLS 1.1",
               "TLS 1.2", "TLS 1.3", "Negotiated cipher", "Negotiated group",
               "Hybrid accepted", "Accepted cipher suites", "Cipher inventory",
               "Leaf key type",
               "Leaf key size", "Leaf signature algorithm",
               "Key exchange (PQC)", "Certificate (PQC)",
               "IR 8547 key exchange", "IR 8547 certificate key",
               "IR 8547 certificate signature",
               "Probed at", "Python", "OpenSSL"]

    def test_the_columns(self):
        self.assertEqual(list(export.ENDPOINT_COLUMNS), self.COLUMNS)
        self.assertEqual(export.SHEETS["TLS endpoints"],
                         export.ENDPOINT_COLUMNS)

    def test_one_row_for_each_endpoint(self):
        snaps = [snapshot([
            one("10.0.0.1", 443, result(offers=offers(
                **{"TLSv1.0": True, "X25519MLKEM768": True}))),
            one("10.0.0.2", 8443, result()),
            one("10.0.0.3", 9, {"ok": False, "error": "refused",
                                "offers": {}, "chain": []})])]
        found = export.rows(snaps)["TLS endpoints"]
        self.assertEqual(len(found), 3)
        first = dict(zip(self.COLUMNS, found[0]))
        self.assertEqual(
            (first["Host"], first["Port"], first["TLS 1.0"],
             first["TLS 1.1"], first["TLS 1.2"], first["TLS 1.3"],
             first["Negotiated cipher"], first["Negotiated group"],
             first["Hybrid accepted"], first["Leaf key type"],
             first["Leaf key size"], first["Leaf signature algorithm"],
             first["Key exchange (PQC)"], first["Certificate (PQC)"],
             first["Python"], first["OpenSSL"]),
            ("10.0.0.1", 443, "yes", "no", "yes", "yes",
             "TLS_AES_256_GCM_SHA384", "x25519", "yes", "RSA", 3072,
             "sha256WithRSAEncryption", "hybrid", "classical (RSA)", "3.15.0",
             "OpenSSL 3.5.0"))
        self.assertEqual(first["Probed at"], "2026-12-02T03:04:05")
        self.assertEqual(dict(zip(self.COLUMNS, found[1]))["Hybrid accepted"],
                         "no")
        down = dict(zip(self.COLUMNS, found[2]))
        self.assertEqual((down["Key exchange (PQC)"],
                          down["Certificate (PQC)"], down["TLS 1.2"]),
                         ("unknown", "unknown", ""))

    def test_hybrid_offered_is_blank_when_it_could_not_be_checked(self):
        old = {name: None for name in ALL[4:]}
        row = export.rows([snapshot([one("10.0.0.1", 443, result(
            group=None, offers=offers(**old)))])])["TLS endpoints"][0]
        cells = dict(zip(self.COLUMNS, row))
        self.assertEqual((cells["Hybrid accepted"], cells["Key exchange (PQC)"]),
                         ("", "unknown"))

    def test_accepted_ciphers_by_version(self):
        ciphers = {
            "TLSv1.0": {"accepted": [], "unknown": [], "complete": True,
                        "note": "", "handshakes": 1},
            "TLSv1.1": {"accepted": [], "unknown": [], "complete": False,
                        "note": "could not be tried", "handshakes": 0},
            "TLSv1.2": {"accepted": ["ECDHE-RSA-AES128-GCM-SHA256",
                                     "AES256-SHA"],
                        "unknown": [], "complete": True, "note": "",
                        "handshakes": 3},
            "TLSv1.3": {"accepted": ["TLS_AES_128_GCM_SHA256"],
                        "unknown": ["TLS_AES_256_GCM_SHA384",
                                    "TLS_CHACHA20_POLY1305_SHA256"],
                        "complete": False, "note": "no set_ciphersuites",
                        "handshakes": 0}}
        found = export.rows([snapshot([
            one("10.0.0.1", 443, result()),
            one("10.0.0.2", 443, result(ciphers=ciphers))])])[
                "TLS endpoints"]
        column = self.COLUMNS.index("Accepted cipher suites")
        self.assertEqual(found[0][column], "")
        text = found[1][column]
        self.assertEqual(text.split("; ")[0],
                         "TLSv1.1: none found [INCOMPLETE - could not be "
                         "tried]")
        self.assertIn("TLSv1.2: ECDHE-RSA-AES128-GCM-SHA256, AES256-SHA",
                      text)
        # A complete list has no mark; a refused version is left out
        self.assertNotIn("TLSv1.0", text)
        self.assertNotIn("TLSv1.2: ECDHE-RSA-AES128-GCM-SHA256, AES256-SHA "
                         "[", text)
        self.assertTrue(text.endswith(
            "TLSv1.3: TLS_AES_128_GCM_SHA256 [INCOMPLETE: 2 unknown - "
            "no set_ciphersuites]"))

    def test_the_csv(self):
        snaps = [snapshot([one("10.0.0.1", 443, result()),
                           one("10.0.0.2", 443, result("ML-DSA-65"))])]
        text = export.render(snaps, "endpoints-csv").decode("utf-8")
        table = list(csv.reader(io.StringIO(text)))
        self.assertEqual(table[0], self.COLUMNS)
        self.assertEqual(len(table), 3)
        column = self.COLUMNS.index("Certificate (PQC)")
        self.assertEqual([r[column] for r in table[1:]],
                         ["classical (RSA)", "classical (sha256WithRSAEncryption)"])
        self.assertEqual(table[1][self.COLUMNS.index("IR 8547 key exchange")],
                         "deprecated after 2030, disallowed after 2035")
        # The certificate CSV is as it was
        certificates = export.render(snaps, "csv").decode("utf-8")
        self.assertEqual(certificates.splitlines()[0].split(",")[0],
                         "Target")
        self.assertNotIn("PQC", certificates)

    def test_the_xlsx_has_the_sheet(self):
        import openpyxl
        snaps = [snapshot([one("10.0.0.1", 443, result())])]
        book = openpyxl.load_workbook(io.BytesIO(
            export.render(snaps, "xlsx")))
        self.assertIn("TLS endpoints", book.sheetnames)
        sheet = book["TLS endpoints"]
        self.assertEqual([c.value for c in sheet[1]], self.COLUMNS)
        self.assertEqual(sheet.max_row, 2)
        self.assertEqual(sheet.cell(2, self.COLUMNS.index("Key exchange (PQC)") + 1).value, "classical only")
        # The summary counts its rows
        summary = book["Summary"]
        header = [c.value for c in summary[1]]
        self.assertEqual(summary.cell(2, header.index("TLS endpoints") + 1)
                         .value, 1)

    def test_the_cbom_component_has_the_label(self):
        document = export.cbom([snapshot([one(
            "10.0.0.1", 443, result(offers=offers(X25519MLKEM768=True)))])])
        components = [c for c in document["components"]
                      if c["name"] == "10.0.0.1:443 (probed)"]
        self.assertEqual(len(components), 1)
        values = {p["name"]: p["value"] for p in components[0]["properties"]}
        self.assertEqual(values["mast:pqcKeyExchange"], "hybrid")
        self.assertEqual(values["mast:pqcCertificate"], "classical (RSA)")


def entry(accepted=(), unknown=(), complete=True, note=""):
    return {"accepted": list(accepted), "unknown": list(unknown),
            "complete": complete, "note": note, "handshakes": 1}


class TestCipherStates(unittest.TestCase):
    """Missing, partial, complete-empty (and complete) are four states,
    in the CSV, the CBOM and the API."""

    def test_the_states(self):
        states = export.cipher_inventory
        self.assertEqual(states(None), ("missing", ""))
        self.assertEqual(states({}), ("missing", ""))
        refused = {v: entry() for v in
                   ("TLSv1.0", "TLSv1.1", "TLSv1.2", "TLSv1.3")}
        self.assertEqual(states(refused), ("complete-empty",
                                           "none (complete)"))
        some = dict(refused, **{"TLSv1.3": entry(["TLS_AES_128_GCM_SHA256"])})
        self.assertEqual(states(some), ("complete",
                                        "TLSv1.3: TLS_AES_128_GCM_SHA256"))
        partial = dict(some, **{"TLSv1.2": entry(
            [], complete=False, note="timed out")})
        state, text = states(partial)
        self.assertEqual(state, "partial")
        self.assertIn("TLSv1.2: none found [INCOMPLETE - timed out]", text)
        unknown = dict(refused, **{"TLSv1.3": entry(unknown=["A", "B"])})
        self.assertEqual(states(unknown)[0], "partial")
        # a version that is not there is not a complete list
        self.assertEqual(states({"TLSv1.2": entry()})[0], "partial")

    def test_the_three_states_in_every_output(self):
        refused = {v: entry() for v in
                   ("TLSv1.0", "TLSv1.1", "TLSv1.2", "TLSv1.3")}
        partial = dict(refused, **{"TLSv1.2": entry(complete=False)})
        results = [result(), result(ciphers=refused),
                   result(ciphers=partial)]
        snaps = [snapshot([one("10.0.0.{}".format(i + 1), 443, r)
                           for i, r in enumerate(results)])]
        found = export.rows(snaps)["TLS endpoints"]
        column = TestReport.COLUMNS.index("Cipher inventory")
        self.assertEqual([r[column] for r in found],
                         ["missing", "complete-empty", "partial"])
        text = list(csv.reader(io.StringIO(export.render(
            snaps, "endpoints-csv").decode())))
        self.assertEqual([r[column] for r in text[1:]],
                         ["missing", "complete-empty", "partial"])
        components = {c["name"]: {p["name"]: p["value"]
                                  for p in c["properties"]}
                      for c in export.cbom(snaps)["components"]
                      if c["name"].endswith("(probed)")}
        self.assertEqual(
            [components["10.0.0.{}:443 (probed)".format(i)][
                "mast:cipherInventory"] for i in (1, 2, 3)],
            ["missing", "complete-empty", "partial"])
        self.assertNotIn("mast:acceptedCipherSuites",
                         components["10.0.0.1:443 (probed)"])
        self.assertEqual(components["10.0.0.2:443 (probed)"][
            "mast:acceptedCipherSuites"], "none (complete)")

    def test_the_cbom_has_the_dates(self):
        document = export.cbom([snapshot([one("10.0.0.1", 443, result())])])
        props = {p["name"]: p["value"] for c in document["components"]
                 if c["name"].endswith("(probed)")
                 for p in c["properties"]}
        dates = "deprecated after 2030, disallowed after 2035"
        self.assertEqual(
            (props["mast:ir8547KeyExchange"],
             props["mast:ir8547CertificateKey"],
             props["mast:ir8547CertificateSignature"]),
            (dates, dates, dates))
        # what is not observed is "unknown", not left out
        old = {name: None for name in ALL[4:]}
        document = export.cbom([snapshot([one("10.0.0.1", 443, result(
            group=None, cipher="TLS_AES_256_GCM_SHA384", chain=[],
            offers=offers(**old)))])])
        props = {p["name"]: p["value"] for c in document["components"]
                 if c["name"].endswith("(probed)")
                 for p in c["properties"]}
        self.assertEqual(props["mast:ir8547KeyExchange"], "unknown")
        self.assertEqual(props["mast:ir8547CertificateKey"], "unknown")


class TestProbeOnly(SqliteCase):
    """Probes of a target with no inventory snapshot, and of a host:port
    that is no target, are in the export."""

    def test_they_are_exported(self):
        from mast.crypto.probe import save
        known = registry.add("edge:443", "endpoint", "10.0.0.5",
                             {"port": 443})
        now = datetime.datetime(2026, 12, 2, tzinfo=datetime.timezone.utc)
        save(known.id, None, "10.0.0.5", 443, result(), now)
        save(None, None, "10.0.0.9", 8443, result(), now)
        snaps = export.load()
        self.assertEqual(sorted(s["target"] for s in snaps),
                         ["(no target)", "edge:443"])
        self.assertTrue(all(s["snapshot"].id is None for s in snaps))
        found = export.rows(snaps)["TLS endpoints"]
        self.assertEqual(sorted((r[0], r[1]) for r in found),
                         [("(no target)", "10.0.0.9"),
                          ("edge:443", "10.0.0.5")])
        # every format takes them
        for format in ("endpoints-csv", "xlsx", "cbom", "csv"):
            self.assertTrue(export.render(snaps, format), format)
        summary = export.summary_rows(snaps)
        self.assertEqual({row[4] for row in summary}, {"probe only"})
        # one target, or a snapshot that was asked for, narrows it
        self.assertEqual([s["target"] for s in export.load(
            targets=["edge:443"])], ["edge:443"])
        # a user who may read no target sees the host:port only
        self.assertEqual([s["target"] for s in export.load(readable=set())],
                         ["(no target)"])

    def test_the_export_is_offered_for_probe_only_views(self):
        from mast.crypto.probe import save
        from mast.testsuite.unit.web_helpers import (
            PASSWORD, as_role, create_app, fast_hashes, server_conf)
        from mast.auth import users
        fast_hashes(self)
        users.add("admin", PASSWORD, as_role("admin"))
        users.set_password("admin", PASSWORD)
        client = create_app(server_conf()).test_client()
        client.get("/login")
        with client.session_transaction() as session:
            token = session["csrf"]
        client.post("/login", data={"username": "admin",
                                    "password": PASSWORD,
                                    "csrf_token": token, "next": "/"})
        self.assertIn("data-export-button disabled",
                      client.get("/crypto").get_data(as_text=True))
        self.assertFalse(client.get("/api/v1/crypto/overview")
                         .get_json()["exportable"])
        now = datetime.datetime(2026, 12, 2, tzinfo=datetime.timezone.utc)
        save(None, None, "10.0.0.9", 8443, result(), now)
        self.assertNotIn("data-export-button disabled",
                         client.get("/crypto").get_data(as_text=True))
        self.assertTrue(client.get("/api/v1/crypto/overview")
                        .get_json()["exportable"])
        for format in ("endpoints-csv", "xlsx", "cbom"):
            answer = client.get("/api/v1/crypto/export?format=" + format)
            self.assertEqual(answer.status_code, 200, format)
        text = client.get("/api/v1/crypto/export?format=endpoints-csv") \
            .get_data(as_text=True)
        self.assertIn("10.0.0.9", text)

    def test_the_api_has_the_states(self):
        from mast.crypto.probe import save
        from mast.testsuite.unit.web_helpers import PASSWORD
        known = registry.add("edge:443", "endpoint", "10.0.0.5",
                             {"port": 443})
        refused = {v: entry() for v in
                   ("TLSv1.0", "TLSv1.1", "TLSv1.2", "TLSv1.3")}
        now = datetime.datetime(2026, 12, 2, tzinfo=datetime.timezone.utc)
        save(known.id, None, "10.0.0.5", 443, result(ciphers=refused), now)
        save(known.id, None, "10.0.0.5", 444, result(), now)
        # the app that WebCase makes, on the database of this case
        from mast.auth import users
        from mast.testsuite.unit.web_helpers import (
            as_role, create_app, fast_hashes, server_conf)
        fast_hashes(self)
        users.add("admin", PASSWORD, as_role("admin"))
        users.set_password("admin", PASSWORD)
        client = create_app(server_conf()).test_client()
        client.get("/login")
        with client.session_transaction() as session:
            token = session["csrf"]
        client.post("/login", data={"username": "admin",
                                    "password": PASSWORD,
                                    "csrf_token": token, "next": "/"})
        rows = client.get("/api/v1/crypto/probes").get_json()["results"]
        by_port = {r["port"]: r for r in rows}
        self.assertEqual(by_port[443]["cipher_inventory"], "complete-empty")
        self.assertEqual(by_port[444]["cipher_inventory"], "missing")
        self.assertEqual(by_port[443]["accepted_ciphers"], "none (complete)")
        self.assertEqual(by_port[444]["accepted_ciphers"], "")
        self.assertEqual(by_port[443]["ir8547"]["key_exchange"],
                         "deprecated after 2030, disallowed after 2035")


def listing(count=500):
    lines = ["# a synthetic list of targets", ""]
    for i in range(count):
        lines.append("10.{}.{}.{}:{}".format(1 + i // 250, (i // 25) % 10,
                                             1 + i % 25, 8443))
    return "\n".join(lines) + "\n"


class TestBulk(SqliteCase):

    def test_parse_500_lines(self):
        entries, problems = bulk.parse(listing())
        self.assertEqual((len(entries), problems), (500, []))
        self.assertEqual(len({(h, p) for _, h, p in entries}), 500)

    def test_parse_forms(self):
        entries, problems = bulk.parse(
            "\ufeffhost,port\n"
            "a.example.com:443\n"
            "b.example.com,8443\n"
            "[2001:db8::1]:443\n"
            "# comment\n\n"
            "\"c.example.com\",9443,extra\n")
        self.assertEqual(problems, [])
        self.assertEqual([(h, p) for _, h, p in entries], [
            ("a.example.com", 443), ("b.example.com", 8443),
            ("2001:db8::1", 443), ("c.example.com", 9443)])
        self.assertEqual(entries[0][0], 2)

    def test_parse_problems(self):
        entries, problems = bulk.parse(
            "no-port\nhost:0\nhost:70000\nhost:http\nbad host:443\n"
            ":443\nok.example.com:443\n")
        self.assertEqual([n for n, _, _ in entries], [7])
        self.assertEqual([n for n, _ in problems], [1, 2, 3, 4, 5, 6])

    def test_too_many_lines(self):
        with self.assertRaises(bulk.BulkError) as caught:
            bulk.parse(listing(bulk.MAX_LINES + 1))
        self.assertEqual(caught.exception.problems[0][0],
                         bulk.MAX_LINES + 1)

    def test_500_targets_in_one_step(self):
        names = bulk.add_endpoints(listing())
        self.assertEqual(len(names), 500)
        self.assertEqual(len(registry.list_targets("endpoint")), 500)
        found = registry.get("10.1.0.1:8443")
        self.assertEqual((found.kind, found.address, found.attr("port")),
                         ("endpoint", "10.1.0.1", 8443))
        # They are probe targets: their TLS endpoint has a port
        self.assertEqual([t.endpoint for t in found.trust], ["tls"])

    def test_a_dry_run_adds_nothing(self):
        self.assertEqual(len(bulk.add_endpoints(listing(), dry_run=True)),
                         500)
        self.assertEqual(registry.list_targets("endpoint"), [])

    def test_one_bad_line_adds_nothing(self):
        text = listing(50) + "10.9.9.9:99999\n"
        with self.assertRaises(bulk.BulkError) as caught:
            bulk.add_endpoints(text)
        self.assertEqual([n for n, _ in caught.exception.problems], [53])
        self.assertIn("line 53", str(caught.exception))
        self.assertEqual(registry.list_targets("endpoint"), [])

    def test_duplicates_and_taken_names(self):
        registry.add("10.0.0.1:443", "endpoint", "10.0.0.1", {"port": 443})
        with self.assertRaises(bulk.BulkError) as caught:
            bulk.add_endpoints("10.0.0.1:443\n10.0.0.2:443\n10.0.0.2:443\n")
        self.assertEqual([n for n, _ in caught.exception.problems], [1, 3])
        self.assertEqual(len(registry.list_targets("endpoint")), 1)

    def test_the_allow_rules_are_not_widened(self):
        for host in ("127.0.0.1", "169.254.169.254", "0.0.0.0",
                     "224.0.0.1", "[::1]"):
            with self.subTest(host=host), \
                    mock.patch("mast.crypto.probe.allowed_networks",
                               return_value=[]):
                with self.assertRaises(bulk.BulkError) as caught:
                    bulk.add_endpoints("10.0.0.1:443\n{}:443\n".format(host))
                self.assertIn("[probe] allow", str(caught.exception))
        self.assertEqual(registry.list_targets("endpoint"), [])
        # Named by [probe] allow, one port only: the other port is refused
        allow = [(ipaddress.ip_network("127.0.0.1"), 8443)]
        with mock.patch("mast.crypto.probe.allowed_networks",
                        return_value=allow):
            self.assertEqual(bulk.add_endpoints("127.0.0.1:8443\n"),
                             ["127.0.0.1:8443"])
            with self.assertRaises(bulk.BulkError):
                bulk.add_endpoints("127.0.0.1:9443\n")

    def test_a_name_that_resolves_to_loopback_is_refused(self):
        answer = [(socket.AF_INET, socket.SOCK_STREAM, 6, "",
                   ("127.0.0.1", 0))]
        with mock.patch("socket.getaddrinfo", return_value=answer), \
                mock.patch("mast.crypto.probe.allowed_networks",
                           return_value=[]):
            with self.assertRaises(bulk.BulkError):
                bulk.add_endpoints("sneaky.example.com:443\n")

    def test_a_name_that_does_not_resolve_is_checked_later(self):
        with mock.patch("socket.getaddrinfo", side_effect=OSError("none")):
            self.assertEqual(bulk.add_endpoints("later.example.com:443\n"),
                             ["later.example.com:443"])

    def test_the_user_needs_w_on_every_new_target(self):
        from mast.jobs.auth import Denied
        principal = SimpleNamespace(system=False, acts_for="otto")

        def authorize(who, new_targets=(), **rest):
            if "10.0.0.2:443" in new_targets:
                raise Denied("no")
        with mock.patch("mast.registry.auth.authorize_resources",
                        side_effect=authorize):
            with self.assertRaises(bulk.BulkError) as caught:
                bulk.add_endpoints("10.0.0.1:443\n10.0.0.2:443\n",
                                   principal)
            # tied to its line; a dry run says the same
            self.assertEqual([n for n, _ in caught.exception.problems], [2])
            with self.assertRaises(bulk.BulkError) as dry:
                bulk.add_endpoints("10.0.0.1:443\n10.0.0.2:443\n",
                                   principal, dry_run=True)
            self.assertEqual(dry.exception.problems,
                             caught.exception.problems)
        self.assertEqual(registry.list_targets("endpoint"), [])

    def test_authorization_comes_before_what_exists(self):
        from mast.jobs.auth import Denied
        registry.add("10.0.0.1:443", "endpoint", "10.0.0.1", {"port": 443})
        principal = SimpleNamespace(system=False, acts_for="otto")
        with mock.patch("mast.registry.auth.authorize_resources",
                        side_effect=Denied("no")):
            with self.assertRaises(bulk.BulkError) as caught:
                bulk.add_endpoints("10.0.0.1:443\n10.0.0.2:443\n",
                                   principal)
        text = str(caught.exception)
        self.assertNotIn("taken", text)
        self.assertEqual([n for n, _ in caught.exception.problems], [1, 2])

    def test_a_late_write_failure_rolls_back_the_batch(self):
        real = registry._insert
        calls = []

        def failing(session, prepared):
            calls.append(prepared[0])
            if len(calls) == 40:
                raise registry.NameTaken(
                    "The name {} is taken.".format(prepared[0]))
            return real(session, prepared)
        with mock.patch("mast.registry._insert", side_effect=failing):
            with self.assertRaises(bulk.BulkError) as caught:
                bulk.add_endpoints(listing(50))
        self.assertEqual(len(calls), 40)
        self.assertEqual(len(caught.exception.problems), 1)
        # tied to its line (two header lines, then 40th target: line 42)
        self.assertEqual(caught.exception.problems[0][0], 42)
        self.assertEqual(registry.list_targets("endpoint"), [])
        # and nothing in the audit trail of the targets that were rolled back
        self.assertEqual(len(bulk.add_endpoints(listing(50))), 50)

    def test_a_bad_attribute_in_add_many_adds_nothing(self):
        with self.assertRaises(registry.InvalidValue):
            registry.add_many([
                ("a:1", "endpoint", "10.0.0.1", {"port": 1}, ""),
                ("b:2", "endpoint", "10.0.0.2", {"port": "x"}, "")])
        self.assertEqual(registry.list_targets("endpoint"), [])

    def test_dry_run_equals_execution_for_every_kind_of_error(self):
        registry.add("taken.example.com:443", "endpoint",
                     "taken.example.com", {"port": 443})
        registry.fleet_add("fleet.example.com:443", "endpoint")
        long_host = ".".join(["a" * 60] * 4 + ["b" * 8])  # 252 characters
        cases = {
            "bad port": "10.0.0.1:99999\n",
            "port not a number": "10.0.0.1:https\n",
            "no port": "10.0.0.1\n",
            "unclosed bracket": "[2001:db8::1:443\n",
            "bracket on the wrong side": "2001:db8::1]:443\n",
            "bad csv row": 'a.example.com,"443\n',
            "empty host": ":443\n",
            "name taken": "taken.example.com:443\n",
            "fleet has the name": "fleet.example.com:443\n",
            "generated name too long": long_host + ":65535\n",
            "line twice": "10.0.0.1:443\n10.0.0.1:443\n",
            "loopback": "127.0.0.1:443\n",
            "empty file": "# nothing\n\n",
            "too many lines": listing(bulk.MAX_LINES + 1),
            "mixed": "10.0.0.1:443\nbad\n[::1:5\ntaken.example.com:443\n",
        }
        before = len(registry.list_targets())
        for name, text in cases.items():
            with self.subTest(case=name), mock.patch(
                    "mast.crypto.probe.allowed_networks", return_value=[]):
                errors = []
                for dry in (True, False):
                    with self.assertRaises(bulk.BulkError) as caught:
                        bulk.add_endpoints(text, dry_run=dry)
                    errors.append(caught.exception.problems)
                self.assertEqual(errors[0], errors[1])
                self.assertTrue(errors[0])
                for number, why in errors[0]:
                    self.assertIsInstance(number, int)
                    self.assertTrue(why)
        self.assertEqual(len(registry.list_targets()), before)
        # the line of each error
        with self.assertRaises(bulk.BulkError) as caught:
            bulk.add_endpoints(cases["mixed"], dry_run=True)
        self.assertEqual([n for n, _ in caught.exception.problems],
                         [2, 3, 4])
        # a good file: the same names, and only the real run writes
        good = "10.0.0.1:443\n10.0.0.2:443\n"
        self.assertEqual(bulk.add_endpoints(good, dry_run=True),
                         ["10.0.0.1:443", "10.0.0.2:443"])
        self.assertEqual(len(registry.list_targets()), before)
        self.assertEqual(bulk.add_endpoints(good),
                         ["10.0.0.1:443", "10.0.0.2:443"])

    def test_dry_run_and_real_run_refuse_the_same(self):
        text = listing(5) + "10.0.0.1:99999\n127.0.0.1:443\n"
        with mock.patch("mast.crypto.probe.allowed_networks",
                        return_value=[]):
            errors = []
            for dry in (True, False):
                with self.assertRaises(bulk.BulkError) as caught:
                    bulk.add_endpoints(text, dry_run=dry)
                errors.append(caught.exception.problems)
        self.assertEqual(errors[0], errors[1])

    def test_the_file_is_the_one_that_the_command_reads(self):
        from mast.registry import cli
        path = os.path.join(self.tmp, "targets.csv")
        with open(path, "w", encoding="utf-8", newline="") as fout:
            fout.write(listing(500))
        params = cli.AddEndpoints(file=path)
        with mock.patch("mast.status.current_principal",
                        return_value=SYSTEM):
            out = cli.add_endpoints(params)
        self.assertIn("500", out.text())
        self.assertEqual(len(registry.list_targets("endpoint")), 500)


class TestPermissions(SqliteCase):
    """The two layers of mast/core/add-endpoint-targets: the command
    (`x`, who may run it) and the registry (`w` on each new target)."""

    def test_the_command_is_in_the_parity_map(self):
        from mast.jobs import registry as commands
        from mast.web import catalog, parity
        found = [c for c in commands.commands()
                 if commands.command_id(c) == "core.add-endpoint-targets"]
        self.assertEqual(len(found), 1)
        places = [catalog.offered(found[0]),
                  "core.add-endpoint-targets" in parity.PAGES,
                  "core.add-endpoint-targets" in parity.CLI_ONLY]
        self.assertEqual(sum(places), 1, places)
        self.assertTrue(parity.CLI_ONLY["core.add-endpoint-targets"])

    def test_the_command_layer(self):
        from mast import permissions
        from mast.auth import users
        from mast.testsuite.unit.test_mast_auth import as_role, fast_hashes
        fast_hashes(self)
        for role in ("admin", "operator", "viewer"):
            users.add(role, "a-Long-Pass-1234", as_role(role))
        path = "mast/core/add-endpoint-targets"
        add_target = "mast/core/add-target"
        for role in ("admin", "operator", "viewer"):
            self.assertEqual(
                permissions.decide(role, "x", path).allowed,
                permissions.decide(role, "x", add_target).allowed, role)
        self.assertTrue(permissions.decide("admin", "x", path).allowed)
        self.assertFalse(permissions.decide("viewer", "x", path).allowed)

    def test_the_registry_layer(self):
        from mast import permissions
        from mast.auth import users
        from mast.jobs.auth import Denied, Principal
        from mast.testsuite.unit.test_mast_auth import fast_hashes
        fast_hashes(self)
        permissions.add_set("mine", [
            {"path": "mast/core/add-endpoint-targets", "allow": ["x"]},
            {"path": "mast/targets/10.0.0.1:443", "allow": ["w"]}])
        permissions.add_group("mine", sets=["mine"])
        users.add("tess", "a-Long-Pass-1234", ["mine"], temporary=False)
        who = Principal("tess")
        # w on one of the two new targets: the batch is refused, and the
        # refusal is tied to the line of the other
        with self.assertRaises(bulk.BulkError) as caught:
            bulk.add_endpoints("10.0.0.1:443\n10.0.0.2:443\n", who)
        self.assertEqual([n for n, _ in caught.exception.problems], [2])
        self.assertEqual(registry.list_targets("endpoint"), [])
        self.assertEqual(bulk.add_endpoints("10.0.0.1:443\n", who),
                         ["10.0.0.1:443"])


def _certificate(directory):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=1))
            .sign(key, hashes.SHA256()))
    cert_path = os.path.join(directory, "c.pem")
    key_path = os.path.join(directory, "k.pem")
    with open(cert_path, "wb") as fout:
        fout.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(key_path, "wb") as fout:
        fout.write(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
    return cert_path, key_path


class TestLive(unittest.TestCase):
    """A TLS server on 127.0.0.1 that the test starts, with a key that it
    makes: the only live probe."""

    def test_probe_a_local_server(self):
        with tempfile.TemporaryDirectory() as directory:
            cert, key = _certificate(directory)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            server = socket.socket()
            server.bind(("127.0.0.1", 0))
            server.listen(32)
            server.settimeout(0.2)
            port = server.getsockname()[1]
            stop = threading.Event()

            def serve():
                while not stop.is_set():
                    try:
                        raw, _ = server.accept()
                    except OSError:
                        continue
                    try:
                        with context.wrap_socket(raw, server_side=True):
                            pass
                    except (OSError, ssl.SSLError):
                        pass
            thread = threading.Thread(target=serve, daemon=True)
            thread.start()
            try:
                found = probe.probe_port("127.0.0.1", port, timeout=5)
            finally:
                stop.set()
                thread.join(5)
                server.close()
        self.assertTrue(found["ok"], found.get("error"))
        row = export.endpoint_row("lab", {
            "host": "127.0.0.1", "port": port,
            "probed_at": datetime.datetime(2026, 12, 2), "result": found})
        cells = dict(zip(TestReport.COLUMNS, row))
        self.assertEqual(cells["TLS 1.3"], "yes")
        self.assertEqual((cells["Leaf key type"], cells["Leaf key size"]),
                         ("EC", 256))
        if hasattr(ssl.SSLContext, "set_groups"):
            self.assertIn(cells["Key exchange (PQC)"],
                          ("classical only", "hybrid", "unknown"))
        else:
            # Python before 3.15 cannot offer a group
            self.assertEqual(cells["Key exchange (PQC)"], "unknown")
        self.assertEqual(cells["Certificate (PQC)"], "classical (EC)")


if __name__ == "__main__":
    unittest.main()
