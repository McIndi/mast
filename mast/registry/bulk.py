# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
_module_: `mast.registry.bulk`

Add many `endpoint` targets (TCP or TLS ports that belong to no plugin)
in one step, from a text or CSV file of `host:port` lines
(`mast targets add-endpoints`).

A line is `host:port`, `[v6address]:port`, or `host,port` (a CSV with
`host` and `port` as its first two columns, and a header row that says
so). Empty lines and lines that start with `#` are skipped. Each target
is named `host:port`.

Every line is checked before one target is added, and a file with one
bad line adds nothing: a name that is taken, a line twice, a host that
is not a hostname or an address, a port out of range, and an address
that `[probe] allow` of crypto.conf does not allow (a loopback,
link-local, multicast or unspecified one: `mast.crypto.probe.check_endpoint`).
The registry checks that last rule again when it adds each target, so
this module widens nothing. The user needs `w` on every new target.
"""
import csv
import io

from mast import registry

__all__ = ["parse", "check", "add_endpoints", "MAX_LINES", "BulkError"]

# More than this is a mistake (a scan list, not a set of targets)
MAX_LINES = 1000


class BulkError(registry.RegistryError):
    """The file has lines that cannot be added: the message names each
    one, by its line number."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__("Nothing was added. {} line(s) cannot be "
                         "added:\n{}".format(
                             len(problems), "\n".join(
                                 "  line {}: {}".format(n, why)
                                 for n, why in problems)))


def _split(line):
    """`(host, port text)` of one line. Raises `ValueError` with the
    reason for a line that has no such form (a bracket that is not
    closed, a CSV row that cannot be read)."""
    if "," in line:
        try:
            cells = next(csv.reader([line], strict=True))
        except csv.Error as exc:
            raise ValueError("the CSV row cannot be read: {}".format(exc))
        host = cells[0].strip()
        port = cells[1].strip() if len(cells) > 1 else ""
        if not port:
            host, _, port = host.rpartition(":")
    else:
        host, _, port = line.rpartition(":")
    host, port = host.strip(), port.strip()
    if host.startswith("[") != host.endswith("]") or \
            host.count("[") > 1 or host.count("]") > 1 or (
                "[" in host.strip("[]") or "]" in host.strip("[]")):
        raise ValueError("{!r} has a bracket that is not closed".format(host))
    return host, port


def parse(text):
    """
    _function_: `mast.registry.bulk.parse(text)`

    `([(line number, host, port)], [(line number, why)])` of the text of
    a file: the lines that are `host:port` (or `host,port`), and those
    that are not. Does not look at the network. Raises `BulkError` for a
    file of more than `MAX_LINES` lines.
    """
    found, problems = [], []
    for number, raw in enumerate(io.StringIO(text), 1):
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith("#"):
            continue
        try:
            host, port = _split(line)
        except ValueError as exc:
            problems.append((number, str(exc)))
            continue
        host = host.strip("[]")
        if not found and not problems and host.lower() == "host" \
                and port.lower() == "port":
            continue
        if not registry.is_address(host):
            problems.append((number, "{!r} is not a hostname or an IP "
                                     "address".format(host)))
        elif not port.isdigit() or not 0 < int(port) < 65536:
            problems.append((number, "{!r} is not a port (1 to 65535)"
                             .format(port)))
        else:
            found.append((number, host, int(port)))
    if len(found) + len(problems) > MAX_LINES:
        raise BulkError([(MAX_LINES + 1, "the file has more than {} lines"
                          .format(MAX_LINES))])
    return found, problems


def _name(host, port):
    return "{}:{}".format("[{}]".format(host) if ":" in host else host, port)


def _authorize(principal, names):
    """`[(line, why)]` for each new target that `principal` may not add
    (`mast.registry.auth.authorize_resources`, which says nothing of the
    targets that exist)."""
    if principal is None:
        return []
    from mast.jobs.auth import Denied
    from mast.registry import auth
    try:
        auth.authorize_resources(principal,
                                 new_targets=[n for _, n in names])
        return []
    except Denied:
        pass
    # One by one, to tie each refusal to its line
    found = []
    for number, name in names:
        try:
            auth.authorize_resources(principal, new_targets=[name])
        except Denied:
            found.append((number, "you may not add the target {}".format(
                name)))
    return found or [(names[0][0], "you may not add these targets")]


def check(entries, problems=(), networks=None, principal=None):
    """
    _function_: `mast.registry.bulk.check(entries, problems=(),
    networks=None, principal=None)`

    Check the `entries` of `parse` (`networks` is not used now: `registry.check_new` reads `[probe] allow`), in this order: the file itself (a
    line twice), then what `principal` may add (`w` on each new target:
    a refusal comes before anything about the registry, so that the
    answer does not tell a user what exists outside their scope), then
    the names that are taken and `mast.crypto.probe.check_endpoint`.
    Returns `[(name, host, port, line)]`, or raises `BulkError` for all
    the `problems` of every step.
    """
    problems = list(problems)
    seen, unique = {}, []
    for number, host, port in entries:
        name = _name(host, port)
        if name in seen:
            problems.append((number, "{} is on line {} too".format(
                name, seen[name])))
            continue
        seen[name] = number
        unique.append((number, host, port, name))
    refused = _authorize(principal, [(n, name) for n, _, _, name in unique])
    if refused:
        # Nothing about the registry before the user may add
        raise BulkError(sorted(problems + refused))
    good = []
    for number, host, port, name in unique:
        # What `add` checks before it writes: the same, with no write
        try:
            registry.check_new(name, "endpoint", host, {"port": port})
        except registry.RegistryError as exc:
            problems.append((number, str(exc)))
            continue
        good.append((name, host, port, number))
    if problems:
        raise BulkError(sorted(problems))
    return good


def add_endpoints(text, principal=None, dry_run=False, notes=""):
    """
    _function_: `mast.registry.bulk.add_endpoints(text, principal=None,
    dry_run=False, notes="")`

    Add an `endpoint` target for each `host:port` line of `text`, named
    `host:port`, and return the names. A dry run and a real run check
    the same (`check`). The targets are added in one transaction
    (`mast.registry.add_many`): all of them or none. Raises `BulkError`
    (nothing is added) with a line number for each problem, also for one
    that shows only when the targets are written.
    """
    entries, problems = parse(text)
    good = check(entries, problems, principal=principal)
    if not good:
        raise BulkError([(1, "the file has no host:port line")])
    if not dry_run:
        lines = {name: number for name, _, _, number in good}
        try:
            registry.add_many([(name, "endpoint", host, {"port": port},
                                notes) for name, host, port, _ in good])
        except registry.RegistryError as exc:
            # The name that failed leads the message
            name = next((n for n in lines if str(exc).startswith(n)), None)
            raise BulkError([(lines.get(name, good[0][3]), str(exc))]) \
                from None
    return [name for name, _, _, _ in good]
