import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from starrynet.sn_utils import sn_Emulation_Start_Thread


with TemporaryDirectory() as work:
    emulation = sn_Emulation_Start_Thread.__new__(sn_Emulation_Start_Thread)
    emulation.remote_ssh = None
    emulation.container_id_list = ["sat", "ground"]
    emulation._add_handover_links = lambda *_: None
    expired = Event()

    def disable(command):
        assert command == "docker exec ground ip link set dev B2-eth1 down"
        expired.set()
        return SimpleNamespace(returncode=0)

    def install(_):
        assert expired.wait(2), "expiry waited for install to finish"

    emulation._sdn_proactive_handover = install
    with patch("starrynet.sn_utils.sn_run_local_cmd", side_effect=disable):
        emulation._pilot_handover("expiry", 5, [], [(1, 2)], {(5, 2): set()},
                                  monotonic(), Path(work))
    row = json.loads((Path(work) / "handover_pilot.jsonl").read_text())["outgoing"][0]
    assert row["exit_status"] == 0
    assert row["deadline_margin_s"] <= 0
    print("Expiry command completed before the mocked installer returned.")
