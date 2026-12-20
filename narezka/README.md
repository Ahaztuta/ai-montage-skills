# Скилл «Нарезка» (переносной пакет)

Готовый скилл для AI-агента (Antigravity / Claude Code / совместимых агентов), который превращает сырое видео говорящей головы в идеально синхронный (0 мс дрейфа) чистый мастер 720p/1080p без пауз, скрытых дублей, оговорок и кашля.

## Как установить на новый компьютер

1. **Распакуйте папку `Нарезка`** в папку глобальных скиллов (чтобы работало во всех проектах):
   - **macOS / Linux**: `~/.agents/skills/Нарезка`
   - **Windows**: `%USERPROFILE%\.agents\skills\Нарезка`
   *(или положите в `.agents/skills/Нарезка` внутри конкретного проекта).*

2. **Установите зависимости (1 раз)**:
   - Нужны `ffmpeg` (`brew install ffmpeg` / `winget install Gyan.FFmpeg`) и `Python 3.10+`.
   - Запустите:
     - **macOS / Linux**: `bash ~/.agents/skills/Нарезка/scripts/setup.sh`
     - **Windows (PowerShell)**:
       ```powershell
       python -m venv "$env:USERPROFILE\.agents\skills\Нарезка\.venv"
       & "$env:USERPROFILE\.agents\skills\Нарезка\.venv\Scripts\pip" install -r "$env:USERPROFILE\.agents\skills\Нарезка\requirements.txt"
       ```
   *(При первом запуске Whisper сам скачает модель `small` ~244 МБ и закэширует её локально.)*

3. **Как пользоваться**:
   Просто напишите агенту: *«Нарежь видео `<путь к файлу>` по скиллу Нарезка»* и (если есть) прикрепите сценарий.
