"""Read GPU memory usage from nvidia-smi."""
import subprocess


def read_gpu(run=subprocess.run) -> dict | None:
    """Return `{used_mib, total_mib}` from nvidia-smi, or None if unavailable."""
    try:
        result = run(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or not result.stdout:
        return None
    line = result.stdout.strip().splitlines()[0]
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 2:
        return None
    try:
        return {"used_mib": int(parts[0]), "total_mib": int(parts[1])}
    except ValueError:
        return None
