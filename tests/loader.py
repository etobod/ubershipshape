"""Load a skill script in a test the way the scripts load each other.

Every script puts ``skills/ush-common/scripts`` on ``sys.path`` and imports the shared
modules by bare name, so the loader does the same before it imports the script by path.
"""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).absolute().parent.parent
SKILLS = ROOT / "skills"
COMMON = SKILLS / "ush-common" / "scripts"


def load(skill, script):
    """Import ``skills/<skill>/scripts/<script>.py`` and return the module."""
    if str(COMMON) not in sys.path:
        sys.path.insert(0, str(COMMON))
    path = SKILLS / skill / "scripts" / f"{script}.py"
    name = f"ush_test_{skill.replace('-', '_')}_{script}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
