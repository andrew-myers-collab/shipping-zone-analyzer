"""Run the generator and the demo. Used by CI and as a one-command demo.

The audit exits 1 by design (the sample has planted findings). Assert exactly 1.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARGS = ["--rates", "samples/rates.json", "--centroids", "samples/centroids.csv"]


def run(*cmd):
    return subprocess.run([sys.executable, *cmd], cwd=ROOT).returncode


def main():
    code = run("tools/gen_samples.py")
    assert code == 0, f"generator exited {code}, expected 0"
    code = run("-m", "shipping_zone_analyzer", "audit", "samples/shipments.csv", *ARGS)
    assert code == 1, f"audit exited {code}, expected 1"
    code = run("-m", "shipping_zone_analyzer", "report", "samples/shipments.csv", *ARGS)
    assert code == 0, f"report exited {code}, expected 0"
    print("demo ok: audit exit 1 (expected), report exit 0")


if __name__ == "__main__":
    main()
