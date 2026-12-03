"""Sandboxed command execution on Sail Sailboxes (https://docs.sailresearch.com).

Needs `SAIL_API_KEY` in the environment (or a `sail auth login` credential).
"""

import posixpath
import shlex
import uuid

import sail


class Environment:
    """Executes bash commands in a Sailbox booted from a registry image."""

    def __init__(
        self,
        image: str = "python:3.12",
        cwd: str = "/",
        runtime_timeout: float = 600,
        conda_env: str | None = None,
        app_name: str = "rl-vs-harness",
        max_lifetime_seconds: int = 4 * 3600,
        **create_kwargs,
    ):
        """Boot a Sailbox and block until it is running.

        Args:
            image: A Debian/Ubuntu-based registry image, e.g. a SWE-bench
                `swebench/sweb.eval.x86_64.<id>:latest` image.
            cwd: Working directory for commands that do not specify one.
            runtime_timeout: Seconds a command may run when the call gives no timeout.
            conda_env: Conda environment to put on PATH for every command.
                SWE-bench images install the repository into `testbed` but never
                activate it, so without this `python` is conda's base env.
            app_name: Sail app the Sailboxes are grouped under (created if missing).
            max_lifetime_seconds: Hard cap so a leaked Sailbox stops billing.
            create_kwargs: Forwarded to `sail.Sailbox.create` (vcpu_count, memory_limit_gib, ...).
        """
        self.cwd = cwd
        self.runtime_timeout = runtime_timeout
        # Merged into every command's environment; a per-call `env` wins.
        self.env_defaults: dict[str, str] = {}
        self.sailbox = sail.Sailbox.create(
            app=sail.App.find(name=app_name, mint_if_missing=True),
            image=sail.Image.from_registry(image),
            name=f"env-{uuid.uuid4().hex[:12]}",
            max_lifetime_seconds=max_lifetime_seconds,
            **create_kwargs,
        )
        try:
            if conda_env:
                self.activate_conda_env(conda_env)
            # Read the platform from inside the sandbox, not from this machine.
            self.system, self.release, self.version, self.machine = self.execute(
                "uname -s; uname -r; uname -v; uname -m"
            )["output"].splitlines()
        except BaseException:
            self.stop()
            raise

    def activate_conda_env(self, name: str, root: str = "/opt/miniconda3") -> str:
        """Put a conda environment's bin directory first on PATH for all commands.

        Raises:
            FileNotFoundError: If the environment is not in the image, rather
                than silently leaving the wrong interpreter on PATH.
        """
        binary_dir = posixpath.join(root, "envs", name, "bin")
        if self.execute(f"test -d {binary_dir}", cwd="/")["returncode"] != 0:
            raise FileNotFoundError(f"No conda environment at {binary_dir}")

        current = self.execute("printenv PATH", cwd="/")["output"].strip()
        self.env_defaults["PATH"] = f"{binary_dir}:{current}"
        return self.env_defaults["PATH"]

    def execute(
        self,
        command: str | list[str],
        timeout: float | None = None,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        shell: bool | None = True,
        check: bool = False,
    ) -> dict:
        """Run a command in the sandbox and return its result.

        Args:
            command: A shell string, or an argv list if `shell` is False.
            timeout: Seconds before the command is killed (default: `runtime_timeout`).
            cwd: Working directory. Defaults to the environment's `cwd`.
            env: Environment variables for this command.
            shell: Run through bash. None counts as True (models send null for omitted args).
            check: Raise on a non-zero exit code instead of reporting it.

        Returns:
            A dict with `stdout`, `stderr`, `output` (stdout then stderr),
            `returncode` and `exception_info`. A failed call (not a failed
            command) gives `returncode` -1, the error in `exception_info`, and
            an `extra` key with the exception type.

        Raises:
            RuntimeError: If the Sailbox is gone; every later command would fail too.
        """
        if shell is None or shell:
            # Non-login bash: `sh -lc` (what `run(str)` does) sources /etc/profile,
            # which resets PATH on Debian/Ubuntu and would undo the conda env.
            if not isinstance(command, str):
                command = shlex.join(command)
            argv = ["bash", "-c", command]
        else:
            argv = list(command)

        try:
            result = self.sailbox.run(
                argv,
                timeout=self.runtime_timeout if timeout is None else timeout,
                cwd=cwd or self.cwd,
                env={**self.env_defaults, **(env or {})} or None,
                check=check,
            )
        except (sail.SailboxTerminatedError, sail.SailboxHostLostError) as e:
            raise RuntimeError(
                f"The sandbox is no longer running, so no further commands can be executed. Last error: {e}"
            ) from e
        except sail.CommandFailedError:
            raise
        except sail.SailError as e:
            return {
                "stdout": "",
                "stderr": str(e),
                "output": str(e),
                "returncode": -1,
                "exception_info": f"An error occurred while executing the command: {e}",
                "extra": {"exception_type": type(e).__name__, "exception": str(e)},
            }
        return {
            "stdout": result.stdout,
            "stderr": result.stderr,
            "output": result.stdout + result.stderr,
            "returncode": result.exit_code,  # 124 on timeout
            "exception_info": "command timed out" if result.timed_out else "",
        }

    def stop(self) -> None:
        """Terminate the Sailbox. Idempotent."""
        self.sailbox.terminate()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stop()
