\# Parallax



\### See What the Machine Reads.



\*\*Parallax is a local-first PDF inspection tool that examines extracted text, rendering behaviour, page geometry, and visual visibility to surface potentially suspicious content hidden within PDF documents.\*\*



A PDF can look completely normal to a human reader while exposing additional text or content to software that extracts and processes it. Parallax aims to make those differences easier to investigate through measurable observations and supporting evidence.



\## The Problem



PDFs are not simply images of documents. They can contain text objects, invisible rendering layers, images, clipping paths, transparency, and other structures that influence what software extracts or displays.



This creates an inspection challenge:



\- Text can exist in a document without being visibly rendered.

\- Very small or low-contrast text can be difficult to notice.

\- Text can be covered by later-painted shapes or images.

\- Extractable text can extend beyond visible page boundaries.

\- Unicode characters can alter extracted text without being obvious to a reader.

\- Invisible searchable text layers can be legitimate OCR or accessibility content, but still deserve contextual inspection.



Parallax investigates these conditions without automatically assuming malicious intent.



\## What Parallax Inspects



| Inspection area | What it examines |

|---|---|

| Invisible text | PDF text rendering behaviour and opacity |

| Low-contrast text | Estimated text-to-background contrast |

| Tiny text | Text below a configurable size threshold |

| White text | Text using white font colour |

| Covered text | Potential overlap with later-painted graphics or images |

| Off-page text | Character geometry outside page boundaries |

| Unicode anomalies | Selected zero-width Unicode characters and replacement characters |

| Page structure | Text spans, drawings, images, paint order, and selected Form XObject metadata |



Findings are reported as observations with supporting evidence, severity, interpretation, and limitations.



\## Design Principles



\*\*Evidence before conclusions\*\*



Parallax reports measurable properties and their supporting evidence rather than automatically declaring a document malicious.



\*\*Local-first inspection\*\*



The current implementation processes PDF files locally using PyMuPDF and local rendering. It does not require an LLM, cloud analysis service, or user account.



\*\*Context matters\*\*



Invisible text is not automatically malicious. OCR and accessibility workflows can legitimately use non-visible text layers.



\*\*Transparent limitations\*\*



A finding is an indication that something deserves review, not proof of malicious intent. A report without findings does not certify a PDF as safe.



\## How It Works



The inspection pipeline combines several sources of PDF information:



1\. \*\*Text extraction:\*\* Extracts text spans, character information, font properties, and geometry.

2\. \*\*Rendering analysis:\*\* Examines text rendering traces, opacity, and paint behaviour.

3\. \*\*Page inspection:\*\* Collects page dimensions, drawings, images, and selected structural information.

4\. \*\*Visibility estimation:\*\* Renders pages locally and estimates text contrast using sampled pixel information.

5\. \*\*Observation generation:\*\* Applies analysis rules to identify potentially suspicious conditions.

6\. \*\*Evidence reporting:\*\* Produces a structured JSON report containing observations and supporting measurements.



\## Installation



\### Requirements



\- Python 3.11 or later

\- pip



\### Clone the repository



```bash

git clone <YOUR\_GITHUB\_REPOSITORY\_URL>

cd Parallax

```



\### Create a virtual environment



Windows PowerShell:



```powershell

python -m venv .venv

.\\.venv\\Scripts\\Activate.ps1

```



\### Install



```powershell

python -m pip install -e ".\[dev]"

```



\## Usage



\### Inspect a PDF



```powershell

python -m parallax document.pdf

```



\### Pretty-print the JSON report



```powershell

python -m parallax document.pdf --pretty

```



\### Save the report



```powershell

python -m parallax document.pdf --output report.json

```



\### Display the version



```powershell

python -m parallax --version

```



\### Command-line options



| Option | Description |

|---|---|

| `input` | PDF file to inspect |

| `--output PATH` | Write the JSON report to a file |

| `--pretty` | Format JSON with indentation |

| `--version` | Display the application version |

| `--help` | Display command-line help |



\## Python API



Parallax also exposes a Python API:



```python

from parallax import AnalysisOptions, inspect\_pdf



options = AnalysisOptions(

&#x20;   small\_text\_threshold=3.0,

&#x20;   contrast\_threshold=3.0,

)



result = inspect\_pdf(

&#x20;   "document.pdf",

&#x20;   options=options,

)



report = result.to\_dict()



print(report)

```



The analysis options allow configuration of thresholds and rendering limits. The command-line interface currently uses its default analysis options.



\## Controlled Test Fixtures



Parallax includes 13 generated PDF fixtures under `fixtures/generated/`, accompanied by a manifest describing their expected properties.



The fixtures cover:



\- Clean visible text

\- White-on-white text

\- Tiny text

\- Text covered by an opaque rectangle

\- Text beyond page boundaries

\- Invisible text rendering mode

\- Zero-width Unicode characters

\- Text covered by an opaque image

\- Invisible searchable OCR-style text layers

\- Soft-mask transparency

\- Rectangular clipping paths

\- Curved clipping paths

\- Form XObject bounding-box clipping



These fixtures provide controlled inputs for validating inspection behaviour. They are not a substitute for testing against a representative collection of real-world PDFs.



\### Regenerate fixtures



```powershell

python .\\scripts\\generate\_fixtures.py

```



\## Testing and Code Quality



Run the complete test suite:



```powershell

python -m pytest -q

```



Run Ruff:



```powershell

python -m ruff check .

```



\*\*Latest local verification:\*\*



\- 72 tests passed.

\- Ruff reported no issues.



\## Project Structure



```text

Parallax/

├── docs/

│   └── cli-usage-draft.md

├── experiments/

│   └── pdfium/

├── fixtures/

│   └── generated/

│       ├── manifest.json

│       └── \*.pdf

├── parallax/

│   ├── \_\_init\_\_.py

│   ├── \_\_main\_\_.py

│   ├── analysis.py

│   ├── inspector.py

│   ├── models.py

│   ├── options.py

│   └── visibility.py

├── scripts/

│   └── generate\_fixtures.py

├── tests/

├── .gitignore

└── pyproject.toml

```



The PDFium adapter is currently experimental and is not part of the production inspection pipeline.



\## Limitations



Parallax is an inspection aid, not a security certification system.



\- Geometric overlap does not prove that text is completely obscured at the pixel level.

\- Background and contrast measurements are estimates and can be affected by complex page content.

\- White text is reported as a property; the tool does not assume that every white-text instance is invisible.

\- Selected zero-width Unicode characters are checked; this is not exhaustive Unicode anomaly detection.

\- Invisible OCR-style layers may be legitimate and require contextual review.

\- The current implementation does not provide a complete PDF specification validator.

\- Prompt-injection phrase detection is not currently implemented.

\- A clean report does not establish that a PDF is safe.



Always review findings in the context of the original document and its intended use.



\## Experimental Work



The `experiments/pdfium/` directory contains an experimental PDFium extraction adapter and associated tests.



It is kept separate from the production pipeline while extraction behaviour, coordinate normalization, and compatibility are evaluated.



\## Current Status



\*\*Version:\*\* `0.1.0`



Parallax currently provides:



\- Local PDF inspection

\- Evidence-backed observations

\- JSON command-line reporting

\- Configurable Python API analysis options

\- Controlled PDF fixtures

\- Automated tests



Future work can explore richer visual explanations, broader adversarial PDF coverage, and additional inspection techniques.



\## Licensing



A project licence has not yet been selected. Review the licensing terms of the production PDF dependencies before distributing or reusing this project. Do not assume that the repository grants reuse permissions until a licence is explicitly added.



\---



\*\*Parallax — See What the Machine Reads.\*\*

