[Back to index](./index.html)
<h1>MAST Version {0}</h1>
<h2>Installation Guide</h2>

[TOC]

# Introduction

MAST can manage IBM DataPower appliances, Linux hosts, or both from one
installation. Choose the core, DataPower, Linux, or combined bundle for your
targets. The MAST host and the systems it manages are separate: for example, you
can run MAST on Windows and manage Linux hosts remotely. For additional target
types, see the [Plugin Author's Guide](./plugins.html).

# Requirements

* 4 CPUs
* 8 GB RAM
* 64 GB storage

The following platforms are supported:

* Linux, with glibc 2.28 or newer (for example RHEL 8, Debian 10 or Ubuntu 20.04)
* Windows
* macOS

The installation zip file has its own Python and every library that MAST
needs, so nothing else has to be installed and no internet access is needed.

## Security concerns

* Run MAST under an account of its own, on a server for MAST alone. Whoever can read
the files of that account can read the stored passwords of the appliances: the
database and the key files are there. The Operator's Guide says what MAST protects,
and what it does not, under "What MAST protects".
* The web GUI needs a TLS certificate. It does not start without one, see "First run".
* If you can, let the management interfaces of the appliances accept connections only
from the MAST server.

# Installing MAST

Download the installer for your platform from the
[releases](https://github.com/McIndi/mast/releases).
The easiest way to install MAST is to place the installation zip file
in the directory you want your MAST installation and extract it. That directory is
`$MAST_HOME`. Put your own configuration in `$MAST_HOME/etc/local`: a file there
overrides the settings of the file with the same name in `$MAST_HOME/etc/default`.

The launcher `mast` in `$MAST_HOME` (`mast.bat` on Windows) is the usual way to run
MAST: `./mast datapower list-domains ...`, `./mast targets list`, `./mast web`.
`./mast` alone lists its roots and the installed plugins. `./mast-python` is the
Python of the installation, for the scripts in `contrib`. The console script `mast` in
`$MAST_HOME/python/<version>/bin` (`Scripts` on Windows) also works from any directory,
for example through a link in `/usr/local/bin`. On macOS it needs macOS 13 or newer.

## Installing from the packages (pip)

MAST is also three Python packages: the core, `mcindi-mast`, and its
plugins, `mcindi-mast-datapower` and `mcindi-mast-linux`. For a package
installation, build wheels from the selected version of the source with
`uv build --all-packages --wheel`, or obtain them from your package
administrator. In a virtual environment of Python 3.13 or newer, install
the core wheel and the plugin wheels you need. To install both plugins
from a wheel directory containing only this build's wheels:

    :::bash
    python3 -m venv /opt/mast/venv
    /opt/mast/venv/bin/pip install /path/to/dist/mcindi_mast*.whl
    /opt/mast/venv/bin/mast setup install /opt/mast/home
    /opt/mast/venv/bin/mast jobs upgrade-db

`mast setup install` makes the home in an empty folder (or one that does
not exist yet), with the files that core and each installed plugin give
a home: the default configuration in `etc/default`, the SOMA specs of
DataPower, the documents and the scripts of `contrib`. It records the
home in the virtual environment, so that `mast` finds it from any folder;
`--home PATH` or `MAST_HOME` name another one. If the environment has a
home already, it refuses: `--no-record` makes a home that the
environment does not use, and `--replace-record` makes the new one its
home (the old one stays as it is).

After you upgrade the packages (or install another plugin), bring the
home up to date, then its database:

    :::bash
    /opt/mast/venv/bin/mast setup upgrade
    /opt/mast/venv/bin/mast jobs upgrade-db

`mast setup upgrade` adds the files that the home lacks and replaces
those that nobody changed. A file that you changed is kept, and the new
one is put next to it as `NAME.new`, for you to compare. It never writes
over `etc/local`, which holds the keys and the settings of this
installation (put your changes to the configuration there, not in
`etc/default`).

## The bundles

Each release has four bundles, as installers and as images: the core
alone, the core with the Linux plugin, the core with the DataPower
plugin, and the core with both. The name of an installer says its
bundle (`MAST-VERSION_core_...`, `_linux_`, `_datapower_`; the full
bundle has no word), and so does the tag of an image
(`ghcr.io/mcindi/mast:VERSION-core`, `-linux`, `-datapower`;
`VERSION` and `latest` are the full bundle). A bundle has only the
packages of its plugins.

## Checking what you downloaded

Each installer and each image of a release has an attestation of where
it was built (the workflow and the commit of the release), signed by
GitHub. Each installer also has an attestation of its own software bill
of materials (`ZIPNAME_sbom.cdx.json` in the release, with the list of
its parts in `ZIPNAME_inventory.md`). Check one with the GitHub CLI
before you install it:

    :::bash
    gh attestation verify MAST-VERSION_py3.15.2_linux.zip -R McIndi/mast
    gh attestation verify oci://ghcr.io/mcindi/mast:VERSION -R McIndi/mast

Releases v4.0.0-rc1 to v4.0.0-rc4 were signed under the old name. Check them
with `-R McIndi/mast3`.

`SHA256SUMS` in the release has the checksum of each file.

## Replacing a library

Parts of MAST are under the LGPL: paramiko (LGPL-2.1-or-later), psycopg and
psycopg-binary (LGPL-3.0-only), and, in the Linux installers, libkeyutils
(LGPL-2.0-or-later upstream, used by MAST under LGPL-2.1) and libcrypt
(libxcrypt 4.5.2, the version is inferred; LGPL-2.1-or-later). You have
these rights to them whatever licence you hold for MAST (the Business
Source License of the `LICENSE` file, or a commercial licence). The
`LICENSE` file of MAST covers MAST only. `licenses/LGPL-2.1.txt` is the
text that ships for the libraries used under LGPL-2.1.

* LGPL-2.1 section 6 (paramiko, libkeyutils, libcrypt) requires that the
  terms "permit modification of the work for the customer's own use and
  reverse engineering for debugging such modifications".
* LGPL-3.0 section 4 (psycopg, psycopg-binary) requires terms that
  "effectively do not restrict modification of the portions of the
  Library contained in the Combined Work and reverse engineering for
  debugging such modifications".
* You may get the complete corresponding source of each library
  (`THIRD_PARTY_NOTICES.md` has the links and the written offer).

The LGPL gives you the rights in each library. McIndi gives you the right
to reverse engineer MAST for that debugging, because the LGPL requires it,
whatever MAST licence you hold.

The installers keep psycopg, psycopg-binary and paramiko (the LGPL parts)
as separate files that you can replace. `THIRD_PARTY_NOTICES.md` at the
top of the installer lists them and the libraries that psycopg-binary
carries. Run pip with the Python of the installation (on Windows,
`mast-python.bat`):

    :::bash
    ./mast-python -m pip install --force-reinstall --no-deps paramiko==VERSION

* **psycopg or paramiko**: install a build of the same library that is
  interface-compatible with the version shipped, as above.
  On a computer with no internet access, download the wheel elsewhere
  (`pip download --no-deps`) and give the file to pip.
* **psycopg-binary**: for production on PostgreSQL, use the libpq of your
  system and not the one in the wheel, which gets no security updates
  from your operating system. Remove the wheel and build the C
  implementation of the same version of psycopg (it needs a compiler and
  the libpq headers):

        :::bash
        ./mast-python -m pip uninstall psycopg-binary
        ./mast-python -m pip install "psycopg[c]==VERSION"

* **A library inside psycopg-binary on Linux**: the libraries are plain
  files in `psycopg_binary.libs` of the `site-packages` folder. A modified
  build of the same library that is interface-compatible with the version
  shipped can replace the file. The same file name is not enough: the
  build must be compatible.

A change like this is yours: MAST tests the versions of `uv.lock`.

## Installing in containers

Use an image of a release (see "The bundles"), or build one from a
checkout (`--build-arg PLUGINS=none|linux|datapower|all`, `all` by
default), and run its `init` role before its `web` and `worker` roles:

    :::bash
    podman build -f files/container/Containerfile -t mast .
    podman volume create mast-home
    podman run --rm -v mast-home:/mast/home mast init
    podman run --rm -it -v mast-home:/mast/home mast users add-first-admin -u NAME
    podman run -d -v mast-home:/mast/home -p 5000:5000 mast web
    podman run -d -v mast-home:/mast/home mast worker

The image holds no secret, runs as a user with no privilege (uid 10001),
and works with `--read-only --tmpfs /tmp`: everything that MAST writes is
in its home, the volume `/mast/home`, and in `/tmp`. It has these roles:

| Role | What it runs |
|---|---|
| `init` | Makes the home, or brings it up to date. Gives the web UI a self-signed certificate, if it has none. Upgrades the database. Run it before the services, and again after each new image. |
| `web` | The web UI and its API, on port 5000 (HTTPS). |
| `worker` | A worker of the job queue. Every worker also queues the jobs of the schedules: there is no other scheduler. |
| any other | That command of `mast`, for example `users add-first-admin -u NAME`. |

`remote` needs no home, no `init` and no volume: see [Pipelines and the
API](./operations.html#pipelines-and-the-api). The image `VERSION-core` is
enough for it, with every plugin.

To run several containers with PostgreSQL, set `POSTGRES_PASSWORD` and use
the compose file of the repository. `web` and the workers start after
`init` ends, and find the database through `MAST_JOBS_DB_URL`:

    :::bash
    podman compose -f files/container/compose.yaml up -d
    podman compose -f files/container/compose.yaml run --rm init users add-first-admin -u NAME

`etc/local` of the home holds the keys of the installation (see "Backups"
in the Operator's Guide). Every container that uses the home shares them
through the volume: back it up, and protect it as you protect the keys.
Replace the self-signed certificate (`etc/crypto/cert/mast.crt` and
`etc/crypto/private/mast.key`) with one that your browsers trust.

# Upgrading from MAST 3.x

MAST 4.0 does not open a 3.x installation: install 4.0 in a new home
and import 3.x into it, once. You do not have to upgrade 3.x first: the
import reads every release from 3.14.10 to 3.15.2.1. Stop its workers and
mastd, so that nothing changes while you import.

    :::bash
    mast setup install /opt/mast4/home
    mast jobs upgrade-db
    mast setup import-v3 /opt/mast3            # a rehearsal: it only reports
    mast setup import-v3 /opt/mast3 --apply    # the import

The rehearsal lists what would be imported, and what would not and why.
From a released 3.x, the import brings in:

* the appliances of `hosts.conf`, `environments.conf` and
`appliances.conf`, as targets of the kind `datapower`, with their ports
and settings. The settings of `[global]` that you changed come too. An
alias keeps its name as `hosts.conf` writes it. In 3.x its case did not
matter; in 4.0 the case of the name of a target does;
* the environments, as fleets. If an environment and an appliance have the
same name, the appliance gets another one (`NAME-1`).

A released 3.x has no users and no stored credentials. After the import,
add the first admin (`mast users add-first-admin -u NAME`) and store the
credentials (`mast credentials add`). Mark the fleets that are production
(`mast fleets update`).

The tasks of `etc/crontab` are not imported. The report names the 4.0
command of each: make a schedule of it, with a stored credential in place
of the password (`mast schedules add`).

From an installation of the branch `version_3`, which keeps all of this in
its database (revision `0011`), the import brings in:

* the users, with their passwords, in the groups of their roles;
* the appliances, as targets of the kind `datapower`, with their ports,
their trust and their pins;
* the environments, as fleets, with their production flag;
* the stored credentials, decrypted with the keys of 3.x and encrypted
again with those of 4.0, in memory only;
* the schedules, as disabled drafts. 4.0 checks who may use what more
closely than 3.x: review each one, give its user the rights it needs
(for example `x` on the stored credential that it uses), then enable it
with `mast schedules enable -n NAME`.

The jobs, the crypto inventory and the status history stay in 3.x,
which the import only reads. To go back, stop 4.0 and start 3.x again;
what you changed in 4.0 is not copied back.

# The job queue

Each command of a plugin, and each form of the web GUI, is a job in the
job queue. You do not have to set anything up: by default the queue is a SQLite
database in `$MAST_HOME/var/jobs`, and a command with no worker to run it does its own
job.

* To use PostgreSQL instead, set `url` in the `[database]` section of
`$MAST_HOME/etc/local/jobs.conf`, for example
`postgresql+psycopg://user:password@host/database`. `$MAST_HOME/etc/default/jobs.conf`
explains every setting.
* The credentials of a waiting job are encrypted with the key in
`$MAST_HOME/etc/local/jobs.key`. MAST makes this file the first time it is needed.
Every process that uses the database must read the same key, so back it up with the
database, and copy it to every MAST installation that shares a PostgreSQL database.
* Workers run the jobs, queue the jobs of the schedules when they are due, and delete
old jobs each day. `mastd` hosts one, unless `mastd = false` is in the `[worker]`
section of `jobs.conf`. To run workers without `mastd`, start `mast worker` as a
service. A worker stops when it gets SIGTERM, after its running jobs end.
* A job of the web GUI is done by a worker if one is running, and otherwise by the web
server. If the web server (`mastd` or `mast web`) stops before such a job starts, the
job is cancelled.

# The secret key of the web GUI

The web GUI signs its session cookie with the key in
`$MAST_HOME/etc/local/server.key`. MAST makes this file with a random key the first
time the web GUI starts, and you do not have to set anything up. To change the key,
stop the web GUI and delete the file. If several web servers must share one key, set
`secret_key` in the `[server]` section of `$MAST_HOME/etc/local/server.conf` to the
same long random value on each. `$MAST_HOME/etc/default/server.conf` explains both
settings.

# The users of the web GUI

Every page of the web GUI needs a login, and so does the command line. Add the first
admin in `$MAST_HOME`; it asks for the password. Then log in:

    :::bash
    ./mast users add-first-admin -u NAME
    ./mast login -u NAME

A home that a script sets up makes a service account instead (`--service`), and runs
`mast --as NAME ...`. The users are in the job database, so every MAST server that
shares a PostgreSQL database has the same users. The Operator's Guide explains the
permission sets and groups.

# First run

In `$MAST_HOME` (on Windows, `mast.bat` for `./mast` and `mast-python.bat` for `./mast-python`):

1. Make a TLS certificate for the web GUI, or set `cert` and `key` in
`etc/local/server.conf` to the files of one from your certificate authority:

        :::bash
        ./mast-python contrib/gen-cert.py --altName mast.example.com

2. Add the first admin and log in. It asks for the password. The first admin
has every command of every plugin:

        :::bash
        ./mast users add-first-admin -u NAME
        ./mast login -u NAME

    Then add a second, **break-glass** admin, and seal its password: an
    admin who forgets their password can only be helped by another admin
    (see "Recovery" in the Operator's Guide):

        :::bash
        ./mast users add -u breakglass -g admin

3. Add the appliances (targets of the kind `datapower`) and the fleets. If you come
from MAST 3.x, import them instead (see "Upgrading from MAST 3.x"):

        :::bash
        ./mast targets add -n prod-dp1 -k datapower -A 10.0.0.1
        ./mast fleets add -n prod -k datapower -p -m prod-dp1

4. Pin each appliance whose certificate is self-signed. MAST shows the certificate
and the SSH host key; compare them with the appliance before you confirm:

        :::bash
        ./mast targets pin -n prod-dp1

5. Store a credential for a DataPower user that may only read (the Operator's Guide
shows how to make that user), and test it:

        :::bash
        ./mast credentials add -n collector -u mastread -p collect -b prod
        ./mast credentials test -n collector -a prod-dp1

6. Start `mastd` (see "Installing mastd"), or `mast web` and `mast worker`, and log
in to `https://<server>:5000/`. The Operator's Guide has a short tour of the web UI.

7. Poll the status of a fleet with the stored credential (Admin → Monitoring, or
`./mast monitoring set -f prod --every 5 --credential collector`). From then on
the Targets page shows the health of each of its appliances, as long as a worker
runs.

# Installing mastd

The process of installing mastd as a service will vary depending on your target
operating system. Please follow the instructions for your particular platform.

## Windows

`mast.bat daemon` installs, controls and removes the mastd service. Install and
start it with these commands:

    :::batch
    mast.bat daemon install
    mast.bat daemon start

This will install mastd as a Windows service and it can be controlled and configured
as a standard Windows service. You can also provide certain parameters to control
how the service will run (ie which user to run as, or whether to start on boot),
please provide a "/?" option to `mast.bat daemon install` to see all the available options.

## Linux

Because distributions vary greatly in how services are started (this is usually
called an init system and includes software such as SysVinit or systemd), we have
provided as much as we can to still be completely cross-platform. `mast daemon
start` starts mastd in the background, and `mast daemon` also takes stop, restart
and status. When started it will create a "pid" file: "./var/run/mastd.pid" this
will contain the process id of the daemon. `mast daemon stop` waits until the running jobs and
scheduled tasks of `mastd` have ended.

The [Operator's Guide](./operations.html) has systemd units for `mastd` and for
`mast worker`.

# Conclusion

As you can see it is quite simple to install mast and get mastd installed as a service.
If you have any problems, questions or comments please email support@mcindi.com.
