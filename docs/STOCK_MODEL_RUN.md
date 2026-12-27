# Stock model run on the public demo photos

The real models are now the default for new projects; see "Real models are the default" in
`docs/RUNBOOK.md`. The cached results of this run ship in `demo-data/cache/` (`vanam sample-data load`).

Observations only. This is one small run, not a validation.

## What was run

- Date 2026-12-27, Windows laptop, CPU only (torch CPU build, `OMP_NUM_THREADS=4`), one run.
- Detector: MegaDetector MDV6-apa-rtdetr-e (sha256 matched the pin in `docs/RUNBOOK.md`).
- Classifier: SpeciesNet v4.0.3b folder via kagglehub (the download worked without Kaggle
  credentials; classifier file sha256 matched the pin).
- Photos: demo-data cards A, B and C, 48 licensed public photos (5 + 10 + 33), imported,
  analysed, grouped into 23 detection events and fused with
  `scripts/build_sample_cache.py` (its predecessor, `build_stock_demo_project.py`, is gone) (`[model] detector="stock" classifier="stock"`).
  Card D and the staged/video cards were not run.
- Time: analyse took 537.6 s for 48 photos, about 11 s per photo on this laptop CPU. The
  classifier runs on every box at or above `classify_min_conf` (0.1), which is most of that time.

## Observations (counts are detection boxes, not animals)

The detector stores every box it returns, including very weak ones: 14,400 boxes in total.
Counts at a confidence of 0.5 or more are far smaller:

| Card | animal | person | vehicle |
|---|---|---|---|
| A (CAM-01, India waterhole, 5 photos) | 25 | 0 | 0 |
| B (CAM-02, India night trail, 10 photos) | 9 | 1 | 0 |
| C (CAM-03, USA road crossing, 33 photos) | 22 | 1 | 7 |

(At 0.2 or more: A 87 animal; B 26 animal, 8 person; C 151 animal, 25 person, 8 vehicle.)

Top species label for the highest-scoring box in each photo, with the model's reported score,
set beside the photo's note in `demo-data/MANIFEST.csv`:

- Card A: tiger 1.00 (note: tiger); white-tailed deer 0.99 (note: chital herd; chital is not a
  label the model gave, the model named a North American deer); jaguar 0.46 (note: leopard);
  box of the peacock labelled human 0.32, a second box indian peafowl 0.50; tiger close-up 1.00.
- Card B: leopard burst frames 1-5 all labelled jaguar (0.57, 0.98, 0.95, 0.90, 0.92); IR leopard
  ocelot 0.17; binturong african civet 0.15; porcupine indian crested porcupine 0.33; sloth bear
  blank 0.51 (top box), then white-lipped peccary 0.37; the no-animal photo got only person boxes
  (0.84, 0.46, 0.43).
- Card C (US photos, so most labels are outside the Indian context): cars were detected as
  vehicle (0.82-0.92) in 7 photos; deer photos got mule deer 0.95/0.91/0.97, and three later
  deer photos got domestic cattle 0.54/0.98/0.87 as top box; cattle photos domestic cattle
  0.75/0.56/0.62; dog 0.66, then two dog photos whose top three boxes were all blank; fox culpeo 0.52, then two
  fox photos whose top three boxes were all blank; the nine "empty" photos (IMG_0022-0030): top
  boxes mostly blank, one photo had a domestic horse 0.29 box and one a human 0.48 box.

Where it plainly disagrees with the known species: leopard -> jaguar/ocelot (the model has no
Indian leopard label here), chital -> white-tailed deer, binturong -> african civet, deer ->
domestic cattle in three photos, peacock top box -> human, and four dog/fox photos where the top
boxes were blank. The nine "empty" US photos still got animal boxes at 0.4-0.8 detector confidence.

Empty-looking frames: none of the 48 photos came back with zero detections. The review queue
flags a frame as likely empty only through the classifier's blank labels.

## What this does and does not show

- It shows the adapters load the real weights, run on Windows CPU, and feed the app's review,
  Reports and Model checks screens with real suggestions (MOCK banner gone).
- It does not show accuracy. 48 public photos, one run, one machine, no held-out sampling, no
  calibration. Do not quote any number here as precision, recall or accuracy.
- Species labels are the model's, from a global label set; the same file also contains
  non-Indian photos on purpose. The geography filter was `country = "IND"`.
- Licence status of the stack is unchanged (D-043): this is not distribution-cleared.
- A fix found on the way: Reports showed the raw `uuid;class;order;...;common` string for stock
  labels; they now show the common name (the CSV keeps the raw text).
