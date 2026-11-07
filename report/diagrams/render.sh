#!/usr/bin/env bash
# Renders report/diagrams/{uc,arch}-*.puml to report/image/{uc,arch}/*.pdf (and .svg).
# PlantUML's own -tpdf drops Vietnamese glyphs, so it renders SVG and rsvg-convert makes the PDF.
# Usage: diagrams/render.sh [uc-overall.puml ...]   (default: all)
set -euo pipefail
cd "$(dirname "$0")/.."

docker build -q -t btl-plantuml - >/dev/null <<'EOF'
FROM plantuml/plantuml
USER root
RUN apt-get update && apt-get install -y --no-install-recommends librsvg2-bin && rm -rf /var/lib/apt/lists/*
USER appuser
EOF

files=()
for f in "$@"; do files+=("diagrams/$(basename "$f")"); done
[ ${#files[@]} -eq 0 ] && files=(diagrams/uc-*.puml diagrams/arch-*.puml)

docker run --rm -u "$(id -u):$(id -g)" -v "$PWD":/work -w /work --entrypoint sh btl-plantuml -c '
  set -e
  for f in "$@"; do
    base=$(basename "$f" .puml); kind=${base%%-*}; name=${base#*-}
    mkdir -p "image/$kind"
    java -Djava.awt.headless=true -jar /opt/plantuml.jar -charset UTF-8 -tsvg -pipe < "$f" > "image/$kind/$name.svg"
    rsvg-convert -f pdf -o "image/$kind/$name.pdf" "image/$kind/$name.svg"
    echo "image/$kind/$name.pdf"
  done' sh "${files[@]}"
