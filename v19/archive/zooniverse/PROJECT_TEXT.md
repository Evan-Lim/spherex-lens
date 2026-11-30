# SPHEREx-Lens: Spot the Change: text to paste into the Zooniverse Project Builder

## Project name
SPHEREx-Lens: Spot the Change

## Short description (Project > Details)
Help us check what changes between two infrared views of the same patch of sky taken months apart by NASA's SPHEREx space telescope.

## Introduction (About > Research)
SPHEREx maps the whole sky in infrared light every six months. SPHEREx-Lens compares two views of the same patch and flags anything that changed: asteroids moving across the sky, stars that brightened or faded, or glitches in the camera. Our software finds thousands of these changes, but software can be fooled. Your eyes tell us which flags are real. Every image is a real detection; some we already understand, many we don't. Your answers are used to test and improve the software, and to find out what the unexplained detections are.

## Workflow: one question (Lab > Workflows > Task: Question, single answer)
**Question:** Look at the spot in the middle of the yellow marks. Which description fits best?

| Answer | Shown to volunteers |
|---|---|
| moving_or_new | A spot is in one image (BEFORE or AFTER) but missing in the other |
| star_changed | The same star is in both images, but brighter or fainter in one |
| artefact | Something odd: a ring, streak, smear, sharp single bright pixel, or a black/blank hole |
| nothing | Nothing clear in the middle, just noise |
| cant_tell | I can't tell |

Settings: retirement = **10 classifications per subject**; randomise subject order; no "done & talk" requirement.

## Tutorial (Lab > Tutorial), 4 steps
1. Each picture has three panels. BEFORE and AFTER show the same patch of sky months apart. DIFFERENCE shows what changed: red = brighter AFTER, blue = brighter BEFORE.
2. Only look at the middle, between the yellow marks.
3. Moving or new: a spot sits in one image and not the other. Asteroids look like this, because they move between the two views.
4. Star changed: the same star is in both images but its brightness differs; the difference panel shows a red or blue blob on top of the star. Artefact: shapes that don't look like a star (rings, streaks, single pixels, black holes where the camera saturated).

## Field guide (Lab > Field Guide)
Use 4 entries with one example image each. The kit has candidate examples; pick them from the gold strata in key_private.csv (only the project owner sees that file):
- Moving or new: a subject from stratum A1_known_asteroid_public
- Star changed: V1_changed_star
- Artefact: G1_real_glitch_highconf
- Nothing: A5_low_score_unlabelled
Do **not** reuse those example subjects in the live subject set (delete them from manifest.csv first).

## Acknowledgements (About > Team / Results)
This project uses public data from NASA's SPHEREx mission (IRSA/IPAC, Caltech), Gaia (ESA), the JPL Small-Body Database, and the OGLE Collection of Variable Stars. Images are processed by the SPHEREx-Lens pipeline. This is an independent student project, not an official NASA or SPHEREx team project.

## Before applying for beta review
- Build the project yourself in the Project Builder (your Zooniverse account).
- Upload subjects with upload_subjects.py (asks for your login; nothing is stored).
- Try the workflow yourself and with 2-3 friends; then set Visibility -> Public and "Apply for review" (beta).
