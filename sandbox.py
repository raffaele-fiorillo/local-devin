import os
import subprocess
import shutil

class DockerSandbox:
    """
    Execution sandbox with Docker isolation support and dynamic host fallback.
    """
    def __init__(self, workspace_dir=None, use_docker=False):
        if workspace_dir is None:
            self.workspace_dir = os.path.abspath(os.getcwd())
        else:
            self.workspace_dir = os.path.abspath(workspace_dir)
            
        self.use_docker = use_docker
        if self.use_docker:
            # Check if docker is available and running
            if shutil.which("docker"):
                try:
                    res = subprocess.run(
                        "docker ps",
                        shell=True,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=5
                    )
                    if res.returncode != 0:
                        print("Docker daemon not running. Falling back to local execution.")
                        self.use_docker = False
                except Exception:
                    print("Error checking Docker daemon. Falling back to local execution.")
                    self.use_docker = False
            else:
                print("Docker CLI not found. Falling back to local execution.")
                self.use_docker = False

        if self.use_docker:
            print("Docker isolated execution environment initialized.")
        else:
            print("Local execution environment initialized. Commands will run in the workspace folder.")

    def run_command(self, command: str) -> dict:
        """
        Runs a command inside Docker sandbox if active, otherwise locally.
        """
        if self.use_docker:
            # Convert workspace path to format suitable for Docker volume mount
            docker_mount = f"{self.workspace_dir}:/workspace"
            docker_cmd = [
                "docker", "run", "--rm",
                "-v", docker_mount,
                "-w", "/workspace",
                "python:3.11-slim",
                "sh", "-c", command
            ]
            try:
                process = subprocess.run(
                    docker_cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=300
                )
                return {
                    "stdout": process.stdout,
                    "stderr": process.stderr,
                    "exit_code": process.returncode
                }
            except subprocess.TimeoutExpired as e:
                stdout = e.stdout if e.stdout else ""
                stderr = e.stderr if e.stderr else ""
                return {
                    "stdout": stdout,
                    "stderr": f"{stderr}\nError: Docker command timed out after 300 seconds.",
                    "exit_code": -1
                }
            except Exception as e:
                # Fall back to local execution if Docker fails unexpectedly
                pass

        try:
            # Run the command with a 300-second timeout
            process = subprocess.run(
                command,
                shell=True,
                cwd=self.workspace_dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300
            )
            return {
                "stdout": process.stdout,
                "stderr": process.stderr,
                "exit_code": process.returncode
            }
        except subprocess.TimeoutExpired as e:
            # Capture whatever stdout/stderr was produced before timing out
            stdout = e.stdout if e.stdout else ""
            stderr = e.stderr if e.stderr else ""
            return {
                "stdout": stdout,
                "stderr": f"{stderr}\nError: Command timed out after 300 seconds.",
                "exit_code": -1
            }
        except Exception as e:
            return {
                "stdout": "",
                "stderr": f"Error running command: {str(e)}",
                "exit_code": -1
            }

if __name__ == "__main__":
    sandbox = DockerSandbox(workspace_dir=os.getcwd(), use_docker=False)
    res = sandbox.run_command("python --version")
    print("Execution Result:", res)
