# Species priority for the India evaluation set

Ordered most commonly recorded first (camera traps in Indian forest reserves, with the
non-wild classes a reserve camera also sees). Work through the list top-down when adding images.

**Evidence level** (be honest about how firm each rank is):
- **A** - named as the most frequently captured / highest relative-abundance species in at least
  one cited Indian camera-trap study.
- **B** - routinely listed among the commonly captured species in Indian reserve inventories.
- **C** - rank is a judgement from encounter rates and range (common but not top-ranked in the
  studies read), or a rare/priority species that matters for conservation although it is
  seldom captured.

No single pooled national ranking was found (WII / NTCA publish per-reserve reports, and
Wildlife Insights has no India-wide summary), so this is a synthesis, not a measurement. Treat
ranks 1-10 as solid and the tail as approximate.

Studies consulted (web search, Dec 2026): Rajaji National Park corridor study, J. Threatened
Taxa 15(5) 2023 (wild pig and sambar highest RAI); Odisha coal-mining landscape study, J.
Threatened Taxa 15(8) 2023 (wild boar most frequently captured and widespread);
Nagarjunsagar-Srisailam Tiger Reserve ungulate/human-use study, J. Threatened Taxa 2023
(chital, wild pig, sambar, nilgai, mouse deer); Ranthambhore camera-trap inventory (chital,
sambar, nilgai, chinkara, wild pig, grey langur); WWF-India Ramgarh Vishdhari buffer report 2025
(leopard, sloth bear, striped hyena, golden jackal, rusty-spotted and jungle cat, chital, sambar,
nilgai, wild pig, langur); NTCA "Status of Ungulates" 2025.

| # | Slug | Species | Level | Why it ranks here |
|---|------|---------|-------|-------------------|
| 1 | chital | Chital (spotted deer) *Axis axis* | A | Dominant ungulate in Ranthambhore, Nagarjunsagar and most dry/moist deciduous reserves; main tiger prey |
| 2 | wild_boar | Wild boar *Sus scrofa* | A | Most frequently captured species in the Odisha study; top RAI in Rajaji; present in nearly every reserve |
| 3 | sambar | Sambar *Rusa unicolor* | A | Top RAI with wild pig in Rajaji; recorded in all the reserve inventories above |
| 4 | human | Human | B | Villagers, staff and poachers trigger many frames at reserve edges (Nagarjunsagar human-use study) |
| 5 | domestic_cattle | Domestic cattle *Bos taurus/indicus* | B | Livestock grazing is the commonest non-wild capture in buffer zones and corridors |
| 6 | grey_langur | Grey (Hanuman) langur *Semnopithecus* | B | Listed among herbivores in Ranthambhore and Ramgarh Vishdhari; ground-active, triggers traps often |
| 7 | indian_peafowl | Indian peafowl *Pavo cristatus* | B | Very common ground bird in dry forest, frequent trigger and a frequent false-positive source |
| 8 | rhesus_macaque | Rhesus macaque *Macaca mulatta* | B | Common north/central Indian primate near roads and temples |
| 9 | golden_jackal | Golden jackal *Canis aureus* | B | Commonest wild canid in reserve inventories (Ramgarh Vishdhari etc.) |
| 10 | nilgai | Nilgai *Boselaphus tragocamelus* | B | Common in open dry forest; listed in Ranthambhore, Nagarjunsagar, Ramgarh |
| 11 | muntjac | Muntjac / barking deer *Muntiacus* | B | Widespread small deer in moist and hill forest, frequent in camera surveys |
| 12 | jungle_cat | Jungle cat *Felis chaus* | B | Commonest small cat in reserve carnivore inventories |
| 13 | indian_hare | Indian hare *Lepus nigricollis* | C | Common night-time trigger in scrub and open forest; seldom ranked in papers |
| 14 | indian_grey_mongoose | Indian grey mongoose *Urva edwardsii* | C | Widespread diurnal small carnivore, often photographed |
| 15 | indian_porcupine | Indian crested porcupine *Hystrix indica* | C | Regular nocturnal capture on trails |
| 16 | domestic_dog | Domestic dog | B | Free-ranging dogs are routinely captured near villages |
| 17 | leopard | Leopard *Panthera pardus* | B | Most widespread large carnivore; captured in almost every reserve study |
| 18 | tiger | Tiger *Panthera tigris* | B | Target species of NTCA camera surveys, so heavily captured in tiger reserves though rarer per trap than prey |
| 19 | sloth_bear | Sloth bear *Melursus ursinus* | B | Listed in Ramgarh Vishdhari and central-Indian inventories |
| 20 | asian_elephant | Asian elephant *Elephas maximus* | B | Common in southern, north-east and central-eastern reserves |
| 21 | gaur | Gaur *Bos gaurus* | B | Common large herbivore of southern/central moist forest |
| 22 | blackbuck | Blackbuck *Antilope cervicapra* | C | Open-grassland antelope; high in a few reserves (Velavadar, Ranthambhore edge) |
| 23 | chinkara | Chinkara *Gazella bennettii* | C | Listed in Ranthambhore; common in arid western India |
| 24 | dhole | Dhole *Cuon alpinus* | C | Priority species, seldom captured; recorded in most large reserves |
| 25 | striped_hyena | Striped hyena *Hyaena hyaena* | C | Listed in Ramgarh Vishdhari; patchy but widespread |
| 26 | indian_fox | Indian fox *Vulpes bengalensis* | C | Open scrub/grassland, regularly captured in dry regions |
| 27 | common_palm_civet | Common palm civet *Paradoxurus hermaphroditus* | C | Commonest civet in forest camera surveys |
| 28 | small_indian_civet | Small Indian civet *Viverricula indica* | C | Regular but patchy small carnivore |
| 29 | domestic_goat / domestic_sheep | Goat, sheep | B | Grazing flocks in buffer zones (grouped as livestock) |
| 30 | bonnet_macaque | Bonnet macaque *Macaca radiata* | C | Southern-India counterpart of rhesus |
| 31 | red_junglefowl / grey_junglefowl | Junglefowl *Gallus* | C | Ground birds frequently triggering traps in forest |
| 32 | honey_badger | Honey badger *Mellivora capensis* | C | Rare but characteristic night capture |
| 33 | indian_pangolin | Indian pangolin *Manis crassicaudata* | C | Rare, high conservation interest |
| 34 | wild_water_buffalo, smooth_coated_otter, four_horned_antelope, rusty_spotted_cat, asiatic_black_bear, clouded_leopard | tail species | C | Regionally important, rarely captured; included as far as images exist |
| - | vehicle | Vehicle | B | Forest tracks and highway cameras; no openly licensed labelled source found |

Ranks 4, 5, 16 and 29 are non-wild classes interleaved by expected frequency; the build order in
`scripts/build_eval_manifest.py` (and so the order of rows in `MANIFEST.csv`) lists wildlife first
and the domestic/human classes last.
