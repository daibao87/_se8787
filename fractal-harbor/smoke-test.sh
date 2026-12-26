#!/bin/sh
# 啟動整套系統並實際畫一張圖，確認每個服務都能合作。用法：sh smoke-test.sh
set -eu
base="http://localhost:${WEB_PORT:-8080}"

docker compose up -d --build --wait --wait-timeout 180 --scale worker=2

for path in / /edge/health /api/health /stats/health /stats/workers; do
  curl -fsS -o /dev/null "$base$path" && echo "正常  $path"
done

id=$(curl -fsS -X POST "$base/api/renders" -H 'Content-Type: application/json' \
  -d '{"cx":-0.75,"cy":0,"width":2.8,"maxIter":5000}' | tr -dc '0-9')

tries=0
until curl -fsS "$base/api/renders/$id" | grep -q '"finished":true'; do
  tries=$((tries + 1))
  [ "$tries" -lt 60 ] || { echo "第 $id 張圖 60 秒內沒有畫完"; docker compose logs --tail 30; exit 1; }
  sleep 1
done

size=$(curl -fsS "$base/api/renders/$id/tiles/27" | wc -c | tr -d ' ')
[ "$size" = 9216 ] || { echo "圖塊大小不對：$size"; exit 1; }
echo "正常  第 $id 張圖由 worker 畫完"
curl -fsS "$base/stats/renders" | head -c 300
echo
