import sys
import unittest
from unittest.mock import Mock, patch
from pathlib import Path
import pexpect
import bridge as b

MAC = "AA:BB:CC:DD:EE:FF"


class PairTests(unittest.TestCase):
    def test_noisy_scan_before_selection(self):
        # Flood a real pseudo-terminal well past its buffer while the picker is open.
        child = pexpect.spawn(sys.executable, ["-u", "-c", """
import os,sys
for n in range(5000):
    print("[CHG] unrelated Bluetooth RSSI -71")
print("READY", file=sys.stderr)
sys.stdin.readline()
print("Pairing successful")
"""], encoding="utf8", timeout=3)
        try:
            with b.drain_scan(child):
                import time
                time.sleep(0.5)
            child.sendline("pair " + MAC)
            child.expect("Pairing successful")
            self.assertNotIn("RSSI",child.before)
        finally:
            child.close(force=True)

    def trial(self, bonded, connected=True):
        c = {"remotes":[]}
        agent = Mock()
        agent.read_nonblocking.side_effect = pexpect.EOF("done")
        agent.expect.side_effect = [0,0,pexpect.TIMEOUT("missed reply")]
        state = dict(Name="TiVo_S6V_Remote", Paired="yes" if bonded else "no",
                     Trusted="yes", Connected="yes" if connected else "no")
        self.save = Mock()
        with patch.object(pexpect,"spawn",return_value=agent), patch.object(Path,"exists",return_value=True), \
             patch.object(b,"bt",return_value=f"Device {MAC} TiVo_S6V_Remote"), \
             patch.object(b,"info",side_effect=[dict(state,Paired="no")]+[state]*30), \
             patch.object(b,"save",self.save), patch.object(b,"report"), patch.object(b,"restart"), \
             patch.object(b.time,"sleep"), patch.object(b.time,"monotonic",side_effect=[0,36]), patch.object(b,"nodes",return_value=[]):
            b.pair(c,MAC)
        return c["remotes"]

    def test_missed_reply_with_confirmed_pair(self):
        self.assertEqual(self.trial(True), [MAC])

    def test_timeout_no_bond(self):
        with self.assertRaisesRegex(SystemExit,"timed out while pairing "+MAC):
            self.trial(False)
        self.save.assert_not_called()

    def test_disconnected_after_pair(self):
        with self.assertRaisesRegex(SystemExit,"disconnected"):
            self.trial(True,False)
        self.save.assert_not_called()
