#!/bin/sh
# Usa primero el Python de la carpeta .venv y después el del sistema.
DIR="$(cd "$(dirname "$0")" && pwd)" || exit 1
ISO2_NEEDS_TK=0
for PY in "$DIR/.venv/bin/python" python3; do
    if "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        if "$PY" -c 'import tkinter' 2>/dev/null; then
            exec "$PY" "$DIR/test_app.py" "$@"
        fi
        ISO2_NEEDS_TK=1
    fi
done
if [ "$ISO2_NEEDS_TK" = 1 ]; then
    echo "Falta tkinter. En Debian o Ubuntu instala python3-tk. En macOS puedes instalar Python desde https://www.python.org/downloads/." >&2
else
    echo "Necesitas Python 3.10 o posterior. Descárgalo en https://www.python.org/downloads/." >&2
fi
exit 1
