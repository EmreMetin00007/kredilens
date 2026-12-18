# KrediLens

**Evidence-linked credit review for Turkish financial statements**

KrediLens turns public KAP filings into traceable review drafts. Python verifies the filing and computes the ratios. A QLoRA-tuned Qwen model selects a review topic and writes a short Turkish comment. The final draft links that topic to the underlying statement line or footnote.

| V2b training data | Held-out test | V2b topic agreement |
| --- | --- | --- |
| **2,584** company-period examples across **346** issuers | **28** issuers, with **31** other issuers for validation | **22 / 28** matched the draft reference topic |

[Example output](#example-output) · [Evaluation](#evaluation) · [Run the pilot](#run-the-pilot) · [Türkçe özet](#türkçe-özet)

## Example output

**BMSTL · 2026/09 · Refinancing review**

| Field | Output |
| --- | --- |
| Python-calculated current ratio | 1.2578 |
| KAP source line | Kısa Vadeli Borçlanmalar |
| Source cell as reported | `365.047.221` |
| V2b comment | “Kısa vadeli borçların yenileme tarihleri ve faiz koşulları yenileme şartlarıyla birlikte doğrulanmalı.” |

This held-out example shows how the reported value, the calculated ratio and the model’s review comment travel together. [Original KAP filing #1689998](https://www.kap.org.tr/tr/Bildirim/1689998)

## Architecture

```mermaid
flowchart LR
    KAP["KAP financial statements and notes"] --> Parse["Verify issuer, period and units"]
    Parse --> Ratios["Calculate ratios in Python"]
    Parse --> Evidence["Extract eligible evidence"]
    Ratios --> Qwen["Qwen V2b selects a topic and drafts a comment"]
    Evidence --> Qwen
    Qwen --> Draft["Validate and assemble the review draft"]
    Ratios --> Draft
    Evidence --> Draft
```

- The parser checks issuer, reporting period, consolidation scope, units and statement consistency. The ratio engine computes liquidity, leverage and debt maturity measures and retains missing values when inputs are unavailable.
- Evidence extraction covers selected disclosures on borrowings and FX exposure, related parties, collateral, provisions and audit findings. The output preserves the source cell or PDF page when available.
- The model returns a topic and a comment. Python checks the response structure, verifies that the topic belongs to the eligible evidence and looks up the source excerpt. [Memo schema](data/memo.schema.json)

## Evaluation

V2b continued the V2a adapter on Qwen2.5-14B-Instruct using 4-bit NF4 and rank-32 LoRA. The Colab run completed 323 updates in about 4 hours and 6 minutes on an NVIDIA L4. V1, V2a and V2b saw identical held-out prompts. Splits were assigned by issuer and group.

| System | Topic matches | Match rate |
| --- | ---: | ---: |
| Python rule | 17 / 28 | 60.7% |
| V1 | 18 / 28 | 64.3% |
| V2a | 21 / 28 | 75.0% |
| **V2b** | **22 / 28** | **78.6%** |

V2b gained three matches and lost two compared with V2a. Mean validation loss fell from **1.3709 to 1.2571**. All 28 V2b responses passed the format checks. The 28-company benchmark measures topic agreement with draft labels. Expert assessment of the comments and evaluation against credit outcomes remain open. [Detailed evaluation and file hashes](evaluation/v2b.md)

## Run the pilot

Use Python 3.12 in a virtual environment. The five-company pilot fetches 20 public filings, builds an HTML report and validates the stored outputs. It can run on CPU.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p test_pilot.py -k UnitTests
python -m kredilens --fetch
python -m kredilens --check
```

Open `reports/index.html` after the fetch completes. The selected filers and reporting periods are listed in the [pilot manifest](data/pilot.csv). Calculation definitions and operating instructions are in the [pilot guide](PILOT.md).

## Code and artifacts

| Item | Location |
| --- | --- |
| KAP parser, ratio engine and report generation | [`kredilens/`](kredilens/) |
| QLoRA continuation, Drive checkpointing and evaluation scripts | [`finetune/v2b/`](finetune/v2b/) |
| Test code | [`tests/`](tests/) |
| V2b adapter | Private Drive archive `KrediLens_XU500_V2b_adapter_0dadb8263eba.zip` |
| Base Qwen weights | Upstream [Qwen2.5-14B-Instruct model card](https://huggingface.co/Qwen/Qwen2.5-14B-Instruct) |
| Full training inputs and generated reports | Local experiment artifacts |

The pilot commands above run from the source repository after fetching KAP inputs. Rebuilding the V2b notebook and running the full integration suite requires the archived inputs. [Dataset and split methodology](BIST500.md)

## Türkçe özet

KrediLens, KAP finansal tablolarından Python ile kredi rasyoları hesaplar. Qwen modeli doğrulanabilir konulardan birini seçip Türkçe inceleme yorumu üretir. Python yorumun dayandığı KAP satırını taslağa ekler. V2b, eğitim dışında tutulan 28 şirketin 22’sinde taslak referansla eşleşti. [BIST 500 veri ve eğitim yöntemi](BIST500.md)
