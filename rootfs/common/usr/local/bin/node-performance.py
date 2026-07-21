#!/usr/bin/env python3
import glob
import shutil
import subprocess
from pathlib import Path


def set_cpu_governor():
    for path in sorted(glob.glob("/sys/devices/system/cpu/cpu*/cpufreq/scaling_governor")):
        try:
            Path(path).write_text("performance\n")
        except OSError:
            continue


def enable_nvidia_persistence():
    if shutil.which("nvidia-smi"):
        subprocess.run(["nvidia-smi", "-pm", "1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def main():
    set_cpu_governor()
    enable_nvidia_persistence()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
