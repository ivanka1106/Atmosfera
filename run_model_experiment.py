"""Library experiment entry point. Historical experiment: run_reference_experiment.py."""
import runpy
from pathlib import Path
if __name__=="__main__":runpy.run_path(str(Path(__file__).with_name("compare_libraries.py")),run_name="__main__")
