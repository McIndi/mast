"""Allow-list licence check for installed Python packages.

Copied from the Adapt repository (tools/check_licenses.py, adapt PR 44), with
three changes for MAST: ZPL-2.1 is on the allow list (the policy lists it),
the MAST packages themselves are skipped (BUSL-1.1 is their own licence), and
REVIEWED_PACKAGES has Grant's rulings. Grant owns the policy and the review entries.

Policy: McIndi licence policy of 2026-12-23. LGPL and MPL-2.0 are reviewed-only:
they are not on the allow list, so a package under either needs a
REVIEWED_PACKAGES entry by exact version, with the reason written down. A
dual-licensed package needs no entry only when every OR branch is on the allow
list ("Apache-2.0 OR BSD-3-Clause"). If any branch is outside it
("MIT OR LGPL-3.0-only", "MIT OR GPL-3.0-or-later"), the package needs an
entry for that exact version that names the licence chosen.

Scope: Python package metadata and each package's RECORD file list. It does
not read the bundled libraries themselves and does not see programs such as
ffmpeg. Those are reviewed by hand and recorded in THIRD_PARTY_NOTICES.md.

Run it with the Python of an environment where MAST is installed:

    python tools/check_licenses.py

Rules. A package passes only if it has at least one usable declaration and
every usable declaration is accepted.

* Declarations: License-Expression, a short License field, and each
  "License ::" classifier, read with importlib.metadata. Each is judged alone.
  A GPL classifier fails even if the License-Expression is permissive.
* Normalise first: whitespace and folded lines collapse to single spaces.
* Accepted: the whole declaration is one entry of ALLOWED (known permissive
  identifiers and their usual PyPI spellings; not LGPL or MPL-2.0), or an SPDX expression
  where every AND operand and every OR option is accepted. A dual licence
  passes without an entry only when all its options are on the allow list
  ("Apache-2.0 OR BSD-3-Clause"). If any option is outside it
  ("MIT OR GPL-3.0-or-later"), the package needs a REVIEWED_PACKAGES entry
  for that exact version that names the licence chosen.
* In an expression, a leaf that is not allowed must still look like one plain
  SPDX id. A leaf with spaces, ";", "/" or "," fails the whole declaration.
* Everything else fails closed: GPL or AGPL in any option, WITH
  exceptions, LicenseRef-*, UNKNOWN, semicolons, slashes, commas, unbalanced
  or empty expressions.
* Not usable, so ignored: UNKNOWN or empty fields, empty classifiers and the
  bare "License :: OSI Approved".
* A legacy License field over 200 characters is licence prose. It is never
  accepted by itself, and no prose scan can accept it. The package then needs
  a License-Expression or an allowed classifier that passes, or it fails and
  must be reviewed by hand (REVIEWED_PACKAGES). The prose also fails the
  package if it mentions GPL or AGPL, so permissive text plus a GPL paragraph
  fails.
* A package with no usable declaration fails.
* AND and OR count only as separate uppercase words. "Foo-AND" is one id.
* Bundled shared libraries: if a distribution's RECORD lists a
  "*.libs/" or ".dylibs/" folder at any depth (every directory component of
  every entry is tested, so "pkg/vendor.libs/" counts; these are auditwheel,
  delvewheel or delocate copies of another project's libraries), its name must appear in THIRD_PARTY_NOTICES.md, or the
  package fails. That file lists each bundled library and its licence; the
  text itself is checked in review. A package's own compiled extension needs
  nothing. This check also applies to reviewed packages.
* To accept a package after a manual check, add (lower-case name, exact
  version): "note on where the licence was checked" to REVIEWED_PACKAGES.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path
from importlib import metadata

_SPDX = [
    "MIT", "MIT-0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Apache-2.0",
    "PSF-2.0", "Zlib", "Unlicense", "0BSD", "Python-2.0", "HPND",
    "CC0-1.0", "CNRI-Python", "TCL", "BlueOak-1.0.0", "ZPL-2.1",
]
_LEGACY = [
    "MIT License", "BSD", "BSD License", "BSD 2-Clause", "BSD 3-Clause",
    "BSD 2-Clause License", "BSD 3-Clause License", "New BSD License",
    "Simplified BSD License", "Apache 2.0", "Apache License 2.0",
    "Apache License, Version 2.0", "Apache Software License", "Apache-2",
    "ISC License", "ISC License (ISCL)", "PSF", "Python Software Foundation License",
    "zlib/libpng License",
    "The Unlicense (Unlicense)", "Public Domain", "Historical Permission Notice and Disclaimer (HPND)",
]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


ALLOWED = {_norm(x).casefold() for x in _SPDX + _LEGACY}

# Packages accepted after a manual check. Key: (lower-case name, exact
# version). Value: the reason, including where the licence was checked and
# what the licence requires of a closed build. A new version needs a new entry.
REVIEWED_PACKAGES: dict[tuple[str, str], str] = {
    # Grant's rulings of 2026-12-27 (PR 265); paramiko and keyutils SPDX
    # corrected 2026-12-28 (PR 267). The licence texts are in
    # licenses/, and THIRD_PARTY_NOTICES.md has the source links.
    ("cherrypy", "18.10.0"): (
        "Allowed as BSD-3-Clause. LICENSE.md at tag v18.10.0 is the BSD "
        "3-clause text (licenses/BSD-3-Clause-CherryPy.txt); 'Freely "
        "Distributable' is an old classifier only. "
        "Source: https://github.com/cherrypy/cherrypy/tree/v18.10.0"
    ),
    ("certifi", "2026.10.23"): (
        "Allowed as MPL-2.0, used unmodified from PyPI, with no change to "
        "its files, so no MPL source needs publishing; the licence text is "
        "in licenses/MPL-2.0.txt. Source: "
        "https://pypi.org/project/certifi/2026.10.23/. Each new version "
        "needs a new entry."
    ),
    ("dulwich", "1.2.21"): (
        "Allowed. The declaration is 'Apache-2.0 OR GPL-2.0-or-later'. "
        "McIndi chooses Apache-2.0 (licenses/Apache-2.0.txt). "
        "Source: https://pypi.org/project/dulwich/1.2.21/"
    ),
    ("paramiko", "5.1.0"): (
        "Allowed. LGPL-2.1-or-later, a normal package from PyPI that a user can "
        "replace (docs: the install guide, 'Replacing a library'). "
        "Text: licenses/LGPL-2.1.txt. "
        "Source: https://pypi.org/project/paramiko/5.1.0/"
    ),
    ("psycopg", "3.3.9"): (
        "Allowed. LGPL-3.0-only, a normal package from PyPI that a user "
        "can replace. Text: licenses/LGPL-3.0.txt (and licenses/GPL-3.0.txt "
        "that it refers to). Source: https://pypi.org/project/psycopg/3.3.9/"
    ),
    ("psycopg-binary", "3.3.9"): (
        "Allowed. LGPL-3.0-only, a normal package from PyPI that a user "
        "can replace (psycopg[c] with the system libpq). It bundles "
        "libraries, listed in THIRD_PARTY_NOTICES.md, among them two "
        "LGPL libraries in the Linux wheel: libkeyutils (LGPL-2.0-or-later) "
        "and libcrypt (libxcrypt, LGPL-2.1-or-later). Texts: licenses/LGPL-3.0.txt and "
        "licenses/LGPL-2.1.txt. Source of the package: "
        "https://github.com/psycopg/psycopg/tree/3.3.9 and "
        "https://pypi.org/project/psycopg-c/3.3.9/. Source of the two "
        "libraries: the release of MAST has keyutils-1.5.8-3.el7.src.rpm "
        "and libxcrypt-4.5.2.tar.xz as assets."
    ),
    # tempora 5.13.0 ships no licence text and no licence metadata, so it
    # has no entry here and pyproject.toml pins tempora==5.12.0 (Apache-2.0
    # in its metadata). Do not add an entry for 5.13.0 without a licence.
}

# The distributions that this repository ships (the core and the plugins).
# Their licence is BUSL-1.1.
SELF = {"mcindi-mast", "mcindi-mast-datapower", "mcindi-mast-linux"}

_WORD = re.compile(r"\(|\)|[^\s()]+")


def _tokenize(text: str) -> list[str]:
    """Split into "(", ")", "AND", "OR" and leaves. AND and OR count only as
    whole uppercase words, so an id such as "Foo-AND" or "Foo-OR" stays one
    leaf. Adjacent non-operator words join into one leaf."""
    tokens: list[str] = []
    for word in _WORD.findall(text):
        if word in ("(", ")", "AND", "OR"):
            tokens.append(word)
        elif tokens and tokens[-1] not in ("(", ")", "AND", "OR"):
            tokens[-1] += " " + word
        else:
            tokens.append(word)
    return tokens
_GPL = re.compile(r"(?<![A-Za-z])A?GPL|GNU General Public|GNU Affero", re.IGNORECASE)
_LGPL_NAMES = re.compile(
    r"GNU\s+(?:Library\s+or\s+)?(?:Lesser|Library)\s+General\s+Public"
    r"|(?:Library\s+or\s+)?Lesser\s+General\s+Public|LGPL[\w.+-]*",
    re.IGNORECASE,
)


_REVIEW_ONLY = re.compile(r"LGPL|Lesser|MPL|Mozilla", re.IGNORECASE)


class _Bad(ValueError):
    pass


_SPDX_ID = re.compile(r"[A-Za-z0-9.+-]+")


def _leaf(text: str) -> bool:
    """True for an allowed leaf. A leaf that is neither allowed nor shaped like
    a plain SPDX id (spaces, ";", "/", "," inside) is malformed: reject the
    whole declaration, even inside an OR."""
    text = text.strip()
    if text.casefold() in ALLOWED:
        return True
    if not _SPDX_ID.fullmatch(text):
        raise _Bad(f"malformed leaf {text!r}")
    return False


def _or(tokens, pos):
    ok, pos = _and(tokens, pos)
    while pos < len(tokens) and tokens[pos] == "OR":
        right, pos = _and(tokens, pos + 1)
        ok = ok and right
    return ok, pos


def _and(tokens, pos):
    ok, pos = _primary(tokens, pos)
    while pos < len(tokens) and tokens[pos] == "AND":
        right, pos = _primary(tokens, pos + 1)
        ok = ok and right
    return ok, pos


def _primary(tokens, pos):
    if pos >= len(tokens):
        raise _Bad("unexpected end")
    token = tokens[pos]
    if token == "(":
        ok, pos = _or(tokens, pos + 1)
        if pos >= len(tokens) or tokens[pos] != ")":
            raise _Bad("missing )")
        return ok, pos + 1
    if token in (")", "AND", "OR"):
        raise _Bad(f"unexpected {token}")
    return _leaf(token), pos + 1


def accepted(declaration: str) -> bool:
    """True when the declaration meets the allow rule in the module docstring."""
    text = _norm(declaration)
    if not text:
        return False
    if text.casefold() in ALLOWED:  # one known identifier or spelling
        return True
    tokens = _tokenize(text)
    try:
        ok, pos = _or(tokens, 0)
        if pos != len(tokens):
            raise _Bad("trailing tokens")
    except _Bad:
        return False
    return ok


def declarations(dist: metadata.Distribution) -> tuple[list[str], list[str]]:
    """Return (usable declarations, licence texts to scan for GPL)."""
    meta = dist.metadata
    usable: list[str] = []
    texts: list[str] = []
    for key in ("License-Expression", "License"):
        value = _norm(meta.get(key) or "")
        if not value or value.upper() in {"UNKNOWN", "NONE"}:
            continue
        if key == "License" and len(value) > 200:
            texts.append(value)
        else:
            usable.append(value)
    for classifier in meta.get_all("Classifier") or []:
        if not classifier.startswith("License ::"):
            continue
        parts = [p.strip() for p in classifier.split("::")]
        last = parts[-1]
        if not last or last in {"License", "OSI Approved"}:
            continue  # empty or generic: says nothing about the licence
        usable.append(last)
    return usable, texts


NOTICES = Path(__file__).resolve().parent.parent / "THIRD_PARTY_NOTICES.md"
_LIBS_DIR = re.compile(r"[^/]*\.libs|\.dylibs")


def bundled_lib_folders(dist: metadata.Distribution) -> list[str]:
    """Bundled-library folders listed in the distribution's RECORD, at any depth.
    Every directory component of every entry is tested: "<name>.libs"
    (auditwheel, delvewheel) and ".dylibs" (delocate, "numpy/.dylibs"). The
    folder can sit inside the package ("pkg/vendor.libs"). "pandas/_libs" is
    not one: it has no dot before "libs"."""
    found = set()
    # Read RECORD itself: dist.files drops entries whose file is not on disk.
    for row in csv.reader((dist.read_text("RECORD") or "").splitlines()):
        if not row:
            continue
        parts = row[0].replace("\\", "/").split("/")
        for i, part in enumerate(parts[:-1]):
            if _LIBS_DIR.fullmatch(part):
                found.add("/".join(parts[: i + 1]))
    return sorted(found)


def _named_in(name: str, notices: str) -> bool:
    """True if the package name appears as a whole word, ignoring case and
    treating "-", "_" and "." as the same."""
    parts = [re.escape(p) for p in re.split(r"[-_.]+", name) if p]
    pattern = r"(?<![A-Za-z0-9])" + r"[-_.]+".join(parts) + r"(?![A-Za-z0-9])"
    return re.search(pattern, notices, re.IGNORECASE) is not None


def check_distributions(dists, notices_text: str | None = None) -> list[str]:
    """Return one problem line per failing package. notices_text is the text of
    THIRD_PARTY_NOTICES.md (default: read it from the repository)."""
    if notices_text is None:
        notices_text = NOTICES.read_text(encoding="utf-8") if NOTICES.exists() else ""
    problems = []
    for dist in dists:
        name = dist.metadata.get("Name") or ""
        if not name or name.lower().replace("_", "-") in SELF:
            continue
        version = dist.version or ""
        folders = bundled_lib_folders(dist)
        if folders and not _named_in(name, notices_text):
            problems.append(
                f"{name} {version}: bundles shared libraries ({', '.join(folders)}) "
                "but is not named in THIRD_PARTY_NOTICES.md; list each bundled library and its licence there"
            )
        if (name.lower(), version) in REVIEWED_PACKAGES:
            continue
        label = f"{name} {version}"
        usable, texts = declarations(dist)
        bad = [d for d in usable if not accepted(d)]
        bad += [t[:60] + "..." for t in texts if _GPL.search(_LGPL_NAMES.sub(" ", t))]
        if not usable:
            why = (
                "only a long legacy License text, which is not accepted"
                if texts else "no usable licence declaration"
            )
            problems.append(f"{label}: {why}; fix the metadata or review it in REVIEWED_PACKAGES")
        for decl in bad:
            hint = "; LGPL and MPL need a review entry" if _REVIEW_ONLY.search(decl) else ""
            problems.append(f"{label}: licence not accepted ({decl[:80]!r}){hint}")
    return sorted(set(problems))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Accept installed Python packages only if every licence declaration "
            "is a known permissive licence. Fails closed. Wheels that bundle "
            "shared libraries must be named in THIRD_PARTY_NOTICES.md. Does not "
            "inspect programs such as ffmpeg."
        ),
        epilog=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.parse_args(argv)
    problems = check_distributions(metadata.distributions())
    for line in problems:
        print(line)
    if problems:
        print(
            "To review a package: check its licence, then add (name, version): "
            "note to REVIEWED_PACKAGES in tools/check_licenses.py."
        )
        return 1
    print("All installed packages have accepted licence declarations.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
