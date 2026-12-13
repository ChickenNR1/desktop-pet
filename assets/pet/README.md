# Pet art assets

This folder holds the art for the desktop pet. The other agents read it.

## Now in the folder

| Folder | Pet | Frames |
| --- | --- | --- |
| `slime/` | Slime | idle 4, walk 6, sleep 6 |
| `shroom/` | Mushroom Pal | idle 4, walk 6, sleep 6 |
| `chatty/` | Chatty | idle 4, walk 6, sleep 6, drag 1 |
| `deepfin/` | Deepfin | idle 4, walk 6, sleep 6, drag 1 |
| `moony/` | Moony | idle 4, walk 6, sleep 6, drag 1 |
| `vibey/` | Vibey | idle 4, walk 6, sleep 6, drag 1 |
| `snowy/` | Snowy (snow leopard) | idle 6, walk 6, sleep 6, drag 1 |

Each folder has `idle-sheet.png`, `walk-sheet.png`, `sleep-sheet.png`, `icon.png`, and
one `frame-NN.png` per idle and walk frame (idle frames first, then walk frames).
`preview.png` is only for review. Do not load it in the app.

The four mascots are drawn in code by `tools/refine_mascots.py` (`python tools/refine_mascots.py`).
That script also writes the Slime and Mushroom Pal proposals, which the user rejected, so
do not copy those two out of `proposals/`. `tools/draw_mascots.py` draws the older, flatter
version; do not run it over the four mascots now.
The sleep loop is made by `tools/make_sleep.py`. It takes each pet's own sleep
frame, sits it a little lower, and adds three Z's that rise from the head. Run
it after the draw tools, because they write the older flat 2 frame sleep. It
keeps the earlier sheets in `proposals/sleep-before/`.
Each state has its own face: a blink in idle, closed eyes in sleep, and wide eyes with
an open mouth while the pet is held or thrown. The concept JPEGs are look references only.

Snowy comes from a drawing by the user's friend. `tools/build_snowy_grid.py` finds the
cell grid of that drawing and writes `snowy/grid.npy`. `tools/draw_snowy.py` turns the
grid into the four sheets, so the base pose keeps every cell of the drawing. Old sheets
(slime, shroom) have no generator left; do not look for `tools/make_sprites.py`.

## Files (planned)

| File | Use |
| --- | --- |
| `idle.png` | Pet stands still. 1 frame. |
| `idle-sheet.png` | Idle loop, 4 frames, 256x256 each, in one row. |
| `walk-sheet.png` | Walk loop, 6 frames, 256x256 each, in one row. |
| `sleep-sheet.png` | Sleep loop, 6 frames, 256x256 each, in one row. |
| `drag.png` | Pet is picked up. 1 frame. |
| `icon.png` | Window and tray icon, 256x256. |

## Rules for the code agents

- Every frame is **256x256** pixels, transparent background, PNG.
- Sheets are **horizontal strips**. Frame count is in the table above.
- Anchor point is **bottom center** of each frame. The pet's feet sit on the bottom edge.
- The pet is about **150 px wide** and sits on the bottom edge. The rest of the frame is empty space.
- File names are lowercase with hyphens. Do not rename them.

## Scenes

`scenes/` holds one picture per pet in its own landscape, for the GitHub page
and the site. `scenes/terrain/` is the landscape alone: a picture with no
creature in it. `tools/make_scenes.py` puts the real sprite (`frame-00.png`)
into the landscape, so the pet look is exact. `scenes/web/` holds the smaller
JPEG copies for the page.

| Pet | Landscape |
| --- | --- |
| Chatty | a mossy log in a green forest |
| Deepfin | a coral reef under water |
| Moony | a meadow under a full moon |
| Vibey | a basalt ledge by a lava river |
| Snowy | a ridge in snowy mountains |

## Concepts

`concepts/` holds look references as JPEG. Use them to draw the sprites. They are not sprites.
The full list with notes is in the artifact "Desktop Pet - Art Candidates".

## Style

- Pixel art, crisp edges. No anti-aliasing. Draw at 1x, do not scale.
- Small palette: about 12 colors.
- Clear dark outline on the pet.
- Light comes from the top left.
