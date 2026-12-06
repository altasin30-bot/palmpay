#!/usr/bin/env bash
set -e
cd client
npm ci
npm run build
cd ../server
pip install -r requirements.txt

# Download the trained palm model (GitHub Release asset). If it is missing the site uses the baseline.
MODEL_URL="${PALM_MODEL_URL:-https://github.com/altasin30-bot/palmpay/releases/download/model-v1/palm_embed.onnx}"
mkdir -p models
if curl -fL --retry 3 -o models/palm_embed.onnx "$MODEL_URL"; then
  echo "Palm model downloaded."
else
  rm -f models/palm_embed.onnx
  echo "Palm model not found: using the baseline."
fi
