# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""Mark the source checkout's default tests before pytest selects a tier."""

from pathlib import Path

import pytest


# A mixed module names each class. Use "<module>" for its top-level tests.
_TIERS = {
    "mast/testsuite/build": {
        "test_assemble": "component",
        "test_bundle_inventory": "unit",
        "test_develop": "component",
        "test_python_dist": "unit",
        "test_scripts": {
            "TestPosixScripts": "component",
            "TestScriptsDirectory": "unit",
        },
        "test_slow": "component",
    },
    "mast/testsuite/unit": {
        "test_mast_audit": "component",
        "test_mast_audit_auth": "component",
        "test_mast_audit_ops": "component",
        "test_mast_audit_read": "component",
        "test_mast_audit_sinks": "component",
        "test_mast_auth": {
            "TestAuthorize": "component",
            "TestLoginsDoNotHoldTheLock": "component",
            "TestMastUsers": "component",
            "TestPasswords": "unit",
            "TestQueueRoles": "component",
            "TestQueueRolesPostgres": "component",
            "TestUsers": "component",
            "TestUsersPostgres": "component",
        },
        "test_mast_backups": "component",
        "test_mast_cli": "unit",
        "test_mast_commands": {
            "TestCatalog": "unit",
            "TestCoreAndPluginVersions": "unit",
            "TestDeclarations": "unit",
            "TestIdentity": "unit",
            "TestKinds": "unit",
            "TestMastCommand": "component",
            "TestPluginApi": "unit",
            "TestPrivateFiles": "unit",
            "TestRegistration": "unit",
            "TestV3Names": "unit",
        },
        "test_mast_config_settings": {
            "TestDatabase": "unit",
            "TestEntries": "unit",
            "TestSet": "component",
            "TestUnset": "component",
        },
        "test_mast_conformance": "component",
        "test_mast_credentials": {
            "TestCommandLineRefusal": "component",
            "TestCredentialKinds": "unit",
            "TestCredentialTypes": "component",
            "TestCredentialsApi": "component",
            "TestKeyFile": "unit",
            "TestMastCredentials": "component",
            "TestStore": "component",
            "TestStorePostgres": "component",
            "TestTesting": "component",
            "TestUse": "component",
            "TestUsePostgres": "component",
        },
        "test_mast_cron_properties": "unit",
        "test_mast_cron_schedules": "unit",
        "test_mast_crypto_certificate_properties": "unit",
        "test_mast_crypto_endpoint": "component",
        "test_mast_crypto_listening": "unit",
        "test_mast_crypto_probe": "component",
        "test_mast_crypto_probe_ciphers": {
            "TestSyntheticHandshakes": "unit",
            "TestLoopbackServer": "component",
            "TestCBOM": "component",
            "TestStatusEndToEnd": "component",
        },
        "test_mast_crypto_records": "component",
        "test_mast_crypto_rules": "component",
        "test_mast_daemon_program": "unit",
        "test_mast_deployment": "component",
        "test_mast_docs": {
            "TestCliMigrationMap": "unit",
            "TestDocuments": "unit",
            "TestGendocs": "unit",
            "TestPermissionSetExamples": "component",
            "TestWebDocs": "component",
        },
        "test_mast_fixtures": "unit",
        "test_mast_home": {
            "TestConsoleScript": "component",
            "TestCtrlC": "unit",
            "TestEnter": "unit",
            "TestFindFrom": "unit",
            "TestFindHome": "component",
        },
        "test_mast_identity": "component",
        "test_mast_imports": "unit",
        "test_mast_job_identity": "component",
        "test_mast_jobs": {
            "TestCancel": "component",
            "TestCancelPollSeconds": "unit",
            "TestCancelPostgres": "component",
            "TestClaim": "component",
            "TestClaimPostgres": "component",
            "TestCommandLine": "component",
            "TestCommandLinePostgres": "component",
            "TestCommandLineProcess": "component",
            "TestCommandLineProcessPostgres": "component",
            "TestJobTargets": "component",
            "TestJobTargetsPostgres": "component",
            "TestLease": "component",
            "TestLeasePostgres": "component",
            "TestMastJobs": "component",
            "TestMastJobsPostgres": "component",
            "TestRunner": "component",
            "TestRunnerPostgres": "component",
            "TestSchema": "component",
            "TestSchemaPostgres": "component",
            "TestStart": "component",
            "TestStartPostgres": "component",
            "TestSubmit": "component",
            "TestSubmitPostgres": "component",
            "TestTheOutcomeOfEachTarget": "component",
            "TestWorker": "component",
            "TestWorkerPostgres": "component",
            "TestWorkerProcess": "component",
            "TestWorkerProcessPostgres": "component",
            "TestWorkersTogether": "component",
            "TestWorkersTogetherPostgres": "component",
        },
        "test_mast_jobs_children": "component",
        "test_mast_jobs_schedules": {
            "TestCommandLine": "component",
            "TestCron": "unit",
            "TestFiring": "component",
            "TestFiringPostgres": "component",
            "TestPassive": "component",
            "TestPassivePostgres": "component",
            "TestQueueScheduler": "component",
            "TestRetention": "component",
            "TestRetentionPostgres": "component",
            "TestScheduleApi": "component",
            "TestSchedules": "component",
            "TestSignals": "component",
            "TestWorkersRunIt": "component",
        },
        "test_mast_keyfile": "unit",
        "test_mast_logging_layout": "unit",
        "test_mast_mastd": {
            "TestDaemon": "component",
            "TestEventLog": "unit",
            "TestMASTd": "component",
            "TestPluginHost": "component",
            "TestScheduler": "component",
            "TestSchedulerThread": "component",
            "TestWorkerPlugin": "component",
        },
        "test_mast_onboarding": "component",
        "test_mast_packaging": "unit",
        "test_mast_page_provider": "component",
        "test_mast_permission_matrix": "component",
        "test_mast_permissions": {
            "TestApi": "component",
            "TestCommandLine": "component",
            "TestDecisions": "component",
            "TestDecisionsPostgres": "component",
            "TestPaths": "unit",
            "TestRules": "component",
            "TestTheUpgradeTo0009": "component",
            "TestWhoSeesWhat": "component",
        },
        "test_mast_permissions_relevant": "component",
        "test_mast_plugin_dev": {
            "TestCheck": "component",
            "TestImports": "unit",
            "TestNew": "component",
        },
        "test_mast_plugin_package": "component",
        "test_mast_registry": "component",
        "test_mast_registry_auth": "component",
        "test_mast_remote": "component",
        "test_mast_roles": {
            "TestAsUser": "component",
            "TestBindings": "component",
            "TestManifestTemplates": "unit",
            "TestSyncRoles": "component",
            "TestTemplates": "component",
            "TestTheGuards": "component",
            "TestTheRoles": "component",
        },
        "test_mast_roles_upgrade": "component",
        "test_mast_roles_upgrade_released": "component",
        "test_mast_schemas": "component",
        "test_mast_selftest": "component",
        "test_mast_setup": "component",
        "test_mast_sso": "component",
        "test_mast_status": {
            "TestAPollAsAJob": "component",
            "TestCollect": "component",
            "TestFleetSummaries": "unit",
            "TestHealth": "unit",
            "TestMonitoringSettings": "component",
            "TestRetention": "component",
            "TestRollups": "component",
            "TestTheApi": "component",
            "TestTheManifest": "unit",
            "TestWhichFleetPolls": "component",
            "TestWhoReads": "component",
        },
        "test_mast_status_network": "unit",
        "test_mast_support": {
            "TestBuild": "component",
            "TestRedact": "unit",
            "TestWrite": "component",
        },
        "test_mast_terminal": "component",
        "test_mast_testing": {
            "TestCheckFixtures": "unit",
            "TestPluginCase": "component",
            "TestPluginCasePostgres": "component",
            "TestTheHome": "component",
        },
        "test_mast_transcript": "unit",
        "test_mast_trust_deadline": "component",
        "test_mast_util": "unit",
        "test_mast_web_api": {
            "TestAdminConfig": "component",
            "TestAdminSupport": "component",
            "TestAdminUsers": "component",
            "TestApiAccess": "component",
            "TestApiPostgres": "component",
            "TestBootstrap": "component",
            "TestChoices": "component",
            "TestCliParity": "component",
            "TestCommandsApi": "component",
            "TestConnectivity": "component",
            "TestHelp": "component",
            "TestJobsApi": "component",
            "TestPages": "component",
            "TestParityGuard": "unit",
            "TestResultData": "unit",
            "TestSubmit": "component",
            "TestUploadsAndFiles": "component",
        },
        "test_mast_web_certificate": {
            "TestCheckCertificate": "unit",
            "TestGenCert": "component",
            "TestMastdPlugin": "unit",
        },
        "test_mast_web_complete": {
            "TestApi": "component",
            "TestMatch": "unit",
            "TestOptionHint": "unit",
        },
        "test_mast_web_facts": "unit",
        "test_mast_web_hostile_input": "component",
        "test_mast_web_nav": "unit",
        "test_mast_web_pages": "component",
        "test_mast_web_security": {
            "TestBadTokens": "component",
            "TestCacheControl": "component",
            "TestClassicIsGone": "component",
            "TestContentSecurityPolicy": "component",
            "TestCookie": "component",
            "TestHsts": "component",
            "TestLogin": "component",
            "TestNewAppCsrf": "component",
            "TestServerName": "unit",
            "TestSessionEnds": "component",
            "TestStart": "unit",
        },
        "test_mast_web_signals": "unit",
        "test_mast_web_targets": "component",
        "test_mast_web_views": "component",
        "test_mast_xor": "unit",
    },
    "plugins/mast-datapower/mast_datapower/tests/regression": {
        "test_datapower_py": "component",
    },
    "plugins/mast-datapower/mast_datapower/tests/unit": {
        "test_mast_datapower_accounts": "component",
        "test_mast_datapower_backups": "component",
        "test_mast_datapower_commands": "unit",
        "test_mast_datapower_credentials": "component",
        "test_mast_datapower_crypto": "component",
        "test_mast_datapower_crypto_inventory": "component",
        "test_mast_datapower_crypto_posture": "component",
        "test_mast_datapower_crypto_pqc": {
            "TestEffectiveGroups": "unit",
            "TestEffectiveGroupsAgainstTheContainers": "unit",
            "TestPqcRules": "component",
            "TestPqcRulesPostgres": "component",
            "TestProbe": "component",
            "TestProbePostgres": "component",
            "TestSettings": "component",
            "TestTheCollectorReadsStatusAndPorts": "unit",
        },
        "test_mast_datapower_crypto_records": "component",
        "test_mast_datapower_deployment": "component",
        "test_mast_datapower_developer": "component",
        "test_mast_datapower_environment": "component",
        "test_mast_datapower_fixtures": "unit",
        "test_mast_datapower_home": {
            "TestOutcome": "unit",
            "TestSomaSpecFile": "component",
        },
        "test_mast_datapower_import_v3": "component",
        "test_mast_datapower_imports": "unit",
        "test_mast_datapower_index": {
            "TestFindingsAndChanges": "unit",
            "TestRead": "unit",
            "TestViews": "component",
        },
        "test_mast_datapower_jobs": "component",
        "test_mast_datapower_logging": "component",
        "test_mast_datapower_network": "component",
        "test_mast_datapower_packaging": "unit",
        "test_mast_datapower_page_provider": "unit",
        "test_mast_datapower_plugin": "unit",
        "test_mast_datapower_registry_files": "component",
        "test_mast_datapower_schedules": "component",
        "test_mast_datapower_schemas": "component",
        "test_mast_datapower_ssh": "component",
        "test_mast_datapower_status": "component",
        "test_mast_datapower_system": "component",
        "test_mast_datapower_tls": "component",
        "test_mast_datapower_views": "unit",
        "test_mast_datapower_web_api": {
            "TestApi": "component",
            "TestResultData": "unit",
        },
        "test_mast_no_secret_leaks": "component",
    },
    "plugins/mast-linux/mast_linux/tests/unit": {
        "test_mast_linux": "component",
        "test_mast_linux_crypto": {
            "TestCollect": "component",
            "TestEndpoints": "component",
            "TestPaths": "unit",
            "TestWithoutOpenSSL": "component",
        },
        "test_mast_linux_fixtures": "unit",
        "test_mast_linux_helper_version": "unit",
        "test_mast_linux_index": {
            "TestChanges": "component",
            "TestCollect": "component",
            "TestFirewallWalk": "unit",
            "TestImports": "component",
            "TestOutDirs": "component",
            "TestPage": "component",
            "TestRetention": "component",
            "TestRules": "component",
            "TestScopes": "component",
            "TestSearches": "component",
            "TestTables": "component",
            "TestVersions": "unit",
            "TestViewActions": "unit",
        },
        "test_mast_linux_network": {
            "Parse": "unit",
            "TestAChangeThatCutsTheConnection": "component",
        },
        "test_mast_linux_packaging": "unit",
        "test_mast_linux_page_provider": "unit",
        "test_mast_linux_path_attributes": {
            "TestPathAttributes": "unit",
            "TestTargetPaths": "component",
        },
    },
}

_SLOW_MODULES = {"mast/testsuite/build/test_slow.py"}


def pytest_addoption(parser):
    """_function_: `mast.testsuite.tiers.pytest_addoption(parser)`

    Add an option to save the selected test IDs.
    """
    parser.addoption("--export-test-nodeids", metavar="PATH",
                     help="Write the selected test IDs to PATH.")


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    """_function_: `mast.testsuite.tiers.pytest_collection_modifyitems(config, items)`

    Assign a tier before pytest handles marker selection.
    """
    root = config.rootpath
    default_paths = {root / name for name in config.getini("testpaths")}
    missing = set()
    for item in items:
        if default_paths.isdisjoint((*item.path.parents, item.path)):
            continue
        path = item.path.relative_to(root)
        tier = _TIERS.get(path.parent.as_posix(), {}).get(path.stem)
        module = path.as_posix()
        label = module
        if isinstance(tier, dict):
            cls = getattr(item, "cls", None)
            class_name = cls.__name__ if cls else "<module>"
            tier = tier.get(class_name)
            label += "::" + class_name
        if tier is None:
            missing.add(label)
            continue
        item.add_marker(tier)
        if module in _SLOW_MODULES:
            item.add_marker("slow")
    if missing:
        raise pytest.UsageError(
            "Assign a test tier in mast/testsuite/tiers.py:\n  "
            + "\n  ".join(sorted(missing)))


def pytest_collection_finish(session):
    """_function_: `mast.testsuite.tiers.pytest_collection_finish(session)`

    Save the selected test IDs with forward slashes in their paths.
    """
    output = session.config.getoption("--export-test-nodeids")
    if not output:
        return
    output = session.config.invocation_params.dir / Path(output)
    node_ids = []
    for item in session.items:
        path, separator, test = item.nodeid.partition("::")
        node_ids.append(path.replace("\\", "/") + separator + test)
    output.write_text("\n".join(sorted(node_ids)) + "\n",
                      encoding="utf-8", newline="\n")
