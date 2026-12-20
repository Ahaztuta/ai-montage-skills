# Video Style → Montage Skill v3 (Мета-скилл клонирования стиля монтажа)

Кроссплатформенный мета-скилл (**macOS + Windows + Linux**) для AI-агентов (Google Antigravity, Claude Code, Cursor и др.): разбирает стиль монтажа любого YouTube-ролика по кадрам и звуку и собирает готовый переносимый скилл монтажа на **HyperFrames + GSAP** с **True 4K Composite**, студийными SFX и авто-аудитом.

---

## Быстрая установка (за 1 минуту)

1. Распакуй папку `video-style-to-skill-v3` в каталог скиллов твоего агента:
   - **macOS / Linux:** `~/.agents/skills/video-style-to-skill-v3/`
   - **Windows:** `C:\Users\<ТвоёИмя>\.agents\skills\video-style-to-skill-v3\`
2. Убедись, что установлены **FFmpeg**, **Node.js 20+** и **Python 3.10+** (`pip install pillow numpy`).
   *(Не обязательно, но удобно: `pip install yt-dlp` — чтобы скармливать прямо ссылки на YouTube.)*
3. Запусти в новом чате с агентом проверку окружения или сразу пиши задачу:

### Пример первого промпта агенту
```text
Используй скилл video-style-to-skill-v3.
Сначала запусти scripts/check_env.py и проверь, всё ли установлено.
Затем разбери стиль монтажа из референса: <ссылка на YouTube или путь к MP4>
и собери отдельный готовый скилл монтажа в этом стиле.
```

---

## Что внутри архива
- `SKILL.md` — полная 5-шаговая инструкция для AI-агента
- `references/hyperframes-production-rules.md` — боевые правила True 4K Composite, GSAP и аудио
- `references/style-dna-checklist.md` — чеклист ДНК стиля + Конституция (5 красных линий) + Z-сетка
- `references/bgm-prompt-guide.md` — гайд по громкости YouTube и рабочие промпты фоновой музыки
- `scripts/check_env.py` — проверка зависимостей, GPU-кодера и свободного диска
- `scripts/extract_reference.py` — разбор референса (1 fps листы, `palette_report.json`, 5–30 fps стрипы, MP3, YouTube `--url`)
- `scripts/fetch_studio_sfx.py` — скачивание реальных студийных CC0 SFX с GitHub / jsDelivr + спектральный анти-«ШШШШ» фильтр
- `scripts/composite_4k.py` — True 4K Composite (`cut-edl` с 0 мс дрейфа → `overlay` WebM alpha → единый `H.264 High CFR`)
- `scripts/assemble_audio.py` — быстрый 48 kHz микс: голос + SFX + мультитрек-BGM + EQ-вырез под голос
- `scripts/cutout_speaker.py` и `scripts/split_master.py` — локальная вырезка спикера и нарезка на главы
- `scripts/audit_render.py` — финальный авто-аудит (decode-check + «Фото ↔ Текст» + 1-fps diff + 1:1 4K кропы)
