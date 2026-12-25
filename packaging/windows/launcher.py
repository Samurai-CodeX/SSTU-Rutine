"""Packaging-only launcher; normal startup executes the unchanged entry point."""
import runpy
import sys

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--packaging-smoke-test":
        from frozen_smoke import run
        raise SystemExit(run(sys.argv[2]))
    runpy.run_module("firstWindow", run_name="__main__")
