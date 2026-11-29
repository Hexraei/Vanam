# Vanam demo data pack (separate from app source)

Five folders, each laid out like a camera card (`DCIM/100MEDIA`). The app maps one import to ONE camera, so import each card separately.

| Card folder | Import to camera | Content | Type |
|---|---|---|---|
| CARD_A_CAM-01_Waterhole | CAM-01 | tiger, chital herd, leopard, peacock, tiger close-up | real India camera-trap photos |
| CARD_B_CAM-02_NightTrail | CAM-02 | 4-frame leopard night burst (3 s apart = one event), leopard, IR leopard, binturong, porcupine, sloth bear, one no-animal frame without EXIF | real India camera-trap photos |
| CARD_C_CAM-03_RoadCrossing | CAM-03 | 11 three-frame sequences: 3 vehicle, deer, cow, dog, fox, 3 empty | real camera-trap photos from USA (Caltech set) |
| CARD_D_CAM-01_Waterhole_card2_fieldphotos | CAM-01 (second import) | tiger, leopard, sambar, barasingha, chital, jackal, dholes, langur, elephant | normal field photos, NOT camera-trap images |
| CARD_F_CAM-04_VIDEO | CAM-04 | one 30 s real trail-camera video (gray fox, USA) | real video, adapted |
| CARD_E_edge_cases_STAGED | any spare camera | duplicate bytes, truncated file, text file named .JPG | staged tests of import safety, not model tests |

MANIFEST.csv lists every file with source URL, author, licence and a note. ATTRIBUTION.md has the credits.

## What is real and what is staged
- Pictures are real and unaltered except resize (max 1600 px) and re-save as JPEG. Wikimedia files were fetched as 1280 px renditions, not the full originals.
- Capture times in EXIF are STAGED (March 2026) so the grouping, bursts and day/night spread show well. Original times for Caltech files are in the manifest. The Nokrek frame has no EXIF on purpose (filesystem-time fallback).
- Model results on these images come from the stock models when you run the real-stock path. They are not accuracy evidence. Several images are deliberately hard (dark, tiny animal, partial body) so the "uncertain" queue is real.
- US and non-camera-trap images are labelled as such in the manifest.

## Known gaps
- No camera-trap photo of a person was found under a reusable licence, so the person/protection flow is not covered. The vehicle flow is (CARD_C car sequences).
- No video clips yet (Wikimedia download limits blocked the two candidates: gray fox CC BY 3.0, elk PD). To be added if the limit clears.
- No Indian-species labelled ground truth exists here.

## Suggested recording order
1. Fresh project, add CAM-01..03 (reset = new project folder).
2. Import CARD_A to CAM-01, run real-stock analysis, review queue.
3. Import CARD_B to CAM-02: show the burst grouped as one event, night leopards, no-EXIF fallback.
4. Import CARD_C to CAM-03: vehicle flags protection, empties, ambiguous deer/cow.
5. Review a few events (confirm, wrong, empty, skip, undo).
6. Import CARD_D to CAM-01: new card adds events without reopening reviewed ones.
7. Import CARD_E: show duplicate, corrupt and mismatch handling, then `vanam verify`.
