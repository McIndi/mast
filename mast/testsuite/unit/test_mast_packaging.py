# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2024, McIndi Solutions, All rights reserved.
"""
Checks that the installed MAST package is complete: the version, the
plugin entry points, the packages and the web docroot files.

These tests read the installed package metadata, so they run against an
installed MAST (the build output, or `pip install .`). They skip when MAST
is only on the path and not installed.

The plugin loaders in mast.daemon and mast.web.page hide every load
error. These tests load each entry point and fail with the error.
"""
import importlib
import importlib.metadata as metadata
import importlib.util
import pkgutil
import re
import unittest
from pathlib import Path
from unittest import mock

from packaging.utils import canonicalize_name

import mast

# The pages of the web UI of core (a plugin's manifest names its own)
EXPECTED_WEB_PAGES = (
    "mast.web.pages.overview:page",
    "mast.web.pages.jobs:page",
    "mast.web.pages.targets:page",
    "mast.web.pages.fleets:page",
    "mast.web.pages.admin:page",
    "mast.crypto.page:page",
    "mast.terminal.page:page",
)

EXPECTED_DAEMON_PLUGINS = {
    "mastd_web_plugin": "mast.web:Plugin",
    "mastd_cron_plugin": "mast.cron:Plugin",
    "mastd_worker_plugin": "mast.jobs.worker:Plugin",
}

# The packages of core whose pages of the web UI have templates and
# static files
PAGE_PACKAGES = ("mast.crypto", "mast.terminal")


# The distribution of core (step 1); each plugin is a distribution of
# its own, which its tests check
CORE = "mcindi-mast"

# The distributions of McIndi, licensed under the BSL 1.1. A plugin of
# anyone else has the license of its choice, so the tests of the
# license check only these.
MCINDI = (CORE, "mcindi-mast-datapower", "mcindi-mast-linux")


def _plugin_distributions():
    """The distributions of the plugins that are installed."""
    from mast import plugins
    return sorted({plugins.distribution(p) for p in plugins.manifests()
                   if plugins.distribution(p)} - {CORE})


def _installed_distribution():
    try:
        return metadata.distribution(CORE)
    except metadata.PackageNotFoundError:
        return None


def _entry_points(group, names=None):
    """The entry points of `group` of core and of the plugins that are
    installed (or of the distributions `names`)."""
    names = names or [CORE] + _plugin_distributions()
    return {
        ep.name: ep
        for ep in metadata.entry_points().select(group=group)
        if ep.dist is not None and ep.dist.metadata["Name"] in names
    }


def _installed_from_site_packages():
    return "site-packages" in Path(mast.__file__).parts


class TestMASTMetadataExists(unittest.TestCase):

    def test_installed_package_has_metadata(self):
        # Without this test, a renamed project would skip every test in
        # TestMASTPackaging and look like a pass.
        if _installed_distribution() is None:
            self.assertFalse(
                _installed_from_site_packages(),
                "mast is in site-packages but has no 'mcindi-mast' package "
                "metadata")


# The files of licenses/ in the root of the checkout
CORE_LICENSE_TEXTS = [
    "Apache-2.0.txt", "BSD-3-Clause-CherryPy.txt", "GPL-3.0.txt",
    "LGPL-2.1.txt", "LGPL-3.0.txt", "MPL-2.0.txt",
]


@unittest.skipIf(_installed_distribution() is None,
                 "MAST is not installed, so there is no package metadata")
class TestMASTPackaging(unittest.TestCase):

    def test_version_is_not_the_fallback(self):
        # mast/__init__.py sets "0.0.0" when the metadata is missing. Every
        # other test passes with that value, so check it here.
        self.assertNotEqual(mast.__version__, "0.0.0")
        self.assertEqual(mast.__version__, metadata.version(CORE))

    def test_version_looks_like_a_version(self):
        # From 4.0, MAST has its own versions: 4.0.0, and 4.0.0.dev0,
        # 4.0.0rc1 before a release
        self.assertRegex(
            mast.__version__, r"^\d+\.\d+\.\d+((a|b|rc)\d+)?(\.dev\d+)?$")

    def test_license_file_is_in_the_metadata(self):
        # Read the License-File field, not the list of installed files.
        # When the tests run from a source checkout that was built
        # before, Python finds `mast.egg-info` there first, and its
        # file list has `LICENSE` where an installed MAST has
        # `licenses/LICENSE`. The field is the same in both.
        for name in [CORE] + _plugin_distributions():
            with self.subTest(distribution=name):
                expected = ["LICENSE"]
                if name == CORE:
                    # The core also ships the notices of the third-party
                    # packages and the texts of their licences.
                    expected += ["THIRD_PARTY_NOTICES.md"] + [
                        "licenses/" + text for text in CORE_LICENSE_TEXTS]
                self.assertEqual(
                    sorted(metadata.metadata(name).get_all("License-File")),
                    sorted(expected), "the licence files are not in the metadata")
                if name in MCINDI:
                    self.assertEqual(
                        metadata.metadata(name)["License-Expression"],
                        "BUSL-1.1")

    def test_the_list_of_licence_texts_is_the_folder(self):
        folder = Path(mast.__file__).resolve().parents[1] / "licenses"
        if not folder.is_dir():
            self.skipTest("no licenses/ folder: not a checkout")
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         sorted(CORE_LICENSE_TEXTS))

    def test_no_module_says_it_is_under_the_gpl(self):
        # From 4.0.0, MAST and its plugins are licensed under the BSL
        # 1.1; the 3.x releases stay under the GPL. The notice at the
        # top of each module of McIndi must not say otherwise. A plugin
        # of anyone else may be under the GPL.
        roots = {Path(mast.__file__).parent}
        for entry in metadata.entry_points(group="mast_plugin"):
            if entry.dist is None or canonicalize_name(
                    entry.dist.name) not in MCINDI:
                continue
            spec = importlib.util.find_spec(entry.module.split(".")[0])
            if spec is not None and spec.origin:
                roots.add(Path(spec.origin).parent)
        for root in roots:
            for path in root.rglob("*.py"):
                with self.subTest(path=str(path)):
                    head = path.read_text(encoding="utf-8")[:2000]
                    self.assertNotIn("GNU General Public License", head)

    def test_each_plugin_is_its_own_distribution(self):
        # Each installed plugin is installed by its distribution, which
        # needs a range of core, the range that its manifest declares
        from packaging.requirements import Requirement
        from mast import plugins
        for provider in plugins.manifests():
            name = plugins.distribution(provider)
            if not name:
                # The conformance plugin of the tests is in core
                continue
            with self.subTest(plugin=provider):
                self.assertNotEqual(name, CORE)
                core = [Requirement(r) for r in metadata.requires(name)
                        if Requirement(r).name == CORE]
                self.assertEqual(len(core), 1)
                self.assertEqual(str(core[0].specifier),
                                 str(Requirement("x" + plugins.manifests()[
                                     provider].core).specifier))
        # Core needs no plugin
        self.assertFalse([r for r in metadata.requires(CORE) or []
                          if Requirement(r).name.startswith("mcindi-mast-")
                          and not Requirement(r).marker])

    def test_the_classic_plugin_group_is_gone(self):
        # The tabs of the classic GUI were removed in R-1
        self.assertEqual(_entry_points("mast_web_plugin"), {})

    def test_daemon_plugin_entry_points(self):
        found = {name: ep.value for name, ep in _entry_points("mastd_plugin").items()}
        self.assertEqual(found, EXPECTED_DAEMON_PLUGINS)

    def test_the_pages_of_the_web_ui(self):
        # The entry points of pages were replaced by the list of core
        # and the manifests of the plugins (plugin API 1)
        from mast import plugins
        from mast.web.page import CORE_PAGES, Page
        from mast import roots
        self.assertEqual(_entry_points("mast_web_page"), {})
        self.assertEqual(CORE_PAGES, EXPECTED_WEB_PAGES)
        pages = CORE_PAGES + tuple(
            page for manifest in plugins.manifests().values()
            for page in manifest.pages)
        for target in pages:
            with self.subTest(page=target):
                page = roots.load(target)
                # A Page, or a function that makes it
                if not isinstance(page, Page):
                    page = page()
                self.assertIsInstance(page, Page)

    def test_every_entry_point_loads(self):
        for name, ep in _entry_points("mastd_plugin").items():
            with self.subTest(name=name):
                # load() raises on a bad import or a missing attribute.
                self.assertTrue(callable(ep.load()))

    def test_the_console_script_is_mast(self):
        # The one command, also in a development home and a pip install
        scripts = _entry_points("console_scripts")
        self.assertEqual(scripts["mast"].value, "mast.main:entry")
        # Core gives no plugin; each plugin that is installed names the
        # manifest of its provider
        dist = _installed_distribution()
        self.assertFalse([ep for ep in dist.entry_points
                          if ep.group == "mast_plugin"])
        for name, ep in _entry_points("mast_plugin").items():
            with self.subTest(plugin=name):
                self.assertEqual(ep.load().provider, name)

    def test_the_launchers_are_mast_and_mast_python(self):
        # The installer has two launchers: `mast` runs `python -m mast`,
        # and `mast-python` is the bundled interpreter (for contrib and
        # pip)
        root = Path(mast.__file__).resolve().parents[1] / "files" / "invocation_scripts"
        if not root.is_dir():
            self.skipTest("the launchers are only in a source checkout")
        for platform in ("linux", "darwin"):
            with self.subTest(platform=platform):
                names = sorted(p.name for p in (root / platform).iterdir())
                self.assertEqual(names, ["mast", "mast-python", "set-env"])
                self.assertRegex((root / platform / "mast").read_text(),
                                 r'bin/python3" -m mast "\$@"')
                self.assertRegex((root / platform / "mast-python").read_text(),
                                 r'bin/python3" "\$@"')
        names = sorted(p.name for p in (root / "windows").iterdir())
        self.assertEqual(names, ["mast-python.bat", "mast.bat", "set-env.bat"])

    def test_every_windows_launcher_is_safe_to_call(self):
        # Each Windows launcher calls set-env.bat and Python by their full,
        # quoted paths: cmd.exe may not look in the current folder
        # (NoDefaultCurrentDirectoryInExePath), and a home under a folder
        # with spaces must work. setlocal keeps the cd and MAST_HOME out
        # of the console of the user, and the exit status of Python is
        # passed on.
        launchers = Path(mast.__file__).resolve().parents[1] / "files" / "invocation_scripts" / "windows"
        if not launchers.is_dir():
            self.skipTest("the launchers are only in a source checkout")
        for launcher in sorted(launchers.glob("*.bat")):
            if launcher.name == "set-env.bat":
                continue
            text = launcher.read_text()
            with self.subTest(launcher=launcher.name):
                self.assertIn("\nsetlocal\n", text)
                self.assertIn('SET "MAST_HOME=%~dp0"', text)
                self.assertIn('cd /d "%MAST_HOME%"', text)
                self.assertNotRegex(text, r"(?m)^\s*(call\s+)?(mast|set-env)\.bat")
                self.assertIn('call "%MAST_HOME%set-env.bat"', text)
                self.assertIn("endlocal & exit /b %MAST_EXIT_CODE%", text)
                if launcher.name == "mast.bat":
                    self.assertIn('"%MAST_HOME%python\\%PYTHON_VERSION%\\python" -m mast %*', text)
                else:
                    self.assertIn('"%MAST_HOME%python\\%PYTHON_VERSION%\\python" %*', text)

    def test_every_subpackage_imports(self):
        # Walk the installed package and import every package and module,
        # so that a package missing from the wheel fails here.
        names = [
            m.name for m in pkgutil.walk_packages(mast.__path__, "mast.")
            # The unit tests are in the package. Do not import them here.
            if not m.name.startswith("mast.testsuite.")
            # A __main__ module is a script. Importing it runs the command
            # line parser on the arguments of this test run.
            and not m.name.endswith(".__main__")
        ]
        self.assertGreater(len(names), 30)
        for name in names:
            with self.subTest(module=name):
                importlib.import_module(name)

    def test_every_dependency_is_installed(self):
        # The installer bundles the dependencies that uv.lock lists. A
        # dependency that is declared in pyproject.toml but missing from
        # the bundle fails here, not when a user runs the command that
        # imports it. The extras of a dependency (psycopg[binary]) are
        # checked too.
        try:
            from packaging.requirements import Requirement
        except ImportError:
            self.skipTest("packaging is not installed")
        pending = [(Requirement(r), {"extra": ""})
                   for name in [CORE] + _plugin_distributions()
                   for r in metadata.requires(name) or []]
        checked = set()
        while pending:
            requirement, environment = pending.pop()
            if requirement.marker and not requirement.marker.evaluate(environment):
                continue
            key = (requirement.name.lower(), tuple(sorted(requirement.extras)))
            if key in checked:
                continue
            checked.add(key)
            with self.subTest(dependency=str(requirement)):
                try:
                    metadata.version(requirement.name)
                except metadata.PackageNotFoundError:
                    self.fail("{} is declared but not installed".format(requirement))
                for extra in requirement.extras:
                    for r in metadata.requires(requirement.name) or []:
                        pending.append((Requirement(r), {"extra": extra}))
        # The walk reached the direct dependencies and the extras.
        names = {name for name, _ in checked}
        self.assertIn("pydantic", names)
        self.assertIn("psycopg-binary", names)

    def test_expected_subpackages_are_present(self):
        names = {m.name for m in pkgutil.walk_packages(
            mast.__path__, "mast.") if m.ispkg} | {"mast"}
        expected = {
            "mast.cli", "mast.config", "mast.cron", "mast._daemon",
            "mast.hashes", "mast.jobs", "mast.jobs.migrations",
            "mast.jobs.migrations.versions", "mast.logging", "mast.crypto",
            "mast.pprint", "mast.test", "mast.testsuite",
            "mast.testsuite.unit", "mast.testsuite.integration",
            "mast.testsuite.regression", "mast.testsuite.conformance",
            "mast.testsuite.conformance.migrations", "mast.timestamp",
            "mast.xor",
        }
        self.assertEqual(expected - names, set(), "packages missing from the install")

    def test_the_files_of_the_pages_are_installed(self):
        for name in PAGE_PACKAGES:
            module = importlib.import_module(name)
            for folder in ("templates", "static"):
                with self.subTest(package=name, folder=folder):
                    path = Path(module.__file__).parent / folder
                    files = [p for p in path.glob("*") if p.is_file()]
                    self.assertTrue(files, "no files in {}".format(path))

if __name__ == "__main__":
    unittest.main()
