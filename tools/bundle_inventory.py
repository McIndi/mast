"""Inventory of the installers (the bundle zips), and one SBOM for each.

    python tools/bundle_inventory.py [--strict] [--out DIR] ZIP [ZIP ...]

For each zip, it reads the zip itself, with no unpacking, and writes two
files in DIR (default: the folder of the zip):

* ZIPNAME_inventory.md: every part of the installer with its licence:
  the Python runtime, each package, the libraries that a package or the
  runtime carries, and the files of MAST.
* ZIPNAME_sbom.cdx.json: the same as a CycloneDX 1.6 SBOM. The installer
  is a component, and these are its parts. The SBOM of the wheel, which
  cyclonedx-py makes (audit.yml), lists the wheel and its runtime
  packages only. This one lists what each zip holds, so the zip of a
  plugin bundle or of Windows has the packages that the wheel does not.

The release workflow runs it for every zip. With --strict, it exits with
status 1 if

* a package of the zip fails the licence check of tools/check_licenses.py
  (the same rules and the same rulings as the check of the wheel);
* a package carries libraries (a `*.libs` or `.dylibs` folder) that
  sbom/bundled-libs.json does not list for its version and platform, or
  that file lists a library that the zip does not have;
* the zip has no LICENSE, THIRD_PARTY_NOTICES.md or licenses/ folder.

It needs only the standard library. It does not run the zip.
"""
from __future__ import annotations

import argparse
import csv
import email
import json
import re
import sys
import uuid
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import check_licenses  # noqa: E402

DATA = ROOT / "sbom" / "bundled-libs.json"
SPDX_IDS = {
    "MIT", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "MPL-2.0",
    "LGPL-2.0-or-later", "LGPL-2.1-only", "LGPL-2.1-or-later",
    "LGPL-3.0-only", "ISC", "Zlib",
    "PSF-2.0", "BUSL-1.1", "Unlicense", "0BSD", "OLDAP-2.8", "TCL",
    "PostgreSQL", "GPL-3.0-only",
}
OWN = check_licenses.SELF
_NAME = re.compile(
    r"^MAST-(?P<version>[^_]+)(?:_(?P<bundle>core|linux|datapower))?"
    r"_py(?P<python>[\d.]+)_(?P<platform>windows|linux|darwin-[\w]+)\.zip$")


def parse_name(name: str):
    """Version, bundle, platform of an installer from its name
    (`MAST-4.0.0_core_py3.15.2_darwin-arm64.zip`). The platform is
    windows, linux or macos."""
    found = _NAME.match(name)
    if not found:
        raise SystemExit(f"{name}: not the name of an installer")
    platform = found["platform"]
    if platform.startswith("darwin"):
        platform = "macos"
    return found["version"], found["bundle"] or "full", platform


def platform_of(name: str) -> str:
    return parse_name(name)[2]


def bundle_of(name: str) -> str:
    return parse_name(name)[1]


def lib_key(filename: str) -> str:
    """The name of a bundled library without the hash that auditwheel and
    delvewheel add (`libpq-e9b5c9ac.so.5.18` is `libpq.so.5.18`)."""
    filename = re.sub(r"-[0-9a-f]{8}(?=\.so)", "", filename)
    return re.sub(r"-[0-9a-f]{32}(?=\.dll)", "", filename)


class Dist:
    """A distribution that is in the zip, in the shape that
    check_licenses reads (metadata, version, read_text)."""

    def __init__(self, metadata, record, folder):
        self.metadata = metadata
        self.version = metadata.get("Version") or ""
        self.name = metadata.get("Name") or ""
        self._record = record
        self.folder = folder

    def read_text(self, name):
        return self._record if name == "RECORD" else None

    def libs(self):
        """The files of the folders `*.libs` and `.dylibs` of the RECORD."""
        found = []
        for row in csv.reader(self._record.splitlines()):
            if not row:
                continue
            parts = row[0].replace("\\", "/").split("/")
            if len(parts) > 1 and check_licenses._LIBS_DIR.fullmatch(parts[-2]):
                found.append(parts[-1])
        return sorted(found)


def read_dists(archive):
    names = set(archive.namelist())
    dists = []
    for name in sorted(names):
        if not name.endswith(".dist-info/METADATA"):
            continue
        folder = name.rsplit("/", 1)[0]
        text = archive.read(name).decode("utf-8", "replace")
        record = ""
        if folder + "/RECORD" in names:
            record = archive.read(folder + "/RECORD").decode("utf-8", "replace")
        dists.append(Dist(email.message_from_string(text), record, folder))
    return dists


def licence_of(dist, reviewed):
    """The licence to show: the ruling for a reviewed package, else what
    its metadata declares."""
    key = f"{dist.name.lower()}@{dist.version}"
    if key in reviewed:
        return reviewed[key]
    expression = (dist.metadata.get("License-Expression") or "").strip()
    if expression:
        return expression
    usable, _ = check_licenses.declarations(dist)
    return "; ".join(dict.fromkeys(usable)) or "unknown"


def licence_entry(text):
    if text in SPDX_IDS:
        return {"license": {"id": text}}
    if re.search(r"\b(AND|OR)\b", text):
        return {"expression": text}
    return {"license": {"name": text}}


def runtime_of(archive):
    """(version, licence file text) of the Python runtime, and its shared
    libraries other than extension modules."""
    names = archive.namelist()
    versions = sorted({n.split("/")[1] for n in names
                       if n.startswith("python/") and n.count("/") >= 2
                       and n.split("/")[1]})
    return versions[0] if versions else "unknown"


def runtime_libs(archive, version, platform):
    prefix = f"python/{version}/"
    found = []
    for name in archive.namelist():
        if not name.startswith(prefix) or name.endswith("/"):
            continue
        relative = name[len(prefix):]
        if platform == "windows" and relative.startswith("DLLs/") \
                and relative.endswith(".dll"):
            found.append(relative.split("/")[-1])
        elif platform == "windows" and relative.count("/") == 0 \
                and relative.startswith("vcruntime") and relative.endswith(".dll"):
            found.append(relative)
    return sorted(found)


def pip_vendored(archive):
    for name in archive.namelist():
        if name.endswith("pip/_vendor/vendor.txt"):
            lines = archive.read(name).decode("utf-8", "replace").splitlines()
            parts = []
            for line in lines:
                line = line.split("#")[0].strip()
                if "==" in line:
                    package, version = line.split("==", 1)
                    parts.append((package.strip(), version.strip()))
            return parts
    return []


def version_problems(zipname, dist, entry, lib_bytes):
    """Compare a version string in a library with bundled-libs.json. The
    versions in the file were found by hand for one build of the wheel; a
    different string means a new build, which a person must review."""
    check = entry.get("check")
    if not check:
        return []
    found = re.search(check["pattern"].encode(), lib_bytes[lib_key(entry["file"])])
    seen = found.group(1).decode() if found else "nothing"
    if seen == check["expect"]:
        return []
    if check.get("detects") == "build-image change":
        return [f"{zipname}: {dist.name} {dist.version}: {entry['file']} has the "
                f"toolchain string {seen!r} where sbom/bundled-libs.json expects "
                f"{check['expect']!r}. The build image of psycopg-binary changed, so "
                f"the inferred version of {entry['library']} must be reviewed again"]
    return [f"{zipname}: {dist.name} {dist.version}: {entry['file']} has "
            f"{seen!r} where sbom/bundled-libs.json expects {check['expect']!r}; "
            "review the new build and update the file and THIRD_PARTY_NOTICES.md"]


def inventory(zip_path, data, notices_text, own_names=OWN):
    """Return (problems, bundle) for one zip. `bundle` has the platform,
    the Python runtime, the packages with their libraries, and the files
    of MAST."""
    zip_path = Path(zip_path)
    platform = platform_of(zip_path.name)
    problems = []
    with zipfile.ZipFile(zip_path) as archive:
        names = set(archive.namelist())
        for needed in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
            if needed not in names:
                problems.append(f"{zip_path.name}: {needed} is not in the zip")
        if not any(n.startswith("licenses/") and not n.endswith("/") for n in names):
            problems.append(f"{zip_path.name}: the folder licenses/ is not in the zip")
        dists = read_dists(archive)
        runtime = runtime_of(archive)
        lib_bytes = {}
        for n in names:
            parts = n.split("/")
            if len(parts) > 1 and not n.endswith("/") \
                    and check_licenses._LIBS_DIR.fullmatch(parts[-2]):
                lib_bytes[lib_key(parts[-1])] = archive.read(n)
        runtime_found = runtime_libs(archive, runtime, platform)
        vendored = pip_vendored(archive)
    for problem in check_licenses.check_distributions(dists, notices_text):
        problems.append(f"{zip_path.name}: {problem}")
    reviewed = data["reviewed_licenses"]
    packages = []
    for dist in dists:
        libraries = []
        found = dist.libs()
        if found:
            listed = {entry["file"]: entry for entry in data["distributions"]
                      .get(dist.name.lower().replace("_", "-"), {})
                      .get(dist.version, {}).get(platform, [])}
            keys = {lib_key(f): f for f in found}
            for key in sorted(set(keys) - set(listed)):
                problems.append(
                    f"{zip_path.name}: {dist.name} {dist.version} carries "
                    f"{key}, which sbom/bundled-libs.json does not list for {platform}")
            for key in sorted(set(listed) - set(keys)):
                problems.append(
                    f"{zip_path.name}: sbom/bundled-libs.json lists {key} for "
                    f"{dist.name} {dist.version} on {platform}, and the zip lacks it")
            libraries = [listed[k] for k in sorted(set(keys) & set(listed))]
            for entry in libraries:
                problems += version_problems(zip_path.name, dist, entry, lib_bytes)
        packages.append({
            "name": dist.name, "version": dist.version,
            "license": licence_of(dist, reviewed),
            "libraries": libraries,
            "own": dist.name.lower().replace("_", "-") in own_names,
            "vendored": vendored if dist.name.lower() == "pip" else [],
        })
    runtime_listed = {e["file"]: e for e in data["runtime"].get(platform, [])}
    runtime_parts = []
    for filename in runtime_found:
        entry = runtime_listed.get(lib_key(filename))
        if entry is None:
            problems.append(
                f"{zip_path.name}: the Python runtime carries {filename}, which "
                f"sbom/bundled-libs.json does not list for {platform}")
        else:
            runtime_parts.append(entry)
    for key in sorted(set(runtime_listed) - {lib_key(f) for f in runtime_found}):
        problems.append(f"{zip_path.name}: sbom/bundled-libs.json lists {key} "
                        f"for the runtime on {platform}, and the zip lacks it")
    bundle = {
        "file": zip_path.name, "platform": platform, "bundle": bundle_of(zip_path.name),
        "runtime": runtime, "runtime_libs": runtime_parts,
        "packages": sorted(packages, key=lambda p: p["name"].lower()),
    }
    return problems, bundle


def component(name, version, licence, kind="library", purl=None, parts=None,
              properties=None, source=None):
    ref = f"{kind}:{name}@{version}"
    if properties and "file" in properties:
        ref += "#" + properties["file"]
    item = {"type": kind, "bom-ref": ref, "name": name,
            "version": version, "licenses": [licence_entry(licence)]}
    if purl:
        item["purl"] = purl
    if source and source.startswith("http"):
        item["externalReferences"] = [{"type": "distribution", "url": source}]
    elif source:
        item.setdefault("properties", []).append({"name": "source", "value": source})
    if properties:
        item.setdefault("properties", []).extend(
            {"name": k, "value": v} for k, v in properties.items())
    if parts:
        item["components"] = parts
    return item


def sbom(bundle, mast_version):
    package_parts = []
    for p in bundle["packages"]:
        sub = [component(e["library"], e["version"], e["license"],
                         properties={"file": e["file"], "lgpl": "yes" if e.get("lgpl") else "no"},
                         source=e.get("source"))
               for e in p["libraries"]]
        sub += [component(n, v, "see the wheel of pip", properties={"vendored-in": "pip"})
                for n, v in p["vendored"]]
        package_parts.append(component(
            p["name"], p["version"], p["license"],
            purl=f"pkg:pypi/{p['name'].lower().replace('_', '-')}@{p['version']}",
            parts=sub or None))
    runtime = component(
        "CPython (python-build-standalone)", bundle["runtime"], "PSF-2.0",
        kind="platform",
        parts=[component(e["library"], e["version"], e["license"],
                         properties={"file": e["file"]})
               for e in bundle["runtime_libs"]] or None)
    files = component("MAST files (launchers, etc, var, contrib)",
                      mast_version, "BUSL-1.1", kind="file")
    top = {
        "type": "application", "bom-ref": "bundle:" + bundle["file"],
        "name": "MAST installer " + bundle["file"], "version": mast_version,
        "licenses": [licence_entry("BUSL-1.1")],
        "properties": [{"name": "platform", "value": bundle["platform"]},
                       {"name": "bundle", "value": bundle["bundle"]}],
        "components": [runtime, files] + package_parts,
    }
    return {
        "bomFormat": "CycloneDX", "specVersion": "1.6",
        "serialNumber": "urn:uuid:" + str(uuid.uuid5(
            uuid.NAMESPACE_URL, "mast-installer-sbom/" + bundle["file"])),
        "version": 1,
        "metadata": {"component": top,
                     "tools": {"components": [{"type": "application",
                               "name": "tools/bundle_inventory.py"}]}},
        "components": [top],
    }


def markdown(bundle):
    out = [f"# Inventory of {bundle['file']}", "",
           f"Platform {bundle['platform']}, bundle {bundle['bundle']}. "
           "Made by tools/bundle_inventory.py from the zip itself.", "",
           f"## Python runtime", "",
           f"CPython {bundle['runtime']} from python-build-standalone, PSF-2.0 "
           "(python/VERSION/LICENSE.txt).", ""]
    if bundle["runtime_libs"]:
        out += ["| File | Library | Licence |", "|---|---|---|"]
        out += [f"| {e['file']} | {e['library']} {e['version']} | {e['license']} |"
                for e in bundle["runtime_libs"]]
        out.append("")
    out += ["## Packages", "", "| Package | Version | Licence |", "|---|---|---|"]
    for p in bundle["packages"]:
        out.append(f"| {p['name']} | {p['version']} | {p['license']} |")
    out.append("")
    carriers = [p for p in bundle["packages"] if p["libraries"]]
    if carriers:
        out += ["## Libraries inside packages", ""]
        for p in carriers:
            out += [f"### {p['name']} {p['version']}", "",
                    "| File | Library | Version | Licence | Source |",
                    "|---|---|---|---|---|"]
            out += [f"| {e['file']} | {e['library']} | {e['version']} | "
                    f"{e['license']} | {e.get('source', '')} |"
                    for e in p["libraries"]]
            out.append("")
    pip = [p for p in bundle["packages"] if p["vendored"]]
    for p in pip:
        out += ["## Libraries vendored in pip", "",
                ", ".join(f"{n} {v}" for n, v in p["vendored"]), ""]
    out += ["## Files of MAST", "",
            "The launchers, and the folders etc, var, contrib, bin, doc, tmp "
            "and usrbin: BUSL-1.1 (LICENSE). THIRD_PARTY_NOTICES.md and "
            "licenses/ are at the top of the zip.", ""]
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("zips", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, help="folder for the results")
    parser.add_argument("--strict", action="store_true",
                        help="exit with status 1 if there is a problem")
    args = parser.parse_args(argv)
    data = json.loads(DATA.read_text(encoding="utf-8"))
    notices = check_licenses.NOTICES.read_text(encoding="utf-8")
    all_problems = []
    for zip_path in args.zips:
        problems, bundle = inventory(zip_path, data, notices)
        all_problems += problems
        out = args.out or zip_path.parent
        out.mkdir(parents=True, exist_ok=True)
        version = parse_name(zip_path.name)[0]
        stem = zip_path.stem
        (out / f"{stem}_inventory.md").write_text(markdown(bundle), encoding="utf-8")
        (out / f"{stem}_sbom.cdx.json").write_text(
            json.dumps(sbom(bundle, version), indent=2) + "\n", encoding="utf-8")
        print(f"{zip_path.name}: {len(bundle['packages'])} packages, "
              f"{sum(len(p['libraries']) for p in bundle['packages'])} bundled libraries")
    for problem in all_problems:
        print(problem)
    return 1 if (all_problems and args.strict) else 0


if __name__ == "__main__":
    sys.exit(main())
