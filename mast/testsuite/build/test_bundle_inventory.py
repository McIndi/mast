"""tools/bundle_inventory.py: the inventory and the SBOM of an installer."""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "tools"))

import bundle_inventory  # noqa: E402

NAME = "MAST-4.0.0_py3.15.2_linux.zip"
DATA = json.loads((REPO / "sbom" / "bundled-libs.json").read_text(encoding="utf-8"))


def metadata(name, version, licence):
    return (f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n"
            f"License-Expression: {licence}\n")


def make_zip(directory, files, name=NAME):
    path = Path(directory) / name
    with zipfile.ZipFile(path, "w") as archive:
        for filename, text in files.items():
            archive.writestr(filename, text)
    return path


def package(name, version, licence, record=()):
    folder = f"python/3.15.2/lib/python3.15/site-packages/{name}-{version}.dist-info"
    return {folder + "/METADATA": metadata(name, version, licence),
            folder + "/RECORD": "".join(f"{r},,\n" for r in record)}


NOTICES = {"LICENSE": "x", "THIRD_PARTY_NOTICES.md": "psycopg-binary",
           "licenses/MPL-2.0.txt": "x", "python/3.15.2/LICENSE.txt": "x"}


class TestInventory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def run_inventory(self, files):
        path = make_zip(self.tmp, {**NOTICES, **files})
        return bundle_inventory.inventory(path, DATA, "psycopg-binary")

    def test_a_clean_zip_has_no_problem(self):
        problems, bundle = self.run_inventory(package("six", "1.17.0", "MIT"))
        self.assertEqual(problems, [])
        self.assertEqual(bundle["platform"], "linux")
        self.assertEqual(bundle["packages"][0]["name"], "six")

    def test_name_gives_version_bundle_and_platform(self):
        parse = bundle_inventory.parse_name
        self.assertEqual(parse("MAST-4.0.0_py3.15.2_windows.zip"),
                         ("4.0.0", "full", "windows"))
        self.assertEqual(parse("MAST-4.0.0_core_py3.15.2_darwin-arm64.zip"),
                         ("4.0.0", "core", "macos"))

    def test_the_hash_of_a_library_name_is_removed(self):
        self.assertEqual(bundle_inventory.lib_key("libpq-e9b5c9ac.so.5.18"),
                         "libpq.so.5.18")
        self.assertEqual(bundle_inventory.lib_key(
            "libssl-3-x64-" + "a" * 32 + ".dll"), "libssl-3-x64.dll")

    def test_a_package_with_an_unreviewed_licence_is_a_problem(self):
        problems, _ = self.run_inventory(package("gpl-thing", "1.0", "GPL-3.0-only"))
        self.assertTrue(any("gpl-thing" in p for p in problems))

    def test_a_new_bundled_library_is_a_problem(self):
        files = package("psycopg-binary", "3.3.9", "LGPL-3.0-only",
                        ["psycopg_binary.libs/libnew-12345678.so.1"])
        problems, _ = self.run_inventory(files)
        self.assertTrue(any("libnew.so.1" in p for p in problems), problems)

    def test_a_missing_listed_library_is_a_problem(self):
        files = package("psycopg-binary", "3.3.9", "LGPL-3.0-only",
                        ["psycopg_binary.libs/libpq-e9b5c9ac.so.5.18"])
        problems, _ = self.run_inventory(files)
        self.assertTrue(any("libkeyutils.so.1.5" in p and "lacks" in p
                            for p in problems), problems)

    def zip_with_libs(self, keyutils_string):
        entries = {e["file"]: e for e in
                   DATA["distributions"]["psycopg-binary"]["3.3.9"]["linux"]}
        record = []
        files = {}
        for key, entry in entries.items():
            name = key.replace(".so", "-12345678.so", 1)
            record.append("psycopg_binary.libs/" + name)
            text = "nothing"
            check = entry.get("check")
            if check:
                text = {"libkeyutils.so.1.5": keyutils_string,
                        "libcrypt.so.1": "clang version 22.1.8",
                        "libcrypto.so.3": "OpenSSL 3.5.9"}[key]
            files["python/3.15.2/lib/python3.15/site-packages/psycopg_binary.libs/" + name] = text
        files.update(package("psycopg-binary", "3.3.9", "LGPL-3.0-only", record))
        return files

    def test_the_version_strings_of_the_libraries_match(self):
        problems, _ = self.run_inventory(self.zip_with_libs("keyutils-1.5.8"))
        self.assertEqual([p for p in problems if "expects" in p], [])

    def test_a_changed_version_string_is_a_problem(self):
        problems, _ = self.run_inventory(self.zip_with_libs("keyutils-1.5.9"))
        self.assertTrue(any("libkeyutils.so.1.5" in p and "1.5.9" in p
                            for p in problems), problems)

    def test_a_changed_build_image_is_named_as_such(self):
        files = self.zip_with_libs("keyutils-1.5.8")
        key = [k for k in files if "libcrypt-" in k][0]
        files[key] = "clang version 23.0.0"
        problems, _ = self.run_inventory(files)
        self.assertTrue(any("build image" in p and "inferred" in p
                            for p in problems), problems)

    def test_the_zip_must_carry_the_notices(self):
        path = make_zip(self.tmp, package("six", "1.17.0", "MIT"), "MAST-4.0.0_py3.15.2_linux.zip")
        problems, _ = bundle_inventory.inventory(path, DATA, "")
        self.assertTrue(any("THIRD_PARTY_NOTICES.md" in p for p in problems))

    def test_the_sbom_has_the_installer_and_its_parts(self):
        files = package("six", "1.17.0", "MIT")
        _, bundle = self.run_inventory(files)
        sbom = bundle_inventory.sbom(bundle, "4.0.0")
        self.assertEqual(sbom["specVersion"], "1.6")
        top = sbom["components"][0]
        self.assertEqual(top["type"], "application")
        names = {c["name"] for c in top["components"]}
        self.assertIn("six", names)
        self.assertIn("CPython (python-build-standalone)", names)
        refs = [c["bom-ref"] for c in top["components"]]
        self.assertEqual(len(refs), len(set(refs)))


if __name__ == "__main__":
    unittest.main()
