#!/usr/bin/env bash
set -euo pipefail

MODEL_DIR=/home/dian/models/Qwen2.5-VL-3B-Instruct
MODEL_PARENT=/home/dian/models
IMAGE=ghcr.io/nvidia-ai-iot/vllm:0.19.0-r36.4.tegra-aarch64-cu126-22.04
NAME=vllm-qwen25vl
PORT=8000
PULL_UNIT=vllm-pull
PULL_LOG=/var/log/vllm_pull2.log

if [ "$(id -u)" -ne 0 ]; then
  echo "请用: sudo bash $0"
  exit 1
fi

# systemctl is-active returns non-zero for "activating", which is exactly the
# state of a running oneshot pull. Treat active/activating/reloading as running.
pull_active() {
  st=$(systemctl show -p ActiveState --value "$1" 2>/dev/null || true)
  case "$st" in
    active|activating|reloading) return 0 ;;
    *) return 1 ;;
  esac
}

echo "== [1/5] 模型检查 =="
if [ -f "$MODEL_DIR/config.json" ] && ls "$MODEL_DIR"/*.safetensors >/dev/null 2>&1; then
  echo "模型已存在，跳过下载: $(du -sh "$MODEL_DIR" | cut -f1)"
else
  echo "模型不完整，开始从 ModelScope 下载"
  python3 -m pip install --user -i https://pypi.tuna.tsinghua.edu.cn/simple modelscope
  python3 - <<'PY'
from modelscope import snapshot_download
snapshot_download(
    "Qwen/Qwen2.5-VL-3B-Instruct",
    local_dir="/home/dian/models/Qwen2.5-VL-3B-Instruct",
)
PY
  if [ ! -f "$MODEL_DIR/config.json" ] || ! ls "$MODEL_DIR"/*.safetensors >/dev/null 2>&1; then
    echo "模型下载不完整，退出"
    exit 1
  fi
fi

echo "== [2/5] 镜像检查 =="
if docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "vLLM 镜像已存在，跳过 pull"
else
  existing=""
  for u in $(systemctl list-units --all --plain --no-legend 'vllm-pull*' 2>/dev/null | awk '{print $1}'); do
    if pull_active "$u"; then
      existing="$u"
      break
    fi
  done

  if [ -n "$existing" ]; then
    PULL_UNIT="$existing"
    echo "已有 $PULL_UNIT 在下载，等待它完成（不会重复 pull）"
  else
    PULL_UNIT="vllm-pull-$(date +%s)"
    echo "开始拉取镜像（$PULL_UNIT）；已下载的层会被 Docker 复用"
    systemd-run --unit="$PULL_UNIT" --collect --property=Type=oneshot \
      /bin/sh -c "docker pull --platform linux/arm64 '$IMAGE' > '$PULL_LOG' 2>&1"
  fi

  ok=0
  for i in $(seq 1 120); do
    if docker image inspect "$IMAGE" >/dev/null 2>&1; then
      ok=1
      break
    fi
    if ! pull_active "$PULL_UNIT"; then
      echo "pull 服务已停止但没有生成镜像，日志："
      tail -60 "$PULL_LOG" 2>/dev/null || true
      exit 1
    fi
    echo "  等待镜像下载/解压... $((i * 15)) 秒"
    sleep 15
  done
  if [ "$ok" -ne 1 ]; then
    echo "等待超时，日志："
    tail -80 "$PULL_LOG" 2>/dev/null || true
    exit 1
  fi
fi

echo "== [3/5] 容器检查 =="
if docker ps --format '{{.Names}}' | grep -qx "$NAME"; then
  echo "容器已在运行，跳过创建"
else
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker run -d \
    --restart unless-stopped \
    --runtime nvidia \
    --network host \
    --ipc host \
    --name "$NAME" \
    -v "$MODEL_PARENT:/models:ro" \
    -e HF_HUB_OFFLINE=1 \
    -e TRANSFORMERS_OFFLINE=1 \
    "$IMAGE" /bin/bash -c "exec vllm serve /models/Qwen2.5-VL-3B-Instruct \
        --served-model-name qwen2.5-vl-3b-instruct \
        --host 127.0.0.1 --port $PORT \
        --dtype bfloat16 \
        --max-model-len 8192 \
        --gpu-memory-utilization 0.6 \
        --max-num-seqs 1 \
        --enforce-eager"
fi

echo "== [4/5] 等待 vLLM 就绪 =="
ok=0
for i in $(seq 1 72); do
  if curl -fsS "http://127.0.0.1:$PORT/v1/models" >/tmp/vllm_models.json 2>/dev/null; then
    ok=1
    break
  fi
  if [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null || echo false)" != "true" ]; then
    echo "容器已退出，日志："
    docker logs --tail 150 "$NAME" 2>&1 || true
    exit 1
  fi
  sleep 5
done
if [ "$ok" -ne 1 ]; then
  echo "vLLM 未在预期时间内就绪，日志："
  docker logs --tail 180 "$NAME" 2>&1 || true
  exit 1
fi

echo "== [5/5] 安装完成 =="
cat /tmp/vllm_models.json
echo
docker ps --filter "name=$NAME" --format '{{.Names}} | {{.Status}}'
docker images "$IMAGE" --format '{{.Repository}}:{{.Tag}} | {{.Size}}'
echo
echo "本机:   curl http://127.0.0.1:$PORT/v1/models"
echo "笔记本: curl http://192.168.3.203:$PORT/v1/models"
