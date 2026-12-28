[Back to index](./index.html)
<h1>MAST Version {0}</h1>
<h2>Operator's Guide</h2>

[TOC]

# Introduction

This guide is for the people who run MAST for a team: install it as a
service, keep it secure, back it up and upgrade it. To install MAST,
see the [Installation Guide](./installation.html). To learn the
commands, see the [Getting Started Guide](./getting-started.html).

# The MAST home

The folder where you unzipped MAST is `$MAST_HOME`. Everything MAST
needs is in it, and everything MAST writes goes into it.

| Folder | What it holds | Yours or MAST's |
|---|---|---|
| `mast`, `mast-python`, `set-env` (`.bat` on Windows) | The launchers: the `mast` command, and the Python of MAST for the scripts in `contrib`. | MAST's |
| `python/<version>` | The Python of MAST, with every library. | MAST's |
| `etc/default` | The default configuration. Do not change it. An upgrade replaces it. | MAST's |
| `etc/local` | Your configuration, the keys that MAST makes (`jobs.key`, `credentials.key`, `server.key`), and the token files of the service accounts (`tokens/NAME.token`). | Yours |
| `etc/crypto` | The certificate and private key of the web GUI. | Yours |
| `etc/crontab` | The scheduled tasks of `mastd`, if you made the file. | Yours |
| `var/jobs` | The job queue, when it is the default SQLite database. | Yours |
| `var/log` | The logs. | Yours |
| `var/run` | The process id of `mastd`. | MAST's |
| `var/backups` | The backups that commands take, and the copies that they keep of what they delete or change. MAST never empties it. | Yours |
| `var/support` | The support bundles of `mast support export`. MAST never empties it. | Yours |
| `var/www/uploads` | Files uploaded in the web UI, for a day. | MAST's |
| `tmp` | The reports, exports and downloads that commands write. Files older than 30 days are deleted (`tmp_days`). | MAST's |
| `contrib` | Scripts that come with MAST, and the sources of this guide. | MAST's |
| `doc` | Where `contrib/gendocs.py` writes this documentation, if you run it. The web UI serves it at `/docs/` without that. | MAST's |

The launchers set `MAST_HOME`, change to it and start the Python of
MAST, so a launcher works from any directory. MAST runs with its home
as the current directory, and a relative path in the configuration is
relative to the home.

# Configuration

Each configuration file has a copy in `etc/default` that explains every
setting. To change a setting, put it in the file of the same name in
`etc/local`, in the same section. You only need the settings that you
change:

    :::ini
    # etc/local/server.conf
    [server]
    host = 0.0.0.0
    port = 8443

MAST reads the files again each time a program starts. Restart `mastd`,
`mast web` and `mast worker` after a change.

`mast config` does the same without an editor, and Admin →
Configuration in the web GUI does it too:

    :::bash
    ./mast config list                  # every option, its default, where it comes from
    ./mast config list --changed        # only what etc/local sets, and the database
    ./mast config list -f crypto -x     # what each option does
    ./mast config set -f jobs -s worker -o concurrency -v 2
    ./mast config unset -f jobs -s worker -o concurrency   # back to the default

A change goes to `etc/local`, and keeps its comments; `etc/default` is
never changed. The value must be of the kind of its default (a whole
number, or true or false), and an option that the default file does not
have needs `--new`. The values of secret options (a password, a token,
the password of a database URL) are never shown. The web GUI cannot
change `[database]`, `[secrets]` and `[credentials]` of `jobs.conf`,
`[server]` of `server.conf`, `sso.conf`, `xor.conf` and `audit.conf`: a
wrong value there would stop MAST or the web GUI, which could then not
undo it, let others in, or send the audit trail elsewhere. Use `mast
config set` for them.

The database has the settings that all the hosts of MAST share: how
each fleet is polled (`-f database`, section `monitoring FLEET`, the
options `every_minutes`, `enabled` and `credential`). A change there
takes effect at once. The settings of one target are its attributes
(`mast targets update`).

Listing needs `core.list-config`, and changing needs `core.set-config`
or `core.unset-config`; the admin set has them.

| File | What it configures |
|---|---|
| `appliances.conf` | The defaults for every appliance (`[global]`): ports, the SOMA spec file and so on. The appliances themselves, their own settings and the fleets are in the database (`mast targets`, `mast fleets`). |
| `jobs.conf` | The job queue: its database, the workers, the lease, how often a running job looks for a cancel. |
| `crypto.conf` | The posture rules of the crypto inventory: their thresholds, the weights of the score, how long an exception may last, the rules and packs turned off, and the dates of the PQC and CNSA 2.0 rules. |
| `server.conf` | The web GUI: host, port, TLS, the secret key, HSTS, sessions (`[auth]`). |
| `logging.conf` | The level and the size of the logs. |
| `ssh.conf` | `mast datapower ssh` and the Terminal page: the timeouts, whether host keys that are not pinned are accepted, and how long a session of the Terminal page lasts. |
| `xor.conf` | The key of `mast datapower xor`. |
| `sso.conf` | Single sign-on with an identity provider (see "Single sign-on"). |
| `audit.conf` | Where the audit trail is sent: syslog and webhooks (see "Syslog and webhooks"). |

The largest file that the web UI and the API take is
`max_file_upload_size` of `[server]` in `server.conf`, in bytes (512 MB by
default).

These environment variables change what MAST does:

| Variable | What it does |
|---|---|
| `MAST_HOME` | The home, if `--home` is not given. |
| `MAST_TOKEN`, `MAST_TOKEN_FILE` | The token of the command line, or the file that holds it (see "Who the command line acts for"). |
| `MAST_JOBS_DB_URL` | The URL of the database, in place of `url` in `jobs.conf`. The containers use it. |
| `MAST_URL`, `MAST_CA_FILE` | The server of `mast remote`, and its certificate authority (see "Pipelines and the API"). |

# Running MAST as a service

`mastd` hosts three parts of MAST:

* the web GUI,
* a worker, which runs the jobs of the queue,
* the scheduler, which runs the lines of `etc/crontab`.

The worker and the web GUI can also run alone, as `mast worker` and
`mast web`.

## Linux

`mast daemon start` starts `mastd` in the background and writes its process
id to `var/run/mastd.pid`. `mast daemon status` says whether it runs (exit
status 0 if it runs, 3 if it does not, 1 if it does not but its pid
file remains). `mast daemon restart` stops it and starts it again.

`mast daemon stop` sends `mastd` SIGTERM and waits until it has stopped.
`mastd` stops gracefully: it takes no new job and starts no new
scheduled task, and it stops when the running ones end. The web GUI
stops last, so it shows the jobs that `mastd` waits for. To stop it at
once, press Ctrl-C while `mast daemon stop` waits, or send `mastd` a second
SIGTERM: its running jobs are cut off and become `lost`, and its
running tasks are not waited for.

`mast worker` stops the same way. On a server, you can run the worker
as a service of its own, so that you can stop and start the web GUI
without waiting for the jobs. Then turn off the worker of `mastd` in
`etc/local/jobs.conf`:

    :::ini
    [worker]
    mastd = false

With systemd, the two services can look like this. They run as the
user `mast`, from `/opt/mast`:

    :::ini
    # /etc/systemd/system/mast-worker.service
    [Unit]
    Description=MAST worker
    Wants=network-online.target
    After=network-online.target

    [Service]
    User=mast
    ExecStart=/opt/mast/mast worker
    # A worker stops when its running jobs end. Give it as long as your
    # longest job (a firmware upgrade, a large backup).
    TimeoutStopSec=1h
    Restart=on-failure

    [Install]
    WantedBy=multi-user.target

    :::ini
    # /etc/systemd/system/mastd.service
    [Unit]
    Description=MAST web GUI and scheduler
    Wants=network-online.target
    After=network-online.target

    [Service]
    User=mast
    Type=forking
    PIDFile=/opt/mast/var/run/mastd.pid
    ExecStart=/opt/mast/mast daemon start
    ExecStop=/opt/mast/mast daemon stop
    # mastd stops when its running jobs and scheduled tasks end
    TimeoutStopSec=1h
    Restart=on-failure

    [Install]
    WantedBy=multi-user.target

Then run `systemctl daemon-reload` and
`systemctl enable --now mast-worker mastd`. For more jobs at the same
time, raise `concurrency` in the `[worker]` section of `jobs.conf`, or
run more workers.

Each launcher replaces itself with the Python process, so systemd,
`kill` and `docker stop` reach MAST directly.

## Windows

Run `mast.bat daemon install` as an administrator to install `mastd` as a
Windows service, then run `mast.bat daemon start`. The service hosts the
web GUI, a worker and the scheduler. `mast.bat daemon --help` lists the
actions and options, including the account that runs the service and
whether it starts with Windows. `mast.bat daemon status` reports whether
the service is installed and running and exits with 0 when it runs.
To run the web GUI and worker without a service, run `mast.bat web` and
`mast.bat worker` in two terminals.

## The scheduler

The scheduler reads `etc/crontab` at the start of every minute. Each
line is a cron expression and a command, for example a backup at 02:00
every day:

    :::text
    0 2 * * * ./mast datapower normal-backup -a prod -c <credentials> -n -o var/backups/nightly

* The times are in UTC, not in the time zone of the server.
* The command runs in `$MAST_HOME`, with the shell.
* Each task runs in its own process, at the same time as the other
tasks that are due. A task is not started again while it still runs
from an earlier minute; that is logged.
* The exit status and the output of each task are logged in the log
`mast.cron`.
* If the scheduler checks late, because the server was busy or
suspended or its clock jumped, it starts the tasks of the minutes that
it missed, once each, up to an hour back. If the clock goes back, a
minute that was already checked is not checked again.
* Empty lines and lines that start with `#` are ignored. A line that is
not a valid task is logged, and the other lines still run.
* A change to `etc/crontab` takes effect at the next minute. You do not
have to restart `mastd`.

Credentials in `etc/crontab` are in clear text, or in the form of
`mast datapower xor`, which is not encryption (see "Credentials" below).
Make the file readable only by the user that runs `mastd`. For a
command of MAST, prefer a schedule of the job queue (see "Scheduled
jobs" below): it uses a stored credential, and its jobs are in the
Jobs page.

# The job queue

Each command of a plugin, and each form of the web GUI, is a job, with
its progress, its result and its status. You do not have to set anything
up: if no worker runs, a command does its own job. `mast datapower ssh`
without a stored credential, `mast datapower xor` and the scripts in
`contrib` are not jobs.

Jobs for one target run one at a time, in the order in which they were
submitted. Commands that only read can run at the same time as each
other.

With a worker running, a command waits for the worker and shows the
progress. `--local` makes the command do its own job all the same.
`--detach` prints the id of the job and returns at once.

`mast jobs` shows the jobs:

| Command | What it shows or does |
|---|---|
| `mast jobs list` | The newest jobs. `-s failed` shows only failed jobs, `-n 50` shows more. |
| `mast jobs show -j <id>` | One job: its parameters, its progress and its result. `-H` adds its history (see "The history of a job"). |
| `mast jobs follow -j <id>` | A job until it ends. |
| `mast jobs cancel -j <id>` | Cancel a job. |
| `mast jobs workers` | The workers that are alive. |
| `mast schedules list` | The scheduled jobs (see "Scheduled jobs"). |
| `mast jobs prune` | Delete old jobs and files now (see "Old jobs"). |

### The history of a job

The history of a job (History of the result on its page, `mast jobs
show -j ID -H`) is what it sent its targets and what came back, in
order, each exchange with the time, the target and what it was:

* For a DataPower appliance, each SOMA request and its response, and
each command of the CLI over SSH.
* For a Linux host, each command that ran over SSH, with its input
(stdin), its output (stdout and stderr) and its exit status.
* For a failed job, the error that ended it, after its exchanges.

A job that exchanged nothing with a target (a job of core, such as the
crypto inventory, or a terminal session) says so. A part longer than
64 KB is cut.

Secrets are not kept: the secret parameters of the job and the password
of its stored credential are `********` (for typed credentials
`user:password`, the password alone too, if it has at least 4
characters; also in JSON and URL encoding); the values of XML elements
and attributes and of JSON members whose name says password,
passphrase, secret, private key, API key or token, Authorization
headers, the contents of files in SOMA, private keys and password
hashes are `(redacted)`; a
password on the input of a command (a new password, the password for
sudo), the contents of files that a command reads or writes (get-file,
backup, restore, deploy) and binary output are kept only as their size.
Jobs from before MAST 4.0.0 keep the history that they had.

Other than the secrets of the job, redaction finds a secret by its
name, so a secret under another name (a custom field of a
configuration, for example) can stay in the history. Whoever may read
the job may download it: check a history before you share it outside
MAST.

The first characters of an id are enough, as long as they are unique.

## The status of a job

Most commands do not stop when one target refuses an action: they go on
with the others and show what happened on each. The status of the job
says how that went, and so does the exit status of the command:

| Status | Meaning | Exit status |
|---|---|---|
| `succeeded` | Every action worked. | 0 |
| `partial` | Some actions failed and some worked, for example on one of three appliances. | 1 |
| `failed` | Every action failed, or the command stopped with an error. | 1 |
| `cancelled` | Somebody cancelled the job. | 130 if you pressed Ctrl-C, otherwise 1 |
| `lost` | The worker stopped or lost contact with the database while the job ran. | 1 |

A wrong option exits with 2, and no job is made. Commands whose result is
a download or a table of their own (`fetch-logs`, `check-connectivity` and
others) do not report a failure in their exit status yet.

## SQLite or PostgreSQL

By default the queue is a SQLite database in `var/jobs`. That is right
for one MAST server. Use PostgreSQL when several MAST installations on
several hosts share one queue, for example web servers and workers on
different hosts:

    :::ini
    # etc/local/jobs.conf
    [database]
    url = postgresql+psycopg://mast:secret@db.example.com/mast

Every installation that uses the same database must have the same
`etc/local/jobs.key`: it encrypts the credentials of the jobs that
wait. Copy the file from the first installation to the others.

MAST makes the tables when it first opens a database that has none.
Core and each plugin own their tables, each with its revision (in
`mast_schema_core`, `mast_schema_datapower`, ...). After you install a
newer MAST or plugin, bring them up to date before the services start
again (no login is needed: it is for the owner of the home):

    :::bash
    ./mast jobs upgrade-db --dry-run   # the revisions, and what is due
    ./mast jobs upgrade-db

Until then, a program of MAST says that the tables are older and stops;
a plugin whose tables are older is left out (`mast plugins list` says
why) and the rest of MAST works. The tables of a plugin that you
uninstall stay, and are used again if you install it again;
`./mast jobs purge-tables -o NAME -y` drops them. `./mast jobs
downgrade-db -r REVISION [-o OWNER] -y` takes the tables of core or of a
plugin back, to go back to an older MAST 4. MAST 4 does not use the
database of MAST 3.x: keep it with 3.x.

## Leases and lost jobs

A worker keeps each job that it runs with a heartbeat, every third of
`lease_seconds` (60 seconds by default). If the heartbeats stop for
longer than the lease (the worker was killed, or it cannot reach the
database), the queue declares the job `lost` and gives its appliances
to the next job. Nobody knows how much of a lost job was done: look at
the appliances before you run it again.

## Cancel

A job that waits is cancelled at once. A job that runs stops at its
next step, before its next request to an appliance: at once after
Ctrl-C in the program that runs it, and within about a second
(`cancel_poll_seconds`) after `mast jobs cancel` or the Cancel link of
the web GUI. A request that has started is completed first. What the
job did before it stopped is not undone.

## Who a job runs as, and who may read it

Each job records who submitted it, the user that it runs as (its
execution identity: the submitter, or for a schedule the user that the
schedule runs as), the permission path and the effect of its command,
the version of its plugin, and the ids of its targets. `mast jobs show`
and the Jobs page show "Runs as".

A job runs only while that user may run it. Before a worker opens the
stored credential of a job and calls its command, it checks the job
again: the user must exist and be enabled, and its permission sets must
still allow the command (`x`, and `w` for a change) on every target of
the job, and the use of the credential there. While the job runs, the
worker checks again every `recheck_seconds` (`[worker]` of `jobs.conf`,
10 by default). A job whose rights were revoked fails, with the reason:
a queued job before it starts, and a running job before its next
request to a target (a request that has started is completed).

Reading a job (its progress, its result and its files) needs `r` on the
path of its command for **every** target of the job: a job on `dp1` and
`dp2` is shown only to a user who may read that command on both. The
lists and counts of the Jobs page, `mast jobs list` and the API leave
out the jobs that the user may not read. Anyone reads the jobs that
they submitted, whatever their sets say: the command line and the web
UI follow the job that they queued, and the Jobs page of a user who may
run commands but not read jobs lists only their own. Cancelling one's
own job does not need reading it. `r` on
`mast/core/read-all-jobs` reads every job: the seeded `admin` set has
it. The DataPower groups give `r` on their commands, and `viewer`
reads the jobs of the crypto inventory and probe.

## Scheduled jobs

A schedule puts a command in the job queue when its cron expression is
due. Every worker (`mast worker`, and the one that `mastd` hosts)
checks the schedules at the start of every minute, unless
`schedules = false` is in the `[worker]` section of `jobs.conf`. So the
schedules run whenever a worker runs. Manage them with `mast schedules`
on the MAST server, or as an admin in the web UI under Admin → Schedules,
which has the form of each command and shows the next five runs:

    :::bash
    ./mast schedules add -n nightly-domains -c datapower.list-domains \
        -t "0 2 * * *" -s 'appliances=["prod"]' -s credential=collector
    ./mast schedules list
    ./mast schedules run -n nightly-domains     # now, once
    ./mast schedules disable -n nightly-domains # and enable
    ./mast schedules update -n nightly-domains -t "30 1 * * *"
    ./mast schedules remove -n nightly-domains

* The times are in UTC: five fields (minute, hour, day of the month,
month, day of the week), or `@daily`, `@hourly` and the like.
* A schedule holds no password. A command that talks to appliances uses
a stored credential (`-s credential=NAME`, see "Stored credentials"),
which is checked when the schedule is saved and again for each job.
* The parameters are those of the command: `-p` takes them as a JSON
object, and `-s NAME=VALUE` sets one (a VALUE that is JSON, such as
`["prod"]`, is read as JSON).
* Its jobs run as `schedule:NAME`, with the permissions that the user
that it runs as has when it fires: by default the user who made it.
`--run-as NAME` (and *Runs as* in the web UI) makes it run as another
user, which is a delegation: it needs `x` on `mast/users/NAME` (the
seeded `admin` set has `mast/users/*`). Changing the parameters of a
schedule that runs as another user, or whom it runs as, needs it too;
changing when it runs does not. The schedule records who made it, who
changed it last and whom it runs as, and each job its schedule and its
execution identity. The Jobs page shows by default only the jobs that people
submitted; its "Submitted by" list shows the jobs of every schedule, or
of one.
* If the job of the last run still waits or runs when the schedule is
due again, that run is skipped, and `mast schedules list` says why.
The audit trail gets `core.schedule.skip`, at most once an hour for a
schedule.
* If the user that it runs as is removed, disabled or may no longer
run it, the schedule is paused, with the reason, and the audit trail
gets `core.schedule.pause`. Enable it again once that is fixed, or make
it run as another user (`mast schedules update -n NAME --run-as
USER`).
* If no worker was running, the runs that were missed are not made up,
except that after a short gap (up to an hour) a schedule that was due
runs once. Several workers on one database do not queue a run twice.
When a worker starts, or after a gap of more than an hour, the audit
trail gets one `core.schedule.missed` event for each schedule that
missed runs in the last 24 hours, with the first and the last missed
minute and how many. The event is recorded once, whatever the number
of workers.
* The Overview page lists the paused schedules, the schedules whose
last run was skipped and those that missed runs in the last day.
Send the audit trail to syslog or a webhook ("Sending the audit trail")
to know when a nightly backup stops.

## Old jobs

The workers that check the schedules also delete old things each day
at 03:30 UTC, as `[retention]` of `jobs.conf` says. If several do, the
first one deletes and the others find little left. `mast jobs prune` does it now; `--dry-run` only counts.

| What | Kept for (days) | Setting |
|---|---|---|
| Finished jobs that people submitted, with their progress, results and files | 90 | `jobs_days` |
| Finished jobs of schedules that succeeded | 7 | `scheduled_jobs_days` |
| Finished jobs of schedules that did not succeed | 30 | `scheduled_failed_days` |
| The uses of stored credentials, and the events of the audit trail | 400 | `credential_uses_days`, `audit_events_days` |
| Files uploaded in the web UI | 1 | `uploads_days` |
| Log files in `var/log` (by the time they were last written), and the folders that they leave empty | 30 | `logs_days` |
| Files in `tmp` (reports, exports and downloads), and the folders that they leave empty; not `tmp/web/jobs`, whose files go with their jobs | 30 | `tmp_days` |
| The status of the appliances: each poll, then summed up by hour, then by day | 2, 31, 400 | `status_samples_days`, `status_hourly_days`, `status_daily_days` |
| The snapshots of the crypto inventory (the newest of each appliance stays) | 400 | `crypto_snapshots_days` |

Backups are not in this table: the commands that take them, or that
keep a copy of what they delete or change (`normal-backup`,
`secure-backup`, `export`, `del-file -b`, `clean-up`,
`predeploy`, `deploy`, `firmware-upgrade`), write to `var/backups` by
default, which MAST never empties. From the web UI, the API and `mast
remote`, they write to `var/backups/jobs/JOB`, where `JOB` is the id of
the job. Those backups stay when the job is deleted, but then only the
MAST server has them: the download was on the page of the job. Watch the
size of `var/backups`, and delete what you no longer need. Give `-o` a folder outside `tmp` for
anything else that you want to keep.

A child job goes with its parent, and a parent stays while one of its
children has not finished. `0` keeps that kind of thing for ever, and
an empty `schedule` turns the daily run off. The deletes go in batches
of 1000 rows, so that the queue is never held up for long.

## Monitoring

MAST polls the status of the targets of the fleets that you choose, and
keeps it with its history. The plugin of a kind says what is read (its
**monitor**): the DataPower plugin reads the CPU, the memory, the load,
the temporary space, the domains and the objects that are down; the
Linux plugin reads the load, the memory, the swap and the free space of
`/`. A kind with no monitor is not polled.

### Polling a fleet

Polling is set for each fleet: how often, with which stored credential,
and with which thresholds. Use a stored credential of a user that may
only read (see "A DataPower user that may only read"), bound to the
targets of the fleet.

    :::bash
    ./mast monitoring set -f prod --every 1 --credential collector
    ./mast monitoring set -f dev --every 5 --credential collector \
        --threshold mem_used_pct=90,98
    ./mast monitoring list
    ./mast monitoring set -f dev --disable     # stop, keep the settings
    ./mast monitoring remove -f dev            # stop and forget them

Admin → Monitoring in the web UI does the same. The interval is one
that divides an hour: 1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30 or 60
minutes. `--default-thresholds` goes back to the thresholds of the
plugin. Changing the polling of a fleet needs `w` on
`mast/core/manage-monitoring` for the fleet.

* Each polled fleet has a schedule, `monitor-FLEET`, that MAST keeps
for you. Its jobs (`core.collect-status`) run as the admin who set up
the polling. When that user can no longer run them (disabled, or
removed), the schedule is paused, and `mast monitoring list` and the
page say why. Set the fleet again to become its owner. Changing the
polling of a fleet that another admin owns needs the right to act for
them (`x` on `mast/users/NAME`), as for every schedule.
* A poll is skipped while the last poll of the fleet still runs, and
each target has a timeout (15 seconds), so polls do not pile up.
* The jobs of the polls are passive: they neither wait for nor hold up
other jobs. Each worker also has a slot for passive jobs only
(`passive_slots` in the `[worker]` section of `jobs.conf`). The Jobs
page leaves them out unless you ask for the jobs of schedules.
* A target in several polled fleets is polled once, by the fleet with
the shortest interval (the oldest fleet on a tie), with that fleet's
credential and thresholds.

Poll now, once, with `mast status collect` (`-a` targets or fleets, or
`--fleet`), or `mast datapower collect-status` for appliances.

### Health

Each target has a health, from its last poll:

* **ok**, **warn** or **critical**: from the thresholds of its metrics.
A fleet can change the thresholds of its plugin.
* **unreachable**: the last poll failed. The values of the last poll
that worked are kept.
* **unknown**: never polled, or not polled for three intervals of its
fleet. A target that no fleet polls is unknown one day after its last
poll.

### Reading the status

    :::bash
    ./mast status list                  # every target, worst first
    ./mast status list --fleet prod --health critical
    ./mast status show -a dp1           # values, thresholds and facts
    ./mast status history -a dp1 -H 168 -m cpu_1m
    ./mast status export --format csv --since 2026-12-01 > status.csv

In the web UI, the **Targets** page has the health of each target,
worst first, with a chart of the last hour and its crypto posture (the
score and the certificate that expires first, for the users who may read
its crypto inventory). The page of each target has the charts of its
metrics, of the last hour unless another range is chosen (up to 400
days), and the detail of its plugin. The API has
`GET /api/v1/status`, `GET /api/v1/status/<target>` and
`GET /api/v1/status/<target>/history?hours=N&metric=NAME`,
`GET /api/v1/fleets/<fleet>/history?hours=N` (the members of a fleet
whose status you may read), and for the
settings `GET /api/v1/monitoring`, `PUT /api/v1/monitoring/<fleet>` and
`DELETE /api/v1/monitoring/<fleet>`.

The status of a target is read by the users with `r` on
`mast/core/read-status` for the target or one of its fleets. The sets
`viewer` and `admin` read every target; a set of your own can read only
some fleets. The command line, the API and the web UI make the same
decision: a target whose status you may not read is not found. A target
that you see (`mast/core/list-targets`) but whose status you may not
read shows "—" in place of its health, with the title "You may not read
its status".

### The Fleets page

The **Fleets** page shows one fleet as a whole: choose it at the top.
It has the fleet's kind and polling, the health of its members, a
chart of each metric with a line for each member (over 1 hour to 30
days; point at it, or focus it and use the arrow keys, to read every
member's value at that time; a member keeps its color, and past eight
members the others are gray), each metric over the members (the
lowest, the average, the highest, and the member that is worst against
the thresholds of the fleet that polls it), the members as on the
Targets page, their network and their crypto posture. In the network,
each listening port and each route lists the members that have it; one
that is not on every member is marked, so a member that was set up
differently shows. **Run a command on FLEET** opens the command dialog
with the fleet as its target; select members to run on some of them.
The page shows the fleets that you may list, and only the members that
you may see. **Add a fleet** (with `core.add-fleet`) adds one: a name,
the kind of its targets (the kind of the fleet shown, to start with),
and its members if you know them; the page of the new fleet opens. The
Targets page (Fleets) and Admin → Targets add fleets too.

### The network of a target

The page of a target also shows its network: its IP addresses, its
routes and the ports where it listens (with the service of each on an
appliance). The polls read it every 15 minutes, not at each poll, and a
failed poll keeps the last one; if only the network could not be read,
the page says why above its tables. To read it now:

    :::bash
    ./mast linux get-network -a web1 --credential web-key
    ./mast datapower get-network -a dp1 --credential dp-read

A Linux host needs `ip` (iproute2 or BusyBox) for its addresses and
routes; its listening ports come from `/proc/net`, so they work without
it, but they do not name the program that listens. An appliance's
read-only user (see "A DataPower user that may only read") can read all
three. The network is part of the status: a user who may read the status
of a target sees it.

### The sidebar

The sidebar lists the pages that you may see. The pages of core come
first. Then each plugin with pages of its own has a section under its
title (DataPower appliances under IBM DataPower, Linux hosts under
Linux), and Admin is a section with its pages. A section is collapsed
unless the page shown is in it; click its title to open or close it.
The **Find a page** box over the sidebar shows only the links whose
name holds what you type, and opens the sections that have one:
**Enter** opens the first, **Escape** clears the box.

### The page of a target and of a fleet

The page of a target and the page of a fleet have the same views in
the same order; only the scope changes. A fleet also has its members
and the metrics over them.

* **Charts** and **Network**, from the status polls. Next to the IP
addresses, the routes and the listening ports are the actions of the
plugins for them that you may run there: on an appliance **Add an
address**, **Add a host alias** and **Add a route**; on a Linux host
**Add an address**, **Add a route** and **Allow a port** (the
firewall). Each opens Run a command with the targets filled in.
* **Crypto**: the open findings, worst first, and the certificates, the
first to expire first, with **Run the crypto inventory** and a link to
the Crypto page filtered to the target (`/crypto?target=dp1`). It shows
for a user who sees the Crypto page.
* The views of the plugin of the target (**Linux**, **IBM DataPower**):
see below. Each view is also on its plugin's own page (**Linux hosts**,
**DataPower appliances**) for every target that you see.
* **Jobs** and **Permissions**.

The facts of the last poll show as words and units: *Uptime 16 h 19
min* for `uptime_seconds`. Point at one for its name and raw value.

### The views of the plugins

A plugin shows what MAST knows of its targets as views: one table for a
target, the members of a fleet or every target, with the commands that
act on each row next to it. The buttons open Run a command with the
values filled in, and you check them before it runs; a row shows only
the actions that fit it (Enable for a disabled domain) and that you may
run on its target. Each table shows all its rows at once: type in
Filter to narrow it. A view with a search (the packages of the Linux
index) shows everything before you search. `?view=services` in the
address opens a view.

| Plugin | Views | Next to them |
|---|---|---|
| Linux | Summary, Findings, Users, Groups, Packages, Services, Ports, Firewall, Changes | add a user or group, install, update or remove a package, start, stop or restart a service, allow a port, and more |
| DataPower | Summary, Domains, Services, Objects down, and from the appliance index Users, Groups, Checkpoints, Changes, Findings and Crypto profiles | save, back up, checkpoints, quiesce, restart, enable or disable a domain; quiesce, unquiesce or export a service; list the objects of a class that is down; read a status provider, audit, fetch the logs, an error report, reboot |

No view logs in to a target. The first four DataPower views read the last
status poll, so they need what the status needs (`r` on
`mast/core/read-status`). The others read the appliance index (see
"DataPower" below). The Linux views read the host index and need
the search of the index that shows them (`linux.find-user` for the
users).

### Autocomplete

The fields of the web UI that name something offer the names that you
may see as you type: targets, fleets, users, groups, permission sets,
credentials, commands, schedules and permission paths in core; in the
command forms, the users, groups, packages, services and ports of a
Linux host's index, and the domains and objects of an appliance's last
status poll, for the targets that the dialog runs on. A plugin adds its
own (`Manifest.completions`; `Option(complete="linux.user")`).
`GET /api/v1/complete/<source>?q=&targets=` gives the same names.

### History and retention

Each poll is kept as a sample, and summed up by hour and by day. The
charts use the samples for up to 48 hours, the hourly rollups for up to
31 days and the daily ones beyond. Retention (`[retention]` in
`jobs.conf`) deletes the samples after `status_samples_days`, the
hourly rollups after `status_hourly_days` and the daily ones after
`status_daily_days`.

### DataPower

* The requests to one appliance are one after the other, with a short
pause, because DataPower answers a quick series of requests with
"Authentication failure".
* An object is down when it is enabled but not up; the objects that an
admin disabled do not count. The domains other than `default` are asked
for their objects and their services (`ServicesStatusPlus`) every 15
minutes; a firmware that does not have that provider still polls,
without services.
* DataPower measures the CPU only while **Statistics** is enabled in
the `default` domain, and it is disabled out of the box. Without it the
CPU chart of the appliance says "not measured: Statistics is disabled".
**Enable statistics**, in each row of the **IBM DataPower** view (on the
page of the appliance, of its fleet and on the DataPower appliances
page) where Statistics is disabled, enables it and saves the `default`
domain; the CPU shows from the next poll. From the command line:

        :::bash
        ./mast datapower enable-statistics -a dp1 --credential dp-admin --save-config
        ./mast datapower disable-statistics -a dp1 --credential dp-admin
* **The appliance index.** `mast datapower collect-index` reads (only
reads) the users, user groups, domains and checkpoints of each appliance
and keeps a snapshot of each. Schedule it every day with a read-only
credential:

        :::bash
        ./mast datapower collect-index -a prod --credential dp-read

    The **IBM DataPower** view (on the page of an appliance, of a fleet
    and on the DataPower appliances page) then has these tabs. None of
    them logs in to an appliance:

    * **Users**: each user, its access level, group and state. It has
    Add a user, Change the password, Force a new password and Remove.
    * **Groups**: each user group and its access policies.
    * **Checkpoints**: the checkpoints of each domain, with Roll back
    and Remove.
    * **Changes**: what was added, removed or changed between the two
    newest snapshots of an appliance.
    * **Findings**: a privileged user other than admin
    (`datapower.privileged-user`), a group with `*/*/*?Access=r+w+a+d+x`
    (`datapower.group-full-access`), an application domain without a
    checkpoint (`datapower.no-checkpoint`) and Statistics disabled
    (`datapower.statistics-off`). A finding has the action that fixes it
    next to it, where there is one.
    * **Crypto profiles**: the SSL server and client profiles and crypto
    profiles in the newest crypto inventory, with their protocols, the
    number of ciphers and the key-exchange groups. It needs the
    permission to read the crypto inventory.

    The tabs of the index show the accounts and the access policies of
    an appliance, so each needs the command that reads the same from
    the appliance, as the Linux tabs do: Users needs
    `datapower.list-users`, Groups `datapower.list-groups`,
    Checkpoints `datapower.list-checkpoints`, and Changes and Findings
    `datapower.collect-index`. The role `mast-viewer` for the plugin has
    them; a viewer of core alone, who may only read the status, does not
    see these tabs.

## The crypto inventory

`mast crypto inventory` reads what cryptography the appliances use and
keeps it as a snapshot of each appliance in the job database: the
certificates (subject, issuer, validity, key algorithm and size,
signature algorithm, alternative names), the keys, the identification
and validation credentials, the crypto profiles, the TLS profiles
(protocols, ciphers, KEM algorithms), the password aliases (their names
only), the files of `cert:`, `pubcert:` and `sharedcert:`, and which
object uses which, up to the listeners and the services. No password,
key or file content is kept; a key with a plaintext password in its
configuration is marked so. With no `-a`, every registered target that
a collector can read (the DataPower appliances, the Linux hosts and the
endpoints); `-d` names the domains.
Each row of the result is a target, with its snapshot, how complete it
is and the numbers of its assets and findings.

    :::bash
    ./mast crypto inventory --credential collector
    ./mast crypto inventory -a prod -d app1 -d app2 --credential collector
    ./mast schedules add -n crypto-inventory -c core.crypto-inventory \
        -t "0 2 * * *" -s credential=collector

* Each target is a child job of the inventory, run by the collector of
its kind (`datapower.collect-crypto` for an appliance): the Jobs page shows
them under it, each with its progress and its result. The children run
in the same worker as their parent, a few at a time (`--workers`).
* For each domain, MAST reads the running and the saved configuration
once each, and each certificate with `do-view-certificate-details`.
On firmware older than 7.5 (whose SOMA spec does not have that
request), it exports each certificate to a temporary file with a name
of the job, reads it and deletes it, also when something fails.
* A user that may only read (see "A DataPower user that may only read")
can read everything that the inventory needs.

`mast crypto export` writes the newest snapshot of each target (or
the one of `--snapshot ID`) to a file:

    :::bash
    ./mast crypto export -f cbom      # CycloneDX 1.6 JSON
    ./mast crypto export -f xlsx      # a summary, then a sheet each: certificates, keys, ...
    ./mast crypto export -f csv -a prod-dp1   # the certificates only
    ./mast crypto export -f endpoints-csv     # one row for each probed host:port

The sheet **TLS endpoints** of the xlsx, and the CSV of `-f endpoints-csv`,
have one row for each host:port that the TLS probe read: the TLS versions
that it accepts (1.0 to 1.3, one column each), the cipher and group that
a default client negotiates, whether it accepts a hybrid group, the
accepted cipher suites (blank until a probe records them), the key and
signature of its first certificate, **Key exchange (PQC)** (`hybrid`,
`ML-KEM only`, `classical only`, or `unknown` when the group checks need
Python 3.15 and it is older), **Certificate (PQC)** (`classical (RSA)` or
`post-quantum (ML-DSA-65)`), the NIST IR 8547 dates of each (Tables 2 and
4 of the final: "Deprecated after 2030", "Disallowed after 2035" for every
classical key exchange, key and signature), when it was probed and the
Python and OpenSSL that probed it.

The first sheet of the xlsx, **Summary**, has a row for each snapshot:
its target, when it was read, whether it is complete (and the problems
when it is not), and how many rows each sheet has of it. A sheet without
rows is not a failure: a target may have no certificates, and a Linux
host has none until its `cert_sources` or `tls_endpoints` name where they
are.

The export reads only the normalized records of the inventory, so it is
the same for every kind of target. Every asset has `mast:target`, its
scope (`mast:domain` for DataPower), `mast:class` (the class of its
DataPower object), `mast:role`, `mast:state` (with `mast:stateReason`)
and the facts that could not be known (`mast:factsMissing`). The CBOM
(cryptographic bill of materials) has:

* each target as a `device`, with its kind and its firmware as the
version;
* each certificate, key, identity, trust store, password and TLS
profile as a `cryptographic-asset`. An object that one of them names
but the configuration does not have, such as the built-in crypto
profile `system-default`, is there too, with the state reason `not in
the configuration`;
* the public key of each certificate, with its algorithm and size
(the certificate's `subjectPublicKeyRef` names it), and the algorithm
and size of each private key that an identity pairs with a
certificate;
* the protocols, cipher suites and key exchange groups of each TLS
profile, the suites by their IANA names, each with its IANA code and
its algorithms: the key exchange, the signature, the cipher and the MAC
or the hash. A TLS 1.3 suite names only its cipher and its hash;
* the algorithms of the certificates and of the cipher suites, and the
key exchange group of each port that the probe reached;
* each listener or service as an `application`, a listener with its
address and port (`mast:listen`);
* each file of `cert:`, `pubcert:` and `sharedcert:` as a `file`, with
what uses it (`mast:usedBy`), or `mast:unused`;
* for each port of the newest `mast crypto probe`, a `protocol` with
what it negotiated, the certificates that it served (also those that
no certificate object has, such as the one of the WebGUI) and what it
accepted and refused (`mast:accepts`, `mast:refuses`);
* the relations as `dependencies`;
* the findings of the posture rules as `vulnerabilities`, each on the
component that it is about, with its severity and remediation. A finding
with an exception has the analysis `exploitable` and the response
`will_not_fix`, with the reason and the end of the exception.

The spreadsheet also has a sheet of the findings (see below). **Export**
on the Crypto page downloads the same files, made from the newest
snapshots of every target, for every user who may export
(`mast/core/crypto-export`, in the group `viewer`).

## The posture rules

Each snapshot that `mast crypto inventory` keeps is checked by the
posture rules at once, and their findings are kept with it. The
**Crypto** page shows them, and `mast crypto rules` lists the rules:

| Rule | Severity | Finds |
|---|---|---|
| `core.cert-expired` | critical | A certificate that has expired. |
| `core.cert-expiring` | high, medium, low | A certificate that expires within 30, 60 or 90 days. |
| `core.tls-old-protocol` | high (critical for SSL) | A TLS profile with SSL 3.0, TLS 1.0 or TLS 1.1 on; a crypto profile that does not disable them. |
| `core.tls13-off` | low | A TLS profile with TLS 1.3 off, on a firmware that has it. |
| `core.weak-rsa-key` | high | A certificate with an RSA key under 2048 bits. |
| `core.weak-signature` | high | A certificate signed with SHA-1 or MD5 (not a self-signed one: nobody checks the signature of a trust anchor). |
| `core.self-signed-production` | medium | A self-signed certificate that an identification credential presents, on a target of a fleet marked production. |
| `datapower.plaintext-password` | high | A key or certificate whose password is in its configuration as plain text. |
| `datapower.plaintext-password-unused` | medium | A key or certificate that uses a password alias but still has a plaintext password in its configuration: DataPower ignores it, but keeps it and get-config returns it. |
| `datapower.unused-file` | low | A file of `cert:` or `sharedcert:` that no object of the running configuration names. |
| `datapower.not-saved` | low | A domain whose crypto objects differ between the running and the saved configuration. |
| `core.disabled-in-use` | medium | A disabled object that an enabled object still refers to. |
| `core.mast-tls-none` | high | A registered appliance whose endpoint `soma` has the trust `none`. |
| `core.mast-collect-can-write` | high | A stored credential for collecting whose user could change the targets at its last test. |
| `core.mast-collect-untested` | low | A stored credential for collecting that was never tested, or whose last test failed or could not tell: until then, MAST cannot tell whether its user can change the targets. |
| `core.mast-credential-unused` | low | A stored credential that no job used for 180 days. |
| `core.facts-missing` | info | An asset some of whose facts could not be read, or that its target does not give, of the facts that the rules that are on need. Nothing is said about a fact that is not collected on purpose, and it never counts against the score. |

A rule id names its provider. The rules of `core` read the records that
every kind of target has (certificates, keys, TLS profiles, listeners),
so they apply to DataPower appliances and Linux hosts alike; a fact that
is not known is never taken as bad. The rules of a plugin
(`datapower.`) read what only its product has, and apply to its targets
only; a plugin can also make a core rule's remediation speak of its
product (the `Protocols` and `KEMAlgs` of DataPower). An id without its
provider works too, in `crypto.conf` and with `mast crypto
exception-add`: `tls-old-protocol` in `crypto.conf` turns off both
`core.tls-old-protocol` and `datapower.tls-old-protocol` (the crypto
profiles).

The rules that start with `core.mast-` check how MAST is set up, not a
snapshot, so they are checked each time the page asks. The thresholds
are in `etc/default/crypto.conf`; put changes in
`etc/local/crypto.conf`, where `[rules] disabled` turns rules off. Run
the rules again on the newest snapshots after a change:

    :::bash
    ./mast crypto posture                 # the findings, and the self-checks
    ./mast crypto posture -a prod-dp1
    ./mast crypto rules

The **posture score** of an appliance is 100 minus the weight of each
finding that no exception covers (critical 40, high 15, medium 5, low 1,
in `[score]`), and never below 0. The Crypto page shows it, with the
certificate that expires first.

An **exception** accepts the findings of one rule on some objects until
a date, for a reason. Its findings stay on the Crypto page, marked with
the exception, and no longer lower the score. When it expires, they
count again. Only an admin can add or remove one
(`mast/core/crypto-exception-add` and `crypto-exception-remove`), on the
Crypto page or with:

    :::bash
    ./mast crypto exception-add -r datapower.unused-file -p 'cert:///old-*' \
        -R "Kept until the rollback window closes" -e 2027-01-31 -a prod-dp1
    ./mast crypto exceptions
    ./mast crypto exception-remove -i 3

The object is a name or a shell pattern (`old-*`); the appliance and
the domain are optional (every one by default). An exception lasts at
most 365 days (`[exceptions] max_days`).

## Post-quantum readiness

The `pqc` pack of rules checks whether the TLS of the appliances can
use hybrid post-quantum key exchange (`X25519MLKEM768`,
`SecP256r1MLKEM768`, `SecP384r1MLKEM1024`). Key exchange is the urgent
part: traffic recorded today can be decrypted later, when a quantum
computer can break the classical exchange.

What a profile negotiates depends on the firmware, its `KEMAlgs` and
its protocols, not on `KEMAlgs` alone. MAST uses what tests of every
level from 10.5 to 11.0.0.3 found:

| Firmware | With no `KEMAlgs` | `KEMAlgs` |
|---|---|---|
| 10.5 and older, 10.6.0.x before 10.6.0.11 | classical only | refused |
| 10.6.0.11 | negotiates `X25519MLKEM768` | refused |
| 10.6.2, 10.6.3 (preview) | classical only | accepted, with preview names that standard clients cannot use |
| 10.6.4 and newer | negotiates `X25519MLKEM768` | accepted |

From 10.6.2 to 11.0.0.1, a profile with `KEMAlgs` and TLS 1.2 (or
older) on **goes down**, although the change says OK: every service
that uses it refuses connections. From 11.0.0.2 it is allowed, and TLS
1.2 then works only if `KEMAlgs` has `classical`.

| Rule | Severity | Finds |
|---|---|---|
| `core.pqc-no-hybrid` | high | A server or client profile with TLS 1.3 on that cannot negotiate a hybrid group. |
| `core.pqc-tls13-off` | high | A server or client profile with TLS 1.3 off: no post-quantum key exchange is possible. |
| `core.pqc-only` | medium | A profile whose `KEMAlgs` has no `classical`: it refuses every peer without a PQC group, and all of TLS 1.2. |
| `datapower.pqc-profile-down` | high | A TLS profile that is down (from its status; or, on an older snapshot, one that the firmware would take down). |
| `datapower.pqc-preview-names` | medium | Preview names (`mlkem768`, `x448_mlkem768`...) in `KEMAlgs`. |
| `datapower.pqc-firmware` | medium, low | Firmware that cannot choose its PQC groups. |
| `core.pqc-pure-mlkem` | info | `MLKEM768` (or another ML-KEM) without a hybrid group. |
| `datapower.pqc-probe-mismatch` | medium | A port where the probe saw other groups than the configuration predicts. The probe is the truth. |
| `core.pqc-classical-certificate` | info, rising | A certificate with an RSA or EC key, by its NIST IR 8547 dates (final, Table 2): every RSA, EC and EdDSA key, of any size, is deprecated after 2030 and disallowed after 2035. The severity rises as 2030 comes nearer (`[pqc]` in `crypto.conf`). |
| `datapower.pqc-legacy-profile` | medium | An SSL proxy profile: its crypto profiles cannot use PQC. |

The `cnsa` pack (CNSA 2.0: ML-KEM-1024 and ML-DSA-87, for the systems
that must follow it) is off. To turn it on, put an empty list in
`etc/local/crypto.conf`:

    :::ini
    [packs]
    disabled:

The **TLS probe** connects to the ports of the appliances as a peer
would, and records what they accept: the protocol, cipher and group
that a default client negotiates, the certificate chain, and whether
each of TLS 1.0 to 1.3, each hybrid group, `MLKEM768` and the classical
groups alone is accepted. It needs no credential and logs in to
nothing.

    :::bash
    ./mast crypto probe                    # every registered appliance
    ./mast crypto probe -a prod -t gw.example.com:443

* The ports are those of the listeners of the newest inventory (the
front side handlers that use a server profile, the XML management and
the WebGUI), and the XML management and WebGUI ports of the registry.
For those two the port of the registry wins, so that an appliance
behind NAT or a port mapping is reached.
* A port given with `-t` that belongs to no registered target is
probed only in the networks of `[probe] allow` in crypto.conf, or by a
user with `x` on `mast/core/crypto-probe-any-host` (the admin set has
it). Loopback, link-local and multicast addresses (the MAST host, the
metadata of a cloud) need an entry of the list for anyone. Otherwise
the probe would scan ports from MAST, on the network of the appliances.
The probe connects to the address that was checked, so a name cannot
answer another address the second time (DNS rebinding).
* `[probe] allow` covers two things: a `host:port` of `mast crypto
probe -t`, and an `endpoint` target on a loopback, link-local,
multicast or unspecified address. Such an endpoint target is refused
when it is added or its address or port changes, and again when it is
collected (a name can move), unless the list names it
(`127.0.0.1:8443`). Registered targets, and endpoint targets on any
other address, private or public, need no entry.
* The group checks need Python 3.15 (the Python that MAST ships with)
and OpenSSL 3.5. On an older Python, the probe still checks the
protocols and the certificates, and says that the groups were not
checked.
* After probing an appliance, the rules of its newest snapshot run
again. A probe counts for a snapshot if it is at most 8 days older
(`[pqc] probe_max_age_days`).
* The **TLS probe** tab of the Crypto page shows the newest probe of
each appliance; an operator can run it, and an admin can make the
schedule `crypto-probe` (Sundays at 03:00), which probes the targets
that are registered on the day it runs. The **PQC readiness** card
of the Overview shows each appliance at three levels: the firmware
(can it?), the profiles (are they configured?) and the probe (do the
peers get it?).
* Old probe results go with the snapshots (`crypto_snapshots_days` in
`jobs.conf`); the newest result of each port stays.

# Targets and fleets

The targets (the appliances, hosts and ports that MAST works with) and
the fleets (named groups of targets) are in the job database, the
*registry*. An admin manages them with `mast targets` and `mast fleets`
on the MAST server, or in the web UI (the Targets and Fleets pages, and
Admin → Targets). Who sees which of them is in "Permission sets and
groups".

A target has a **kind**, which a plugin gives (`mast plugins kinds`):
a DataPower appliance is a `datapower`. The kind says which settings
(attributes) the target has, and which of its ports MAST connects to
(endpoints). Its kind never changes. Give the attributes as
`-s NAME=VALUE`; one that is not given takes its default:

    :::bash
    ./mast plugins kinds
    ./mast targets add -n dp1 -k datapower -A 10.0.0.1 -s soma_port=5551
    ./mast targets update -n dp1 --clear soma_port --rename dp-one
    ./mast targets show -n dp-one
    ./mast fleets add -n prod -k datapower -p -m dp-one
    ./mast targets list
    ./mast fleets list

The attributes of a `datapower` target are `soma_port`, `web_port`,
`ssh_port` (5550, 9090 and 22 when they are not set), `soma_scheme`,
`soma_uri`, `soma_spec_file` and `retry_interval` (`[global]` of
`appliances.conf` when they are not set). Polling its status is set for
its fleets (see "Monitoring").

A target can have **extensions**: kinds that extend its kind, such as
one that a plugin for an API Connect gateway would add to a DataPower
appliance. It is then of that kind too, with the extra attributes and
endpoints of the extension (`mast targets extend`, `set-extension`,
`unextend`). A fleet holds the targets of one kind: each member is of
that kind, or has an extension of it.

Commands run only on registered targets and fleets, of a kind that the
command accepts; anything else is refused before the job is queued. A
job records each target that it acts on, with its revision, so that two
jobs for one target wait for each other. A fleet becomes its targets
when the job is queued. If a target is removed or its configuration
changes (`mast targets show` gives its revision) before the job starts,
the job fails without sending anything; queue it again.

## Adding a target with the wizard

**Targets → Add a target** in the web UI adds a target, then leads
through what MAST needs to fully work with it, one step at a time:

1. **The target**: its name, kind, address and the settings of its
   kind.
2. **Check its identity**: MAST connects to each endpoint without a
   credential and shows its SSH host key or TLS certificate. Compare it
   with what the target shows on its console, then pin it (see
   "Checking who the target is").
3. **Choose its credential**: bind a stored credential to it, or store
   a new one. One for collecting is enough for the rest.
4. **Test the login**: the credential test of its kind.
5. **Prepare it**: what its kind installs once, with a login that may
   change it and that is not stored. For a Linux host: the root helper
   (`mast linux install-helper`). Commands that change a host need it.
6. **Put it in a fleet**: an existing one of its kind, or a new one.
7. **Monitor its status**: poll the fleet (see "Monitoring").
8. **Collect its index**: a schedule `index-FLEET` of the fleet.
9. **Crypto inventory**: the schedule `crypto-inventory-CREDENTIAL` of
   the Crypto page reads it each day; its TLS ports can be added as
   endpoint targets (`NAME-tls-PORT`).
10. **Back it up**: a schedule `backup-FLEET` of the fleet, for Linux
    hosts (`mast linux backup`, the paths of `backup_paths`) and
    DataPower appliances (`normal-backup` of every domain). The backups
    stay with their jobs, in `var/backups/jobs/JOB`.
11. **Who can see it**: the groups that see and read it. A target in a
    new fleet may be hidden from users whose rules name fleets.
12. **Review and run**: what is done and what is left, and the first
    status poll, index and crypto inventory, run now.

The schedules of the index and of the backups are for the whole fleet:
they read or back up every target of the fleet, not only the new one,
and each target added to it later. The wizard names the targets that a
schedule covers before you make it. A backup job backs up its targets
one after the other, and two jobs never act on one target at once. A
schedule of a fleet logs in to each member with its stored credential,
and MAST refuses the whole job if one member is not bound to it, or is
not checked: bind the credential of the fleet to a new member (Choose
its credential), or bind it to the fleet. Until then the wizard shows
the step as left, with the reason.

Each step is saved when you do it. A step that a schedule of its fleet
already does shows by which, so a second target of a fleet takes only
its first steps. Stop at any time: the page of the target says which
steps are left, with a link back to the wizard. Each step needs the
permission of what it does (adding a schedule, setting the polling of a
fleet, pinning); a step that you may not do says so, and the others
still work.

## Restoring a backup of a target

MAST keeps a list of the backups that its backup commands take
(`datapower.normal-backup`, `linux.backup`), from a schedule, the
command line or Run. The **Backups** tab of the page of a target lists
them, the newest first: when it was taken, what it holds (the domains
of a DataPower backup, the paths of a Linux one), its size and its job.

* **Download** gets the file.
* **Restore** opens Run with the restore command of the kind
(`datapower.restore-normal-backup`, `linux.restore`), the target, and
the backup chosen on the server: nothing to download and upload again.
Check the values before it runs. A DataPower backup fills in its
domains, and they are restored in one request: a backup of
`all-domains` (as the wizard takes) restores every domain that the
backup has, which MAST reads from the backup (its `export.xml`). Remove
domains from the list to restore only some. `--dry-run` shows what a
DataPower restore would change without changing it. "Upload a file instead" restores another file.
A backup of `all-domains` includes `default`: its users, network and
system settings, and the job says so. MAST restores a backup only to its
own target. To restore it to another target, or to more targets, run it
once: MAST refuses, and shows "Restore this backup to other targets".
Tick it and run it again (in the API, `"restore_elsewhere": true` in the
body of `POST /api/v1/jobs`). The audit trail records that.
* **Back up now** runs the backup task of the kind on this target.

A finished backup job lists its backups on its Files tab, with Restore
too.

A backup can hold secrets, so you see one only if you may run the
command that took it on that target; Restore shows only if you may run
the restore command there as well (the Permissions tab shows who may).
MAST deletes no backup: one of a job of Run (in
`var/backups/jobs/JOB`) stays when `[retention]` of `jobs.conf` deletes
the job, and one of a schedule or of the command line stays in
`var/backups`. Delete those that you no longer need, as they hold
secrets; a deleted file leaves the list. Backups
taken before MAST kept this list are not in it: restore them with the
command and `--file-in PATH`.

## Checking who the target is

Before MAST sends a password, it checks that it talks to the target
and not to someone in between. Each endpoint of a target has a trust
(`mast targets show`). For a TLS endpoint (`soma`, the XML management
interface of a DataPower appliance):

* `ca` (the default): the certificate must be signed by an authority
that MAST trusts and be for the address of the target. That is the
trust store of the system, or the authorities of a PEM file
(`mast targets trust -n NAME -e soma --ca-bundle-file FILE`).
* `pin`: the certificate must be the one that was pinned. This is for
the self-signed certificates that DataPower appliances often have.
* `none`: nothing is checked. Stored credentials are never sent this
way (`mast targets trust -n NAME -e soma -m none`).

Pin the endpoints of a target with one command. MAST connects without
a credential, shows each certificate (subject, issuer, validity,
SHA-256) and SSH host key (type, fingerprint), and asks before it pins
it:

    :::bash
    ./mast targets pin -n dp1                    # every endpoint
    ./mast targets pin -n dp1 -e soma -f 3E:6E:D2:...  # a SHA-256 you checked
    ./mast targets pin -n dp1 -e ssh -f SHA256:IhWD...
    ./mast targets unpin -n dp1 -e ssh

Compare what it shows with the target itself (its console, or a
colleague who can see it) before you confirm. With `-f` it pins the
fingerprint that you give and does not connect. In the web UI, the
**Trust** button of Admin → Targets does the same.

An endpoint that shows another certificate or host key than the
pinned one gets nothing: the job fails with "The certificate of NAME
changed (expected ..., got ...). An admin must check it and pin
again.", before any request is sent. `mast targets list` and
Admin → Targets mark it CHANGED until an admin pins it again.

When the address of a target or the port of a pinned endpoint changes,
the pin is no longer known to be right: the endpoint is marked REVIEW,
and MAST does not connect to it at all until an admin reviews it.
`mast targets review -n NAME -e ENDPOINT` connects, shows what the
endpoint has now and keeps the pin if it is the pinned one; otherwise
check the new one and pin it.

`--no-check-hostname` (`-n`) turns off every check of the certificate,
not only of its name, for an endpoint that is not pinned. A pinned
certificate is checked anyway.

The SSH host key: an SSH endpoint with a pinned host key accepts only
that key, before the login. Without a pin, MAST accepts any host key
with a warning (or none, with `auto_add_keys = false` in `ssh.conf`),
and never with a stored credential.

`mast targets import` moves `hosts.conf`, `environments.conf` and
the sections of `appliances.conf` for single appliances of MAST 3.15.2
into the registry once, as targets and fleets of the kind `datapower`;
`mast targets export` writes them back for a return to an older MAST.
Back up the database (see "Backups") to keep the registry.

## DataPower appliances

MAST has a SOMA spec file for each of these DataPower versions. We tested
each one with a running DataPower (list users, read the file store, make a
normal backup):

| Version | Release type | Spec file |
|---|---|---|
| 10.5.0.23 | LTS | `etc/v10.5.0.23-C.xml` |
| 10.6.0.11 | LTS | `etc/v10.6.0.11-C.xml` |
| 10.6.6.0 | CD | `etc/v10.6.6.0-C.xml` |
| 11.0.0.3 | LTS | `etc/v11.0.0.3-C.xml` |

The default, `etc/v11.0.0.3-C.xml`, worked with all four. To use another
file for one appliance, set its attribute: `mast targets update -n NAME -s
soma_spec_file=etc/v10.6.0.11-C.xml`.

A DataPower appliance is a target of the kind `datapower`. MAST uses its
XML management interface (SOMA, port 5550), and SSH for `mast datapower
ssh` and the Terminal page. The [Getting Started
Guide](./getting-started.html) adds appliances, users and domains step by
step. The [CLI Reference](./CLIReference.html#mast-datapower) lists every
command with its group. These are the groups:

| Group | For example |
|---|---|
| Backups and checkpoints | `normal-backup`, `secure-backup`, `restore-normal-backup`, `set-checkpoint`, `rollback-checkpoint` |
| Deployment | `predeploy`, `deploy`, `postdeploy`, `add-password-map-alias` |
| Services and objects | `import`, `export`, `list-probes`, `list-objects`, `get-config`, `object-audit` |
| Domains | `list-domains`, `add-domain`, `quiesce-domain`, `restart-domain` |
| The appliance | `save`, `quiesce-appliance`, `reload-appliance`, `reboot-appliance`, `firmware-upgrade` |
| Files | `get-file`, `set-file`, `copy-file`, `copy-directory`, `get-filestore`, `clean-up` |
| Users and groups | `list-users`, `add-user`, `change-password`, `list-groups`, `add-rbm-fallback` |
| Network | `get-network`, `tcp-connection-test`, `add-static-route`, `add-host-alias`, `add-secondary-address` |
| Caches | `flush-dns-cache`, `flush-document-cache`, `flush-stylesheet-cache` |
| Logs and support | `get-status`, `fetch-logs`, `generate-error-report`, `get-pmr-info` |

### Deploy a configuration

A deployment has three steps. Try the import first with `--dry-run`, and
with `--no-quiesce-domain`: without it, also a dry run quiesces the
domain, which stops its traffic for a time:

    :::bash
    ./mast datapower deploy -a qa --credential dp-deploy -D shop \
        -f shop.zip --dry-run --no-quiesce-domain
    ./mast datapower predeploy -a qa --credential dp-deploy -D shop \
        -C "shop 1.4"
    ./mast datapower deploy -a qa --credential dp-deploy -D shop -f shop.zip
    ./mast datapower postdeploy -a qa --credential dp-deploy -D shop

1. `predeploy` takes normal backups and sets a checkpoint in the domain
and in `default`. With `-d` it also takes a secure backup.
2. `deploy` takes one appliance at a time. It quiesces the domain,
imports the file (with a deployment policy, if you give `-d`), unquiesces
the domain, and compares the running configuration with the saved one. It
does not save.
3. `postdeploy` saves the configuration. If you leave it out, a reload of
the appliance goes back to the configuration before the deployment.

To go back, use `rollback-checkpoint`, or `restore-normal-backup` with a
backup of `predeploy`. Backups use temporary space of the appliance: look
at it first (`get-temporary-filesystem`), because an appliance that runs
out of space can reload.

## Linux hosts

A Linux host is a target of the kind `linux`. MAST logs in over SSH,
with a password or a stored SSH key, and runs only fixed operations
(`cat /etc/os-release`, `uname -r`, `cat /proc/uptime`, `/proc/loadavg`
and `/proc/meminfo`, and for its network `ip addr`, `ip route` and
`/proc/net`): nothing that changes the host, and no sudo. A command
that changes the host, or reads what only root may read, goes through
the root helper of MAST (below).

    :::bash
    ./mast targets add -n web1 -k linux -A web1.example.com -s ssh_port=22
    ./mast targets pin -n web1 -e ssh          # after you compare the key
    ./mast credentials add -n web-key -u ops -t ssh-key \
        --key-file ~/.ssh/mast_ops -p collect -b web1
    ./mast groups grant -n web-readers -s mast-viewer --provider linux
    ./mast groups add-member -n web-readers -u alice
    ./mast linux get-status -a web1 --credential web-key
    ./mast credentials test -n web-key -a web1

The user also needs `x` on the credential (`mast/credentials/web-key`).
A stored credential is sent only to a host whose SSH host key is pinned.
A key reaches the command only in the memory of the worker: it is never
a parameter of the job, so it is not in the database even encrypted
with the job. `connect_timeout` and `command_timeout` (seconds) are
attributes of the target.

### The crypto inventory of an endpoint

An `endpoint` target (a TCP or TLS port of no plugin: `mast targets
add -n web-tls -k endpoint -A web.example.com -s port=443`) is read by
core itself, with `mast crypto collect-endpoint`, as a TLS client: it
needs no credential. Its snapshot has the listener, its TLS server with
the protocols (TLS 1.0 to 1.3) and the key-exchange groups (the hybrid
PQC groups and the classical ones) that the port accepts, each offered
on its own, and each certificate that the port sends. The cipher
suites are not collected. The posture rules then run, so an expired
certificate, an old protocol or no hybrid PQC group is a finding at
once, and the probe of the port is kept as `mast crypto probe` keeps
it. A port that does not answer, or that speaks no TLS, is a snapshot
that failed, with the reason. The group checks need Python 3.15.

    :::bash
    ./mast crypto inventory -a web-tls      # no credential
    ./mast crypto collect-endpoint -a web-tls

`mast targets add-endpoints -f hosts.txt` adds an endpoint target for
each `host:port` line of a text or CSV file (up to 1000; `host,port` with
a header works too; `#` starts a comment), each named `host:port`. It checks
every line first and adds nothing if one is bad. The rules of `[probe]
allow` in `crypto.conf` apply as they do to `mast targets add`: a
loopback, link-local, multicast or unspecified address is refused unless
`allow` names it. `-d` only checks the file.

On the Crypto page, **Run the inventory** offers an endpoint **Read it
(needs no credential)**. Run every day, the endpoints that you chose
have a schedule of their own, `crypto-endpoint-inventory`, which runs
`mast crypto collect-endpoint` (a schedule of the inventory needs a
stored credential). With every endpoint chosen, it names none, and so
reads each endpoint target of the day, one added later too; with some,
it names those. `mast crypto collect-endpoint` with no `-a` reads every
endpoint target that the user (or the run-as of the schedule) may run it
on, and says how many it left out. An inventory with `--credential`
and no `-a` reads only the targets of the credential, not the
endpoints.

### The crypto inventory of a Linux host

`mast crypto inventory` reads a Linux host with `mast linux
collect-crypto`: the certificates, CA bundles and private key files of
its **certificate sources**, the attribute `cert_sources` (one absolute
path per line: a directory, whose files are read, or one file). A
source must be under a permitted root (`cert_roots`, one per line; the
default is `/etc/ssl`, `/etc/pki`, `/etc/letsencrypt`, `/etc/nginx`,
`/etc/httpd`, `/etc/apache2` and `/usr/local/share/ca-certificates`);
any other is a problem of the snapshot, which is then partial.

    :::bash
    ./mast targets update -n web1 \
        -s cert_sources=$'/etc/ssl/certs\n/etc/nginx/tls'
    ./mast crypto inventory -a web1 --credential web-key

* A file that is a link is read only if its real path is under a
permitted root, or in a trust store (`/usr/share/ca-certificates`,
`/usr/local/share/ca-certificates`, `/etc/ssl`, `/etc/pki`,
`/usr/share/pki`, `/etc/ca-certificates`), where the links of
`/etc/ssl/certs` point. A link to anywhere else is a problem of the
snapshot, and is not read. The host needs GNU `find` and a
`realpath` (BusyBox has one); MAST sends two commands for each source (it lists the files,
then reads 200 at a time), not some for each file.
* Only certificates leave the host. They are extracted there with
`openssl` (which must be installed; without it, the snapshot is partial
and only the key files are known). A file with several certificates is
a trust store.
* A private key is never read by MAST: `grep -q` says only whether a
file holds one. A key file is known by its path, owner, group, mode and
size, and whether the user that MAST logs in as can read it; a file
that this user cannot read is taken for a key by its name (`.key`). Its
algorithm and size are not collected, unless the same file holds its
certificate.
* The rule `linux.key-file-exposed` (high) finds a key file that every
user can read or write, or that the user of MAST can read: MAST needs
the certificates only, so give it a user that cannot read the keys.
* `tls_endpoints` names the TLS ports to read, one per line: `host:port`
(`[address]:port` for IPv6), or a port of the host's own address, then
the SNI name if the server needs one (`443 shop.example.com`). MAST
connects to each from the MAST host, as a client (no operation runs on
the host for it), and keeps the certificate that it presents: one of
the certificates of the sources if the fingerprint is the same, else
the certificate as seen. Its protocols, ciphers and groups are not
collected here; `mast crypto probe` probes these ports, with their SNI
names. An endpoint that cannot be reached is down, and the snapshot is
partial.
* The operations are fixed (`find`, `openssl`, `grep -q`, `test -r`),
each on one quoted path under a permitted root. Symbolic links are
followed (`/etc/ssl/certs` is mostly links), but what comes back is
still only certificates, or a yes or a no.

### The root helper

MAST never runs a shell command as root on a Linux host. It runs one
script, `/usr/local/libexec/mast-helper`, through a sudoers rule that
lets the user of MAST run that script and nothing else. The script has
a fixed table of operations (read a file, add a user, restart a
service, add a route), checks every argument, and refuses what is not
in its table. `mast linux install-helper` puts it on a host, with the
password of a user that may already use sudo (or of root):

    :::bash
    ./mast linux install-helper -a web1 -c admin:PASSWORD --user ops
    ./mast linux check-credentials -a web1 --credential web-key

The script, `/etc/mast-helper.conf` and `/etc/sudoers.d/mast-helper`
are owned by root and only root can write them. The helper works on
Alpine (BusyBox and OpenRC), on Debian and Ubuntu, and on RHEL and its
rebuilds such as Rocky.

The SSH credential of the user of MAST can run the helper. Treat it as
a root credential for every host where the helper is installed.

**The version of the helper.** Each host keeps the copy of the helper
that it got at install time. `check-credentials` reads its version and
its users without sudo, and says one of these:

* `installed (N)`: the version that this MAST ships.
* `update available (N < M)`: an older helper that MAST still uses. Each
job that uses it says so once.
* `outdated (N, needs M)`: a helper that this MAST no longer uses,
because it is unsafe or does not fit. Every command that needs the
helper fails on that host, reads too, until you install it again.

The host index has two rules for them, `linux.helper-outdated` (high)
and `linux.helper-update` (low), so the Overview lists the hosts that
need `install-helper`. To update every host of a fleet in one step:

    :::bash
    ./mast linux install-helper -a web -c admin:PASSWORD --user ops

The table shows the version that each host had (`was`) and has now.

#### Where the helper acts as root

The helper acts as root only in a
directory that only root can change: root owns it and every directory
above it, and no group and no other user can write them. A link on the
way is followed only if it is in such a directory. This matters because
a local user can put a link in a directory that they can write, at any
time, and a write or `chown` of root through that link would reach any
file of the host.

In a directory that a user or a group can change, the helper does the
work as a user, never as root:

* the owner that you give (`--owner`), if that user may write the
directory;
* else the user who owns the directory.

The file then belongs to that user, and a link reaches only what that
user can reach. Otherwise the helper refuses, and says why and what to
change. For example, `/var/www/html` is often `root:www-data 2775`:

| You run | The helper |
|---|---|
| `set-file -p /var/www/html/index.html --owner www-data` | writes it as `www-data` |
| `set-file -p /var/www/html/index.html` | refuses: name an owner who may write there, or `chmod g-w /var/www/html` |
| `set-file -p /var/www/html/app.conf --owner root` | refuses: a file of root does not go in a directory that a group can change |
| `set-file -p /home/app/notes.txt` | writes it as `app`, who owns `/home/app` |

The same rule applies to `set-file`, `copy-file`, `create-dir`,
`del-file`, `deploy`, `restore` and the SSH keys of a user (which the
helper changes as that user). `deploy` checks every file of the bundle
before it writes the first one, and names every file that it refuses.
`restore` does not write into a directory that a user other than root
can change. To see what the helper would do, without a change:

    :::bash
    ./mast linux check-paths -a web --credential web-key \
        -p /etc/nginx/nginx.conf -p /var/www/html/index.html:www-data

It prints `as root`, `as USER` or `refused` and why, for each path.

**The deny list.** No operation reads or writes a path of the deny list,
after its links are followed (`realpath`), so `../` and a link to
`/etc/shadow` are refused too. The list is the helper's own (the
shadow files, the SSH host keys, the sudoers files, `/proc`, `/sys`
and `/dev`, the files of the helper, and the `authorized_keys` of the
user of MAST) with the `deny` lines of `/etc/mast-helper.conf` on the
host and the `file_deny` attribute of the target (by default `/root`,
private keys under `/home` and the TLS private key folders). `get-file` also refuses a file that holds a private key.
There is no allow list: any other path can be read and changed by a
user that has the command.

**Who may change what.** The commands of the plugin are under
`mast/linux/`. Their access decides the role: `mast-viewer` reads
(status, lists, the index) but no file or log, `mast-operator` adds
the commands that read files and logs, and those that change the host,
and `mast-privileged` has the shell, the install of the helper and the
rotation of the login key. The plugin also gives templates (`mast
permissions templates`) for a part of the operator role:
`linux-files` (the file commands), `linux-accounts` (users, groups and
SSH keys), `linux-packages` (packages and services) and `linux-network`
(addresses, routes, hosts entries and the firewall). Copy one into a set
of your own for a team (`mast permissions add -n NAME --template
linux-files --fleet web`). A change stops at the first host that fails,
and the hosts after it are not attempted, as on DataPower.

The file, account and package commands are equal to root on the host,
whatever the helper does. A user with them can write a
file that root runs (in `/etc/cron.d`, a systemd unit, a profile
script), install a package whose scripts run as root, or set the
password or the key of an account that can become root. Give them only
to people who may be root on those hosts. The guards of the helper
stop mistakes and show attempts in the audit trail; they do not stop a
determined user.

#### Privileged accounts

The helper does not grant access to a
privileged account. These operations refuse it: set a password, unlock,
add an SSH key, set the shell, add to a group, and add a user in a
privileged primary group. A privileged account is one of these:

* uid 0;
* the user of MAST;
* a member of a privileged group: `root`, `wheel`, `sudo`, `admin`,
`adm`, `shadow`, `disk`, `docker`, `lxd`, `libvirt`, `kvm`, a group that
a rule of sudoers names (`%group`), or a `privileged_group NAME` line of
`/etc/mast-helper.conf`;
* a user that sudo lets run commands.

Adding a privileged group to a user is refused in the same way. To let
MAST grant access to privileged accounts on a host (for example, to
rotate the root password of a fleet), root on that host adds this line
to `/etc/mast-helper.conf`:

    allow_privileged_accounts yes

MAST cannot set it: only root on the host can. Removing access always
works (lock, delete, expire the password, remove a key, remove from a
group), so you can offboard an admin without it. Removing access from
uid 0 or the user of MAST is always refused, so that MAST does not lose
the host, with one exception: a key can come off root
(`keys-del root ...`), because an admin who leaves often has a key there
and MAST does not log in as root. The keys of the user of MAST are on
the deny list, so the key commands never touch them: only
`rotate-login-key` (below) changes them.
`del-authorized-key` does not use the `file_deny` of the target, whose
default list has `/root`: that list is for the file commands. The
helper's own list and the `deny` lines of `/etc/mast-helper.conf` still
apply. A user with uid 0, a user in a group with gid 0, and a home on the deny
list are always refused too.

#### The login key of MAST

`rotate-login-key` gives a stored SSH key credential a new key on every
host that it is bound to, so nobody needs to change the key of the user
of MAST by hand on each host:

    :::bash
    ./mast linux rotate-login-key -a web --credential web-key

* MAST makes the new key (Ed25519). The command takes no key from a
person, so nobody can add a key of their own to the user of MAST and
then run the root helper without MAST.
* Give every host that the credential is bound to (`mast credentials
show`). Else the command stops before it changes anything: the hosts
that you left out would lose the credential.
* On each host, the helper adds the new key to the user of MAST, and
MAST logs in with it. If a host fails, the new key comes off the hosts
that got it, the credential does not change, and the job fails. If the
job is cancelled in this step, the new key comes off first, then the job
stops.
* Then the credential gets the new key (`credential.replace` in the
audit trail), and the old key comes off each host. A cancel does not
stop this step. A host where the old key could not come off keeps it,
and its row says so. The next run removes it there, and also any key
of an earlier run that is still there (its comment is
`mast-login-key:NAME`).
* If another stored credential has the same key, give
`--keep-old-key`, then rotate the other credential: its run removes
the old key.
* The helper never removes the key that MAST logs in with (it refuses
`self-keys-del` unless that key stays), and acts only on the user that
runs sudo. A `deny` line in `/etc/mast-helper.conf` for the
`authorized_keys` of the user of MAST stops the rotation on that host.
* It needs the command (the role `mast-privileged`, or the template
`linux-accounts`) and the right to
replace the credential (`core.replace-credential`, `w` on
`mast/credentials/NAME`). A credential for collecting can rotate
its own key too: this command changes nothing else on the hosts.

### Changing a Linux host

    :::bash
    ./mast linux list-users -a web1 --credential web-key
    ./mast linux add-user -a web --credential web-key -u deploy \
        -s /bin/bash
    ./mast linux add-authorized-key -a web --credential web-key -u deploy \
        -k "$(cat ~/.ssh/deploy.pub)"
    ./mast linux restart-service -a web --credential web-key -s nginx
    ./mast linux find-package -q 'openssl<3.0.13'
    ./mast linux update-package -a web1 --credential web-key -p openssl
    ./mast linux backup -a web1 --credential web-key -p /etc/nginx

* **Users and groups.** A password is sent to the helper on its input,
never on a command line. The helper refuses to grant access to a
privileged account (see "Privileged accounts" above). It refuses to
remove access from a user with uid 0 or the user of MAST (but a key can
come off root), and to change the shell of the user of MAST.
* **Services and power.** Stopping or disabling SSH is refused.
`reboot` and `shutdown` return before the host goes down.
* **Packages.** apt, dnf or apk. `list-updates` reads what is pending,
`apply-updates` installs it (`--security-only` where the distribution
marks security updates). Removing a package that MAST needs (the SSH
server, sudo, the shell of the helper) is refused.
* **Files.** `get-file`, `set-file` (an upload), `copy-file`,
`del-file`, `create-dir` and the listings, on any path but those of the
deny list. A write goes to a temporary file that is then moved in
place, with the owner and mode that you give. In a directory that a
user or a group can change, the helper writes as a user, or refuses
(see "Where the helper acts as root" above).
* **Backups.** `backup` writes a gzip tar of `backup_paths` (or
`--path`) to `var/backups`, with a manifest of the SHA-256 of
each file. It holds what root can read, so keep it as a secret.
`restore` checks the manifest, refuses links and refuses a backup of
another host unless `--force`. `predeploy`, `deploy` and `postdeploy`
take a bundle (a tar with `mast-deploy.json`) as on DataPower. A backup
goes through a temporary file in `tmp` of the MAST home, in parts, not
through memory. It stops with an error, and leaves no file, when its
files unpack to more than `max_backup_bytes` of `[backups]` in
`linux.conf` (10 GiB): `mast config set -f linux -s backups -o
max_backup_bytes -v BYTES`. What the host sends is stopped too, at that
limit plus a tenth and 64 MiB (the headers of the tar), so a large or
hostile host cannot fill the disk of MAST. A restore checks the same
limit.

Each change collects again the part of the host index that it touched
(below), so the index does not wait for the next schedule.

### The host index

`mast linux collect-index` reads the users (with the state of each
password, never a hash, and the fingerprints of their SSH keys), the
groups, the packages, the services, the firewall and the listening
ports of each host, and keeps them as a snapshot in the plugin's own
tables. Schedule it as the crypto inventory:

    :::bash
    ./mast schedules add -n index-daily -c linux.collect-index \
        -t "0 3 * * *" -s 'targets=["web"]' -s credential=web-key

Without the root helper the snapshot is partial: the users and groups
are there, without their passwords, and the rest is missing. The searches read the newest snapshot of each
host that you may see, say how old it is, and log in to no host:

* `find-user`, `find-group`, `find-package` (with a version test:
`openssl<3.0.13`, `curl>=8`), `find-service` (`--state failed`) and
`find-port`, which says where a port listens and what the firewall
does with it.
* `index-changes`: what changed on each host between its two newest
snapshots, or since a date (`--since 2026-11-30`).
* `compare-hosts -b web1 -a web`: how each host of a fleet differs from
one host taken as the baseline.
* `check-index`: the findings of the rules of the index.

| Rule | Severity | Finds |
|---|---|---|
| `linux.uid-zero` | high | A user other than root with uid 0 |
| `linux.empty-password` | high | A user with an empty password |
| `linux.expired-password` | medium | A user who can log in, whose password expired |
| `linux.failed-service` | medium | A service enabled at boot that failed |
| `linux.unexpected-admin` | medium | A user in sudo, wheel or admin who is in no group of `admin_groups` (off while it is empty) |
| `linux.pinned-drift` | medium | A package of `pinned_packages` at another version on another host of the fleet |
| `linux.no-firewall` | medium | No firewall on, or a policy that accepts incoming traffic |
| `linux.helper-outdated` | high | A root helper older than the oldest that MAST uses: run `install-helper` |
| `linux.helper-update` | low | A root helper older than the one that MAST ships |
| `linux.open-port` | low | A port that listens on an address other than loopback and that the firewall lets in from anywhere (the SSH port of the host is left out) |

The **Linux hosts** page of the web UI runs the same searches. Its
**Run a command** button runs a command on the hosts of the result: find
the hosts with an old package and update it there. Each search shows every row
before you search. The same views are on the page of each host (its
**Linux** view) and of each fleet. Snapshots are kept 90 days (`[retention] linux_index_days`
of `jobs.conf`), and the newest of each host stays.

### The network and the firewall of a Linux host

`add-address`, `del-address`, `add-route` and `del-route` change the
host now and in the configuration of its network stack (NetworkManager,
netplan, systemd-networkd or ifupdown), so the change survives a boot.
A change that could cut MAST off waits to be confirmed: the helper
undoes it after `confirm_seconds` (60 by default) unless MAST logs in
again over a new connection and confirms it. When the new connection
fails, the host goes back to what it was, and the command fails. If the
host restarts or loses its power during the wait, the change is undone
when it has started again (`mast-helper-undo.service`, or
`/etc/local.d/mast-helper-undo.start` with OpenRC):

    :::bash
    ./mast linux add-address -a web1 --credential web-key -i eth1 \
        -A 10.20.0.5/24
    ./mast linux allow-port -a web --credential web-key -P 443

The helper refuses to remove the route or the address that MAST came
in by, and to stop the SSH service. `list-hosts-entries`, `add-hosts-entry` and `del-hosts-entry`
edit `/etc/hosts`; `flush-dns-cache` empties the cache of
systemd-resolved or nscd where there is one.
`tcp-connection-test` and `check-connectivity` test from the host.

The firewall is read for firewalld, ufw, nftables and iptables, and
changed for the first three. With nftables MAST keeps its own table
(`inet mast`, in `/etc/nftables.d/mast.nft`), and refuses a change when
another table filters incoming traffic, as two tables would both have
to let a packet in. `enable-firewall` always lets in the SSH port that
MAST uses, and `del-firewall-rule` refuses to remove it. An iptables
host is read only.

# Stored credentials

An admin can store a user name with a password, or with an SSH private
key, once, and operators then run jobs with it by name: they never see
the secret.
Manage them with `mast credentials` on the MAST server, or in the web UI
under Admin → Credentials. Both need an admin.

    :::bash
    ./mast credentials add -n collector -u mastread -p collect -b prod
    ./mast credentials test -n collector -a dp1
    ./mast credentials list
    ./mast datapower list-domains -a prod --credential collector

* `add` asks for the password twice; `--password-stdin` reads it from
the first line of standard input, for scripts. The password is never an
option, and no command, page or answer of the API shows it again.
* `-t ssh-key --key-file FILE` stores a private key (an OpenSSH or PEM
file) in place of a password; its passphrase, if it has one, is asked
for. The key is checked when it is stored and never shown again. The
type of a credential never changes.
* `-b` binds the credential to a target or a fleet (give it once for
each). A job can use it only on **registered** targets that it is bound
to, directly or through a fleet. A hostname that is not in the registry
is refused, so that nobody can send it to a host of their own. A
credential can be bound only to targets whose kind takes its type
(`mast plugins kinds`): a DataPower appliance takes passwords. A target
can also be set to take fewer types than its kind, as it is configured
now: once a host takes only SSH keys,
`mast targets update -n NAME --credential-type ssh-key` makes MAST
refuse a password credential on it (its bindings stay), and
`--any-credential-type` undoes that.
* The purpose `collect` is for a DataPower user that may only read: it
is used only by commands whose effect is `read` (the command dialog
and `--help` say that it only reads). Some of these read secrets:
`get-file` can download the files in `cert:`, and `normal-backup` and
`export` the configuration. Bind a `collect` credential only to the
appliances whose files and configuration its users may read. The
purpose `change` is for any command. Both need `x` on the credential
(`mast/credentials/NAME`), so give that only to those who may change the
targets with it.
* A stored credential is sent only to a target whose certificate is
checked (`ca` or `pin`, see "Checking who the target is"): not with
`--no-check-hostname`, not to an endpoint with the trust `none` or a pin
that must be reviewed, not over plain `http`, and over SSH only to a
pinned host key. To use one with a self-signed appliance, pin it first.
* `test` runs the test of the kind of the target with the credential,
through the job queue. For DataPower that is
`mast datapower check-credentials`: it reads the firmware version, and
asks the appliance to
ping itself, an action that changes nothing, to find out whether the
user can change the appliance. For Linux it is
`mast linux check-credentials`: it logs in, and reads who the user is,
running no sudo. The user can change the host if it is root, is in a
group whose members can become root (wheel, sudo, admin, docker, lxd,
incus-admin, disk) or can write /etc/passwd, /etc/shadow or
/etc/sudoers. A sudo rule for that user alone, in a file it cannot
read, is not seen. A `collect` credential that can is
reported with a warning. A DataPower user that an admin just made must
change its password once before DataPower gives it any data.
* `replace` gives a new secret of its type (and user name), `rebind` new
bindings, `update` a new description or purpose, `delete` removes it.
* `uses -n NAME` lists the jobs that used it, and `audit` every change
that an admin made. Neither has a secret in it.

In the web UI, the target bar of the command dialog offers the stored
credentials that can be used on all of its targets. With one chosen,
the form sends its name and no password.

The passwords are encrypted in the job database with the keys in
`etc/local/credentials.key` (`[credentials] key_file` in `jobs.conf`),
which MAST makes the first time it is needed. On Linux and macOS, the
file and its folder must be readable only by the account that runs MAST:
MAST makes the folder private when it makes the key, and refuses the
credential store if the group or others can read either of them, with
the `chmod` that fixes it. `./mast credentials rotate-key` makes a new
key, encrypts every credential again with it, and drops the keys older
than the one before it.

Keep a copy of `credentials.key` with your backups, but not in the same
place as the backup of the database: whoever has both has the
passwords. Without the key file, the stored passwords cannot be read;
store them again.

What this protects against, and what it does not, is in "What MAST
protects" below.

## A DataPower user that may only read

A `collect` credential should be for a DataPower user that cannot change
anything, so that a mistake or a stolen credential cannot change an
appliance either. On DataPower, that is a user group whose only access
policy is `*/*/*?Access=r` (read everything, in every domain), and a
user in that group. It needs no other policy: with only this one, every
command that only reads works, including the status of the appliance,
the configuration, the file stores and the content of files, and
DataPower answers every change with "Authorization failure". This was
tested on DataPower 11.0.0.3.

With MAST, as an admin, with a credential that may change the
appliances (`--credential admin-cred` here, or `-c`):

    :::bash
    ./mast datapower add-group -a prod --credential admin-cred \
        -N mast-read -A '*/*/*?Access=r' -s
    ./mast datapower add-user -a prod --credential admin-cred \
        -u mastread -p 'A-long-password' -g mast-read -S -s
    ./mast credentials add -n collector -u mastread -p collect -b prod
    ./mast credentials test -n collector -a prod-dp1

`-S` spares the user the change of password at the first login, which
DataPower otherwise asks for before it gives the user any data. `-s`
saves the configuration. `test` should say `works: yes` and
`can change: no`. Give the same password to `mast credentials add` when
it asks.

# The web GUI

The web GUI listens on `127.0.0.1:5000` by default, so only the MAST
server can reach it. Set `host` and `port` in the `[server]` section
of `etc/local/server.conf` to change that.

Without TLS (`secure = false`), the host must be `127.0.0.1` or `::1`:
`mast web` and `mastd` refuse to serve the web GUI without TLS on an
address that other hosts can reach, and say why.

The web UI is at `/`. It has these pages, each for the users whose
permission sets allow what it needs (in parentheses, the first seeded
group that does):

* **Overview**, the first page after the login: what needs a look. The
health of the targets, those that need attention, the jobs that run or
failed, and the certificates that expire within 30 days. Each part is
there only if you may see what it is made of.
* **Targets** (viewer): each target that you may see, with its health and
why, its values and the last hour, its crypto posture, its fleets and its
last collection. Each target has a page with its facts, its charts (from
an hour to 400 days) and what its plugin adds. See "Monitoring".
* **Fleets** (viewer): one fleet as a whole. The health of its members,
each metric over them, their network, and their crypto posture.
* **Linux hosts** and **DataPower appliances**, if their plugin is
installed: the views of the plugin for every target (see "The views of the
plugins").
* **Crypto** (viewer): the crypto inventory and its posture (see "The
posture rules"), in four views. **Overview**: the score and the
findings of each appliance, the certificate that expires first, the
date of its last snapshot, and a chart of the certificates that expire
in the next 12 months. An operator can run the inventory now with a
stored credential for collecting (it opens the job), and an admin can
make it run every day. A daily schedule holds no list of targets: each
day it reads the targets that its credential is bound to then, but not
those that you chose to read with another credential or not at all
(`mast crypto inventory --exclude`), so a target that you register and
bind later is read without changing the schedule. **Inventory**: the certificates, keys,
identities and trust stores, TLS profiles, password aliases and files
of the newest snapshots, to filter. An asset opens to show its role and
state, its certificate, its key, what its TLS profile can negotiate
(protocols, key-exchange groups, cipher suites), the facts that could
not be known, what it uses, what uses it, its findings, its
configuration (without secrets), and for a certificate what breaks if
it expires.
**Findings**: grouped by rule, with filters, and the exceptions; an
admin adds an exception from a finding. **History**: the snapshots of
an appliance, and what changed between two of them (objects added,
removed and changed, findings opened and closed).
* **Jobs** (viewer): every job, newest first, with filters (status,
mine, command, appliance), and the workers. A job shows its
parameters (secrets as `********`), its progress as it runs, its
result as a table that can be sorted and filtered, its child jobs,
and its downloads. An operator can cancel their own jobs, an admin
any job. **History of the result** downloads what the job sent its
targets and got back (see "The history of a job").
* **Run a command** (operator), on the Targets page (for the targets
that are selected), the page of a target, the Crypto page and a job
(**Edit and run again**): a dialog that finds a command by its name or
what it does (only those that take every selected target), with a form
made from its options. Its target bar holds the targets and the
credentials. A list of what is configured on the targets (the domains,
for example) is asked from them with those credentials; with a stored
credential, that is a short job of `datapower.list-objects`, which the
Jobs page shows like any other. The browser keeps only the names of
the targets (in the tab, until it is closed); a password stays in the
page and is sent only when you run a command. Running a command starts
its job, and the dialog links to it. **Test** checks the login to each
target (see "Testing the login to the appliances").
* **Change the fleets** (on the Targets page): select targets to add them to a
fleet or take them out, or make a new fleet with them; the Fleets
drawer adds, changes and removes fleets.
* **Terminal** (operator): an SSH shell on the targets of the target
bar, side by side (see "The Terminal page").
* **Targets → Add a target** (with `core.add-target`): the wizard
that adds a target and sets it up (see "Adding a target with the
wizard"). Admin → Targets also changes targets, their extensions and the
trust of their endpoints. In the **Fleets** view, each fleet shows its
description and members; **Edit** changes its description and whether
it is production.
* **Permissions** (the view of a target and of a fleet): each thing that
one can do with it, the rule that allows it (its path, its letters `r`
`w` `x`, and its scope: the target, or the fleet), the groups that grant
it, and whether you may. Copy the rule as JSON or as a command to grant
it in a set of one of the user's groups.
* **Admin → Users** (admin): add a user with a temporary password and
their groups, change their groups, disable, enable, set a new
temporary password, and delete. An admin cannot change their own
groups, disable or delete themselves there; `mast users` and `mast
groups` can. **Single sign-on** there maps the groups of your identity
provider (see "Single sign-on").
* **Admin → Targets** (admin): the targets and the fleets (see
"Targets and fleets"), and the **Trust** button, which
shows the certificate and the SSH host key of an appliance before it
pins them.
* **Admin → Credentials** (admin): the stored credentials, their test,
their uses and the audit of their changes. No page shows a password.
* **Admin → Schedules** (admin): the schedules, with the form of their
command, the next runs and **Run now** (see "Scheduled jobs").
* **Admin → Permissions** (admin): the groups and the permission sets,
and why a user may or may not do something (see "Permission sets and
groups").
* **Admin → Monitoring** (admin): how each fleet is polled (see
"Monitoring").
* **Admin → Configuration** (admin): the settings, and where each value
comes from (see "Configuration").
* **Admin → Audit** (auditor): the audit trail (see "The audit trail").
* **Admin → Support** (admin): a support bundle (see "Support bundle").
* **Admin → Plugins** (admin): the installed plugins, and those that were
left out, with what to do.
* **My tokens** (the menu of the user): your own API tokens.
* **Docs** (the top bar, for every user): this documentation, at `/docs/`.
It is made from the MAST that runs, so its references have exactly the
commands, the plugins and the API requests of this server. It needs no
internet access. `./mast-python contrib/gendocs.py -o FOLDER` writes the
same documents to files.

The web UI has a JSON API under `/api/v1` that its pages use. Scripts
and pipelines use it too, with a token (see "Pipelines and the API").

## A short tour

1. Log in. Until there is a user, the page says how to add the first
admin on the MAST server.
2. As an admin, add or import the targets (Admin → Targets), pin each
one, put them in fleets, and store a credential for collecting (Admin →
Credentials). Test it there. Then poll a fleet (Admin → Monitoring):
the **Targets** page shows the health of each target from then on,
worst first, and each target has a page with its charts. The
**Overview**, the first page, shows what needs a look.
3. As an operator, select targets on the **Targets** page and **Run a
command**. Choose a stored credential in the target bar of the dialog
(or type a user name and a password). Find a command by its name or
what it does; its form shows its options. **Run** starts its job.
4. **Jobs** shows the job as it runs, then its result as a table that
you can sort and filter, and its downloads. The filters find the jobs
of an appliance, a command, a schedule or your own. **Edit and run
again** opens the form of the command with the values of the job, to
change one thing and run it again; type the passwords and choose the
files again.
5. As an admin, turn a command that you run often into a schedule
(Admin → Schedules). Its jobs run while a worker runs, without
anybody logged in.
6. As an operator, open **Terminal** for an SSH shell on the targets
of the target bar, side by side (see "The Terminal page").

## The Terminal page

The **Terminal** page opens an SSH shell on each target of the target
bar, in one pane each (a grid on a wide screen, tabs on a phone): the
DataPower CLI on an appliance (logged in to the **Domain** of the page),
a shell on a Linux host. A session has targets of one kind; open one
for the appliances and one for the hosts. A line goes to every pane
that is ticked, and the
answers come side by side. Up and Down go through the lines sent;
**Ctrl-C** (or the button) stops a line that is still running. Each
pane has **Download transcript** and, when it lost its connection,
**Reconnect**. A reload of the page attaches to its session again.

* **Who:** a terminal can change anything, so it needs the command of
the shell of the kind: `datapower.terminal` for appliances,
`linux.terminal` for Linux hosts. Both have the access `privileged`, so
they are in the role `mast-privileged` (and in `mast-admin`), and not in
the operator role; the page is for the users who may run one of them.
A user types a user name and a password in the target bar, or chooses a
stored credential that they may use, of purpose `change` (a password,
or an SSH key for a Linux host), bound to every target and only on
targets whose SSH host key is pinned (Admin → Targets).
* **Each session is a job** (`datapower.terminal`, `linux.terminal`)
that the web server runs itself: the Jobs page shows each line (`> line`) and each answer, and
the whole transcript when the session ends. **Cancel** there closes the
session. The jobs are passive: a terminal does not hold up a
deployment on the same target, and what is typed in it runs
alongside the jobs.
* **Passwords:** the password of the login, and a line typed while a
target asks for a password (the input becomes a password field),
are `********` in the job, the transcripts and the logs.
* **Linux:** the shell is the login shell of the user, without colours
(`TERM=dumb`), with a prompt that MAST sets (`user@host:dir$`) to know
where an answer ends. A program that asks for something else is
answered after two quiet seconds; full-screen programs (`top`, `vi`)
do not work in a pane.
* **Limits** (`[ssh]` in `ssh.conf`): a session closes after 15
idle minutes (`idle_minutes`) and after 8 hours (`max_hours`); a user
has at most 3 open (`max_sessions_per_user`), each of at most 20
targets (`max_targets_per_session`); one line runs at most 120
seconds (`command_timeout`). It also closes when its user logs out or
gets a new password, and when the web server stops.
* The sessions live in the web server process: run one web server for
each MAST home (`mast web`, or `mastd`).
* The output is shown as text: ANSI colours are removed, not rendered.

On the command line, `mast datapower ssh` does the same in one terminal. With a
stored credential (`mast datapower ssh -a dp1 --credential NAME`: purpose
`change`, pinned SSH host keys), its session is recorded as an
`datapower.terminal` job too, with each line and each use of the credential.

    :::bash
    ./mast datapower ssh -a dp1 -a dp2 --credential changer

## Testing the login to the appliances

**Test** in the target bar (of the command dialog and the Terminal page) asks
whether MAST can log in to each appliance of the bar with the typed or
the stored credential: to its XML management interface (it reads the
firmware version) and to its SSH (it logs in and out). It changes
nothing. Each appliance shows `SOMA ok` or `failed` and `SSH ok` or
`failed`; hover for the firmware or the reason. It runs a passive job
of `mast datapower test-connectivity`, so it is on the Jobs page; with a
stored credential, SSH needs a pinned host key. On the command line:

    :::bash
    ./mast datapower test-connectivity -a dp1 -a dp2 --credential collector

## Users

Every page needs a login, and so does the command line. The users are
kept in the job database. There is no sign-up page: an admin adds the
local users with `mast users`, and people can also log in with your
identity provider (see "Single sign-on"). A new home has no
user: make its first admin on the MAST server, where only its owner
can run MAST. It needs no login, and it works only while no enabled
local user may add users, so it is also how to get back in when every
admin is gone:

    :::bash
    ./mast users add-first-admin -u alice
    ./mast login -u alice

The first admin is in the groups `viewer`, `operator` and `admin`.
`mast users` asks for the password; it is never an option. The first
admin chose their own; any other new user's password is temporary, and
they choose their own at the first login. A password has at least 12
characters and is not the user name.

What a user may do is the permission sets of their groups, and the
roles that a group has (see "Permission sets and groups"). Give a new
user their groups when you add them, or later with `mast groups`:

    :::bash
    ./mast users add -u bob -g viewer
    ./mast groups add-member -n lab-ops -u bob
    ./mast users list
    ./mast users set-password -u bob            # add -t to make it temporary
    ./mast users disable -u bob                 # and enable
    ./mast users delete -u bob

A group change applies at the next request: the web UI and the command
line ask the permission sets each time.

## Single sign-on

People can log in to the web GUI with your identity provider, over
OpenID Connect: Keycloak, Microsoft Entra ID, Okta and others. We test
MAST with Keycloak. The login page then has a button for the provider,
above the login of the local users.

* **Who gets in:** someone who is in a group of the provider that you
map to a group of MAST. MAST makes their account at their first login.
* **What they may do:** their groups in MAST are the ones that the
mapping gives, from the groups that the provider sent at their last
login. Nobody can change these by hand.
* **When they leave:** the provider does not tell MAST. They can no
longer log in, and their tokens and schedules stop 7 days after their
last login (`login_days`). To stop them at once, disable the user. For
work that must go on without a person, use a service account: it is not
affected.

Keep at least one local admin, who can log in when the provider cannot
be reached.

### Set it up

1. At the provider, register MAST as a confidential web client with the
   authorization code flow. The redirect URI is the URL at which people
   open MAST, with `/login/sso/callback` at its end.
2. Have the provider send the groups of the user in the claim `groups` of
   the ID token:
    * Keycloak: add a mapper of the type Group Membership to the client.
      With "Full group path", a group is sent as `/ops/night`.
    * Entra ID: add the groups claim, and choose the groups that are
      assigned to the application. Entra ID sends the id of a group, not
      its name: map the id.
    * Okta: add a groups claim to the ID token, with a filter.
3. On the MAST server, write the settings and the client secret, and map
   the groups:

        :::bash
        ./mast config set -f sso -s sso -o issuer -v https://sso.example.com/realms/example
        ./mast config set -f sso -s sso -o client_id -v mast
        ./mast config set -f sso -s sso -o url -v https://mast.example.com:5000
        ./mast config set -f sso -s sso -o name -v "Example SSO"
        ./mast sso set-secret
        ./mast sso map -p /mast-admins -g admin
        ./mast sso map -p /ops/night -g operator
        ./mast config set -f sso -s sso -o enabled -v true
        ./mast sso check

4. Restart `mastd`, and log in.

`mast sso check` tries the settings, the provider, its keys, and the
client id with its secret. Only a login tries the redirect URI and the
groups. `mast sso show` prints the redirect URI and the mappings. Admin →
Users → Single sign-on shows the same, checks the connection and maps
groups. The settings can be changed only on the MAST server.

A change to a mapping applies at once, also to the people who are logged
in. If the certificate of the provider is of your own certificate
authority, set `ca_file`. `etc/default/sso.conf` explains every setting.

### The accounts

MAST knows a person by the id that the provider gives them, not by their
name. Their name in MAST is the one of their first login (the claim
`preferred_username`), and it stays if they get another one at the
provider.

A login never takes an account that exists. If a local user or a service
account already has the name, the login is refused.

To move a local user to single sign-on, allow it for that user. Give the
name at the provider if it is another one:

    :::bash
    ./mast sso link -u alice
    ./mast sso link -u asmith -p alice.smith@example.com
    ./mast sso cancel-link -u asmith      # before they logged in

The next login of that name at the provider, within 7 days, takes the
account. Until then nothing changes. The account keeps its name, tokens,
schedules and jobs. Its password stops, its open sessions end, and its
groups become the ones that the provider gives. So map the groups first:
a schedule that the new groups do not allow is paused. Check that nobody
else can take that name at the provider in the meantime. Someone who
logged in with single sign-on before you allowed the move already has a
second account: delete that one first. **Move to SSO**
in Admin → Users does the same.

To keep someone out, **disable** the user. A user that you delete gets a
new account at the next login, while a group of theirs is mapped.

A user of single sign-on has no password in MAST, so `mast login` does
not work for them. They make a token in **My tokens** and give it to the
command line in `MAST_TOKEN`.

A logout ends the session in MAST, not the one at the provider: the next
click on the button can log the same person in without a password.

### If a login is refused

The login page says what the person can do. `var/log/mast.web.auth.log`
has the technical reason. The audit trail has the groups that the
provider sent, in the event `core.login` (`provider_groups`). Map a group
exactly as it is there, with the same upper and lower case.

## Who the command line acts for

The command line acts for a user of MAST, with a token of the user,
found in this order:

1. `MAST_TOKEN`: the token itself.
2. `MAST_TOKEN_FILE`: a file with the token. `mast --as NAME` sets it to
   the token file of the service account `NAME`.
3. The token of `mast login`.

A token that is given but does not work (revoked, expired, of a
disabled user) is an error: the command line never acts for someone
else instead. `mast whoami` shows who it acts for and why.

A person logs in once. The token is kept in their own account
(`~/.config/mast/tokens`, `%APPDATA%\mast\tokens` on Windows), for this
home, and expires after the `max_hours` of `[auth]` in `server.conf`,
as a session of the web UI does:

    :::bash
    ./mast login -u alice
    ./mast whoami
    ./mast logout

Cron jobs, `contrib` scripts and services use a service account: a user
without a password, which cannot log in to the web UI. `mast users
add-service` makes one, puts it in groups and writes its token to
`etc/local/tokens/NAME.token`, which only the owner of the home can
read. Then `mast --as NAME` is all it takes:

    :::bash
    ./mast users add-service -u nightly -g nightly-backups -g nightly-creds
    # in the crontab of the owner of the home:
    0 2 * * * /opt/mast/mast --as nightly datapower normal-backup -a lab ...

For a script on another host, `--print-token` prints the token once
instead of writing the file; give it to the script in `MAST_TOKEN`, or
in `Authorization: Bearer TOKEN` on the API. A token on the API needs
no CSRF token, because it is not a cookie that a browser sends for
another site.

    :::bash
    ./mast users rotate-token -u nightly    # a new file; the old token stops
    ./mast users tokens                     # never the secrets; -a for old ones
    ./mast users revoke-token -i 12

A pipeline does not need its own requests to the API: `mast remote run`
makes them (see "Pipelines and the API").

A person (not a service account) can have API tokens of their own, for
a script or an MCP client that acts as them, with their permissions:
**My tokens** in the user menu of the web UI makes one (what it is for,
and the days until it expires, at most 365), shows it once with a
button to copy it, lists their tokens and revokes them. An admin
(`core.issue-token`) makes one for a person in Admin → Users → Tokens,
or on the command line. A token cannot make another token (the web UI
refuses a request that a token made), so a leaked one cannot extend
itself; it stops at its expiry or when it is revoked.

    :::bash
    ./mast users issue-token -u alice -n "MCP client" -d 90   # printed once
    curl -H "Authorization: Bearer mast_..." https://mast.example.com/api/v1/targets

Without a token, the command line acts for nobody: a command that
needs a user says how to log in. Only `mast users add-first-admin`,
`mast login`, `mast whoami`, `mast plugins list` and `kinds`, `--help`
and the processes of MAST (`mast daemon`, `web`, `worker`) need none.
A home that a script sets up (a container, a playbook) makes its first
admin as a service account: `mast users add-first-admin -u ci
--service`, then `mast --as ci ...`.

The jobs of MAST 3.x are recorded as `local` or `os:<account>`: nobody
acts for them any more, so a queued one does not run; an admin can
cancel it. A schedule of MAST 3.x made on the command line pauses for
the same reason: add it again as a user.

## Pipelines and the API

A pipeline (GitHub Actions, GitLab CI, Jenkins) deploys with the MAST
server that you already run. The server keeps the targets, the stored
credentials, the permissions, the jobs and the audit trail. The pipeline
has only the address of the server and a token. It does not install or
configure a MAST of its own.

On the server, make a service account that may do only what the
pipeline does. A command that changes its targets needs `w` and `x`, and
`r` lets the pipeline read its own job. With `cancel-own-job`, Ctrl-C
(SIGINT) in the client cancels the job. If the client is killed in
another way, the job goes on:

    :::bash
    ./mast permissions add -n web-deploy
    ./mast permissions add-rule -n web-deploy -p mast/linux/deploy \
        --allow rwx --fleet web
    ./mast permissions add-rule -n web-deploy -p mast/credentials/web-ops \
        --allow x --fleet web
    ./mast permissions add-rule -n web-deploy -p mast/core/cancel-own-job \
        --allow x --all-targets
    ./mast groups add -n web-deploy -s web-deploy
    ./mast users add-service -u ci-shop -g web-deploy --print-token

Keep the token as a secret of the pipeline. Then the pipeline runs `mast
remote run`, with the same command and options as on the server:

    :::bash
    export MAST_URL=https://mast.example.com MAST_TOKEN=...
    mast remote run --ref "$GITHUB_SHA" --download backups \
        linux deploy -a web --credential web-ops -f bundle.tgz --all

`mast remote` needs no MAST home and no plugin: it asks the server which
options the command has (`mast remote run linux deploy --help`). It
sends the files, shows the progress and the result, and its exit status
fails the step of the pipeline:

| Exit status | Meaning |
|---|---|
| 0 | The job succeeded. |
| 1 | The job did not succeed, also if it failed on only some of its targets; or the server did not say how it ended. |
| 2 | No job was queued: an option is wrong, or the server refused it. |
| 130 | The job was cancelled, or the client stopped waiting for it (Ctrl-C twice). |

| Option | What it does |
|---|---|
| `--url` | The server. The default is `MAST_URL`. It must be HTTPS. |
| `--ca-file` | The certificate authority of the server, or its self-signed certificate, as a PEM file. The default is `MAST_CA_FILE`. |
| `--ref` | What the job is for, such as the commit: one line of at most 200 characters. `mast jobs show`, the page of the job and the audit trail show it. MAST does not check it. |
| `--download` | Saves the files that the job wrote in this folder. |
| `--detach` | Prints the id of the job and does not wait. |

The token is in `MAST_TOKEN`, or in the file that `MAST_TOKEN_FILE`
names. There is no option for it, because other users of a host can read
the options of a process.

The server chooses where a job of the API writes its files, so options
such as `--out-dir` are not there. The backups that a deployment makes,
which `restore` needs to undo it, stay on the server in
`var/backups/jobs/JOB`. Any other file goes with its job, after 90 days
by default (`jobs_days`, see "Old jobs"). `--download` also saves the
files on the runner. Many runners empty their workspace, and backups
hold the files of your hosts, with any secret in them: if you copy them
from the runner, choose storage that only the right people can read.

If the connection is lost while a job runs, the client asks again for
two minutes. It never sends a job twice. If the answer to that one
request is lost, it exits with 1 and says that the job may be queued.

A workflow of GitHub Actions, with the image of MAST. The runner must
reach the server. Pin each action by its commit, not by a tag that can
move, and give the job only the permissions that it needs: the job has
the token of MAST.

    :::yaml
    on:
      push:
        tags: ["v*"]
    permissions:
      contents: read
    jobs:
      deploy:
        runs-on: self-hosted
        environment: production
        steps:
          - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4.4.0
            with:
              persist-credentials: false
          - run: cd deploy && tar czf ../bundle.tgz *
          - name: Deploy with MAST
            env:
              MAST_URL: https://mast.example.com
              MAST_TOKEN: ${{ secrets.MAST_TOKEN }}
            run: >
              docker run --rm --user "$(id -u):$(id -g)"
              -e MAST_URL -e MAST_TOKEN -v "$PWD:/work" -w /work
              ghcr.io/mcindi/mast:VERSION-core
              remote run --ref "$GITHUB_SHA" --download backups
              linux deploy -a web --credential web-ops -f bundle.tgz --all

Any other client can use the API itself. Send the token in
`Authorization: Bearer TOKEN`:

| Request | What it does |
|---|---|
| `GET /api/v1/commands/linux.deploy` | The options of a command. |
| `POST /api/v1/uploads` | Sends a file, as the form field `file`. The answer has its `token`, which is the value of the option. |
| `POST /api/v1/jobs` | `{"command": "linux.deploy", "params": {...}, "ref": "..."}`. The answer has the `job_id`. |
| `GET /api/v1/jobs/ID` | The job: its `status`, `finished` and `files`. |
| `GET /api/v1/jobs/ID/events?after=N` | Its progress after the event `N`. |
| `GET /api/v1/jobs/ID/result` | Its result: `text`, `html` and `data`. |
| `GET /api/v1/jobs/ID/files/NAME` | A file that it wrote. |
| `POST /api/v1/jobs/ID/cancel` | Cancels it. |

The [HTTP API Reference](./HTTPAPI.html) has every request.

## Permission sets and groups

What a user may do is permission sets: rules over the *paths* of
commands and resources, given to *groups* of users. Every check of MAST
asks them: the command line, the web UI and its API, the job queue,
the schedules, the stored credentials and the terminal.

MAST makes five **roles** for you. They are permission sets that MAST
keeps up to date: each follows the commands that are installed, so a
newer plugin or a new plugin needs no change by an admin. Nobody edits a
role (`mast permissions update` and the web UI refuse it); you give a
group a role, and write sets of your own for what the roles do not give.
Every command has an *access*: `read` (it only reads), `sensitive` (it
reads, but may read secrets: `get-file`, `fetch-logs`, a backup),
`change` (it changes the target) or `privileged` (a shell, or a step
that gives MAST access to a host).

| Role | What it gives |
|---|---|
| `mast-viewer` | The non-secret views of core, and the commands of the plugins whose access is `read`, on the targets that its group has it for |
| `mast-operator` | What the viewer has, cancelling one's own jobs, the crypto inventory and the TLS probe, and the commands of the plugins whose access is `sensitive` or `change` |
| `mast-privileged` | The commands of the plugins whose access is `privileged`: the terminals, and installing the helper of a host or rotating its login key |
| `mast-auditor` | The audit trail and the lists of users, groups, permission sets, credentials and configuration, with what the viewer has |
| `mast-admin` | All of core on every target, and every command of every plugin that is installed |

`mast groups list` shows the groups that MAST makes: `viewer`,
`operator`, `privileged`, `auditor` and `admin`, each with the role of
its name. A user in `admin` runs every command, so the first admin
needs no other group. A group has a role for *where* and for *which
plugins*; only `mast-viewer`, `mast-operator` and `mast-privileged` take
both:

    :::bash
    # The operators of the fleet lab, for DataPower only
    ./mast groups add -n lab-ops
    ./mast groups grant -n lab-ops -s mast-operator --fleet lab --provider datapower
    # The viewers of core alone: no plugin
    ./mast groups add -n core-viewers
    ./mast groups grant -n core-viewers -s mast-viewer --core-only
    ./mast groups add-member -n lab-ops -u alice
    ./mast groups show -n lab-ops

`--fleet` and `-t` (a target) narrow the role in place of every target;
`--provider` (once for each plugin) narrows it in place of every
plugin, and `--core-only` takes the plugins away. Grant the role again
to change how a group has it. The stock `operator` group has the role
for core alone, so a user in it runs no command of a plugin: give a
group of your own the role for the plugin, or put the user in `admin`.
`mast users add -g operator` does not give DataPower. The web UI does
the same on Admin → Permissions: the field "Where and which plugins" of
a group takes `mast-operator fleets=lab providers=datapower`, separated
by semicolons for more than one role (`providers=none` is core alone).

Each change is in the audit trail: `core.role.sync`
when MAST changes a role because a plugin was installed or updated, and
`core.group.grant` with the scope and the plugins of the role.

A path names a command or a resource, and its last segment may end in
`*`:

| Path | What |
|---|---|
| `mast/datapower/get-status` | `mast datapower get-status`; `mast/datapower/list-*` is every command of it that starts with `list-` |
| `mast/core/add-target` | `mast targets add`, a command of core (`mast/core/cancel-own-job`: cancelling one's own jobs) |
| `mast/credentials/dp-reader` | A stored credential |
| `mast/targets/dp1`, `mast/fleets/lab` | A target, a fleet |
| `mast/users/nightly` | Scheduling work that runs as the user `nightly` (`x`) |
| `mast/core/read-all-jobs` | Reading every job, whatever its command and targets (`r`) |
| `mast/core/export-support` | Downloading a support bundle on Admin → Support (`r`) |

`r` reads (and discovers a command), `w` changes (and permits the
change effects of a command), `x` executes a command or uses a
credential. A command whose effect is `change` needs `w` and `x`. Mind
what a wildcard matches: `mast/datapower/get-*` includes `get-file`,
which can read the private keys of an appliance.

A rule allows or denies capabilities; a denial wins. A rule about
commands on targets needs a scope, `--all-targets`, `-t TARGET` or
`--fleet FLEET`: without one it grants no target (a denial without one
applies to all). A renamed target or fleet stays in scope.

**Changing targets, fleets and credentials.** A change needs the
command (`x` and `w` on `mast/core/update-fleet`, for example) *and*
`w` on the path of each target, fleet or credential that it touches.
Both must allow it. This is so for the command line, the web UI and
the API:

| Change | Needs `w` on |
|---|---|
| Add a target T (in fleets F) | `mast/targets/T` |
| Change, rename, extend, trust, pin or remove T | `mast/targets/T` (and the new name, for a rename) |
| Add a fleet F with members M | `mast/fleets/F` and each `mast/targets/M` |
| Change or remove F | `mast/fleets/F` |
| Add targets to F, or take them out | `mast/fleets/F` and each target that joins or leaves |
| Add, change, replace or remove a credential C | `mast/credentials/C` |
| Bind C to more targets or fleets | `mast/credentials/C` and each target or fleet newly bound |
| `mast targets import` | each target and fleet that it adds: all or nothing |

Adding a target to a fleet changes who may run commands on it, so it
needs `w` on the target too. A rule on these paths without a scope
applies by its path. A rule with `--fleet` applies to the targets in
that fleet (a new target, to the fleets that it joins), and to that
fleet itself. On `mast/targets/NAME` and `mast/fleets/NAME` only `w` is
checked: `add-rule` warns about `r` and `x` there. A refusal names each
path; `mast permissions check -u USER -p mast/targets/T -c w` explains
it. The set `admin` has all of these.

A fleet shows each user only the members that they may see. When a
user sets the whole list of members (`mast fleets set-members`, or
`members` in `PATCH /api/v1/fleets/NAME`), the members that they do not
see stay in the fleet, and are neither checked nor named in the answer.

    :::bash
    # Team A may change its own targets and its fleet, and no others
    ./mast permissions add-rule -n team-a -p mast/core/update-fleet --allow wx
    ./mast permissions add-rule -n team-a -p mast/core/set-fleet-members --allow wx
    ./mast permissions add-rule -n team-a -p mast/fleets/team-a --allow w
    ./mast permissions add-rule -n team-a -p 'mast/targets/*' --allow w \
        --fleet team-a
    ./mast permissions add-rule -n team-a -p 'mast/credentials/team-a-*' \
        --allow wx

**Who sees what.** A user sees a target in the lists (the Targets,
Fleets and Overview pages, the target bar, `mast targets list` and
`show`, `GET /api/v1/targets`) when a rule on `mast/core/list-targets`
allows `x` with a scope that covers it: the target, one of its fleets,
or all targets. A fleet shows when a rule on `mast/core/list-fleets`
covers it (`--fleet` or `--all-targets`), with only the members that
the user sees. A rule on those paths without a scope shows nothing, and
`add-rule` warns. Rules on commands or on `read-status` do not show a
target: give a set that runs commands on a fleet a `list-targets` rule
for the same fleet. A target that you do not see is not found, as if it
did not exist. The roles `mast-viewer`, `mast-operator`, `mast-auditor`
and `mast-admin` see every target and fleet that their group has them
for. What runs does not change: a job
or a schedule is decided by the rules of its command.

    :::bash
    ./mast permissions add -n lab-reader -d "Read the lab"
    ./mast permissions add-rule -n lab-reader -p mast/core/list-targets \
        --allow x --fleet lab
    ./mast permissions add-rule -n lab-reader -p 'mast/datapower/list-*' \
        --allow rx --fleet lab
    ./mast permissions add-rule -n lab-reader -p mast/credentials/dp-reader \
        --allow x --fleet lab
    ./mast groups add -n lab-ops -s lab-reader
    ./mast groups add-member -n lab-ops -u alice
    ./mast permissions check -u alice --command datapower.list-domains -a lab
    ./mast permissions effective -u alice

`mast permissions add -f FILE` reads a set from JSON:
`{"description": ..., "rules": [{"path": "mast/datapower/list-*",
"allow": ["r", "x"], "scope": {"fleets": ["lab"]}}]}`. `check` says
whether a user may do something and which rules decide it. A command of
core needs `x` on its path, and `w` too if it changes something: `mast
users add` needs `mast/core/add-user`, and so does adding a user in the
web UI. A command of a plugin is granted by a role (by its access), or
by a set that names it.

A plugin gives **templates** for what the roles do not: parts of the
operator role, such as the files of the Linux hosts. `mast permissions
templates` lists them. A template is copied into a set of your own,
for a fleet if you say so, and then it is yours to change; a newer
version of the plugin does not change the copy:

    :::bash
    ./mast permissions templates
    ./mast permissions add -n web-files --template linux-files --fleet web
    ./mast groups add -n web-files -s web-files
    ./mast groups add-member -n web-files -u alice

A user who runs jobs with a stored credential also needs `x` on it
(`mast/credentials/NAME`) for every target of the job, which no role of
a plugin gives:

    :::bash
    ./mast permissions add -n nightly-creds
    ./mast permissions add-rule -n nightly-creds -p mast/credentials/dp-reader \
        --allow x --fleet lab
    ./mast groups add -n nightly-creds -s nightly-creds

A schedule acts with the permissions of the user that it runs as (who
made it, unless `--run-as` names another user), each time it fires: if
that user may no longer run it, it pauses, and says why. A job reads
back only for those with `r` on its command on all of its targets (see
"Who a job runs as, and who may read it"). The API has the same under `/api/v1/permission-sets`,
`/api/v1/groups` and `/api/v1/permissions/check` (admins).

**Which permission to grant.** To give someone one thing on one target
or fleet, start from the target: its page has a **Permissions** view
with each thing that one can do with it (see it in the lists, read its
status and its crypto inventory, each command that takes its kind, its
terminal, each stored credential bound to it), the most specific rule
that allows it, the groups that grant it today, and whether you (or, for
an admin, another user) may. Give the user's group a role that covers it, or
copy the rule, as JSON for the editor of Admin → Permissions or as a
line of `mast permissions add-rule`, and widen a segment to `*` to cover
more (`mast/linux/*` for every Linux command). The command line has the
same:

    :::bash
    ./mast targets permissions -n linux1 -u bob
    ./mast fleets permissions -n lab -o json

Run a command, in the web UI, lists only the commands that you may run
on all of its targets; "Show" lists the others with the rule that each
needs.

### Examples

Each example is a file for `mast permissions add -n NAME -f FILE`. Put
the set in a group, and the users in the group. Check the result with
`mast permissions check` before you rely on it.

**An auditor who reads every appliance, but not its files.**
`get-file` can read keys and configuration with secrets, so it is denied
by name; the denial wins over the wildcard:

    :::json
    {"description": "Read every DataPower appliance, not its files",
     "rules": [
      {"path": "mast/datapower/list-*", "allow": ["r", "x"], "scope": {"all": true}},
      {"path": "mast/datapower/get-*", "allow": ["r", "x"], "scope": {"all": true}},
      {"path": "mast/datapower/get-file", "deny": ["x"]}]}

**A change freeze in production.** Operators keep every DataPower
command on the lab fleet, and only what reads on the fleet `prod`. A
command that changes needs `w`, and the denial of `w` on `prod` stops
every such command there, including those of a newer plugin version:

    :::json
    {"description": "Operate the lab; only read production",
     "rules": [
      {"path": "mast/datapower/*", "allow": ["r", "w", "x"], "scope": {"fleets": ["lab", "prod"]}},
      {"path": "mast/datapower/*", "deny": ["w"], "scope": {"fleets": ["prod"]}}]}

**A service account for the nightly backups.** It runs one command on
one fleet, with one stored credential:

    :::bash
    ./mast users add-service -u nightly
    ./mast permissions add -n nightly-backups -f nightly-backups.json
    ./mast groups add -n nightly-backups -s nightly-backups
    ./mast groups add-member -n nightly-backups -u nightly

    :::json
    {"description": "Back up the lab each night",
     "rules": [
      {"path": "mast/datapower/normal-backup", "allow": ["r", "x"], "scope": {"fleets": ["lab"]}},
      {"path": "mast/credentials/dp-backup", "allow": ["x"], "scope": {"fleets": ["lab"]}}]}

**The Linux hosts of one team.** Everything of the Linux plugin, on
their fleet only:

    :::json
    {"description": "The web team's Linux hosts",
     "rules": [
      {"path": "mast/linux/*", "allow": ["r", "w", "x"], "scope": {"fleets": ["web"]}}]}

## Sessions

A session ends:

* at a logout, which also ends the other sessions of the user (a copy
of the session cookie does not work after it),
* when the user gets a new password, or is disabled,
* `idle_minutes` (30) after it was last used, and `max_hours` (12)
after the login, from the `[auth]` section of `server.conf`.

Five failed logins in a row lock the user for 15 minutes. The error
does not say whether the user exists. Ten failed logins from one
address in 5 minutes make that address wait: MAST answers 429 "Too many
failed logins from this address" and does not check the password until
the oldest failure is 5 minutes old. Set it in `[auth]` of
`server.conf`: `max_failures_per_address` (10) and
`failure_window_minutes` (5). The count is kept in the web server
process. Behind a reverse proxy every client has the address of the
proxy, so a burst of failures from one client makes all wait; MAST does
not read `X-Forwarded-For`. `var/log/mast.web.auth.log`
records every login, failed login, lockout and logout, with the user
name and the address of the client, never the password.

## TLS

The web GUI uses TLS by default (`secure = true`), with the
certificate `etc/crypto/cert/mast.crt` and the private key
`etc/crypto/private/mast.key`. A fresh install has neither. The web GUI
does not start until it has them, and it says so. Either set `cert` and
`key` in `etc/local/server.conf` to the files of a certificate from
your certificate authority, or make a self-signed certificate:

    :::bash
    ./mast-python contrib/gen-cert.py

`./mast-python contrib/gen-cert.py -h` shows its options, for example
`--altName` for the names by which people reach the server.

Over TLS, the web GUI tells browsers to use only HTTPS for it for a
year (HSTS). If you later turn TLS off, set `hsts_max_age = 0` first
and open the web GUI once over HTTPS, or browsers keep asking for HTTPS.

## What the browser does

The web GUI signs its session cookie with the key in
`etc/local/server.key`, which MAST makes the first time. Each request
that changes something must carry the token of the session, so another
web site cannot submit a form of the web GUI. The web GUI only runs
scripts and style sheets that it serves itself, and nobody can put it
in a frame. A typed password stays in the memory of the page and is
sent only in the body of the request that needs it; it is never kept
in the browser. The browser keeps, for its tab only, the names of the
appliances of the target bar and of the stored credential chosen
there, and the server checks again for each job that the user may use
that credential on those appliances. A script that posts to the web GUI must first load
the page and send the token back, see the release notes.

# Credentials

A command gets the credentials for the appliances in one of two ways:
the name of a stored credential (`--credential`, see "Stored
credentials"), whose password never leaves the MAST server, or a user
name and a password on its command line (`-c`) or in the form of the
web GUI.

* The credentials of a job that waits in the queue are encrypted with
`etc/local/jobs.key`, and they are removed when the job ends.
* MAST removes the passwords that it recognizes from its logs, and the
values of secret parameters from the progress and the results of a
job. Treat the logs as sensitive all the same.
* `mast datapower xor` turns credentials into a form that is not plain
text, for scripts and for `etc/crontab`. It is not encryption: anybody
who has MAST can turn it back. Protect such a file as you would protect
the password.

On a shared server, the command line of a process can be seen by other
users. Prefer the web GUI, or the form of `mast datapower xor` in a file
that only you can read.

# What MAST protects

MAST protects against:

* A copy of the database, or of a backup of it, without the key file:
it does not give the stored passwords.
* A user of the web UI who is not an admin and wants a password of an
appliance: no page and no answer of the API shows one. A user can use a
stored credential only with a rule that allows it, on the targets that it
is bound to, and one of purpose `collect` only for commands that only
read.
* A user who points a stored credential at a host of their own: it is
sent only to the registered appliances that it is bound to.
* Someone in between MAST and an appliance: a stored credential is
sent only after the certificate (or the SSH host key) is checked, and
a pinned one is always checked.
* A stolen session cookie, after a logout, a new password or a disable.
* A password in a log, a job, its result, its files or an answer of the
API: a test runs a job with a stored credential in every way and
searches each of them for the password.

MAST does not protect against:

* Someone who can read the files of the account that runs MAST. They
have the database and the key files, and so the passwords. Keep the
account and the server for MAST alone.
* Someone who can read the memory of a worker while a job runs.

An external key store (Vault, the key service of a cloud, the key ring
of the system) would close part of the first gap. MAST is ready for one
(`[credentials] key_provider`), but only `file` exists so far.

# The audit trail

MAST records who changed what, from where, and with which result. The
events are in the job database, in the table `audit_events`.

## What is recorded

| Area | Events |
|---|---|
| Logins | A login, a failed login (with the reason), a lock after too many failures, a logout of the web GUI and of `mast logout`, a password that was set or changed |
| Users and tokens | A user added, deleted, disabled, enabled or unlocked; a token issued or revoked, and all the tokens of a user revoked |
| Single sign-on | A login and a refused login (`core.login` with `method` `sso`), a group mapped or unmapped, a new client secret, a local user who may move (`core.sso.allow-link`) and who did (`core.user.link-sso`) |
| Permissions | Permission sets, their rules, groups, grants, revokes and members, and the groups that a plugin brings |
| Targets and fleets | A target added, changed, renamed or removed; extensions; trust, pin, unpin and review; a pin that did not match (once for each new identity); fleets and their members |
| Credentials | Each change to the credential store, and each test of a credential |
| Schedules and settings | A schedule added, changed, enabled, disabled, removed or run now; a run that was skipped (`core.schedule.skip`, at most one an hour for a schedule), a schedule that was paused (`core.schedule.pause`) and runs that no worker made (`core.schedule.missed`), all with the outcome `failed`; `mast config set` and `unset`; the polling of a fleet |
| Jobs | A job submitted, cancelled and ended: every job that changes, and every job that a person or a token submits |
| Other | A support bundle; an export of the audit trail; a prune of the audit trail |
| Denials | A change that the permissions refused (`core.permission.deny`) |

MAST does not record:

* A read that the permissions refused, or what a page asks to show
only the buttons that you may use.
* A job of a schedule, or of MAST itself, that only reads, such as the
status poll of a fleet each minute. The schedule is recorded.
* A secret. A value whose name looks like a secret (`password`,
`token`, `secret`, a private key) is replaced with `**REDACTED**`, and
the text of an event goes through the same filter as the support
bundle. A failed login keeps the name that was typed only if a user can
have that name, because a password typed in the name field must not be
kept.

Each event has:

* `at`: the time, in UTC.
* `principal`: who. A user, `schedule:NAME` for a job of a schedule,
`anonymous` for a failed login, or `mast` for MAST itself (the
retention, a lock).
* `source`: from where: `cli`, `web`, `api`, `worker`, `scheduler` or
`system`. `address` is the address of the web client.
* `action`: what. `core.AREA.VERB` for MAST (`core.user.add`), and
`PROVIDER.AREA.VERB` for a plugin.
* `object`: to what, as `KIND:NAME` (`user:bob`, `target:dp1`,
`job:ID`).
* `outcome`: `ok`, `denied` or `failed`.
* `detail`: what else, as JSON. The event of a job has its id.

An event is written in the same transaction as its change: if the
change fails, there is no event. A change to a configuration file is
recorded after the file is written.

## Read and export

On the command line:

    :::text
    mast audit list -s 7d -a 'core.user.*'
    mast audit list -u alice -O denied
    mast audit show -i 1234
    mast audit export -f jsonl --out audit-2026-12.jsonl -s 2026-12-01 -U 2027-01-01
    mast audit verify

A filter that ends with `*` matches what starts with it. `-s` (since)
and `-U` (until) take a date, a date and a time (UTC), or an age such as
`7d` or `12h`. An export writes the events that match, the oldest first,
as JSON lines or CSV, to a new file that only you can read. The export
is recorded.

The web GUI has the same on Admin → Audit: the filters, the detail and
the hashes of each event, Export, Verify the chain, and the state of
each destination. The API has `GET /api/v1/audit` (the same filters as
query parameters, with `next` for the next page), `/api/v1/audit/ID`,
`/api/v1/audit/export?format=jsonl|csv` and `/api/v1/audit/verify`.

`mast credentials audit` still shows the events of the credential
store only.

## The chain

Each event holds the hash of the event before it (`prev_hash`) and its
own hash: `sha256(prev_hash + the event as canonical JSON)`. The first
event follows 64 zeros. `mast audit verify` (or Verify the chain)
calculates each hash again. It finds an event that was changed, and an
event that was removed from the middle or from the end. It exits with 1
if the chain is broken, and says at which event.

The chain does not protect against everything. A user who can write to
the database can change an event and calculate the whole chain again.
A copy of the events outside MAST is the witness: send the events to
syslog or to a webhook. Each copy has the hashes, so you can compare
the copy with the chain at any time.

To check an export, calculate the hash of each event again: its `hash`
must be `sha256(prev_hash + canonical JSON)`, with its own `prev_hash`.
`mast.audit.digest` does this calculation. This finds an event that was
changed. An export without filters (or with only `-s` and `-U`) is one
piece of the chain: there, each event must also follow the one before
it (its `prev_hash` is the `hash` of the event before it), which finds
an event that was removed. An export with other filters (a user, an
action, an outcome) leaves out the events between, so its events do not
follow each other. To check that nothing is missing from such an
export, compare it with a full copy: a full export, or the copy at
syslog or at a webhook.

## Retention

The daily retention (see "Old jobs") removes the events older than
`[retention] audit_events_days` of `jobs.conf` (400 days). It removes
only the oldest events, so the rest stay one chain. Each prune records
`core.audit.prune`, with the number of events that it removed and the
hash of the last one (`last_hash`). `verify` starts from that hash.
Send the events to a destination that keeps them for longer if you
must keep them for longer.

## Syslog and webhooks

`etc/local/audit.conf` sends a copy of each event to syslog and to
webhooks (`mast config set -f audit`, or Admin → Configuration).

Syslog, as RFC 5424 with the event as JSON in the message:

    :::ini
    [syslog]
    enabled = true
    host = siem.example.com
    port = 6514
    # udp, tcp or tls
    protocol = tls
    ca_file = /etc/pki/siem-ca.pem

TCP and TLS put the length before each message (RFC 6587). The
severity is info for an event that is `ok`, and notice for `denied` and
`failed`. The facility is 13 (log audit) unless you set `facility`.

A webhook is a section of its own:

    :::ini
    [webhook.siem]
    url = https://siem.example.com/mast

MAST sends an HTTPS POST of `{"events": [...]}`, up to `[delivery]
batch` events at a time. The header `X-MAST-Signature` is `sha256=` and
the HMAC-SHA256 of the body, in hex. The receiver calculates the HMAC
of the body with the secret again, and compares the two in constant
time. The secret is the file `etc/local/audit-webhook-NAME.key`. MAST
makes it, readable only by its owner, the first time that it sends. To
choose the secret, put it in that file first. `mast audit webhooks`
shows each URL and its secret; it needs the permission to change the
configuration. The secret is never in a `.conf` file, so a support
bundle does not have it. Back it up with the other key files.

A worker (`mast worker`, or the one in `mastd`) sends the new events each
minute, in their order. Each destination has a cursor: the last event that it got. If a
destination does not answer, or answers with an error, MAST tries again
after 30 seconds, then after twice as long each time, up to
`[delivery] max_backoff_seconds` (one hour). No event is lost while a
destination is down, unless the retention removes it first. A new
destination gets every event that is kept, from the oldest.

`mast audit destinations` and Admin → Audit show, for each destination,
the last event that it got, how many events it must still get, and the
last error. The Overview shows a notice when a destination failed.

## For auditors

An auditor does not need to be an admin. Put the user in the group
`auditor`:

    :::text
    mast users add -u audrey -g auditor

The group `auditor` has the permission sets `viewer` and `auditor`. An
auditor can:

* read, export and verify the audit trail (`mast/core/read-audit`,
`show-audit`, `verify-audit`, `export-audit`);
* read every job, its events and its result;
* list the users, their tokens, the groups, the permission sets and the
effective permissions of a user, the stored credentials (never their
secrets), their uses, and the configuration;
* read everything that a viewer reads.

An auditor cannot change anything, and cannot see the secrets of the
webhooks.

A review of a period can start with these commands:

    :::text
    # Every change that was refused, and every failed login
    mast audit list -s 30d -O denied
    mast audit list -s 30d -a core.login -O failed
    # Who changed the permissions
    mast audit list -s 30d -a 'core.permission-set.*'
    mast audit list -s 30d -a 'core.group.*'
    # The chain, and an export for your records
    mast audit verify
    mast audit export -s 30d --out review.jsonl

# Logs

Each run of a MAST program writes its own log files, in the folder of
the day that it started:

    :::text
    var/log/<user>/<YYYYMMDD>/<logger>-<date and time>-<process id>.log

The level and the size of the logs are in `etc/local/logging.conf`
(`level`, `max_bytes`, `backup_count`). A log file is rolled over when
it reaches `max_bytes`. The daily retention deletes the log
files after `[retention] logs_days` of `jobs.conf` (30 days), and the
folders that they leave empty.

The web server also writes `var/log/flask.log`.

# Backups

Back up what is yours in the table of the MAST home:

* `etc/local`, with `jobs.key`, `server.key`, the secrets of the
webhooks of the audit trail (`audit-webhook-NAME.key`), the client
secret of single sign-on (`sso-client.secret`), and
`credentials.key` (keep that copy apart from the copy of the database),
* `etc/crypto`,
* `etc/crontab`, if you have one,
* `var/jobs` (SQLite), or the PostgreSQL database with `jobs.key`,
* `var/backups`, the backups of your appliances that commands take.

Without `jobs.key`, the jobs that wait in the queue cannot be run.
Without `credentials.key`, the stored credentials cannot be used.

# Upgrades

Install the new version next to the old one, and move your files to it:

1. Unzip the new version into a new folder, for example
`/opt/mast-new`.
2. Stop `mastd`, `mast web` and the workers. A worker that stops
gracefully finishes its running jobs first.
3. Copy `etc/local`, `etc/crypto`, `etc/crontab`, `var/jobs` and
`var/backups` from the old home to the new one.
4. Rename the folders, so that the new home has the old path, or change
the paths of your services.
5. Bring the tables up to date: `./mast jobs upgrade-db`. With
PostgreSQL, run it once, from one installation.
6. Start the services again.

Read the release notes first: "Changes that need your attention" lists
what can change for your scripts. Keep the old folder until you know
that the new version works.

Every program of one deployment (each `mast web`, `mast worker` and
`mastd` that uses the same database, on every machine and in every
container) must have the same packages: the same version of MAST and of
each plugin, and the same plugins. `mast jobs upgrade-db` records the
packages of the installation that runs it, and prints them. A web
server or a worker with other packages does not start, and says what
differs; a worker that runs when another set is recorded takes no more
jobs, and stops when its running jobs end. So upgrade every
installation of the deployment before you start any of them again. The
same holds for installing or removing a plugin.

## Going back

Take a backup of the database (and of `etc/local`) before an upgrade:
going back to it is the simplest way. Keep the output of `./mast jobs
upgrade-db --dry-run` from before the upgrade too: it has the revision
of the tables of core and of each plugin. Revision `0018` of core (the
roles, from 4.0.0-rc4) has no way back in place: `downgrade-db` refuses
to go back across it, before it changes any table, and the backup is the
only way. For an older revision, without a backup:

1. Stop the programs of MAST.
2. With the **new** version (it has the migrations to undo), take the
tables back: `./mast jobs downgrade-db -o PLUGIN -r REVISION -y` for each
plugin whose tables changed, then `./mast jobs downgrade-db -r REVISION
-y` for core, to the revisions from before the upgrade. What the newer
tables held is dropped.
3. Put the old folder back, run `./mast jobs upgrade-db` in it (it
changes no table; it records the old packages), and start the programs
again.

An upgrade from MAST 3.x cannot be taken back this way: keep the 3.x
installation and its database until 4.0 works.

# Recovery

**Restore a backup.** Stop every program of MAST. Put back `etc/local`
and the database (`var/jobs`, or the PostgreSQL database) from the same
backup: the keys in `etc/local` must be those that encrypted that
database. Put back `etc/crypto`, `etc/crontab` and `var/backups` too.
If the installation is newer than the backup, run `./mast jobs
upgrade-db`. Start the programs.

**A lost key.** MAST makes a missing key file again, so a lost key
shows up as data that cannot be read, not as a missing file:

* `credentials.key`: the stored credentials cannot be decrypted. Restore
the key from its backup. Without one, delete each stored credential and
add it again (`mast credentials delete`, `mast credentials add`); the
bindings and permissions refer to the name, so add them with the same
names.
* `jobs.key`: the jobs that wait and were queued with a secret cannot
run; cancel them and submit them again. Finished jobs keep their
results.
* `server.key`: every session of the web GUI ends; users log in again.
* A token file of a service account (`etc/local/tokens/NAME.token`):
`mast users rotate-token -u NAME` as an admin writes a new one.

**No admin can log in.** Only an admin can give an admin a new
password, and MAST has no other way to do it, on purpose: whoever
could reset the password of an admin without being one could take over
MAST. So an admin who forgot their password, and has no other admin to
help them, stays locked out. Prevent it the way IBM DataPower advises
for its own admin accounts: keep **two admins**.

* One admin for daily use.
* One **break-glass** admin, used only to recover the other. Give it a
long password, keep that password sealed (in a password vault or a
safe, with the procedure to use it), and never use it for anything
else. Each login, and each failed one, is in the audit trail, with the
address of the client: `mast audit list -a core.login -o user:NAME` shows
any use of it.

To recover: log in as the break-glass admin, give the daily admin a new
password (`mast users set-password -u alice -t`, so that they change it
at their next login), log out, and change the password of the
break-glass admin and seal it again.

**An admin is locked.** Five wrong passwords in a row lock a user for
15 minutes, and anyone who can reach the login page can type them, for
the admin too. Another admin unlocks them (Admin -> Users, Unlock), or,
on the MAST host, with the token of an admin (the break-glass admin, or
a service account that may run core.unlock-user):
`mast users unlock -u alice`. Their password stays. Keep the web UI
where only the people who use it can reach it, and look in
`mast.web.auth.log` for the address that locked them.

`mast users add-first-admin` makes an admin with no login only while no
enabled user may manage the users: after every admin was disabled or
deleted, not after a forgotten password.

**A failed upgrade of the tables.** `mast jobs upgrade-db` upgrades core
and then each plugin, one after the other. If one fails, it says why
and stops; what it upgraded before stays upgraded. Fix the cause and run
it again. A plugin whose tables are not up to date is left out
(`mast plugins list` says why) and core goes on. See "Going back" to
take the tables back instead.

**A plugin that does not load.** `mast plugins list` says why, and what
to do. Its targets, jobs, results and tables stay; its commands come
back when it loads again. `mast jobs purge-tables -o PLUGIN -y` drops
the tables of a plugin that you uninstalled for good.

# Support bundle

A support bundle is one zip file with what a support engineer first
asks about a MAST home. When you ask McIndi Solutions for support, make
a bundle first and send it with your request. Without a support
contract, you can keep a bundle as a snapshot of your home, to debug it
yourself or to compare it with a later one.

    :::bash
    ./mast support export                 # var/support/mast-support-HOST-TIME.zip
    ./mast support export -d 7            # the logs and the jobs of 7 days (3 by default, 30 at most)
    ./mast support export --no-logs -o /tmp/snapshot.zip

On the web GUI, Admin → Support downloads the same file. The web GUI
makes the bundle for the download and does not keep it.

The bundle has:

* `manifest.json`: when and by whom it was made, the version of MAST
  and of each plugin, the plugins that were left out, its files, and
  the parts that could not be read.
* `system.json`: the operating system, Python and its packages, the
  processors, the memory and the free disk space of the home.
* `config.json`: each option of `etc/default` and `etc/local` and the
  settings in the database, as `mast config list` shows them, and the
  names (not the content) of the files in `etc/local`.
* `health.json`: mastd, the workers, the revisions of the database, the
  jobs by status and command, the last failed jobs and their errors,
  the schedules, and how many targets, fleets and users there are.
* `targets.json`: each target with its kind and its last status (not
  its address).
* `crontab.txt`: `etc/crontab`, if there is one.
* `logs/`: the log files of the last days. Of a big file, only its end
  (2 MiB). The logs stop at 64 MiB; `manifest.json` says how many were
  left out.

The bundle has no key file, no token, no credential, no password or
password hash, and no parameter of a job. In the logs, the errors and
`etc/crontab`, MAST replaces with `**REDACTED**` what looks like a
password, a token, an authorization header, the password of a URL, a
private key, or a long base64 blob (the content of a file). On a
command line it replaces the whole value of `--password` and the like,
and of `-c` and `--credentials` (the credentials of an appliance, and
also the command of `mast schedules add`).

Even without secrets, the configuration and the logs tell much about
your network, your appliances and your users. Send a bundle only to the
support of McIndi Solutions. Do not attach it to a public issue, such
as an issue on GitHub: give the output of `mast version` and the lines
of the log that matter there instead.

`mast support export` needs no login, and it makes a bundle even if the
database does not answer (`manifest.json` then says what could not be
read). It reads only the files of the home, which the system user who
runs it can read already. The file that it writes can be read only by
its owner. MAST does not delete the files in `var/support`: delete them
when you no longer need them. On the web GUI, Admin → Support needs
`r` on `mast/core/export-support`; the admin set has it.

# Troubleshooting

**`This program of MAST has other packages than the programs of its
deployment`**: this installation has another version of MAST or of a
plugin, or another set of plugins, than the one that `mast jobs
upgrade-db` recorded. The message lists each difference. Install the
same packages here, or finish the upgrade (see "Upgrades").

**`MAST_HOME is not set and neither ... is in a MAST home`**: a program
of MAST was started outside its home without a launcher. Use the
launchers in `$MAST_HOME`, or set `MAST_HOME`.

**`mast web: The web GUI uses TLS (secure = true in server.conf), but
...`**: the web GUI has no certificate. See "TLS" above.

**`This request has no valid CSRF token. Reload the web GUI and try
again.`**: a page of the web GUI was open while the web server
restarted, or a script posts without the token. Reload the page.

**`No worker is running. The job waits until one starts`**: a job that
was submitted with `--detach` waits for a worker. Start `mast worker`
or `mastd`, or cancel the job with `mast jobs cancel`.

**A job is `lost`**: its worker stopped or could not reach the database
for longer than the lease. Look at the appliances, then run the command
again. `mast jobs show -j <id> -H` shows how far it got.

**The exit status of a command**: 0 if it succeeded, 1 if it failed on
some or all appliances, 2 for a bad option, 130 after Ctrl-C. See "The
status of a job".

**More detail**: set `level = 10` in the `[logging]` section of
`etc/local/logging.conf`, run the command again, and look at its log
files in today's folder of `var/log/<user>`. Lower the level again afterwards: level 10
logs much more.
