"""The committed protobuf modules must match proto/zionhq/agent.proto."""

import subprocess
import sys
from pathlib import Path

import pytest

GATEWAY = Path(__file__).resolve().parents[1]
PROTO_DIR = GATEWAY.parent / "proto"


@pytest.fixture(scope="module")
def regenerated(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("proto")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "grpc_tools.protoc",
            f"-I{PROTO_DIR}",
            f"--python_out={out}",
            f"--pyi_out={out}",
            f"--grpc_python_out={out}",
            "zionhq/agent.proto",
        ],
        check=True,
    )
    return out / "zionhq"


@pytest.mark.parametrize("name", ["agent_pb2.py", "agent_pb2.pyi", "agent_pb2_grpc.py"])
def test_committed_module_is_current(regenerated, name):
    committed = (GATEWAY / "zionhq" / name).read_text()
    assert committed == (regenerated / name).read_text(), "stale: run `make proto` and commit"
