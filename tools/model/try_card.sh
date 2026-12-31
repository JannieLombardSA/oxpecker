#!/bin/bash
# Starts the engine in several ways on an imitated graphics card.
M=/tmp/models/gemma-4-E2B-it-Q4_K_M.gguf
export GGML_VK_VISIBLE_DEVICES=0
llama-server --list-devices 2>&1 | tail -5
try() {
  echo "=== $1"; shift
  llama-server --model $M --host 127.0.0.1 --port 9123 --ctx-size 4096 --parallel 1 \
    --ubatch-size 256 --reasoning off --no-webui --offline "$@" > log.txt 2>&1 &
  P=$!
  for i in $(seq 150); do
    curl -sf http://127.0.0.1:9123/health > /dev/null && break
    kill -0 $P 2> /dev/null || break
    sleep 1
  done
  if kill -0 $P 2> /dev/null; then
    echo "STARTED"
    timeout 400 curl -s http://127.0.0.1:9123/v1/chat/completions -H "Content-Type: application/json" \
      -d '{"messages":[{"role":"user","content":"What is mopane veld? One sentence."}],"max_tokens":40,"temperature":0}' | head -c 1500
    echo
  else echo "CRASHED"; fi
  grep -E "ASSERT|buffer size|offloaded|projected|model size|splits|error" log.txt | cut -c1-200 | head -20
  kill $P 2> /dev/null; wait $P 2> /dev/null; sleep 2
}
try "cpu only" --gpu-layers 0 --fit off
try "whole" --gpu-layers 99 --fit off
try "part, 20 layers" --gpu-layers 20 --fit off
try "all but one" --gpu-layers 35 --fit off
try "whole, layer words on the processor" --gpu-layers 99 --fit off --override-tensor "per_layer_token_embd=CPU"
try "whole, words not kept on the card" --gpu-layers 99 --fit off --no-kv-offload
try "5 layers" --gpu-layers 5 --fit off
try "no card at all" --device none
