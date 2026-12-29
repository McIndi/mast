# -*- coding: utf-8 -*-
# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""The permission matrix: what each built-in profile may run (`x`) and
change (`w`) among the commands of core, DataPower and Linux, which
actions of core it has, and which pages it opens. It is pinned in
`mast/testsuite/data/permission_matrix.json`, so that no change to a
rule, a role or a command moves a permission without a reviewer seeing
it in the diff of that file.

When the test fails on purpose (a permission changed), regenerate it:

    python tools/permref.py --matrix > mast/testsuite/data/permission_matrix.json
    python tools/permref.py > docs/permissions.md
"""
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
PINNED = os.path.join(os.path.dirname(HERE), "data", "permission_matrix.json")
TOOL = os.path.join(ROOT, "tools", "permref.py")


def _plugins_installed():
    return all(importlib.util.find_spec(name) is not None
               for name in ("mast_datapower", "mast_linux"))


def _tool():
    spec = importlib.util.spec_from_file_location("permref", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(os.path.exists(TOOL) and _plugins_installed(),
                     "needs tools/permref.py and the plugins datapower and "
                     "linux")
class TestMatrix(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.found = _tool().matrix()
        with open(PINNED, encoding="utf-8") as stream:
            cls.pinned = json.load(stream)

    def test_the_matrix_is_what_is_pinned(self):
        self.assertEqual(self.found["commands"], self.pinned["commands"])
        self.assertEqual(sorted(self.found["profiles"]),
                         sorted(self.pinned["profiles"]))
        for name, entry in self.found["profiles"].items():
            for key in ("x", "w", "actions", "pages"):
                with self.subTest(profile=name, key=key):
                    now, before = set(entry[key]), set(
                        self.pinned["profiles"][name][key])
                    self.assertEqual(
                        (sorted(now - before), sorted(before - now)),
                        ([], []),
                        "{} {}: (gained, lost) differs from the pinned "
                        "matrix".format(name, key))

    def test_the_reference_is_the_one_that_is_generated(self):
        path = os.path.join(ROOT, "docs", "permissions.md")
        if not os.path.exists(path):
            self.skipTest("no docs folder")
        with open(path, encoding="utf-8", newline="") as stream:
            written = stream.read().replace("\r\n", "\n")
        # In a process of its own: the tests have the conformance plugin
        import subprocess
        import sys
        env = {k: v for k, v in os.environ.items()
               if k not in ("MAST_HOME", "MAST_TEST_CONFORMANCE")}
        made = subprocess.run([sys.executable, TOOL], capture_output=True,
                              text=True, env=env, check=True, cwd=ROOT)
        self.assertEqual(written, made.stdout.replace("\r\n", "\n"),
                         "docs/permissions.md is out of date: python "
                         "tools/permref.py > docs/permissions.md")

    def test_it_covers_every_command_of_core_and_the_two_plugins(self):
        self.assertEqual(self.found["commands"], 296)
        self.assertEqual(sorted(self.found["profiles"]), sorted(
            ["viewer", "operator", "privileged", "auditor", "admin"]))

    def profile(self, name):
        return self.found["profiles"][name]

    def test_the_roles_nest(self):
        viewer, operator, admin = (self.profile(n) for n in (
            "viewer", "operator", "admin"))
        for key in ("x", "w", "actions", "pages"):
            with self.subTest(key=key):
                self.assertLessEqual(set(viewer[key]), set(operator[key]))
                self.assertLessEqual(set(operator[key]), set(admin[key]))
        # The admin runs every command, and changes every one
        self.assertEqual(len(admin["x"]), 296)
        self.assertEqual(len(admin["w"]), 296)

    def test_a_viewer_never_changes_anything(self):
        self.assertEqual(self.profile("viewer")["w"], [])
        self.assertEqual(self.profile("auditor")["w"], [])

    def test_the_privileged_commands_are_in_two_roles_only(self):
        from mast.jobs import registry
        privileged = {c.path for p in ("datapower", "linux")
                      for c in registry.commands(p)
                      if c.access == "privileged"}
        self.assertEqual(privileged, {
            "mast/datapower/terminal", "mast/datapower/ssh",
            "mast/linux/terminal", "mast/linux/install-helper",
            "mast/linux/rotate-login-key"})
        for name, entry in self.found["profiles"].items():
            for capability in ("x", "w"):
                with self.subTest(role=name, capability=capability):
                    has = privileged & set(entry[capability])
                    if name in ("privileged", "admin"):
                        self.assertEqual(has, privileged)
                    else:
                        self.assertEqual(has, set())

    def test_the_sensitive_commands_are_for_the_operator_and_not_the_viewer(
            self):
        from mast.jobs import registry
        sensitive = {c.path for p in ("datapower", "linux")
                     for c in registry.commands(p)
                     if c.access == "sensitive"}
        self.assertEqual(len(sensitive), 12)
        self.assertEqual(sensitive & set(self.profile("viewer")["x"]), set())
        self.assertEqual(sensitive & set(self.profile("auditor")["x"]),
                         set())
        self.assertEqual(sensitive & set(self.profile("operator")["x"]),
                         sensitive)

    def test_the_pages_of_the_five_roles(self):
        for name, pages in (
                ("privileged", ["datapower", "fleets", "jobs", "linux-index",
                                "overview", "targets", "terminal"]),
                ("viewer", ["crypto", "datapower", "fleets", "jobs",
                            "linux-index", "overview", "targets"])):
            with self.subTest(role=name):
                self.assertEqual(self.profile(name)["pages"], pages)
