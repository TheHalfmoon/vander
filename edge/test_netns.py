import errno
import json
import socket
import sys
import unittest

from edge.netns import ANSWER, QUESTION, REFUSED, REQUEST, PackageNetwork
from edge.policy import Edge, REQUIRED, Workload


@unittest.skipUnless(sys.platform == "linux", "requires Linux user and network namespaces")
class NamespaceTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.edge = Edge(":memory:", lambda w, evidence: True,
                         lambda w, p, a: w.organization == p and a == "package",
                         clock=lambda: self.now)
        self.addCleanup(self.edge.db.close)

    def start(self, tenant, epoch=1, principal=None):
        workload = Workload(tenant, "project", "task", tenant, epoch)
        self.assertTrue(self.edge.admit(workload, dict.fromkeys(REQUIRED, True)))
        return self.enterContext(PackageNetwork(self.edge, workload, principal or tenant))

    def check(self, net, allowed):
        self.assertEqual(net.probe(b"Dab" + QUESTION), b"Dab" + (ANSWER if allowed else REFUSED))
        self.assertEqual(net.probe(b"T" + REQUEST), b"Tsynthetic package" if allowed else b"T")
        self.assertEqual(json.loads(net.probe(b"routes")), [errno.ENETUNREACH] * 5)
        self.assertEqual(net.events["fault"], 0)

    def test_concurrent_tenants_and_lifecycle(self):
        first = self.start("blue")
        second = self.start("red")
        self.assertNotEqual(first.namespace, second.namespace)
        self.check(first, False)
        first.configure(True)
        self.check(first, True)
        self.check(second, False)
        with socket.socket() as host:
            host.bind(("127.0.0.1", 0))
            host.listen()
            self.assertEqual(int(first.probe(b"L%d" % host.getsockname()[1])), errno.ECONNREFUSED)
        first.configure(False)
        self.check(first, False)
        first.rollback()
        self.check(first, True)
        second.configure(True)
        first.revoke()
        for operation in (first.rollback, lambda: first.configure(True)):
            with self.assertRaises(PermissionError):
                operation()
        self.check(first, False)
        self.check(second, True)
        self.assertEqual(first.events["package-allow"], 2)
        self.assertEqual(first.events["dns-deny"], 3)
        self.doCleanups()
        for net in (first, second):
            self.assertEqual(net.process.returncode, 0)
            self.assertFalse(net.worker.is_alive())
            self.assertEqual([net.proxy.fileno(), net.dns.fileno(), net.channel.fileno()], [-1] * 3)

    def test_dns_wire_and_failed_transfer(self):
        import struct
        from unittest.mock import Mock
        net = self.start("blue")
        net.probe(b"T"+REQUEST)
        net.configure(True)
        packet = net.probe(b"Dab"+QUESTION)[1:]
        self.assertEqual(struct.unpack("!HHHHHH",packet[:12]), (0x6162,0x8500,1,1,0,0))
        self.assertEqual(struct.unpack("!HHHIH4s", packet[-16:]),
                         (0xc00c,1,1,0,4,socket.inet_aton("127.0.0.1")))
        conn = Mock()
        conn.recv.side_effect = [REQUEST,b""]
        conn.sendall.side_effect = BrokenPipeError()
        with self.assertRaises(BrokenPipeError):
            net._deliver(conn)
        self.assertEqual(self.edge.db.execute("select used from transfers").fetchone()[0],17)
        events = self.edge.db.execute("select event,allowed,size from audit where event like 'mirror-%' order by id").fetchall()
        self.assertEqual(events,[("mirror-authorized",0,0),("mirror-authorized",1,17),
                                 ("mirror-send-failed",0,0)])

    def test_pin_and_invalid_requests(self):
        net = self.start("blue")
        net.configure(True)
        for question in (QUESTION.replace(b"packages", b"metadata"), QUESTION + b"x",
                         QUESTION[:-4] + bytes.fromhex("001c0001")):
            self.assertEqual(net.probe(b"Dxy" + question), b"Dxy" + REFUSED)
        for request in (REQUEST.replace(b"packages", b"metadata"), REQUEST + b"x", b"GET /\n"):
            self.assertEqual(net.probe(b"T" + request), b"T")
        self.assertFalse(self.edge.db.execute("select * from transfers").fetchall())
        self.check(net, True)

    def test_revoke_during_request(self):
        net = self.start("blue")
        net.configure(True)
        self.assertEqual(net.probe(b"H" + REQUEST), b"connected")
        self.edge.revoke(net.workload)
        self.assertEqual(net.probe(b"finish"), b"T")
        self.assertFalse(self.edge.db.execute("select * from transfers").fetchall())
        self.check(net, False)

    def test_peer_exit(self):
        net = self.start("blue")
        net.configure(True)
        net.channel.shutdown(socket.SHUT_WR)
        net.worker.join(timeout=3)
        self.assertFalse(net.worker.is_alive())
        self.assertEqual(net.events["peer-exit"], 1)
        self.assertNotIn(net.workload, self.edge.active)
        with self.assertRaises(PermissionError):
            net.configure(True)

    def test_membership_epoch_expiry_shutdown(self):
        wrong = self.start("blue", principal="red")
        wrong.configure(True)
        self.check(wrong, False)
        old = self.start("red")
        old.configure(True)
        self.check(old, True)
        new = self.start("red", epoch=2)
        new.configure(True)
        self.check(old, False)
        self.check(new, True)
        self.now = 3600 * 10**9
        self.check(new, False)
        fresh = self.start("green")
        fresh.configure(True)
        self.check(fresh, True)
        self.edge.shutdown()
        self.check(fresh, False)
