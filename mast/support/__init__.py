# -*- coding: utf-8 -*-
# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
_module_: `mast.support`

The support bundle: one zip file that says what a support engineer
first asks about a MAST home, so that it can be sent with a request for
support, or kept as a snapshot to compare with later.

It has:

* `README.txt`: what the bundle is, and who it is for.
* `manifest.json`: when and where it was made, the version of MAST and
  of each plugin, the plugins that were left out, and what is in it.
* `system.json`: the operating system, Python, the installed packages,
  the processors, the memory and the free disk space of the home.
* `config.json`: every option of etc/default and etc/local, with its
  value, its default and where the value comes from, and the settings
  in the database (`mast.config.settings`, which hides the secrets).
* `health.json`: mastd, the workers, the revisions of the tables, the
  jobs of the last days by status and command and the last failures,
  the schedules, and how many targets, fleets and users there are.
* `targets.json`: each target with its kind and its last status (not
  its address).
* `crontab.txt`: etc/crontab, if there is one.
* `logs/`: the log files of the last days (var/log), the end of each
  big one.

It has no secret: no key file, no token, no credential, no password
hash, and no parameter of a job. Each text in it goes through `redact`,
which also hides what looks like a password, a token, the password of a
URL, a private key or a long base64 blob (the content of a file that
was sent to an appliance). A part that cannot be read (a database that
does not answer, for example) is said in `manifest.json`; the rest of
the bundle is still made.

The configuration and the logs of a home can tell much about a
network even without secrets: the bundle is for the support of McIndi
Solutions, or for its owner, not for a public issue.
"""
import getpass
import io
import json
import os
import platform
import re
import shutil
import socket
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone

__all__ = ["DAYS", "MAX_DAYS", "README", "build", "default_path",
           "redact", "write"]

# The logs of how many days a bundle has, by default and at most
DAYS = 3
MAX_DAYS = 30
# The end of a log file bigger than this is taken, and the logs stop
# when they reach the total
FILE_BYTES = 2 * 1024 * 1024
TOTAL_BYTES = 64 * 1024 * 1024
# The last failed jobs in health.json
FAILURES = 50
# The longest error of a job in health.json
ERROR_CHARS = 1000

README = """\
MAST support bundle
===================

This file was made by `mast support export` or on Admin -> Support of
the web interface of MAST. It says what a support engineer first asks
about a MAST home: the versions, the system, the configuration, the
health of mastd, the workers and the jobs, and the logs of the last
days.

What it does not have: no key file, no token, no credential, no
password or password hash, and no parameter of a job. What looks like a
password, a token or a private key in a log is replaced with
**REDACTED**.

Even so, the configuration and the logs say much about your network
and your appliances: their names, the users who did what, and the
errors that they got. Send this file only to the support of McIndi
Solutions (as your support contract says), or keep it for yourself as
a snapshot of this home. Do not attach it to a public issue, such as an
issue on GitHub: give the output of `mast version` and the lines of
the log that matter there.

manifest.json lists what is in this bundle, and what could not be read.
"""

# What looks like a secret. Each pattern keeps its group 1 (the name
# and the separator) and replaces the rest
_SECRETS = [
    # 'password'='x' and the forms of mast.logging.RedactingFilter
    re.compile(r"(?i)('(?:password|credentials)'[ \t]*[=:,][ \t]*u?)"
               r"('[^'\n]*'|\[[^\]\n]*\])"),
    # password=x, "password": "x", token: x, Authorization: Basic x...
    # Never past the end of the line
    re.compile(r"(?i)\b((?:[a-z_]*password|passwd|passphrase|secret"
               r"|api[_-]?key|access[_-]?token|token|cookie|session"
               r"|authorization)[\"']?[ \t]*[=:][ \t]*)"
               r"(?!(?:true|false|null|none)\b)(\"[^\"\n]*\""
               r"|'[^'\n]*'|(?:basic|bearer|token)[ \t]+\S+"
               r"|[^\s,;&\"'}<]+)"),
    # An option of a command line, with its whole value as a shell
    # reads it ("a b", 'a b', a\ b): --password x, --api-token=x, and
    # the credentials of an appliance, -c user:password or
    # --credentials user:password (or their XOR form). -c is also the
    # command of mast schedules add: that is redacted too
    re.compile(r"(?i)((?<!\S)(?:--?[\w-]*(?:password|passwd|passphrase"
               r"|secret|token|credentials?)[\w-]*|-c)(?:=|[ \t]+))"
               r"((?:\"(?:[^\"\\\n]|\\.)*\"?|'[^'\n]*'?|\\.|[^\s\"'\\-])"
               r"(?:\"(?:[^\"\\\n]|\\.)*\"?|'[^'\n]*'?|\\.|[^\s\"'\\])*)"),
    # A password in XML: <password>x</password>, <dp:Password>
    re.compile(r"(?i)(<(?:[\w-]+:)?(?:password|passphrase|secret)\b[^>]*>)"
               r"[^<]*"),
]
_ALONE = [
    # The tokens of MAST: mast_ID_SECRET
    re.compile(r"\bmast_\d+_[A-Za-z0-9_-]{16,}"),
    # A bearer or basic credential without a name before it
    re.compile(r"(?i)\b(?:basic|bearer)\s+[A-Za-z0-9+/=._~-]{12,}"),
    # A private key
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?"
               r"(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
]
_SCHEME_CHARS = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+.-")
_LETTERS = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")


def _url_passwords(text):
    """`text` with the password of each `scheme://user:password@` URL
    replaced with `**REDACTED**`. It looks for each `://` and scans
    around it, and each character is scanned a few times at most, so
    the time is linear in the length of `text` (a pattern with
    unbounded parts is not, and a bound on its parts would leave the
    URLs with a longer scheme or user unredacted)."""
    found = []
    done = 0
    at = text.find("://")
    while at != -1:
        # The scheme: letters, digits and + . - back from "://", from its
        # first letter
        start = at
        while start > done and text[start - 1] in _SCHEME_CHARS:
            start -= 1
        while start < at and text[start] not in _LETTERS:
            start += 1
        end = at + 3
        if start < at:
            # The user, up to the colon
            while end < len(text) and text[end] not in ":/@" \
                    and not text[end].isspace():
                end += 1
            if end < len(text) and text[end] == ":":
                end += 1
                begin = end
                # The password, up to the "@"
                while end < len(text) and text[end] not in "@/" \
                        and not text[end].isspace():
                    end += 1
                if end > begin and end < len(text) and text[end] == "@":
                    found.append(text[done:begin])
                    found.append(REDACTED)
                    done = end
                    at = end - 3
        at = text.find("://", at + 3)
    if not found:
        return text
    found.append(text[done:])
    return "".join(found)


# The content of a file sent to an appliance, a key or a backup
_BLOB = re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")
REDACTED = "**REDACTED**"
# The most of a text that redact() reads. A log tail is at most
# FILE_BYTES bytes (so at most that many characters), and the other
# callers pass an error, a command output or a transcript line: twice
# FILE_BYTES leaves room.
MAX_REDACT_CHARS = 2 * FILE_BYTES
TRUNCATED = "\n**TRUNCATED**"


def _cut(text):
    """`text` up to the last line break (or else the last space) before
    `MAX_REDACT_CHARS`: whole lines only, so that no secret is cut in
    the middle and left half unmasked. A text with no break before the
    limit (one long token) is dropped, which fails closed."""
    head = text[:MAX_REDACT_CHARS + 1]
    for breaks in ("\n", " \t"):
        at = max(head.rfind(mark) for mark in breaks)
        if at != -1:
            return head[:at]
    return ""


def redact(text):
    """
    _function_: `mast.support.redact(text)`

    `text` with what looks like a secret replaced with `**REDACTED**`:
    a password, a token, a cookie or an authorization after its name,
    a token of MAST, the password of a URL, a private key, and a long
    base64 blob (the content of a file). A text of more than
    `MAX_REDACT_CHARS` characters is cut before its last line break
    within that limit, and then redacted, and ends with `**TRUNCATED**`
    (added after the redaction).
    """
    if not text:
        return text
    cut = len(text) > MAX_REDACT_CHARS
    if cut:
        text = _cut(text)
    for pattern in _SECRETS:
        text = pattern.sub(lambda m: m.group(1) + REDACTED, text)
    for pattern in _ALONE:
        text = pattern.sub(REDACTED, text)
    text = _url_passwords(text)
    text = _BLOB.sub(lambda m: "**REDACTED {} characters**".format(
        len(m.group(0))), text)
    return text + TRUNCATED if cut else text


def _home():
    from mast import config
    return config.MAST_HOME


def _now():
    return datetime.now(timezone.utc)


def _iso(value):
    return value.isoformat() if value is not None else None


def default_path(at=None):
    """
    _function_: `mast.support.default_path(at=None)`

    Where `mast support export` writes a bundle by default:
    `$MAST_HOME/var/support/mast-support-HOST-YYYYmmdd-HHMMSS.zip`.
    """
    at = at or _now()
    host = re.sub(r"[^A-Za-z0-9.-]", "-", socket.gethostname()) or "host"
    return os.path.join(_home(), "var", "support", "mast-support-{}-{}.zip"
                        .format(host, at.strftime("%Y%m%d-%H%M%S")))


class _Bundle(object):
    """The parts of a bundle as they are made, and what failed."""

    def __init__(self, archive):
        self.archive = archive
        self.contents = []
        self.problems = []

    def add(self, name, text, what):
        data = text.encode("utf-8")
        self.archive.writestr(name, data)
        self.contents.append({"name": name, "bytes": len(data),
                              "what": what})

    def add_json(self, name, value, what):
        self.add(name, json.dumps(value, indent=2, sort_keys=True,
                                  default=str) + "\n", what)

    def part(self, name, function):
        """The result of `function()`, or None if it failed: then the
        failure is a problem of the bundle."""
        try:
            return function()
        except Exception as exc:
            self.problems.append("{}: {}: {}".format(
                name, type(exc).__name__, redact(str(exc))[:ERROR_CHARS]))
            return None


def _versions():
    from mast import __version__, plugins
    found = {"mast": __version__, "plugins": [], "left_out": []}
    for name, manifest in sorted(plugins.manifests().items()):
        found["plugins"].append({"name": name, "title": manifest.title,
                                 "version": manifest.version})
    for item in plugins.failures():
        found["left_out"].append({
            "name": item.name, "problem": str(item.problem),
            "reason": redact(str(item.reason)), "fix": str(item.fix or "")})
    return found


def _packages():
    from importlib import metadata
    found = {}
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        if name:
            found[name] = dist.version
    return dict(sorted(found.items(), key=lambda i: i[0].lower()))


def _memory():
    try:
        with open("/proc/meminfo") as handle:
            lines = dict(line.split(":", 1) for line in handle)
    except OSError:
        return None
    return {k: lines[k].strip() for k in ("MemTotal", "MemAvailable",
                                          "SwapTotal", "SwapFree")
            if k in lines}


def _system():
    home = _home()
    disk = shutil.disk_usage(home)
    found = {
        "hostname": socket.gethostname(),
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "python": sys.version,
        "python_executable": sys.executable,
        "processors": os.cpu_count(),
        "memory": _memory(),
        "home": home,
        "home_disk": {"total": disk.total, "used": disk.used,
                      "free": disk.free},
        "timezone": time.strftime("%Z %z"),
        "user": getpass.getuser(),
    }
    if hasattr(os, "getloadavg"):
        found["load"] = os.getloadavg()
    found["packages"] = _packages()
    return found


def _config():
    from mast.config import settings
    found = {"files": [e.json() for e in settings.entries()]}
    found["database"] = [e.json() for e in settings.database_entries()]
    # The names in etc/local, not their content: the keys are there
    local = os.path.join(_home(), "etc", "local")
    found["local_files"] = sorted(os.listdir(local)) if os.path.isdir(
        local) else []
    return found


def _daemon():
    from mast._daemon.daemon import alive
    pidfile = os.path.join(_home(), "var", "run", "mastd.pid")
    found = {"pidfile": os.path.exists(pidfile), "pid": None,
             "running": False}
    if found["pidfile"]:
        with open(pidfile) as handle:
            text = handle.read().strip()
        if text.isdigit():
            found["pid"] = int(text)
            found["running"] = alive(found["pid"])
    return found


def _rows(sql, **params):
    from sqlalchemy import text
    from mast.jobs import db
    with db.engine().connect() as connection:
        return [dict(row._mapping)
                for row in connection.execute(text(sql), params)]


def _select(columns, *where, group=(), order=None, limit=None):
    from sqlalchemy import select
    from mast.jobs import db
    query = select(*columns).where(*where)
    if group:
        query = query.group_by(*group).order_by(*group)
    if order is not None:
        query = query.order_by(order)
    if limit:
        query = query.limit(limit)
    with db.session(write=False) as session:
        return [dict(row._mapping) for row in session.execute(query)]


def _health(bundle, days):
    from sqlalchemy import func
    from mast.jobs import db, schemas
    from mast.jobs.models import Job
    count = func.count().label("jobs")
    since = _now() - timedelta(days=days)
    found = {"days": days}
    found["daemon"] = bundle.part("mastd", _daemon)
    found["database"] = bundle.part("database", lambda: {
        "dialect": db.engine().dialect.name,
        "revisions": schemas.revisions(db.engine())})
    found["workers"] = bundle.part("workers", lambda: _rows(
        "SELECT id, hostname, pid, concurrency, started_at, last_seen_at "
        "FROM workers ORDER BY last_seen_at DESC"))
    found["jobs_by_status"] = bundle.part("jobs", lambda: _select(
        [Job.status, count], Job.created_at >= since, group=[Job.status]))
    found["jobs_by_command"] = bundle.part("jobs", lambda: _select(
        [Job.command, Job.status, count], Job.created_at >= since,
        group=[Job.command, Job.status]))
    failures = bundle.part("failed jobs", lambda: _select(
        [Job.id, Job.command, Job.status, Job.submitted_by, Job.created_at,
         Job.finished_at, Job.error],
        Job.created_at >= since,
        Job.status.in_(("failed", "partial", "cancelled")),
        order=Job.created_at.desc(), limit=FAILURES))
    for row in failures or ():
        row["error"] = redact((row["error"] or "")[:ERROR_CHARS])
    found["recent_failures"] = failures
    found["schedules"] = bundle.part("schedules", lambda: _rows(
        "SELECT name, command, cron, enabled FROM schedules ORDER BY name"))
    found["counts"] = bundle.part("counts", lambda: {
        table: _rows("SELECT COUNT(*) AS n FROM {}".format(table))[0]["n"]
        for table in ("targets", "fleets", "users", "credentials",
                      "permission_sets", "user_groups", "api_tokens")})
    return found


def _targets():
    rows = _rows(
        "SELECT t.name, t.kind, l.ok, l.collected_at, l.last_ok_at, "
        "l.fleet, l.error FROM targets t LEFT JOIN monitor_latest l ON "
        "l.target_id = t.id ORDER BY t.name")
    for row in rows:
        row["error"] = redact((row["error"] or "")[:ERROR_CHARS]) or None
    return rows


def _crontab():
    path = os.path.join(_home(), "etc", "crontab")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as handle:
        return redact(handle.read())


def _log_files(days):
    """The log files changed in the last `days` days, the newest
    first."""
    root = os.path.join(_home(), "var", "log")
    cutoff = time.time() - days * 86400
    found = []
    for directory, _, names in os.walk(root):
        for name in names:
            path = os.path.join(directory, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            changed = os.path.getmtime(path)
            if changed >= cutoff:
                found.append((changed, path))
    found.sort(reverse=True)
    return root, [path for _, path in found]


def _tail(path, size):
    with open(path, "rb") as handle:
        handle.seek(0, io.SEEK_END)
        length = handle.tell()
        start = max(0, length - size)
        handle.seek(start)
        data = handle.read()
    text = data.decode("utf-8", errors="replace")
    if start:
        # Not half a line
        text = text.split("\n", 1)[-1]
        text = "[The first {} bytes of this file are left out.]\n{}".format(
            start, text)
    return text


def _logs(bundle, days):
    root, paths = _log_files(days)
    total = 0
    left_out = 0
    for path in paths:
        if total >= TOTAL_BYTES:
            left_out += 1
            continue
        try:
            text = redact(_tail(path, FILE_BYTES))
        except OSError as exc:
            bundle.problems.append("logs: {}: {}".format(path, exc))
            continue
        name = "logs/" + os.path.relpath(path, root).replace(os.sep, "/")
        bundle.add(name, text, "a log file")
        total += len(text)
    if left_out:
        bundle.problems.append(
            "logs: {} older log files are left out: the logs reached {} "
            "MiB".format(left_out, TOTAL_BYTES // (1024 * 1024)))


def build(target, days=DAYS, logs=True, by=None):
    """
    _function_: `mast.support.build(target, days=DAYS, logs=True,
    by=None)`

    Write a support bundle to the binary file object `target`, with the
    logs and jobs of the last `days` days (1 to `MAX_DAYS`), and without
    the logs if `logs` is false. `by` is the name of who asked for it.
    Return its manifest.
    """
    if not isinstance(days, int) or isinstance(days, bool) or not (
            1 <= days <= MAX_DAYS):
        raise ValueError("The days must be a whole number from 1 to {}."
                         .format(MAX_DAYS))
    at = _now()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        bundle = _Bundle(archive)
        bundle.add("README.txt", README, "what this bundle is")
        versions = bundle.part("versions", _versions)
        system = bundle.part("system", _system)
        if system is not None:
            bundle.add_json("system.json", system, "the system and Python")
        found = bundle.part("config", _config)
        if found is not None:
            bundle.add_json("config.json", found, "the configuration")
        bundle.add_json("health.json", _health(bundle, days),
                        "mastd, the workers, the database and the jobs")
        found = bundle.part("targets", _targets)
        if found is not None:
            bundle.add_json("targets.json", found,
                            "the targets and their last status")
        found = bundle.part("crontab", _crontab)
        if found is not None:
            bundle.add("crontab.txt", found, "etc/crontab")
        if logs:
            bundle.part("logs", lambda: _logs(bundle, days))
        manifest = {
            "made_at": _iso(at),
            "made_by": by,
            "hostname": socket.gethostname(),
            "home": _home(),
            "days": days,
            "logs": bool(logs),
            "versions": versions,
            "contents": list(bundle.contents),
            "problems": bundle.problems,
        }
        archive.writestr("manifest.json", json.dumps(
            manifest, indent=2, sort_keys=True, default=str) + "\n")
    _record(by, days, logs, manifest)
    return manifest


def _record(by, days, logs, manifest):
    """Record the bundle in the audit trail. A bundle is made also when
    the database cannot be used: then the log says so."""
    try:
        from mast import audit
        audit.record("core.support.export", "support:bundle",
                     principal=by or None, days=days, logs=bool(logs),
                     parts=len(manifest["contents"]),
                     problems=len(manifest["problems"]))
    except Exception:
        from mast.logging import make_logger
        make_logger("mast.audit").warning(
            "The support bundle was not recorded in the audit trail")


def write(path=None, days=DAYS, logs=True, by=None):
    """
    _function_: `mast.support.write(path=None, days=DAYS, logs=True,
    by=None)`

    Write a support bundle to the file `path` (`default_path()` if
    None), which only its owner may read. Return `(path, manifest)`.
    An existing file is not overwritten.
    """
    path = os.path.abspath(path or default_path())
    if os.path.exists(path):
        raise ValueError("{} exists already.".format(path))
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=directory, suffix=".part")
    try:
        with os.fdopen(handle, "wb") as target:
            manifest = build(target, days=days, logs=logs, by=by)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
    return path, manifest
