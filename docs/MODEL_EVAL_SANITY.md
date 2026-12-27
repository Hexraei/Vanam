# Sanity check of the geofence and whole-frame change (12 photos)

**This is an observation on 12 photos, not accuracy.** No accuracy, precision or recall is claimed,
the photos were chosen because they were mislabelled in the demo (selection bias), the labels are
my reading of what each photo shows, and one run on one machine was made. It says whether the change
moves these photos in the expected direction. It does not validate the model for India. See D-180.

Run: 2026-12-27, RTX 5050 (torch 2.11.0+cu128), `device = "cuda"`, country `IND`, no admin1, photos
from the demo cards (`CARD_A/B/C` of the stock demo). Detector MDV6-apa-rtdetr-e; classifier SpeciesNet 4.0.3b.

- **Before**: `classify_input = "crop"`, no country filter: the highest-confidence animal box
  (detector score >= 0.1) cropped and classified, raw top-2. This is what the demo ran.
- **Crop + filter**: the same crop with the country filter on (shows what the filter alone does).
- **After (new default)**: `classify_input = "frame"` with the filter: the whole photo classified once.

| Photo | Note | Animal boxes | Before (crop, raw) | Crop + filter | After (frame + filter) |
|---|---|---|---|---|---|
| A/IMG_0001.JPG | tiger (control) | 4 | tiger 1.00, clouded leopard 0.00 | tiger 1.00, clouded leopard 0.00 | tiger 0.98, bird 0.00 |
| A/IMG_0002.JPG | chital herd | 163 | white-tailed deer 0.99, eastern gray squirrel 0.00 | cervidae family 0.99, chital 0.00 | cervidae family 0.95, chital 0.05 |
| A/IMG_0003.JPG | leopard (hard) | 3 | jaguar 0.46, leopard 0.35 | cat family 0.82, leopard 0.35 | blank 0.31, leopard 0.17 |
| A/IMG_0004.JPG | peacock | 6 | human 0.32, blank 0.22 | human 0.32, blank 0.22 | indian peafowl 0.47, blank 0.08 |
| B/IMG_0001.JPG | leopard, night | 1 | jaguar 0.57, leopard 0.42 | cat family 1.00, leopard 0.42 | leopard 0.89, leopard cat 0.00 |
| B/IMG_0005.JPG | leopard, night | 1 | jaguar 0.92, leopard 0.08 | cat family 1.00, leopard 0.08 | leopard 0.95, leopard cat 0.00 |
| B/IMG_0006.JPG | IR leopard | 4 | ocelot 0.17, human 0.11 | cat family 0.17, human 0.11 | cat family 0.94, leopard 0.38 |
| B/IMG_0007.JPG | binturong | 1 | african civet 0.15, wild boar 0.12 | civet genet family 0.24, wild boar 0.12 | mammal 0.66, wild boar 0.04 |
| B/IMG_0009.JPG | sloth bear | 22 | blank 0.50, white-lipped peccary 0.19 | blank 0.50, wild boar 0.02 | asiatic black bear 0.19, sun bear 0.16 |
| C/IMG_0004.JPG | US deer | 1 | mule deer 0.95, cervidae family 0.03 | cervidae family 1.00 | cervidae family 1.00 |
| C/IMG_0016.JPG | US deer | 18 | domestic cattle 0.54, white-tailed deer 0.22 | domestic cattle 0.54, cervidae family 0.01 | cervidae family 0.95, domestic cattle 0.02 |
| C/IMG_0017.JPG | US deer | 9 | mule deer 0.54, white-tailed deer 0.18 | cervidae family 0.80, domestic cattle 0.17 | cervidae family 1.00, domestic cattle 0.00 |

Reading (still only 12 photos):

- Both leopard night frames (B/IMG_0001, B/IMG_0005) went from jaguar to leopard; the peacock went from
  human to Indian peafowl; the US deer C/IMG_0016 went from domestic cattle to the deer family.
- The third leopard frame, A/IMG_0003, did not improve: the whole frame gives "blank 0.31", and the
  boxes of that photo inherit that label. The detector still finds 3 animal boxes there. Whole-frame
  classification can lose an animal that is small in the frame.
- The IR leopard (B/IMG_0006) became "cat family" (the filter rolls up jaguar vs leopard); the binturong
  and sloth bear are still wrong or vague. The chital herd is "cervidae family", not chital.
- The filter alone fixes geographic impossibilities (jaguar, white-tailed deer, mule deer) but not the
  human/domestic cattle errors, which the whole-frame input fixed.
- Classifying 12 whole frames in one batch took 1.4 s on the GPU (after the model was loaded).
