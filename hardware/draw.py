# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["cadquery==2.8.0", "pillow"]
# ///
"""Pictures for the guides: uv run hardware/draw.py  (writes hardware/img/mount-*.png). Computer drawings, not photographs."""
import os
import sys

import vtk
from PIL import Image, ImageDraw, ImageFont
from vtk.util.numpy_support import vtk_to_numpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mount as m

IMG = os.path.join(m.HERE, "img")
LEFT, RIGHT = (0.13, 0.40, 0.75), (0.93, 0.49, 0.10)      # blue and orange: also distinct for colour-blind people
GREY, DARK, STRAP, STEEL = (0.78, 0.80, 0.82), (0.20, 0.21, 0.23), (0.35, 0.35, 0.38), (0.6, 0.6, 0.62)


def render(items, view, up=(0, 1, 0), size=(900, 900), zoom=1.0):
    """items: (workplane, colour, opacity). view: direction from the target to the eye."""
    ren = vtk.vtkRenderer()
    ren.SetBackground(1, 1, 1)
    for w, col, op in items:
        ts = []
        verts, tris = w.val().tessellate(0.05, 0.1) if hasattr(w, "val") else w.tessellate(0.05, 0.1)
        pts, cells = vtk.vtkPoints(), vtk.vtkCellArray()
        for v in verts:
            pts.InsertNextPoint(v.x, v.y, v.z)
        for t in tris:
            cells.InsertNextCell(3, t)
        pd = vtk.vtkPolyData()
        pd.SetPoints(pts)
        pd.SetPolys(cells)
        n = vtk.vtkPolyDataNormals()
        n.SetInputData(pd)
        n.SetFeatureAngle(30)
        e = vtk.vtkFeatureEdges()
        c = vtk.vtkCleanPolyData()
        c.SetInputData(pd)
        e.SetInputConnection(c.GetOutputPort())
        e.SetFeatureAngle(30)
        e.ColoringOff()
        for src, isedge in ((n, 0), (e, 1)):
            mp = vtk.vtkPolyDataMapper()
            mp.SetInputConnection(src.GetOutputPort())
            mp.ScalarVisibilityOff()
            a = vtk.vtkActor()
            a.SetMapper(mp)
            p = a.GetProperty()
            p.SetColor(*((0.1, 0.1, 0.1) if isedge else col))
            p.SetOpacity(op)
            p.SetAmbient(0.35)
            p.SetDiffuse(0.7)
            p.SetLineWidth(1.6)
            ren.AddActor(a)
    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetMultiSamples(8)
    win.SetSize(*size)
    win.AddRenderer(ren)
    ren.SetUseDepthPeeling(1)
    win.SetAlphaBitPlanes(1)
    cam = ren.GetActiveCamera()
    b = ren.ComputeVisiblePropBounds()
    f = [(b[0] + b[1]) / 2, (b[2] + b[3]) / 2, (b[4] + b[5]) / 2]
    cam.SetFocalPoint(*f)
    cam.SetPosition(*(f[i] + 400 * view[i] for i in range(3)))
    cam.SetViewUp(*up)
    cam.ParallelProjectionOn()
    ren.ResetCamera()
    cam.Zoom(0.98 * zoom)
    win.Render()
    g = vtk.vtkWindowToImageFilter()
    g.SetInput(win)
    g.ReadFrontBufferOff()
    g.Update()
    d = g.GetOutput()
    arr = vtk_to_numpy(d.GetPointData().GetScalars()).reshape(size[1], size[0], -1)[::-1, :, :3]
    return Image.fromarray(arr.copy())


def sheet(images, labels, path, cols):
    f = ImageFont.load_default(26)
    w, h = images[0].size
    rows = -(-len(images) // cols)
    out = Image.new("RGB", (w * cols, (h + 50) * rows), "white")
    d = ImageDraw.Draw(out)
    for i, (im, s) in enumerate(zip(images, labels)):
        x, y = (i % cols) * w, (i // cols) * (h + 50)
        out.paste(im, (x, y + 50))
        d.text((x + 16, y + 12), s, fill="black", font=f)
    out.quantize(128).save(os.path.join(IMG, path), optimize=True)
    print(path, out.size)


def cut(w, x=0):
    """Half of a part, for section views."""
    return w.intersect(m._box(-200, x, -200, 200, -200, 300))


def main():
    os.makedirs(IMG, exist_ok=True)
    b = m.Boot()
    seat = m.levels(b)[3]
    up = lambda w: w.translate((0, 0, seat))
    L, R = m.base("left", b), m.base("right", b)
    iso = (0.75, 0.45, 0.8)

    sheet([render([(L, LEFT, 1)], (0, 0.15, 1)), render([(R, RIGHT, 1)], (0, 0.15, 1)),
           render([(L, LEFT, 1)], iso), render([(R, RIGHT, 1)], (-0.8, 0.35, -0.7))],
          ["LEFT base: blue, round ear", "RIGHT base: orange, pointed ear", "Left, from outside: strap tunnel, lip on top",
           "Right, from the cuff side"], "mount-bases.png", 2)

    rec, wat, mov = m.recorder_insert(), m.watch_insert(m.BAND10), m.watch_insert(m.MOVESENSE)
    sheet([render([(rec, GREY, 1)], iso), render([(rec, GREY, 1)], (-0.6, 0.5, -0.8)), render([(wat, GREY, 1)], iso),
           render([(wat, GREY, 1)], (-0.6, 0.5, -0.8)), render([(mov, GREY, 1)], iso), render([(m.ski_plate(), GREY, 1)], iso)],
          ["Insert, recorder box", "Insert, recorder box, back", "Insert, Smart Band 10", "Insert, Smart Band 10, back",
           "Insert, Movesense", "Ski plate"], "mount-inserts.png", 3)

    cuff, strap = m.dummy_cuff(b), m.dummy_strap(b)
    boot = [(cuff, GREY, 1), (strap, STRAP, 1)]
    box, band, mv = up(m.dummy_box()), up(m.dummy_body(m.BAND10)), up(m.dummy_body(m.MOVESENSE))
    sheet([render(boot + [(L, LEFT, 1), (up(rec), LEFT, 1), (box, DARK, 1), (m.bolts(b, True), STEEL, 1)], iso),
           render(boot + [(R, RIGHT, 1), (up(wat), RIGHT, 1), (band, DARK, 1)], iso),
           render(boot + [(R, RIGHT, 1), (up(mov), RIGHT, 1), (mv, DARK, 1)], iso)],
          ["Left boot, recorder box", "Right boot, Smart Band 10", "Right boot, Movesense"], "mount-on-cuff.png", 3)

    sec = [(cut(cuff), GREY, 1), (cut(strap), STRAP, 1), (cut(L), LEFT, 1), (cut(m.bolts(b, True)), STEEL, 1)]
    sheet([render(sec + [(cut(up(rec)), (0.45, 0.65, 0.9), 1), (cut(box), DARK, 1)], (1, 0, 0), size=(1000, 1000)),
           render([(cut(cuff), GREY, 1), (cut(strap), STRAP, 1), (cut(L), LEFT, 1), (cut(m.bolts(b)), STEEL, 1),
                   (cut(up(wat)), (0.45, 0.65, 0.9), 1), (cut(band), DARK, 1)], (1, 0, 0), size=(1000, 1000))],
          ["Cut through the middle: recorder box", "Cut through the middle: Smart Band 10"], "mount-section.png", 2)


if __name__ == "__main__":
    main()
