# -*- coding: utf-8 -*-
# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
_module_: `mast.web.parity`

Where the web UI does what each command of the command line does, so
that the web UI is a superset of the command line, and stays one.

A command that the web UI offers in "Run a command" (see
`mast.web.catalog.offered`) needs nothing here. Every other command is
either in `PAGES`, with the page that does what it does (a path, and
the view of its tabs after `#`), or in `CLI_ONLY`, with the reason
that it is only on the command line. The tests
(`test_every_command_has_a_place_in_the_web_ui`) fail for a command
that is in neither, so a new command cannot leave the web UI behind
unnoticed.
"""

__all__ = ["PAGES", "CLI_ONLY", "place_of"]

_MONITORING = "/admin/monitoring"
_STATUS = "/targets"
_TARGETS = "/admin/targets#targets"
_FLEETS = "/admin/targets#fleets"
_CREDENTIALS = "/admin/credentials"
_JOBS = "/jobs#jobs"
_SCHEDULES = "/admin/schedules"
_USERS = "/admin/users#users"
_TOKENS = "/admin/users#tokens"
_SSO = "/admin/users#sso"
_GROUPS = "/admin/permissions#groups"
_SETS = "/admin/permissions#sets"
_CHECK = "/admin/permissions#check"

_AUDIT = "/admin/audit"

PAGES = {
    # mast audit
    "core.read-audit": _AUDIT,
    "core.show-audit": _AUDIT,
    "core.export-audit": _AUDIT,
    "core.verify-audit": _AUDIT,
    "core.audit-destinations": _AUDIT,
    # mast monitoring
    "core.set-monitoring": _MONITORING,
    "core.list-monitoring": _MONITORING,
    "core.remove-monitoring": _MONITORING,
    # mast status
    "core.list-status": _STATUS,
    "core.show-status": "/targets/<name>",
    "core.status-history": "/targets/<name>#charts",
    "core.export-status": _STATUS,
    # mast targets
    "core.add-target": _TARGETS,
    "core.update-target": _TARGETS,
    "core.remove-target": _TARGETS,
    "core.list-targets": _TARGETS,
    "core.show-target": _TARGETS,
    "core.extend-target": _TARGETS,
    "core.set-target-extension": _TARGETS,
    "core.unextend-target": _TARGETS,
    "core.trust-target": _TARGETS,
    "core.pin-target": _TARGETS,
    "core.unpin-target": _TARGETS,
    "core.review-target": _TARGETS,
    "core.export-targets": "/admin/targets#migration",
    "core.target-permissions": "/targets/<name>#permissions",
    "core.fleet-permissions": "/fleets/<name>#permissions",
    # mast fleets
    "core.add-fleet": _FLEETS,
    "core.update-fleet": _FLEETS,
    "core.set-fleet-members": _FLEETS,
    "core.remove-fleet": _FLEETS,
    "core.list-fleets": _FLEETS,
    # mast credentials
    "core.add-credential": _CREDENTIALS,
    "core.replace-credential": _CREDENTIALS,
    "core.update-credential": _CREDENTIALS,
    "core.rebind-credential": _CREDENTIALS,
    "core.delete-credential": _CREDENTIALS,
    "core.list-credentials": _CREDENTIALS,
    "core.show-credential": _CREDENTIALS,
    "core.test-credential": _CREDENTIALS,
    "core.list-credential-uses": _CREDENTIALS,
    "core.credential-audit": _CREDENTIALS,
    # mast jobs
    "core.list-jobs": _JOBS,
    "core.show-job": "/jobs/<id>",
    "core.follow-job": "/jobs/<id>#progress",
    "core.cancel-job": "/jobs/<id>",
    "core.list-workers": "/jobs#workers",
    "core.prune-jobs": "/jobs#maintenance",
    # mast schedules
    "core.add-schedule": _SCHEDULES,
    "core.update-schedule": _SCHEDULES,
    "core.enable-schedule": _SCHEDULES,
    "core.disable-schedule": _SCHEDULES,
    "core.remove-schedule": _SCHEDULES,
    "core.list-schedules": _SCHEDULES,
    "core.run-schedule": _SCHEDULES,
    # mast users
    "core.add-user": _USERS,
    "core.set-user-password": _USERS,
    "core.disable-user": _USERS,
    "core.enable-user": _USERS,
    "core.unlock-user": _USERS,
    "core.delete-user": _USERS,
    "core.list-users": _USERS,
    "core.list-tokens": _TOKENS,
    "core.issue-token": _TOKENS,
    "core.revoke-token": _TOKENS,
    # mast sso
    "core.show-sso": _SSO,
    "core.map-sso-group": _SSO,
    "core.unmap-sso-group": _SSO,
    "core.check-sso": _SSO,
    "core.link-sso-user": _USERS,
    "core.cancel-sso-link": _USERS,
    # mast permissions
    "core.add-permission-set": _SETS,
    "core.update-permission-set": _SETS,
    "core.remove-permission-set": _SETS,
    "core.list-permission-sets": _SETS,
    "core.list-permission-templates": _SETS,
    "core.show-permission-set": _SETS,
    "core.add-permission-rule": _SETS,
    "core.remove-permission-rule": _SETS,
    "core.check-permission": _CHECK,
    "core.show-effective-permissions": "/admin/permissions#effective",
    # mast groups
    "core.add-group": _GROUPS,
    "core.update-group": _GROUPS,
    "core.remove-group": _GROUPS,
    "core.list-groups": _GROUPS,
    "core.show-group": _GROUPS,
    "core.grant-permission-set": _GROUPS,
    "core.revoke-permission-set": _GROUPS,
    "core.add-group-member": _GROUPS,
    "core.remove-group-member": _GROUPS,
    # mast plugins
    # mast config
    "core.list-config": "/admin/config",
    "core.set-config": "/admin/config",
    "core.unset-config": "/admin/config",
    "core.list-plugins": "/admin/plugins#plugins",
    "core.list-kinds": "/admin/plugins#kinds",
    # The shells of the plugins: the Terminal page
    "datapower.terminal": "/terminal",
    "datapower.ssh": "/terminal",
    "linux.terminal": "/terminal",
}

CLI_ONLY = {
    "core.add-endpoint-targets":
        "It reads a file of host:port lines on the MAST host and adds up "
        "to 1000 endpoint targets in one step; the web UI adds a target "
        "at a time (Targets page).",
    "core.audit-webhooks":
        "It shows the secret of each webhook of the audit trail, which the "
        "web UI never handles: only the owner of the MAST home reads it.",
    "core.add-first-admin":
        "It makes the first admin of a new home, before anyone can log "
        "in to the web UI.",
    "core.add-service-account":
        "Its token is written to a file that only the owner of the MAST "
        "home can read; the web UI never handles that secret. The web UI "
        "lists and revokes the tokens.",
    "core.rotate-service-token":
        "The same: the new token goes to a file on the MAST host, never "
        "through a browser.",
    "core.set-sso-secret":
        "The client secret goes to a file that only the owner of the MAST "
        "home can read, never through a browser.",
    "core.rotate-credential-key":
        "It re-encrypts the credential store with a new key file on the "
        "MAST host, which the web server itself reads.",
    "core.import-targets":
        "It reads the hosts.conf, environments.conf and appliances.conf "
        "of a MAST 3.x home on the MAST host, and renames them.",
    "core.upgrade-db":
        "It changes the schema of the job database, which the web server "
        "uses while it runs.",
    "core.downgrade-db":
        "The same as upgrade-db.",
    "core.purge-tables":
        "It drops the tables of the job database: only on the host, "
        "with the web server stopped.",
}


def place_of(command_id):
    """
    _function_: `mast.web.parity.place_of(command_id)`

    Where the web UI does what the command `command_id` does: a page of
    `PAGES`, "Run a command" for one that it offers, or None for one of
    `CLI_ONLY` (and for an unknown one).
    """
    if command_id in PAGES:
        return PAGES[command_id]
    if command_id in CLI_ONLY:
        return None
    from mast.jobs import registry
    from mast.web import catalog
    try:
        command = registry.resolve(command_id)
    except registry.UnknownCommand:
        return None
    return "Run a command" if catalog.offered(command) else None
