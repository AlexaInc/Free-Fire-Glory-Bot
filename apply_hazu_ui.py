#!/usr/bin/env python3
"""
Hazu Bot — UI rebrand + dark theme injector.

- Replaces every legacy <style> block with the single HAZU dark theme.
- Removes the old Google-Fonts <link> tags and injects the theme inline
  (works offline / inside sandboxed previews).
- Swaps the "HOOK" wordmark SVG logo for the HAZU mark.
- Rebrands copy: HOOK -> HAZU, JXE BR RANK GLORY -> HAZU BOT, guild -> HAZU copy.
- Idempotent: safe to re-run.
"""
import re
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
TPL = ROOT / "templates"
THEME = (ROOT / "hazu-theme.css").read_text(encoding="utf-8")

# Build the HAZU wordmark + mark snippet
HAZU_WORDMARK = (
    '<span class="hook-wordmark" role="img" aria-label="HAZU BOT"><b>HAZU</b></span>'
)
HAZU_LOGO_SVG = (
    '<span class="brand-mark"><span class="dot"></span></span>'
)


def build_head_style() -> str:
    return (
        '<link rel="icon" href="/assets/favicon.ico">\n'
        '<link rel="stylesheet" href="/assets/fontawesome/css/all.min.css">\n'
        "<style id=\"hazu-theme\">\n" + THEME + "\n</style>\n"
    )


def strip_legacy_css(html: str) -> str:
    """Drop every legacy <style> block (non-greedy: logo SVGs live between blocks)."""
    html = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.S | re.I)
    # drop Google font links + preconnects to font hosts
    html = re.sub(
        r'<link[^>]*fonts\.(googleapis|gstatic)\.com[^>]*>\s*', "", html, flags=re.I
    )
    html = re.sub(r'<link[^>]*rel=["\']preconnect["\'][^>]*>\s*', "", html, flags=re.I)
    return html


def inject_theme(html: str) -> str:
    # inject right before </head>
    if "</head>" in html:
        return html.replace("</head>", build_head_style() + "</head>", 1)
    # fallback: right after <body ...>
    return re.sub(r"(<body[^>]*>)", r"\1\n" + build_head_style().replace("\\", r"\\"), html, count=1)


def replace_logos(html: str) -> str:
    """Swap the HOOK monogram (H + infinity svg + K + underline) for the HAZU mark."""
    pattern = re.compile(
        r'<span class="hook-wordmark"[^>]*>'
        r'.*?'
        r'</span>(?=\s*(?:</(?:div|strong)>|<))',
        re.S,
    )
    # the topbar wrapper carries a leftover "K." sibling -> rebuild the whole tile
    html = re.sub(
        r'<div class="tb-brand">.*?</div>',
        '<div class="tb-brand"><span class="hook-wordmark" role="img" aria-label="HAZU BOT"><b>HAZU</b></span>'
        '<small class="tb-sub">Bot Control</small></div>',
        html, count=1, flags=re.S,
    )
    html, n = pattern.subn(HAZU_WORDMARK, html)
    # leftover decorative svgs (if the wrapper structure differed)
    html = re.sub(r'<svg[^>]*class="hook-infinity".*?</svg>', "", html, flags=re.S)
    html = re.sub(r'<svg[^>]*class="hook-underline".*?</svg>', "", html, flags=re.S)
    # stray "K." fragment left behind by the old monogram
    html = re.sub(r'<span aria-hidden="true">K\.</span></span>', "</span>", html)
    html = re.sub(r'<span aria-hidden="true">K\.</span>', "", html)
    return html


BRAND_REPLACEMENTS = [
    # longer strings first (order matters)
    ("HOOK BR RANK GLORY", "HAZU BOT · CONTROL PANEL"),
    ("JXE BR RANK GLORY", "HAZU BOT CONTROL PANEL"),
    ("JXE BR Rank Glory", "HAZU Bot Control Panel"),
    ("HOOK — GUILD OPS", "HAZU BOT — CONTROL PANEL"),
    ("HOOK — Sign In", "HAZU BOT — Sign In"),
    ("HOOK / GUILD OPERATIONS", "HAZU BOT / GUILD OPERATIONS"),
    ("HOOK / GLORY SYSTEM", "HAZU BOT / GLORY SYSTEM"),
    ("HOOK · ADMINISTRATION", "HAZU BOT · ADMINISTRATION"),
    ("HOOK BR RANK", "HAZU BOT"),
    ("JXE GLORY", "HAZU BOT"),
    ("HOOK Automated Glory Squad", "HAZU Automated Glory Squad"),
    ("HOOK-XXXXXXXX", "HAZU-XXXXXXXX"),
    ("HOOK /", "HAZU /"),
    ("HOOK", "HAZU"),
    ("JXE", "HAZU"),
]


def rebrand_text(html: str) -> str:
    for old, new in BRAND_REPLACEMENTS:
        if old in html:
            html = html.replace(old, new)
    return html


def neutralize_light_inline(html: str) -> str:
    # inline light surfaces -> theme tokens
    html = html.replace("background:#fffdf8", "background:var(--hz-surface)")
    html = html.replace("background: #fffdf8", "background:var(--hz-surface)")
    html = html.replace("background:#f2efe8", "background:var(--hz-surface-2)")
    html = html.replace("border-bottom:1px solid var(--ink, #171717)", "border-bottom:1px solid var(--hz-line)")
    html = html.replace("color:var(--ink, #171717)", "color:var(--hz-text)")
    html = html.replace("#171717", "var(--hz-text)")
    return html


def process(path: pathlib.Path) -> None:
    src = path.read_text(encoding="utf-8")
    out = strip_legacy_css(src)
    out = replace_logos(out)
    out = rebrand_text(out)
    out = neutralize_light_inline(out)
    out = inject_theme(out)
    path.write_text(out, encoding="utf-8")
    print(f"  {path.name:16s} {len(src):>7d} -> {len(out):>7d} bytes")


def main() -> int:
    targets = sorted(TPL.glob("*.html"))
    if not targets:
        print("no templates found", file=sys.stderr)
        return 1
    print("Rebranding -> HAZU BOT")
    for p in targets:
        process(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
