# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
Unit tests for `mast datapower ssh` (`mast_datapower.ssh.interactive`)
and the SSH login of `DataPower`.
"""
import os
import tempfile
import time
import unittest
from unittest import mock

from mast import jobs, registry
from mast.credentials import store as credentials
from mast.terminal.shell import is_password_prompt
from mast.testsuite.unit.test_mast_credentials import ADMIN, role_users
from mast.testsuite.unit.web_helpers import WebCase

PASSWORD = "Pw-of-the-login-7"


class TestMastSsh(WebCase):
    """mast datapower ssh on the command line: --credential, and a line typed at
    a password prompt."""

    def setUp(self):
        super().setUp()
        role_users(self)
        key_file = os.path.join(tempfile.mkdtemp(dir=self.tmp), "k")
        patcher = mock.patch("mast.jobs.config.credentials_key_file",
                             return_value=key_file)
        patcher.start()
        self.addCleanup(patcher.stop)
        registry.add("dp1", "datapower", "10.0.0.1")
        credentials.create("changer", "admin", PASSWORD, "change", ["dp1"],
                           principal=ADMIN)
        credentials.create("collector", "reader", PASSWORD, "collect",
                           ["dp1"], principal=ADMIN)

    def recorder(self, name):
        from mast_datapower.ssh.interactive import _Recorder
        return _Recorder(name, ["dp1"])

    def test_a_stored_credential_needs_change_and_a_pinned_host_key(self):
        with self.assertRaises(jobs.Forbidden) as caught:
            self.recorder("changer")
        self.assertIn("not pinned: dp1", str(caught.exception))
        registry.pin("dp1", "ssh", "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKq0nO"
                         "D5u6bKLmP8nkdLqyKKUvG9SkGKDYS2Hh6S1hHi", "admin")
        with self.assertRaises(jobs.Forbidden):
            self.recorder("collector")
        recorder = self.recorder("changer")
        self.assertEqual(recorder.credentials, ["admin:" + PASSWORD])
        self.assertEqual([u.job_id for u in credentials.uses("changer")],
                         [recorder.job_id])
        recorder.line("show clock\n")
        recorder.line("Typed-secret\n", secret=True)
        recorder.line("echo {}\n".format(PASSWORD))
        recorder.finish()
        job = jobs.get(recorder.job_id)
        self.assertEqual((job.command, job.status),
                         ("datapower.terminal", jobs.SUCCEEDED))
        events = [e.message for e in jobs.events(recorder.job_id)]
        self.assertIn("> show clock", events)
        self.assertIn("> ********", events)
        self.assertIn("> echo ********", events)
        self.assertNotIn("Typed-secret", "\n".join(events))

    def test_a_secret_line_is_not_logged(self):
        import logging
        from mast_datapower.datapower import DataPower

        class Channel(object):
            def __init__(self):
                self.sent = []
                self.answer = []

            def sendall(self, text):
                self.sent.append(text)
                self.answer = [b"\r\nxi52# "]

            def recv_ready(self):
                return bool(self.answer)

            def recv(self, size):
                return self.answer.pop(0)

        appliance = DataPower("dp1", "admin:" + PASSWORD)
        appliance._ssh_conn = Channel()
        records = []
        handler = logging.Handler()
        handler.emit = records.append
        loggers = [logging.getLogger(n) for n in
                   ("audit", "DataPower.dp1", "DataPower.10.0.0.1")]
        for logger in loggers:
            logger.addHandler(handler)
            self.addCleanup(logger.removeHandler, handler)
        with mock.patch.object(DataPower, "ssh_is_connected",
                               return_value=True):
            appliance.ssh_issue_command("Typed-secret", secret=True)
        self.assertEqual(appliance._ssh_conn.sent, ["Typed-secret\n"])
        logged = "\n".join(r.getMessage() for r in records)
        self.assertIn("********", logged)
        self.assertNotIn("Typed-secret", logged)

    def test_a_password_in_the_response_is_not_logged(self):
        import logging
        from mast_datapower.datapower import DataPower

        class Channel(object):
            def __init__(self):
                self.answer = []

            def sendall(self, text):
                self.answer = [("\r\necho " + PASSWORD + "\r\nxi52# ")
                               .encode()]

            def recv_ready(self):
                return bool(self.answer)

            def recv(self, size):
                return self.answer.pop(0)

        records = self.capture()
        appliance = DataPower("dp1", "admin:" + PASSWORD)
        appliance._ssh_conn = Channel()
        with mock.patch.object(DataPower, "ssh_is_connected",
                               return_value=True):
            appliance.ssh_issue_command("show clock")
        logged = "\n".join(r.getMessage() for r in records)
        self.assertIn("echo ********", logged)
        self.assertNotIn(PASSWORD, logged)

    def capture(self):
        """The records of every logger that the SSH methods use, at the
        lowest level (the debug level of the whole logging)."""
        import logging
        records = []
        handler = logging.Handler()
        handler.emit = records.append
        for name in ("audit", "debug", "ssh", "DataPower.dp1",
                     "DataPower.10.0.0.1"):
            logger = logging.getLogger(name)
            old = logger.level
            logger.setLevel(logging.DEBUG)
            logger.addHandler(handler)
            self.addCleanup(logger.setLevel, old)
            self.addCleanup(logger.removeHandler, handler)
        return records

    def test_a_response_and_a_typed_secret_are_in_no_log_level(self):
        import logging
        from mast_datapower.datapower import DataPower

        class Channel(object):
            def __init__(self):
                self.answer = []

            def sendall(self, text):
                self.answer = [("\r\necho {}\r\nxi52# ".format(
                    PASSWORD)).encode()]

            def recv_ready(self):
                return bool(self.answer)

            def recv(self, size):
                return self.answer.pop(0)

        records = self.capture()
        appliance = DataPower("dp1", "admin:" + PASSWORD)
        appliance._ssh_conn = Channel()
        with mock.patch.object(DataPower, "ssh_is_connected",
                               return_value=True):
            appliance.ssh_issue_command("show clock")
            appliance.ssh_issue_command("Typed-Secret-4", secret=True)
        # The two helpers that return what the appliance said
        with mock.patch.object(
                DataPower, "ssh_issue_command",
                return_value="echo " + PASSWORD), \
                mock.patch.object(DataPower, "ssh_connect"), \
                mock.patch.object(DataPower, "ssh_disconnect"):
            appliance.ssh_add_rbm_fallback(["bob"])
            appliance.ssh_del_rbm_fallback(["bob"])
        self.assertTrue(records)
        for level in (logging.DEBUG, logging.INFO, logging.WARNING):
            with self.subTest(level=level):
                logged = "\n".join(r.getMessage() for r in records
                                   if r.levelno >= level)
                self.assertNotIn(PASSWORD, logged)
                self.assertNotIn("Typed-Secret-4", logged)

    def test_ssh_finished_command_does_not_log_the_response(self):
        from mast_datapower.datapower import DataPower
        records = self.capture()
        appliance = DataPower("dp1", "admin:" + PASSWORD)
        channel = mock.Mock()
        channel.recv_ready.return_value = False
        appliance._ssh_conn = channel
        self.assertTrue(appliance.ssh_finished_command(
            "\nsecret-in-response-3\nxi52#"))
        logged = "\n".join(r.getMessage() for r in records)
        self.assertIn("ssh_finished_command", logged)
        self.assertNotIn("secret-in-response-3", logged)

    def test_a_timeout_does_not_name_a_typed_secret(self):
        from mast_datapower.datapower import DataPower
        records = self.capture()
        appliance = DataPower("dp1", "admin:" + PASSWORD)
        channel = mock.Mock()
        channel.recv_ready.return_value = False
        appliance._ssh_conn = channel
        with mock.patch.object(DataPower, "ssh_is_connected",
                               return_value=True), \
                mock.patch("mast_datapower.datapower.DataPower.sleep"):
            with self.assertRaises(Exception) as caught:
                appliance.ssh_issue_command(PASSWORD, timeout=0)
        self.assertNotIn(PASSWORD, str(caught.exception))
        self.assertNotIn(PASSWORD, "\n".join(
            r.getMessage() for r in records))

    def test_the_response_to_a_secret_line_is_in_no_log_or_history(self):
        import logging
        from mast_datapower.datapower import DataPower
        secret = "Syn-Typed-Secret-8"

        class Channel(object):
            def __init__(self):
                self.answer = []

            def sendall(self, text):
                # Only a line of the secret is echoed back
                echo = secret if secret in text else "12:00"
                self.answer = [("\r\necho {}\r\nxi52# ".format(
                    echo)).encode()]

            def recv_ready(self):
                return bool(self.answer)

            def recv(self, size):
                return self.answer.pop(0)

        records = self.capture()
        appliance = DataPower("dp1", "admin:" + PASSWORD)
        appliance._ssh_conn = Channel()
        with mock.patch.object(DataPower, "ssh_is_connected",
                               return_value=True), \
                mock.patch("mast_datapower.datapower.DataPower.transcript"
                           ) as transcript:
            answer = appliance.ssh_issue_command(secret, secret=True)
            appliance.ssh_issue_command("show clock")
        # The caller still has the response
        self.assertIn(secret, answer)
        kept = [c for c in transcript.add.call_args_list
                if c.args[2] == "********"]
        self.assertEqual(len(kept), 1)
        self.assertNotIn(secret, repr(kept))
        self.assertIn("characters", repr(kept))
        logged = [r for r in records if "Syn-Typed" not in r.getMessage()]
        for level in (logging.DEBUG, logging.INFO, logging.WARNING):
            with self.subTest(level=level):
                text = "\n".join(r.getMessage() for r in records
                                if r.levelno >= level)
                self.assertNotIn(secret, text)
        # The responses of a line that is not secret are still logged
        # (masked): the log of the command is not empty
        self.assertTrue(any("echo 12:00" in r.getMessage()
                            for r in records))
        self.assertTrue(logged)

    def run_session(self, input_file=None, recorder=None):
        """_main with a secret typed (or read from `input_file`) at a
        password prompt, and the appliance echoing it back. Returns the
        text that reached the display and the records of the logs."""
        from mast_datapower.ssh import interactive
        self.secret = "Syn-Typed-Secret-8"
        records = self.capture()
        shown = []
        self.asked = []
        self.prompt = "syn-prompt-7#"

        def ask(prompt):
            self.asked.append(prompt)
            raise SystemExit

        params = mock.Mock(domain="default", input_file=input_file,
                           timeout=5)
        with mock.patch.object(interactive, "initialize_appliances",
                               return_value=("Password: ", "Password: ",
                                             True, False)), \
                mock.patch.object(interactive, "getpass",
                                  return_value=self.secret), \
                mock.patch.object(
                    interactive, "issue_command",
                    return_value=["echo " + self.secret + "\n"
                                  + self.prompt + " "]), \
                mock.patch.object(interactive, "display_output",
                                  side_effect=shown.append), \
                mock.patch("builtins.input", side_effect=ask):
            with self.assertRaises(SystemExit):
                interactive._main(params, mock.Mock(), recorder)
        return "".join(shown), records

    def check_the_secret_is_nowhere(self, shown, records):
        import logging
        self.assertNotIn(self.secret, shown)
        self.assertIn("characters", shown)
        # The prompt that the appliance sent after the secret is not
        # shown, logged or given to the next input
        self.assertNotIn("syn-prompt-7", shown)
        self.assertNotIn("syn-prompt-7", "\n".join(
            r.getMessage() for r in records))
        self.assertEqual(self.asked, ["[appliance]> "])
        self.assertTrue(any("Found output" in r.getMessage()
                            for r in records))
        for level in (logging.DEBUG, logging.INFO, logging.WARNING):
            with self.subTest(level=level):
                self.assertNotIn(self.secret, "\n".join(
                    r.getMessage() for r in records if r.levelno >= level))

    def test_the_session_shows_and_logs_only_the_size_of_a_secret_response(
            self):
        shown, records = self.run_session()
        self.check_the_secret_is_nowhere(shown, records)

    def test_a_line_of_the_input_file_is_handled_like_a_typed_line(self):
        path = os.path.join(tempfile.mkdtemp(dir=self.tmp), "in.txt")
        with open(path, "w") as handle:
            handle.write("Syn-Typed-Secret-8\n")
        recorder = mock.Mock()
        shown, records = self.run_session(path, recorder)
        self.check_the_secret_is_nowhere(shown, records)
        self.assertIn("[appliance]> ", shown)
        self.assertEqual(recorder.line.call_args.kwargs, {"secret": True})
        self.assertNotIn("Found command: Syn-Typed", "\n".join(
            r.getMessage() for r in records))

    def test_a_secret_is_asked_if_any_appliance_asks_for_a_password(self):
        from mast_datapower.ssh import interactive
        secret = "Syn-Typed-Secret-8"
        records = self.capture()
        calls = []
        answers = [["12:00\nxi52#", "Password:"],
                   ["echo " + secret + "\nsyn-prompt-7#",
                    "echo " + secret + "\nsyn-prompt-7#"]]

        def issue(command, env, timeout=60, secret=False):
            calls.append((command, secret))
            return answers.pop(0)

        asked = []

        def ask(prompt):
            asked.append(("input", prompt))
            if len(asked) == 1:
                return "show clock"
            raise SystemExit

        def hidden(prompt):
            asked.append(("getpass", prompt))
            return secret

        env = mock.Mock()
        env.appliances = [mock.Mock(hostname="dp1"),
                          mock.Mock(hostname="dp2")]
        shown = []
        params = mock.Mock(domain="default", input_file=None, timeout=5)
        with mock.patch.object(interactive, "initialize_appliances",
                               return_value=("xi52# ", "xi52# ",
                                             False, False)), \
                mock.patch.object(interactive, "getpass", hidden), \
                mock.patch.object(interactive, "issue_command", issue), \
                mock.patch.object(interactive, "display_output",
                                  side_effect=shown.append), \
                mock.patch("builtins.input", ask):
            with self.assertRaises(SystemExit):
                interactive._main(params, env, None)
        # The password was asked for with no echo, and sent as a secret
        # to both appliances, though the merged prompt is not a password
        # prompt
        self.assertEqual(calls, [("show clock", False), (secret, True)])
        self.assertEqual(asked, [("input", "xi52# "),
                                 ("getpass", "Password: "),
                                 ("input", "[appliance]> ")])
        text = "".join(shown) + "\n".join(r.getMessage() for r in records)
        self.assertNotIn(secret, text)
        self.assertNotIn("syn-prompt-7", text)

    def run_startup(self, input_file=None):
        """_main with two appliances that answer the login with
        different prompts: only the second asks for a password. The first
        line (typed, or from `input_file`) is a synthetic secret."""
        from mast_datapower.ssh import interactive
        secret = "Syn-Typed-Secret-8"
        records = self.capture()
        calls, asked, shown = [], [], []
        one = mock.Mock(hostname="dp1", credentials="admin:pw-one")
        one.ssh_connect.return_value = "Welcome one\nsyn-prompt-7#"
        two = mock.Mock(hostname="dp2", credentials="admin:pw-two")
        two.ssh_connect.return_value = "Welcome two\nPassword:"
        env = mock.Mock()
        env.appliances = [one, two]
        env.each.return_value = [one, two]

        def issue(command, env, timeout=60, secret=False):
            calls.append((command, secret))
            return ["echo x\nsyn-prompt-7#"] * 2

        def hidden(prompt):
            asked.append(("getpass", prompt))
            return secret

        def ask(prompt):
            asked.append(("input", prompt))
            raise SystemExit

        params = mock.Mock(domain="default", input_file=input_file,
                           timeout=5)
        with mock.patch.object(interactive, "getpass", hidden), \
                mock.patch.object(interactive, "issue_command", issue), \
                mock.patch.object(interactive, "display_output",
                                  side_effect=shown.append), \
                mock.patch("builtins.input", ask):
            with self.assertRaises(SystemExit):
                interactive._main(params, env, None)
        # The startup display is what the first call of display_output
        # got: it names the appliances and has none of their prompts
        self.display = shown[0]
        self.assertEqual(
            self.display, "\n\ndp1\n----\n\nWelcome one\n\ndp2\n----\n\n"
                          "Welcome two\n\n")
        for prompt in ("syn-prompt-7", "Password:", "> "):
            self.assertNotIn(prompt, self.display)
        # The log has the length of each prompt, and whether it is
        # secret, not its text
        found = [r.getMessage() for r in records
                 if "Found prompt" in r.getMessage()]
        self.assertEqual(len(found), 2 if input_file else 1)
        for line in found:
            self.assertRegex(
                line, r"^Found prompt of \d+ characters, secret: (True|False)$")
        self.assertEqual(found[0], "Found prompt of 10 characters, "
                                   "secret: True")
        logged = "\n".join(r.getMessage() for r in records)
        for part in ("syn-prompt-7", "Password:"):
            self.assertNotIn(part, logged)
        text = "".join(shown) + "\n".join(r.getMessage() for r in records)
        self.assertNotIn(secret, text)
        return calls, asked, text, secret

    def test_a_password_prompt_of_one_appliance_at_the_start_is_secret(self):
        calls, asked, text, secret = self.run_startup()
        # Read with no echo, under the fixed prompt, and sent as a secret
        # to both appliances
        self.assertEqual(asked[0], ("getpass", "Password: "))
        self.assertEqual(calls, [(secret, True)])
        # Then the fixed prompt, not the one of the appliances
        self.assertEqual(asked[1], ("input", "[appliance]> "))
        self.assertNotIn("syn-prompt-7#" + " ", [a[1] for a in asked])

    def test_the_same_at_the_start_for_a_line_of_the_input_file(self):
        path = os.path.join(tempfile.mkdtemp(dir=self.tmp), "in.txt")
        with open(path, "w") as handle:
            handle.write("Syn-Typed-Secret-8\n")
        calls, asked, text, secret = self.run_startup(path)
        self.assertEqual(calls, [(secret + "\n", True)])
        # The only line asked for is after the file, under the fixed prompt
        self.assertEqual(asked, [("input", "[appliance]> ")])
        self.assertIn("[appliance]> ", text)
        self.assertNotIn("Found command: " + secret, text)

    def test_a_line_of_the_input_file_is_shown_when_it_is_not_secret(self):
        from mast_datapower.ssh import interactive
        path = os.path.join(tempfile.mkdtemp(dir=self.tmp), "in.txt")
        with open(path, "w") as handle:
            handle.write("show clock\n")
        shown = []
        params = mock.Mock(domain="default", input_file=path, timeout=5)
        with mock.patch.object(interactive, "initialize_appliances",
                               return_value=("xi52# ", "xi52# ",
                                             False, False)), \
                mock.patch.object(interactive, "issue_command",
                                  return_value=["12:00\nxi52# "]), \
                mock.patch.object(interactive, "display_output",
                                  side_effect=shown.append), \
                mock.patch("builtins.input", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                interactive._main(params, mock.Mock(), None)
        self.assertIn("12:00\nxi52# ", shown)

    def test_the_line_of_the_end_of_a_command_has_no_text_of_a_secret(self):
        from mast_datapower.datapower import DataPower
        secret = "Syn-Typed-Secret-8"

        class Channel(object):
            def __init__(self):
                self.answer = []

            def sendall(self, text):
                self.answer = [("\r\necho {} {}\r\nxi52# ".format(
                    secret, PASSWORD)).encode()]

            def recv_ready(self):
                return bool(self.answer)

            def recv(self, size):
                return self.answer.pop(0)

        records = self.capture()
        appliance = DataPower("dp1", "admin:" + PASSWORD)
        appliance._ssh_conn = Channel()
        with mock.patch.object(DataPower, "ssh_is_connected",
                               return_value=True):
            appliance.ssh_issue_command(secret, secret=True)
            appliance.ssh_issue_command("show " + PASSWORD)
        ends = [r.getMessage() for r in records
                if r.getMessage().startswith("Finished execution of "
                                             "ssh_issue_command")]
        self.assertEqual(len(ends), 2)
        for line in ends:
            self.assertEqual(
                line, "Finished execution of ssh_issue_command("
                      "'DataPower(dp1)')")

    def test_an_empty_password_does_not_mask_every_character(self):
        from mast_datapower.datapower import DataPower
        from mast_datapower.datapower.DataPower import _masked
        self.assertEqual(_masked("show clock", ""), "show clock")
        self.assertEqual(_masked("show clock", None), "show clock")
        self.assertEqual(_masked("echo s3cret", "s3cret"), "echo ********")

        class Channel(object):
            def __init__(self):
                self.sent = []
                self.answer = []

            def sendall(self, text):
                self.sent.append(text)
                self.answer = [b"\r\nxi52# "]

            def recv_ready(self):
                return bool(self.answer)

            def recv(self, size):
                return self.answer.pop(0)

        appliance = DataPower("dp1", "admin:")
        appliance._ssh_conn = Channel()
        with mock.patch.object(DataPower, "ssh_is_connected",
                               return_value=True):
            answer = appliance.ssh_issue_command("show clock")
        self.assertNotIn("********", answer)

    def test_rbm_fallback_names_are_checked_before_ssh(self):
        from mast_datapower.datapower import DataPower
        appliance = DataPower("dp1", "admin:" + PASSWORD)
        for method in (appliance.ssh_add_rbm_fallback,
                       appliance.ssh_del_rbm_fallback):
            for bad in ("bob\nwrite mem", "bob; x", "", "a" * 129,
                        ["ok", "bad\x1b"]):
                with self.subTest(method=method.__name__, bad=bad), \
                        mock.patch.object(DataPower, "ssh_connect") as connect, \
                        mock.patch.object(DataPower,
                                          "ssh_issue_command") as issue:
                    with self.assertRaises(ValueError):
                        method(bad)
                    connect.assert_not_called()
                    issue.assert_not_called()
        with mock.patch.object(DataPower, "ssh_connect"), \
                mock.patch.object(DataPower, "ssh_disconnect"), \
                mock.patch.object(DataPower, "ssh_issue_command",
                                  return_value="") as issue:
            appliance.ssh_add_rbm_fallback(["bob.smith@corp", "al-1_x"])
        self.assertIn(mock.call("fallback-user bob.smith@corp"),
                      issue.call_args_list)

    def test_a_domain_with_a_control_character_is_refused(self):
        from mast_datapower.datapower import DataPower
        appliance = DataPower("dp1", "admin:" + PASSWORD)
        with mock.patch("paramiko.SSHClient") as client:
            with self.assertRaisesRegex(ValueError, "control character"):
                appliance.ssh_connect(domain="dom\x1b[2J")
        client.return_value.connect.assert_not_called()

    def test_a_login_prompt_that_comes_late(self):
        # The banner comes first and "login:" 0.3 s later. The username
        # is sent only after the prompt, so each answer of the login is
        # read with its own line, and the welcome is not in the answer
        # of the first command.
        import sys
        from mast_datapower.datapower import DataPower
        module = sys.modules["mast_datapower.datapower.DataPower"]

        class Channel(object):
            def __init__(self):
                self.sent = []
                now = time.monotonic()
                self.chunks = [(now, b"Unauthorized access prohibited.\r\n"),
                               (now + 0.3, b"login: ")]

            def _due(self):
                return bool(self.chunks) and \
                    self.chunks[0][0] <= time.monotonic()

            def recv_ready(self):
                return self._due()

            def recv(self, size):
                if not self.chunks:
                    raise AssertionError("read with nothing to come")
                while not self._due():
                    time.sleep(0.01)
                return self.chunks.pop(0)[1]

            def sendall(self, text):
                self.sent.append(text)
                answers = {
                    "admin\n": [b"admin\r\n", b"Password: "],
                    PASSWORD + "\n": [
                        b"\r\n", b"Welcome to IBM DataPower Gateway "
                        b"console configuration.\r\n\r\nidg# "],
                }.get(text, [text.encode() + b"\r\n10:00:00\r\nidg# "])
                # It answers after what it still has to send, as the
                # appliance reads a line only at its prompt, and slower
                # than ssh_issue_command looks (every 0.25 s)
                start = max([time.monotonic()] +
                            [due for due, _ in self.chunks])
                self.chunks += [(start + 0.3 * (i + 1), answer)
                                for i, answer in enumerate(answers)]

        class Client(object):
            def set_missing_host_key_policy(self, policy):
                pass

            def connect(self, *args, **kwargs):
                pass

            def get_transport(self):
                return mock.Mock()

            def invoke_shell(self):
                # The clock of the banner starts here, not before the
                # configuration is read
                return Channel()

        appliance = DataPower("dp1", "admin:" + PASSWORD)
        with mock.patch.object(module.paramiko, "SSHClient", Client), \
                mock.patch.object(DataPower, "ssh_is_connected",
                                  return_value=True):
            banner = appliance.ssh_connect(timeout=10)
            clock = appliance.ssh_issue_command("show clock")
        self.assertEqual(appliance._ssh_conn.sent,
                         ["admin\n", PASSWORD + "\n", "show clock\n"])
        self.assertIn("Welcome", banner)
        self.assertTrue(banner.strip().endswith("idg#"), banner)
        self.assertFalse(is_password_prompt(banner))
        self.assertNotIn("Welcome", clock)
        self.assertIn("10:00:00", clock)

    def test_a_shell_without_a_terminal(self):
        # From the lab: DataPower 10.6.4 in a container ends the
        # connection when a terminal is asked for (it cannot chown
        # /dev/pts), and paramiko raises EOFError. MAST logs in again
        # and opens a shell without a terminal.
        import sys
        from mast_datapower.datapower import DataPower
        module = sys.modules["mast_datapower.datapower.DataPower"]
        calls = []

        class Channel(object):
            def __init__(self):
                self.sent = []
                self.out = [b"Unauthorized access prohibited.\nlogin: "]

            def invoke_shell(self):
                calls.append("shell")

            def recv_ready(self):
                return bool(self.out)

            def recv(self, size):
                return self.out.pop(0)

            def sendall(self, text):
                self.sent.append(text)
                self.out.append({
                    "admin\n": b"Password: ",
                    PASSWORD + "\n": b"\nWelcome\n\nidg# "}.get(
                        text, b"\nidg# "))

        class Client(object):
            def set_missing_host_key_policy(self, policy):
                pass

            def connect(self, *args, **kwargs):
                calls.append("connect")

            def close(self):
                calls.append("close")

            def get_transport(self):
                return mock.Mock(open_session=Channel)

            def invoke_shell(self):
                calls.append("terminal")
                raise EOFError()

        appliance = DataPower("dp1", "admin:" + PASSWORD)
        with mock.patch.object(module.paramiko, "SSHClient", Client), \
                mock.patch.object(DataPower, "ssh_is_connected",
                                  return_value=True):
            banner = appliance.ssh_connect(timeout=10)
        self.assertEqual(calls, ["connect", "terminal", "close", "connect",
                                 "shell"])
        self.assertEqual(appliance._ssh_conn.sent,
                         ["admin\n", PASSWORD + "\n"])
        self.assertTrue(banner.strip().endswith("idg#"), banner)


class TestTerminalShell(WebCase):
    """The shell of an appliance on the Terminal page of core: its kind
    names it, it logs in to a domain, and its command is only a record."""

    def test_the_shell_of_an_appliance(self):
        from mast.terminal.shell import shell_of
        from mast_datapower.ssh.shell import DataPowerShell
        self.assertIs(shell_of("datapower"), DataPowerShell)
        self.assertEqual((DataPowerShell.command,
                          DataPowerShell.targets_param),
                         ("datapower.terminal", "appliances"))
        self.assertEqual([(o.name, o.default)
                          for o in DataPowerShell.options],
                         [("domain", "default")])

    def test_the_command_cannot_be_run(self):
        from mast.jobs import registry as commands
        self.assertTrue(commands.resolve("datapower.terminal").internal)
        from mast_datapower.ssh.terminal import terminal
        with self.assertRaises(RuntimeError):
            terminal(appliances=["dp1"])


class TestHistoryOfTheJob(unittest.TestCase):
    """Each SOMA request and its response go in the history of the job
    (mast.jobs.transcript), with the contents of files and passwords
    redacted."""

    def test_soma_requests_are_kept(self):
        import types
        from mast.jobs import transcript
        from mast_datapower.datapower.DataPower import DataPower
        appliance = types.SimpleNamespace(hostname="dp1", _history=[])
        envelope = ('<soapenv:Envelope><soapenv:Body>'
                    '<man:request domain="default">{}</man:request>'
                    '</soapenv:Body></soapenv:Envelope>')
        with transcript.collecting() as kept:
            DataPower._remember(appliance, {
                "request": envelope.format(
                    '<man:get-status class="FirmwareVersion3"/>'),
                "response": "<dp:status>7.0</dp:status>"})
            DataPower._remember(appliance, {
                "request": envelope.format(
                    '<man:set-file name="local:///a.pem">QUJD</man:set-file>'),
                "response": "<dp:result>OK</dp:result>"})
            DataPower._remember(appliance, {
                "request": envelope.format(
                    '<man:do-action><ChangePassword><OldPassword>old1'
                    '</OldPassword><Password>new2</Password>'
                    '</ChangePassword></man:do-action>'),
                "response": "<dp:result>OK</dp:result>"})
        self.assertEqual(len(appliance._history), 3)
        self.assertIn("dp1 SOMA (get-status FirmwareVersion3)", kept[0])
        self.assertIn("<dp:status>7.0</dp:status>", kept[0])
        self.assertIn("dp1 SOMA (set-file local:///a.pem)", kept[1])
        self.assertIn("(the contents of a file, not kept)", kept[1])
        self.assertNotIn("QUJD", kept[1])
        self.assertIn("dp1 SOMA (do-action)", kept[2])
        for secret in ("old1", "new2"):
            self.assertNotIn(secret, kept[2])
