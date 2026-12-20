#!/usr/bin/env bash
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
echo "==> Настройка скилла «Нарезка» в: $SKILL_DIR"

if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  echo "ОШИБКА: не найден ffmpeg/ffprobe."
  echo "  macOS:   brew install ffmpeg"
  echo "  Ubuntu:  sudo apt install ffmpeg"
  echo "  Windows: winget install Gyan.FFmpeg"
  exit 1
fi

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "ОШИБКА: не найден python3. Установите Python 3.10+."
  exit 1
fi

if [ ! -d "$SKILL_DIR/.venv" ]; then
  echo "==> Создаю виртуальное окружение .venv..."
  "$PYTHON_BIN" -m venv "$SKILL_DIR/.venv"
fi

echo "==> Устанавливаю зависимости (faster-whisper, numpy)..."
"$SKILL_DIR/.venv/bin/pip" install --upgrade pip >/dev/null
"$SKILL_DIR/.venv/bin/pip" install -r "$SKILL_DIR/requirements.txt"

echo "==> Готово! Python для запуска скриптов: $SKILL_DIR/.venv/bin/python"
