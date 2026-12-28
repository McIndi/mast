[Back to index](./index.html)
<h1>MAST Version {0}</h1>
<h2>Contributor's Guide</h2>

[TOC]

# Introduction

This guide is for the people who change MAST: how we work, how MAST is
put together, how to add a command, and how to test, document and
release a change. The work is done in the
[mast repository](https://github.com/McIndi/mast).

# How we work

1. Every change starts with an issue in the
[mast repository](https://github.com/McIndi/mast/issues).
2. The issue is where the problem and the possible solutions are
discussed.
3. A pull request is normally not considered until its issue is at
least 24 hours old, so that the people who are interested have time to
comment.
4. When a solution is agreed, make a branch, make the change, and open
a pull request. Link it to its issue.
5. The pull request is where the code is reviewed. It is normally not
merged until 24 hours have passed, so that there is time for a review.
6. Every change has a test. Every pull request runs the tests in GitHub
Actions, and it must pass them.
7. A change that users notice updates the release notes, and a change
to the plan updates the road map (see "Documentation" below).
8. Use [@mentions](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax#mentioning-people-and-teams)
to tell the people who are interested in an issue or a pull request,
and
[watch](https://docs.github.com/en/account-and-profile/managing-subscriptions-and-notifications-on-github/managing-subscriptions-for-activity-on-github/viewing-your-subscriptions)
the repository for updates.

# Getting set up

You need [uv](https://docs.astral.sh/uv/) and git. uv installs the
Python that MAST needs.

    :::bash
    git clone https://github.com/McIndi/mast
    cd mast
    uv sync
    uv run pytest

To run MAST as users do, make a development home. It has the layout,
the launchers and the Python of the installer, with the code of your
checkout, so a change to the code is live:

    :::bash
    ./mast-setup --development-mode
    .dev/mast_home/mast datapower list-domains -a <appliance> -c <credentials> -n

* MAST is installed editable, so a change to the code is live.
* The files of a home that git tracks (`mast/_home`, and the `_home` of each plugin) (`etc/default`, the SOMA specs, the web templates and static files) are links to the checkout, so a change to them is live too.
* What MAST writes (`etc/local`, `var/log`, `tmp` and so on) stays in `.dev/mast_home` and never shows in `git status`. Put your local configuration in `.dev/mast_home/etc/local`, and your appliances in the registry with `.dev/mast_home/mast targets`.
* Run the command again after you pull: it links new files, removes stale links, and updates the libraries when `uv.lock` changed. `--recreate` starts from an empty home.
* On Windows, links need developer mode. Without it the files are copied, and you run the command again after you change them.

From a checkout, run MAST through `.dev/mast_home` made by `./mast-setup --development-mode`. Do not make another MAST_HOME by hand, except in tests (`conftest.py` does that).

**MAST runs with its home as the current directory.** The launchers set `MAST_HOME` and change to that folder before they start Python, and some paths in the configuration (`soma_spec_file`, `out_dir`, the web folders) are relative to it. Without `MAST_HOME`, MAST looks for its home in the current directory and its parents, and then in the folders that contain its Python interpreter (`mast/home.py`). The interpreter of an installer or of a development home is in `MAST_HOME/python`, so its console scripts work from any directory.

## Build the installer

The build machine needs Python 3.11 or newer and uv:

    :::bash
    ./mast-setup                    # Linux and macOS
    python mast-setup               # Windows

The installer is written to `dist/`. To review its contents, look in `build/assemble`. `./mast-setup --help` lists the options.

The dependencies come from `uv.lock`, and the Python runtime is the python-build-standalone release in `[tool.mast-setup]` of `pyproject.toml`, so two builds of the same commit ship the same files. Downloads are kept in `build-cache/`. The Linux installer runs on glibc 2.28 and newer (RHEL 8, Debian 10, Ubuntu 20.04).

# How MAST is put together

| Part | Where | What it does |
|---|---|---|
| The home | `mast/home.py`, `mast/setup`, `mast/_home` | `mast.home` finds `MAST_HOME` and enters it. `mast/_home` is the layout of a home and core's files in it (the default configuration, the documents, `contrib/gendocs.py`); each plugin adds its own from the `_home` folder of its package (DataPower's SOMA specs, `appliances.conf`, `status.conf` and its scripts). `mast setup install` and `mast setup upgrade` (`mast.setup`) make a home from them. |
| The `mast` command | `mast/main.py`, `mast/roots.py` | `mast ROOT ...`: the roots of core (`mast targets`, `mast jobs`, `mast web` ...) and the provider of each plugin (`mast datapower`). |
| The command registry | `mast/jobs/registry.py`, `mast/plugins.py` | One registry of the commands of core and of the plugins, by id (`PROVIDER.NAME`). A plugin is found through its entry point `mast_plugin`; one that cannot be loaded is left out and `mast plugins list` says why. `mast/v3.py` maps the command ids of 3.x to those of 4.0. |
| The command line | `mast/cli` | `Cli` turns functions into sub-commands. A `Params` model declares the options of a command; the command line, the web form and the help are made from it. A command returns a `Result`. |
| The job queue | `mast/jobs` | Every invocation of a DataPower command is a job. `queue` stores the jobs (SQLite or PostgreSQL; `schemas` runs the Alembic migrations of core and of each plugin), `runner` runs one, `worker` is `mast worker`, `client` submits a job and follows it, `secrets` encrypts the credentials of a waiting job. |
| DataPower | `plugins/mast-datapower/mast_datapower/datapower` | `DataPower` talks to one appliance through its XML management interface (SOMA and AMP) and SSH. `Environment` is a group of appliances. The SOMA spec files are in `plugins/mast-datapower/mast_datapower/_home/etc`. |
| Who the target is | `mast/trust.py` | Every connection that can carry a password checks the identity of the endpoint first: its TLS certificate (by a certificate authority or a pin) or its SSH host key (a pin), as the trust of the endpoint in the registry says, and refuses an endpoint whose pin must be reviewed. `preview` reads a certificate or host key for `mast targets pin`. |
| The DataPower plugin | `plugins/mast-datapower` (the distribution `mcindi-mast-datapower`, the package `mast_datapower`) | Its manifest (`plugin.py`), its one `Cli` (`provider.py`) and the list of its modules (`commands.py`). Each module registers its commands in a category of that `Cli`: `accounts`, `backups`, `crypto`, `deployment`, `developer`, `network`, `status`, `system`, `terminal`. Its views of the web UI are in `views.py`. |
| The Linux plugin | `plugins/mast-linux` (the distribution `mcindi-mast-linux`, the package `mast_linux`) | Its manifest (`plugin.py`: the kind `linux` and its templates), its commands (`commands.py` lists their modules), the SSH connection and its fixed operations (`host.py`), and the root helper (`helper/mast-helper`, called by `privileged.py`): nothing else runs on a host. The host index is `index.py`. A stored SSH key reaches a command only in memory (`mast.cli.results.current_identity`). |
| The crypto inventory | `mast/crypto`, `plugins/mast-datapower/mast_datapower/crypto`, `plugins/mast-linux/mast_linux/crypto.py` | Core has the framework (`mast crypto ...`, the records, the writer, the rules, the posture, the probe, the export and the Crypto page); each plugin has its collector, its rule pack and its native rules. |
| Shared pieces of commands | `plugins/mast-datapower/mast_datapower/plugin_utils` | `params` (the appliance options and the widgets of the web form), `results` (the results that DataPower commands return), `steps` (perform an action on each appliance), `choices` (the choice lists of the web forms). |
| The web UI | `mast/web` | The Flask application (`create_app`), served by CherryPy (`server`). The login and the check of the session (`auth`), the CSRF token, the session key and the security headers (`security`), the JSON API (`api`, `catalog`, `uploads`), the pages (`page`, `pages`) and their templates and scripts. |
| The registry | `mast/registry` | The targets (a base kind, attributes, extensions, a revision) and the fleets (of one kind), and the trust of each endpoint, in the job database. `resolve` turns the names that users type into registered targets; `accepts` says whether a command takes a target. `files` imports and exports the configuration files of MAST 3.15.2. `mast targets` and `mast fleets` are `mast/registry/cli.py`. |
| Permissions | `mast/permissions` | Permission sets (rules of a path, `r`/`w`/`x` allowed or denied, and a scope of targets or fleets, kept by id) and groups of users; `decide` and `check_command` say whether a user may do something and which rules decide. The roles are `roles.py`: `sync_roles` makes them from the commands that are installed. `mast permissions` and `mast groups` are `cli.py`; the API is `mast/web/permissions.py`. |
| Stored credentials | `mast/credentials` | The credential store (`store`: encrypted with `MultiFernet`, bound to targets and fleets, with the uses and the audit trail), its keys (`keys`, a `KeyProvider`), and the test of a credential (`testing`). `mast.jobs.queue.submit` checks a job with a stored credential; `mast.jobs.runner` opens it just before the command runs, the only caller of `store._open`. `mast credentials` is `mast/credentials/cli.py`. |
| The audit trail | `mast/audit` | `record()` writes an event of the actor of the context (`acting`: set by `mast.main`, the web request in `mast.web.app` and the job runner) in the transaction of its change, chained by hash under the lock of `audit_head`; `verify`, `prune` (the retention), `find`, `get` and `export`. `models` has the tables, `cli` is `mast audit`, and `sinks` sends the events to syslog and webhooks (`deliver`, each minute from the scheduler of a worker). A function that changes something calls `record()` with its session: it gets no principal of its own. |
| The client for pipelines | `mast/remote.py`, `mast/_options.py` | `mast remote run`: a client of `/api/v1` that has no MAST home, so it imports nothing that reads the configuration. It makes its options from what the server says of a command, with the code that `mast.cli.params` uses. It never sends a job twice. |
| The tools to write a plugin | `mast/plugin_dev.py`, `mast/plugin_package.py`, `mast/plugin_dev_templates`, `mast/testing` | `mast plugins new` (templates of `string.Template`, no network), `mast plugins check` (it runs in a temporary home, in a new process) and `mast plugins package` (the checks, then the build, the check of the wheel, the SBOM, `.plugin.json` and `SHA256SUMS`; the sdist is written again so that one commit gives the same bytes); all three are `Root.local` commands, which `mast.main` runs with no home and no identity. `PUBLIC` is the public surface: a test fails if the code of our plugins imports another module of core. `mast.testing` is the harness of the plugins' tests (`PluginCase`, `run_command`, `assert_audited`); our plugins use it. |
| Users and identities | `mast/auth` | The local users and service accounts (`users`, in the job database), their password hashes (`passwords`, scrypt), their tokens (`tokens`), and who the command line acts for (`identity`, `session`: `mast login`, `mast --as`). Single sign-on is `oidc` (the protocol), `sso` (the settings, the mapping and the accounts) and `sso_cli` (`mast sso`). There are no roles: `mast.jobs.auth.authorize` asks the permission sets (`mast/permissions`) for every action, and `mast.jobs.auth.SYSTEM` is MAST itself. `mast users` is `mast/auth/cli.py`. |
| `mastd` | `mast/_daemon`, `mast/cron` | Hosts the web UI, a worker and the scheduler of `etc/crontab` (the cron plugin). Each worker, in `mastd` or in `mast worker`, runs `mast.jobs.schedules.QueueScheduler` for the schedules of the job queue and the daily retention. |
| Schedules and retention | `mast/jobs/schedules.py`, `mast/jobs/retention.py` | Scheduled jobs of the queue (coalescing, pausing, one firing per due minute across processes), and the daily deletion of old jobs, uses, uploads and logs. `mast schedules ...` and `mast jobs prune`; the routes are `mast/web/schedules.py`. Passive jobs (`submit(..., passive=True)`) are in `mast/jobs/queue.py`. |
| The installer | `mast/setup/build` (`mast setup build` and `develop`, and `./mast-setup`, the bootstrap of a checkout), `files/invocation_scripts` | `./mast-setup`: builds the installer and the development home from `uv.lock`, with Python from python-build-standalone. The launchers of each platform. |

A command goes through these steps: `mast datapower list-domains ...`
runs `mast.main`, which finds the `Cli` of the provider `datapower`.
`Cli` parses the options with the `Params` model and submits a job with
the id `datapower.list-domains`. A worker, or the program itself when
no worker is alive, claims the job and runs the function. What the
function reports with `say` is stored as progress, and the `Result`
that it returns is stored and shown.

Each command has one identity:

| Property | Example |
|---|---|
| Provider | `datapower` |
| Command name | `list-domains` |
| Id (jobs and schedules store it) | `datapower.list-domains` |
| Permission path | `mast/datapower/list-domains` |
| Command line | `mast datapower list-domains` |

The commands of core are under several roots, so each one gives its id:
`mast targets add` is `core.add-target`. Categories (`system`,
`backups`, ...) are only for the help and the web UI.

Entry points in `pyproject.toml` connect the parts: `mast_plugin` for
the plugins (`datapower = "mast_datapower.plugin:manifest"`) and
`mastd_plugin` for the threads of `mastd`. A `mastd_plugin` that has running work should
have `stop()` and `abort()`, so that `mastd` can wait for that work
when it stops (see `mast._daemon.plugins`). A worker finds the code of
a job in the registry, by the provider of its id. A command that is
queued must therefore be in the `Cli` of its plugin, which
`plugins/mast-datapower/mast_datapower/commands.py` imports.

## Plugin API 1

The manifest of a plugin (`mast.plugins.Manifest`, in a module that
imports nothing else of the plugin) says what the plugin is:

    :::python
    manifest = Manifest(
        provider="datapower", title="IBM DataPower", version="4.0.0",
        api=1, core=">=4.0,<5",
        commands="mast_datapower.commands:cli",
        kinds=(Kind("datapower", "IBM DataPower appliance",
                    capabilities=(COLLECT_CRYPTO, TEST_CREDENTIALS,
                                  COLLECT_STATUS),
                    terminal="mast_datapower.ssh.shell:DataPowerShell"),),
        monitors=(MONITOR,))

* `provider` is the name of its entry point, a lower-case name that is
not a root of core (`mast.roots.RESERVED`).
* `api` is the plugin API that it is made for, and `core` the versions
of MAST that it works with (a version specifier).
* `kinds` are the kinds of target that it gives (`mast.plugins.Kind`),
each with its `attributes` (`Attribute`: a name, a type, a default,
choices) and its `endpoints` (`Endpoint`: a port that MAST connects
to, `tls` or `ssh`, whose port is one of the attributes). Core keeps
the values, checks them, and checks the identity of each endpoint;
the plugin uses the values (`mast.registry.Target.attr`). A secret is
never an attribute: it is in a stored credential. A kind also says which types of
stored credential its targets take (`credential_types`: `password`,
`ssh-key`) and which command tests a credential on one of them
(`credential_test`, needed with the capability `test-credentials`).
Its `tasks` (`mast.plugins.Task`) are the commands that the wizard Add
a target runs once to prepare a new target (`setup`), and schedules for
its fleet (`index`, `backup`); see "Tasks" in the Plugin Author's Guide.
A target has one base kind and any number of extensions. A kind with
`extends` is an extension of another kind, of this plugin or another
one: an API Connect plugin could give
`Kind("apic-gateway", ..., extends="datapower")`, and a Django plugin
`Kind("django", ..., extends="linux")`. An extension has the
capabilities of the kind that it extends as well as its own, and every
command that accepts that kind accepts the extension. Two plugins never
give the same kind: both are left out. An extension of a kind that no
installed plugin gives is left out until that plugin is installed.
`mast plugins kinds` shows every kind.
* A capability, such as `collect-crypto` or `test-credentials`, says
what MAST can do with a target of a kind. Core commands ask for
capabilities, so a new kind with `collect-crypto` is in
`mast crypto inventory` at once.
* `pages` are its pages of the web UI (see "Adding a page to the web
UI").
* `templates` are the permission sets that it offers
(`mast.plugins.SetTemplate`): rules over its own commands
(`mast/PROVIDER/NAME`, scope all targets) that an admin copies into a
set of their own (`mast permissions add --template NAME`), for a team
that the roles of MAST do not fit. A plugin makes no group, and
installing it grants nothing: each command has an `access` (`read`,
`sensitive`, `change` or `privileged`), and the roles `mast-viewer`,
`mast-operator`, `mast-privileged` and `mast-admin` have it by that.
Name templates `PROVIDER-...`.
* `migrations` are its tables (`mast.plugins.Migrations`): the
`package:directory` of its Alembic scripts, whose `env.py` calls
`mast.jobs.schemas.run_env(PROVIDER)`, the names of the tables that it
owns, its newest revision (`head`) and the oldest revision of the tables
of core that it works with (`core`). Revisions are four digits, from
`0001`. A migration of a plugin may refer to the tables of core with
foreign keys (`targets.id`), and never changes them: core compares
them before and after, and rolls back a migration that did. Its version
table is `mast_schema_PROVIDER`. MAST makes its tables when it first
sees the plugin; `mast jobs upgrade-db` upgrades them, after core.
* `retention` is `module:function` that deletes what is old in its
tables. The daily retention of core calls it with `(now, dry_run,
cutoff, batch)`: `cutoff("status_samples_days")` is the time before
which that rule of `[retention]` in `jobs.conf` deletes, or None. It
returns `{rule: how many}`; `mast jobs prune --dry-run` shows them.

Core checks the manifest, then every command of the plugin, before it
registers any. A plugin with one fault is left out whole: none of its
commands or pages can be used, and the rest of MAST works.
`mast plugins list` and Admin → Plugins show why, and what to do. A
fault is `broken` (its code cannot be imported), `incompatible` (another
API or another MAST), `conflict` (a name that core or another plugin
has), `invalid` (it breaks a rule of the API) or `missing` (it extends
a kind that no installed plugin gives). A command that accepts only
kinds that are not installed is unavailable, and the rest of its
plugin works. Fake plugins in
`mast/testsuite/unit/test_mast_commands.py` test each case.

# Adding a command

A command is a function with one parameter, annotated with a `Params`
model. This is `list-domains`, a little shortened:

    :::python
    from mast.cli import say
    from mast_datapower.plugin_utils.params import ApplianceParams
    from mast_datapower.plugin_utils.results import CommonItems

    from mast_datapower.provider import cli as provider

    # The commands of this module are in the category "system"
    cli = provider.section("system")


    @cli.command("list-domains", group="domains", exclusive=False)
    def list_domains(params: ApplianceParams):
        """Lists the domains on the specified appliances as well as all
        common domains."""
        env = params.environment()
        domains = {}
        for appliance in env.each():
            say("Asking {} for its domains".format(appliance.hostname))
            domains[appliance.hostname] = sorted(appliance.domains)
        return CommonItems("Domains", domains, env)

**The parameters.** `ApplianceParams` has the options that every
DataPower command has: `-a` (appliances), `-c` (credentials), `-t`
(timeout) and `-n` (no hostname check). Add your own in a subclass:

    :::python
    from mast.cli import Option
    from mast_datapower.plugin_utils.params import SaveConfigParams


    class AddDomain(SaveConfigParams):
        domain_name: str = Option(
            short="d", help="The name of the domain to add")

* An option without a default is required.
* `short` is the one-letter option. Do not change it later: scripts use
it.
* `secret=True` keeps the value out of the logs and out of what the job
reports. The queue stores it encrypted while the job waits, and removes
it when the job ends. It makes the option a secret parameter of the
command (`Command.secret_params`).
* `target=True` for the option that names the targets of the command,
such as `appliances` in `ApplianceParams`. A command that accepts
targets must have one, and a command without targets must not.
* `single_line=True` for an option that goes into a command line or a
field of one line of a protocol (a domain, a user name typed at a CLI):
a value with a line break is refused. Every text option (and every item
of a list of text) already refuses NUL and the other control characters
except tab, line feed and carriage return; line breaks stay allowed by
default, for options that carry scripts, XML or certificates. The error
names the option, never the value.
* `widget` tells the web form how to ask for the value; see the
widgets in `mast/cli/widgets.py` (core's) and `plugins/mast-datapower/mast_datapower/plugin_utils/params.py`
(DataPower's), for example `UPLOAD` for a
file and `configured("Domain")` for a choice of domains.
* `help` is shown in `--help`, in the web GUI and in the CLI Reference.

**`@cli.command`.**

* The name is the command line and the id: `mast datapower NAME`,
`datapower.NAME`. It must be unique in the plugin, whatever its
category: two commands with one name fail the registration. A new
module of commands must be imported in
`plugins/mast-datapower/mast_datapower/commands.py`.
* `group` is the heading of the command within its category, in the
help and the web UI.
* `effect="read"` or `effect="change"` is required. A command changes
if it changes a target or MAST in any way, also for a moment: writing
a temporary file on the appliance (`export-certs`) or making an error
report (`get-pmr-info`) is a change. A command that reads secrets, such
as `get-file`, only reads. A user needs `w` to run a command that
changes, and a stored credential for collecting can be
used only by a command that reads. `--help` and the web UI show it.
* `targets` are the kinds of target that the command accepts, with
every kind that extends them. The default is that of the `Cli`
(`("datapower",)` in the DataPower plugin); give `targets=()` for a
command that acts on no appliance, such as `xor`. A plugin may name the
kinds of other plugins.
* `needs` are the capabilities that a target must have. A command of
core gives `needs` and never names a kind of a plugin:
`mast crypto inventory` has `needs=(COLLECT_CRYPTO,)`.
* `exclusive=False` for a command that can share its appliances with
other jobs that are not exclusive. It is not the effect: a command
that reads can still need the appliances for itself. A command that
changes something keeps the default, so that two such jobs never
change one appliance at the same time.
* `locks` names what else the command must not share with another
job, for example a directory that it writes.
* `queued=False` for a command that talks to no appliance and whose
parameters or result must not be stored, such as `xor`.
* `interactive=True` for a command that needs a terminal, such as `ssh`.
The web UI does not offer it.

**Progress and steps.** Call `say` between the steps of a command, so
the user sees the progress. A job is cancelled at its next step: at a
`say`, and before each request to an appliance. Use `Report`, `perform`
and `save_config` of `mast_datapower.plugin_utils` for a command that does
several things on each appliance, as `add-domain` does.

**The result.** Return a `Result`: `Text` and `Table` from `mast.cli`,
or a result of `mast_datapower.plugin_utils.results`. The command line prints its
text, and the web UI shows its `data()`
as a table that can be sorted and filtered (or its HTML, if `data()` is
None). A result that is a table gets `data()` from `Table`; a result of
your own can return a `Table` from `table()` (see
`mast_datapower.plugin_utils.results`). Escape every value from an appliance in
`html()`: the web UI puts that HTML into the page. The outcome of the result
(`succeeded`, `partial` or `failed`) is the status of the job and
decides the exit status of the program. Go through the appliances with
`env.each()` (or `env.perform_action`), not `env.appliances`: if the
command fails part way, its job then says on which appliances it was
done, which one failed and which were not attempted, and is `partial`
if some were done. A command of another plugin does the same with
`mast.cli.results.each_target`.

The new command is on the command line, in the web UI and in the CLI
Reference at once: the command dialog of the web UI makes its form
from the model. Add a test for it (see "Tests" below), and, if
it changes an appliance, an integration test that checks the change on
the DataPower container.

## A job that runs other jobs

A command can run a job for each of its parts, as `mast crypto
inventory` does for each appliance: `mast.jobs.runner.run_children(
command, params_list)` submits them as children of the running job, as
its principal (the queue checks them as any job), runs them in the same
worker a few at a time, and waits for them. Cancelling the parent
cancels them. A stored credential goes to a child by its name
(`mast.cli.results.stored_credential_name()`): the parent's own
parameters only have the password that the worker decrypted.

## Changing the root helper

The root helper of the Linux plugin
(`plugins/mast-linux/mast_linux/helper/mast-helper`) runs as root on
every Linux host. Each host keeps the copy that it got at install time,
so a change to the script reaches a host only when an operator runs
`mast linux install-helper` again. When you change the script:

1. Bump `VERSION=` at the top of the script.
2. Decide whether a host that still has the old version can be used
safely and with the same arguments. If it cannot (a security fix, or an
operation whose arguments or output changed), set `MIN_VERSION` in
`mast_linux/privileged.py` to the new `VERSION`. MAST then refuses older
helpers until they are installed again. Raise it only for these
reasons: each raise makes every operator reinstall on every host.
3. Add a release note. If `MIN_VERSION` changed, it goes in "Changes
that need your attention": "Run mast linux install-helper again on
every Linux host."
4. Add the new `VERSION` and the SHA-256 of the script to `KNOWN` in
`mast_linux/tests/unit/test_mast_linux_helper_version.py`. Keep the
lines of the older versions.

That test fails on purpose when the script changes and step 4 is not
done. Its message has the four steps and the new SHA-256.

# Adding a page to the web UI

A page of the web UI is a `mast.web.page.Page`. The pages of core are
listed in `CORE_PAGES` of `mast/web/page.py`, and a plugin lists its
own in its manifest (`pages=`). The pages of a plugin that was left out
are not loaded, and a page that does not load leaves its plugin out.

    :::python
    blueprint = flask.Blueprint("jobs", __name__)

    @blueprint.get("/jobs")
    def jobs():
        return flask.render_template("jobs.html")

    page = Page(name="jobs", title="Jobs", order=50, requires="read",
                blueprint=blueprint)

* The page is at `/<name>`, and its JSON routes are under
`/api/v1/<name>/...` in the same blueprint.
* The web UI puts it in the navigation for the users that `requires`
lets through (an action of `mast.jobs.auth.authorize`: a command id
such as `datapower.terminal` or `core.list-users`, or `read` for the
jobs), and refuses (403) every route of the blueprint to the others.
Check each action of a route with `mast.jobs.auth.authorize`, or
`may` for what a page shows.
* A template extends `base.html` (the navigation, the user menu, the
theme) and loads its script with
`<script type="module" src="...">` in the block `scripts`. The scripts
are plain ES modules (`static/js`): there is no build step, and
Bootstrap 5.3 is vendored in `static/vendor`. Use `api.js` to call the
API (it sends the CSRF token) and `el()` to make elements: text from
the server goes in as text, never as HTML.
* The core pages are in `mast/web/pages`, `mast/crypto` and
`mast/terminal`. A page of a plugin belongs in its package, with its
templates and scripts: give the blueprint a `template_folder` and a
`static_folder`, list them in `package-data`, build it with the shared
pieces (`mast.web.page` says how), and import the core modules by their
path (`import {api, el} from "/static/js/api.js"`). The static files of
a page need no login, as those of the app do. The Crypto page
(`mast/crypto/page.py`) is an example. Before a page, look for a
contract of core: to show the status of a target, give its kind a
monitor with a panel (see the Plugin Author's Guide); for a terminal on
its targets, give its kind a shell (`Kind.terminal`, see
`mast.terminal.shell`).

## Widgets

An option of a command can have a `widget`, which says how the web UI
asks for it. The map is `WIDGETS` in `mast/web/static/js/forms.js`, and
the same map is in `mast/web/widgets.py`:

| Widget | Control |
|---|---|
| `appliances`, `credentials` | The target bar of the page |
| `upload` | A file input; the file is uploaded first, and the job gets the path on the server |
| `out_dir`, `out_file` | Hidden; the server chooses the path, and the job page offers the download |
| `status_provider`, `object_class`, `configured:<Class>` | A select, filled from `POST /api/v1/choices/<widget>`. For `configured:<Class>` the appliances are asked: with the typed credentials of the target bar, or, with a stored credential, by a passive job of `datapower.list-objects` |

Without a widget, the type decides: a checkbox for a `bool`, a select
for choices, a text area for a `list`, a password input for a secret,
a number input for an `int` or a `float`, and a text input otherwise.
A unit test checks that every widget of every command is in the map,
and that the two maps are the same. A new widget needs a control in
`forms.js`, an entry in both maps, and, for a choice, a case in
`mast_datapower.plugin_utils.choices`.

# Conventions

* **Code in `mast`.** Use `str.format()`, not f-strings, in new code.
Document each public function with the docstring format of the API
Reference:

        :::python
        def find_home():
            """
            _function_: `mast.home.find_home()`

            Return the path of the MAST home ...
            """

* **Code in `mast/setup/build`** (the build tool) uses f-strings and `pathlib`.
* **Secrets.** Never log a credential or a key. Mark secret options
with `secret=True`.
* **Compatibility.** Commands, options and their short forms, exit
statuses and configuration settings are what scripts depend on. Change
them only with an entry under "Changes that need your attention" in the
release notes.
* **Dependencies** are in `pyproject.toml`, with a comment that says
why. After a change, run `uv lock` and commit `uv.lock`. Every
dependency is checked for known vulnerabilities on each pull request.
* **Commits** say what changed and why, in plain words.

# Tests

Use `uv run pytest` to run the full default suite. Its test directories
are listed in `pyproject.toml`. From the source checkout, you can also
select a tier with pytest markers.

| Run | Command |
|---|---|
| Fast unit tests, with no database, servers, subprocesses, or workers | `uv run pytest -m unit` |
| Component tests, including tests that use SQLite, local servers, subprocesses, and workers | `uv run pytest -m component` |
| Slow installer builds (opt in on Linux or macOS) | `MAST_SETUP_TEST_BUILD=true uv run pytest -m slow` |

A test in the default suite belongs to one tier. The `slow` marker also
applies to the opt-in installer tests in the component tier. When you add
a test module or a class in a mixed module, classify it in
`mast/testsuite/tiers.py`. Both tiers report the longest tests in CI.
Use `--durations=15` to show them in a local run.

| Tests | Where | Needs | Run |
|---|---|---|---|
| Core tests by directory | `mast/testsuite/unit`, `mast/testsuite/regression` | Nothing | `uv run pytest mast/testsuite/unit mast/testsuite/regression` |
| Plugin tests by directory | `plugins/mast-*/mast_*/tests/unit` (and `integration`), in the package of the plugin (`Manifest.tests`), so that they come with it | Nothing (for integration, see below) | `uv run pytest plugins/mast-linux/mast_linux/tests/unit` |
| The build tool | `mast/testsuite/build` | Nothing (the slow build tests need `MAST_SETUP_TEST_BUILD=true`) | `uv run pytest mast/testsuite/build` |
| Against DataPower | `plugins/mast-datapower/mast_datapower/tests/integration` | podman or docker, and `MAST_TEST_DATAPOWER_ACCEPT_LICENSE=true` | `uv run pytest plugins/mast-datapower/mast_datapower/tests/integration` |
| Against a Linux host | `plugins/mast-linux/mast_linux/tests/integration` | podman or docker (it builds an open-source image of Alpine, OpenSSH and NGINX) | `uv run pytest plugins/mast-linux/mast_linux/tests/integration` |
| The installed product | `mast/testsuite/integration/test_installed.py` | A home in `MAST_TEST_HOME` (Linux and macOS) | `MAST_TEST_HOME=.dev/mast_home uv run pytest mast/testsuite/integration/test_installed.py` |

Core's tests use the conformance plugin of the tests
(`mast.testsuite.conformance`: the kinds `device` and `host`, and
commands that talk to nothing), never a real plugin, so they pass with
no plugin installed. It loads only when `MAST_TEST_CONFORMANCE` is set,
as `conftest.py` and `mast selftest` do. A test of core that needs
DataPower or Linux belongs in the tests of that plugin; one that checks
a plugin as well when it is installed imports it in a `try` that
catches `ImportError` (a test checks this).

The tests make their own MAST home (`conftest.py`), so they do not
change your development home. The job queue tests also run against
PostgreSQL when `MAST_TEST_JOBS_DB_URL` names an empty database.

A test of a bug fails without the fix. Before you push, make sure that
the new test fails on the old code. An installed MAST runs its own unit
tests with `mast selftest --unit`.

`docs/manual-tests.md` in the repository is a list of checks by hand, with two
DataPower appliances.

MAST supports Python 3.13 and newer. CI runs both tiers on 3.13, 3.14 and
3.15, and the installer and device tests use 3.15. To test one tier on
another version, give the version to uv, as in
`uv run --python 3.13 pytest -m unit`.

The job queue tests run against SQLite. To run them against PostgreSQL too, set `MAST_TEST_JOBS_DB_URL` to an empty database that the tests may erase, for example `postgresql+psycopg://mast:mast@localhost/mast_test`. CI does this.

## Coverage

CI measures line and branch coverage on Python 3.15. The coverage job
keeps HTML, XML and JSON reports. It checks both floors only when both
tiers supply coverage data and the tests pass. The report covers the
runtime packages of core, DataPower and Linux.

Run these commands from a source checkout on Linux or macOS.

    mkdir -p .dev
    out=$(mktemp -d "$PWD/.dev/coverage-XXXXXX")
    mkdir -p "$out/coverage-data-unit" "$out/coverage-data-component"
    export COVERAGE_RCFILE="$PWD/pyproject.toml"
    COVERAGE_FILE="$out/coverage-data-unit/.coverage" uv run coverage run -m pytest -m unit
    COVERAGE_FILE="$out/coverage-data-component/.coverage" uv run coverage run -m pytest -m component
    COVERAGE_FILE="$out/.coverage" uv run python tools/coverage_report.py "$out" "$out/report"

For results comparable to CI, set `MAST_TEST_JOBS_DB_URL` for the
component run. Add `--tests-failed` to the report command if a test run
fails. Keep the data and configuration at absolute paths outside the
temporary MAST home. Coverage records data when supported processes
receive SIGTERM. A process killed with SIGKILL cannot save data.

## Resilience tests

The resilience workflow runs nightly and on demand in GitHub Actions.
Its SQLite and PostgreSQL jobs run the worker chaos and sustained load
tests. The load test checks completion, exclusive ownership of targets and
single execution. Its report records throughput, queue latency and worker
memory for comparison across runs.

Run the SQLite tests and the full hostile input suite from a Linux checkout.

    MAST_CHAOS=1 uv run pytest -s -k 'not Postgres' mast/testsuite/chaos
    MAST_FUZZ=full uv run pytest mast/testsuite/unit/test_mast_web_hostile_input.py

For PostgreSQL, set `MAST_TEST_JOBS_DB_URL` to a disposable database
and `MAST_CHAOS_PG_CONTAINER` to its running container. Select
`-k Postgres` instead. The outage test pauses and unpauses that container.
Set `MAST_TEST_CONTAINER_RUNTIME=docker` when using Docker.

To repeat the generated inputs, set `MAST_CHAOS_SEED` to the integer in
the run's `seed.txt`. Worker scheduling can differ between runs.
Actions keeps the seed, JUnit results, worker logs, job events, and load
measurements. Set `MAST_CHAOS_ARTIFACT_DIR` to an absolute directory to
keep the worker logs and measurements from a local run.

## Integration tests

The integration tests start a real IBM DataPower Gateway in a container, with podman or docker, and run MAST against it. IBM publishes "limited" images for non-production use. The image does not start until you accept the IBM license, so you must set a variable to run these tests:

    :::bash
    export MAST_TEST_DATAPOWER_ACCEPT_LICENSE=true
    uv run pytest plugins/mast-datapower/mast_datapower/tests/integration plugins/mast-linux/mast_linux/tests/integration


Without that variable, or without a container runtime, the integration tests are skipped.

The integration tests of the Linux plugin (`test_linux_container.py`) start a Linux host of their own: an Alpine container with OpenSSH and NGINX, all open source, which they build from `plugins/mast-linux/mast_linux/tests/integration/linux` the first time (this needs the network). They need only a container runtime, and are skipped without one.

| Variable | Effect |
|---|---|
| `MAST_TEST_DATAPOWER_ACCEPT_LICENSE` | Must be `true` for the tests to run. |
| `MAST_TEST_DATAPOWER_IMAGE` | The image to test against. The default is `icr.io/cpopen/datapower/datapower-limited:11.0.0.3`. |
| `MAST_TEST_DATAPOWER_KEEP` | Set to `true` to keep the container (`mast-test-keep`) and use it again in the next run. |
| `MAST_TEST_DATAPOWER_TIMEOUT` | Seconds to wait for the gateway to start. The default is 300. |
| `MAST_TEST_CONTAINER_RUNTIME` | `podman` or `docker`. The default is the first one found. |
| `MAST_TEST_HOME` | A MAST home: a development home (`.dev/mast_home`, made by `./mast-setup --development-mode`) or an unzipped installer. The command line tests then run the launchers of a copy of that home (`mast datapower` and so on), as users do. Without it they run `python -m` with the interpreter of the tests, and the tests of the installed product are skipped. |

## Tests of the installed product

`mast/testsuite/integration/test_installed.py` runs a MAST home as users do: through its launchers, from another directory, in a folder whose name has a space. It checks the launchers, the exit statuses, cancelled jobs (Ctrl-C, `mast jobs cancel`, a job that waits) and workers that stop (SIGTERM once and twice, `--drain`), and that the web GUI answers. It needs no DataPower: the appliances are local servers that answer like SOMA after a delay. It runs on Linux and macOS, and only when `MAST_TEST_HOME` is set:

    :::bash
    ./mast-setup
    mkdir /tmp/mast && unzip -q dist/*.zip -d /tmp/mast
    MAST_TEST_HOME=/tmp/mast uv run pytest mast/testsuite/integration/test_installed.py


CI runs these tests against the installer on each pull request, and on Linux and macOS for each release. Use `MAST_TEST_HOME=.dev/mast_home` to test the code of the checkout.

A container cannot test static hosts, secondary addresses, static routes or firmware upgrades, because DataPower locks that configuration when it runs in a container.

# Documentation

Each subject has one place, and the others link to it:

* **These guides** have everything that a user, an operator, a plugin
author or a contributor needs.
* **The README** is the front page of the repository and of PyPI: what
MAST does, a quick start, and links to the guides. Do not explain
anything only there: an installed MAST does not have it.
* **`docs/design`** has the plans and decisions of MAST, with their
reasons, for the people who change it. It is a record: the guides say how
MAST works now.

How the guides are made:

* **This documentation** is made from the files in
`mast/_home/contrib/templates`. `mast.docs` turns them into HTML, and
makes the CLI, HTTP API and Python API References from the code. The web
UI serves it at `/docs/`; restart `mast web` to see a change. To write it
to files:

        :::bash
        .dev/mast_home/mast-python contrib/gendocs.py -o /tmp/mast-doc

    A new guide needs an entry in `DOCUMENTS` of `mast/docs.py`, and a
    new program of `mast` one in `PARSERS`. The docstring of a route of
    the API is its text in the HTTP API Reference. The tests
    (`test_mast_docs.py`) fail if one of these is missing, if a link or
    the name of a section leads nowhere, or if the options of a `mast`
    command in an example do not exist.

    The version replaces each zero in braces in a template, and nothing
    else does: other braces (JSON, Python) are written as they are.

* **The release notes** (`releasenotes.md`) get an entry in the newest
section for every change that users notice. They compare with the last
release, so a change to something that no release had needs no entry of
its own. What matters only to the users of a release candidate goes under
"If you used a release candidate". Changes that can break a
script go under "Changes that need your attention".
* **The road map** (`roadmap.md`) lists the next steps and the known
issues. Remove an item when it is done, and add a known issue when you
find one that you do not fix.

Write in plain, short sentences, for readers whose first language is
not English.

# CI and releases

GitHub Actions runs three workflows:

* `tests.yml` on each pull request and each push to `main`: the unit
tests on Python 3.13, 3.14 and 3.15 (and with PostgreSQL), the
integration tests against a DataPower container, and a build of the
installer with the tests of the installed product.
* `audit.yml` on each pull request, each push to `main`, each week and
before each release: `pip-audit` on every package of `uv.lock`.
* `release.yml` when a tag `v*` is pushed: the tests and the audit,
then the installers for Windows, Linux and macOS, each one tested,
then a GitHub release with the installers, the audit report and a
software bill of materials.

To release, a maintainer sets `version` in `pyproject.toml`, checks that
the newest section of the release notes has that version (a test does
too), merges that, and
pushes the tag `v<version>` on `main` (`v<version>-rc1` for a release
candidate). The release workflow refuses a tag that does not match the
version. Keep each release and the files attached to it (the installers
and the source of their LGPL libraries) for at least 3 years, and never
delete one: the written offer of `THIRD_PARTY_NOTICES.md` depends on
them. The contact of the written offer, security@mcindi.com, is in
`THIRD_PARTY_NOTICES.md`: the release workflow refuses a tag if the
placeholder `REPLACE-WITH-CONTACT` comes back there or in
`docs/security/security.txt`. When
`psycopg-binary` changes version, the build fails until
`sbom/bundled-libs.json` and the notices are reviewed for it. (The versions of MAST 3.x, on the branch `version_3`, follow the
Python of the installer, such as 3.15.2.1.)
