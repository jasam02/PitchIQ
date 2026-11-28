<!-- Compiled 2026-11-18 by a research pass for Player Identity V2 (PLAYER_IDENTITY_V2.md). [V] = checked against the
linked source, [I] = an inference, [U] = not verified. Nothing listed here was downloaded or installed. -->

# Long-term soccer player identity: published methods, code, weights and licences

Research for an offline "full-match identity resolver" (post-processing on top of an existing per-segment tracker).
Compiled 2026-11-18 from public web pages: papers (arXiv/CVF HTML and PDF), GitHub READMEs, LICENSE files and GitHub/Hugging Face API metadata. Nothing was downloaded except paper PDFs (for text extraction). No weights, datasets or code archives were fetched and nothing was installed.

**Legend**
- **[V]** verified on the linked page (the page as fetched on 2026-11-18).
- **[I]** my inference or judgement. Not a published fact.
- **[U]** could not be verified.
- "Oracle detections" means ground-truth boxes were given to the tracker, so only association was measured.

Repository licences were read from the LICENSE file or the GitHub API `license` field. Where the API says `null`, the repo has no licence file. By default that means all rights are reserved (no permission to use, copy or redistribute) [I, general copyright rule, not legal advice].

---

## 0. Decision-relevant summary

1. **Jersey numbers are the high-precision cue, and the winners use them before appearance.** In the SoccerNet GSR baseline the jersey module is the biggest identity bottleneck: with every other module replaced by ground truth, the baseline still scores only 56.75 GS-HOTA. The 2024 winner (Golovkin et al.) first splits tracklets so each has one jersey number and one team, then merges same-number, same-team tracklets that do not overlap in time and are physically reachable. Only after that does it merge by re-ID. [V, sections 1 and 2]
2. **Best jersey option for research use:** Koshkina & Elder's pipeline. It reaches 87.45% (test) and 79.31% (challenge) tracklet accuracy on SoccerNet. The stages are a legibility classifier, a pose-guided torso crop, fine-tuned PARSeq and a confidence-weighted tracklet vote. But the repo is **CC BY-NC 3.0** and its weights were fine-tuned on SoccerNet and hockey data. **For a possibly commercial app:** re-implement the design on top of **PARSeq (Apache-2.0)**, or use a small two-digit classifier (Golovkin-style 32x32 input), trained on your own crops. [V/I, section 5]
3. **Licensing traps:**
   - **BoxMOT is AGPL-3.0**, and that includes its port of GTA. The original GTA code (`sjc042/gta-link`) is **MIT**.
   - **The app already imports Ultralytics** (`ultralytics` YOLO and `ultralytics.trackers.bot_sort.BOTSORT`), which is **AGPL-3.0**. Ultralytics says closed commercial use needs its Enterprise License.
   - **sn-gamestate is GPL-3.0.**
   - **PRTReID and BPBReID are Hippocratic License 3.0.** It is not OSI-approved, has ethics and duty-of-care clauses, and requires derivatives to keep the same licence.
   - **SoccerNet raw video is NDA-gated.** No commercial-use grant was found. The SN-GSR-2025 Hugging Face card is tagged `gpl-3.0`.
   - **Generic re-ID weights** come from Market-1501 (research-only per its readme), MSMT17 [U] and DukeMTMC (withdrawn in 2019).
   - **SportsSUSHI and GIF code have no licence.**
   - **LLaMA-3.2-Vision:** the multimodal licence rights are not granted to EU-domiciled licensees.
4. **The long-term association technique most worth adapting:** split-then-constrained-agglomerative-merge. It comes from GTA (MIT code), with Golovkin's jersey-first ordering. Use hard cannot-links: same frame, team, role, conflicting confident jersey numbers, physically impossible speed, and manual constraints. Calibrate the appearance thresholds inside each match, using fragment pairs that co-occur in the same frame as guaranteed negatives (the ReMOTS idea). After that, closed-set assignment of the leftover fragments to roster slots with exclusivity (GIF, Maglo 2022) is the next step. [V for the methods, I for the combination]
5. **What contradicts or sharpens the brief's assumptions:**
   - Every SoccerNet benchmark measures **30-second clips** (SportsSUSHI's largest window is 1,024 frames, about 41 s). No published method reports 90-minute identity precision.
   - The only public full-match dataset with persistent IDs found is **SoccerTrack v2**: 10 amateur university matches, panoramic 4K, **CC BY 4.0**, which the authors state permits commercial use.
   - Your measured unreliability of appearance links is what the literature predicts. At a 300-frame (12 s) gap, Market-1501 FastReID matched SoccerNet players correctly 33.0% of the time, and 62.2% after supervised fine-tuning on soccer.
   - No source states a minimum readable jersey crop size.

---

## 1. SoccerNet Game State Reconstruction (GSR), TrackLab, PRTReID

Sources: task page https://www.soccer-net.org/tasks/game-state-reconstruction ; paper (CVPRW 2024) https://arxiv.org/abs/2404.11335 (HTML https://arxiv.org/html/2404.11335 ; the CVF page given in the brief returned HTTP 403 to the fetcher) ; code https://github.com/SoccerNet/sn-gamestate

### 1.1 Method summary [V]

**Task**
- Localise every person on the pitch in metres and identify them from one broadcast camera.
- Identity is a set of attributes:
  - **role**: player, goalkeeper, referee or other;
  - **team**: *left* or *right*, i.e. which side of the pitch, not a club;
  - **jersey number**: required for players and goalkeepers.
- Non-players must have null team and jersey. Unreadable numbers must be null. (task page; sn-gamestate README)

**Data**
- 200 clips of **30 s**, 1080p. The sample JSON shows 25 fps and 750 frames.
- Over 2.36 M athlete annotations with role, team and jersey number.
- The task page lists 57 train, 59 validation and 50 test clips, plus a challenge set. (task page; arXiv HTML)
- A tracklet gets a jersey label if the number is visible in at least one frame. Otherwise the label is null. (arXiv HTML)

**GS-HOTA metric**
- HOTA computed with the similarity LocSim × IdSim.
  - LocSim is a Gaussian on pitch distance with τ = 5 m.
  - IdSim is 1 only if role, team and jersey all match.
- Attributes missing from the ground truth are ignored.
- The README calls this a very strict constraint: any attribute error makes the detection a false positive. (sn-gamestate README; arXiv HTML)
- Association (AssA) is measured inside each 30-s clip only [I from the clip design].

**Baseline pipeline** (paper, plus the current README)
- **Detector:** YOLOv8, not fine-tuned. The README now names YOLOv11.
- **Tracker:** StrongSORT.
- **Re-ID:** PRTReID. The repo config uses an HRNet-W32 backbone, 256×128 input, trained on SoccerNet (`sn_gamestate/configs/modules/reid/prtreid.yaml`).
- **Calibration:** TVCalib, with PnLCalib or NBJW as alternatives.
- **Jersey numbers:** MMOCR, with DBNet-R18 text detection and SAR text recognition (`sn_gamestate/jersey/mmocr_api.py`).
  - Only digits are kept and the string is cut to its first two characters.
  - The highest-scoring string is used.
  - The confidence is the recognition score only.
  - There is no 1-99 range check.
- **Team:** K-means with k = 2 on tracklet-averaged PRTReID embeddings, players only. Left/right comes from each cluster's mean pitch x.
- **Role:** PRTReID's classification head.
- **Tracklet-level jersey number:** `voting_tracklet_jn_api.py` calls TrackLab's `select_highest_voted_att`.
  - It sums detection confidences per value and returns the largest sum.
  - There is no minimum vote or confidence threshold.
  - A `None` value can win the vote.
  - Sources: https://github.com/SoccerNet/sn-gamestate/blob/main/sn_gamestate/jersey/voting_tracklet_jn_api.py and https://github.com/TrackingLaboratory/tracklab/blob/main/tracklab/utils/attribute_voting.py

**Baseline results** (arXiv HTML)

GS-HOTA: 22.26 (test), 18.05 (valid), 23.36 (challenge).

Module ablation, with every other module replaced by ground truth (GS-HOTA):

| Only this module predicted | GS-HOTA |
|---|---|
| Team side | 92.00 |
| Re-ID (PRTReID) | 87.42 |
| Jersey number (MMOCR) | 56.75 |
| Calibration | 51.39 |
| Pitch | 49.99 |
| Detection | 35.28 |

- **Later challenge editions:** 2024 winner Constructor.Tech 63.81. 2025 winner KIST-GSR 63.90 (GS-AssA 79.55). 2025 third place "lianyou" 62.76 (GS-AssA 85.33). The 2025 baseline scored 29.01. (https://arxiv.org/html/2409.10587v1 ; https://arxiv.org/html/2508.19182v1)
- **KIST-GSR (2025)**, all [V] from the 2025 results paper; no code linked:
  - OSNet re-ID with Deep-EIoU tracking.
  - LLaMA-3.2-Vision prompted for role, jersey and colour, with a majority vote per tracklet.
  - Split-and-merge: split on inconsistent identity predictions, merge on re-ID similarity under spatio-temporal and identity constraints.

**PRTReID** (Mansourian, Somers et al., MMSports'23)
- Sources: https://arxiv.org/abs/2401.09942 ; HTML https://arxiv.org/html/2401.09942v1
- One part-based model (K = 5 body parts) trained on three tasks at once: re-ID, team affiliation and role.
- **Offline tracklet merging:** a tracklet-to-tracklet cost matrix of part-based distances (diagonal set to +inf), solved with the Hungarian algorithm.
  - The paper text gives no merge threshold, no temporal-overlap or gap rule and no explicit team gating. It says team and role are implicitly encoded in the embeddings.
- **Reported numbers:**
  - Re-ID mAP 72.59, rank-1 89.57.
  - Team clustering accuracy 95.6% (K-means, k = 2).
  - Role accuracy 94.27%.
  - SoccerNet-Tracking with YOLOv8 detections: PRT-Track HOTA 59.77 / AssA 58.55 / IDF1 74.44, vs StrongSORT 54.86 / 48.79 / 65.1.
  - Merging module ablation: TrackMerge with part-based features 90.84 HOTA vs StrongSORT++ (AFLink + GSI) 84.08. The paper does not state the detector setting for this table.

### 1.2 What is reusable as a post-processing stage

- **Jersey and attribute voting per fragment.** TrackLab's rule (summed confidence per value) is a minimal starting point. It has no abstain option, so a precision-first resolver needs a threshold or a calibrated posterior [I].
- **Team from fragment-mean embeddings.** This matches what the app already does with kit colours [I].
- **PRTReID-style fragment-to-fragment matching.** Not recommended as-is: Hungarian 1:1 assignment forces matches and has no reject option [I].

### 1.3 Compute

- Not reported in the paper.
- The PRTReID checkpoint is 396.3 MB (HRNet-W32), far heavier than OSNet x0.25 (0.2 M parameters per the torchreid model zoo) [V Zenodo; V torchreid zoo].

### 1.4 Licences

| Item | Licence | Source |
|---|---|---|
| sn-gamestate (GSR baseline code) | **GNU GPL v3** | https://github.com/SoccerNet/sn-gamestate/blob/main/LICENSE [V] |
| TrackLab | **MIT** (Copyright (c) 2022 bstandaert) | https://github.com/TrackingLaboratory/tracklab/blob/main/LICENSE [V] |
| PRTReID code | **Hippocratic License 3.0 (HL3-LAW-MEDIA-MIL-SOC-SV)** | https://github.com/VlSomers/Prtreid/blob/main/LICENSE [V] |
| BPBReID code (PRTReID's parent) | **Hippocratic License 3.0** | https://github.com/VlSomers/bpbreid/blob/main/LICENSE [V] |
| PRTReID weights `prtreid-soccernet-baseline.pth.tar` (396.3 MB) | Zenodo record says **Creative Commons Attribution 4.0 International**; trained on SoccerNet-GSR per the config | https://zenodo.org/records/10653453 (download URL in `sn_gamestate/reid/prtreid_api.py`) [V] |
| HRNet-W32 ImageNet weights | licence not checked | https://zenodo.org/records/10604211 [U] |
| MMOCR | **Apache-2.0** | https://github.com/open-mmlab/mmocr [V] |
| SN-GSR-2025 data (HF) | card says **gpl-3.0**, ungated, 35.1 GB | https://huggingface.co/datasets/SoccerNet/SN-GSR-2025 [V] |
| SoccerNet raw videos | **NDA-gated** (electronic NDA, manual approval on Hugging Face). The NDA text sits on a Google Drive link that could not be read. | https://www.soccer-net.org/data ; https://huggingface.co/datasets/SoccerNet/SN-BAS-2023 [V]; NDA terms [U] |

**Hippocratic License 3.0 obligations** [V, licence text]:
- prohibited human-rights violations (section 3.1);
- sector exclusions for mass surveillance, military and law-enforcement contracts;
- a duty of care toward supply-chain parties, with a private right of action;
- derivatives must be distributed under the same licence (section 5);
- termination on breach.

**Commercial use of SoccerNet data and derived weights:**
- No SoccerNet page found grants commercial use [V that none was found].
- A derived dataset (SoccerChat) states that SoccerNet-NDA video may not be redistributed or used commercially (https://huggingface.co/datasets/SimulaMet/SoccerChat) [V, secondary source].
- Whether weights trained on SoccerNet inherit those terms is legally unsettled [U]. Treat SoccerNet-trained weights as research-only unless SoccerNet grants otherwise in writing [I].
- The `gpl-3.0` tag on the GSR card is a software licence applied to images of broadcast footage. It does not show that the broadcasters' rights were licensed [I].

---

## 2. "From Broadcast to Minimap" (Golovkin et al., CVPRW 2025), the 2024 GSR winner

Sources: https://arxiv.org/abs/2504.06357 ; HTML https://arxiv.org/html/2504.06357v1 (the CVF page given in the brief returned HTTP 403 to the fetcher; the 2024 results summary is at https://arxiv.org/html/2409.10587v1)

### 2.1 Method summary [V, arXiv HTML]

**Models**
- **Detector:** YOLOv5m, fine-tuned.
- **Camera parameters:** SegFormer-based estimator, smoothed with a Savitzky-Golay filter. Corrections are limited to ±2° and ±2 m, with a 15-frame delay.
- **Tracker:** DeepSORT in pitch coordinates.
- **Re-ID:** ResNet-50, 256×128 input, triplet loss, about 280 k images of 370 players.
- **Jersey numbers:** a modified ResNet on **32×32 crops of the upper half of the box**.
  - Two heads: a leading digit (1-9 or none) and a second digit (0-9).
  - Trained on about 70 k images, 100 classes, with binary focal loss plus cross-entropy.
  - Each crop is classified on its own. The paper describes no legibility filter and no per-tracklet confidence weighting or threshold.
- **Orientation:** ResNet-18 with four classes (left/up/right/down), 62×32 input. Used inside DeepSORT to forbid implausible direction flips.
- **Team ID:** OSNet "TeamID" embeddings trained on **111 uniform classes** (about 550 k images, 64×32 input).
  - Athletes within 30 m of the centre are clustered into three groups: the two largest become the teams and the smallest the referees.
  - Goalkeeper clusters come from penalty-area athletes.
  - Left/right is a majority vote across frames.

**Post-processing**, the part relevant here:
1. **Split** tracklets so each one has a single jersey number and a single team ID.
2. **Merge** tracklets with the same jersey number when (a) they do not overlap in time, (b) the movement across the gap is physically feasible, and (c) the team IDs match.
3. Merge the remaining tracklets by **re-ID**, under the same constraints. Two options: mean-embedding cosine distance against a predefined threshold, or the maximum of the N×M pairwise cosine-similarity matrix.
4. Fill gaps by linear interpolation.

Thresholds and speed limits are **not given**. The paper reports a roughly 90% reduction in the number of tracklets, without a supporting table.

**Results and runtime**
- GS-HOTA 63.81, GS-DetA 49.52, GS-AssA 82.23. The paper gives no numeric ablation of post-processing.
- Raw tracking runs at up to 80 fps on an RTX 3080 Ti laptop GPU (DeepStream, TensorRT FP16). Post-processing runtime is not reported.

**Code and weights:** the paper states no release and gives no link. No repository was found by search [V that none was found].

### 2.2 Reusable as a post-processing stage [I]

- The **ordering**: purify (split), then jersey-and-team merges, then appearance merges.
- The **constraint set**: no temporal overlap, feasible speed, same team.
- These map directly onto the app's fragments and pitch-metre calibration.
- A 2-head digit classifier on 32×32 upper-body crops is a cheap, trainable alternative to OCR. The input size hints at how little resolution the winners used, but it is not a stated legibility limit.

### 2.3 Licences

Nothing is released, so there are no code or weight licences. The training data sources are not fully stated [U].

---

## 3. SportsSUSHI: long-term player tracking with graph hierarchies (Koshkina & Elder, WACVW 2025)

Sources: https://arxiv.org/abs/2502.21242 (HTML v1) ; repo https://github.com/mkoshkina/sports-SUSHI ; base method SUSHI (Cetintas, Brasó, Leal-Taixé, CVPR 2023) https://arxiv.org/abs/2212.03038 , code https://github.com/dvl-tum/SUSHI ; dissertation (Sept 2025) https://yorkspace.library.yorku.ca/server/api/core/bitstreams/81af2a04-35c0-4066-9d89-3fba16857e6c/content

### 3.1 How the hierarchy works [V, SUSHI paper text]

**Graph and windows**
- Level 1 nodes are detections. Each later level's nodes are the tracklets merged at the previous level.
- The clip is recursively partitioned into non-overlapping windows, with **2^l frames at level l**. The default is nine levels, so up to 512 frames.
- Each node is connected to its **10 nearest neighbours** by geometry, appearance and motion.

**Model**
- A message-passing GNN (MPNTrack architecture, weights shared across levels plus a learned level embedding) classifies the edges. A linear program rounds the scores into merge decisions.
- Edge features: appearance from tracklet-mean re-ID embeddings, spatial and size proximity, time distance, and a forward/backward motion GIoU.

**Training and inference**
- The GNN must be trained: focal loss, Adam, 250 epochs, levels unfrozen every 500 iterations.
- Long videos are processed as overlapping 512-frame windows (256-frame overlap) and stitched by min-cost bipartite matching.
- Runtime: 21 fps on MOT17 with given detections.

### 3.2 What SportsSUSHI adds [V, arXiv HTML]

**Features**
- **Re-ID:** FastReID ResNet50-IBN, pretrained on Market-1501 and fine-tuned on each tracking dataset.
- **Field position:** the box-bottom midpoint projected to metres with the homography of Gutiérrez-Pérez et al. Failed frames are filled by linear interpolation of camera parameters. The edge feature is the absolute distance in metres.
- **Jersey number:** the Koshkina pipeline (section 5.2). PARSeq per-position probabilities form a 100-value vector, and the edge feature is cosine similarity. A first-position end-of-sequence character marks the read as illegible.
- **Team ID:** a 3-way one-hot (A, B, referee). A referee classifier runs first, then the first N player images of the clip are clustered, and each detection is assigned to the nearest centre. The edge feature is cosine similarity.
- **Edge encoding:** a separate MLP per level.

**Windows:** 7, 9 and 10 levels give 256, 512 and 1,024-frame maximum gaps.

**SoccerNet test results, oracle detections** (HOTA / AssA):

| Configuration | HOTA | AssA |
|---|---|---|
| SUSHI, 9 levels | 85.79 | 75.55 |
| SUSHI + fine-tuned re-ID | 85.37 | 79.36 |
| + field position | 89.22 | 84.25 |
| + jersey, 9 levels | 89.78 | 85.35 |
| + jersey, 10 levels | 90.92 | 87.51 |

- Field position gave the biggest jump. Team ID was not ablated on SoccerNet.
- With YOLOX detections, SportsSUSHI scored 71.36 HOTA.
- Hockey test: 71.24 HOTA vs ByteTrack 67.51.
- Maglo et al. (section 8.1) report a higher SoccerNet oracle HOTA (96.57).

**Re-ID reliability vs time gap** (Table 3: FastReID cosine matching accuracy on SoccerNet, Market-1501 model / soccer fine-tuned):

| Gap (frames) | Market-1501 model | Soccer fine-tuned |
|---|---|---|
| 1 | 98.0 | 99.1 |
| 50 | 51.2 | 79.1 |
| 100 | 35.7 | 72.2 |
| 300 | 33.0 | 62.2 |

The HTML table layout is garbled. These values follow the reading that the paper's text supports (soccer better than hockey, accuracy falling with the gap) [V values, I column mapping].

**Compute:** runtime, memory and GPU are **not reported**.

**Training required:** yes. The GNN was trained on 57 SoccerNet clips (14 for hockey). The authors contrast this with Maglo et al., which retrains on every test game.

### 3.3 Can it run on our data without training?

**No** [V/I].
- The repository holds only `README.md` and `docs/`; the code section says "Coming soon" (GitHub API listing of 2026-11-18; last push 2025-03-03) [V].
- No GNN weights are published [V].
- Even with code, the GNN would need ground-truth tracks from our footage to retrain [I].
- The windows (at most 1,024 frames, about 41 s at 25 fps) are far shorter than a match. Beyond that it relies on SUSHI's simple bipartite stitching [V, I].

### 3.4 Licences

| Item | Licence | Source |
|---|---|---|
| sports-SUSHI repo | **none** (API `license: null`; README and docs only) | https://api.github.com/repos/mkoshkina/sports-SUSHI [V] |
| SUSHI (base) | **MIT** | https://github.com/dvl-tum/SUSHI [V] |
| YorkHockey data | by email to the author; terms not stated | repo README [V]; terms [U] |
| FastReID | Apache-2.0 | [U, not checked] |

---

## 4. BoxMOT

Sources: https://github.com/mikel-brostrom/boxmot (master, fetched 2026-11-18) ; API https://api.github.com/repos/mikel-brostrom/boxmot

### 4.1 What it offers [V]

- **Trackers:** BoostTrack, BoT-SORT, ByteTrack, DeepOCSORT, EagerMOT, EdgeTAM, HybridSORT, MAF-HDA, OccluBoost, OC-SORT, SFSORT, StrongSORT (`boxmot/trackers/`).
- **Camera-motion compensation:** ECC, ORB, SIFT and SOF (sparse optical flow) in `boxmot/trackers/common/motion/cmc/`.
  - The BoT-SORT config defaults to `use_cmc: true`, `cmc_method: sof` (options sof or ecc), `appearance_thresh` about 0.619 and `max_lost_frames` 40.
- **Re-ID catalogue** (`boxmot/reid/core/catalog.py`): 35 weight files.
  - Architectures: ResNet50 / ResNet50-fc512, MLFN, HACNN, MobileNetV2 x1.0 and x1.4, OSNet x0.25 to x1.0, OSNet-AIN and OSNet-IBN, and LMBN-n.
  - Training sets: Market-1501, DukeMTMC-reID, MSMT17 or CUHK03, as implied by the file names.
  - **32 files are on Google Drive** (the torchreid zoo). **3 are GitHub Releases**: `lmbn_n_duke.pt`, `lmbn_n_market.pt`, `lmbn_n_cuhk03_d.pt` under `releases/download/v21.0.0/`.
  - File sizes are not listed [U].
  - **CLIP-ReID is not in the current catalogue.** Older PyPI releases advertised `clip_market1501.pt` and `clip_vehicleid.pt` [V, search snippet of PyPI pages; current status V].
- **Post-processing** (`boxmot/postprocessing/`):
  - `gsi.py`: Gaussian-smoothed interpolation.
  - `gbrc.py`: linear interpolation plus gradient-boosting box smoothing. The file cites no paper.
  - `gta.py`: a port of **GTA, Global Tracklet Association** (section 8.2).
    - Splitter: DBSCAN with cosine distance, eps 0.7, min_samples 10, max_k 3, applied to tracklets of at least 100 frames.
    - Connector: agglomerative merging with a merge threshold of 0.4. Temporally overlapping pairs get distance 1.0, and a spatial gate applies.

### 4.2 Licences [V]

- **BoxMOT: GNU Affero General Public License v3.0 (AGPL-3.0)** (README and API).
  - The README lists a commercial-support email but describes no commercial or enterprise licence [V].
  - It states that integrated detectors and third-party parts keep their own upstream licences [V].
  - Importing BoxMOT, including its `gta.py`, into a distributed or network-served product brings AGPL obligations [I].
- **Re-ID weights:** BoxMOT states no licence for them [V].
  - They come from torchreid (code **MIT**, https://github.com/KaiyangZhou/deep-person-reid). The torchreid model zoo page also states no weight licence [V].
  - **Market-1501:** research-only and no commercial use, per a mirrored readme (https://huggingface.co/datasets/Lekim89/market1501) [V, secondary].
  - **DukeMTMC:** withdrawn by its creator in 2019 after an IRB/policy breach (https://dukechronicle.com/article/2019/06/duke-university-facial-recognition-data-set-study-surveillance-video-students-china-uyghur ; https://arxiv.org/abs/2108.02922) [V, secondary].
  - **MSMT17 and CUHK03:** terms [U]. A Google Form found by search requires non-commercial research use, but it was not confirmed to be MSMT17's.

### 4.3 Reusable [I]

- The CMC implementations and the GTA logic are useful as **references**.
- Re-implement them, or take GTA from the MIT original, rather than importing BoxMOT.

---

## 5. Jersey number recognition

### 5.1 SoccerNet Jersey Number Recognition task [V]

Sources: https://www.soccer-net.org/tasks/jersey-number-recognition ; https://github.com/SoccerNet/sn-jersey ; results https://arxiv.org/html/2309.06006v1

**Task**
- 2,853 player tracklets (from SoccerNet-Tracking). The challenge set holds 1,211.
- One prediction per tracklet: 1-99, or -1 when the number is never visible.
- The metric is accuracy. Thumbnails are low resolution with heavy motion blur, and the number is often visible in only a few frames.
- Random baseline: 3.93%.

**2023 leaderboard**
- **ZZPM 92.85%.** DBNet++ text detection plus an ensemble of SVTR-tiny/small, SATRN, NRTR and ASTER, fused by voting across models. Multi-frame overlay augmentation.
- **UniBw Munich VIS 90.95%** (90.09% on test). Two CLIP ViT-L/14 models used zero-shot to pseudo-label the SoccerNet re-ID set, then fine-tuned. Per-tracklet majority vote using only frames with probability above 0.7.
- **zzzzz 88.08%.** DeepSolo OCR plus a transformer over tracklet features.
- None of the three teams linked code.

**Licences**
- sn-jersey repo: **none** (API `license: null`) [V].
- SN-Jersey-2023 on Hugging Face: ungated, no licence tag, 3.57 GB [V].
- The footage is SoccerNet broadcast material; see section 1.4 [I].

### 5.2 Koshkina & Elder 2024, "A General Framework for Jersey Number Recognition in Sports Video" (CVPRW 2024)

Sources: https://arxiv.org/abs/2405.13896 (HTML v1) ; code https://github.com/mkoshkina/jersey-number-pipeline

**Pipeline** [V paper, README, code]
1. **Main-subject (occlusion/outlier) filter.** Centroid-ReID (trained on Market-1501) features for every frame, an isotropic Gaussian fit, and removal of frames beyond N = 3.5 σ, repeated K = 3 times. Unsupervised.
2. **Legibility classifier.** ResNet-34 (ImageNet init) trained with SAM. On hockey test data it reached accuracy 94.5% and F1 71.7%. The SoccerNet version (`legibility_resnet34_soccer_20240215.pth`) was trained on weak labels produced by hockey models.
3. **Pose-guided torso crop.** ViTPose; the code references `ViTPose_huge_coco_256x192.py` and `vitpose-h.pth` (the huge variant).
   - Crop = bounding rectangle of COCO keypoints 5, 6, 11 and 12 (shoulders and hips), each needing confidence ≥ 0.4, padded by 5 px.
   - The paper says left/right/bottom padding; the code pads left, right and top.
   - **There is no minimum crop size**: only zero width or height is rejected. Frames with unreliable keypoints are skipped, with no fallback crop.
4. **PARSeq** fine-tuned with label length limited to 2. SoccerNet checkpoint: `parseq_epoch=24-step=2575-val_accuracy=95.6044-val_NED=96.3255.ckpt`.
5. **Tracklet consolidation** (`helpers.py`).
   - **Heuristic (best):**
     - Per-image probability = product of digit confidences, kept only for valid 1-99 strings.
     - Probabilities below `FILTER_THRESHOLD = 0.2` are zeroed.
     - The rest are summed per number. With bias on, two-digit sums are weighted 0.61 and one-digit sums 0.39.
     - If the winning sum is not above `SUM_THRESHOLD = 1`, the answer is -1 (illegible).
   - **Bayesian alternative:** per-digit log-likelihoods summed over images, with a log prior and temperature scaling (`TS = 2.367`), then argmax per position.

**Accuracy** [V]

| Setting | Accuracy |
|---|---|
| SoccerNet test, full pipeline | **87.45%** |
| SoccerNet challenge, full pipeline | **79.31%** |
| Hockey, image level | 91.4% |
| PARSeq without fine-tuning (soccer) | 80.51% |
| PARSeq fine-tuned on hockey only (soccer) | 83.90% |
| PARSeq fine-tuned on soccer | 87.45% |
| Bayesian consolidation | 85.22% |
| Heuristic, without bias | 86.79% |
| Heuristic, without bias or threshold | 85.38% |
| **Without main-subject filtering** | **84.56%** |

- The paper's comparison table (figures cited from Balaji et al.) lists previous best results of 68.53 (test) and 73.77 (challenge).
- No result is given without the legibility classifier or without the pose crop.

**Not stated:** minimum crop size or resolution, per-crop or per-tracklet runtime, PARSeq variant and input size. The PARSeq repo's training examples use 32×128.

**Weights** [V links, U sizes]. All are Google Drive links in the README except ViTPose (OneDrive). The Drive pages do not show file sizes.
- PARSeq original, hockey fine-tuned and SoccerNet fine-tuned (Drive ids `1AK_GnM6pIYyfIf3tBYSKIyR3Fa3Z46Cx`, `1FyM31xvSXFRusN0sZH0EWXoHwDfB9WIE`, `1uRln22tlhneVt3P6MePmVxBWSLMsL3bm`).
- Legibility, hockey and SoccerNet (`1RfxINtZ_wCNVF8iZsiMYuFOP7KMgqgDp`, `18HAuZbge3z8TSfRiX_FzsnKgiBs-RRNw`).
- Centroid-ReID (`1bSUNpvMfJkvCFOu-TK-o7iGY1p-9BxmO`).
- ViTPose-H (OneDrive link; `configuration.py` also lists Drive id `1A3ftF118IcxMn_QONndR-8dPWpf7XzdV`).
- Inference: a ResNet-34 is about 22 M parameters (roughly 85 MB in fp32), and the PARSeq base release is 95 MB [I/V].

**Licences** [V]
- **Repo:** README says **Creative Commons Attribution-NonCommercial 3.0 Unported**. `license.txt` is the Creative Commons Public License legal code, with the non-commercial clause in section 4(b) and wording that matches the 3.0 legal code. GitHub API: `Other / NOASSERTION`.
  - Source: https://github.com/mkoshkina/jersey-number-pipeline/blob/main/license.txt
- **Weights:** no separate licence [U]. They are distributed by the same NC project and trained on SoccerNet (section 1.4) plus email-gated hockey data. Treat them as **non-commercial** [I].
- **Dependencies:**
  - PARSeq: **Apache-2.0**.
  - ViTPose: **Apache-2.0** (https://github.com/ViTAE-Transformer/ViTPose). Its backbones start from Meta's **MAE** weights, which are **CC BY-NC 4.0** (https://github.com/facebookresearch/mae/blob/main/LICENSE). Whether ViTPose weights inherit NC is unsettled [I].
  - centroids-reid: **MIT** (https://github.com/mikwieczorek/centroids-reid). Its Market-1501 training data is research-only (section 4.2).

### 5.3 PARSeq (Bautista & Atienza, ECCV 2022)

Source: https://github.com/baudm/parseq ; releases https://github.com/baudm/parseq/releases/tag/v1.0.0

- **Code: Apache-2.0** (NOTICE: ABINet sources BSD, CRNN sources MIT) [V].
- **Weights (GitHub Release v1.0.0, "Pretrained Weights", 2022-07-15)** [V]:
  - `parseq-bb5792a6.pt`: 95,392,675 B (23.833 M parameters).
  - `parseq_tiny-e7a21b54.pt`: 24,136,675 B.
  - `parseq_small_patch16_224-fcf06f5a.pt`: 96,531,747 B.
  - Also abinet, crnn, trba and vitstr.
  - Loadable through `torch.hub` [V].
  - No separate weight licence is stated [V]. Which data the released weights were trained on is not stated (the README lists synthetic MJ/ST and many real STR sets as training options) [U].
- **Accuracy:** 95.95% combined on six standard STR benchmarks (36-char lowercase). [V]
- **Speed:** median latency 14.87 ms with `decode_ar=false`, `refine_iters=3`, 1 thread; hardware not stated. [V]
- **Character set:** 94 characters by default; configurable. Restricting to digits for jersey numbers needs fine-tuning or output masking [I].

### 5.4 Other options seen

- **CLIP-ReIdent / CLIP zero-shot numbers** (Habel et al.).
  - Code `hudl/clip_reid`: **MIT**, archived 2024-01-05 [V]. Checkpoint on Google Drive; training data not stated on the README [U].
  - The paper reports 98.44% mAP on the MMSports 2022 basketball re-ID challenge and notes that CLIP reads shirt numbers zero-shot, without an accuracy figure [V].
  - CLIP ViT-L/14 is large for CPU use on a desktop [I].
- **Balaji et al. 2023 (keyframe identification)** and **d-MAE 2024**: 77.31% test / 81.92% challenge. No code was found on the pages [V].
- **VLMs:** KIST-GSR used LLaMA-3.2-Vision. The Llama 3.2 Acceptable Use Policy withholds the licence rights for multimodal models from individuals or companies domiciled in the EU; end users of products are exempt (https://dev.meta.ai/llama/llama3_2/use-policy) [V].

### 5.5 Assessment [I]

- **Best accuracy with released weights:** Koshkina & Elder, research use only.
- **Best commercially clean path:** PARSeq (Apache-2.0) or a tiny 2-head digit classifier, fine-tuned on your own labelled crops, plus SoccerTrack v2 crops (CC BY 4.0; section 9.2) where boxes can be derived.
  - Copy the *design* (legibility gate, torso crop, outlier filter, thresholded weighted vote with abstain), not the NC code or weights.
  - Replace ViTPose-H with a lighter pose model or a fixed upper-body crop (Golovkin used the upper half of the box).
- **Small players are a real risk.** At 30-80 px player height the torso is very small (my estimate, not measured), and no source gives a legibility limit. Expect a low read rate on Veo footage. Validate on your own matches before relying on it.

---

## 6. GIF: Global ID Fusion (Wojtulewicz, Liu, Carlsson, WACV 2026)

Sources: paper PDF https://openaccess.thecvf.com/content/WACV2026/papers/Wojtulewicz_Advancing_Player_Identification_and_Tracking_with_Global_ID_Fusion_GIF_WACV_2026_paper.pdf (fetched with curl because the fetcher got HTTP 403 from CVF) ; slides https://wacv.thecvf.com/media/wacv-2026/Slides/304.pdf ; repo https://github.com/Wojak27/GIF

### 6.1 Method [V, paper]

**Modules**
- **Tracking module:** OC-SORT with a YOLOX-X detector.
- **ID module:** maps each detection embedding to the nearest identity in a fixed **global ID database**.
  - Gallery: 10 images per player, plus text embeddings in the CLIP variant.
  - Cosine similarity plus **linear assignment**.
  - Embeddings are averaged over a sliding window (best around 60 frames).
  - Backbones: AP3D ResNet-50, or CLIP ViT-L/14 frozen with a 2-layer projection head trained with CircleLoss.

**Global Linking**, for detections that fail motion/IoU matching:
1. Compute each detection's global ID.
2. Match it to an unmatched tracklet whose majority global ID is the same.
3. If several tracklets share that ID, use the one with the most observations.
4. Otherwise start a new tracklet.

A tracklet's identity is its most frequent global ID. Everything is online and single-pass.

### 6.2 Evaluation [V]

**Benchmark:** MuPNIT, from NBA broadcasts.
- 2.19 M boxes over 283 K frames (78.5 min).
- 200 short clips (about 10 s) and 10 long ones (about 5 min).
- A re-ID set of 396 K images of 211 players, plus a "light" subset of 55 K.

**Metrics:** five global-ID metrics.
- FTFI: frames to the first ID.
- FTFIc: frames to the first correct ID.
- IDsw: global-ID switches per tracklet.
- MCorr: share of a tracklet's frames carrying its majority ID.
- mAP: per-tracklet classification precision.

**Results** (Table 10 values were read from text extracted from the PDF):
- HOTA +25.3% and IDF1 +79.5% over OC-SORT when the gallery holds only the players in the game. With the larger "global" gallery, +13.6% / +44.0%.
- Linear assignment beat direct matching in every case. Accuracy falls as the gallery grows, so restricting it to the roster helps.
- **Compared with offline GTA** on MuPNIT (Table 10):

| Method | HOTA | AssA | IDF1 |
|---|---|---|---|
| Base + GL | 41.52 | 22.14 | 42.67 |
| Base + GTA | 48.74 | 30.57 | 52.17 |

  - GL was better only on DetA and MOTA. The paper's text calls GTA's lead slight.
- The runtime column alignment in the extracted table is ambiguous. The text says GIF adds 19.5% over the base tracker (39.5 ms vs 33.0 ms per frame) on an RTX 4090.
- On SoccerNet, with only a synthetic text gallery, the paper reports gains in IDF1 and ID switches [V qualitative].

### 6.3 Code and licence [V]

- The repo description reads "Code will be published soon". Some folders are present (`reid/`, `trackers/`, `yolox/`, `TrackIDEval/`).
- GitHub API: **`license: null`**, created 2025-12-01, last push 2026-11-04.
- MuPNIT is offered through BaiduYun or OneDrive or by contacting the authors; no usage terms are given.
- CLIP and AP3D re-ID weights and the gallery embeddings are not described as released.

### 6.4 Reusable [I]

- The idea, not the code: **closed-set assignment of fragments to roster slots**, with per-time linear assignment for exclusivity, per-fragment majority voting and a game-restricted gallery.
- For a precision-first resolver, add a reject ("unknown") option. GIF assigns every detection.

---

## 7. Licensing overview (models, code, data)

| Component | Code licence | Weights | Data terms | AGPL/GPL/NC risk |
|---|---|---|---|---|
| sn-gamestate | GPL-3.0 [V] | PRTReID Zenodo CC BY 4.0 [V], trained on SoccerNet | NDA video; GSR card gpl-3.0 [V]; commercial use [U] | **GPL** |
| TrackLab | MIT [V] | n/a | n/a | low |
| PRTReID / BPBReID | Hippocratic 3.0 [V] | as above | SoccerNet | **HL3 (non-OSI, same-licence derivatives)** |
| Golovkin et al. | not released | not released | n/a | n/a |
| SportsSUSHI | none (`null`) [V] | none | YorkHockey by email | **unusable (no licence)** |
| SUSHI | MIT [V] | Google Drive, MOT17-trained [V]; licence [U] | MOT17 | low (code) |
| Koshkina jersey pipeline | CC BY-NC 3.0 [V] | Google Drive; licence [U], treat as NC [I] | SoccerNet + hockey | **NC** |
| PARSeq | Apache-2.0 [V] | GitHub release; licence [U] | STR datasets [U] | low |
| ViTPose | Apache-2.0 [V] | OneDrive; MAE init is CC BY-NC 4.0 [V] | COCO | NC inheritance [U] |
| MMOCR | Apache-2.0 [V] | [U] | [U] | low |
| BoxMOT | **AGPL-3.0** [V] | torchreid zoo (Google Drive) [V]; licence not stated | Market-1501 (research-only [V, secondary]), Duke (withdrawn), MSMT17 [U] | **AGPL; research-only data** |
| torchreid | MIT [V] | Google Drive; no licence stated [V] | as above | data terms |
| GTA (sjc042/gta-link) | **MIT** [V] | OSNet trained on SportsMOT; checkpoint link not given [V] | SportsMOT terms [U] | low (code) |
| GIF | none (`null`) [V] | not released | MuPNIT terms not stated | **unusable (no licence)** |
| CLIP-ReIdent (hudl/clip_reid) | MIT, archived [V] | Google Drive [V]; licence [U] | DeepSportradar/Synergy [U] | data [U] |
| Ultralytics (already in the app) | **AGPL-3.0** [V], Enterprise licence for closed commercial use (https://www.ultralytics.com/license) [V] | | | **AGPL already present** |
| SoccerTrack v2 | MIT (code) [V] | n/a | **CC BY 4.0** (videos and annotations); the authors state both permit commercial use [V] | low (attribution) |

Local observation (checkout, not web; read-only grep):
- `C:\Users\some1\Documents\PitchIQ\fork\PitchIQ\prototypes\gpu-tracker\pipeline.py` imports `from ultralytics import YOLO`.
- `C:\Users\some1\Documents\PitchIQ\fork\PitchIQ\prototypes\gpu-tracker\soccer\local.py` imports `ultralytics.trackers.bot_sort.BOTSORT`.
- `C:\Users\some1\Documents\PitchIQ\fork\PitchIQ\prototypes\gpu-tracker\vision.py` loads `public/models/osnet-x025.onnx`.
- The training data of that ONNX file is not recorded in the code I saw [U]. If it came from the torchreid zoo it was trained on Market-1501, DukeMTMC or MSMT17 [I].

---

## 8. (a) Label-free per-match Re-ID adaptation, and (b) constrained clustering with cannot-links

### 8.1 Per-match / per-clip Re-ID adaptation from tracklets

**Maglo, Orcesi, Denize, Pham, "Individual Locating of Soccer Players from a Single Moving View", Sensors 2023** (https://pmc.ncbi.nlm.nih.gov/articles/PMC10534887/) [V]

This is the closest published match to the brief.
- **Model:** a Market-1501 MGN (ResNet-50, 128×384) is first trained on the SoccerNet tracking train set.
- **Per-clip fine-tuning:** 10 epochs per test clip with a batch-hard triplet loss.
  - **Positives:** other crops of the same tracklet.
  - **Negatives:** crops from **concurrent tracklets** (a player cannot appear twice in a frame).
  - n+ = n- = 8; AdamW, learning rate 1e-4 divided by 10 for the last third.
- **Data cleaning:** frames flagged as ambiguous overlaps are dropped from training.
- **Merging:**
  - Each tracklet is the mean of 20 uniformly sampled crops.
  - Pairs are merged greedily from the smallest Euclidean distance.
  - Tracklets that share frames are never merged.
  - Merging stops at r_max = 42.
  - Teleport check: at most 10 px apart when the gap is under 2 s.
- **Measured gain from the per-clip fine-tune:** only +0.45 HOTA (96.12 to 96.57) with oracle detections. No ablation with a detector.
- **Results:** HOTA 73.29 / IDF1 90.12 with their YOLOX detections (BoT-SORT: 61.12 / 77.92).
- **Cost:** 7 min 25 s of fine-tuning out of 16 min 21 s total for one 30-s clip on an A100 40 GB (unoptimised).
- **Code:** no release stated.

**ReMOTS (Yang et al. 2020, MOTS challenge winner)** (https://arxiv.org/abs/2007.03200 ; HTML https://ar5iv.labs.arxiv.org/html/2007.03200) [V]
- Retrains the appearance encoder on short-term tracklets of the target video. Triplets are sampled only from **temporally overlapping** tracklets, so identities are guaranteed to differ.
- **Thresholds come from statistics:**
  - The short-term threshold is three standard deviations of a normal fitted to the **same-frame (intra-frame) similarity histogram**.
  - The long-term merge threshold is where the intra-frame and inter-tracklet histograms separate.
- Merging uses hierarchical clustering with centroid linkage. Same-tracklet pairs, gaps above 15 frames and temporally overlapping pairs are set to infinity.

**SoccerNet 2022 Tracking, 2nd place** (https://arxiv.org/abs/2211.13481 ; PDF text) [V]
- Self-supervised training "following ReMOT/ReMOTS", building triplets from track IDs within each video. Whether ground-truth or predicted IDs were used is ambiguous in the text.
- Offline link: average pairwise cosine distance between tracklets, infinity for temporally overlapping tracklets, hierarchical clustering cut at 0.15.
- Results, oracle detections on the test set:
  - C-BIoU with max_age = 1: 88.1 HOTA.
  - Plus the offline link with a Market-1501 re-ID: 90.9.
  - Plus the offline link with a SoccerNet re-ID: 92.8.
  - The authors deliberately chose short, clean tracklets before linking.
- Feature extraction took about 40 min on a GTX 1050 for the test set; clustering about 4 min.

**Related**
- SportsSUSHI's Table 3 (section 3.2): *supervised* soccer fine-tuning roughly doubles cosine matching accuracy at 100-300-frame gaps [V].
- Koshkina's dissertation also describes a self-supervised, contrastive **team** embedding (team, not identity). It is a triplet-trained CNN learned on other games; each new game's two team centres are then found by k-means on the first frames [V, dissertation].
- **Not found:** any sports paper reporting *merge precision* at high-confidence operating points after label-free per-match adaptation [V that none was found].

### 8.2 Constrained agglomerative clustering for tracklet association (sports)

**GTA, Global Tracklet Association (Sun et al., ACCVW 2024)** (https://arxiv.org/abs/2411.08216 ; code https://github.com/sjc042/gta-link, **MIT**) [V]
- **Splitter:** DBSCAN on per-box OSNet embeddings within a tracklet to cut identity switches.
  - Paper: ε = 0.6, min samples 5, at most k = 3 clusters, outliers assigned to the nearest cluster.
  - Repo defaults: eps 0.6, min_samples 10, min_len 100.
- **Connector:** agglomerative merging until no pair is under α = 0.4.
  - Distance = average pairwise cosine distance.
  - Temporally overlapping pairs get distance 1, a **cannot-link**, re-checked against the merged tracklet's time span.
  - A spatial gate requires the start/end gap to be within β times the largest box-centre spread in the video (β = 0.7 for SoccerNet, 1.0 for SportsMOT).
  - Uses an OSNet re-ID trained on SportsMOT.
- **Results on SoccerNet, oracle detections** (HOTA / AssA / IDF1):

| Base tracker | Before | With GTA |
|---|---|---|
| SORT | 65.89 / 57.15 / 68.56 | 72.73 / 69.62 / 81.24 |
| ByteTrack | 67.30 / 60.38 / 73.22 | 71.97 / 69.03 / 82.67 |
| Deep-EIoU | 79.41 / 71.55 / 78.40 | 83.11 / 78.38 / 84.66 |

  - SportsMOT gains are similar.
  - Runtime is not reported in the paper.
- **Input format:** MOT `.txt` files plus a `.pkl` of per-box embeddings. It needs no retraining.

**Other sports uses of the same pattern** [V]
- Maglo 2023: greedy minimum-distance merging with temporal-overlap and teleport constraints.
- SoccerNet 2022 2nd place: average linkage with overlap set to infinity.
- Golovkin: jersey/team-gated merges with overlap and feasibility constraints.
- KIST-GSR: split-and-merge under identity constraints.

**Interactive closed-gallery variant: Maglo, Orcesi, Pham, CVPRW 2022** (https://arxiv.org/abs/2204.04049 ; HTML https://ar5iv.labs.arxiv.org/html/2204.04049) [V]
- Tracklets are made unambiguous by splitting at IoU > 0.5 and dropping those under 10 frames.
- A user labels a few tracklets per player, with class 0 for "not tracked". A transformer identity classifier is retrained after each round.
- Association takes the highest tracklet-identity score first and accepts it only if no tracklet already assigned to that identity shares frames (exclusivity).
- Results:
  - Gains flatten after about 3.5 annotations per player.
  - About 6 annotations per player gave up to 67.9% identity recall for large boxes.
  - Recall only; **precision not reported**.
  - IDF1 is about 26 points above ByteTrack on 40-s rugby-sevens clips.

**Theory: Davidson & Ravi, PKDD 2005, "Agglomerative Hierarchical Clustering with Constraints: Theoretical and Empirical Results"** (https://link.springer.com/doi/10.1007/11564126_11) [V from search excerpts only]
- With cannot-link constraints and an unspecified number of clusters, feasibility is polynomial. But greedy agglomeration can reach **dead ends**: it stops early even though other feasible solutions exist.
- With a fixed k, cannot-link feasibility is NP-complete (by reduction from graph colouring).
- Inference: handle must-links first by transitive closure. Order merges by evidence strength so that a weak early merge cannot block strong later ones [I].

---

## 9. Benchmarks and datasets that matter for a full-match resolver

### 9.1 Time spans actually evaluated [V]

| Benchmark | Span evaluated |
|---|---|
| SoccerNet GSR / Tracking | 30-s clips (SoccerNet-Tracking also has a full half-time video in its challenge set, with hidden ground truth: https://github.com/SoccerNet/sn-tracking) |
| SportsSUSHI | windows of at most 1,024 frames |
| GTA | SoccerNet 30-s clips |
| GIF / MuPNIT | long videos of about 5 min (NBA) |
| Maglo 2022 | 40-s clips, plus 32 sampled frames from one full game |

### 9.2 SoccerTrack v2 (Scott et al., 2025)

Sources: https://atomscott.github.io/SoccerTrack-v2/ ; https://arxiv.org/abs/2508.01802 ; https://github.com/AtomScott/SoccerTrack-v2 ; HF https://huggingface.co/datasets/atomscott/soccertrack-v2 [V]

- 10 full university-level amateur matches, about 900 minutes in total.
- Fixed panoramic 4K BePro rigs.
- Per-frame GSR annotations: pitch position in metres, a track ID that is **persistent throughout the match**, role, left/right team and jersey number (null when not visible).
- Also includes ball-action-spotting labels.
- Full bounding boxes are not in the main release, per the paper. The README lists MOT annotations under the data licence, and the toolkit converts coordinates to boxes [V, partly conflicting].
- **Licences:** data **CC BY 4.0** (`LICENSE-DATA`), code **MIT**. The authors state that both permit commercial use.
- Hugging Face: gated "auto"; `usedStorage` of about 256.9 GB.
- Inference: this is the only public set found for measuring 90-minute identity precision and recall. It is also the closest public analogue to Veo-style wide footage [I].
- Player pixel heights are not stated [U].

---

## 10. Comparison table

| Resource | Long-term mechanism | Training needed | Runs on our data without training? | Max span shown | Code / licence | Weights | Fit for a precision-first offline resolver [I] |
|---|---|---|---|---|---|---|---|
| SoccerNet GSR baseline | StrongSORT + PRTReID; tracklet jersey vote (sum of confidences, no threshold); K-means team | PRTReID trained on SoccerNet | partly (re-ID on broadcast) | 30 s | GPL-3.0 (glue), MIT (TrackLab), HL3 (PRTReID) | Zenodo 396 MB, CC BY 4.0 record, SoccerNet-trained | Reference only; voting needs abstain |
| Golovkin et al. 2025 | split by jersey/team; merge same jersey+team, no overlap, feasible; then re-ID; interpolate | all models trained by authors | no code | 30 s | not released | not released | **Best recipe to copy** (ordering and constraints) |
| SportsSUSHI 2025 | hierarchical GNN over tracklets with re-ID, field-position, jersey and team edges | **yes** (GNN, re-ID fine-tune) | **no** | ≤ 1,024 frames | **none** (code not released) | none | Ideas only (field position, jersey similarity) |
| Koshkina jersey pipeline 2024 | per-tracklet jersey (outlier filter, legibility, ViTPose-H torso, PARSeq, weighted vote) | fine-tunes provided | yes (broadcast-like crops) | tracklet | **CC BY-NC 3.0** | Google Drive, NC [I] | Best accuracy; **research only** |
| PARSeq | scene-text recogniser | fine-tune advised | zero-shot 80.51% on SoccerNet via the pipeline | n/a | **Apache-2.0** | GitHub release: 95.4 MB base, 24.1 MB tiny | **Commercially clean base** |
| BoxMOT | trackers, CMC, GSI/GBRC/GTA post-processing | no | yes | n/a | **AGPL-3.0** | torchreid zoo (research-only data) | Avoid as a dependency |
| GTA (gta-link) | DBSCAN split + constrained agglomerative merge (overlap cannot-link, spatial gate) | no (re-ID only) | **yes** | 30-s clips | **MIT** | SportsMOT OSNet (link not given) | **Best code reference**; thresholds must be recalibrated |
| GIF 2026 | online assignment to a global-ID gallery, linear assignment, majority vote | ID-module training | no (gallery + trained ID module) | about 5 min | **none** | not released | Idea: roster-slot assignment |
| Maglo 2023 | per-clip triplet fine-tune (concurrent negatives) + constrained greedy merge | per clip | yes, in principle | 30 s | no code stated | n/a | Optional experiment; costly, small measured gain |
| ReMOTS 2020 | per-video retraining; thresholds from same-frame statistics; constrained centroid linkage | per video | yes | MOTS clips | [U] | n/a | **Threshold calibration idea** |

---

## 11. Recommended techniques to adapt (ranked)

All rankings are my judgement [I], based on the verified facts above.

### 1. Fragment-level jersey evidence with abstention

**What:** for each fragment:
- drop occluded or outlier frames (Gaussian on embeddings, K = 3, 3.5 σ);
- keep crops that pass a legibility gate;
- read digits from a torso or upper-body crop;
- aggregate into a per-fragment distribution over 1-99 plus "unknown".

Use Koshkina's thresholded weighted vote (0.2 / 1.0 / one- vs two-digit bias) as the starting rule, or the per-digit log-likelihood sum with temperature scaling when a probability is wanted. Only a number above a calibrated posterior, read on several separate occasions, may drive a merge.

**Why:** jersey numbers are the only cue that separates same-kit teammates across long gaps. The GSR winner merges on jersey before appearance. In the GSR ablation the jersey module is the largest remaining identity error. The outlier filter alone is worth about 2.9 points in Koshkina's ablation.

**How (licence-clean):** PARSeq (Apache-2.0) or a 2-head digit classifier on 32×32 upper-body crops (Golovkin-style), trained on your own labelled crops and SoccerTrack v2 (CC BY 4.0). The legibility classifier is a small ResNet you train yourself. Skip ViTPose-H, or use a light pose model.

**Risks:**
- tiny Veo players will give few legible reads;
- one- vs two-digit confusions (a partly hidden "17" read as "1" or "7");
- 6/9 confusions;
- the same number on the opposing team: always gate jersey matches by team;
- goalkeepers and kit changes;
- legibility F1 was only 71.7% on hockey;
- no published size threshold, so measure the read rate against player pixel height on your own footage.

### 2. Split before merge

**What:** before any merging, split fragments that are internally inconsistent: DBSCAN modes in appearance on long fragments (GTA), jersey changes, team flips, impossible jumps in metres.

**Why:** one impure fragment turns its cannot-links into false constraints and spreads wrong merges. Golovkin splits by jersey/team first. GTA's splitter is part of its gain.

**Risks:** over-splitting short or blurry fragments. DBSCAN eps is footage-dependent. Restrict splitting to long fragments, as GTA does (min_len 100).

### 3. Constrained agglomerative merging in evidence tiers, with hard cannot-links

**What:** a custom agglomeration loop that recomputes cluster-level constraints after every merge.

- **Must-links (manual):** applied first, by transitive closure.
- **Cannot-links:**
  - any temporal overlap of the merged clusters (simultaneity);
  - different team (kit cluster, not left/right side);
  - incompatible roles (goalkeeper / outfield / referee);
  - different *confident* jersey numbers;
  - the speed needed across the gap exceeds a physical limit, in pitch metres (the app is calibrated);
  - roster capacity (no more than the slots a team has on the pitch at a time);
  - manual cannot-links.
- **Merge tiers** (stop at the first tier you cannot validate):
  1. Same team + same confident jersey + feasible.
  2. Appearance + position continuity across short gaps, with a spatial gate.
  3. Appearance-only across long gaps, only if its measured precision on held-out matches meets the target. Otherwise leave the fragment unresolved.

**Why:** every sports post-processor found uses this pattern (GTA, Maglo, ReMOTS, the SoccerNet 2022 2nd place, Golovkin, KIST). It needs no training. MIT reference code exists (gta-link).

**Risks:**
- Greedy dead ends (Davidson & Ravi): order by evidence strength and allow undo or abstain.
- Published thresholds (GTA cosine 0.4, SoccerNet 2022 cut 0.15, Maglo r_max 42) were tuned for HOTA on 30-s clips with oracle detections. They do not transfer to a precision target, given your finding that links scored ≥ 0.95 were right only 54-74% of the time.

### 4. Calibrate appearance thresholds inside each match (ReMOTS idea)

**What:**
- All fragment pairs that co-occur in a frame are guaranteed different people. Collect their appearance distances per team; they include every teammate pair on the pitch at the same time.
- Stratify by crop height and time gap; SportsSUSHI shows accuracy falls with the gap.
- Set each merge threshold at a tail quantile of this empirical negative distribution, so the expected false-merge rate stays under the target.
- Combine with tier 3 above.

**Why:** label-free, per match, and aimed directly at precision rather than HOTA.

**Risks:**
- Substitutes never co-occur with the player they replace, so that look-alike pair is not covered.
- The distributions shift with zoom and blur, so stratify.
- A tail estimate from a few thousand pairs is noisy. Keep a margin.

### 5. Closed-set assignment of leftover fragments to roster slots (GIF, Maglo 2022)

**What:** once anchors exist (jersey-confirmed or coach-confirmed fragments), build per-slot galleries.
- Assign the remaining fragments by linear assignment within time windows, with exclusivity (one slot per person per frame) and per-fragment majority.
- Restrict candidates to the match roster and the fragment's team.
- Keep an "unknown/other" class (Maglo's class 0) and a reject threshold.
- Ask the coach to label the most uncertain fragments; Maglo found gains flatten after about 3.5 labels per player.

**Why:** exclusivity and a small candidate set raise precision. GIF found that linear assignment beats direct matching and that a game-restricted gallery beats a large one.

**Risks:** forced assignment without a reject option (as in GIF) creates wrong merges. Galleries built from impure anchors propagate errors. GIF's online variant scored below offline GTA in GIF's own table.

### 6. Field position as a first-class feature

**What:** metres-based gap feasibility and position continuity at fragment ends. This is already possible with the app's calibration.

**Why:** in SportsSUSHI, adding field position gave the largest single gain (85.37 to 89.22 HOTA).

**Risks:** calibration failures on wide or amateur cameras. Use the feature only when the calibration quality flag is good.

### 7. Optional experiment: label-free per-match Re-ID fine-tuning (Maglo 2023)

**What:**
- Positives from the same fragment; negatives from concurrent fragments, preferably same-team ones as hard negatives.
- Train a PyTorch copy of the embedder on the GPU, then re-embed.
- Gate the adoption of the fine-tuned model on a held-out precision check.

**Why:** it uses exactly the signals the brief lists and needs no labels.

**Risks:**
- The measured gain was small (+0.45 HOTA with oracle detections).
- The cost is high (7 min 25 s for one 30-s clip on an A100). The cost for 90 min is not published.
- It can harden the tracker's own errors (self-training drift).
- The current ONNX/CPU embedder would need a training path.
- Do it only after items 1 to 4.

---

## 12. Not recommended, and why

- **BoxMOT as a dependency, including its `gta.py` port.** It is AGPL-3.0. Use the MIT `sjc042/gta-link` as the reference, or re-implement. [V licences]
- **SportsSUSHI or SUSHI GNN as the resolver.** SportsSUSHI's code is not released and has no licence. SUSHI's GNN must be trained on ground-truth tracks. Their windows (at most about 41 s) do not address 90-minute identity. No runtime or memory figures for SportsSUSHI. [V]
- **GIF code.** No licence, partial release, an online design with no reject option, and outperformed by offline GTA on its own benchmark. [V]
- **Koshkina pipeline code or weights in a product.** CC BY-NC 3.0, SoccerNet-trained. Fine for research measurements. The ViTPose-H dependency is heavy, and its MAE pretraining is CC BY-NC 4.0. [V licences, I weight inheritance]
- **PRTReID / BPBReID.** Hippocratic License 3.0 (non-OSI, ethics clauses, same-licence derivatives). The weights are SoccerNet-trained. Its Hungarian 1:1 tracklet assignment forces matches. [V]
- **sn-gamestate code in the product.** GPL-3.0. TrackLab itself is MIT. [V]
- **Any SoccerNet-trained weights in a commercial build** until SoccerNet's terms are clarified in writing. The video is NDA-gated, and a derived dataset states no commercial use. [V, secondary; U for the NDA text]
- **DukeMTMC-trained re-ID weights.** The dataset was withdrawn in 2019. [V, secondary]
- **LLaMA-3.2-Vision for jersey reading.** Multimodal rights are withheld from EU-domiciled licensees. It is heavy, and tiny crops are its weak case. [V licence; I fit]
- **Unthresholded per-frame majority votes** (the GSR baseline rule): no abstain option, and `None` can win. [V]
- **Copying published merge thresholds.** They were tuned for HOTA on 30-s clips, mostly with oracle detections. [V settings, I judgement]

---

## 13. Things that contradict or sharpen the brief's assumptions

1. **AGPL is already in the app.** Ultralytics YOLO and Ultralytics BoT-SORT are AGPL-3.0, and Ultralytics requires an Enterprise License for closed commercial use. BoxMOT would add a second AGPL dependency, not the first. [V licences; local grep]
2. **The provenance of the generic OSNet weights matters.** If `osnet-x025.onnx` came from the torchreid/BoxMOT zoo, it was trained on research-only or withdrawn data. [U provenance, I risk]
3. **No published method shows 90-minute identity precision.** SoccerNet tasks are 30-s clips and GS-HOTA rewards recall. SoccerTrack v2 (CC BY 4.0, 10 full matches with persistent IDs) is the obvious external test set. [V]
4. **Appearance-only unreliability is expected.** Even soccer-fine-tuned FastReID matches only about 62% correctly at a 12-s gap. [V, SportsSUSHI Table 3]
5. **"Team" in GSR is a pitch side (left/right), not a kit.** A match-wide resolver should constrain by kit cluster and handle the half-time side swap itself. [V definition, I implication]
6. **Jersey reading at Veo scale is unproven.** No source gives a minimum legible crop size. Published pipelines were built on broadcast crops (SoccerNet) or 4K hockey footage. [V absence, I risk]
7. **Per-match self-supervised re-ID adaptation has published support but a small measured gain** (Maglo 2023: +0.45 HOTA with oracle detections) at high compute cost. [V]

---

## 14. Unverified items (to resolve before relying on them)

- The SoccerNet NDA text, and whether SoccerNet-derived weights may be used commercially.
- MSMT17 and CUHK03 licence terms.
- Licences of the PARSeq release weights and their training data.
- Licences of the HRNet-W32 Zenodo weights and the ViTPose weights.
- File sizes of the Koshkina pipeline weights (the Google Drive pages show none) and of the BoxMOT catalogue files.
- Runtime of the Koshkina pipeline, GTA and SportsSUSHI.
- Whether SoccerTrack v2 ships per-frame bounding boxes, and its player pixel heights.
- The training data of `public/models/osnet-x025.onnx`.

## 15. Sources (main)

- SoccerNet GSR: https://www.soccer-net.org/tasks/game-state-reconstruction ; https://arxiv.org/abs/2404.11335 ; https://github.com/SoccerNet/sn-gamestate ; https://github.com/TrackingLaboratory/tracklab ; https://zenodo.org/records/10653453 ; https://huggingface.co/datasets/SoccerNet/SN-GSR-2025 ; https://www.soccer-net.org/data ; https://github.com/SoccerNet/SoccerNet
- PRTReID: https://arxiv.org/abs/2401.09942 ; https://github.com/VlSomers/Prtreid ; https://github.com/VlSomers/bpbreid
- Challenge reports: 2023 https://arxiv.org/abs/2309.06006 ; 2024 https://arxiv.org/abs/2409.10587 ; 2025 https://arxiv.org/abs/2508.19182
- Golovkin et al.: https://arxiv.org/abs/2504.06357
- SportsSUSHI: https://arxiv.org/abs/2502.21242 ; https://github.com/mkoshkina/sports-SUSHI ; SUSHI https://arxiv.org/abs/2212.03038 , https://github.com/dvl-tum/SUSHI
- Jersey numbers: https://www.soccer-net.org/tasks/jersey-number-recognition ; https://github.com/SoccerNet/sn-jersey ; https://arxiv.org/abs/2405.13896 ; https://github.com/mkoshkina/jersey-number-pipeline ; https://github.com/baudm/parseq ; https://arxiv.org/abs/2303.11855 ; https://github.com/hudl/clip_reid ; https://arxiv.org/abs/2403.11328
- BoxMOT: https://github.com/mikel-brostrom/boxmot ; torchreid https://github.com/KaiyangZhou/deep-person-reid ; https://kaiyangzhou.github.io/deep-person-reid/MODEL_ZOO
- GIF: https://openaccess.thecvf.com/content/WACV2026/html/Wojtulewicz_Advancing_Player_Identification_and_Tracking_with_Global_ID_Fusion_GIF_WACV_2026_paper.html ; https://github.com/Wojak27/GIF
- GTA: https://arxiv.org/abs/2411.08216 ; https://github.com/sjc042/gta-link
- Adaptation and clustering: https://pmc.ncbi.nlm.nih.gov/articles/PMC10534887/ ; https://arxiv.org/abs/2204.04049 ; https://arxiv.org/abs/2007.03200 ; https://arxiv.org/abs/2211.13481 ; https://link.springer.com/doi/10.1007/11564126_11
- Datasets and licences: https://atomscott.github.io/SoccerTrack-v2/ ; https://github.com/AtomScott/SoccerTrack-v2 ; https://huggingface.co/datasets/SimulaMet/SoccerChat ; https://www.ultralytics.com/license ; https://github.com/facebookresearch/mae/blob/main/LICENSE ; https://github.com/ViTAE-Transformer/ViTPose ; https://dev.meta.ai/llama/llama3_2/use-policy
