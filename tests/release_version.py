"""The version being released, so tests do not repeat it.

pyproject.toml is the source the release workflow checks the tag against.
"""

import tomllib
from pathlib import Path

VERSION = tomllib.loads((Path(__file__).resolve().parent.parent / 'pyproject.toml')
                        .read_text(encoding='utf-8'))['project']['version']
