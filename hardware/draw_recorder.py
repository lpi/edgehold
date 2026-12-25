"""Wiring and layout drawing of the recorder box: uv run python hardware/draw_recorder.py  (writes hardware/img/recorder.png)"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

INK, GREEN, SILVER, BLUE, FOAM = "#222222", "#2f6b4f", "#c9ccd1", "#7fb0ea", "#f3e3b3"


def note(ax, s, xy, at, ha="left"):
    ax.annotate(s, xy, at, ha=ha, va="center", fontsize=11, color=INK, arrowprops=dict(arrowstyle="-", color="#777777", lw=0.9, shrinkA=2, shrinkB=0))


def wiring(ax):
    ax.set_title("1. Wiring, seen from below the board", loc="left", fontsize=13)
    ax.add_patch(FancyBboxPatch((0, 0), 21, 17.8, boxstyle="round,pad=0,rounding_size=2", fc=GREEN, ec=INK))
    ax.add_patch(Rectangle((-1.5, 4.4), 7, 9, fc=SILVER, ec=INK))
    ax.text(2, 8.9, "USB", rotation=90, ha="center", va="center", fontsize=10)
    for y, s, c in ((11.6, "BAT+", "#d62728"), (6.2, "BAT−", "#111111")):
        ax.add_patch(Rectangle((9, y - 1), 2, 2, fc="#e6c35c", ec=INK))
        ax.text(8.6, y, s, ha="right", va="center", color="white", fontsize=9.5)
        ax.plot([10, 24, 28], [y, y, 8.9 + (1 if y > 9 else -1)], color=c, lw=3, solid_capstyle="round")
    ax.add_patch(Rectangle((28, 6.4), 4, 5, fc="white", ec=INK))
    ax.add_patch(Rectangle((32.6, 6.4), 4, 5, fc="white", ec=INK))
    for d, c in ((1, "#d62728"), (-1, "#111111")):
        ax.plot([36.6, 42], [8.9 + d, 8.9 + d], color=c, lw=3)
    ax.add_patch(FancyBboxPatch((42, -0.9), 36, 19.6, boxstyle="round,pad=0,rounding_size=1", fc=SILVER, ec=INK))
    ax.text(60, 8.9, "Cell R2\n3.7 V, 350 mAh", ha="center", va="center", fontsize=11)
    note(ax, "Lead R3, soldered to the two pads.\nKeep the joints flat", (18, 11.6), (3, 24.5))
    note(ax, "Plug = the only on/off switch", (32.3, 6.4), (24, -5.5))
    ax.text(0, -10.5, "Find + and − of the loose lead with the meter BEFORE soldering. Wire colours can be swapped between makers.\n"
            "Pad positions are schematic: read the marks on your board.", fontsize=10.5, color=INK, va="top")
    ax.set_xlim(-4, 82), ax.set_ylim(-18, 29)


def section(ax):
    """Side view through the box, lid down, as it sits on the boot. Sizes from the Hammond drawing."""
    ax.set_title("2. Cut through the closed box, lid side on the boot (true proportions)", loc="left", fontsize=13)
    dark = "#4a4d52"
    ax.add_patch(Rectangle((-40, 0), 80.1, 2.5, fc=dark, ec=INK))
    for x in (-29.8, 27.0):
        ax.add_patch(Rectangle((x, 2.5), 2.8, 19.5, fc=dark, ec=INK))
    ax.add_patch(Rectangle((-29.8, 19.8), 59.6, 2.2, fc=dark, ec=INK))
    x0 = -14
    ax.add_patch(Rectangle((x0, 2.5), 24, 0.25, fc="#d9a441", ec="none"))
    ax.add_patch(Rectangle((x0, 2.75), 22, 5.0, fc=BLUE, ec=INK))
    ax.add_patch(Rectangle((x0 + 22, 2.75), 2, 6.4, fc=BLUE, ec=INK))
    ax.add_patch(Rectangle((x0, 7.75), 22, 0.25, fc="#d9a441", ec="none"))
    ax.add_patch(Rectangle((x0 + 0.7, 8.0), 21, 1.0, fc=GREEN, ec=INK))
    ax.add_patch(Rectangle((x0 - 0.8, 9.0), 7.4, 3.2, fc=SILVER, ec=INK))
    ax.add_patch(Rectangle((-18, 12.7), 36, 1.6, fc=FOAM, ec=INK, lw=0.6))
    ax.add_patch(Rectangle((-18, 14.4), 36, 5.2, fc=SILVER, ec=INK))
    ax.text(0, 17, "cell R2", ha="center", va="center", fontsize=11)
    note(ax, "printed board shim", (6, 5), (34, 9.5))
    note(ax, "XIAO R1, sensor side up", (5, 8.6), (34, 13.5))
    note(ax, "thin foam, pressed lightly", (17, 13.3), (34, 17.5))
    note(ax, "thin tape M5, below and above the shim", (4, 2.65), (34, 5.5))
    note(ax, "USB socket", (x0 + 1, 10.6), (-34, 9.5), "right")
    note(ax, "box floor: cut the\nfour posts off flush", (-23, 19.8), (-34, 17), "right")
    note(ax, "lid and flange", (-36, 2.5), (-42, 5.0), "right")
    ax.text(-40, -3.5, "The sensor is on the XIAO. Board, shim and lid must be one stiff block, so no foam tape below the board.", fontsize=10.5, color=INK)
    ax.set_xlim(-66, 70), ax.set_ylim(-6, 25)


def main():
    fig, ax = plt.subplots(2, 1, figsize=(12, 11), height_ratios=[1.35, 1])
    wiring(ax[0]), section(ax[1])
    for a in ax:
        a.set_aspect("equal"), a.axis("off")
    fig.tight_layout()
    fig.savefig(os.path.join(os.path.dirname(os.path.abspath(__file__)), "img", "recorder.png"), dpi=110)


if __name__ == "__main__":
    main()
