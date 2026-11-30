"""Live tests for the Sail sandbox environment (slow, billable): `pytest -m sail`."""

import pytest

from harness.env import Environment

pytestmark = pytest.mark.sail


@pytest.fixture(scope="module")
def env():
    with Environment() as env:
        yield env


def test_shell_command(env):
    output = env.execute("echo 'hello, world'")
    assert output["returncode"] == 0
    assert output["output"] == "hello, world\n"


def test_argv_command(env):
    output = env.execute(["echo", "hello, world"], shell=False)
    assert output["returncode"] == 0
    assert output["output"] == "hello, world\n"


def test_failing_command(env):
    output = env.execute("python -c 'print(\"hello, world\"); raise Exception(\"test exception\")'")
    assert output["returncode"] != 0
    assert "hello, world\n" in output["output"]
    assert "test exception" in output["output"]


def test_env_path_survives_shell(env):
    """PATH from env_defaults must reach the command (conda activation relies on it)."""
    env.env_defaults["PATH"] = "/opt/marker:" + env.execute("printenv PATH")["output"].strip()
    try:
        assert env.execute("printenv PATH")["output"].startswith("/opt/marker:")
    finally:
        env.env_defaults.pop("PATH")
