"""Entry point for the Windows laptop app built by PyInstaller.

"Dr Dila.exe --run-job <folder>" carries out one run on this computer in the
background (started by the app itself; see drdila/client/local.py).
"""
import sys

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--run-job":
        from drdila.server.runjob import main as run_job
        run_job([sys.argv[2]])
    else:
        from drdila.app.main import main
        main()
