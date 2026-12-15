"""``python -m qdesk`` runs the same command line as ``qdesk``."""

import sys

from .cli import main

sys.exit(main())
