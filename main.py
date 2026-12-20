import os, sys, types, traceback

base = os.path.dirname(os.path.abspath(__file__))
ap = os.path.join(base, "Archipelago")
sys.path.insert(0, ap)
os.chdir(ap)

# ModuleUpdate prueft die Python-Version und installiert Pakete per pip.
# Beides geht auf Android nicht, daher wird es durch einen leeren Ersatz ersetzt.
mu = types.ModuleType("ModuleUpdate")
mu.update_ran = True
mu.requirements_files = set()
mu.local_dir = ap
mu.update = lambda *a, **k: None
mu.update_command = lambda *a, **k: None
mu.install_command = lambda *a, **k: None
mu.confirm = lambda *a, **k: None
mu.in
