# Third-party notices

MAST ships other people's software. This file lists the packages that needed a licence review, the libraries that one of them carries inside its wheel, and where to get the source of the LGPL parts. The full texts of the licences are in the folder `licenses/`.

It covers the versions that `uv.lock` pins. A new version of a reviewed package needs a new review (see `tools/check_licenses.py`).

The installers (the zip files) also carry the Python runtime and all packages. The full list of each zip, with versions and licences, is made by `tools/bundle_inventory.py` when a release is built. It is attached to the release next to each zip as `ZIPNAME_inventory.md`, and as the SBOM `ZIPNAME_sbom.cdx.json` of that zip.

## Packages that needed a review

Grant ruled on each of these on 2026-12-27. The follow-up of 2026-12-28 (PR 267) changed the licence that we record for paramiko to LGPL-2.1-or-later. The entries are in `REVIEWED_PACKAGES` of `tools/check_licenses.py`.

| Package | Version | Licence we use | Licence text | Source |
|---|---|---|---|---|
| CherryPy | 18.10.0 | BSD-3-Clause | `licenses/BSD-3-Clause-CherryPy.txt` | [cherrypy-18.10.0.tar.gz](https://files.pythonhosted.org/packages/93/e8/2f7ef142d1962d08a8885c4c9942212abecad6a80ccdd1620fd1f5c993fd/cherrypy-18.10.0.tar.gz) |
| certifi | 2026.10.23 | MPL-2.0 | `licenses/MPL-2.0.txt` | [certifi-2026.10.23.tar.gz](https://files.pythonhosted.org/packages/fd/11/b524cbd9bbdaca58608e4cf4053fd463417549e1959fa8d3aa18319f9555/certifi-2026.10.23.tar.gz) |
| dulwich | 1.2.21 | Apache-2.0 (our choice, see below) | `licenses/Apache-2.0.txt` | [dulwich-1.2.21.tar.gz](https://files.pythonhosted.org/packages/01/d1/01adf1db003374db4c2a70f7bae757ddfc39a33d9fb5ab765522b4d339e6/dulwich-1.2.21.tar.gz) |
| paramiko | 5.1.0 | LGPL-2.1-or-later | `licenses/LGPL-2.1.txt` | [paramiko-5.1.0.tar.gz](https://files.pythonhosted.org/packages/76/cb/b1fde76618d84b1acf54d3d03d2b833ba5878afd12b9899346cc080f209d/paramiko-5.1.0.tar.gz) |
| psycopg | 3.3.9 | LGPL-3.0-only | `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt` | [psycopg-3.3.9.tar.gz](https://files.pythonhosted.org/packages/b4/74/ff710399dfa9fe9b546c2f5a05ea2f9b9d1dc2145c0b59e53a3fa2013679/psycopg-3.3.9.tar.gz) |
| psycopg-binary | 3.3.9 | LGPL-3.0-only, with the libraries below | `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt` | [psycopg_c-3.3.9.tar.gz](https://files.pythonhosted.org/packages/bc/2b/09dece13af82681cad81a70d21da76ecf37bc280a15693a3fe966751649f/psycopg_c-3.3.9.tar.gz), and [the tag 3.3.9](https://github.com/psycopg/psycopg/tree/3.3.9) |

certifi is MPL-2.0. MAST uses it as it comes from PyPI and does not change its files, so there is no MPL source of ours to publish.

CherryPy 18.10.0 declares "Freely Distributable" as an old classifier. Its `LICENSE.md` at the tag `v18.10.0` is the BSD 3-clause text, and `licenses/BSD-3-Clause-CherryPy.txt` is that file.

### dulwich: the licence that McIndi chooses

dulwich 1.2.21 is offered under "Apache-2.0 OR GPL-2.0-or-later". McIndi chooses **Apache-2.0**.

### tempora

tempora 5.13.0 ships no licence text and no licence metadata. MAST pins tempora to 5.12.0 in `pyproject.toml` (CherryPy needs only 1.8 or later). tempora 5.12.0 declares Apache-2.0. Do not lift the pin without a licence review.

## Libraries inside psycopg-binary 3.3.9

The wheels of psycopg-binary carry copies of other projects' libraries. They are listed here for the wheels that the installers use (Python 3.15, one wheel for each platform). The versions of the libpq and OpenSSL are the ones that psycopg named in its build of 3.3.9, and the version strings in the files.

### Linux x86_64 (`psycopg_binary.libs/`, built in the manylinux2014 image)

| File | Library | Licence | Source |
|---|---|---|---|
| `libpq-*.so.5.18` | PostgreSQL libpq 18.6 | PostgreSQL License | https://www.postgresql.org/ftp/source/v18.6/ |
| `libssl-*.so.3`, `libcrypto-*.so.3` | OpenSSL 3.5.9 | Apache-2.0 | https://github.com/openssl/openssl/releases/tag/openssl-3.5.9 |
| `libkrb5-*.so.3.3`, `libk5crypto-*.so.3.1`, `libgssapi_krb5-*.so.2.2`, `libkrb5support-*.so.0.1`, `libcom_err-*.so.3.0` | MIT Kerberos 5 1.22.2 | MIT-style (the krb5 licence) | https://kerberos.org/dist/krb5/1.22/krb5-1.22.2.tar.gz |
| `libcom_err-*.so.2.1` | libcom_err of e2fsprogs (CentOS 7) | MIT | CentOS 7 source package e2fsprogs |
| `libldap-*.so.2.0.200`, `liblber-*.so.2.0.200` | OpenLDAP 2.6.16 | OpenLDAP Public License 2.8 | https://www.openldap.org/software/download/OpenLDAP/openldap-release/ |
| `libsasl2-*.so.3.0.0` | Cyrus SASL 2.1.26 (CentOS 7) | BSD-style (CMU) | CentOS 7 source package cyrus-sasl |
| `libkeyutils-*.so.1.5` | keyutils 1.5.8 (keyutils-libs-1.5.8-3.el7) | **LGPL-2.0-or-later** | keyutils-1.5.8-3.el7.src.rpm (see below) |
| `libcrypt-*.so.1` | libxcrypt 4.5.2 (inferred, see below) | **LGPL-2.1-or-later** | libxcrypt-4.5.2.tar.xz (see below) |

Evidence for the two LGPL libraries, one line each:

- libkeyutils 1.5.8: inferred from the version string `keyutils-1.5.8` in the `.so` and from the yum install of `keyutils-libs` in the build of psycopg 3.3.9 on the manylinux2014 image (CentOS 7, where 1.5.8-3.el7 is the only build of 1.5.8).
- libcrypt (libxcrypt) 4.5.2: **inferred, not verified**. The file has no libxcrypt version string. The evidence is the manylinux2014 image pin of cibuildwheel 4.2.0 (2026.08.04-1), which builds libxcrypt 4.5.2 from source, and the clang 22.1.8 string of that image in the `.so`. The check in the release only detects a change of that build image, not the version of the library.

The release build compares these strings with `sbom/bundled-libs.json` and fails if a new build of psycopg-binary changes them. The longer account: the string `keyutils-1.5.8` is in the file `libkeyutils`, and `psycopg/tools/ci/build_libpq.sh` at the tag 3.3.9 installs `keyutils-libs-devel` with yum in the manylinux2014 image (CentOS 7), where 1.5.8-3.el7 is the only build of 1.5.8. The pypa/manylinux image that cibuildwheel 4.2.0 pins for manylinux2014 (2026.08.04-1) builds libxcrypt 4.5.2 from source; `libcrypt` carries the clang 22.1.8 string of that image. These versions were not compared with a build log of psycopg, and the version of libxcrypt stays inferred.

### macOS arm64 and x86_64 (`psycopg_binary/.dylibs/`)

| File | Library | Licence |
|---|---|---|
| `libpq.5.dylib` | PostgreSQL libpq 18.6 | PostgreSQL License |
| `libssl.3.dylib`, `libcrypto.3.dylib` | OpenSSL 3.5.9 | Apache-2.0 |
| `libkrb5.3.3.dylib`, `libk5crypto.3.1.dylib`, `libgssapi_krb5.2.2.dylib`, `libkrb5support.1.1.dylib`, `libcom_err.3.0.dylib` | MIT Kerberos 5 1.22.2 | MIT-style (the krb5 licence) |
| `libldap.2.dylib`, `liblber.2.dylib` | OpenLDAP 2.6.16 | OpenLDAP Public License 2.8 |

### Windows x86_64 (`psycopg_binary.libs/`, DLLs from vcpkg)

| File | Library | Licence |
|---|---|---|
| `libpq-*.dll` | PostgreSQL libpq 18.4 | PostgreSQL License |
| `libssl-3-x64-*.dll`, `libcrypto-3-x64-*.dll` | OpenSSL 3.6.5 | Apache-2.0 |

The versions of the Windows DLLs are the product versions in the files.

## Your rights to the LGPL parts

These components are under the GNU Lesser General Public License (LGPL). Each is a separate work with its own licence from its authors:

| Component | Licence | Text |
|---|---|---|
| paramiko 5.1.0 | LGPL-2.1-or-later | `licenses/LGPL-2.1.txt` |
| psycopg 3.3.9 | LGPL-3.0-only | `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt` |
| psycopg-binary 3.3.9 | LGPL-3.0-only | `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt` |
| libkeyutils 1.5.8 (Linux installers) | LGPL-2.0-or-later upstream, used under LGPL-2.1 | `licenses/LGPL-2.1.txt` |
| libcrypt, libxcrypt 4.5.2 (inferred) (Linux installers) | LGPL-2.1-or-later | `licenses/LGPL-2.1.txt` |

What the source files of each say. The 37 files of paramiko 5.1.0 that carry a licence header, and the files of the libxcrypt 4.5.2 source (the version of libxcrypt is inferred, see above), say "version 2.1 of the License, or (at your option) any later version". The keyutils 1.5.8 library files say "version 2 of the License, or (at your option) any later version": upstream, keyutils is LGPL-2.0-or-later. MAST uses keyutils under LGPL-2.1, as the "or later" wording allows, and `licenses/LGPL-2.1.txt` is the text that ships for it. The same holds for paramiko and libxcrypt. psycopg 3.3.9 declares LGPL-3.0-only in its metadata and has no "or later" header, so it stays LGPL-3.0-only.

These are the only LGPL components that the review found. The inventory of each installer (`ZIPNAME_inventory.md`) lists every package with its licence.

The LICENSE file of MAST covers MAST only. It does not cover these components. You have the rights below to each of them whatever licence you hold for MAST: the Business Source License in the `LICENSE` file, or a commercial licence.

Each licence sets conditions on the terms under which MAST is given to you. They differ, so here they are one by one, in the words of the licence texts in the folder `licenses/`.

- LGPL-2.1 section 6 (paramiko, libkeyutils, libcrypt): MAST may be given to you under terms of our choice "provided that the terms permit modification of the work for the customer's own use and reverse engineering for debugging such modifications".
- LGPL-3.0 section 4 (psycopg, psycopg-binary): MAST may be given to you under terms of our choice "that, taken together, effectively do not restrict modification of the portions of the Library contained in the Combined Work and reverse engineering for debugging such modifications".
- Relinking: the components ship as separate files that you can replace, and "Replacing a library" in the installation guide has the steps. Each licence sets out the ways to let you relink or recombine: LGPL-2.1 section 6 lists a to e, and LGPL-3.0 section 4d lists 0 and 1. This file does not say that a particular one is met.
- Source: the written offer below.
- Notices and licence texts: LGPL-3.0 section 4a asks for "prominent notice with each copy of the Combined Work that the Library is used in it and that the Library and its use are covered by this License", and section 4b for "a copy of the GNU GPL and this license document". LGPL-2.1 section 6 asks for the same notice and for a copy of the licence. This section is that notice, and the folder `licenses/` has the copies.

The LGPL gives you the rights in each component. McIndi gives you the right to reverse engineer MAST for that debugging, because the LGPL requires it, whatever MAST licence you hold. This right is for that purpose only. Ask us if anything is unclear: security@mcindi.com.

## LGPL parts: how to replace them, and where the source is

Every LGPL part of MAST is a separate file. You can replace it with a modified build of the same library that is interface-compatible with the version shipped.

- paramiko, psycopg and psycopg-binary are normal packages in the folder `python/VERSION/Lib/site-packages` (Windows) or `python/VERSION/lib/pythonX.Y/site-packages` (Linux and macOS). The install guide has the steps. The package that you install must be a build of the same library that is interface-compatible with the version shipped.
- libkeyutils and libcrypt are plain files in `psycopg_binary.libs/`. A modified build of the same library that is interface-compatible with the version shipped can replace each one. The same file name is not enough: the build must be compatible. `psycopg[c]` with the libpq of your system makes `psycopg_binary` unnecessary.

The source of the two Linux libraries (the version of libxcrypt, 4.5.2, is inferred, see above) is attached to each release of MAST that has a Linux installer, as these files:

- `keyutils-1.5.8-3.el7.src.rpm` (sha256 `eff16e16f707fd28436afe4cf7b7c2e34b9f827e7f6beacf3c6eecbf74e9f850`)
- `libxcrypt-4.5.2.tar.xz` (sha256 `71513a31c01a428bccd5367a32fd95f115d6dac50fb5b60c779d5c7942aec071`)

The source of paramiko and psycopg is in the links of the table above.

### Written offer

Two offers, one for each licence. Ask at: security@mcindi.com.

LGPL-2.1 components (paramiko, libkeyutils, libcrypt): this is the written offer of LGPL-2.1 section 6c. For three years from the date of each release of MAST that carries one of them, McIndi Solutions, LLC will give anyone who asks, for a charge no higher than the cost of performing the distribution, the materials that section 6a of LGPL-2.1 names: "the complete corresponding machine-readable source code for the Library including whatever changes were used in the work" and, "if the work is an executable linked with the Library, with the complete machine-readable 'work that uses the Library', as object code and/or source code, so that the user can modify the Library and then relink to produce a modified executable containing the modified Library".

LGPL-3.0 components (psycopg, psycopg-binary): For three years from the date of each release of MAST that carries one of them, McIndi Solutions, LLC will give anyone who asks, for a charge no higher than the cost of performing the distribution, the complete corresponding source of the component as that release of MAST ships it. This is a promise by McIndi, not an offer under a section of LGPL-3.0.

## Production on PostgreSQL

The documentation of psycopg advises `psycopg[c]` or the libpq of your system for production, not `psycopg-binary`: the libpq and OpenSSL inside the binary wheel get no operating system security updates. MAST ships `psycopg[binary]` in this release.
