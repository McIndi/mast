"""
Unit tests of the checks of `mast.crypto.probe` on what MAST connects to
(W18 of the review of 2026-12-11): the probe of a `host:port` that is no
target connects to the address that was checked, not to a new answer of
DNS; an endpoint target may not be on a loopback, link-local, multicast
or unspecified address that `[probe] allow` does not name.
"""
import ipaddress
import socket
from types import SimpleNamespace
from unittest import mock

from mast import registry
from mast.crypto import endpoint, probe
from mast.testsuite.unit.test_mast_jobs import SqliteCase

ALLOW_10 = [(ipaddress.ip_network("10.0.0.0/8"), None)]


def rebinding(*answers):
    """A getaddrinfo that answers each address in turn, then the last."""
    answers = list(answers)

    def getaddrinfo(host, port, *args, **kw):
        address = answers.pop(0) if len(answers) > 1 else answers[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))]
    return getaddrinfo


class Refused(OSError):
    pass


class TestRebinding(SqliteCase):

    def setUp(self):
        super().setUp()
        # otto is no user: the allow list decides
        patcher = mock.patch("mast.permissions.decide",
                             return_value=SimpleNamespace(allowed=False))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_probe_connects_to_the_checked_address(self):
        who = SimpleNamespace(acts_for="otto", system=False)
        connections = []

        def create_connection(address, timeout=None):
            connections.append(address)
            raise Refused("refused")
        with mock.patch("socket.getaddrinfo",
                        side_effect=rebinding("10.0.0.5", "127.0.0.1")), \
                mock.patch("socket.create_connection",
                           side_effect=create_connection):
            addresses = probe.check_extra(who, "evil.example", 8443, ALLOW_10)
            self.assertEqual([str(a) for a in addresses], ["10.0.0.5"])
            probe.probe_port("evil.example", 8443, timeout=1,
                             address=addresses)
        self.assertTrue(connections)
        self.assertEqual(set(connections), {("10.0.0.5", 8443)})

    def test_the_probe_command_pins_the_address(self):
        who = SimpleNamespace(acts_for="otto", system=False)
        seen = []

        def probe_port(host, port, timeout=10, server_name=None,
                       address=None, ciphers=False, deadline=None):
            seen.append((host, port, [str(a) for a in address]))
            return {"ok": False, "error": "refused", "offers": {}}
        with mock.patch("mast.crypto.posture._principal", return_value=who), \
                mock.patch.object(probe, "allowed_networks",
                                  return_value=ALLOW_10), \
                mock.patch("socket.getaddrinfo",
                           side_effect=rebinding("10.0.0.5", "127.0.0.1")), \
                mock.patch.object(probe, "probe_port", probe_port):
            probe.probe(targets=["evil.example:8443"], timeout=1)
        self.assertEqual(seen, [("evil.example", 8443, ["10.0.0.5"])])

    def test_the_name_still_goes_in_the_sni(self):
        contexts = []

        class Context(object):
            def wrap_socket(self, raw, server_hostname=None):
                contexts.append(server_hostname)
                raise Refused("no TLS")
        raw = mock.MagicMock()
        with mock.patch("socket.create_connection", return_value=raw) as made:
            with self.assertRaises(Refused):
                probe._handshake(Context(), "web.example", 443, 1,
                                 "web.example",
                                 [ipaddress.ip_address("10.0.0.5")])
        made.assert_called_once_with(("10.0.0.5", 443), timeout=1)
        self.assertEqual(contexts, ["web.example"])


class TestEndpointTargets(SqliteCase):

    def test_special_addresses_need_the_allow_list(self):
        with mock.patch.object(probe, "allowed_networks", return_value=[]):
            for address in ("127.0.0.1", "169.254.169.254", "0.0.0.0",
                            "224.0.0.1", "::1"):
                with self.subTest(address=address), \
                        self.assertRaisesRegex(registry.InvalidValue,
                                               r"not in \[probe\] allow"):
                    registry.add("e1", "endpoint", address,
                                 attributes={"port": 8443})
            # Ordinary private and public addresses are always allowed
            registry.add("e2", "endpoint", "10.1.2.3",
                         attributes={"port": 443})
            registry.add("e3", "endpoint", "192.0.2.7",
                         attributes={"port": 443})
            # A name that does not resolve now is checked when collected
            with mock.patch("socket.getaddrinfo",
                            side_effect=socket.gaierror("no name")):
                registry.add("e4", "endpoint", "later.example",
                             attributes={"port": 443})
        allowed = probe.allowed_networks("127.0.0.1:8443")
        with mock.patch.object(probe, "allowed_networks",
                               return_value=allowed):
            registry.add("e1", "endpoint", "127.0.0.1",
                         attributes={"port": 8443})
            # Another port of it is not named
            with self.assertRaises(registry.InvalidValue):
                registry.add("e5", "endpoint", "127.0.0.1",
                             attributes={"port": 22})

    def test_a_change_of_address_or_port_is_checked(self):
        allowed = probe.allowed_networks("127.0.0.1:8443")
        with mock.patch.object(probe, "allowed_networks",
                               return_value=allowed):
            registry.add("e1", "endpoint", "10.1.2.3",
                         attributes={"port": 8443})
            registry.update("e1", address="127.0.0.1")
            with self.assertRaises(registry.InvalidValue):
                registry.update("e1", attributes={"port": 22})
            with self.assertRaises(registry.InvalidValue):
                registry.update("e1", address="169.254.169.254")
        self.assertEqual(registry.get("e1").address, "127.0.0.1")
        self.assertEqual(registry.get("e1").attr("port"), 8443)

    def test_the_name_is_resolved_outside_the_write_transaction(self):
        # From a review: a slow DNS answer held the lock of the database
        import contextlib
        from mast.jobs import db
        real = db.session
        open_writes = []

        @contextlib.contextmanager
        def session(*args, **kw):
            write = kw.get("write", True)
            open_writes.append(write)
            try:
                with real(*args, **kw) as found:
                    yield found
            finally:
                open_writes.pop()
        lookups = []

        def getaddrinfo(host, *args, **kw):
            lookups.append(any(open_writes))
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "",
                     ("10.1.2.3", 0))]
        with mock.patch.object(probe, "allowed_networks", return_value=[]):
            registry.add("e1", "endpoint", "10.1.2.3",
                         attributes={"port": 443})
            with mock.patch.object(db, "session", session), \
                    mock.patch("socket.getaddrinfo", side_effect=getaddrinfo):
                registry.update("e1", address="moved.example")
                registry.update("e1", attributes={"port": 8443})
        self.assertEqual(lookups, [False, False])
        self.assertEqual(registry.get("e1").address, "moved.example")

    def test_a_name_that_moves_is_checked_when_collected(self):
        with mock.patch.object(probe, "allowed_networks", return_value=[]):
            with mock.patch("socket.getaddrinfo",
                            side_effect=rebinding("10.1.2.3")):
                target = registry.add("e1", "endpoint", "moving.example",
                                      attributes={"port": 443})
            with mock.patch("socket.getaddrinfo",
                            side_effect=rebinding("169.254.169.254")), \
                    mock.patch("socket.create_connection") as made:
                with self.assertRaisesRegex(ValueError, "link-local"):
                    endpoint.collect(target, timeout=1)
            made.assert_not_called()
