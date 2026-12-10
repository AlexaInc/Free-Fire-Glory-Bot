#!/usr/bin/env bash
# Rebuild all templates from the pristine originals using the HAZU theme.
set -e
cd "$(dirname "$0")"
cp backups/templates/*.html templates/
python3 apply_hazu_ui.py
python3 - <<'PY'
import re, pathlib
for p in pathlib.Path('templates').glob('*.html'):
    s = p.read_text(encoding='utf-8')
    s = re.sub(r'<span aria-hidden="true">K\.</span></span>', '</span>', s)
    s = re.sub(r'<span aria-hidden="true">K\.</span>', '', s)
    s = re.sub(r'(<b>HAZU(?: BOT)?</b></span>)</span>', r'\1', s)   # stray close-tag after wordmark
    s = s.replace(
      '<div class="tb-brand"><span class="hook-wordmark" role="img" aria-label="HAZU BOT"><b>HAZU</b></span></div>',
      '<div class="tb-logo">HZ</div>\n        <div class="tb-brand"><span class="hook-wordmark" role="img" aria-label="HAZU BOT"><b>HAZU BOT</b></span><small>Control Panel</small></div>')
    # HAZU emblem + favicon (SVG assets, no external images)
    s = s.replace('../assets/guild-emblem.png?v=3', '../assets/hazu-emblem.svg')
    s = s.replace('/assets/guild-emblem.png?v=3', '/assets/hazu-emblem.svg')
    s = s.replace('guild-emblem.png?v=3', 'hazu-emblem.svg')
    s = s.replace('<link rel="icon" href="/assets/favicon.ico">',
                  '<link rel="icon" type="image/svg+xml" href="/assets/hazu-favicon.svg">')
    # region selector: 10 regions incl. Singapore
    s = s.replace('<option value="NA">NA - North America</option>',
                  '<option value="NA">NA - North America</option>\n                        <option value="SG">SG - Singapore</option>')
    p.write_text(s, encoding='utf-8')
print('templates rebuilt')
PY
