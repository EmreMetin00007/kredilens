# KrediLens

KrediLens is a Turkish-language financial statement and credit review research project. It reads public filings from Türkiye’s Public Disclosure Platform (KAP), calculates credit ratios in Python, and uses a fine-tuned language model to draft a review comment tied to a source excerpt.

## What it does

- Checks the issuer, fiscal period, consolidation scope and reporting units before calculating ratios.
- Extracts evidence from selected notes, including debt maturities, foreign exchange risk, related parties, collateral, provisions and the auditor’s opinion.
- Prompts the model to choose an eligible review topic and write a short Turkish comment. Python links the selected topic to its excerpt and runs checks on the output before assembling the draft.

```mermaid
flowchart LR
    A["KAP statements and notes"] --> B["Python parsing and source checks"]
    B --> C["Ratios and eligible evidence"]
    C --> D["Qwen model: topic and comment"]
    C --> E["Source-linked review draft"]
    D --> E
```

## BIST 500 experiment

V2b continued training the V2a adapter on **2,584 company-period examples from 346 issuers**. The Qwen2.5-14B-Instruct base used 4-bit quantization and rank-32 LoRA. Validation covered 31 held-out issuers. All versions used the same test prompts from 28 other issuers.

| System | Reference topic matches | Match rate |
| --- | ---: | ---: |
| Python rule | 17/28 | 60.7% |
| V1 | 18/28 | 64.3% |
| V2a | 21/28 | 75.0% |
| **V2b** | **22/28** | **78.6%** |

Compared with V2a, V2b gained three matches and lost two. Validation loss fell from 1.3709 to 1.2571. The labels are draft review topics without expert approval. The experiment measures agreement on which issue to review in a small, issuer-held-out sample. See the [V2b evaluation record](evaluation/v2b.md) and the [BIST 500 methodology in Turkish](BIST500.md).

## Run the five-company pilot

Use Python 3.12. On Windows, replace `python` with `py -3.12` if needed.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p test_pilot.py -k UnitTests
python -m kredilens --fetch
python -m kredilens --check
```

The fetch command needs access to KAP and uses the filing IDs in the [pilot manifest](data/pilot.csv). Open `reports/index.html` after fetching and building the reports. See the [pilot guide in Turkish](PILOT.md) for the ratio definitions and source checks.

## Repository contents

| Path | Contents |
| --- | --- |
| [`kredilens/`](kredilens/) | Filing parsing, ratio engine, evidence checks and report generation |
| [`finetune/v2b/`](finetune/v2b/) | Colab training, checkpointing and paired evaluation scripts |
| [`evaluation/`](evaluation/) | V2b results and experiment record |
| [`tests/`](tests/) | Unit checks and integration tests |

KAP documents, generated reports, full training datasets, dataset-bearing notebooks and Colab model weights are maintained separately. The full integration suite and notebook build use these artifacts.
