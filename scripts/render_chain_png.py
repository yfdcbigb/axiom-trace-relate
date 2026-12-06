"""Render a USES chain (theorem -> ... -> axiom) from the live store as a PNG, with our own
drawing code (Pillow, which fastembed already installs). For slides and the video.

The chain is `axiomtrace why <theorem> <axiom>` (Cypher SHORTEST 1 in Relate); the
caption also reports how many nodes and edges lie on *all* paths
(`axiomtrace paths <theorem> <axiom>`).

Run: python scripts/render_chain_png.py [zorn ax-ac2] [--out docs/img/zorn-ax-ac2-chain.png]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from axiomtrace import REPO_ROOT  # noqa: E402
from axiomtrace import query as Q  # noqa: E402
from axiomtrace.mermaid import short  # noqa: E402

W, H = 1920, 1080
BG, INK, MUTED = (250, 250, 248), (33, 37, 41), (108, 117, 125)
BOX, BOX_EDGE = (255, 255, 255), (173, 181, 189)
START, START_EDGE = (219, 232, 251), (47, 93, 158)
AXIOM, AXIOM_EDGE = (251, 224, 220), (176, 58, 46)
ARROW = (73, 80, 87)


def font(size, bold=False):
    names = (["segoeuib.ttf", "DejaVuSans-Bold.ttf", "Arial Bold.ttf"] if bold
             else ["segoeui.ttf", "DejaVuSans.ttf", "Arial.ttf"])
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def render(chain, descs, n_nodes, n_edges, secs, out):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    f_title, f_sub, f_lab, f_desc, f_small = font(54, True), font(28), font(40, True), font(26), font(22)
    d.text((90, 60), f"Where does {chain[0]} get {chain[-1]}?", font=f_title, fill=INK)
    d.text((90, 135), f"Shortest USES chain in the Relate graph ({len(chain) - 1} hops; "
                      f"each arrow: the proof on top uses the one below)", font=f_sub, fill=MUTED)
    top, bottom = 215, H - 120
    n = len(chain)
    box_h = 104
    gap = (bottom - top - n * box_h) / max(1, n - 1)
    x0, x1 = 360, W - 360
    for i, lab in enumerate(chain):
        y = top + i * (box_h + gap)
        fill, edge = ((START, START_EDGE) if i == 0 else (AXIOM, AXIOM_EDGE) if i == n - 1
                      else (BOX, BOX_EDGE))
        d.rounded_rectangle((x0, y, x1, y + box_h), radius=18, fill=fill, outline=edge, width=3)
        d.text((x0 + 36, y + 14), lab, font=f_lab, fill=INK)
        d.text((x0 + 36, y + 64), short(descs.get(lab, ""), 80), font=f_desc, fill=MUTED)
        if i < n - 1:
            cx, ya, yb = W // 2, y + box_h + 6, y + box_h + gap - 8
            d.line((cx, ya, cx, yb - 14), fill=ARROW, width=5)
            d.polygon([(cx - 14, yb - 18), (cx + 14, yb - 18), (cx, yb)], fill=ARROW)
            d.text((cx + 24, (ya + yb) / 2 - 15), "uses", font=f_small, fill=MUTED)
    note = (f"All USES paths from {chain[0]} to {chain[-1]}: {n_nodes} nodes, {n_edges} edges "
            f"(axiomtrace paths {chain[0]} {chain[-1]}, {secs:.2f} s)")
    if n_nodes == n and n_edges == n - 1:
        note += " - this chain is the only way."
    d.text((90, H - 95), note, font=f_small, fill=INK)
    d.text((90, H - 60), "Data: Metamath set.mm (CC0) in a Relate store; rendered by "
                         "scripts/render_chain_png.py (Axiom Trace)", font=f_small, fill=MUTED)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("theorem", nargs="?", default="zorn")
    ap.add_argument("axiom", nargs="?", default="ax-ac2")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    out = args.out or REPO_ROOT / "docs" / "img" / f"{args.theorem}-{args.axiom}-chain.png"
    conn = Q.open_store()
    try:
        chain, _ = Q.why(conn, args.theorem, args.axiom)
        if not chain:
            sys.exit(f"{args.theorem} does not use {args.axiom}")
        edges, secs = Q.paths_subgraph(conn, args.theorem, args.axiom)
        descs = Q.texts(conn, chain)
    finally:
        conn.close()
    nodes = {x for e in edges for x in e}
    path = render(chain, descs, len(nodes), len(edges), secs, out)
    print(f"{' -> '.join(chain)}; all paths: {len(nodes)} nodes, {len(edges)} edges; "
          f"wrote {path} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
