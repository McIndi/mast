# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
_module_: `mast.crypto.export`

`mast crypto export`: write snapshots of the crypto inventory to a
file. It reads only the normalized records (`mast.crypto.models`), so
it writes the inventory of every kind of target the same way; of a
native record, only its class (`mast:class`).

* `cbom`: a CycloneDX 1.6 JSON bill of materials of the cryptography
(see `cbom`): the targets, their certificates, keys, identities, trust
stores, passwords, TLS servers and clients, listeners, services and
files, what the TLS probe saw on each port, and the findings of the
posture rules as `vulnerabilities`.
* `xlsx`: first a summary of each snapshot (its target, when, whether
it is complete and why not, and how many rows each sheet has of it),
then one sheet each for the certificates, the keys, the identities and
trust stores, the TLS profiles, the listeners, the files and the
findings (`SHEETS`).
* `csv`: the certificates.
* `endpoints-csv`: one row for each probed `host:port`, with its two
PQC fields and their NIST IR 8547 dates (`ENDPOINT_COLUMNS`). The xlsx has the same rows on the sheet
`TLS endpoints`.

Nothing secret is in a snapshot, so nothing secret is in an export.
"""
import csv
import io
import json
import os
import re
import uuid
from types import SimpleNamespace
from datetime import datetime, timezone

from pydantic import model_validator
from sqlalchemy import func, select

from mast.cli import Option, Params, Table, say
from mast.plugins import COLLECT_CRYPTO
from mast.cli.widgets import OUT_FILE

from mast.crypto.cli import section as cli

__all__ = ["load", "cbom", "rows", "summary_rows", "render", "write_xlsx",
           "write_csv", "export", "FORMATS", "SHEETS", "SUMMARY",
           "ENDPOINT_COLUMNS", "endpoint_row"]

# The name of the probes of a host:port that is no target
NO_TARGET = "(no target)"
FORMATS = {"cbom": ".cdx.json", "xlsx": ".xlsx", "csv": ".csv",
           "endpoints-csv": ".endpoints.csv"}

# The type of related crypto material of each role that is one
_MATERIAL = {"private-key": "private-key", "secret-key": "secret-key",
             "password": "password", "identity": "credential",
             "trust-store": "credential"}
_TLS = ("tls-server", "tls-client")
# The NIST security category of each parameter set of ML-KEM (FIPS 203)
_MLKEM = re.compile(r"MLKEM(512|768|1024)", re.I)
_MLKEM_LEVELS = {"512": 1, "768": 3, "1024": 5}


def _group_properties(group):
    """
    The `algorithmProperties` of a TLS key exchange group: `kem` with
    the NIST security level of its ML-KEM for a group that has one (also
    a hybrid such as X25519MLKEM768: its ML-KEM part is what makes it
    quantum-safe), so that a tool that checks the CBOM, such as
    CBOMKit, does not take it for classical. Else `key-agree`.
    """
    found = _MLKEM.search(group or "")
    if not found:
        return {"primitive": "key-agree"}
    return {"primitive": "kem",
            "nistQuantumSecurityLevel": _MLKEM_LEVELS[found.group(1)],
            "parameterSetIdentifier": found.group(1)}


def _iso(value):
    return value.isoformat() if isinstance(value, datetime) else value


def _snapshot_ids(session, snapshot=None, targets=()):
    from mast import registry
    from mast.crypto.models import CryptoSnapshot
    if snapshot is not None:
        return [snapshot]
    # The newest snapshot that worked, of the normalized records
    query = (select(CryptoSnapshot.target_id,
                    func.max(CryptoSnapshot.id))
             .where(CryptoSnapshot.ok.is_(True),
                    CryptoSnapshot.kind.is_not(None))
             .group_by(CryptoSnapshot.target_id))
    if targets:
        ids = [t.id for t in (registry.by_name(n) for n in targets) if t]
        query = query.where(CryptoSnapshot.target_id.in_(ids))
    return sorted(i for _, i in session.execute(query))


def load(snapshot=None, targets=(), readable=None):
    """
    _function_: `mast.crypto.export.load(snapshot=None, targets=(),
    readable=None)`

    The snapshot `snapshot`, or the newest snapshot that worked of each
    target (of `targets`, if given), as a list of dicts with `snapshot`,
    `target` (its name), `kind`, `assets` (by id, in the order of their
    scope, class and name), `certificates`, `keys`, `tls` and
    `endpoints` (each by asset id), `relations`, `findings` (dicts of
    `posture.findings_of`) and `probes` (the newest TLS probe of the
    target, from `probe.latest_results`). With `readable` (the ids of
    the targets that the user may read, see
    `mast.crypto.posture.readable_targets`), only the snapshots of those
    targets.
    """
    from mast import registry
    from mast.jobs import db
    from mast.crypto.models import (
        CryptoAsset, CryptoCertificate, CryptoEndpoint, CryptoKeyDetails,
        CryptoRelation, CryptoTLS)
    from mast.crypto.models import CryptoSnapshot
    from mast.crypto.posture import findings_of
    from mast.crypto.probe import latest_results
    names = {t.id: t.name for t in registry.list_targets()}
    found = []

    def by_asset(session, model, snapshot_id):
        return {r.asset_id: r for r in session.scalars(
            select(model).where(model.snapshot_id == snapshot_id))}

    with db.session(write=False) as session:
        for snapshot_id in _snapshot_ids(session, snapshot, targets):
            row = session.get(CryptoSnapshot, snapshot_id)
            if row is None:
                raise ValueError("there is no snapshot {}".format(snapshot_id))
            if readable is not None and row.target_id not in readable:
                continue
            assets = {a.id: a for a in session.scalars(
                select(CryptoAsset).where(CryptoAsset.snapshot_id == row.id)
                .order_by(CryptoAsset.scope, CryptoAsset.native_class,
                          CryptoAsset.name, CryptoAsset.id))}
            found.append({
                "snapshot": row, "target": names.get(row.target_id, ""),
                "kind": row.kind, "assets": assets,
                "certificates": by_asset(session, CryptoCertificate, row.id),
                "keys": by_asset(session, CryptoKeyDetails, row.id),
                "tls": by_asset(session, CryptoTLS, row.id),
                "endpoints": by_asset(session, CryptoEndpoint, row.id),
                "relations": list(session.scalars(
                    select(CryptoRelation)
                    .where(CryptoRelation.snapshot_id == row.id)
                    .order_by(CryptoRelation.id))),
            })
    probes = {}
    have = {s["snapshot"].target_id for s in found}
    # The probes of targets without a snapshot that worked (an endpoint
    # that was probed and never read, or a host:port that is no target)
    # are in the export too, on a stand-in with no snapshot id
    only = snapshot is None
    asked = None
    if targets:
        asked = {t.id for t in (registry.by_name(n) for n in targets) if t}
    for result in latest_results(None if only and not targets
                                 else have | (asked or set())):
        if result["target_id"] not in have and not only:
            continue
        if result["target_id"] not in have and (
                (asked is not None and result["target_id"] not in asked)
                or (readable is not None and result["target_id"] is not None
                    and result["target_id"] not in readable)):
            continue
        probes.setdefault(result["target_id"], []).append(result)
    if only:
        for target_id in sorted(probes, key=lambda i: (i is not None, i or 0)):
            if target_id in have:
                continue
            found.append({
                "snapshot": SimpleNamespace(
                    id=None, target_id=target_id, collected_at=None,
                    completeness="probe only", problems=[], facts={},
                    firmware="",
                    collector="", kind=None),
                "target": names.get(target_id, NO_TARGET) if target_id is not None
                else NO_TARGET, "kind": None, "assets": {}, "certificates": {}, "keys": {}, "tls": {},
                "endpoints": {}, "relations": [], "probe_only": True})
    from mast.crypto.listening import networks_of
    networks = networks_of({s["snapshot"].target_id for s in found})
    for snap in found:
        snap["findings"] = [] if snap.get("probe_only") else \
            findings_of([snap["snapshot"].id])
        snap["probes"] = probes.get(snap["snapshot"].target_id, [])
        snap["network"] = networks.get(snap["snapshot"].target_id)
    return found


class _Snapshot(object):
    """What the exporter asks of one snapshot of `load`."""

    def __init__(self, snap):
        from mast.plugins import scope_of
        self.snap = snap
        self.target = snap["target"]
        self.scope = scope_of(snap["kind"]) if snap["kind"] else "scope"
        self.assets = snap["assets"]
        self.refs = self._unique_refs()
        self.users, self.uses = {}, {}
        for relation in snap["relations"]:
            if relation.source_id in self.assets and \
                    relation.target_id in self.assets:
                self.users.setdefault(relation.target_id, []).append(
                    (relation.source_id, relation.type))
                self.uses.setdefault(relation.source_id, []).append(
                    (relation.target_id, relation.type))

    def _unique_refs(self):
        """The `bom-ref` of each asset, by id: `ref`, and for two assets
        of one ref, the role and then the id after it, so that no two
        components of a document have one ref."""
        found, taken = {}, {}
        for i, asset in sorted(self.assets.items()):
            taken.setdefault(self.ref(asset), []).append(i)
        for ref, ids in taken.items():
            if len(ids) == 1:
                found[ids[0]] = ref
                continue
            roles = [self.assets[i].role for i in ids]
            for i in ids:
                role = self.assets[i].role
                found[i] = "{}#{}".format(ref, role) \
                    if roles.count(role) == 1 else \
                    "{}#{}-{}".format(ref, role, i)
        return found

    def ref(self, asset):
        what = "file" if asset.role == "file" else \
            asset.native_class or asset.role
        return "/".join(p for p in (self.target, asset.scope, what,
                                    asset.name) if p)

    def used_by(self, asset):
        """The names of the assets linked to `asset`."""
        # Each asset once, by its id: two of one name are both there
        return ", ".join(sorted(self.assets[i].name for i in {
            i for i, _ in self.users.get(asset.id, ())}))

    def linked(self, asset, *types):
        """The names of the assets that `asset` is linked to by `types`."""
        return ", ".join(sorted({self.assets[i].name for i, t in
                                 self.uses.get(asset.id, ()) if t in types}))

    def listening(self, asset):
        """"yes", "no" or "unknown": whether a listener really listens
        (`mast.crypto.listening`)."""
        from mast.crypto.listening import verdict
        endpoint = self.snap["endpoints"].get(asset.id)
        found, _ = verdict(asset.state, asset.state_reason,
                           _get(endpoint, "address"), _get(endpoint, "port"),
                           self.snap.get("network"))
        return {True: "yes", False: "no"}.get(found, "unknown")

    def properties(self, asset, **more):
        found = [{"name": "mast:target", "value": self.target}]
        if asset.scope:
            found.append({"name": "mast:" + self.scope, "value": asset.scope})
        if asset.native_class:
            found.append({"name": "mast:class", "value": asset.native_class})
        found += [{"name": "mast:role", "value": asset.role},
                  {"name": "mast:state", "value": asset.state}]
        if asset.state_reason:
            found.append({"name": "mast:stateReason",
                          "value": asset.state_reason})
        if asset.facts_missing:
            found.append({"name": "mast:factsMissing", "value": ", ".join(
                "{} ({})".format(fact, reason) for fact, reason
                in sorted(asset.facts_missing.items()))})
        for name, value in more.items():
            if value not in (None, "", []):
                found.append({"name": "mast:" + name, "value": str(value)})
        return found


def _get(item, key):
    return item.get(key) if isinstance(item, dict) else getattr(item, key, None)


def _version(protocol):
    """`1.3` of `TLSv1.3`, `3.0` of `SSLv3`."""
    return protocol.replace("TLSv", "").replace("SSLv3", "3.0")


def cbom(snapshots, now=None):
    """
    _function_: `mast.crypto.export.cbom(snapshots, now=None)`

    The CycloneDX 1.6 document (a dict) of what `load` returned:

    * a `device` for each target, with its kind and its firmware;
    * a `cryptographic-asset` for each certificate, key, identity, trust
    store, password, TLS server and client, also for one that the
    configuration names but does not have (a built-in crypto profile of
    DataPower: `mast:stateReason` says so);
    * the public key of each certificate (`related-crypto-material`,
    which `subjectPublicKeyRef` names), with its algorithm and size;
    * the algorithms of the certificates and keys, of the cipher suites
    (each suite also has its IANA code) and of the key exchange groups
    that the probe saw;
    * an `application` for each listener or service;
    * a `file` for each file, with what uses it (`mast:unused` if
    nothing does and its users are known);
    * a `protocol` for each port that the TLS probe reached, with what
    it negotiated, the certificates it served and what it accepted;
    * the relations as `dependencies`;
    * the findings of the posture rules as `vulnerabilities`.

    Each asset has `mast:target`, its scope (`mast:domain` for
    DataPower, see `mast.plugins.Kind.scope`), `mast:class` (of its
    native record), `mast:role`, `mast:state` and the facts that are
    missing.
    """
    from mast import __version__
    from mast.crypto.pqc_label import (
        certificate_of, key_exchange_of, transition_of)
    from mast.crypto.rules import RULES
    dates = _years()
    from mast.crypto import suites
    now = now or datetime.now(timezone.utc)
    components, dependencies, algorithms, certificates = [], {}, {}, {}
    public_keys, vulnerabilities = {}, []

    def depends(source, target):
        dependencies.setdefault(source, set()).add(target)

    def algorithm(name, primitive, **extra):
        ref = "algorithm/{}".format(name)
        if ref not in algorithms:
            properties = {"primitive": primitive}
            properties.update({k: v for k, v in extra.items() if v})
            algorithms[ref] = {
                "type": "cryptographic-asset", "bom-ref": ref, "name": name,
                "cryptoProperties": {"assetType": "algorithm",
                                     "algorithmProperties": properties}}
        return ref

    def key_algorithm(key_alg, bits, curve):
        """The bom-ref of the algorithm of a key, or None."""
        if not key_alg:
            return None
        name = key_alg + ("-" + curve if curve else
                          "-{}".format(bits) if bits else "")
        return algorithm(
            name, "signature" if key_alg not in ("RSA",) else "pke",
            curve=curve, parameterSetIdentifier=str(bits or ""))

    def public_key(cert, owner):
        """The bom-ref of the public key of a certificate (a
        `CryptoCertificate` or one that the probe parsed), whose bom-ref
        is `owner`, or None. The certificates with the same SHA-256
        share it."""
        algorithm_ref = key_algorithm(_get(cert, "key_alg"),
                                      _get(cert, "key_bits"),
                                      _get(cert, "curve"))
        if algorithm_ref is None:
            return None
        sha256 = _get(cert, "sha256")
        ref = "public-key/{}".format(sha256) if sha256 else \
            "{}/public-key".format(owner)
        if ref not in public_keys:
            material = {"type": "public-key", "algorithmRef": algorithm_ref}
            if _get(cert, "key_bits"):
                material["size"] = _get(cert, "key_bits")
            public_keys[ref] = {
                "type": "cryptographic-asset", "bom-ref": ref,
                "name": "public key of {}".format(_get(cert, "subject")
                                                  or owner),
                "cryptoProperties": {
                    "assetType": "related-crypto-material",
                    "relatedCryptoMaterialProperties": material}}
        return ref

    def cipher_suite(name):
        """The `cipherSuites` item of the suite `name` (an IANA name):
        with its algorithms and its IANA code where they are known."""
        suite = {"name": name}
        found = [algorithm(n, p, **extra)
                 for n, p, extra in suites.algorithms(name)]
        if found:
            suite["algorithms"] = found
        if suites.identifiers(name):
            suite["identifiers"] = suites.identifiers(name)
        return suite

    def certificate_details(cert, owner):
        """The `certificateProperties` of a certificate (a
        `CryptoCertificate` or one that the probe parsed) whose bom-ref
        is `owner`, and its properties."""
        details = {"certificateFormat": "X.509"}
        if cert is None:
            return details, {}
        details.update({
            "subjectName": _get(cert, "subject") or "",
            "issuerName": _get(cert, "issuer") or "",
            "notValidBefore": _iso(_get(cert, "not_before")),
            "notValidAfter": _iso(_get(cert, "not_after"))})
        details = {k: v for k, v in details.items() if v is not None}
        if _get(cert, "sig_alg"):
            details["signatureAlgorithmRef"] = algorithm(
                _get(cert, "sig_alg"), "signature")
        if public_key(cert, owner):
            details["subjectPublicKeyRef"] = public_key(cert, owner)
        self_signed = _get(cert, "self_signed")
        more = {"sha256": _get(cert, "sha256"), "serial": _get(cert, "serial"),
                "selfSigned": None if self_signed is None
                else str(self_signed).lower(),
                "subjectAltNames": ", ".join(_get(cert, "sans") or [])}
        return details, more

    for snap in snapshots:
        view = _Snapshot(snap)
        target = view.target
        snapshot = snap["snapshot"]
        facts = snapshot.facts or {}
        components.append({
            "type": "device", "bom-ref": target, "name": target,
            "version": snapshot.firmware or "",
            "properties": [p for p in (
                {"name": "mast:kind", "value": snap["kind"] or ""},
                {"name": "mast:snapshot",
                 "value": "" if snapshot.id is None else str(snapshot.id)},
                {"name": "mast:collectedAt",
                 "value": _iso(snapshot.collected_at) or ""},
                {"name": "mast:completeness",
                 "value": snapshot.completeness or ""},
                {"name": "mast:collector", "value": snapshot.collector or ""},
                {"name": "mast:method",
                 "value": str(facts.get("method") or "")})
                if p["value"]]})
        for asset in view.assets.values():
            ref = view.refs[asset.id]
            component = {"bom-ref": ref, "name": asset.name}
            if asset.role == "certificate":
                cert = snap["certificates"].get(asset.id)
                details, more = certificate_details(cert, ref)
                if cert is not None:
                    certificates.setdefault((target, cert.sha256), ref)
                component.update({
                    "type": "cryptographic-asset",
                    "cryptoProperties": {"assetType": "certificate",
                                         "certificateProperties": details},
                    "properties": view.properties(asset, **more)})
            elif asset.role in _MATERIAL:
                material = {"type": _MATERIAL[asset.role]}
                key = snap["keys"].get(asset.id)
                more = {}
                if key is not None:
                    algorithm_ref = key_algorithm(key.algorithm, key.bits,
                                                  key.curve)
                    if algorithm_ref:
                        material["algorithmRef"] = algorithm_ref
                    if key.bits:
                        material["size"] = key.bits
                    more = {"location": key.location, "path": key.path,
                            "owner": key.owner, "group": key.group,
                            "mode": key.mode, "size": key.size}
                component.update({
                    "type": "cryptographic-asset",
                    "cryptoProperties": {
                        "assetType": "related-crypto-material",
                        "relatedCryptoMaterialProperties": material},
                    "properties": view.properties(asset, **more)})
            elif asset.role in _TLS:
                tls = snap["tls"].get(asset.id)
                protocol = {"type": "tls"}
                more = {}
                if tls is not None:
                    if tls.protocols:
                        protocol["version"] = _version(tls.protocols[-1])
                    if tls.ciphers is not None:
                        protocol["cipherSuites"] = [
                            cipher_suite(c) for c in tls.ciphers]
                    more = {"protocols": ", ".join(tls.protocols or ()),
                            "groups": ", ".join(tls.groups or ()),
                            "signatureAlgorithms": ", ".join(
                                tls.signature_algorithms or ()),
                            "peerAuthenticated": None
                            if tls.peer_authenticated is None
                            else str(tls.peer_authenticated).lower(),
                            "source": tls.source}
                component.update({
                    "type": "cryptographic-asset",
                    "cryptoProperties": {"assetType": "protocol",
                                         "protocolProperties": protocol},
                    "properties": view.properties(asset, **more)})
            elif asset.role == "file":
                users = view.users.get(asset.id)
                known = "users" not in (asset.facts_missing or {})
                more = {"usedBy": view.used_by(asset)} if users else \
                    {"unused": "true"} if known else {}
                component.update({"type": "file",
                                  "properties": view.properties(asset, **more)})
            else:
                # A listener or a service
                endpoint = snap["endpoints"].get(asset.id)
                more = {}
                if endpoint is not None and endpoint.port is not None:
                    more["listen"] = "{}:{}".format(endpoint.address or "",
                                                    endpoint.port)
                if asset.role == "listener":
                    more["listening"] = view.listening(asset)
                component.update({"type": "application",
                                  "properties": view.properties(asset, **more)})
            components.append(component)
        for source, links in view.uses.items():
            for target_id, _ in links:
                depends(view.refs[source], view.refs[target_id])
        # The listeners, by what the probe names
        listeners = {(a.scope, a.native_class, a.name): view.refs[i]
                     for i, a in view.assets.items() if a.role == "listener"}
        for probe in snap.get("probes", ()):
            result = probe["result"] or {}
            where = "{}:{}".format(probe["host"], probe["port"])
            # Two SNI names of one port are two probes
            name = (result.get("target") or {}).get("server_name")
            ref = "{}/probe/{}{}".format(target, where,
                                         "/" + name if name else "")
            protocol = {"type": "tls"}
            if result.get("protocol"):
                protocol["version"] = _version(result["protocol"])
            if result.get("cipher"):
                protocol["cipherSuites"] = [
                    cipher_suite(suites.iana_name(result["cipher"]))]
            uses = []
            if result.get("group"):
                group = result["group"]
                uses.append(algorithm(group, **_group_properties(group)))
            for cert in result.get("chain") or ():
                sha256 = cert.get("sha256")
                if not sha256:
                    continue
                cert_ref = certificates.get((target, sha256))
                if cert_ref is None:
                    cert_ref = "{}/certificate/{}".format(target, sha256)
                    certificates[(target, sha256)] = cert_ref
                    details, more = certificate_details(cert, cert_ref)
                    components.append({
                        "type": "cryptographic-asset", "bom-ref": cert_ref,
                        "name": cert.get("subject") or sha256,
                        "cryptoProperties": {
                            "assetType": "certificate",
                            "certificateProperties": details},
                        "properties": [{"name": "mast:target",
                                        "value": target},
                                       {"name": "mast:servedAt", "value": where}]
                        + [{"name": "mast:" + k, "value": v}
                           for k, v in more.items() if v]})
                uses.append(cert_ref)
                depends(ref, cert_ref)
            if uses:
                protocol["cryptoRefArray"] = uses
            offers = result.get("offers") or {}
            probed = result.get("target") or {}
            properties = [
                {"name": "mast:target", "value": target},
                {"name": "mast:probedAt", "value": _iso(probe["probed_at"])},
                {"name": "mast:connected",
                 "value": "true" if result.get("ok") else "false"}]
            ir_exchange, ir_key, ir_signature = transition_of(result, *dates)
            inventory, cipher_text = cipher_inventory(result.get("ciphers"))
            for name, value in (
                    ("pqcKeyExchange", key_exchange_of(result)),
                    ("pqcCertificate", certificate_of(result)),
                    # "unknown": not observed, or not measured
                    ("ir8547KeyExchange", ir_exchange or "unknown"),
                    ("ir8547CertificateKey", ir_key or "unknown"),
                    ("ir8547CertificateSignature", ir_signature or "unknown"),
                    ("cipherInventory", inventory),
                    ("acceptedCipherSuites", cipher_text),
                    ("error", result.get("error")),
                    ("group", result.get("group")),
                    ("accepts", ", ".join(k for k, v in offers.items() if v)),
                    ("refuses", ", ".join(k for k, v in offers.items()
                                          if v is False)),
                    ("probed", "{}/{}".format(probed.get("class"),
                                              probed.get("name"))
                     if probed.get("class") else probed.get("name"))):
                if value:
                    properties.append({"name": "mast:" + name,
                                       "value": str(value)})
            components.append({
                "type": "cryptographic-asset", "bom-ref": ref,
                "name": "{} (probed)".format(where),
                "cryptoProperties": {"assetType": "protocol",
                                     "protocolProperties": protocol},
                "properties": properties})
            if probed.get("kind") == "listener":
                listener = listeners.get((probed.get("domain") or "",
                                          probed.get("class"),
                                          probed.get("name")))
                if listener is not None:
                    depends(listener, ref)
        files = {(a.scope, a.name): view.refs[i]
                 for i, a in view.assets.items() if a.role == "file"}
        for finding in snap.get("findings", ()):
            affects = view.refs.get(finding.get("asset_id"))
            if affects is None:
                affects = files.get((finding.get("domain") or "default",
                                     finding.get("subject")), target)
            rule = RULES.get(finding["rule_id"])
            vulnerability = {
                "bom-ref": "finding/{}".format(finding["id"]),
                "id": finding["rule_id"],
                "source": {"name": "MAST posture rules"},
                "ratings": [{"severity": finding["severity"],
                             "method": "other",
                             "source": {"name": "MAST posture rules"}}],
                "description": finding["message"],
                "recommendation": finding["remediation"],
                "affects": [{"ref": affects}],
                "properties": [p for p in (
                    {"name": "mast:title", "value": finding.get("title") or ""},
                    {"name": "mast:pack",
                     "value": finding.get("pack") or getattr(rule, "pack", "")},
                    {"name": "mast:subject", "value": finding["subject"]})
                    if p["value"]]}
            exception = finding.get("exception")
            if exception:
                vulnerability["analysis"] = {
                    "state": "exploitable", "response": ["will_not_fix"],
                    "detail": "Exception {} until {}: {}".format(
                        exception["id"], str(exception["expires_at"])[:10],
                        exception["reason"])}
            vulnerabilities.append(vulnerability)
    document = {
        "bomFormat": "CycloneDX", "specVersion": "1.6",
        "serialNumber": "urn:uuid:{}".format(uuid.uuid4()), "version": 1,
        "metadata": {
            "timestamp": now.replace(microsecond=0).isoformat(),
            "tools": {"components": [{"type": "application", "name": "MAST",
                                      "version": __version__}]},
            "properties": [{"name": "mast:snapshots", "value": ", ".join(
                str(s["snapshot"].id) for s in snapshots
                if s["snapshot"].id is not None)}]},
        "components": components
        + sorted(public_keys.values(), key=lambda k: k["bom-ref"])
        + sorted(algorithms.values(), key=lambda a: a["bom-ref"]),
        "dependencies": [{"ref": ref, "dependsOn": sorted(targets)}
                         for ref, targets in sorted(dependencies.items())],
    }
    if vulnerabilities:
        document["vulnerabilities"] = vulnerabilities
    return document


SHEETS = {
    "Certificates": ("Target", "Scope", "Name", "State", "Subject", "Issuer",
                     "Not after", "Key", "Key bits", "Curve", "Signature",
                     "Self-signed", "Alternative names", "SHA-256",
                     "Used by"),
    "Keys": ("Target", "Scope", "Class", "Name", "Role", "State",
             "Algorithm", "Bits", "Curve", "Location", "Certificate",
             "File", "Used by"),
    "Credentials": ("Target", "Scope", "Class", "Name", "Role", "State",
                    "Presents", "Contains", "Used by"),
    "TLS profiles": ("Target", "Scope", "Class", "Name", "Role", "State",
                     "Protocols", "Ciphers", "Groups", "Peer authenticated",
                     "Presents", "Trusts", "Used by"),
    "Listeners": ("Target", "Scope", "Class", "Name", "State", "Listening",
                  "Address", "Port", "TLS profile"),
    "Files": ("Target", "Scope", "File", "Used by"),
    "Findings": ("Target", "Scope", "Object", "Rule", "Severity", "Finding",
                 "Remediation", "Exception"),
}

# One row for each probed host:port (the newest probe of each, as `load`
# reads it), on the sheet "TLS endpoints" and in the endpoints CSV
ENDPOINT_COLUMNS = (
    "Target", "Host", "Port", "Server name", "TLS 1.0", "TLS 1.1", "TLS 1.2",
    "TLS 1.3", "Negotiated cipher", "Negotiated group", "Hybrid accepted",
    "Accepted cipher suites", "Cipher inventory", "Leaf key type", "Leaf key size",
    "Leaf signature algorithm", "Key exchange (PQC)", "Certificate (PQC)",
    "IR 8547 key exchange", "IR 8547 certificate key",
    "IR 8547 certificate signature", "Probed at", "Python", "OpenSSL")
SHEETS["TLS endpoints"] = ENDPOINT_COLUMNS
_VERSIONS = ("TLSv1.0", "TLSv1.1", "TLSv1.2", "TLSv1.3")


_CIPHER_VERSIONS = ("TLSv1.0", "TLSv1.1", "TLSv1.2", "TLSv1.3")


CIPHERS_MISSING = "missing"
CIPHERS_PARTIAL = "partial"
CIPHERS_COMPLETE = "complete"
CIPHERS_EMPTY = "complete-empty"


def cipher_inventory(ciphers):
    """
    _function_: `mast.crypto.export.cipher_inventory(ciphers)`

    `(state, text)` of the `ciphers` of a probe result
    (`{offer: {accepted, unknown, complete, note, handshakes}}`).

    `state` is one of four: `missing` (the result has no `ciphers`: no
    probe has recorded them), `partial` (a version could not be tried,
    or has unknown suites, or is not there: the list is not the full
    one), `complete` (every version was checked, and some accepted a
    suite) or `complete-empty` (every version was checked, and none
    accepted a suite). `text` has the suites grouped by version
    (`TLSv1.2: A, B; TLSv1.3: C`), with `[INCOMPLETE ...]` after a
    version that is partial; `none (complete)` for `complete-empty`;
    blank for `missing`. A version that was refused has no entry.
    """
    if not isinstance(ciphers, dict) or not ciphers:
        return CIPHERS_MISSING, ""
    parts, partial, any_accepted = [], False, False
    for version in _CIPHER_VERSIONS + tuple(
            v for v in ciphers if v not in _CIPHER_VERSIONS):
        entry = ciphers.get(version)
        if not isinstance(entry, dict):
            # a version that was not recorded: the list is not the full one
            partial = partial or version in _CIPHER_VERSIONS
            if version in _CIPHER_VERSIONS:
                parts.append("{}: [INCOMPLETE - not recorded]".format(
                    version))
            continue
        accepted = list(entry.get("accepted") or ())
        unknown = list(entry.get("unknown") or ())
        incomplete = entry.get("complete") is not True or bool(unknown)
        any_accepted = any_accepted or bool(accepted)
        partial = partial or incomplete
        if not accepted and not incomplete:
            continue
        text = ", ".join(accepted) if accepted else "none found"
        if incomplete:
            text += " [INCOMPLETE{}{}]".format(
                ": {} unknown".format(len(unknown)) if unknown else "",
                " - " + str(entry["note"]) if entry.get("note") else "")
        parts.append("{}: {}".format(version, text))
    if partial:
        return CIPHERS_PARTIAL, "; ".join(parts)
    if not any_accepted:
        return CIPHERS_EMPTY, "none (complete)"
    return CIPHERS_COMPLETE, "; ".join(parts)


def _years():
    from mast.crypto.pqc_label import years
    try:
        return years()
    except Exception:
        return (2030, 2035)


def _accepted(offers, name):
    """yes, no, or "" (not tried)."""
    return _yes(offers.get(name))


def endpoint_row(target, probe, years=(2030, 2035)):
    """The row of `ENDPOINT_COLUMNS` for one probe of `load`
    (`probe.latest_results`) of the target `target`; `years` are those of
    NIST IR 8547 (`mast.crypto.pqc_label.years`)."""
    from mast.crypto.pqc_label import (
        certificate_of, key_exchange_of, transition_of)
    from mast.crypto.rules.pqc import HYBRID
    result = probe.get("result") or {}
    offers = result.get("offers") or {}
    leaf = (result.get("chain") or [{}])[0]
    hybrid = [offers.get(g) for g in HYBRID]
    # yes if the server accepted one; "" if it accepted none and one
    # could not be tried
    hybrid_text = "yes" if any(v is True for v in hybrid) else \
        "" if any(v is None for v in hybrid) else "no"
    inventory, ciphers = cipher_inventory(result.get("ciphers"))
    return [
        target, probe["host"], probe["port"],
        (result.get("target") or {}).get("server_name") or ""] \
        + [_accepted(offers, v) for v in _VERSIONS] \
        + [result.get("cipher") or "", result.get("group") or "",
           hybrid_text, ciphers, inventory, leaf.get("key_alg") or "",
           leaf.get("key_bits") or "", leaf.get("sig_alg") or "",
           key_exchange_of(result), certificate_of(result)] \
        + list(transition_of(result, *years)) \
        + [_iso(probe.get("probed_at")) or "",
           result.get("python") or "", result.get("openssl") or ""]


def _text(values):
    return ", ".join(values or ())


def _yes(value):
    return "" if value is None else ("yes" if value else "no")


def rows(snapshots):
    """The rows of each sheet of `SHEETS`."""
    found = {name: [] for name in SHEETS}
    dates = None
    for snap in snapshots:
        view = _Snapshot(snap)
        target = view.target
        for asset in view.assets.values():
            head = [target, asset.scope, asset.native_class or ""]
            used = view.used_by(asset)
            if asset.role == "certificate":
                cert = snap["certificates"].get(asset.id)
                found["Certificates"].append([
                    target, asset.scope, asset.name, asset.state,
                    _get(cert, "subject") or "", _get(cert, "issuer") or "",
                    _iso(_get(cert, "not_after")) or "",
                    _get(cert, "key_alg") or "", _get(cert, "key_bits") or "",
                    _get(cert, "curve") or "", _get(cert, "sig_alg") or "",
                    _yes(_get(cert, "self_signed")),
                    _text(_get(cert, "sans")), _get(cert, "sha256") or "",
                    used])
            elif asset.role in ("private-key", "secret-key"):
                key = snap["keys"].get(asset.id)
                certificate = view.assets.get(_get(key, "certificate_id"))
                found["Keys"].append(head + [
                    asset.name, asset.role, asset.state,
                    _get(key, "algorithm") or "", _get(key, "bits") or "",
                    _get(key, "curve") or "", _get(key, "location") or "",
                    certificate.name if certificate else "",
                    _get(key, "path") or view.linked(asset, "stored-in"),
                    used])
            elif asset.role in ("identity", "trust-store"):
                found["Credentials"].append(head + [
                    asset.name, asset.role, asset.state,
                    view.linked(asset, "presents"),
                    view.linked(asset, "contains"), used])
            elif asset.role in _TLS:
                tls = snap["tls"].get(asset.id)
                found["TLS profiles"].append(head + [
                    asset.name, asset.role, asset.state,
                    _text(_get(tls, "protocols")), _text(_get(tls, "ciphers")),
                    _text(_get(tls, "groups")),
                    _yes(_get(tls, "peer_authenticated")),
                    view.linked(asset, "presents"),
                    view.linked(asset, "trusts"), used])
            elif asset.role == "listener":
                endpoint = snap["endpoints"].get(asset.id)
                profile = view.assets.get(_get(endpoint, "tls_id"))
                port = _get(endpoint, "port")
                found["Listeners"].append(head + [
                    asset.name, asset.state, view.listening(asset),
                    _get(endpoint, "address") or "",
                    "" if port is None else port,
                    profile.name if profile else ""])
            elif asset.role == "file":
                found["Files"].append([target, asset.scope, asset.name, used])
        for probe in snap.get("probes", ()):
            if dates is None:
                dates = _years()
            found["TLS endpoints"].append(endpoint_row(target, probe, dates))
        for item in snap.get("findings", ()):
            exception = item["exception"]
            found["Findings"].append([
                target, item["domain"] or "", item["subject"],
                item["rule_id"], item["severity"], item["message"],
                item["remediation"],
                "{} (until {}): {}".format(exception["id"],
                                           str(exception["expires_at"])[:10],
                                           exception["reason"])
                if exception else ""])
    return found


# The first sheet of the xlsx: what each snapshot holds, so that a sheet
# without rows is explained (a target without certificates, or one that
# was not read in full)
SUMMARY = ("Target", "Kind", "Snapshot", "Collected", "Completeness") \
    + tuple(SHEETS) + ("Problems",)


def _problem_text(problem):
    if not isinstance(problem, dict):
        return str(problem)
    where = "/".join(str(part) for part in (problem.get("scope"),
                                            problem.get("object")) if part)
    reason = str(problem.get("reason") or "")
    return "{}: {}".format(where, reason) if where else reason


def summary_rows(snapshots, found=None):
    """The rows of the summary: one for each snapshot, with how many rows
    of each sheet of `SHEETS` (as `rows` gives them, `found`) are of it."""
    found = rows(snapshots) if found is None else found
    result = []
    for snap in snapshots:
        row = snap["snapshot"]
        result.append(
            [snap["target"], snap["kind"] or "", row.id,
             _iso(row.collected_at) or "", row.completeness or ""]
            + [sum(1 for item in found[name] if item[0] == snap["target"])
               for name in SHEETS]
            + ["; ".join(_problem_text(p) for p in row.problems or ())])
    return result


def write_xlsx(snapshots, path):
    """Write the summary (`SUMMARY`) and the sheets of `SHEETS` to `path`
    (a file name or a binary file)."""
    import openpyxl
    book = openpyxl.Workbook()
    book.remove(book.active)
    found = rows(snapshots)
    summary = book.create_sheet("Summary")
    summary.append(list(SUMMARY))
    for row in summary_rows(snapshots, found):
        summary.append(row)
    summary.freeze_panes = "A2"
    for name, values in found.items():
        sheet = book.create_sheet(name)
        sheet.append(list(SHEETS[name]))
        for row in values:
            sheet.append(row)
        sheet.freeze_panes = "A2"
    book.save(path)


def write_csv(snapshots, path):
    """Write the certificates to `path`."""
    with open(path, "wb") as fout:
        fout.write(render(snapshots, "csv"))


def render(snapshots, format):
    """
    _function_: `mast.crypto.export.render(snapshots, format)`

    Return `snapshots` (from `load`) in `format` (a key of `FORMATS`)
    as bytes. The Crypto page sends these as a download.
    """
    if format == "cbom":
        return json.dumps(cbom(snapshots), indent=1).encode("utf-8")
    if format == "xlsx":
        out = io.BytesIO()
        write_xlsx(snapshots, out)
        return out.getvalue()
    if format == "csv":
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow(SHEETS["Certificates"])
        writer.writerows(rows(snapshots)["Certificates"])
        return out.getvalue().encode("utf-8")
    if format == "endpoints-csv":
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow(ENDPOINT_COLUMNS)
        writer.writerows(rows(snapshots)["TLS endpoints"])
        return out.getvalue().encode("utf-8")
    raise ValueError("format is one of {}".format(", ".join(FORMATS)))


class Export(Params):
    snapshot: int | None = Option(
        None, short="s", help="The id of the snapshot to write. Without it, "
                              "the newest snapshot of each target.")
    appliances: list[str] = Option(
        default_factory=list, short="a", target=True,
        help="Only the newest snapshots of these targets.")
    format: str = Option(
        "cbom", short="f",
        help="cbom (CycloneDX 1.6 JSON), xlsx, csv (the certificates) or "
             "endpoints-csv (one row for each probed host:port)")
    out_file: str | None = Option(
        None, short="o", widget=OUT_FILE,
        help="The file to write. The default is in tmp/, with the "
             "extension of the format.")

    @model_validator(mode="after")
    def _known_format(self):
        if self.format not in FORMATS:
            raise ValueError("format is one of {}".format(", ".join(FORMATS)))
        if self.snapshot is not None and self.appliances:
            raise ValueError("give either a snapshot or targets, not both")
        return self


@cli.command("export", effect="read", needs=(COLLECT_CRYPTO,),
             id="crypto-export", group="inventory", exclusive=False)
def export(params: Export):
    """Write the crypto inventory to a file: a CycloneDX 1.6 CBOM (JSON),
a spreadsheet, the certificates as CSV, or the probed endpoints as CSV. Without --snapshot, the
newest snapshot of each target (or of the targets given)."""
    from mast.crypto.posture import _principal, readable_targets
    snapshots = load(params.snapshot, params.appliances,
                     readable_targets(_principal()))
    if not snapshots:
        raise ValueError("there is no snapshot yet: run mast crypto "
                         "inventory first")
    extension = FORMATS[params.format]
    path = params.out_file or os.path.join(
        "tmp", "crypto-inventory-{}{}".format(
            datetime.now().strftime("%Y%m%d%H%M%S"), extension))
    if not path.endswith(extension):
        path += extension
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "wb") as fout:
        fout.write(render(snapshots, params.format))
    say("Wrote {}".format(path))
    return Table(("Target", "Snapshot", "Collected", "File"),
                 [[s["target"], "" if s["snapshot"].id is None
                    else str(s["snapshot"].id),
                   _iso(s["snapshot"].collected_at) or "", path] for s in snapshots])
