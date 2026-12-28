# -*- coding: utf-8 -*-
# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
_module_: `mast._version`

`mast version`: the version of MAST and of each installed plugin. It
needs no MAST home.
"""
from mast import __version__

__all__ = ["program"]


def version_parser():
    """The options of `mast version`."""
    import argparse
    return argparse.ArgumentParser(
        prog="mast version",
        description="Show the version of MAST and of each plugin.")


def program(argv):
    """
    _function_: `mast._version.program(argv)`

    Print the version of core and of each plugin. Return 0.
    """
    from mast import plugins
    version_parser().parse_args(argv)
    print("McIndi's Automated Solutions Tool")
    print("Version {}".format(__version__))
    for name, manifest in sorted(plugins.manifests().items()):
        print("  {} ({}) {}".format(name, manifest.title, manifest.version))
    print("\nCopyright 2015-2026 McIndi Solutions, LLC")
    print("Licensed under the Business Source License 1.1; see LICENSE.")
    print("Third-party licenses: see THIRD_PARTY_NOTICES.md and the folder licenses/.")
    return 0
