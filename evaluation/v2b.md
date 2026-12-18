# KrediLens V2b evaluation

The V2b run continued the V2a adapter on Qwen2.5-14B-Instruct using 4-bit NF4 and rank-32 LoRA with alpha 64. One epoch ran for 323 optimizer updates with an effective batch size of eight. The NVIDIA L4 training loop took 14,746 seconds, approximately 4 hours and 6 minutes.

| Split | Issuers | Examples |
| --- | ---: | ---: |
| Train | 346 | 2,584 |
| Validation | 31 | 31 |
| Test | 28 | 28 |

Issuer and group membership stayed within a single split. V2a and V2b used the same validation and test splits. The test compared greedy model outputs with draft review topics on the same filing prompts.

| System | Matches | Schema passed | Format passed |
| --- | ---: | ---: | ---: |
| Python topic rule | 17/28 | — | — |
| V1 | 18/28 | 28/28 | 26/28 |
| V2a | 21/28 | 28/28 | 28/28 |
| V2b | 22/28 | 28/28 | 28/28 |

V2b matched three reference topics that V2a missed and missed two that V2a matched. The three most frequent reference topics account for 17 of 28 cases. The sample has no cases with a verified foreign currency position. The results describe topic agreement on this cohort. Expert assessment of the reference labels, commentary quality and relevance to credit decisions is still pending.

Mean validation loss on assistant tokens fell from **1.370934** for V2a to **1.257103** for V2b, a reduction of **8.3%** in the same runtime.

## Run provenance

- Training JSONL SHA-256 · `01f5a464ed987d0816d35be54f40c9cae3b7bddfc5cf3cb06bcfb7a2c57a70b7`
- Validation JSONL SHA-256 · `52d24e9c23837ba0bd5e2b9c6a147f668157db7fb023f879826307e717928bc1`
- Test JSONL SHA-256 · `7344242fa93a96b1686c92a47930fed980db83495e42094cd2c1b949dea972c3`
- V2b adapter archive SHA-256 · `3f5c71a8cb6ab1f7f32dff3b7958b03478af3e09124f8c9bcbfb1bcbf483c968`
