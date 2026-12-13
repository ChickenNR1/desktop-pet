# Proposals for the older pets

These are the "more detail" versions of the six older pets, made by
`tools/refine_mascots.py`, and the user has now said yes or no to each one.

`sleep-before/` keeps the 2 frame sleep sheet that each pet had before
`tools/make_sleep.py` made the new 6 frame sleep loop. Those files are the
source of the new art, so do not delete them.

Approved and copied into the app: Chatty, Deepfin, Moony, Vibey.
Rejected, so the app keeps the old art: Slime, Mushroom Pal. Those two stay
as they are, without a drag frame. Snowy is not part of this.

| Folder | Pet | Frames |
| --- | --- | --- |
| `chatty/` | Chatty | idle 4, walk 6, sleep 2, drag 1 |
| `deepfin/` | Deepfin | idle 4, walk 6, sleep 2, drag 1 |
| `moony/` | Moony | idle 4, walk 6, sleep 2, drag 1 |
| `vibey/` | Vibey | idle 4, walk 6, sleep 2, drag 1 |
| `slime/` | Slime | idle 4, walk 6, sleep 2, drag 1 |
| `shroom/` | Mushroom Pal | idle 4, walk 6, sleep 2, drag 1 |

Each folder has the same files as a live pet folder: the four sheets, `icon.png`,
twelve `frame-NN.png` files and `preview.png`. Slime and Mushroom Pal get a drag
frame here; the live folders do not have one yet. `detail.png` shows idle, blink
and drag at 3x for a close look.

`compare-<pet>.png` puts the art in the app now next to the proposal.
`refined-all.png` shows all six in two rows: now on top, proposal below.

The changes: a one-cell shadow inside the outline, shine in the eyes, a shine
patch on the body, and a few markings per pet (gel shine, fin rays, scales,
fur tufts, crescent moon, cap rim, gill band, spots, paw pads). Colours, shapes
and frame counts stay the same as the live art.

After approval, copy the sheets over the live folders and update the table in
`assets/pet/README.md`.
