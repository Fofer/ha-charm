import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, call
import bridge as b


class SetupTests(unittest.TestCase):
    def test_config(self):
        for original in ["", "[GATT]", "[General]\n# untouched\n[GATT]\nExchangeMTU=517\nExchangeMTU = 23\n[Policy]\nAutoEnable=false\n"]:
            result = b.bluez_config(original)
            self.assertEqual(result.count("ExchangeMTU"), 1)
            self.assertIn("[GATT]\nExchangeMTU = 64", result)
            self.assertIn("[Policy]\nAutoEnable = true", result)
            self.assertEqual(b.bluez_config(result),result)
        self.assertIn("# untouched",result)
        with self.assertRaises(ValueError):
            b.bluez_config("[GATT]\n[GATT]")

    def test_power_retry_and_idempotent_setup(self):
        with tempfile.TemporaryDirectory() as d, patch.object(b,"bt",side_effect=["Powered: no","OK","Powered: yes","Powered: yes"]*2) as bt, patch.object(b.time,"sleep"):
            p=Path(d)/"main.conf"
            p.write_text("[GATT]\n")
            run=b.subprocess.run
            def fake(cmd, **kw):
                if cmd[0]=="cp":
                    return run(cmd, **kw)
            with patch.object(b.subprocess,"run",side_effect=fake) as runner:
                b.setup_bluetooth(p)
                b.setup_bluetooth(p)
                self.assertEqual(Path(str(p)+".pre-charm").read_text(),"[GATT]\n")
                self.assertIn(call(["rfkill","unblock","bluetooth"],check=True),runner.call_args_list)
                self.assertEqual(runner.call_args_list.count(call(["systemctl","restart","bluetooth"],check=True)),1)
                self.assertEqual(bt.call_args_list.count(call("power","on")),2)

    def test_blocked(self):
        with tempfile.TemporaryDirectory() as d, patch.object(b,"bt",return_value="Powered: no"), patch.object(b.time,"sleep"), patch.object(b.subprocess,"run"):
            p=Path(d)/"main.conf"
            p.write_text(b.bluez_config(""))
            with self.assertRaisesRegex(SystemExit,"still off"):
                b.setup_bluetooth(p)

    def test_hostname_and_anonymous(self):
        m={}
        with patch("builtins.input",side_effect=["broker.local","no","",""]):
            self.assertTrue(b.configure_mqtt(m))
        self.assertEqual(m,dict(enabled=True,host="broker.local",port=1883,tls=False,username="",password=""))

    def test_tls_and_cancel(self):
        m={}
        with patch("builtins.input",side_effect=["server","bad","","","user"]),patch.object(b.getpass,"getpass",return_value="example"):
            b.configure_mqtt(m)
        self.assertTrue(m["tls"])
        self.assertEqual(m["port"],8883)
        with patch("builtins.input",side_effect=["",""]):
            self.assertFalse(b.configure_mqtt(m))
        self.assertTrue(m["enabled"])
