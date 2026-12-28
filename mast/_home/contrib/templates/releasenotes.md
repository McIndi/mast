[Back to index](./index.html)
<h1>MAST Version {0}</h1>
<h2>Release Notes</h2>

[TOC]

# MAST 4.0.0

MAST 4.0 is a new major version. It is now a core with plugins for IBM
DataPower and Linux hosts, with one command, `mast`. It has users and
permissions, stored credentials, a new web UI, status monitoring, a
crypto inventory, an audit trail and single sign-on.

It is a breaking release. These notes compare it with MAST 3.15.2.1, the
last release of 3.x. If you tried a release candidate of 4.0.0, read "If
you used a release candidate" too.

## Before you upgrade

1. Read [the license](./licensing.html). It changed: some organizations
now need a commercial license for production use.
2. Read "Changes that need your attention" below.
3. Install 4.0 in a new home and import 3.x into it. MAST 4.0 does not
open a 3.x home or its database. `mast setup import-v3` only reads the 3.x
installation, which stays your way back. [Upgrading from MAST
3.x](./installation.html#upgrading-from-mast-3x) has the steps.
4. Change your scripts and cron jobs to the new commands. The [CLI
Migration Map](./CLIMigration.html) has the 4.0 command of each 3.x
command.

## Changes that need your attention

### License

* **MAST is now under the Business Source License 1.1**, not the GPLv3.
Evaluation and personal use are free. So is production use by an
organization with less than US$10 million in total finances in its last
fiscal year. A larger organization needs a commercial license from McIndi
Solutions. Nobody may host MAST for others as a managed service or resell
access to it. Each version becomes GPL-3.0-only four years after its
release. You choose the license of your own plugins. MAST 3.x stays under
the GPLv3. See [Licensing](./licensing.html).

### The command line

* **One command: `mast`.** The launchers of 3.x are gone:

    | 3.x | 4.0 |
    |---|---|
    | `mast-system`, `mast-backups`, `mast-deployment`, `mast-accounts`, `mast-network`, `mast-developer`, `mast-crypto` | `mast datapower` |
    | `mast-ssh` | `mast datapower ssh` |
    | `mast-jobs` | `mast jobs` |
    | `mast-web`, `mast-worker`, `mast-version`, `test-mast` | `mast web`, `mast worker`, `mast version`, `mast selftest` |
    | `mastd start`, `stop`, `restart`, `status` | `mast daemon start`, `stop`, `restart`, `status` |

    `mast` alone lists what there is. In a home of the installer,
    `./mast` was the Python of MAST: that is now `./mast-python`, for
    example `./mast-python contrib/gen-cert.py`. The Windows service is
    still named `mastd`.

* **The command line needs a user.** Log in with `mast login`. Scripts and
cron jobs use a service account (`mast --as NAME`) or a token
(`MAST_TOKEN`). A new home makes its first admin with `mast users
add-first-admin -u NAME`.
* **Commands run only on registered targets.** A hostname or an address
that is not registered is refused. A DataPower appliance is now a target
of the kind `datapower`, and an environment is a fleet. They are in the
database (`mast targets`, `mast fleets`), not in `hosts.conf` and
`environments.conf`.
* **The ports of an appliance** that are not set are the standard ones
(SOMA 5550, WebGUI 9090, SSH 22), not those of `[global]` in
`appliances.conf`. The import keeps the ports that you use.
* **Commands that act in a domain need `-D`.** 18 commands sent an empty
domain when it was left out. They now stop with exit status 2.
* **Thirteen commands that 3.x had twice are one command each**, such as
`set-file` and `flush-dns-cache`. Two of them changed for some callers:
`flush-pdp-cache` takes `-X`/`--XACMLPDP`, and `clean-up` backs up the
files only with `-b`. `mast-deployment clean-up` backed them up without
it.
* **`normal-backup` goes on after a failure.** It still backs up one
appliance at a time. An appliance that fails no longer stops the others,
and the job is `partial`. `-s` stops at the first failure.
* **A job that fails part way says what happened to each target**: the
ones that were done, the one that failed, and those not attempted. It is
`partial` if some were done.

### Deployment

* **`git-deploy` is gone**, with `service-config.conf`. Deploy from your
own pipeline with `mast remote run`. See [Pipelines and the
API](./operations.html#pipelines-and-the-api).
* **`predeploy` and `postdeploy` no longer run a program on the MAST
server.** `--predeploy-command`, `--postdeploy-command` and `--allow-shell`
are gone: with them, anyone who could run these commands could run
programs as the account of MAST. Run the program from your pipeline.

### The web UI

* **Every page needs a login.**
* **The classic GUI is gone.** Each of its tabs has a replacement:

    | Classic GUI | Now |
    |---|---|
    | The tabs of the commands (accounts, backups, system and so on) | **Run a command**, on the Targets page, the page of a target and others |
    | status | **Targets**, with the health and the history of each target |
    | ssh | **Terminal** |
    | The connectivity test | **Test**, in the target bar |
    | The progress and the history of the jobs | **Jobs** |

* **No TLS, no other hosts.** With `secure = false`, the web UI is served
only on a loopback address.
* The `[dirs]` and `[paths]` sections of `server.conf` are gone. No page
can be put in a frame.

### Files, logs and retention

* **MAST now deletes old things**, each day at 03:30 UTC: finished jobs
after 90 days (jobs of schedules sooner), logs and the files in `tmp`
after 30 days. Change that in `[retention]` of `etc/local/jobs.conf`
before you start 4.0 if you need them for longer. `mast jobs prune
--dry-run` shows what would go.
* **Backups go to `var/backups` by default**, not to `tmp`. MAST never
empties `var/backups`: watch its size. If a script writes something that
you keep to `tmp`, give it another folder.
* **Other users cannot read the files of MAST.** `mast` adds 007 to the
umask, and `mastd` uses 027.
* **The logs have a folder for each day**, `var/log/USER/YYYYMMDD/`.

### Connections to the appliances

* **Pins.** You can pin the certificate and the SSH host key of a target
(`mast targets pin`). MAST then refuses any other, also with
`--no-check-hostname`.
* **A SOMA response has a deadline** of 10 times the timeout.
* SOMA requests are sent with `Content-Type: text/xml`.

### Services and the database

* **Upgrade the database yourself.** After you install a newer MAST or
plugin, run `mast jobs upgrade-db` before you start the services. They no
longer do it.
* **One set of packages for each deployment.** Every `mast web`, `mast
worker` and `mastd` that uses one database must have the same version of
MAST and the same plugins. One that differs does not start, and says why.

### Scripts and plugins in Python

* `mast.datapower` is now the package `mast_datapower`, and
`mast.plugin_utils` is `mast_datapower.plugin_utils`. For example: `from
mast_datapower.datapower import DataPower`.
* The entry points `mast_web_plugin` are gone. A plugin now has a
manifest: see the [Plugin Author's Guide](./plugins.html).
* The ids of the commands changed, for example from `system.get-status` to
`datapower.get-status`.
* The version of MAST no longer follows the Python of the installer.

## New

### Linux hosts

* **The Linux plugin** (`mast linux`) manages Linux hosts over SSH, with a
password or an SSH key. It covers files, users and groups, SSH keys,
services, packages and updates, backups, deployments, addresses, routes
and the firewall. It works on Alpine, on Debian and Ubuntu, and on RHEL
and its rebuilds.
* **The root helper.** MAST never runs a shell command as root. `mast linux
install-helper` puts one script on a host, with a fixed list of
operations. A deny list keeps the password hashes, the private keys and
similar files out of reach. The helper acts as root only in directories
that only root can change, and it does not grant access to privileged
accounts unless root on the host allows it. See [The root
helper](./operations.html#the-root-helper).
* **Network changes undo themselves.** A change that could cut MAST off is
undone unless MAST can log in again over a new connection.
* **The host index** keeps the users, groups, packages, services, firewall
and open ports of each host. Search it across all hosts (`mast linux
find-package -q 'openssl<3.0.13'`), see what changed, compare hosts, and
check it for findings. See [Linux hosts](./operations.html#linux-hosts).

### Users, permissions and credentials

* **Users, groups and permission sets.** A rule allows or denies a command
on all targets, on some fleets or on single targets. The command line, the
web UI, the API and the schedules all make the same decision. People see
only the targets and fleets that you let them see.
* **Five roles.** `mast-viewer`, `mast-operator`, `mast-privileged`,
`mast-auditor` and `mast-admin` are permission sets that MAST keeps up to
date from the commands that are installed. Every command has an access
(read, sensitive, change or privileged) that decides which role has it.
A group has a role for a fleet or some targets, and for some plugins,
with `mast groups grant`. A plugin no longer brings groups: it brings
templates of sets (`mast permissions templates`), and installing one
grants nothing. See [Permission sets and
groups](./operations.html#permission-sets-and-groups).
* **Which permission to grant.** The page of each target and fleet has a
**Permissions** view: what one can do with it, the rule that allows it,
and the groups that have it.
* **Single sign-on** with your identity provider, over OpenID Connect
(Keycloak, Microsoft Entra ID, Okta and others; we test with Keycloak).
The groups of the provider give the groups of MAST. A local user can move
to single sign-on and keep their tokens and schedules. It is off until you
set it up. See [Single sign-on](./operations.html#single-sign-on).
* **Stored credentials.** Store a password or an SSH key once, encrypted.
People then use it by name (`--credential NAME`) and never see it. A
credential for collecting works only with commands that only read. See
[Stored credentials](./operations.html#stored-credentials).
* **API tokens** for scripts: **My tokens** in the web UI, or service
accounts.

### The audit trail

* MAST records who changed what, from where, and with which result. This
includes logins, users, permissions, targets, credentials, settings and
jobs, and the changes that were refused. Each event holds the hash of the
one before it, so a changed or removed event can be found.
* Read and export it with `mast audit` or Admin → Audit. Send it to syslog
and to webhooks.
* The group `auditor` reads all of it, without being an admin. See [The
audit trail](./operations.html#the-audit-trail).

### The web UI

* **A new web UI**, for phones too, with light and dark themes: Overview,
Targets, Fleets, Crypto, Jobs, Terminal and Admin, and the pages of the
plugins.
* **Run a command** has a form for every command, and offers only what you
may run. The results are tables that you can sort and filter.
* **The views of the plugins** show the users, domains, services, packages
and more of a target, a fleet or all targets. The actions are next to what
they change.
* **The Terminal page** opens an SSH shell on several appliances or Linux
hosts, side by side. Each session is recorded as a job.
* **Add a target** is a wizard: after the target, it checks its identity,
binds a credential and tests it, prepares it (the root helper of a Linux
host), and sets up its fleet, monitoring, index, crypto inventory and
backups. The page of a target says which steps are left.
* **The documentation** is in the web UI (**Docs**) and needs no internet
access. Its references match the MAST that you run.

### Monitoring

* **MAST polls the status of each fleet** as often as you set, with
thresholds of its own. It keeps the history for up to 400 days. See
[Monitoring](./operations.html#monitoring).
* **The network of each target**: its addresses, its routes and the ports
where it listens.
* **The DataPower appliance index** (`mast datapower collect-index`) keeps
the users, groups, domains and checkpoints of each appliance, with what
changed and findings.
* `mast datapower enable-statistics` makes an appliance measure its CPU.

### Crypto inventory

* **`mast crypto inventory`** finds the certificates, keys and TLS profiles
of DataPower appliances, Linux hosts and any TLS port, and what uses them.
It keeps no password and no private key.
* **Posture rules** find what expired or soon will, old protocols, weak
keys and more, and give each target a score. An admin can accept a finding
until a date.
* **Post-quantum readiness.** The rules say which TLS profiles can use
hybrid post-quantum key exchange. `mast crypto probe` tests what each port
really accepts.
* **Exports**: a CBOM (CycloneDX 1.6), a spreadsheet or CSV. See [The crypto
inventory](./operations.html#the-crypto-inventory).

### Jobs, schedules and pipelines

* **Schedules in the job queue** (`mast schedules`, Admin → Schedules), with
a stored credential in place of a password. `etc/crontab` still works.
* **`mast remote run`** runs a command on a MAST server from a pipeline. It
needs only a URL and a token, and exits with the status of the job.
* **A JSON API** under `/api/v1`. See the [HTTP API
Reference](./HTTPAPI.html).

### Installing and running MAST

* **`mast setup import-v3`** imports 3.14.10 to 3.15.2.1: the appliances,
the environments and the settings of `[global]` that you changed. Without
`--apply` it only reports.
* **Three packages for pip**: `mcindi-mast`, `mcindi-mast-datapower` and
`mcindi-mast-linux`. `mast setup install` makes a home from them.
* **Images for containers**, and installers with only the plugins that you
need. Each has a signed attestation of where it was built. See the
[Installation Guide](./installation.html).
* **`mast config`** and Admin → Configuration show every setting, its
default and where its value comes from, and change it.
* **A support bundle** (`mast support export`, Admin → Support): one file
with what support first asks for, without secrets.

### For plugin authors

* **Plugin API 1.** A plugin gives MAST new kinds of target, with their
commands, permissions, status, views and tables. A plugin made for 4.0
loads on every 4.x release.
* **Tasks of a kind** (`mast.plugins.Task`): the commands that the wizard
Add a target runs to prepare a new target, and schedules to index it and
back it up.
* **Tools**: `mast plugins new` makes a plugin that passes its tests, `mast
plugins check` checks one, and `mast plugins package` makes a release of
it. `mast.testing` is the test harness. See the [Plugin Author's
Guide](./plugins.html).
* **TLS endpoint report**: `mast crypto export -f endpoints-csv` and the xlsx sheet
**TLS endpoints** have one row for each probed host:port, with its key exchange
and certificate PQC fields and their NIST IR 8547 dates; `mast targets add-endpoints`
adds up to 1000 endpoint targets from a file of host:port lines.

## Fixed

* The Windows launchers failed when the path of `MAST_HOME` had a space in
it, left the console in `MAST_HOME`, and lost the exit status.
* The first start of the Windows service right after its installation could
fail with "Incorrect function".
* The results of jobs had the color codes of a terminal in them.
* `mast-ssh` wrote a line typed at a password prompt to its logs.
* `object-audit` failed with `write() argument must be str, not bytes`.
* Ctrl-C at the end of a command gave a traceback. It now exits with 130.
* A SOMA response over 10 MB failed, and an appliance that did not answer
was waited for twice.

## If you used a release candidate

Upgrade as from one 4.x version to the next: take a backup, then follow
[Upgrades](./operations.html#upgrades). Read the section of each version
after yours.

### 4.0.0-rc4: the roles

Revision `0018` replaces the groups of the plugins with roles. **Back up
the database and `etc/local` before `mast jobs upgrade-db`.** There is no
way back in place. `mast jobs downgrade-db` refuses to go back across
revision `0018`, before it changes any table of core or of a plugin. To go
back, restore the backup of the database and of `etc/local`, and put back
the packages of the older MAST. The refusal is a check in this version of
`downgrade-db` and of the revision. It does not protect a database that a
copy of MAST without this check upgraded.

* **Five roles** keep up to date with the installed commands, and the
groups `viewer`, `operator`, `privileged`, `auditor` and `admin` have
the role of their name. A new group `privileged` has the commands whose
access is `privileged` (the terminals, the helper of a Linux host, the
rotation of its login key). Nobody edits a role.
* **Plugins no longer make groups**, and the table `plugin_groups` is
gone. A group that a plugin made and that has a member, or a single
sign-on mapping, stays with its name and its members. This is the
converted part: `datapower-reader` and `linux-reader` have `mast-viewer`
for their plugin, and `datapower-operator` has `mast-operator` and
`mast-privileged` for DataPower. A group that a plugin made and that has
no member and no mapping is removed, with its old set if nobody saved it
and an admin did not change its description. A group with a changed
description is kept and the upgrade prints its name.
* **A group gets a role by its name only if MAST made it.** The upgrade
needs the record of the plugin, the set of the name of the group still
attached, and the marker of MAST on that set (an admin who saves a set,
also with the same rules or with a new description, puts their name
there). A group that does not show this is left as it is, and the upgrade
prints its name. Give it a role yourself with `mast groups grant`.
* **The database cannot always tell who made a group.** It cannot tell a
group that you deleted and made again with the name of a stock group and
the set of that name from the original. It cannot tell a group of yours
that has the name of a group of a plugin and the set that the plugin made
from the group of the plugin. The upgrade treats them as made by MAST.
After the upgrade, review the sets that are attached to each group, the
effective rights of your users (`mast permissions effective -u USER`), and
every group whose description you changed.
* **Rights go away and more come.** We compared what each group may do
before and after, from the rules and the commands of 4.0.0-rc3 to those
of this version (4.0.0-rc1 gives the same, but for six status commands
that it did not have):

| Group | Plugin commands | Core views | Targets and fleets | Crypto | Goes away |
|---|---|---|---|---|---|
| `viewer` | 55 reads: 28 DataPower and 3 Linux that rc3 had, and 2 DataPower and 22 Linux new ones | none | none | none | `r` on `list-targets` and `list-fleets` (it still runs them) |
| `operator` | none | jobs, workers, schedules, status, plugins, `read-status` | lists of targets and fleets, `r` on every target and fleet | posture, rules, exceptions, export, `r` on inventory and probe | nothing |
| `admin` | every command of DataPower and Linux, with the terminals | none | none | none | nothing |
| `datapower-operator` | the 4 new commands of DataPower only | as `operator`, and `cancel-own-job` | as `operator` | as `operator`, and `x` on inventory and probe | `w` on 34 read-only DataPower commands, and the rule `mast/datapower/*` (the role names each command) |
| `datapower-reader` | the new `collect-index` and `get-network` | as `operator` | as `operator` | as `operator` | nothing |
| `linux-reader` | 22 new Linux commands that only read | as `operator` | as `operator` | as `operator` | nothing |

The new groups `auditor` and `privileged` have no member, so they give
nobody anything.

* **Retained sets are not the converted roles.** A retained set is a set
that stays attached after the upgrade: `datapower-reader` and
`linux-reader` keep theirs, because they read files and logs, which the
viewer role does not. The upgrade also keeps a stock set that an admin
attached to another group. It gives such a set, wherever it is attached,
only the commands that 4.0.0-rc1 to rc3 had: the wildcard of
`datapower-operator`, `linux-reader` and `linux-operator` becomes the list
of the commands of that release (98 for DataPower, 3 for Linux). Through
such a set, a group gets no `get-file`, no `fetch-logs` and no `backup`
from the Linux sets, and none of the four new DataPower commands from the
set `datapower-operator`. The limit is on the set only. Another
membership can grant the same commands: a role, another set, a saved
wildcard, or a second group of the same person. New commands come with the roles. The
`linux-reader` group still gets the 22 new Linux reads of the viewer
role. A set that an admin saved is not narrowed: a saved wildcard on Linux
keeps all 28 new commands that run, and a saved wildcard on DataPower
covers the new commands too. A saved `admin` set with the wildcard on core
allows 30 new core commands when you come from rc1, and 21 when you come
from rc3, `crypto-collect-endpoint` among them. The count is different
again if you count actions. A saved `viewer`, `operator` or `admin` keeps its old rules, and
its group gets no role. It gets no new core view and no command of a
plugin from a role. What its own rules allow still applies: the saved
`admin` set with the wildcard on core allows the new core commands.
* **Known exception: the stock `admin` set on another group.** The
upgrade takes the stock `admin` set off the group `admin` and gives that
group `mast-admin`. It does not narrow the set where it stays on another
group. A group other than `admin` that has the stock `admin` set keeps
the wildcard `mast/core/*`, so it gains the new core commands: 30 from
rc1, and 21 from rc3. It gets no new role, and the upgrade prints no
warning for it. After the upgrade, check which groups have the set
`admin` (`mast permissions show -n admin`, and `mast groups list`), and
remove it from each group that should not have it.
* **A set that an admin saved stays attached, and it still defeats a
limit.** A set that gives all targets or all plugins makes a fleet limit
on the role of its group useless. Before you rely on a limit, review
every set that is attached: `mast groups list`, `mast permissions list`,
`mast permissions show -n SET`, and `mast groups revoke -n GROUP -s SET`
for a set that the roles now replace. A revoke takes everything that the
set gives, also the rules that an admin added to it: read the set first.
* **An auditor is converted only if nothing was taken away.** The role
`mast-auditor` has the viewer in it. A group `auditor` gets the role only
if it has the set `auditor` and the set `viewer`, both as MAST made them.
If an admin took the set `viewer` off, or saved it with fewer rules, or
saved the set `auditor`, the group is left as it is and the upgrade prints
its name: the role would give back what the admin took away. Review such
a group, and grant `mast-auditor` yourself if you want it to have the
viewer too.
* **To refuse a gain**, change the group after the upgrade. Each way
below changes only the group that you name, and a person of two groups
keeps what the other group gives. Do not use a deny rule for this: a deny
wins over what another group gives to the same person.
  * `viewer`, no plugin command: `mast groups grant -n viewer -s
mast-viewer --core-only`.
  * `admin`, no plugin command: make a set with the old rules of the set
`admin` of the older MAST (`mast permissions add -n admin-rc3 -f FILE`),
then `mast groups grant -n admin -s admin-rc3` and `mast groups revoke -n
admin -s mast-admin`.
  * `operator` and `datapower-operator`, back to the old rights: the same
with their old rules, and `mast groups revoke` of `mast-operator` (and of
`mast-privileged` for `datapower-operator`).
  * `datapower-reader` and `linux-reader`: `mast groups revoke -n GROUP -s
mast-viewer`. They keep their set.

  Before you revoke a role from a group, keep independent access for the
  people who need it. A revoke removes that binding only. Whatever else
  grants the same commands goes on granting them: a retained set, a saved
  wildcard, the stock `admin` set on another group, an old wildcard that
  you put back, and the other groups of the same person. A person whose
  only access was the binding loses it. Run `mast permissions effective -u
  USER` before and after, for a person of each group that you change, and
  grant a set of your own first if the person must keep a right.

  A way back to the old grants is not always a way back to the old
  access on this version. A set of the old `datapower-operator` has the
  wildcard on DataPower, so it covers the four new commands. A set of the
  old `admin` has the wildcard on core, so it covers the new core
  commands. Use the old rules with the commands named, as the narrowed
  sets do, if you want neither.

* **A set with the name of a role is renamed.** Before the roles, an
admin could make a set called `mast-admin` or any other role name. The
upgrade keeps such a set as it was, with its rules and its groups, under
the name plus `-custom` (`mast-admin-custom`, or `-custom-2` if that is
taken), and writes a `core.roles.migrate` event for the rename. The role
of that name is then made as a new set, which no group has. Look for the
renamed set in `mast permissions list` if you made one.
* **Check the groups of your users.** The group `operator` has the role
for core alone, as it had no plugin before. `mast groups list` shows
each group with its roles, the fleet or targets, and the plugins. The
single sign-on mappings are unchanged.
* **Commands that read secrets move to the operator role.** `get-file`,
`copy-directory`, `export`, `normal-backup`, `fetch-logs` and
`get-error-reports` of DataPower, and `get-file`, `get-directory`,
`fetch-logs`, `backup`, `get-diag-info` and `check-paths` of Linux, have
the access `sensitive`: a viewer does not run them.
* **Every group change is in the audit trail**: `core.roles.migrate` for
each group that the upgrade changed, `core.role.sync` when MAST changes a
role, and `core.group.grant` with the scope and the plugins.
* **In a plugin:** `Manifest.groups`, `Group` and `SEE_ALL` are gone;
use `Manifest.templates` and `SetTemplate`. Each command should say its
`access`; `mast plugins check` warns about one that does not.

### 4.0.0-rc4: other changes

* CI publishes line and branch coverage reports for core, DataPower and
  Linux. The contributing guide shows how to make the same reports locally.

* Run the fast unit tests with `uv run pytest -m unit` and the component
  tests with `uv run pytest -m component`. `uv run pytest` runs both.
  The contributing guide also lists the command for slow installer tests.

* The browser tests check pages, job results, token management, and
  permissions in Firefox and Chromium. Set `MAST_TEST_BROWSER=chromium`
  to run the tests with Chromium.

* The container images include Debian's fix for CVE-2026-150246 in
  `login.defs` and `passwd`.
* On Windows, `mast.bat daemon --help` shows the service actions and
options, and `mast.bat daemon status` checks whether the service is
installed and running. If a service command such as `start` needs
`mastd` and it is missing, the command exits with an error and explains
how to install it or run the web server and worker directly.
* The quick start of the README and the Getting Started guide use a
stored credential (`mast credentials add`, which asks for the password)
instead of `-c username:password`, which leaves the password in the
history of the shell and in the list of processes.
* **Needs your attention if you have an endpoint target on loopback**
(127.0.0.1, ::1), a link-local address (169.254.x.x) or a multicast
address: it is refused when it is added or changed, and its collection
fails, until `[probe] allow` of `crypto.conf` names it, for example
`mast config set -f crypto -s probe -o allow -v 127.0.0.1:8443`.
Endpoint targets
on any other address are unchanged.
* `mast crypto probe -t host:port` connects to the address that it
checked against `[probe] allow`, and does not resolve the name again
(DNS rebinding).
* A schedule that skips a run, is paused, or misses runs because no
worker was up now says so in the audit trail: `core.schedule.skip` (at
most one an hour), `core.schedule.pause` and `core.schedule.missed`,
with the outcome `failed`. Syslog and webhook destinations get them
too. The Overview page lists those schedules.
* The workflows of the repository, and those that `mast plugins new`
writes for a plugin, pin each action by its commit SHA, keep no token
in the checkout (`persist-credentials: false`) and only read the
repository unless a job needs more. Dependabot proposes new pins. If
you made a plugin with an older `mast plugins new`, make the same
changes to its `.github/workflows`.
* **Needs your attention if you use `files/container/compose.yaml`:** it
no longer has the default password `change-me` for PostgreSQL. Set
`POSTGRES_PASSWORD`, or compose stops with "Set POSTGRES_PASSWORD". If
you ran it with the default, keep using that value or change the
password in the database.
* The installer bundles a Python whose SHA-256 is pinned in the
repository, and the container images start from a base image pinned by
digest. Each image is scanned (Trivy) before a release pushes it, and
the release keeps the SBOM of each image (`image-scan-*`), with its OS
packages and its Python. The SBOM of the installer zips still lists only
the Python packages: the bundled CPython (3.15.2, python-build-standalone
20261110) is not in it.
* **Linux backups no longer go through memory whole.** `mast linux
backup`, `restore` and `predeploy` stream the files through a temporary
file in `tmp` of the MAST home. A backup that unpacks to more than
`max_backup_bytes` (new file `linux.conf`, 10 GiB) stops with an error,
and so does a host that sends more than that limit plus a tenth and
64 MiB.
Run `mast setup` (or install the new version) to get `linux.conf`;
without it the limit is 10 GiB.
* Linux target settings for certificate sources and roots, file deny
patterns and backup paths require absolute Linux paths. When using Git
Bash on Windows, set `MSYS_NO_PATHCONV=1` to pass these paths to `mast`.
* **A text option no longer takes control characters** (NUL, escape and
the others, but not tab and line breaks): the command line, the web UI
and the API refuse them. The domain and user name options of DataPower
also refuse line breaks. **For plugin authors:** `Option(...,
single_line=True)` does the same for an option of yours.
`DataPower.ssh_add_rbm_fallback` and `ssh_del_rbm_fallback` refuse a
user name that is not letters, digits, `.`, `_`, `@` and `-`.
* **`mast datapower xor` values with non-ASCII characters now work.**
Before, `xordecode` did not undo `xorencode` for a character outside
ASCII (`pässwörd`), and it dropped spaces at the start and the end of
the decoded value. A value that is only ASCII decodes to the same bytes
as before, so nothing that worked changes.
* A token of the API with a very long id no longer makes the server
answer 500: it is "not a token of MAST" (401).
* An empty password no longer puts `********` between every character
of the SSH output of DataPower.
* Two runs of `mast credentials rotate-key` at the same time no longer
lose a key. The key file now has a lock file next to it
(`credentials.key.lock`).
* **The password of credentials that you type is now hidden where it
appears alone** in the output and the history of a job, not only as
`user:password`. Also in JSON and URL encoding. A password shorter than
4 characters is hidden only with its user name.
* **`audit.conf` can no longer be changed in the web UI** (Admin →
Config). Someone with a stolen session could turn off syslog or send
the audit trail to their own webhook. Use `mast config set audit ...`.
* Pages and answers of the API now have `Cache-Control: no-store`, so a
browser or a proxy does not keep them. The `Server` header says `MAST`,
not the address that the server listens on.
* **Failed logins no longer stop the other work of MAST on SQLite.**
The password is now checked outside of the write lock of the database:
before, a burst of failed logins made jobs and other writes wait for
seconds. Ten failed logins from one address in 5 minutes now make that
address wait (429): set `max_failures_per_address` and
`failure_window_minutes` in `[auth]` of `server.conf`. A token of the
API is now marked as used at most once a minute.
* **A backup that MAST keeps is restored only to its own target.**
Before, the API restored a backup to any targets of the job: a backup
of `all-domains`, which includes `default`, could change the users and
the network of a whole fleet. Now MAST refuses other targets unless you
tick "Restore this backup to other targets" (`"restore_elsewhere":
true` in the API), and the audit trail records it. A DataPower restore
that includes `default` now says so in the job.
* **Needs your attention if you made permission sets that change
targets, fleets or credentials.** A change now needs `w` on the path of
each target, fleet or credential that it touches, as well as the
command. Before, `mast/core/update-fleet` alone let a user add any
target to their fleet, and with it run their commands on that target.
The sets `admin`, `viewer` and `operator` of MAST are not affected. A
set of your own that had only the commands now gets "may not change"
errors: add rules such as `mast/fleets/team-a --allow w` and
`'mast/targets/*' --allow w --fleet team-a` (see "Changing targets,
fleets and credentials" in [Operations](./operations.html)). MAST does
not add them for you.
* **Security fix: a user who may update a fleet can no longer add
targets that they do not control to it.** A target that the user may
not see is "not found"; one that they see but may not change is
refused.
* **Needs your attention: install the root helper again on every Linux
host that has one from a build between rc3 and rc4.** rc3 had no root
helper (it had three Linux commands, none of which change a host), so
a host that rc3 managed has none: install it with `mast linux
install-helper` before the commands that change a host. This MAST
refuses a root helper older than version 3: every
command that needs the helper fails on that host until you do. One
command updates a fleet: `mast linux install-helper -a FLEET -c
admin:PASSWORD --user USER`. `check-credentials` says `outdated`, and the
new index rule `linux.helper-outdated` lists the hosts on the Overview.
* **Security fix: the root helper no longer follows a link of a local
user as root.** Before, a local user could put a link in a directory
that they own, and a file command or `add-authorized-key` of MAST then
wrote or changed the owner of any file of the host as root (for example
`/etc/passwd`). Now the helper acts as root only where only root can
change every directory on the way to the file. Elsewhere it acts as a
user who may write there, or refuses. Some file jobs that worked
before are now refused (see the table below).

| Before | Now | What to do |
|---|---|---|
| Write a file owned by root into a directory that a user owns (under `/home/app`) | Refused | Name that user as the owner, or move the file to a directory that only root can change |
| Write into a directory of root that a group can write (`/var/www/html`, `root:www-data 2775`) with no owner | Refused | Add `--owner www-data` (a user who may write there), or `chmod g-w` the directory if only MAST writes to it |
| Write a file owned by root into such a directory | Refused | Put it in a directory that only root can change, or let the application user own it |
| A deployment or restore with such files | Refused before any file is written | As above, for each file named in the message |

Run `mast linux check-paths -a FLEET -p PATH[:OWNER]...` after you
install the helper again, and before your next deployment: it says
which paths the helper would write as root, as a user, or refuse.
In a user's directory, a file that MAST writes now belongs to that
user.

* **Security fix: the root helper does not grant access to privileged
accounts.** Before, a user with the account commands could set the
password or the SSH key of root, or add the user of MAST to `sudo`,
even with `/root` on the deny list. Now setting a password, unlocking,
adding a key, setting a shell and adding to a group are refused for uid
0, the user of MAST, members of privileged groups and users with sudo
rights. Root on a host can allow it with `allow_privileged_accounts yes`
in `/etc/mast-helper.conf`. Removing access (lock, delete, expire,
remove a key or a group) still works, except from uid 0 and the user of
MAST, which is now refused for every such operation but one: a key can
come off root, to offboard an admin who had one there
(`del-authorized-key` does not use the `file_deny` of the target, which
has `/root` by default). The keys of the user of MAST stay on the deny
list.
* `check-credentials` says `installed (N)`, `update available (N < M)` or
`outdated (N, needs M)` in its helper column.

* `mast jobs upgrade-db` brings the tables of core to revision `0018`, and
adds the tables of the host index and of the appliance index. Going back
from `0014` disables the users of single sign-on.
* **`datapower restore-normal-backup` restores several domains in one
run.** `-D` takes more than one domain, and `-D all-domains` restores
every domain that the backup has (read from its `export.xml`), in one
request to the appliance. Before, it took one domain, so a backup of all
domains took one run per domain. A script that gives one `-D` works as
before.
* **The history of a job is what it sent its targets.** History of the
result on the page of a job (and `mast jobs show -H`) now has every SOMA
request and response of a DataPower job, every command of a Linux job
with its input, output and exit status, and the error of a failed job
after them. Before, only some DataPower commands had it, and a Linux job
had none. A job that exchanged nothing with a target says so, instead of
an empty file. Passwords, private keys, password hashes and the contents
of files are redacted. Plugins add to it with `mast.jobs.transcript`.
* **Restore a backup from the page of its target.** The new Backups tab
of a target lists the backups that MAST took of it, with Download and
Restore; Restore opens the restore command with the backup chosen on the
server, and a DataPower backup fills in its domains. A
backup job lists its backups on its Files tab, with Restore too.
Revision `0017` adds the table of the list (`backups`). Backups taken
before it are not listed. See "Restoring a backup of a target" in the
Operator's Guide.
* **Plugins:** a `Task` may have the role `restore`, and a backup
command calls `mast.backups.record` for each file, so that its target
lists it. A plugin without them works as before.
* The help of the options of `datapower restore-normal-backup` that are
on by default (`overwrite_files`, `overwrite_objects`,
`rewrite_local_ip`, `import_domain`) said what the `--no-` flag does,
which read backwards on the form of the web UI.
* **Who sees what.** A target shows only for a rule on
`mast/core/list-targets` that covers it, and a fleet only for one on
`mast/core/list-fleets`. The upgrade gives the rules without a scope the
scope of all targets, so that nobody loses sight of a target. It prints the
sets that it changed, and those that run commands on targets that they do
not show.
* **The Status and Commands pages are gone.** Use the Targets page and Run
a command. The old links still work.
* **The Terminal page is part of core.** Its API is
`/api/v1/terminal/sessions`, not `/api/v1/ssh/...`. In `ssh.conf`,
`max_appliances_per_session` is now `max_targets_per_session`; the old name
still works.
* **Make the crypto schedules again.** The schedules `crypto-inventory` and
`crypto-probe` of rc1 to rc3 hold a fixed list of targets, so they never
read a target that you added later. Remove them, and make them again on the
Crypto page.
* **Schedules with `--predeploy-command`, `--postdeploy-command` or
`--allow-shell` no longer run.** Make them again without these options.
* Backups that the web UI or the API takes now stay in
`var/backups/jobs/JOB`. Before, they were deleted with their job.
* `mast schedules` shows the next runs in UTC, as the cron fields are.
* The Add a target drawer of the Targets page is now the wizard **Add a
target** (`/add-target`).
* `PATCH /api/v1/fleets/NAME` takes `add_members` and `remove_members`. The
Targets page uses them, so a user who sees only some members of a fleet no
longer takes the others out of it.
* New dependency: `pyjwt`. The DataPower plugin no longer needs pyOpenSSL.
* New since rc3: the audit trail, single sign-on, the Linux commands that
change a host and the host index, the appliance index, `mast remote run`,
`mast config`, the support bundle, the tools for plugin authors, the
documentation in the web UI, and the import of released 3.x versions.

### 4.0.0-rc3

* **The status of DataPower moved into core.** `/api/v1/status` replaces
`/api/v1/appliances-status`. The upgrade keeps the history. It puts the
appliances that had `poll` on in the fleet `datapower-polled`, and turns the
schedule `status-poll` into the polling of that fleet.
* `mast datapower collect-status` no longer has `--request-delay` and
`--object-status-minutes`.
* Reading a status needs `r` on `mast/core/read-status`. The set `viewer`
has it for every target; a set of your own may need it.

### 4.0.0-rc2

* **`mast linux rotate-login-key`** gives the stored SSH key credential
of MAST a new key on all of its hosts. MAST makes the key, checks that
it can log in with it on each host, then stores it and removes the old
key. If a host fails, nothing changes. The root helper has two new
operations for this, `self-keys-add` and `self-keys-del`: only they
change the keys of the user of MAST, and `self-keys-del` never removes
the key that MAST logs in with. A credential for collecting may run it
too (new command declaration `own_login`). See "The login key of MAST"
in the Operator's Guide.
* **Probing a host that is not registered** needs its network in `[probe]
allow` of `crypto.conf`, or `mast/core/crypto-probe-any-host`.
* Enabling, running or changing the times of a schedule that runs as
someone else needs the right to act for them.
* The crypto data of a target needs `r` on `mast/core/crypto-inventory` for
it.
* A new password ends the API tokens of that person.
* `mast setup install` does not replace a recorded home that still exists,
unless you give `--replace-record`.
* The files of an existing home keep their modes. `chmod -R o-rwx var`
closes them to other users.

# MAST Version 3.15.2.1

This release hardens the web GUI (CSRF, a strict Content Security
Policy, HSTS), makes `mastd` stop without losing jobs, makes the
scheduler reliable, and adds an Operator's Guide. The installer still
has its own Python 3.15.2. Please read "Changes that need your
attention" before you upgrade.

## Changes that need your attention

* The web GUI signs its session cookie with a random key that MAST
makes in `etc/local/server.key` the first time the web GUI starts.
The `secret_key` that MAST shipped before
(`INSECURE_SECRET_KEY_CHANGE_ME`) is ignored, with a warning in
`gui.log`; remove it from `etc/local/server.conf` if you copied it
there. A `secret_key` of your own is still used.
* The web GUI refuses a request that can change something (POST, PUT,
DELETE, PATCH) without the CSRF token of the session, with status 403.
The web GUI sends the token itself. A script that posts to the web GUI
must first load the page, and send the token of the
`<meta name="csrf-token">` tag back in the `X-CSRF-Token` header or
the `csrf_token` field. A page of the web GUI that was open during the
upgrade must be reloaded.
* When the web GUI uses TLS, it sends HSTS: browsers then use only
HTTPS for that server for a year. Set `hsts_max_age` in the `[server]`
section of `etc/local/server.conf` to change that.
* A web plugin from outside this repository must not put inline
scripts, `<style>` elements, `style` attributes or `on...` attributes
in its HTML: the Content Security Policy blocks them. Its `js()` and
`css()` are now served as files (`/plugins.js`, `/plugins.css`)
instead of in the page.

* MAST no longer installs `commandr`, `ecdsa`, `mock` and `wheel`,
which it does not use. A script or plugin of your own that imports one
of them must install it.
* `contrib/gen-cert.py` no longer replaces a key and certificate that
are there, unless you give `--force`. Its subject has only the fields
that you give; the common name is the name of the computer by default.
* `mastd stop` waits until `mastd` has stopped, and `mastd` waits for
its running jobs and scheduled tasks to end (see "Bug Fixes"). A script
or service that stops `mastd` can take as long as the longest job. With
systemd, set `TimeoutStopSec` (see the Operator's Guide). To stop
`mastd` at once, press Ctrl-C while `mastd stop` waits, or send it a
second SIGTERM.
* The scheduler runs each task of `etc/crontab` in its own process,
at the same time as the other tasks that are due, instead of one after
another.

## Features

* When the web GUI uses TLS and has no certificate (as on a fresh
install), it says so and says how to fix it: set `key` and `cert` in
the `[server]` section of `etc/local/server.conf`, or run
`./mast contrib/gen-cert.py`. It still does not start: `mast-web`
exits with status 1, and `mastd` runs without the web GUI and writes
the message to its log. Before, it stopped with a traceback.
* `contrib/gen-cert.py` makes a certificate that browsers can accept:
it names the computer, `localhost`, `127.0.0.1`, `::1` and each
`--altName`. Only the owner can read the private key; before, everyone
could. It no longer prints warnings about deprecated functions, and
its exit status is 1 or 2 when it fails.
* MAST supports Python 3.13, 3.14 and 3.15, and the unit tests run on
each of them. The installer still has its own Python 3.15.
* Each release has the report of a check of its dependencies for known
vulnerabilities (`pip-audit`) and a software bill of materials
(CycloneDX), next to the installers. A known vulnerability stops the
release.
* A running job that is cancelled stops within about a second, before
its next request to an appliance. Before, it could take up to 20
seconds (a third of `lease_seconds`), unless the command reported
progress. The job looks for a cancel every `cancel_poll_seconds` (a
new setting in the `[worker]` section of `jobs.conf`, one second by
default), apart from its heartbeat. Ctrl-C stops a job that runs in
the same program at once. A request to an appliance that has started
is still completed first.
* An Operator's Guide: the MAST home, the configuration, running MAST
as a service (with systemd units), the job queue, the security of the
web GUI, credentials, logs, backups, upgrades and troubleshooting. The
Contributor's Guide now explains how MAST is put together, how to add a
command, the conventions, the tests, the documentation and releases.
* Tests of the installed product: its launchers, the exit statuses,
cancelled jobs and workers that stop. They run on each pull request and
each release, on Linux and macOS.
* The web GUI defends itself in the browser: a CSRF token for every
request that can change something, a strict Content Security Policy
(scripts and style sheets only from the web GUI, no inline code, no
framing by other sites), HSTS over TLS, and `nosniff` and
`same-origin` referrer headers. The cookies of the web GUI are
`SameSite=Lax`, and `Secure` over TLS.

## Bug Fixes

* The launchers of Linux and macOS did not pass a signal on to MAST.
`kill`, systemd and `docker stop` could not stop `mast-worker` or
`mastd`, and the jobs of a worker were lost when it was killed later.
The launchers now become the Python process (`exec`).
* The launchers of Linux and macOS did not start in a folder whose name
has a space.
* `mastd stop` cut off the jobs that the worker of `mastd` ran, and
they became `lost`. Now `mastd` takes no more jobs and starts no more
scheduled tasks, stops when the running ones end, and stops its web
GUI last. The Windows service does the same.
* `mastd status` failed on Linux and macOS. It now says whether `mastd`
runs, with the exit status of an init script: 0 if it runs, 1 if it
does not but its pid file remains, 3 if it does not.
* `mastd restart` did not restart `mastd`: it ran `mastd start`, which
refused because `mastd` ran. `mastd start` now removes the pid file of
a `mastd` that no longer runs, instead of refusing to start.
* The scheduler of `mastd` did not log what a task printed: it logged
an error instead, after the task ran. It now logs the exit status and
the output of each task in `mast.cron`.
* The scheduler checked `etc/crontab` 60 seconds after its last check,
so its checks drifted, and the tasks of a minute that a check jumped
over did not run. It now checks at the start of each minute, and after
a delay it also runs the tasks of the minutes that it missed (up to an
hour back), once each. A task is not started again while it still runs.
* An empty line, or a line that starts with `#`, in `etc/crontab`
stopped the scheduler for a minute. Such lines are now ignored, and a
line that is not a valid task is logged once and skipped.
* On macOS, `mastd` kept the output of the program that started it, so
`mastd start` never ended when its output was a pipe (for example
`ssh server mastd start`, or `mastd restart | tee`).

# MAST Version 3.15.2

This release brings a job queue, a new command line built on pydantic
models, and an installer built from locked versions, with its own
Python 3.15.2. Please read "Changes that need your attention" before
you upgrade.

## Changes that need your attention

* A command now exits with status 1 when an appliance refuses an
action, also when the other appliances succeed. Before, the exit status
was 0 unless the command stopped with an error. Check the scripts that
call MAST and test the exit status. Commands whose result is a download
or a table of their own (`fetch-logs`, `check-connectivity` and others)
and the steps of `git-deploy` do not report a failure this way yet.
* `test-mast` exits with status 1 when a test fails.
* The Windows launchers (`mast-system.bat` and the others) return the
exit status of the command. Before, they always returned 0.
* An option whose value has no usable default is now required, for
example `--file-in` of `firmware-upgrade`, `deploy` and `set-file`.
* A bad option value is refused before the command starts, with exit
status 2 and a message that names the option.
* A plugin from outside this repository must declare its parameters
with a model (`mast.cli.Params`). A command of the old form, with its
options in the signature of a function, is refused when it is
registered.
* `git-deploy` opens its progress window only with `--progress-window`.
* The Windows `PATH` no longer has the Anaconda `Library\bin` folder.
* The installer is built with `./mast-setup` (see the Contributing
Guide). `build.py` and the `*-requirements.txt` files are gone.

## Features

* The job queue. Each command of the DataPower plugins, and each form
of the web GUI, is a job in a database (SQLite, or PostgreSQL in
`etc/local/jobs.conf`), with its progress, its result and its status.
Jobs for one appliance run one at a time, in the order of submission.
Commands that only read can share an appliance.
* `mast-worker` runs jobs from the queue. `mastd` hosts one too. With
no worker running, a command does its own job, as before.
* `mast-jobs` lists, shows, follows and cancels jobs, and lists the
workers.
* Every queued command has `--detach` (queue the job and return) and
`--local` (do the job in this process).
* Ctrl-C cancels the job of a command at its next step.
* The web GUI shows the progress of a job while it runs, with a Cancel
link, and then its output.
* The credentials of a waiting job are stored encrypted, and secret
values are removed from the progress, the result and the history of a
job before these are stored.
* Every command declares its parameters with a pydantic model. The
command line, the web form and the help are all made from it.
* A command prints the response of each appliance, also when the action
failed. The list commands print a table.
* The installer has Python 3.15.2 from a pinned python-build-standalone
release, and every library at the versions locked in `uv.lock`, so two
builds of one commit ship the same files. It runs with no internet
access. The Linux installer runs on glibc 2.28 and newer (RHEL 8,
Debian 10, Ubuntu 20.04).
* The console scripts of the installer (`python/<version>/bin`) work
from any directory, with no `MAST_HOME` set.
* MAST finds its home without the launchers: from `MAST_HOME`, from the
current directory, or from its Python interpreter.
* A relative `soma_spec_file` is relative to `MAST_HOME`.

## Bug Fixes

* `mastd` no longer fails when it checks its plugins after the first
minute (`Thread.isAlive` was removed from Python).
* `system copy-file` no longer fails (`base64.encodestring` was removed
from Python).
* `firmware-upgrade` no longer waits for the appliance for ever. It
checks every 5 seconds and stops the remaining upgrades on timeout.
* `firmware-upgrade` no longer fails on its second clean-up when the
backup directory exists.
* `disable-domain` and `enable-domain` no longer repeat rows in the web
table.
* `deployment clean-up` no longer ends with a `NameError` on the
command line.
* With `--save-config`, several `network` commands showed the responses
of the change twice instead of the responses of the save.
* `display-ethernet-interface` now uses `--timeout`.
* Two web GUI jobs of one command in the same second no longer share
their output files.
* `git-deploy` no longer changes the working directory of the process,
and its log files no longer collect the logs of later deployments.

# MAST Version 3.14.10

## Features

* SOMA spec files for DataPower 10.5.0.23, 10.6.0.11, 10.6.6.0 and
11.0.0.3. `etc/v11.0.0.3-C.xml` is the default.
* The installer uses the newest patch release of the requested Python
minor version.
* Installers for Windows, Linux and macOS are built by GitHub Actions
when a version tag is pushed, and published as a GitHub release.
* The packaging is declared in `pyproject.toml`.
* `dulwich` is installed, and a script that needs `pandas` says so.

## Bug Fixes

* Python 2 leftovers that failed or warned on Python 3.
* Every bare `except:` clause is replaced, so errors are no longer
hidden.
* The deployment tools load on a Python that has no tkinter.
* Integration tests against a DataPower container, and the bugs that
they found.

# MAST Version 3.11.6.post2

## Bug Fixes

* Fix multiple string encoding issues
* Fix CLI argument handling with respect to negative flags (ie `--no-backup`)
* Fix multiple issues in gendocs
* Documentation updates

## Features

* gen-cert.py now, by default, places the key and cert in the directory expected by mast-web

# MAST Version 3.0.4

## Bug Fixes

* Python 3 compatibility changes

# MAST Version 3.0.3

## Bug Fixes

* Python 3 compatibility changes

# MAST Version 3.0.2

## Bug Fixes

* Python 3 compatibility changes

# MAST Version 3.0.1

## Bug Fixes

* Python 3 compatibility changes

# MAST Version 3.0.0

## Bug Fixes

* Python 3 compatibility changes

# MAST Version 2.4.4

## Enhancements

* Add dprm.py to contrib scripts to allow removal of wildcarded files and directories from a group of appliances
* Add all-config.py to contrib scripts which presents a very robust view of the services running on your appliances

## Features

* The xor key is now configurable in xor.conf
* Significant features added for extract-service
* compare_files.py will now output filename and hash sorted properly
* Updated to latest version of JQuery

## Bug Fixes

* Fixed a bug which caused AccessPolicies to not be url encoded when adding a UserGroup from the Web GUI
* Fixed a bug caused by a typo in statmon.py
* MAST will now raise an error when attempting to add invalid node to a SOMA request instead of silently ignoring it


# MAST Version 2.4.3

We are pleased to present the MAST v 2.4.3 update which fixes a number of new features and provides a single bug fix. Please find a complete list of these new features and bug fixes below.

## Features

* Added xcfgdiff.py to compare a collection of xcfg files to contrib.
* Added the ability to specify a common deployment policy in service-config.conf which will be applied to every import (except environment specific configuration) during a git-deploy deployment.
* Added the ability to use environments defined in environments.conf as the hostname portion of a definition in service-config.conf.

## Bug Fixes

* Fixed a bug in contrib/statmon.py which caused a crash when a field was present in only a subset of readings.

# Mast Version 2.4.2

We are pleased to announce the 2.4.2 update to MAST for IBM DataPower. Please see below for the bug fixes and improvements.

## Enhancements

* Added compare-files.py to compare configuration and xsl files to contrib.
* Added sortxml.py to alphabetize xml elements (mostly for comparing xcfg files).

## Bug Fixes

* mast-developer export, when run in XML mode will now correctly use the .xcfg file extension.
* Fix issue when using a password with a colon ":"
* Fixed an issue on windows which caused crashes when using fs-sync.py with spaces in some filenames.
* Fixed an issue on windows when using git-deploy with the same --out-dir as a previous run since git was marking object files as read-only.

# MAST Version 2.4.1

McIndi Solutions, LLC is pleased to announce the 2.4.1 release of Mast for IBM DataPower. The changelog is below:

## Usability

* Removed delay from output of git-deploy in mast-web

## Features

* Added an option to suppress forced password change when creating a new user

## Bug fixes

* Improved handling of errors occurring during a git clone, pull and checkout in git-deploy
* Fixed logic in git-deploy to remove trailing slashes from repo urls
* Fixed a bug which caused failures when a colon was in a users password
* Fixed some dependency issues which caused non-impacting errors during installation and updates

# MAST Version 2.4.0

We are pleased to present the MAST v 2.4.0 update which fixes several bugs and provides a quite a few new features. Please find a complete list of these new features and bug fixes below.

As always feel free to email us at mastsupport@mcindi.com with any feature requests or bug reports.

## Features

* Add functionality to restart domain in mast-system
* Add functionality to add password map alias in mast-deployment
* Add functionality to delete password map alias in mast-deployment
* (Temporary solution) Added a script to output mast version
* Change default max log size to 2.5M to make it easier to email logs
* Add timestamp to logging directories
* git-deploy will now sort exports by filename
    * Common configuration will be sorted by filename
    * Environment specific configuration will be sorted by filename
    * This allows one to prefix export filenames (ie 01-export.xcfg) to ensure  that configuration is imported in a specific order
* Added script to set default log to all at error
* Added script to disable all probes
* In git-deploy added an indication that the deployment policy will be imported
* git-deploy will now validate that backups are valid before continuing
       Bug fixes

## Bug Fixes

* Fixed bug which caused some passwords and credentials to be written to the logs
* Fix issue where multiple logging directories are being created
* Fix mast versioning
* Fix logging within the installer/updater
* Fix non-impacting bug where git-deploy would try to create local:



# MAST Version 2.2.0

Listed here are the changes which will affect how users will interact with
MAST for IBM DataPower, everything listed here is also listed below in the
changes section.

* Everything we have been shipping in the usrbin directory
will now be in the contrib directory, you should adjust any commands you may
have set in a scheduler or text file to use the form mast contrib/$scriptName
as opposed to mast usrbin/$scriptName. This change frees up the usrbin directory
to be used for user specific scripts which will be left alone during upgrades.
* All scripts and options which contained underscores ("_") have been converted
to use dashes ("") instead in order to maintain consistency between commands.
* now mast-system reboot-appliance reboots the appliances serially avoiding
unplanned outages
* The `--no-check-hostname` parameter has been moved up in all commands to
ensure that it takes the `-n` short option. __BEWARE__ when performing a
secure backup, because this change affects the short option for
`--no-quiesce-before` and `--no-unquiesce-after`
* Documentation has been completly re-done to improve user experience,
there is still more to do, but we think what we have so far is a great
step forward

## Features

* We have added the abiliity to create a directory on multiple appliances
through the mast-system create-dir command (Which is also available through
the Web Gui in the system tab).
* We have added the ability to list enabled probes through the mast-developer
list-probes command (which is also available through the web gui in the
developer tab).
* A build-hotfix script was added to the contrib directory which will allow
users to apply the latest changes on their own instead of waiting for official
hotfixes. This will build a hotfix package and if a -i option is specified,
it will install it as well.
* A gendocs script was added to the contrib directory which will build a
fresh set of documentation in HTML format generated from the installed versions
of all MAST libraries.
* A cert-audit script was added to the contrib directory which will gather
subject, issuer, notBefore and notAfter from all CryptoCertificate objects
which are up and enabled. This outputs as an Excel spreadsheet.
* A cert-file-audit script was added to the contrib directory which
will gather appliance, domain, directory, filename, size, and date-modified
from all files in cert:, pubcert: and sharedcert:
* A track-autoconfig script was added to the contrib directory which
uses git to track the changes in your appliance's `.cfg` scripts over time
* A track-getconfig script was added to the contrib directory which
uses git to track the changes of the running and/or persisted configuration
of your appliances over time.
* A thorough-cert-audit script was added to the contrib directory which
pulls together tons of information from the filestore, CryptoExports, and
various object configurations and correlates all the information in an
Excel spreadsheet, This really deserves a look, but it can take a while
to run.
* MAST now includes the dulwich (under a dual Apache v2 and GPL v2 license)
Python package allowing us to natively interact with git repositories without
requiring an installation of git.

## Bug Fixes

* We have fixed inconsistencies between dashes and underscores in CLI commands.
* We have fixed an issue where dp-query needed both a StatusPprovider and an
ObjectClass to be provided, now you can specify one or both.
* A better error message is now provided by mast-developer export when an
ObjectClass or an object name is not specified.
* A better error message is now provided when no appliances are selected (by
having their checkbox checked at the top of the page) when attempting to
perform an action in the Web Gui.
* Leading and trailing whitespace is now removed from filenames in set-file
to avoid a bug in the DataPower firmware (A PMR is currently open about this
issue).
* We have fixed an issue with the installers -n option which caused
installation to fail.
* We have fixed an issue where the installers -n option would not install
the required data files resulting in a broken installation.
* pycrypto was removed from the installer since this package is included
with the installation of Anaconda and the builds usually failed because most
servers lack a proper build chain (which is the way it should be).
* The no-check-hostname option was removed from mast-system xor since it
never belonged there.
* Several bugs in the mast-deployment postdeploy command were fixed which
caused the module to be unusable.
* We have fixed an issue where under certain circumstances plaintext passwords
were visible in the logs when using mast-ssh.
* We have fixed an issue in mast-ssh where it would not know the appliance was
 finished with it's response causing the program to hang.
* We have fixed an issue in mast-ssh where it would fail to realize that
incorrect credentials were provided.
* We have fixed an issue with display-routing-table which prevented it from
falling back to RoutingStatus2 if RoutingStatus3 was unavailable from the
appliances firmware.
* We have fixed an issue where you were prevented from running mast commands
while mastd was running on Windows due to file locks on the log files.
* We have fixed an issue where mast-ssh would not log you into the
specified domain upon connection.

## Enhancements

* We have added a timeout parameter to mast-ssh which will close a
connection if a response to a command issued takes longer than the specified
timeout (defaults to 120 seconds).
* We have made it so fs-sync from-dp will now only retrieve the filestore
listing once. This provides a huge performance gain.
* We have added output to fs-sync from-dp when invoked through the CLI.
* We changed mast-system set-file to infer the filename from it's name on the
local filesystem if a target filename is not specified.
* We changed `mast-system reboot-appliance` to reboot the appliances serially
avoiding unplanned outages.
* The installer now has a way to install into the current directory without
creating a mast subdirectory
* Scripts we were shipping in usrbin are now in the contrib directory leaving
you free to modify usrbin without worrying about updates overriding the changes.
NOTE: By definition this fix will leave the current usrbin scripts alone, so
if you are not using them or if you have not made any changes to them you
should delete them and use the scripts in contrib
* The `--no-check-hostname` parameter has been moved up in all commands to
ensure that it takes the `-n` short option. __BEWARE__ when performing a
secure backup, because this change affects the short option for
`--no-quiesce-before` and `--no-unquiesce-after`

## Upstream

1. Anaconda 2.4.0 is now being used see their changelog here

# MAST Version 2.1.1

## Enhancements

* Improved versioning of MAST
* Enhanced statmon to support multiple --grep options and case-insensitive searches
* Updated chart.js to latest stable release
* Add option to ignore errors in fs-sync.py
* Added contributing guide to our documentation

## Features

* Added the basics of the user-facing automated testing suite
* Included a POC for modify-config script (This one still needs work, please submit issues to our issue tracker)

## Bug Fixes

* Changed mast.bat to set PATH during run, to avoid issues with shared
libraries not being found
* Fixed bug where latest build of pywin32 prevented mastd from starting/stoping/starting
* Fixed bug in linux version of set-env which prevented it from working
* Fixed a bug causing excess output when an error occurred in cert-audit
* Fixed a bug in formatting the output of gendocs
* Fixed rare bug causing import error during install and build-hotfix
