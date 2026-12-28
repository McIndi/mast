# -*- coding: utf-8 -*-
# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""Unit tests of the support bundle (mast.support and `mast support
export`): what is in it, what is not, and that it is made even when the
database does not answer."""
import contextlib
import io
import json
import os
import stat
import time
import unittest
import zipfile
from unittest import mock

from mast import support
from mast.support import cli as support_cli
from mast.testsuite.unit.test_mast_jobs import SqliteCase, submit

PASSWORD = "Hunter2-Secret"
TOKEN = "mast_7_" + "x" * 43
KEY = ("-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASC\n"
       "-----END PRIVATE KEY-----")
LOG = """'level'='INFO'; 'message'='login with 'password'='{p}''
'level'='DEBUG'; 'message'='Authorization: Basic dXNlcjpwYXNzd29yZA=='
'level'='DEBUG'; 'message'='Result: Password:'
'level'='INFO'; 'message'='the next line stays'
'level'='DEBUG'; 'message'='token {t} and https://ops:{p}@dp1/x'
'level'='DEBUG'; 'message'='<dp:file name="cert:///k.pem">{blob}</dp:file>'
{key}
'level'='INFO'; 'message'='done'
""".format(p=PASSWORD, t=TOKEN, key=KEY, blob="QUJD" * 100)


class TestRedact(unittest.TestCase):

    def test_secrets_are_redacted(self):
        found = support.redact(LOG)
        for secret in (PASSWORD, TOKEN, "dXNlcjpwYXNzd29yZA", "MIIEvQ",
                       "QUJDQUJD"):
            self.assertNotIn(secret, found)
        self.assertIn("**REDACTED 400 characters**", found)

    def test_the_whole_value_of_an_option_of_a_command_line(self):
        for line, expected in (
                ('--password "a secret with spaces" -n',
                 "--password **REDACTED** -n"),
                ("--password 'a secret with spaces' -n",
                 "--password **REDACTED** -n"),
                ("--password a\\ secret\\ with\\ spaces -n",
                 "--password **REDACTED** -n"),
                ('--password="a secret with spaces" -n',
                 "--password=**REDACTED** -n"),
                ('--password "a \\"secret\\" with spaces" -n',
                 "--password **REDACTED** -n")):
            self.assertEqual(support.redact(line), expected, line)

    def test_the_credentials_of_an_appliance(self):
        for line in ("-a prod -c admin:{} -n", "-a prod -c 'admin:{} x' -n",
                     "-a prod --credentials admin:{} -n",
                     "-a prod --credentials=admin:{} -n"):
            found = support.redact(line.format(PASSWORD))
            self.assertNotIn(PASSWORD, found)
            self.assertTrue(found.startswith("-a prod -"), found)
            self.assertTrue(found.endswith("**REDACTED** -n"), found)
        # Not a -c inside a word, nor an option for a value
        for line in ("-n nightly-c foo", "-c -n"):
            self.assertEqual(support.redact(line), line)

    def test_a_redaction_stays_on_its_line(self):
        found = support.redact(LOG).splitlines()
        self.assertEqual(found[2], "'level'='DEBUG'; 'message'='Result: "
                                   "Password:'")
        self.assertEqual(found[3], "'level'='INFO'; 'message'='the next "
                                   "line stays'")
        self.assertEqual(found[-1], "'level'='INFO'; 'message'='done'")

    def test_what_is_not_a_secret_stays(self):
        for text in ("cliff changed their password, from 127.0.0.1",
                     "method: GET, url: /account/password, client: x",
                     '"secret": false'):
            self.assertEqual(support.redact(text), text)

    def test_a_long_text_without_a_url_is_fast(self):
        for text in ("a" * 200000, "a://" * 50000, "a://u:" * 50000):
            start = time.monotonic()
            support.redact(text)
            self.assertLess(time.monotonic() - start, 1.0)

    def test_the_password_of_a_url(self):
        self.assertEqual(
            support.redact("see https://ops:{}@dp1/x".format(PASSWORD)),
            "see https://ops:**REDACTED**@dp1/x")

    def test_a_long_user_or_scheme_is_still_redacted(self):
        for url in ("https://{}:{}@dp1/x".format("u" * 300, PASSWORD),
                    "{}://ops:{}@dp1/x".format("s" * 40, PASSWORD),
                    "{}://{}:{}@dp1/x".format("s" * 40, "u" * 300,
                                              PASSWORD)):
            found = support.redact("see " + url)
            self.assertNotIn(PASSWORD, found)
            self.assertIn(":**REDACTED**@dp1/x", found)
        # What the pattern did not redact before stays
        for text in ("https://dp1/x:y@z", "ftp://host:22/path",
                     "https://ops:@dp1", "1://ops:p@dp1"):
            self.assertEqual(support.redact(text), text, text)

    def test_two_urls_and_a_scheme_after_a_failed_one(self):
        self.assertEqual(
            support.redact("a://u:p://x b://c:d@e f://g:h@i"),
            "a://u:p://x b://c:**REDACTED**@e f://g:**REDACTED**@i")

    def test_a_text_over_the_cap_is_cut_at_a_line(self):
        cap = support.MAX_REDACT_CHARS
        found = support.redact("a" * 10 + "\n" + "b" * cap)
        self.assertEqual(found, "a" * 10 + support.TRUNCATED)
        # No complete line fits: only the marker
        self.assertEqual(support.redact("a" * (cap + 10)),
                         "**TRUNCATED**")
        self.assertEqual(support.redact(("a b " * cap)[:cap + 10]),
                         "**TRUNCATED**")

    def test_the_cap_inside_a_quoted_secret_field_drops_the_line(self):
        cap = support.MAX_REDACT_CHARS
        value = "Zq7-Synthetic-Value-9"
        for lead in range(5, 50, 7):
            field = '{"user": "x", "password": "' + value + '", "n": 1}'
            # The cap falls somewhere in the field
            text = "ok\n" + "x" * (cap - 3 - lead) + "\n" + field + "\n"
            found = support.redact(text)
            self.assertTrue(found.endswith(support.TRUNCATED), lead)
            self.assertTrue(found.startswith("ok\n"), lead)
            for part in (value, value[:4], "Synthetic"):
                self.assertNotIn(part, found)
            self.assertNotIn("password", found)

    def test_a_secret_at_the_cap_is_masked_and_the_marker_stays(self):
        cap = support.MAX_REDACT_CHARS
        for secret_line in (
                "password=" + PASSWORD,
                "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkq\n"
                "-----END PRIVATE KEY-----",
                "https://ops:{}@dp1/x".format(PASSWORD),
                "token {}".format(TOKEN),
                "blob " + "QUJD" * 100):
            for lead in (cap - 20, cap - 5, cap - 1, cap):
                text = "x" * lead + "\n" + secret_line + "\n" + "y" * 50
                found = support.redact(text)
                self.assertTrue(found.endswith(support.TRUNCATED), lead)
                for part in ("Hunter2", "MIIEvQ", "QUJDQUJD", "mast_7_x"):
                    self.assertNotIn(part, found)
        # A secret that fits is masked, then the rest is cut
        text = "password=" + PASSWORD + "\n" + "x" * cap
        found = support.redact(text)
        self.assertEqual(found, "password=**REDACTED**" + support.TRUNCATED)
        # An open private key at the end of what is read cannot swallow
        # the marker
        text = "k\n-----BEGIN PRIVATE KEY-----\n" + "M" * cap
        self.assertTrue(support.redact(text).endswith(support.TRUNCATED))


class BundleCase(SqliteCase):

    known_targets = ("dp1",)

    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.tmp, "home")
        for where in ("etc/default", "etc/local", "var/log/mast/20261206",
                      "var/log/mast/20261101", "var/run"):
            os.makedirs(os.path.join(self.home, where))
        self.write("etc/default/jobs.conf",
                   "[worker]\n# Jobs at a time\nconcurrency = 1\n"
                   "[secrets]\nkey_file = etc/local/jobs.key\n")
        self.write("etc/local/jobs.conf", "[worker]\nconcurrency = 2\n")
        self.write("etc/local/jobs.key", "THE-KEY-ITSELF")
        self.write("etc/local/server.conf", "[server]\npassword = {}\n"
                   .format(PASSWORD))
        self.write("etc/crontab", "0 1 * * * mast x --password {p}\n"
                   "0 2 * * * mast datapower normal-backup -a prod -c "
                   "admin:{p} -n\n".format(p=PASSWORD))
        self.write("var/log/mast/20261206/mast.jobs-1.log", LOG)
        old = self.write("var/log/mast/20261101/mast.jobs-0.log", "old\n")
        then = time.time() - 40 * 86400
        os.utime(old, (then, then))
        patch = mock.patch("mast.config.MAST_HOME", self.home)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, name, text):
        path = os.path.join(self.home, name)
        # newline="": the same bytes on Windows (no \r\n)
        with open(path, "w", newline="") as out:
            out.write(text)
        return path

    def bundle(self, **kwargs):
        buffer = io.BytesIO()
        manifest = support.build(buffer, **kwargs)
        buffer.seek(0)
        archive = zipfile.ZipFile(buffer)
        return manifest, {name: archive.read(name).decode()
                          for name in archive.namelist()}


class TestBuild(BundleCase):

    def test_what_is_in_a_bundle(self):
        manifest, files = self.bundle(by="alice")
        self.assertEqual(manifest["problems"], [])
        self.assertEqual(manifest["made_by"], "alice")
        self.assertEqual(set(files) - {"manifest.json"}, {
            c["name"] for c in manifest["contents"]})
        self.assertIn("logs/mast/20261206/mast.jobs-1.log", files)
        # Older than the days of the bundle
        self.assertNotIn("logs/mast/20261101/mast.jobs-0.log", files)
        self.assertIn("Do not attach it to a public issue",
                      files["README.txt"].replace("\n", " "))
        config = json.loads(files["config.json"])
        found = {(e["file"], e["section"], e["option"]): e
                 for e in config["files"]}
        self.assertEqual(found["jobs.conf", "worker", "concurrency"]["value"],
                         "2")
        self.assertEqual(config["local_files"], ["jobs.conf", "jobs.key",
                                                 "server.conf"])
        targets = json.loads(files["targets.json"])
        self.assertEqual([(t["name"], t["kind"]) for t in targets],
                         [("dp1", "endpoint")])
        health = json.loads(files["health.json"])
        self.assertEqual(health["counts"]["targets"], 1)
        self.assertFalse(health["daemon"]["running"])
        self.assertIn("core", health["database"]["revisions"])
        self.assertIn("packages", json.loads(files["system.json"]))

    def test_no_secret_is_in_a_bundle(self):
        _, files = self.bundle()
        everything = "\n".join(files.values())
        for secret in (PASSWORD, TOKEN, "THE-KEY-ITSELF", "MIIEvQ",
                       "dXNlcjpwYXNzd29yZA"):
            self.assertNotIn(secret, everything)
        self.assertIn("--password **REDACTED**", files["crontab.txt"])
        self.assertIn("-a prod -c **REDACTED** -n", files["crontab.txt"])
        # Also without the logs
        _, files = self.bundle(logs=False)
        self.assertNotIn(PASSWORD, files["crontab.txt"])

    def test_the_jobs(self):
        from sqlalchemy import update
        from mast.jobs import db
        from mast.jobs.models import Job
        failed = submit("dp1", credentials=["admin:" + PASSWORD])
        submit("dp1")
        with db.session() as session:
            session.execute(update(Job).where(Job.id == failed).values(
                status="failed", error="refused: password={}".format(
                    PASSWORD)))
        manifest, files = self.bundle()
        health = json.loads(files["health.json"])
        self.assertEqual({r["status"]: r["jobs"]
                          for r in health["jobs_by_status"]},
                         {"failed": 1, "queued": 1})
        self.assertEqual([(r["id"], r["error"])
                          for r in health["recent_failures"]],
                         [(failed, "refused: password=**REDACTED**")])
        # Not the parameters of a job
        self.assertNotIn(PASSWORD, "\n".join(files.values()))

    def test_without_logs_and_with_more_days(self):
        manifest, files = self.bundle(logs=False)
        self.assertFalse(any(n.startswith("logs/") for n in files))
        _, files = self.bundle(days=30)
        self.assertNotIn("logs/mast/20261101/mast.jobs-0.log", files)
        for days in (0, 31, "3", True):
            with self.assertRaises(ValueError):
                support.build(io.BytesIO(), days=days)

    def test_the_end_of_a_big_log(self):
        self.write("var/log/mast/20261206/big.log",
                   "".join("line {}\n".format(n) for n in range(100000)))
        with mock.patch.object(support, "FILE_BYTES", 1000):
            _, files = self.bundle()
        found = files["logs/mast/20261206/big.log"]
        self.assertTrue(found.startswith("[The first "))
        self.assertTrue(found.endswith("line 99999\n"))
        self.assertLess(len(found), 1100)

    def test_the_logs_stop_at_the_total(self):
        with mock.patch.object(support, "TOTAL_BYTES", 10):
            manifest, files = self.bundle()
        self.assertEqual(sum(n.startswith("logs/") for n in files), 1)
        self.assertEqual(manifest["problems"], [])
        self.write("var/log/mast/20261206/second.log", "more " * 10 + "\n")
        with mock.patch.object(support, "TOTAL_BYTES", 10):
            manifest, files = self.bundle()
        self.assertIn("1 older log files are left out", manifest["problems"][0])

    def test_a_database_that_does_not_answer(self):
        with mock.patch("mast.jobs.db.engine",
                        side_effect=RuntimeError("no database")):
            manifest, files = self.bundle()
        self.assertIn("health.json", files)
        self.assertIn("logs/mast/20261206/mast.jobs-1.log", files)
        self.assertTrue(any(p.startswith("workers: RuntimeError: no database")
                            for p in manifest["problems"]))
        self.assertNotIn("targets.json", files)


class TestWrite(BundleCase):

    def test_write_and_the_command(self):
        path, _ = support.write(days=1)
        self.assertTrue(path.startswith(os.path.join(self.home, "var",
                                                     "support")))
        if os.name == "posix":
            # No POSIX modes on Windows: the file has the access list of its folder
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with self.assertRaises(ValueError):
            support.write(path)
        out = os.path.join(self.tmp, "b.zip")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(support_cli.program(
                ["export", "-o", out, "--no-logs", "-d", "2"]), 0)
        self.assertIn("Wrote " + out, printed.getvalue())
        self.assertIn("do not attach it to a public issue",
                      printed.getvalue())
        with zipfile.ZipFile(out) as archive:
            manifest = json.loads(archive.read("manifest.json"))
        self.assertEqual((manifest["days"], manifest["logs"]), (2, False))
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.assertEqual(support_cli.program(["export", "-o", out]), 1)
        self.assertIn("exists already", errors.getvalue())
        self.assertFalse([n for n in os.listdir(self.tmp)
                          if n.endswith(".part")])


if __name__ == "__main__":
    unittest.main()
