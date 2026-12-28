# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
_module_: `mast.crypto.page`

The Crypto page of the web UI: the crypto inventory and its posture.
It has five views, which its script (`static/crypto.js`) fills from
these routes:

* `GET /api/v1/crypto/overview`: the posture of each appliance (score,
findings by severity, nearest expiry, last snapshot), the
certificates that expire in the next 12 months, the PQC readiness of
each appliance (firmware, profiles, probe), the schedules of the
inventory, and what the user may do.
* `GET /api/v1/crypto/inventory`: the certificates, keys, identities,
trust stores, TLS profiles, passwords and files of the newest snapshot
of each appliance.
* `GET /api/v1/crypto/assets/<id>`: one asset with its native record
(the configuration of the object, without secrets), its facts, what it
uses, what uses it, its findings, and for a certificate the tree of
what breaks if it expires.
* `GET /api/v1/crypto/findings`: the findings of the newest snapshots
and the MAST self-checks, with the exceptions that cover them, and the
rules.
* `GET|POST /api/v1/crypto/exceptions`, `DELETE
/api/v1/crypto/exceptions/<id>`: the exceptions; adding or removing
one needs `manage-exception` (an admin).
* `GET /api/v1/crypto/export?format=cbom|xlsx|csv|endpoints-csv`: the newest
snapshot that worked of each appliance as a download, as
`mast crypto export` writes it.
* `GET /api/v1/crypto/snapshots?appliance=NAME`: the snapshots of an
appliance, and `GET /api/v1/crypto/diff?from=ID&to=ID` what changed
between two of them.
* `POST /api/v1/crypto/run`: `{targets: {TARGET: CREDENTIAL}}`, an
operator runs the inventory now, each target with a stored credential
for collecting that is bound to it: one job for each credential.
(`{credential}` alone runs every target with that one.)
* `POST /api/v1/crypto/schedule`: `{targets: {TARGET: CREDENTIAL},
hour}`, an admin makes (or changes) a schedule for each credential,
`crypto-inventory-CREDENTIAL`, which reads its targets each day. The
schedules of the page that no target uses any more, and the old
`crypto-inventory` of every target, are turned off.
* `GET /api/v1/crypto/probes`: the newest TLS probe of each port.
`POST /api/v1/crypto/probe`: an operator probes every appliance now
(no credential needed). `POST /api/v1/crypto/probe-schedule`: an admin
makes the weekly schedule `crypto-probe`.

It reads the normalized records of the inventory (`mast.crypto.models`);
of a native record, it shows the configuration as it is, and reads the
firmware of a snapshot for the PQC readiness.

A snapshot has no secret, so no answer has one. A viewer does not see
the names of the stored credentials.
"""
from datetime import datetime, timedelta, timezone

import flask
from sqlalchemy import func, select

from mast.jobs.auth import Forbidden
from mast.web.page import MAX_ROW_ID, Page, json_object

from mast.crypto.models import (
    CryptoAsset, CryptoCertificate, CryptoEndpoint, CryptoKeyDetails,
    CryptoRelation, CryptoTLS)

from mast.crypto import posture
from mast.crypto.models import CryptoFinding, CryptoSnapshot
from .rules import RULES, SEVERITIES, _load

__all__ = ["page", "COMMAND", "SCHEDULE", "PROBE_COMMAND", "PROBE_SCHEDULE"]

COMMAND = "core.crypto-inventory"
# What reads the endpoints every day: the collector itself, which needs
# no stored credential (an inventory without one cannot be scheduled)
ENDPOINT_COMMAND = "core.crypto-collect-endpoint"
SCHEDULE = "crypto-inventory"
# The schedule of the endpoints: not SCHEDULE + "-" + a name, which is
# the schedule of a credential of that name
ENDPOINT_SCHEDULE = "crypto-endpoint-inventory"
PROBE_COMMAND = "core.crypto-probe"
PROBE_SCHEDULE = "crypto-probe"
# Sunday at 03:00
PROBE_CRON = "0 3 * * 0"
# The certificates of the expiry timeline: those that end within this
EXPIRY_DAYS = 365
MAX_SNAPSHOTS = 200
# The depth of "what breaks if this expires"
BREAK_DEPTH = 8

# What the software of a target can do for PQC (Collector.support):
# choose its groups, a preview, a hybrid group by default only, nothing
SUPPORT_LEVELS = ("control", "preview", "default-only", "none", "unknown")

# The kind of the inventory of each role; a listener or a service is a
# "user"
KINDS = {
    "certificate": "certificate", "private-key": "key", "secret-key": "key",
    "identity": "credential", "trust-store": "credential",
    "password": "alias", "tls-server": "profile", "tls-client": "profile",
    "file": "file",
}
_INVENTORY = tuple(KINDS)

blueprint = flask.Blueprint(
    "crypto_page", __name__, template_folder="templates",
    static_folder="static", static_url_path="/static/crypto")


def _user():
    return flask.g.mast_user


def _now():
    return datetime.now(timezone.utc)


def _iso(value):
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return value


def _error(status, message):
    return flask.jsonify({"error": message}), status


def _may(action):
    from mast.jobs import auth
    from mast.web.auth import principal
    return auth.may(principal(), action)


def _readable():
    """The ids of the targets whose crypto data the user of the request
    may read, or None for every target (see
    `mast.crypto.posture.readable_targets`)."""
    from mast.web.auth import principal
    if "mast_crypto_readable" not in flask.g:
        flask.g.mast_crypto_readable = posture.readable_targets(principal())
    return flask.g.mast_crypto_readable


def _may_read(target_id):
    allowed = _readable()
    return allowed is None or target_id in allowed


def _names():
    """Every registered target that has a crypto collector and whose
    crypto data the user may read, by id."""
    from mast import registry

    from .inventory import collector_of
    return {t.id: t for t in registry.list_targets()
            if collector_of(t) is not None and _may_read(t.id)}


def _has_probes():
    """Whether the user may read a probe result (of a target, or of a
    host:port that is no target): the export has rows for it even when
    no snapshot worked."""
    from mast.crypto.probe import latest_results
    return any(item["target_id"] is None or _may_read(item["target_id"])
               for item in latest_results())


def _latest(session, ok=True):
    """The newest snapshot of each target that the user may read."""
    return {target: snapshot for target, snapshot in
            posture.latest_snapshots(session, ok=ok).items()
            if _may_read(target)}


class _Records(object):
    """The normalized records of some snapshots, as the page reads them."""

    def __init__(self, session, snapshot_ids):
        ids = list(snapshot_ids) or [0]

        def by_asset(model):
            return {r.asset_id: r for r in session.scalars(
                select(model).where(model.snapshot_id.in_(ids)))}
        self.assets = {a.id: a for a in session.scalars(
            select(CryptoAsset).where(CryptoAsset.snapshot_id.in_(ids))
            .order_by(CryptoAsset.scope, CryptoAsset.native_class,
                      CryptoAsset.name, CryptoAsset.id))}
        self.certificates = by_asset(CryptoCertificate)
        self.keys = by_asset(CryptoKeyDetails)
        self.tls = by_asset(CryptoTLS)
        self.endpoints = by_asset(CryptoEndpoint)
        # Whether each listener really listens: its state, or else the
        # network of its target
        from . import listening
        target_of = dict(session.execute(
            select(CryptoSnapshot.id, CryptoSnapshot.target_id)
            .where(CryptoSnapshot.id.in_(ids))).all())
        networks = listening.networks_of(target_of.values())
        self.listening = {}
        for asset in self.assets.values():
            if asset.role != "listener":
                continue
            endpoint = self.endpoints.get(asset.id)
            self.listening[asset.id] = listening.verdict(
                asset.state, asset.state_reason,
                endpoint.address if endpoint else None,
                endpoint.port if endpoint else None,
                networks.get(target_of.get(asset.snapshot_id)))
        self.uses, self.used_by = {}, {}
        for relation in session.scalars(
                select(CryptoRelation)
                .where(CryptoRelation.snapshot_id.in_(ids))
                .order_by(CryptoRelation.id)):
            self.uses.setdefault(relation.source_id, []).append(
                (relation.target_id, relation.via or relation.type))
            self.used_by.setdefault(relation.target_id, []).append(
                (relation.source_id, relation.via or relation.type))

    def linked(self, asset, *types, users=False):
        """The names of the assets that `asset` is linked to (that are
        linked to it, if `users`) by a relation whose via or type is one
        of `types` (any, if none)."""
        links = (self.used_by if users else self.uses).get(asset.id, ())
        return ", ".join(sorted({self.assets[i].name for i, via in links
                                 if i in self.assets
                                 and (not types or via in types)}))


def _detail(records, asset):
    """One line about an asset, for the inventory table."""
    cert = records.certificates.get(asset.id)
    if cert is not None:
        key = "{} {}".format(cert.key_alg or "", cert.key_bits or "").strip()
        return "{} · {} · {}".format(cert.subject or "", key,
                                     cert.sig_alg or "")
    key = records.keys.get(asset.id)
    if key is not None:
        parts = ["{} {}".format(key.algorithm or "", key.bits or
                                key.curve or "").strip(),
                 key.path or records.linked(asset, "Filename", "stored-in")]
        return " · ".join(p for p in parts if p)
    tls = records.tls.get(asset.id)
    if tls is not None:
        parts = [", ".join(p.replace("TLSv", "TLS ").replace("SSLv3", "SSL 3.0")
                           for p in tls.protocols or ()),
                 records.linked(asset, "presents", "trusts", "Idcred",
                                "Valcred")]
        return " · ".join(p for p in parts if p)
    if asset.role == "identity":
        return " · ".join("{} {}".format(label, records.linked(asset, via))
                          for via, label in (("Key", "key"),
                                             ("Certificate", "certificate"))
                          if records.linked(asset, via))
    if asset.role == "trust-store" and records.linked(asset):
        return "certificates {}".format(records.linked(asset))
    return ""


def _asset_json(asset, appliance=None, via=None, records=None):
    found = {"id": asset.id, "domain": asset.scope,
             "class": asset.native_class or asset.role, "name": asset.name,
             "role": asset.role, "state": asset.state,
             "state_reason": asset.state_reason,
             "kind": KINDS.get(asset.role, "user"), "appliance": appliance,
             "via": via}
    if records is not None and asset.id in records.listening:
        # A listener: whether it really listens (mast.crypto.listening)
        found["listening"], found["listening_why"] = \
            records.listening[asset.id]
    return found


def _cert_json(cert):
    if cert is None:
        return None
    return {"subject": cert.subject, "issuer": cert.issuer,
            "serial": cert.serial, "sig_alg": cert.sig_alg,
            "key_alg": cert.key_alg, "key_bits": cert.key_bits,
            "curve": cert.curve, "not_before": _iso(cert.not_before),
            "not_after": _iso(cert.not_after), "sans": cert.sans or [],
            "self_signed": cert.self_signed, "sha256": cert.sha256}


@blueprint.get("/crypto")
def crypto_page():
    """
    _function_: `mast.crypto.page.crypto_page()`

    The Crypto page.

    Exposed at: `/crypto` via GET
    """
    from mast.jobs import db
    with db.session(write=False) as session:
        exportable = bool(_latest(session)) or _has_probes()
    return flask.render_template("crypto.html", exportable=exportable)


# The overview
# ============

def _schedules(*commands):
    """The schedules of `commands` (default: the inventory, and the
    reading of the endpoints)."""
    from mast.jobs import db
    from mast.jobs.models import Schedule
    commands = commands or (COMMAND, ENDPOINT_COMMAND)
    with db.session(write=False) as session:
        rows = session.scalars(select(Schedule).where(
            Schedule.command.in_(commands)).order_by(Schedule.name))
        may = _may("submit")
        return [{"name": row.name, "enabled": row.enabled, "cron": row.cron,
                 "credential": (row.params or {}).get("credential")
                 if may else None,
                 "targets": _targets_of(row) if may else None}
                for row in rows]


def _targets_of(row):
    """The targets that a schedule of the page reads if it runs now: its
    own, or those that the inventory finds (every target, those of its
    credential)."""
    params = row.params or {}
    if params.get("targets") or params.get("appliances"):
        return list(params.get("targets") or params.get("appliances"))
    if row.command == ENDPOINT_COMMAND:
        from mast import registry
        return [t.name for t in registry.list_targets()
                if t.kind == "endpoint"]
    from .inventory import Inventory
    try:
        return list(Inventory(**params).targets)
    except Exception:
        return []


def _usable(targets):
    """The stored credentials for collecting that the user of the request
    may use on each target, `{name: [credential names]}`: those bound to
    the target. Empty when the store cannot be read."""
    from mast.credentials import store
    from mast.jobs import auth
    from mast.web.auth import principal
    who = principal()
    try:
        every = [c for c in store.list_credentials()
                 if c.purpose == store.COLLECT]
    except store.CredentialError:
        return {target.name: [] for target in targets}
    found = {}
    for target in targets:
        bound = {c.name for c in store.list_credentials([target.name])}
        found[target.name] = [
            c.name for c in every if c.name in bound and auth.may(
                who, "use-credential", resource=c.name,
                targets=[target.name])]
    return found


def _chosen(usable, schedules):
    """The credential of each target, `{name: credential or None}`: that
    of the enabled schedule that reads it, else the only one that fits,
    else none (the user chooses)."""
    by_schedule = {}
    for item in schedules:
        if item["enabled"] and item["credential"]:
            for name in item["targets"] or ():
                by_schedule.setdefault(name, item["credential"])
    found = {}
    for name, names in usable.items():
        wanted = by_schedule.get(name)
        found[name] = wanted if wanted in names else (
            names[0] if len(names) == 1 else None)
    return found


def _support(target, firmware):
    """What the software of `target` can do for PQC, as `(level,
    text)`: from `Collector.support` of the collector of its kind."""
    from mast import roots

    from .inventory import collector_of
    found = collector_of(target)
    if found is None or not found[1].support:
        return "unknown", "not known for this kind of target"
    try:
        level, text = roots.load(found[1].support)(firmware)
    except Exception:
        from mast.logging import make_logger
        make_logger("gui").exception("The PQC support of {} could not be "
                                     "read".format(target.name))
        return "unknown", "could not be read"
    return (level if level in SUPPORT_LEVELS else "unknown"), text


def _readiness(appliances, latest):
    """The PQC readiness of each target, at three levels: its software
    (can it? `Collector.support`), the TLS profiles of its newest
    snapshot (are they configured?) and the probe (do the peers see
    it?)."""
    from mast.jobs import db

    from mast.crypto.probe import latest_results
    from mast.crypto.rules.pqc import HYBRID
    ids = list(latest.values()) or [0]
    profiles = {}
    with db.session(write=False) as session:
        snapshots = {i: (a, f) for i, a, f in session.execute(
            select(CryptoSnapshot.id, CryptoSnapshot.target_id,
                   CryptoSnapshot.firmware)
            .where(CryptoSnapshot.id.in_(ids)))}
        # The TLS profiles whose groups are known (the collector read
        # them from the firmware and the configuration). An unknown list
        # is a JSON null, not an SQL NULL: it is told here
        for asset, tls in session.execute(
                select(CryptoAsset, CryptoTLS)
                .join(CryptoTLS, CryptoTLS.asset_id == CryptoAsset.id)
                .where(CryptoAsset.snapshot_id.in_(ids))):
            if tls.groups is None or asset.state == "disabled":
                continue
            target_id, _ = snapshots[asset.snapshot_id]
            mine = profiles.setdefault(target_id, {"total": 0, "hybrid": 0,
                                                      "down": 0})
            mine["total"] += 1
            if asset.state == "down":
                mine["down"] += 1
            elif set(tls.groups or ()) & set(HYBRID):
                mine["hybrid"] += 1
    firmware_of = dict(snapshots.values())
    peers = {}
    for item in latest_results(list(appliances)):
        result = item["result"]
        if not result.get("ok"):
            continue
        offers = result.get("offers") or {}
        mine = peers.setdefault(item["target_id"], {
            "probed": 0, "hybrid": 0, "unknown": 0, "at": None})
        mine["probed"] += 1
        seen = [offers.get(g) for g in HYBRID]
        if any(v is True for v in seen):
            mine["hybrid"] += 1
        elif all(v is None for v in seen):
            mine["unknown"] += 1
        at = _iso(item["probed_at"])
        mine["at"] = max(mine["at"] or at, at)
    found = []
    for appliance in appliances.values():
        if appliance.id not in latest and appliance.id not in peers:
            continue
        support, text = _support(appliance, firmware_of.get(appliance.id))
        found.append({
            "appliance": appliance.name,
            "firmware": firmware_of.get(appliance.id),
            "support": support, "support_text": text,
            "profiles": profiles.get(appliance.id,
                                     {"total": 0, "hybrid": 0, "down": 0}),
            "peers": peers.get(appliance.id)})
    return found


@blueprint.get("/api/v1/crypto/overview")
def overview():
    """
    _function_: `mast.crypto.page.overview()`

    The posture of each appliance, the certificates that expire in the
    next 12 months, the schedules of the inventory, and what the user
    may do.

    Exposed at: `/api/v1/crypto/overview` via GET
    """
    from mast.jobs import db
    now = _now()
    appliances = _names()
    summary = posture.summary(now)
    checks = posture.self_check_findings(now)
    with db.session(write=False) as session:
        newest = _latest(session, ok=False)
        last = {row.id: row for row in session.scalars(
            select(CryptoSnapshot).where(
                CryptoSnapshot.id.in_(list(newest.values()) or [0])))}
        latest = _latest(session)
        expiring = []
        for cert, asset, target_id in session.execute(
                select(CryptoCertificate, CryptoAsset,
                       CryptoSnapshot.target_id)
                .join(CryptoAsset,
                      CryptoAsset.id == CryptoCertificate.asset_id)
                .join(CryptoSnapshot,
                      CryptoSnapshot.id == CryptoCertificate.snapshot_id)
                .where(CryptoCertificate.snapshot_id.in_(
                    list(latest.values()) or [0]))
                .where(CryptoCertificate.not_after.is_not(None))
                .where(CryptoCertificate.not_after
                       <= now + timedelta(days=EXPIRY_DAYS))
                .order_by(CryptoCertificate.not_after, CryptoAsset.id)):
            appliance = appliances.get(target_id)
            expiring.append({
                "appliance": appliance.name if appliance else "",
                "domain": asset.scope, "name": asset.name,
                "asset_id": asset.id, "state": asset.state,
                "subject": cert.subject, "not_after": _iso(cert.not_after)})
    schedules = _schedules()
    may_run = _may("submit")
    usable = _usable(appliances.values()) if may_run else {}
    chosen = _chosen(usable, schedules) if may_run else {}
    rows = []
    from .inventory import needs_credential
    for appliance in appliances.values():
        snapshot = last.get(newest.get(appliance.id))
        needs = needs_credential(appliance)
        rows.append({
            "name": appliance.name, "kind": appliance.kind,
            "environments": list(appliance.fleets),
            "needs_credential": needs,
            "credentials": usable.get(appliance.name),
            "credential": chosen.get(appliance.name) if needs else (
                NO_CREDENTIAL if may_run else None),
            "last": None if snapshot is None else {
                "id": snapshot.id, "collected_at": _iso(snapshot.collected_at),
                "ok": snapshot.ok, "error": snapshot.error,
                "firmware": snapshot.firmware,
                "problems": len(snapshot.problems or [])},
            "posture": summary.get(appliance.id)})
    return flask.jsonify({
        "now": now.isoformat(), "appliances": rows, "expiring": expiring,
        "self_checks": posture.counts(checks),
        "schedules": schedules, "pqc": _readiness(appliances, latest),
        "exportable": bool(latest) or _has_probes(),
        "may": {"run": may_run, "schedule": _may("core.add-schedule"),
                "exceptions": _may(posture.MANAGE)}})


_DOWNLOAD_TYPES = {
    "cbom": "application/vnd.cyclonedx+json",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
    "endpoints-csv": "text/csv",
}


@blueprint.get("/api/v1/crypto/export")
def download():
    """
    _function_: `mast.crypto.page.download()`

    The newest snapshot that worked of each appliance, as a file to
    download: `format` is `cbom` (CycloneDX 1.6 JSON, the default),
    `xlsx`, `csv` (the certificates) or `endpoints-csv` (one row for each
    probed host:port, with its PQC fields). See
    `mast.crypto.export`. A snapshot has no secret, so the
    file has none.

    Exposed at: `/api/v1/crypto/export?format=cbom|xlsx|csv|endpoints-csv` via GET
    """
    from mast.crypto import export
    format = flask.request.args.get("format", "cbom")
    if format not in export.FORMATS:
        return _error(400, "format is one of {}.".format(
            ", ".join(export.FORMATS)))
    snapshots = export.load(readable=_readable())
    if not snapshots:
        return _error(404, "There is no snapshot yet: run the inventory "
                           "first.")
    name = "crypto-inventory-{}{}".format(
        _now().strftime("%Y%m%d%H%M%S"), export.FORMATS[format])
    response = flask.Response(export.render(snapshots, format),
                              mimetype=_DOWNLOAD_TYPES[format])
    response.headers["Content-Disposition"] = \
        'attachment; filename="{}"'.format(name)
    return response


# The inventory
# =============

@blueprint.get("/api/v1/crypto/inventory")
def inventory_rows():
    """
    _function_: `mast.crypto.page.inventory_rows()`

    The certificates, keys, identities, trust stores, TLS profiles,
    passwords and files of the newest snapshot of each appliance, one row
    each, with the number of findings that no exception covers and the
    number of assets that use it.

    Exposed at: `/api/v1/crypto/inventory` via GET
    """
    from mast.jobs import db
    appliances = _names()
    findings = {}
    with db.session(write=False) as session:
        latest = _latest(session)
        ids = list(latest.values()) or [0]
        snapshot_of = {v: appliances[k].name for k, v in latest.items()
                       if k in appliances}
        for asset_id, count in session.execute(
                select(CryptoFinding.asset_id, func.count())
                .where(CryptoFinding.snapshot_id.in_(ids))
                .where(CryptoFinding.exception_id.is_(None))
                .group_by(CryptoFinding.asset_id)):
            findings[asset_id] = count
        records = _Records(session, ids)
        rows = []
        for asset in records.assets.values():
            if asset.role not in _INVENTORY:
                continue
            cert = records.certificates.get(asset.id)
            # Each asset once, by its id: two of one name in two domains
            # are two users
            users = {i: records.assets[i] for i, _ in
                     records.used_by.get(asset.id, ())
                     if i in records.assets}
            # Whether nothing uses a file is known only if its users were
            # read
            known = "users" not in (asset.facts_missing or {})
            rows.append(dict(
                _asset_json(asset, snapshot_of.get(asset.snapshot_id)),
                detail=_detail(records, asset),
                not_after=_iso(cert.not_after) if cert else None,
                findings=findings.get(asset.id, 0),
                used_by=len(users) if known or users else None,
                users=sorted("{}/{}/{}".format(
                    u.scope, u.native_class or u.role, u.name)
                    for u in users.values())
                if asset.role == "file" else None))
    return flask.jsonify({"rows": rows})


def _breaks(records, start, depth=BREAK_DEPTH):
    """The assets that are linked to `start`, and to those, and so on: a
    tree of what stops working if `start` does."""
    assets = records.assets

    def node(asset_id, via, seen):
        asset = assets.get(asset_id)
        item = _asset_json(asset, via=via, records=records) if asset \
            else {"id": asset_id,
                                                          "via": via}
        if len(seen) >= depth or asset_id in seen:
            item["children"] = []
            return item
        item["children"] = [node(source, how, seen | {asset_id})
                            for source, how in sorted(
                                records.used_by.get(asset_id, ()),
                                key=lambda e: (assets[e[0]].native_class
                                               or assets[e[0]].role,
                                               assets[e[0]].name)
                                if e[0] in assets else ("", ""))]
        return item
    return node(start, None, frozenset())["children"]


def _tls_json(tls):
    """What a TLS profile can negotiate, or None."""
    if tls is None:
        return None
    return {"protocols": tls.protocols, "ciphers": tls.ciphers,
            "groups": tls.groups,
            "signature_algorithms": tls.signature_algorithms,
            "peer_authenticated": tls.peer_authenticated,
            "source": tls.source}


def _key_json(key, records):
    if key is None:
        return None
    certificate = records.assets.get(key.certificate_id)
    return {"algorithm": key.algorithm, "bits": key.bits, "curve": key.curve,
            "location": key.location, "path": key.path, "owner": key.owner,
            "group": key.group, "mode": key.mode, "size": key.size,
            "certificate": certificate.name if certificate else None}


@blueprint.get("/api/v1/crypto/assets/<int:asset_id>")
def one_asset(asset_id):
    """
    _function_: `mast.crypto.page.one_asset(asset_id)`

    One asset of a snapshot: its native record (the configuration of
    the object, without secrets), its certificate, key, TLS or listener
    facts, the facts that are missing, what it uses and what uses it,
    its findings, and for a certificate what breaks if it expires.

    Exposed at: `/api/v1/crypto/assets/<id>` via GET
    """
    from mast.jobs import db
    appliances = _names()
    with db.session(write=False) as session:
        asset = session.get(CryptoAsset, asset_id)
        snapshot = None if asset is None else session.get(
            CryptoSnapshot, asset.snapshot_id)
        if snapshot is None or not _may_read(snapshot.target_id):
            return _error(404, "There is no asset {}.".format(asset_id))
        records = _Records(session, [asset.snapshot_id])
        appliance = appliances.get(snapshot.target_id)
        endpoint = records.endpoints.get(asset.id)
        native = asset.native or {}

        def links(table):
            return [_asset_json(records.assets[i], via=v, records=records)
                    for i, v in sorted(
                table.get(asset.id, ())) if i in records.assets]
        answer = dict(
            _asset_json(asset, appliance.name if appliance else None,
                        records=records),
            native=native.get("attrs") if "attrs" in native else native,
            facts_missing=asset.facts_missing or {},
            listen=None if endpoint is None or endpoint.port is None
            else "{}:{}".format(endpoint.address or "", endpoint.port),
            tls=_tls_json(records.tls.get(asset.id)),
            key=_key_json(records.keys.get(asset.id), records),
            snapshot={"id": snapshot.id,
                      "collected_at": _iso(snapshot.collected_at)},
            cert=_cert_json(records.certificates.get(asset.id)),
            uses=links(records.uses), used_by=links(records.used_by),
            breaks=_breaks(records, asset.id)
            if asset.role == "certificate" else None)
    answer["findings"] = [f for f in posture.findings_of([asset.snapshot_id])
                          if f["asset_id"] == asset_id]
    return flask.jsonify(answer)


# The findings and the exceptions
# ===============================

def _rules_json():
    _load()
    from .rules import settings
    current = settings()
    return [{"id": r.id, "title": r.title, "pack": r.pack,
             "severity": r.severity, "doc": r.doc.replace("`", ""),
             "on": current.enabled(r)} for r in RULES.values()]


@blueprint.get("/api/v1/crypto/findings")
def findings():
    """
    _function_: `mast.crypto.page.findings()`

    The findings of the newest snapshot of each appliance and of the
    MAST self-checks, each with the exception that covers it (or null),
    the rules, and the severities from the worst.

    Exposed at: `/api/v1/crypto/findings` via GET
    """
    from mast.jobs import db
    now = _now()
    with db.session(write=False) as session:
        latest = _latest(session)
    found = posture.findings_of(latest.values(), now)
    found += posture.self_check_findings(now)
    return flask.jsonify({
        "findings": found, "rules": _rules_json(),
        "severities": list(SEVERITIES),
        "appliances": sorted(a.name for a in _names().values()),
        "may_manage": _may(posture.MANAGE), "now": now.isoformat()})


@blueprint.get("/api/v1/crypto/exceptions")
def exceptions():
    """
    _function_: `mast.crypto.page.exceptions()`

    Every exception, the newest first, with those that have expired.

    Exposed at: `/api/v1/crypto/exceptions` via GET
    """
    return flask.jsonify({"exceptions": posture.list_exceptions(),
                          "may_manage": _may(posture.MANAGE)})


@blueprint.post("/api/v1/crypto/exceptions")
def add_exception():
    """
    _function_: `mast.crypto.page.add_exception()`

    Add an exception: `{rule_id, object_pattern, reason, expires,
    appliance, domain}`. Admins only.

    Exposed at: `/api/v1/crypto/exceptions` via POST
    """
    from mast.web.auth import principal
    body = json_object()
    try:
        found = posture.add_exception(
            body.get("rule_id"), body.get("object_pattern"),
            body.get("reason"), body.get("expires"), principal(),
            appliance=body.get("appliance"), domain=body.get("domain"))
    except Forbidden as exc:
        return _error(403, str(exc))
    except posture.ExceptionError as exc:
        return _error(422, str(exc))
    return flask.jsonify(found), 201


@blueprint.delete("/api/v1/crypto/exceptions/<int:exception_id>")
def remove_exception(exception_id):
    """
    _function_: `mast.crypto.page.remove_exception(
    exception_id)`

    Remove an exception. Admins only.

    Exposed at: `/api/v1/crypto/exceptions/<id>` via DELETE
    """
    from mast.web.auth import principal
    try:
        posture.remove_exception(exception_id, principal())
    except Forbidden as exc:
        return _error(403, str(exc))
    except posture.ExceptionError as exc:
        return _error(404, str(exc))
    return "", 204


# The history
# ===========

@blueprint.get("/api/v1/crypto/snapshots")
def snapshots():
    """
    _function_: `mast.crypto.page.snapshots()`

    The snapshots of the appliance `appliance`, the newest first, with
    the number of objects, certificates and findings of each.

    Exposed at: `/api/v1/crypto/snapshots?appliance=NAME` via GET
    """
    from mast import registry
    from mast.jobs import db
    name = flask.request.args.get("appliance", "")
    appliance = registry.by_name(name) if name else None
    if appliance is None or not _may_read(appliance.id):
        return _error(404, "There is no appliance {}.".format(name))
    with db.session(write=False) as session:
        rows = list(session.scalars(
            select(CryptoSnapshot)
            .where(CryptoSnapshot.target_id == appliance.id)
            .order_by(CryptoSnapshot.id.desc()).limit(MAX_SNAPSHOTS)))
        ids = [r.id for r in rows] or [0]

        def count(model, extra=None):
            query = select(model.snapshot_id, func.count()) \
                .where(model.snapshot_id.in_(ids))
            if extra is not None:
                query = query.where(extra)
            return dict(tuple(r) for r in session.execute(
                query.group_by(model.snapshot_id)))
        objects = count(CryptoAsset, CryptoAsset.role.in_(_INVENTORY))
        certs = count(CryptoCertificate)
        severities = {}
        for snapshot_id, severity, number in session.execute(
                select(CryptoFinding.snapshot_id, CryptoFinding.severity,
                       func.count())
                .where(CryptoFinding.snapshot_id.in_(ids))
                .group_by(CryptoFinding.snapshot_id, CryptoFinding.severity)):
            severities.setdefault(snapshot_id, {})[severity] = number
        found = [{"id": r.id, "collected_at": _iso(r.collected_at),
                  "ok": r.ok, "error": r.error, "firmware": r.firmware,
                  "job_id": r.job_id, "objects": objects.get(r.id, 0),
                  "certificates": certs.get(r.id, 0),
                  "findings": severities.get(r.id, {})} for r in rows]
    return flask.jsonify({"appliance": appliance.name, "snapshots": found})


def _state(session, snapshot_id):
    objects = {}
    records = _Records(session, [snapshot_id])
    for asset in records.assets.values():
        # The objects, as before; not the files
        if asset.role not in _INVENTORY or asset.role == "file":
            continue
        cert = records.certificates.get(asset.id)
        tls = records.tls.get(asset.id)
        objects[(asset.scope, asset.native_class or asset.role,
                 asset.name)] = (
            asset.state, asset.native, cert.sha256 if cert else None,
            _tls_json(tls))
    found = {(f.rule_id, f.subject): {"rule_id": f.rule_id,
                                      "severity": f.severity,
                                      "subject": f.subject,
                                      "message": f.message}
             for f in session.scalars(select(CryptoFinding).where(
                 CryptoFinding.snapshot_id == snapshot_id))}
    return objects, found


@blueprint.get("/api/v1/crypto/diff")
def diff():
    """
    _function_: `mast.crypto.page.diff()`

    What changed from the snapshot `from` to the snapshot `to` of one
    appliance: the objects added, removed and changed (configuration,
    state or certificate), and the findings opened and closed.

    Exposed at: `/api/v1/crypto/diff?from=ID&to=ID` via GET
    """
    from mast.jobs import db
    try:
        first = int(flask.request.args.get("from", ""))
        second = int(flask.request.args.get("to", ""))
    except ValueError:
        return _error(422, "from and to are the ids of two snapshots.")
    if not (0 < first <= MAX_ROW_ID and 0 < second <= MAX_ROW_ID):
        return _error(404, "There is no such snapshot.")
    with db.session(write=False) as session:
        rows = [session.get(CryptoSnapshot, i) for i in (first, second)]
        if None in rows or not all(_may_read(r.target_id) for r in rows):
            return _error(404, "There is no such snapshot.")
        if rows[0].target_id != rows[1].target_id:
            return _error(422, "Compare two snapshots of the same appliance.")
        before, before_findings = _state(session, first)
        after, after_findings = _state(session, second)

    def key_json(key):
        return {"domain": key[0], "class": key[1], "name": key[2]}
    changed = []
    for key in sorted(set(before) & set(after)):
        old, new = before[key], after[key]
        if old == new:
            continue
        what = []
        if old[0] != new[0]:
            what.append("state {} → {}".format(old[0], new[0]))
        if old[2] != new[2]:
            what.append("certificate")
        if old[1] != new[1]:
            what.append("configuration")
        if old[3] != new[3]:
            what.append("TLS")
        changed.append(dict(key_json(key), changes=what))
    return flask.jsonify({
        "from": {"id": first, "collected_at": _iso(rows[0].collected_at)},
        "to": {"id": second, "collected_at": _iso(rows[1].collected_at)},
        "added": [key_json(k) for k in sorted(set(after) - set(before))],
        "removed": [key_json(k) for k in sorted(set(before) - set(after))],
        "changed": changed,
        "opened": [after_findings[k] for k in sorted(
            set(after_findings) - set(before_findings))],
        "closed": [before_findings[k] for k in sorted(
            set(before_findings) - set(after_findings))]})


# Running it
# ==========

# The credential of a target whose collector needs none (an endpoint),
# in `targets` of POST /api/v1/crypto/run
NO_CREDENTIAL = "-"


def _credential(body):
    return str(body.get("credential") or "").strip()


@blueprint.post("/api/v1/crypto/run")
def run_now():
    """
    _function_: `mast.crypto.page.run_now()`

    Run the inventory now: `targets` maps each target to the stored
    credential for collecting to read it with (`-` for a target whose
    collector needs none, an endpoint), and each credential is one job
    of its targets. With `credential` alone, every registered
    target is read with it. Operators and admins.

    Exposed at: `/api/v1/crypto/run` via POST
    """
    from pydantic import ValidationError

    from mast import jobs
    from mast.web.auth import principal
    body = json_object()
    groups = _groups(body)
    if isinstance(groups, tuple):
        return groups
    ids = []
    try:
        for credential, targets in groups.items():
            params = {} if credential == NO_CREDENTIAL else {
                "credential": credential}
            if targets:
                params["targets"] = targets
            ids.append(jobs.submit(COMMAND, params, principal=principal()))
    except Forbidden as exc:
        return _error(403, _started(ids, str(exc)))
    except (ValidationError, ValueError) as exc:
        return _error(422, _started(ids, _first_error(exc)))
    return flask.jsonify({"job_ids": ids, "job_id": ids[0]}), 202


def _started(ids, message):
    """`message`, saying which jobs were started before it."""
    if not ids:
        return message
    return "{} (started already: {})".format(message, ", ".join(ids))


def _groups(body):
    """The targets of each credential in `body`, `{credential: [targets]}`
    (`[]`: every target), or the error to answer."""
    mapping = body.get("targets")
    if mapping is None:
        credential = _credential(body)
        if not credential:
            return _error(422, "Choose a stored credential for collecting "
                               "for each target.")
        return {credential: []}
    if not isinstance(mapping, dict) or not all(
            isinstance(k, str) and isinstance(v, str)
            for k, v in mapping.items()):
        return _error(422, "targets maps each target to a stored "
                           "credential.")
    groups = {}
    for target, credential in sorted(mapping.items()):
        if target.strip() and credential.strip():
            groups.setdefault(credential.strip(), []).append(target.strip())
    if not groups:
        return _error(422, "Choose a stored credential for collecting "
                           "for at least one target.")
    return groups


def _first_error(exc):
    errors = getattr(exc, "errors", None)
    if callable(errors):
        try:
            return str(errors()[0].get("msg", exc))
        except Exception:
            pass
    return str(exc).splitlines()[0]


@blueprint.post("/api/v1/crypto/schedule")
def schedule():
    """
    _function_: `mast.crypto.page.schedule()`

    Read the targets each day at `hour` (2 by default): for each stored
    credential of `targets` (`{target: credential}`), the schedule
    `crypto-inventory-CREDENTIAL` is made, or changed and enabled: it
    reads the targets that the credential is bound to on the day it runs,
    but not those that `targets` gives another credential or none
    (`exclude`), so that a target bound to it later is read too. The schedules of the page that are left without
    targets, and the old `crypto-inventory` of every target, are turned
    off. With `credential` alone: `crypto-inventory`, of every target.
    Admins only.

    Exposed at: `/api/v1/crypto/schedule` via POST
    """
    from mast.jobs import schedules
    from mast.web.auth import principal
    body = json_object()
    groups = _groups(body)
    if isinstance(groups, tuple):
        return groups
    try:
        hour = int(body.get("hour", 2))
    except (TypeError, ValueError):
        hour = -1
    if not 0 <= hour <= 23:
        return _error(422, "The hour is from 0 to 23.")
    cron_text = "0 {} * * *".format(hour)
    who = principal()
    made = []
    from mast.credentials import store
    # Each chosen target must be one that its credential can read now: a
    # schedule holds no list of targets, so one that is not would be left
    # out without a word
    for credential, targets in groups.items():
        if targets and credential != NO_CREDENTIAL:
            try:
                store.check_targets(credential, targets)
            except Forbidden as exc:
                return _error(422, str(exc))
    try:
        for credential, targets in groups.items():
            if credential == NO_CREDENTIAL:
                # The targets that need no credential (endpoints): every
                # one of the day when all are chosen (so that one added
                # later is read too), else those chosen, by name
                every = {t.name for t in _names().values()
                         if t.kind == "endpoint"}
                params = {} if every <= set(targets) else {
                    "targets": targets}
                made.append(_set_schedule(
                    ENDPOINT_SCHEDULE, params, cron_text, who,
                    ENDPOINT_COMMAND))
                continue
            params = {"credential": credential}
            name = SCHEDULE
            if targets:
                # Not the targets of today: those of the credential each
                # day, but not those that are read with another one or
                # not at all
                params["exclude"] = _left_out(credential, targets)
                name = "{}-{}".format(SCHEDULE, credential)
            made.append(_set_schedule(name, params, cron_text, who))
        if "targets" in body:
            names = {info.name for info in made}
            for item in _schedules():
                if item["enabled"] and item["name"] not in names and (
                        item["name"] == SCHEDULE
                        or item["name"].startswith(SCHEDULE + "-")):
                    schedules.update(item["name"], principal=who,
                                     enabled=False)
    except schedules.ScheduleError as exc:
        return _error(422, str(exc))
    except Forbidden as exc:
        return _error(403, str(exc))
    return flask.jsonify({
        "schedules": [{"name": info.name, "cron": info.cron,
                       "enabled": info.enabled} for info in made],
        "schedule": made[0].name, "cron": made[0].cron,
        "enabled": made[0].enabled})


def _left_out(credential, targets):
    """The targets that `credential` is bound to now and that are not in
    `targets`: those that its schedule must not read."""
    from mast.credentials import store
    try:
        bound = store.bound_targets(credential)
    except store.CredentialError:
        return []
    chosen = {name.lower() for name in targets}
    return [name for name in bound if name.lower() not in chosen]


def _set_schedule(name, params, cron_text, who, command=COMMAND):
    from mast.jobs import schedules
    try:
        schedules.get(name, principal=who)
    except schedules.UnknownSchedule:
        return schedules.add(
            name, command, params, cron_text, principal=who,
            description="The crypto inventory of the targets that {} is "
                        "bound to, for the Crypto page".format(
                            params["credential"]) if params.get("credential")
            else "The crypto inventory of the endpoints {}, for the Crypto "
                 "page".format(", ".join(params.get("targets") or ())
                               or "(every endpoint target)"))
    return schedules.update(name, principal=who, cron_text=cron_text,
                            params=params, enabled=True)


# The TLS probe
# =============

@blueprint.get("/api/v1/crypto/probes")
def probes():
    """
    _function_: `mast.crypto.page.probes()`

    The newest probe of each port (`mast crypto probe`), the schedules
    of the probe, and what the user may do.

    Exposed at: `/api/v1/crypto/probes` via GET
    """
    from mast.crypto.export import cipher_inventory
    from mast.crypto.pqc_label import (
        certificate_of, key_exchange_of, transition_of, years)
    from mast.crypto.probe import latest_results
    appliances = _names()
    try:
        dates = years()
    except Exception:
        dates = (2030, 2035)
    rows = []
    for item in latest_results():
        if item["target_id"] is not None and not _may_read(item["target_id"]):
            continue
        appliance = appliances.get(item["target_id"])
        result = item["result"]
        # missing, partial, complete or complete-empty
        inventory = cipher_inventory(result.get("ciphers"))
        rows.append({
            "appliance": appliance.name if appliance else "",
            "host": item["host"], "port": item["port"],
            "probed_at": _iso(item["probed_at"]), "job_id": item["job_id"],
            "target": result.get("target") or {}, "ok": result.get("ok"),
            "error": result.get("error"), "protocol": result.get("protocol"),
            "cipher": result.get("cipher"), "group": result.get("group"),
            "offers": result.get("offers") or {},
            "notes": result.get("notes") or {},
            "chain": result.get("chain") or [],
            "python": result.get("python"),
            "cipher_inventory": inventory[0],
            "accepted_ciphers": inventory[1],
            "pqc_key_exchange": key_exchange_of(result),
            "pqc_certificate": certificate_of(result),
            "ir8547": dict(zip(("key_exchange", "certificate_key",
                                "certificate_signature"),
                               transition_of(result, *dates)))})
    rows.sort(key=lambda r: (r["appliance"], r["host"], r["port"]))
    return flask.jsonify({
        "results": rows, "schedules": _schedules(PROBE_COMMAND),
        "may": {"run": _may("submit"), "schedule": _may("core.add-schedule")}})


@blueprint.post("/api/v1/crypto/probe")
def probe_now():
    """
    _function_: `mast.crypto.page.probe_now()`

    Probe the TLS ports of every registered appliance now. It needs no
    credential. Operators and admins.

    Exposed at: `/api/v1/crypto/probe` via POST
    """
    from pydantic import ValidationError

    from mast import jobs
    from mast.web.auth import principal
    try:
        job_id = jobs.submit(PROBE_COMMAND, {}, principal=principal())
    except Forbidden as exc:
        return _error(403, str(exc))
    except (ValidationError, ValueError) as exc:
        return _error(422, _first_error(exc))
    return flask.jsonify({"job_id": job_id}), 202


@blueprint.post("/api/v1/crypto/probe-schedule")
def probe_schedule():
    """
    _function_: `mast.crypto.page.probe_schedule()`

    Make (or enable) the schedule `crypto-probe`, which probes every
    registered appliance each Sunday at 03:00. Admins only.

    Exposed at: `/api/v1/crypto/probe-schedule` via POST
    """
    from mast.jobs import schedules
    from mast.web.auth import principal
    who = principal()
    try:
        try:
            schedules.get(PROBE_SCHEDULE, principal=who)
        except schedules.UnknownSchedule:
            info = schedules.add(
                PROBE_SCHEDULE, PROBE_COMMAND, {}, PROBE_CRON, principal=who,
                description="The TLS probe of every appliance, for the "
                            "Crypto page")
        else:
            # params: a schedule of an earlier version holds the targets
            # of the day it was made
            info = schedules.update(PROBE_SCHEDULE, principal=who,
                                    params={}, enabled=True)
    except schedules.ScheduleError as exc:
        return _error(422, str(exc))
    except Forbidden as exc:
        return _error(403, str(exc))
    return flask.jsonify({"schedule": info.name, "cron": info.cron,
                          "enabled": info.enabled})


page = Page(name="crypto", title="Crypto", order=20, requires="core.crypto-posture",
            blueprint=blueprint)
