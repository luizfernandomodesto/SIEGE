import os
import sys

# Permite "import synth" e "import r6rounds" rodando pytest de qualquer pasta.
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
