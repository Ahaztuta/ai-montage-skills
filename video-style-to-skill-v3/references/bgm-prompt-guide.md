# Гайд по фоновой музыке (BGM), громкости и промптам (v3)

Проверенные на практике правила подбора, генерации и сведения фоновой музыки для YouTube-роликов (AI / Tech / Продуктивность / Документалка / Лайфстайл).

---

## 1. Стандарт громкости YouTube (относительно голоса)
Нормализованный голос автора обычно находится на уровне **`-14 … -16 LUFS`**. Громкость музыки всегда считается **относительно голоса**:
- **Говорящая голова / Tech / AI / Обучение (Ali Abdaal, MKBHD, Liam Ottley):** музыка на **`-22 … -26 dB` тише голоса** (линейный множитель `~0.060` при треках `-15 dB`). Мозг не «слушает» её как отдельный слой — она создаёт дорогой воздух и темп, а голос и SFX на 100% впереди.
- **Документалка / расследование / промо (Johnny Harris, Iman Gadzhi):** музыка на **`-16 … -19 dB` тише голоса** (`~0.115`).
- **Смена стилей / демонстрационные вставки (15–30 с):** можно чуть приподнимать на `+1.5 dB` (`~0.08–0.09`), чтобы зритель чётко чувствовал смену настроения вместе со сменой визуального стиля.

---

## 2. Умная драматургия музыки (без скучного зацикливания)
1. **Смена трека каждые `2.5 – 3.5` минуты:** для 9–12-минутного ролика используй **3–4 разных трека** (Хук + Часть 1 → Основной разбор → Короткие вставки под другие стили → Светлый вдохновляющий финал).
2. **Паузы тишины (`breathing gaps`):** делай `1.5–2.0 с` полной тишины перед крупной сменой темы (например, перед тестом стилей и перед финальным пошаговым планом) — это перезагружает внимание зрителя.
3. **Mute-дропы на ударных фразах:** на главных цифрах/панчлайнах («бесплатно / 0$», «−50% времени», ироничный акцент) плавно уводи музыку в `0%` за `0.22 с` на `1.5–2.0 с`, затем возвращай.
4. **Обязательный EQ-вырез под голос на всей шине BGM:**
   ```text
   highpass=f=80,equalizer=f=1100:t=q:w=1.2:g=-4.5,equalizer=f=3200:t=q:w=1.5:g=-2.0
   ```
   Это освобождает середину (`300 Гц – 3 кГц`) для дикции и не даёт музыке спорить со студийными SFX.

---

## 3. Что реально используют топовые YouTube-каналы (ориентиры)
- **Интеллектуальный минимализм на фортепиано (Ali Abdaal, Notion/Productivity):** *Cylinder, Staffan Carlén, Nearly Native* — ровные 8-е ноты сухого/приглушённого пианино (`104–112 BPM`), дневное трезвое настроение.
- **Чистый цифровой пульс / Tech Soundbed (Liam Ottley, MKBHD, SaaS):** *Ooyy* (инструментал без барабанов), *Tape Machines*, *Peripheral*, *Craig MacArthur* — ровный 8-й синт-пульс + редкие чистые аккорды пианино + собранный бас без кача.
- **Документальный саспенс (Johnny Harris, Iman Gadzhi):** повторяющееся чёткое пианино + ровная низкая виолончель (`sustained cello`).
- **Бесплатная альтернатива (YouTube Audio Library):** *Noir Et Blanc Vie* или фильтр `Mood: Calm/Bright + Genre: Ambient/Cinematic + Instrument: Piano`.

---

## 4. Грабли и рабочие промпты для Google AI Studio (Lyria)

### Чего НИКОГДА не писать в промпт:
1. **Имена реальных композиторов / артистов / фильмов** (`Philip Glass`, `Max Richter`, `Hans Zimmer`) — блокируется фильтром авторских прав.
2. **Отрицания вроде `NO drums, NO beat, NO percussion`** — аудиомодели цепляются за сами слова `drums`/`beat` и всё равно вставляют ударные! Просто **вообще не упоминай** эти слова, перечисляй только мелодические инструменты.
3. **`marimba` + `pizzicato`** — нейросеть выдаёт звук «детского мультика».
4. **`deep warm pad` + `late-night studio vibe` + `slow`** — нейросеть выдаёт томный ночной лаунж / музыку для стриптиз-клуба.

### Проверенные шаблоны промптов (без авторских прав, без барабанов, чистый взрослый звук):

**Трек 1 — Основной Tech / AI-разбор (дневной, умный, собранный):**
```text
Clean modern tech documentary background music, daytime corporate innovation mood, crisp repeating upright piano eighth-note ostinato at 108 BPM, subtle bright clean modular synth pulse, light sustained cello harmonies in the background, dry studio production, neutral intellectual focus, steady forward momentum, minimal arrangement with open midrange space for voiceover, instrumental only.
```

**Трек 2 — Вариант чуть более «Apple Keynote / Software»:**
```text
Minimalist contemporary technology underscore, clean bright digital arpeggio at 110 BPM, crisp muted acoustic piano chords, subtle tight sub-bass motion, airy neutral Scandinavian studio atmosphere, clear daytime productivity energy, sleek modern software presentation tone, steady and focused without sudden drops, instrumental only.
```

**Трек 3 — Лайфстайл / Editorial / Pinterest (чистое дневное пианино):**
```text
Minimalist daytime solo felt piano, crisp gentle repeating melody at 96 BPM, bright clean acoustic room tone, editorial lifestyle aesthetic, honest and airy Scandinavian minimalism, simple steady rhythm, instrumental only.
```

**Трек 4 — Динамичный гиковский / 2D-мультик / манга (резвый без барабанов):**
```text
Energetic crisp retro-modern analog synthesizer arpeggio at 128 BPM, bright punchy square-wave lead melody, tight driving synth bassline, dynamic video game creator montage energy, playful sharp cyberpunk tech mood, clean dry studio sound, instrumental only.
```

**Трек 5 — Финал / Пошаговый план / Итоги (светлый и воодушевляющий):**
```text
Uplifting minimalist modern tech outro background music, bright clear acoustic piano chords with clean upward synth arpeggio at 112 BPM, warm hopeful sustained strings in the background, crisp daytime studio clarity, sense of progress and achievement, sleek software keynote finale tone, open midrange for voiceover, instrumental only.
```
