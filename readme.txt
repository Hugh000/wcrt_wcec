# Create python venv and active it
python -m venv --prompt wcrt_wcec venv
source venv/bin/activate

# Install packages, use '-e' to install by symbolic link, and no option to install by copy
pip install -e ./python_packages/*/

# Install ILP solver
pip install pulp

# Run one of the script. Pipe output to /dev/null for cleaner look.
python ./scripts/run_heuristics_2016_no_penalty.py >/dev/null
