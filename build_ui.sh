#!/usr/bin/env bash
# Rebuild all templates from the pristine originals using the HAZU theme.
#   1. restore backups/templates/*.html
#   2. apply_hazu_ui.py   -> strip legacy CSS, rebrand, inject hazu-theme.css
#   3. apply_ui_patches.py -> SG region option, match mode, env toggle, chips
set -e
cd "$(dirname "$0")"

cp backups/templates/*.html templates/
python3 apply_hazu_ui.py
python3 apply_ui_patches.py

echo "templates rebuilt ✔"
