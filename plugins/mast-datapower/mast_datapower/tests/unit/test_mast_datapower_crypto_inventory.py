# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
Unit tests for the crypto inventory (`mast_datapower.crypto.inventory`),
on what a DataPower 11.0.0.3 container answered for the domain of
`mast_datapower.tests.integration.crypto_lab` (`mast/testsuite/data/crypto`).
"""
import hashlib
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from lxml import etree
from sqlalchemy import select, text

from mast import jobs, registry
from mast.crypto import inventory as core_inventory
from mast_datapower.crypto import inventory
from mast_datapower.crypto.models import DETAILS, EXPORT, CryptoCertCache
from mast.crypto.models import CryptoSnapshot
from mast.crypto.models import (
    CryptoAsset, CryptoCertificate, CryptoRelation)
from mast.jobs import db
from mast_datapower.tests.integration.crypto_lab import (
    ALIAS_PASSWORD, PLAINTEXT_PASSWORD)
from mast.testing import PluginCase, PostgresMixin

DATA = Path(__file__).resolve().parents[1] / "data" / "crypto"
DOMAIN = "cryptolab"
T0 = datetime(2026, 11, 23, 18, 0, tzinfo=timezone.utc)

FIRMWARE = (
    '<env:Envelope xmlns:env="http://schemas.xmlsoap.org/soap/envelope/">'
    '<env:Body><dp:response xmlns:dp="http://www.datapower.com/schemas/'
    'management"><dp:status><FirmwareVersion3><Serial>1</Serial><Version>'
    '{}</Version></FirmwareVersion3></dp:status></dp:response></env:Body>'
    '</env:Envelope>')


def data(name):
    return (DATA / name).read_bytes()


class Response(object):
    def __init__(self, raw):
        self.text = raw
        self.xml = etree.fromstring(raw)


class FakeAppliance(object):
    """Answers as the container did. `fail_getfile` makes the read of
    an exported file fail."""
    history = ""

    def __init__(self, hostname="dp1", firmware="IDG.11.0.0.3",
                 fail_getfile=False):
        self.hostname = hostname
        self._record = registry.by_name(hostname)
        self.domains = ["default", DOMAIN]
        self.firmware = firmware
        self.fail_getfile = fail_getfile
        self.calls = []
        self.exported = {}

    def get_status(self, provider, domain="default"):
        self.calls.append(("get_status", provider))
        return Response(FIRMWARE.format(self.firmware).encode())

    def get_config(self, domain="default", persisted=True, **kwargs):
        self.calls.append(("get_config", domain, persisted))
        if domain != DOMAIN:
            return Response(b"<x/>")
        return Response(data("config-saved.xml" if persisted
                             else "config-running.xml"))

    def get_certificate_details(self, domain, name):
        self.calls.append(("details", domain, name))
        return Response(data("details-{}.xml".format(name)))

    def do_action(self, action, **kwargs):
        self.calls.append((action, kwargs))
        if action == "CryptoExport":
            der, _ = inventory.certificate_from_details(
                data("details-{}.xml".format(kwargs["ObjectName"])))
            import base64
            self.exported["temporary:///" + kwargs["OutputFilename"]] = (
                '<crypto-export version="1"><certificate version="1">{}'
                '</certificate></crypto-export>'.format(
                    base64.b64encode(der).decode())).encode()
        if action == "DeleteFile":
            self.exported.pop(kwargs["File"], None)
        return Response(b"<ok/>")

    def getfile(self, domain, path):
        self.calls.append(("getfile", domain, path))
        if self.fail_getfile:
            raise RuntimeError("the file is away")
        return self.exported[path]

    def get_filestore(self, domain="default", location="local:"):
        self.calls.append(("filestore", location))
        return Response(data("filestore-{}.xml".format(location.rstrip(":"))))


class TestParsing(PluginCase):

    def test_objects_without_secrets(self):
        found = inventory.objects_of(data("config-running.xml"))
        names = {n for (_, n) in found}
        for name in ("lab-ca", "lab-server-cert", "lab-old-cert",
                     "lab-server-key", "lab-old-key", "lab-idcred",
                     "lab-valcred", "lab-server-profile",
                     "lab-client-profile", "lab-alias"):
            self.assertIn(name, names)
        old = found[("CryptoKey", "lab-old-key")]
        self.assertTrue(old["has_plaintext_password"])
        self.assertNotIn("Password", old["attrs"])
        self.assertEqual(old["attrs"]["PasswordAlias"], "off")
        self.assertEqual(old["admin_state"], "enabled")
        self.assertFalse(found[("CryptoKey", "lab-server-key")]
                         ["has_plaintext_password"])
        # A password alias: its name and state only
        alias = found[("PasswordAlias", "lab-alias")]
        self.assertEqual((alias["attrs"], alias["admin_state"]), ({}, "enabled"))
        profile = found[("SSLServerProfile", "lab-server-profile")]["attrs"]
        self.assertEqual(profile["Idcred"],
                         {"class": "CryptoIdentCred", "name": "lab-idcred"})
        self.assertEqual(profile["Protocols"]["TLSv1d3"], "on")
        self.assertEqual(profile["Ciphers"],
                         ["AES_256_GCM_SHA384", "ECDHE_RSA_WITH_AES_256_GCM_SHA384"])
        everything = repr(found)
        for secret in (PLAINTEXT_PASSWORD, ALIAS_PASSWORD, "EncryptedPassword"):
            self.assertNotIn(secret, everything)

    def test_the_references(self):
        running = data("config-running.xml")
        start = set(inventory.objects_of(running))
        edges, referrers = inventory.edges_of(running, start)
        self.assertLessEqual({
            ("CryptoIdentCred", "lab-idcred", "CryptoKey", "lab-server-key", "Key"),
            ("CryptoIdentCred", "lab-idcred", "CryptoCertificate",
             "lab-server-cert", "Certificate"),
            ("CryptoIdentCred", "lab-idcred", "CryptoCertificate", "lab-ca", "CA"),
            ("CryptoValCred", "lab-valcred", "CryptoCertificate", "lab-ca",
             "Certificate"),
            ("SSLServerProfile", "lab-server-profile", "CryptoIdentCred",
             "lab-idcred", "Idcred"),
            ("SSLClientProfile", "lab-client-profile", "CryptoValCred",
             "lab-valcred", "Valcred"),
            ("HTTPSSourceProtocolHandler", "lab-https", "SSLServerProfile",
             "lab-server-profile", "SSLServer")}, edges)
        self.assertIn(("HTTPSSourceProtocolHandler", "lab-https", "enabled"),
                      referrers)
        # Nothing refers to the unused certificate or to the alias
        self.assertFalse([e for e in edges if e[3] == "lab-old-cert"])

    def test_a_reference_of_a_reference(self):
        config = (
            '<config><CryptoCertificate name="c"/>'
            '<CryptoIdentCred name="i"><Certificate class="CryptoCertificate">'
            'c</Certificate></CryptoIdentCred>'
            '<SSLServerProfile name="p"><Idcred class="CryptoIdentCred">i'
            '</Idcred></SSLServerProfile>'
            '<HTTPSSourceProtocolHandler name="h"><SSLServer '
            'class="SSLServerProfile">p</SSLServer></HTTPSSourceProtocolHandler>'
            '<MultiProtocolGateway name="g"><FrontProtocol '
            'class="HTTPSSourceProtocolHandler">h</FrontProtocol>'
            '</MultiProtocolGateway></config>')
        start = {("CryptoCertificate", "c"), ("CryptoIdentCred", "i"),
                 ("SSLServerProfile", "p")}
        edges, referrers = inventory.edges_of(config, start)
        self.assertIn(("MultiProtocolGateway", "g", "HTTPSSourceProtocolHandler",
                       "h", "FrontProtocol"), edges)
        self.assertEqual({(c, n) for c, n, _ in referrers},
                         {("HTTPSSourceProtocolHandler", "h"),
                          ("MultiProtocolGateway", "g")})

    def test_both_methods_read_the_same_certificate(self):
        der, details = inventory.certificate_from_details(
            data("details-lab-server-cert.xml"))
        exported = inventory.certificate_from_export(
            data("export-lab-server-cert.xml"))
        self.assertEqual(der, exported)
        parsed = inventory.parse_certificate(der, details)
        self.assertEqual(parsed["sha256"], hashlib.sha256(der).hexdigest())
        self.assertEqual((parsed["subject"], parsed["issuer"]),
                         ("CN=lab.example.test", "CN=MAST lab CA"))
        self.assertEqual((parsed["key_alg"], parsed["key_bits"], parsed["curve"]),
                         ("RSA", 2048, None))
        self.assertEqual(parsed["sig_alg"], "ecdsa-with-SHA256")
        self.assertEqual(parsed["sans"], ["lab.example.test", "lab2.example.test"])
        self.assertFalse(parsed["self_signed"])
        ca = inventory.parse_certificate(*inventory.certificate_from_details(
            data("details-lab-ca.xml")))
        self.assertEqual((ca["key_alg"], ca["key_bits"], ca["curve"],
                          ca["self_signed"]), ("EC", 256, "secp256r1", True))

    def test_a_key_that_cryptography_cannot_read(self):
        """An ML-DSA key, for example: the details of DataPower say what
        it is."""
        from cryptography import x509
        der, details = inventory.certificate_from_details(
            data("details-lab-server-cert.xml"))
        details.find("SubjectPublicKeyAlgorithm").text = "ML-DSA-65"
        details.find("SubjectPublicKeyBitLength").text = "15616"
        real = x509.load_der_x509_certificate

        class Unreadable(object):
            def __init__(self, cert):
                self._cert = cert

            def __getattr__(self, name):
                return getattr(self._cert, name)

            def public_key(self):
                raise ValueError("unknown key type")

        with mock.patch.object(x509, "load_der_x509_certificate",
                               lambda raw: Unreadable(real(raw))):
            parsed = inventory.parse_certificate(der, details)
        self.assertEqual((parsed["key_alg"], parsed["key_bits"]),
                         ("ML-DSA-65", 15616))
        self.assertEqual(parsed["subject"], "CN=lab.example.test")

    def test_a_bit_length_that_is_not_a_number_is_left_out(self):
        der, details = inventory.certificate_from_details(
            data("details-lab-server-cert.xml"))
        for text in ("²", "١٢", "", "n/a"):
            details.find("SubjectPublicKeyBitLength").text = text
            parsed = inventory.parse_certificate(der, details)
            # The key that cryptography reads gives the size
            self.assertIsInstance(parsed["key_bits"], int, text)

    def test_the_objects_that_name_each_file(self):
        found = inventory.file_users_of(data("config-running.xml"))
        self.assertEqual(found["cert:///lab-old.key"], {"CryptoKey/lab-old-key"})
        self.assertNotIn("cert:///lab-unused.crt", found)
        self.assertEqual(inventory.file_name("cert://a/b.pem"),
                         "cert:///a/b.pem")
        self.assertIsNone(inventory.file_name("local:///a.xsl"))

    def test_files(self):
        found = inventory.files_of(data("filestore-cert.xml"), "cert:")
        by_name = {(f["domain"], f["name"]) for f in found}
        self.assertIn(("default", "cert:///webgui-sscert.pem"), by_name)
        self.assertIn((DOMAIN, "cert:///lab-server.key"), by_name)
        self.assertEqual(len([f for f in found if f["domain"] == DOMAIN]), 6)
        self.assertTrue(all(f["size"] for f in found))
        for location in ("pubcert:", "sharedcert:"):
            for item in inventory.files_of(
                    data("filestore-{}.xml".format(location[:-1])), location):
                self.assertEqual(item["domain"], "default")
                self.assertTrue(item["name"].startswith(location + "///"))

    def test_the_spec_and_the_method(self):
        etc = os.path.join(tempfile.mkdtemp(dir=self.tmp), "etc")
        os.mkdir(etc)
        for name, has in (("v7000-xi52.xml", False), ("v7500-xi52.xml", True),
                          ("v2018.4.1.10-C.xml", True), ("v10.5.0.23-C.xml", True),
                          ("v11.0.0.3-C.xml", True)):
            Path(etc, name).write_text(
                "<x>{}</x>".format("do-view-certificate-details" if has else ""))
        for text, version in (("IDG.10.6.0.11", (10, 6, 0, 11)),
                              ("XI52.7.6.0.0", (7, 6, 0, 0)),
                              ("IDG.2018.4.1.12", (9, 4, 1, 12)),
                              ("unknown", None)):
            self.assertEqual(inventory.firmware_version(text), version)
        for firmware, expected in (
                ("IDG.11.0.0.3", ("etc/v11.0.0.3-C.xml", DETAILS)),
                ("IDG.10.6.0.11", ("etc/v10.5.0.23-C.xml", DETAILS)),
                ("IDG.2018.4.1.12", ("etc/v2018.4.1.10-C.xml", DETAILS)),
                ("XI52.7.6.0.0", ("etc/v7500-xi52.xml", DETAILS)),
                ("XI52.7.2.0.4", ("etc/v7000-xi52.xml", EXPORT))):
            with self.subTest(firmware=firmware):
                self.assertEqual(inventory.spec_for(firmware, etc), expected)
        self.assertEqual(inventory.spec_for("IDG.11.0.0.3", etc,
                                            "etc/v7000-xi52.xml"),
                         ("etc/v7000-xi52.xml", EXPORT))


class InventoryCase(PluginCase):

    def setUp(self):
        super().setUp()
        registry.add("dp1", "datapower", "10.0.0.1")
        registry.add("dp2", "datapower", "10.0.0.2")

    def collect(self, appliance, **kwargs):
        etc = Path(os.environ["MAST_HOME"]) / "etc"
        return inventory.collect(appliance, delay=0, etc_dir=str(etc), **kwargs)


class TestCollect(InventoryCase):

    def test_both_methods_find_the_same(self):
        by_details = self.collect(FakeAppliance())
        with mock.patch.object(inventory, "spec_for",
                               return_value=("etc/v7000-xi52.xml", EXPORT)):
            exporter = FakeAppliance()
            by_export = self.collect(exporter, job_id="0123456789abcdef")
        self.assertEqual(by_details["method"], DETAILS)
        self.assertEqual(by_export["method"], EXPORT)
        self.assertEqual(set(by_details["objects"]), set(by_export["objects"]))
        self.assertEqual(by_details["certs"], by_export["certs"])
        self.assertEqual(by_details["edges"], by_export["edges"])
        self.assertEqual(len(by_details["certs"]), 3)
        # Each export had a name of this job, and was deleted
        exports = [c[1]["OutputFilename"] for c in exporter.calls
                   if c[0] == "CryptoExport"]
        self.assertEqual(len(exports), 3)
        self.assertTrue(all(e.startswith("mast-0123456789ab-") for e in exports))
        self.assertEqual(len(set(exports)), 3)
        self.assertEqual(exporter.exported, {})
        # The saved configuration does not have the lab yet
        item = by_details["objects"][(DOMAIN, "CryptoKey", "lab-old-key")]
        self.assertEqual((item["running"], item["saved"]), (True, False))
        self.assertEqual(by_details["problems"], [])

    def test_an_error_for_the_configuration_is_a_problem_not_an_empty_domain(self):
        # From a review: such a domain counted as read, with no objects
        appliance = FakeAppliance()
        error = (b'<env:Envelope xmlns:env="http://schemas.xmlsoap.org/soap/'
                 b'envelope/"><env:Body><dp:response xmlns:dp="http://www.'
                 b'datapower.com/schemas/management"><dp:result>ERROR'
                 b'</dp:result></dp:response></env:Body></env:Envelope>')
        real = appliance.get_config

        def get_config(domain="default", persisted=True, **kwargs):
            if domain == DOMAIN:
                return Response(error)
            return real(domain, persisted, **kwargs)
        appliance.get_config = get_config
        found = self.collect(appliance)
        problem, = found["problems"]
        self.assertEqual(problem["domain"], DOMAIN)
        self.assertIn("did not return the configuration: ERROR",
                      problem["problem"])
        self.assertFalse(any(k[0] == DOMAIN for k in found["objects"]))

    def test_temporary_files_are_deleted_when_the_read_fails(self):
        with mock.patch.object(inventory, "spec_for",
                               return_value=("etc/v7000-xi52.xml", EXPORT)):
            appliance = FakeAppliance(fail_getfile=True)
            found = self.collect(appliance, job_id="j1")
        deleted = [c[1]["File"] for c in appliance.calls if c[0] == "DeleteFile"]
        exported = [c[1]["OutputFilename"] for c in appliance.calls
                    if c[0] == "CryptoExport"]
        self.assertEqual(deleted, ["temporary:///" + e for e in exported])
        self.assertEqual(appliance.exported, {})
        self.assertEqual(len(found["problems"]), 3)
        self.assertEqual(found["certs"], {})

    def test_the_cache(self):
        self.collect(FakeAppliance())
        with db.session(write=False) as session:
            self.assertEqual(len(session.scalars(select(CryptoCertCache)).all()), 3)
        with mock.patch.object(inventory, "parse_certificate") as parse:
            again = self.collect(FakeAppliance())
        parse.assert_not_called()
        self.assertEqual(len(again["certs"]), 3)

    def test_a_snapshot_is_kept_without_secrets(self):
        found = self.collect(FakeAppliance())
        snapshot = inventory.save(registry.by_name("dp1").id, found, T0,
                                  job_id="j1")
        with db.session(write=False) as session:
            row = session.get(CryptoSnapshot, snapshot)
            self.assertEqual((row.ok, row.method, row.firmware, row.job_id),
                             (True, DETAILS, "IDG.11.0.0.3", "j1"))
            assets = session.scalars(select(CryptoAsset).where(
                CryptoAsset.snapshot_id == snapshot)).all()
            certs = session.scalars(select(CryptoCertificate)).all()
            relations = session.scalars(select(CryptoRelation)).all()
        self.assertIn("lab-https", {a.name for a in assets})
        self.assertEqual(len(certs), 3)
        self.assertGreaterEqual(len(relations), 7)
        self.assertEqual(len([a for a in assets if a.role == "file"
                              and a.scope == DOMAIN]), 6)
        with db.engine().connect() as connection:
            for table in ("crypto_assets", "crypto_certificates",
                          "crypto_snapshots", "crypto_cert_cache",
                          "crypto_relations"):
                dump = repr(connection.execute(
                    text("SELECT * FROM " + table)).fetchall())
                for secret in (PLAINTEXT_PASSWORD, ALIAS_PASSWORD,
                               "EncryptedPassword"):
                    self.assertNotIn(secret, dump, table)

    def test_a_failure_is_kept_too(self):
        snapshot = inventory.save(registry.by_name("dp1").id, None, T0,
                                  error="RuntimeError: away")
        with db.session(write=False) as session:
            row = session.get(CryptoSnapshot, snapshot)
        self.assertEqual((row.ok, row.error), (False, "RuntimeError: away"))


class TestCollectPostgres(PostgresMixin, TestCollect):
    pass


class FakeEnvironment(object):
    def __init__(self, hostnames, credentials=None, timeout=120,
                 check_hostname=True):
        self.appliances = [FakeAppliance(name) for name in hostnames]

    # The real one: it keeps the outcome of each appliance
    from mast_datapower.datapower.environment import Environment as _Env
    each = _Env.each
    del _Env


class TestRetention(InventoryCase):

    def test_old_snapshots_go_but_the_newest(self):
        from datetime import timedelta
        from mast.jobs import retention
        found = self.collect(FakeAppliance())
        dp1 = registry.by_name("dp1").id
        # In the order of time, as runs make them
        old = [inventory.save(dp1, found, T0 - timedelta(days=501 - n))
               for n in range(2)]
        inventory.save(registry.by_name("dp2").id, found,
                       T0 - timedelta(days=600))
        with mock.patch.object(retention, "_prune_logs"), \
                mock.patch.object(retention, "_prune_uploads"):
            self.assertEqual(retention.prune(
                now=T0, dry_run=True)["crypto_snapshots_days"], 1)
            # dp1: the newer of its two old ones stays; dp2: its only one
            done = retention.prune(now=T0)
        self.assertEqual(done["crypto_snapshots_days"], 1)
        with db.session(write=False) as session:
            kept = {s.id for s in session.scalars(select(CryptoSnapshot))}
            objects = {a.snapshot_id for a in session.scalars(select(CryptoAsset))}
        self.assertNotIn(old[0], kept)
        self.assertIn(old[1], kept)
        self.assertEqual(objects, kept)


class TestCommands(InventoryCase):

    def setUp(self):
        super().setUp()
        patcher = mock.patch("mast_datapower.plugin_utils.params.Environment",
                             FakeEnvironment)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_child_for_each_appliance(self):
        parent = jobs.submit("core.crypto-inventory", {"credentials": ["u:p"],
                                                  "request_delay": 0})
        self.assertTrue(jobs.get(parent).passive)
        self.assertEqual(jobs.get(parent).params["targets"], ["dp1", "dp2"])
        jobs.run_next("w1")
        info = jobs.get(parent)
        self.assertEqual(info.status, jobs.SUCCEEDED, info.error)
        children = jobs.list_jobs(parent_id=parent)
        self.assertEqual(sorted(c.targets[0] for c in children), ["dp1", "dp2"])
        self.assertTrue(all(c.status == jobs.SUCCEEDED and c.passive
                            for c in children))
        rows = jobs.result(parent).data["rows"]
        self.assertEqual([r[0] for r in rows], ["dp1", "dp2"])
        self.assertEqual(rows[0][1:4], ["datapower", "datapower.config",
                                        "succeeded"])
        with db.session(write=False) as session:
            snapshots = session.scalars(select(CryptoSnapshot)).all()
        self.assertEqual({s.job_id for s in snapshots}, {c.id for c in children})
        # Each row: the child's job, its snapshot and what it holds
        mine = {s.job_id: s for s in snapshots}
        self.assertEqual(rows[0][5:7], [str(mine[rows[0][4]].id), "complete"])
        self.assertGreater(int(rows[0][7]), 0)

    def test_an_environment_has_a_child_for_each_member(self):
        registry.fleet_add("lab", "datapower", members=["dp1", "dp2"])
        parent = jobs.submit("core.crypto-inventory", {
            "appliances": ["lab"], "credentials": ["u:p"],
            "request_delay": 0})
        jobs.run_next("w1")
        info = jobs.get(parent)
        self.assertEqual(info.status, jobs.SUCCEEDED, info.error)
        children = jobs.list_jobs(parent_id=parent)
        self.assertEqual(sorted(c.targets for c in children),
                         [["dp1"], ["dp2"]])
        rows = jobs.result(parent).data["rows"]
        self.assertEqual([r[0] for r in rows], ["dp1", "dp2"])
        with db.session(write=False) as session:
            snapshots = session.scalars(select(CryptoSnapshot)).all()
        self.assertEqual(len(snapshots), 2)

    def test_targets_keep_the_credentials_of_each_name(self):
        registry.add("dp3", "datapower", "10.0.0.3")
        registry.fleet_add("lab", "datapower", members=["dp1", "dp2"])

        def targets(appliances, credentials):
            return [(t.name, c) for t, c in core_inventory._resolved(
                mock.Mock(targets=appliances, credentials=credentials))]

        # One set of credentials for every appliance
        self.assertEqual(targets(["lab", "dp3"], ["u:p"]),
                         [("dp1", ["u:p"]), ("dp2", ["u:p"]),
                          ("dp3", ["u:p"])])
        # One set for each name: the members share that of their
        # environment, and an appliance named twice is read once
        self.assertEqual(targets(["lab", "dp3", "dp1"], ["a:1", "b:2", "c:3"]),
                         [("dp1", ["a:1"]), ("dp2", ["a:1"]),
                          ("dp3", ["b:2"])])
        # A stored credential: no credentials
        self.assertEqual(targets(["lab"], []), [("dp1", []), ("dp2", [])])

    def test_without_a_job(self):
        result = core_inventory.inventory(targets=["dp1"],
                                          credentials=["u:p"], request_delay=0)
        self.assertEqual(result.data()["rows"][0][:4],
                         ["dp1", "datapower", "datapower.config", "succeeded"])
        self.assertEqual(result.data()["rows"][0][6], "complete")

    def test_the_names_of_3x(self):
        # A schedule made before 4.0 names appliances and domains
        found = core_inventory.Inventory(appliances=["dp1"], domains=["d"],
                                         credentials=["u:p"])
        self.assertEqual((found.targets, found.scopes), (["dp1"], ["d"]))

    def test_the_parameters_of_the_datapower_collector(self):
        options = core_inventory._options(core_inventory.Inventory(
            targets=["dp1"], scopes=["d"], credentials=["u:p"], timeout=5,
            request_delay=0, no_check_hostname=True), ["u:p"])
        self.assertEqual(inventory.child_params("dp1", options), {
            "appliances": ["dp1"], "domains": ["d"], "timeout": 5,
            "request_delay": 0.0, "credentials": ["u:p"],
            "no_check_hostname": True})
        options = dict(options, credential="collector", credentials=[])
        self.assertEqual(inventory.child_params("dp1", options), {
            "appliances": ["dp1"], "domains": ["d"], "timeout": 5,
            "request_delay": 0.0, "credential": "collector"})

    def test_a_target_without_a_collector_is_reported(self):
        # A kind that can collect-crypto, but whose collector is not
        # installed: the queue takes it, and the inventory reports it
        real = core_inventory.collector_of

        def collector_of(target):
            return None if target.name == "dp2" else real(target)

        with mock.patch.object(core_inventory, "collector_of", collector_of):
            parent = jobs.submit("core.crypto-inventory", {
                "targets": ["dp2", "dp1"], "credentials": ["u:p"],
                "request_delay": 0})
            jobs.run_next("w1")
        info = jobs.get(parent)
        # dp2 failed, dp1 is still read
        self.assertEqual(info.status, jobs.PARTIAL)
        self.assertEqual([c.targets for c in jobs.list_jobs(parent_id=parent)],
                         [["dp1"]])

    def test_the_rows_of_a_target_without_a_collector(self):
        real = core_inventory.collector_of
        with mock.patch.object(core_inventory, "collector_of",
                               lambda t: None if t.name == "dp2" else real(t)):
            result = core_inventory.inventory(
                targets=["dp2", "dp1"], credentials=["u:p"], request_delay=0)
        rows = result.data()["rows"]
        self.assertEqual([r[:4] for r in rows],
                         [["dp2", "datapower", "", "no collector"],
                          ["dp1", "datapower", "datapower.config",
                           "succeeded"]])
        self.assertIn("No installed plugin collects", rows[0][9])
        self.assertEqual(result.outcomes(), [False, True])

    def test_a_target_that_cannot_collect_is_refused(self):
        # A kind without collect-crypto is refused when the inventory is
        # submitted, with the reason, as for any command. An endpoint is
        # read by core (mast.crypto.endpoint), so it is not refused
        registry.add("db1", "endpoint", "10.0.0.9", attributes={"port": 5432})
        self.assertEqual(core_inventory.Inventory(credentials=["u:p"]).targets,
                         ["db1", "dp1", "dp2"])
        with mock.patch("mast.plugins.capabilities", return_value=set()):
            with self.assertRaises(Exception) as found:
                jobs.submit("core.crypto-inventory", {
                    "targets": ["db1", "dp1"], "credentials": ["u:p"]})
        self.assertIn("db1 is of the kind", str(found.exception))

    def test_the_collector_of_each_extension_is_tried(self):
        from mast.plugins import Collector
        base = Collector("base.c", ("base",), "base.collect")
        special = Collector("special.c", ("special",), "special.collect")
        lineage = {"base": ["base"], "special": ["special", "base"],
                   "other": ["other", "base"]}
        target = mock.Mock(kind="base")
        with mock.patch("mast.registry.kinds_of",
                        return_value=["base", "special", "other"]), \
                mock.patch("mast.plugins.lineage", lineage.get), \
                mock.patch("mast.plugins.collectors",
                           return_value=[("b", base), ("s", special)]), \
                mock.patch("mast.plugins.collector_of",
                           return_value=("b", base)):
            # "other", the last extension, has none: that of "special" wins
            self.assertEqual(core_inventory.collector_of(target),
                             ("s", special))
        with mock.patch("mast.registry.kinds_of",
                        return_value=["base", "other"]), \
                mock.patch("mast.plugins.lineage", lineage.get), \
                mock.patch("mast.plugins.collectors",
                           return_value=[("b", base), ("s", special)]), \
                mock.patch("mast.plugins.collector_of",
                           return_value=("b", base)):
            self.assertEqual(core_inventory.collector_of(target), ("b", base))

    def test_no_appliance_is_registered(self):
        registry.remove("dp1")
        registry.remove("dp2")
        with self.assertRaises(Exception) as found:
            jobs.submit("core.crypto-inventory", {"credentials": ["u:p"]})
        self.assertIn("no registered target that a collector can read",
                      str(found.exception))


from mast.testsuite.cyclonedx import cyclonedx_errors  # noqa: E402,F401


class TestExport(InventoryCase):

    def setUp(self):
        super().setUp()
        self.first = inventory.save(registry.by_name("dp1").id,
                                    self.collect(FakeAppliance()), T0)
        self.newest = inventory.save(registry.by_name("dp1").id,
                                     self.collect(FakeAppliance()), T0)
        # A failed run is not the newest snapshot to export
        inventory.save(registry.by_name("dp1").id, None, T0, error="away")

    def test_a_cbom_that_the_schema_accepts(self):
        from mast.crypto import export
        snapshots = export.load()
        self.assertEqual([s["snapshot"].id for s in snapshots], [self.newest])
        document = export.cbom(snapshots)
        self.assertEqual(cyclonedx_errors(document), [])
        by_name = {c["name"]: c for c in document["components"]}
        cert = by_name["lab-server-cert"]["cryptoProperties"]
        self.assertEqual(cert["assetType"], "certificate")
        self.assertEqual(cert["certificateProperties"]["subjectName"],
                         "CN=lab.example.test")
        refs = {c["bom-ref"] for c in document["components"]}
        # subjectPublicKeyRef names the public key, which names its
        # algorithm
        by_ref = {c["bom-ref"]: c for c in document["components"]}
        key = by_ref[cert["certificateProperties"]["subjectPublicKeyRef"]]
        self.assertEqual(key["cryptoProperties"], {
            "assetType": "related-crypto-material",
            "relatedCryptoMaterialProperties": {
                "type": "public-key", "algorithmRef": "algorithm/RSA-2048",
                "size": 2048}})
        self.assertEqual(key["name"], "public key of CN=lab.example.test")
        self.assertIn("algorithm/RSA-2048", refs)
        profile = by_name["lab-server-profile"]["cryptoProperties"]
        self.assertEqual(profile["protocolProperties"]["version"], "1.3")
        self.assertEqual(by_name["lab-old-key"]["cryptoProperties"]
                         ["relatedCryptoMaterialProperties"]["type"],
                         "private-key")
        # The scope of DataPower is its domain, and the class of the
        # native record stays
        self.assertIn({"name": "mast:domain", "value": DOMAIN},
                      by_name["lab-old-key"]["properties"])
        self.assertIn({"name": "mast:class", "value": "CryptoKey"},
                      by_name["lab-old-key"]["properties"])
        self.assertEqual(by_name["lab-https"]["type"], "application")
        # Whether the listener really listens (mast.crypto.listening)
        listening = [p["value"] for p in by_name["lab-https"]["properties"]
                     if p["name"] == "mast:listening"]
        self.assertEqual(len(listening), 1)
        self.assertIn(listening[0], ("yes", "no", "unknown"))
        dependencies = {d["ref"]: d["dependsOn"] for d in document["dependencies"]}
        self.assertEqual(dependencies["dp1/cryptolab/HTTPSSourceProtocolHandler/"
                                      "lab-https"],
                         ["dp1/cryptolab/SSLServerProfile/lab-server-profile"])
        # The check of the schema does find a broken document
        by_name["lab-server-cert"]["cryptoProperties"]["assetType"] = "magic"
        self.assertTrue(cyclonedx_errors(document))

    def test_a_cbom_has_files_probes_findings_and_the_appliance(self):
        from mast.crypto import export
        from mast.crypto import probe
        target_id = registry.by_name("dp1").id
        with db.session(write=False) as session:
            served = session.scalars(
                select(CryptoCertificate.sha256).join(
                    CryptoAsset, CryptoAsset.id == CryptoCertificate.asset_id)
                .where(CryptoCertificate.snapshot_id == self.newest,
                       CryptoAsset.name == "lab-server-cert")).one()
        other = {"sha256": "ab" * 32, "subject": "CN=intermediate.test",
                 "issuer": "CN=root.test", "key_alg": "EC", "key_bits": 384,
                 "curve": "secp384r1", "sig_alg": "ecdsa-with-SHA384",
                 "not_after": "2027-01-01T00:00:00+00:00",
                 "self_signed": False}
        probe.save(target_id, self.newest, "10.0.0.1", 443, {
            "ok": True, "error": None, "protocol": "TLSv1.3",
            "cipher": "TLS_AES_256_GCM_SHA384", "group": "X25519MLKEM768",
            "chain": [{"sha256": served}, other],
            "offers": {"TLSv1.0": False, "TLSv1.3": True},
            "target": {"kind": "listener", "domain": DOMAIN,
                       "class": "HTTPSSourceProtocolHandler",
                       "name": "lab-https"}}, T0)
        from mast.crypto.posture import evaluate
        evaluate(self.newest)
        snapshots = export.load()
        snap = snapshots[0]
        self.assertTrue(snap["findings"])
        snap["findings"][0]["exception"] = {
            "id": 7, "expires_at": "2027-01-31T00:00:00+00:00",
            "reason": "the partner moves in January"}
        document = export.cbom(snapshots)
        self.assertEqual(cyclonedx_errors(document), [])
        by_ref = {c["bom-ref"]: c for c in document["components"]}
        dependencies = {d["ref"]: d["dependsOn"] for d in document["dependencies"]}
        self.assertEqual(by_ref["dp1"]["type"], "device")
        self.assertEqual(by_ref["dp1"]["version"], "IDG.11.0.0.3")
        # The files, and what uses them
        files = [c for c in document["components"] if c["type"] == "file"]
        self.assertTrue(files)
        users = {d["ref"] for d in document["dependencies"]
                 if any("/file/" in t for t in d["dependsOn"])}
        self.assertTrue(users)
        # The probe: what it negotiated, the certificate of the inventory
        # that it was served, and one that the inventory does not have
        probed = by_ref["dp1/probe/10.0.0.1:443"]["cryptoProperties"]
        protocol = probed["protocolProperties"]
        self.assertEqual(protocol["version"], "1.3")
        self.assertEqual(protocol["cipherSuites"], [{
            "name": "TLS_AES_256_GCM_SHA384",
            "algorithms": ["algorithm/AES-256-GCM", "algorithm/SHA-384"],
            "identifiers": ["0x13", "0x02"]}])
        self.assertEqual(by_ref["algorithm/AES-256-GCM"]["cryptoProperties"]
                         ["algorithmProperties"], {
                             "primitive": "ae", "parameterSetIdentifier": "256",
                             "mode": "gcm"})
        # A certificate that only the probe saw has its public key too
        self.assertEqual(
            by_ref["public-key/" + "ab" * 32]["cryptoProperties"]
            ["relatedCryptoMaterialProperties"],
            {"type": "public-key", "algorithmRef": "algorithm/EC-secp384r1",
             "size": 384})
        server_cert = "dp1/{}/CryptoCertificate/lab-server-cert".format(DOMAIN)
        self.assertEqual(protocol["cryptoRefArray"], [
            "algorithm/X25519MLKEM768", server_cert,
            "dp1/certificate/" + "ab" * 32])
        # The hybrid group is quantum-safe by its ML-KEM-768, so that
        # CBOMKit does not take it for classical
        self.assertEqual(by_ref["algorithm/X25519MLKEM768"]["cryptoProperties"]
                         ["algorithmProperties"], {
                             "primitive": "kem", "nistQuantumSecurityLevel": 3,
                             "parameterSetIdentifier": "768"})
        self.assertEqual(by_ref["dp1/certificate/" + "ab" * 32]["name"],
                         "CN=intermediate.test")
        self.assertIn({"name": "mast:refuses", "value": "TLSv1.0"},
                      by_ref["dp1/probe/10.0.0.1:443"]["properties"])
        self.assertIn("dp1/probe/10.0.0.1:443", dependencies[
            "dp1/{}/HTTPSSourceProtocolHandler/lab-https".format(DOMAIN)])
        # A private key has the algorithm and size of the certificate
        # that an identification credential pairs it with; a key that
        # none pairs has neither
        material = by_ref["dp1/{}/CryptoKey/lab-server-key".format(DOMAIN)][
            "cryptoProperties"]["relatedCryptoMaterialProperties"]
        self.assertEqual(material, {"type": "private-key",
                                    "algorithmRef": "algorithm/RSA-2048",
                                    "size": 2048})
        self.assertEqual(by_ref["dp1/{}/CryptoKey/lab-old-key".format(DOMAIN)][
            "cryptoProperties"]["relatedCryptoMaterialProperties"],
            {"type": "private-key"})
        # The cipher suites of a profile have their IANA names
        # and the algorithms and IANA code of each, all in the document
        found = by_ref["dp1/{}/SSLServerProfile/lab-server-profile".format(
            DOMAIN)]["cryptoProperties"]["protocolProperties"]["cipherSuites"]
        self.assertTrue(found)
        for suite in found:
            self.assertTrue(suite["name"].startswith("TLS_"))
            self.assertEqual(len(suite["identifiers"]), 2)
            self.assertTrue(suite["algorithms"])
            self.assertTrue(set(suite["algorithms"]) <= set(by_ref))
        # The findings, each on what it is about
        vulnerabilities = document["vulnerabilities"]
        self.assertEqual(len(vulnerabilities), len(snap["findings"]))
        refs = set(by_ref)
        for item in vulnerabilities:
            self.assertIn(item["affects"][0]["ref"], refs)
            self.assertEqual(item["source"], {"name": "MAST posture rules"})
        self.assertEqual(vulnerabilities[0]["analysis"]["response"],
                         ["will_not_fix"])
        self.assertIn("the partner moves in January",
                      vulnerabilities[0]["analysis"]["detail"])

    def test_an_object_that_the_configuration_names_but_has_not(self):
        from mast.crypto import export
        found = self.collect(FakeAppliance())
        key = (DOMAIN, "SSLServerProfile", "lab-server-profile")
        found["objects"][key]["attrs"] = dict(
            found["objects"][key]["attrs"],
            Valcred={"class": "CryptoValCred", "name": "system-valcred"})
        snapshot_id = inventory.save(registry.by_name("dp1").id, found, T0)
        document = export.cbom(export.load(snapshot_id))
        self.assertEqual(cyclonedx_errors(document), [])
        by_ref = {c["bom-ref"]: c for c in document["components"]}
        dependencies = {d["ref"]: d["dependsOn"]
                        for d in document["dependencies"]}
        missing = "dp1/{}/CryptoValCred/system-valcred".format(DOMAIN)
        self.assertIn({"name": "mast:stateReason",
                       "value": "not in the configuration"},
                      by_ref[missing]["properties"])
        self.assertIn(missing, dependencies[
            "dp1/{}/SSLServerProfile/lab-server-profile".format(DOMAIN)])

    def test_the_security_level_of_each_key_exchange_group(self):
        from mast.crypto.export import _group_properties
        for group, level in (("X25519MLKEM768", 3), ("SecP256r1MLKEM768", 3),
                             ("SecP384r1MLKEM1024", 5), ("MLKEM512", 1),
                             ("mlkem1024", 5)):
            with self.subTest(group=group):
                self.assertEqual(
                    _group_properties(group)["nistQuantumSecurityLevel"], level)
        for group in ("X25519", "secp384r1", "", None):
            with self.subTest(group=group):
                self.assertEqual(_group_properties(group),
                                 {"primitive": "key-agree"})

    def test_the_parts_of_each_cipher_suite(self):
        from mast.crypto import suites
        # The names of DataPower, OpenSSL and IANA
        for name, iana in (
                ("ECDHE_RSA_WITH_AES_256_GCM_SHA384",
                 "TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384"),
                ("AES_256_GCM_SHA384", "TLS_AES_256_GCM_SHA384"),
                ("ECDHE-RSA-AES256-GCM-SHA384",
                 "TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384"),
                ("SSL_RSA_WITH_3DES_EDE_CBC_SHA",
                 "TLS_RSA_WITH_3DES_EDE_CBC_SHA"),
                ("TLS_AES_128_GCM_SHA256", "TLS_AES_128_GCM_SHA256")):
            with self.subTest(name=name):
                self.assertEqual(suites.iana_name(name), iana)
        self.assertEqual(suites.identifiers(
            "TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384"), ["0xC0", "0x30"])
        self.assertEqual(suites.identifiers("TLS_NOT_A_SUITE"), [])
        names = lambda suite: [a[:2] for a in suites.algorithms(suite)]
        self.assertEqual(names("TLS_ECDHE_ECDSA_WITH_AES_128_GCM_SHA256"), [
            ("ECDHE", "key-agree"), ("ECDSA", "signature"),
            ("AES-128-GCM", "ae"), ("SHA-256", "hash")])
        # RSA key transport: no signature, and HMAC for a CBC cipher
        self.assertEqual(names("TLS_RSA_WITH_3DES_EDE_CBC_SHA"), [
            ("RSA", "pke"), ("3DES-EDE-CBC", "block-cipher"),
            ("HMAC-SHA1", "mac")])
        self.assertEqual(names("TLS_DHE_DSS_WITH_AES_256_CBC_SHA256"), [
            ("DHE", "key-agree"), ("DSA", "signature"),
            ("AES-256-CBC", "block-cipher"), ("HMAC-SHA256", "mac")])
        # TLS 1.3 names only the cipher and the hash
        self.assertEqual(names("TLS_CHACHA20_POLY1305_SHA256"), [
            ("ChaCha20-Poly1305", "ae"), ("SHA-256", "hash")])
        self.assertEqual(names("TLS_RSA_WITH_NULL_SHA"), [
            ("RSA", "pke"), ("HMAC-SHA1", "mac")])
        for name in ("TLS_bogus", "bogus", "", None, "TLS_PSK_WITH_AES"):
            with self.subTest(name=name):
                self.assertEqual(suites.algorithms(name), [])

    def test_each_format_through_the_queue(self):
        import csv
        import json
        import openpyxl
        directory = tempfile.mkdtemp(dir=self.tmp)
        for name in ("cbom", "xlsx", "csv"):
            out = os.path.join(directory, "inventory")
            job = jobs.submit("core.crypto-export", {"format": name, "out_file": out,
                                                "snapshot": self.first})
            jobs.run_next("w1")
            self.assertEqual(jobs.get(job).status, jobs.SUCCEEDED,
                             jobs.get(job).error)
            path = out + inventory_export().FORMATS[name]
            with open(path, "rb") as fin:
                raw = fin.read()
            for secret in (PLAINTEXT_PASSWORD.encode(), ALIAS_PASSWORD.encode()):
                self.assertNotIn(secret, raw)
            if name == "cbom":
                self.assertEqual(cyclonedx_errors(json.loads(raw)), [])
            elif name == "xlsx":
                book = openpyxl.load_workbook(path)
                self.assertEqual(book.sheetnames,
                                 ["Summary", "Certificates", "Keys",
                                  "Credentials", "TLS profiles",
                                  "Listeners", "Files", "Findings",
                                  "TLS endpoints"])
                self.assertEqual(book["Certificates"].max_row, 4)
                self.assertIn("Listening", next(book["Listeners"].values))
                # The summary says what each sheet has of the snapshot
                head, row = list(book["Summary"].values)
                summary = dict(zip(head, row))
                self.assertEqual((summary["Target"], summary["Snapshot"],
                                  summary["Certificates"]),
                                 ("dp1", self.first, 3))
            else:
                with open(path, newline="") as fin:
                    found = list(csv.reader(fin))
                self.assertEqual(found[0][:3], ["Target", "Scope", "Name"])
                self.assertEqual(sorted(r[2] for r in found[1:]),
                                 ["lab-ca", "lab-old-cert", "lab-server-cert"])

    def test_nothing_to_export(self):
        with self.assertRaises(Exception):
            jobs.submit("core.crypto-export", {"format": "pdf"})
        registry.remove("dp1")
        job = jobs.submit("core.crypto-export", {"format": "csv"})
        jobs.run_next("w1")
        self.assertIn("no snapshot", jobs.get(job).error)


def inventory_export():
    from mast.crypto import export
    return export
