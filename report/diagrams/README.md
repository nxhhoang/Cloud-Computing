# Diagrams

PlantUML sources for the report figures. File name prefix picks the output folder:
`uc-<name>.puml` -> `../image/uc/<name>.pdf`, `arch-<name>.puml` -> `../image/arch/<name>.pdf`.
Shared styles live in `*.iuml`.

Re-render (needs Docker; builds a small `btl-plantuml` image once, runs one container):

```sh
diagrams/render.sh                    # all diagrams
diagrams/render.sh arch-erd.puml      # selected ones
```

PlantUML's native `-tpdf` drops Vietnamese glyphs, so the script renders SVG and converts
it to PDF with `rsvg-convert`. Run from WSL/bash. After use, clean up Docker and compact
the WSL virtual disk (see report README).
