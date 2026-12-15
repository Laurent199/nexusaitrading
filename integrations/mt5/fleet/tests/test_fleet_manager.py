import importlib.util
import sys
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "fleet_manager.py"
spec = importlib.util.spec_from_file_location("fleet_manager", MODULE_PATH)
fleet_manager = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = fleet_manager
spec.loader.exec_module(fleet_manager)


def make_fleet(tmp_path, **overrides):
    cfg = dict(fleet_manager.DEFAULT_CONFIG)
    cfg.update(
        fleet_dir=str(tmp_path),
        state_file=str(tmp_path / "fleet_state.json"),
        provisioning_token="test-token",
        **overrides,
    )
    return fleet_manager.Fleet(cfg)


def test_slot_allocation_skips_used_slots(tmp_path):
    fleet = make_fleet(tmp_path)
    fleet.state["accounts"]["existing"] = {"slot": 1, "port": 19100, "token": "x"}
    assert fleet.allocate_slot() == 2
    assert fleet.bridge_port(2) == 19101


def test_canonical_account_id_normalizes_uuid(tmp_path):
    value = "550E8400E29B41D4A716446655440000"
    assert fleet_manager.canonical_account_id(value) == "550e8400-e29b-41d4-a716-446655440000"


def test_retire_slot_moves_terminal_state_aside(tmp_path):
    fleet = make_fleet(tmp_path)
    slot_dir = fleet.slot_dir(1)
    slot_dir.mkdir(parents=True)
    (slot_dir / "terminal64.exe").write_text("template")
    fleet.retire_slot_dir(1)
    assert not slot_dir.exists()
    retired = list((tmp_path / "retired").iterdir())
    assert len(retired) == 1
    assert (retired[0] / "terminal64.exe").exists()


def test_post_assignments_tags_node_and_batches(monkeypatch, tmp_path):
    fleet = make_fleet(tmp_path, node_id="eu-1")
    calls = []

    class Response:
        def raise_for_status(self):
            return None

    class Client:
        def post(self, url, headers=None, json=None):
            calls.append((url, headers, json))
            return Response()

    fleet.http = Client()
    assignments = [{"account_id": str(i), "status": "error"} for i in range(101)]
    fleet.post_assignments(assignments)
    assert len(calls) == 2
    assert len(calls[0][2]["assignments"]) == 100
    assert len(calls[1][2]["assignments"]) == 1
    assert calls[0][2]["assignments"][0]["node_id"] == "eu-1"


def test_example_config_is_valid_json():
    import json

    path = Path(__file__).resolve().parents[1] / "fleet_config.example.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["node_id"] == "node-1"
    assert data["error_backoff_seconds"] == 300
