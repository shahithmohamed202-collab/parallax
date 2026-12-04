# Parallax CLI usage draft

Inspect a PDF and print a JSON report to standard output:

```powershell
python -m parallax sample.pdf
```

Write the report to a file, or format output for easier reading:

```powershell
python -m parallax sample.pdf --output report.json
python -m parallax sample.pdf --pretty
```

Show the installed application version:

```powershell
python -m parallax --version
```

Parallax reports measured observations and their evidence. A report with no
observations is not a certification that the PDF is safe.
