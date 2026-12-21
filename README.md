# <div align="left" style="display: flex; align-items: center; line-height: 1.2;"> <img src="./141221163.png" width="32" height="32" style="margin-right: 15px;"> <span style="font-size: 32px; font-weight: bold;">QwenCLI — локальный AI-агент в стиле Claude Code</span> </div>
<div align="center">

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![HuggingFace](https://img.shields.io/badge/Hugging%20Face-Any%20Qwen%20Model-FFD21E?style=flat-square&logo=huggingface&logoColor=black)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-blue?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)
![Version](https://img.shields.io/badge/Version-v1.5.0-8A5CF6?style=flat-square)

**Локальный AI-агент в стиле Claude Code: любая модель Qwen с Hugging Face, свои модели с диска или localhost**

</div>

---

## 📖 О проекте

**QwenCLI** — это инструмент командной строки в стиле **Claude Code**. Он ищет, скачивает и запускает **любые модели с `qwen` в названии** напрямую с **Hugging Face** (от любых авторов: `Qwen/*`, `deepseek-ai/DeepSeek-R1-Distill-Qwen-*`, `unsloth/*Qwen*` и др.) без сторонних серверов, а также позволяет подключить **свою папку с моделью на диске** или **localhost-сервер**.

---

## ✨ Основные возможности

| Возможность | Описание |
|------|------|
| 🤗 **Любой Qwen через `/model`** | Поиск и загрузка любой модели `author/*qwen*` с Hugging Face (одна чистая шкала загрузки), папка с диска или `http://localhost:...` |
| ⚡ **Автоустановка и GPU** | Одна команда, автоопределение NVIDIA (`cu128`, включая RTX 50xx) и запрос согласия |
| 🎨 **Дизайн Claude Code** | Маскот, шапка, строка ввода, закрепляемая внизу экрана после первого сообщения |
| ✨ **Анимация размышления** | Пульсирующая звёздочка (`· ✢ ✶ ∗ ✻ ✽`), бегущий фиолетовый градиент и умные статусы задач |
| 📋 **Выбор команд (`/`)** | Выпадающее меню с фильтрацией, стрелками `↑`/`↓` и автодополнением по `Tab` |
| 🔀 **Режимы (`Shift+Tab` / `/mode`)** | `turbo` — авто-пуш после работы · `request` — запрос разрешений · `strict` — пуш только по `/push` |
| 🔧 **7 встроенных инструментов** | `run_command`, `read_file`, `write_file`, `edit_file`, `delete_file`, `search_content`, `list_directory` |
| 🐙 **GitHub (`QwenCLI` бот)** | Создание профиля `QwenCLI` в 1 клик (`/bot`), подключение репо (`/github`) и пуш коммитов (`/push`) |

---

## 🚀 Установка и запуск

### Требования

- **Python 3.10+** (`python --version`)
- **Git** (для клонирования и команд `/github`, `/push`)
- **Память (RAM или VRAM)** — запускается даже на обычном ноутбуке:
  - `Qwen/Qwen2.5-Coder-1.5B-Instruct` — ~2–3 ГБ
  - `Qwen/Qwen2.5-Coder-3B-Instruct` — ~4–6 ГБ *(по умолчанию)*
  - `Qwen/Qwen2.5-Coder-7B-Instruct` — ~8–14 ГБ
  - `Qwen/Qwen2.5-Coder-14B-Instruct` — ~16–28 ГБ
- **NVIDIA GPU (необязательно)**: установщик сам определяет видеокарту и ставит **PyTorch CUDA 12.8 (`cu128`)** с поддержкой RTX 20xx–50xx (`sm_120`). Без GPU используется CPU.

### Способ 1: Установка одной командой (рекомендуется)

Скрипт клонирует (или обновит) репозиторий, установит `qwencli`, определит NVIDIA GPU, спросит согласие `[Y/n]` и поставит нужный **PyTorch (CUDA 12.8 или CPU)** вместе с `transformers`, `huggingface_hub` и `accelerate`.

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/nvmook/QwenCLI/main/install.ps1 | iex
```

**Linux / macOS:**
```bash
curl -fsSL https://raw.githubusercontent.com/nvmook/QwenCLI/main/install.sh | bash
```

### Способ 2: Ручная установка

```powershell
git clone https://github.com/nvmook/QwenCLI.git
cd QwenCLI
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # Linux/macOS: source .venv/bin/activate
pip install -e .
python -m qwencli --setup
```

### Обновление уже установленной копии

```powershell
cd QwenCLI
git pull
python -m qwencli --setup
```

### Запуск

```powershell
python -m qwencli
```

*(или просто `qwencli`, если активировано виртуальное окружение / пакет установлен через `pip install -e .`)*

---

## 🧠 Выбор модели (`/model`)

Внутри QwenCLI введите `/model` — доступны все варианты:

1. **Любая модель с `qwen` на Hugging Face** — выберите из списка популярных, введите любой `author/repo` (например `deepseek-ai/DeepSeek-R1-Distill-Qwen-7B`, `unsloth/Qwen2.5-Coder-3B-Instruct`, `Qwen/Qwen3-4B`) или поисковый запрос (`/model r1 7b`, `/model coder 1.5b`). Если модели нет в кэше `~/.cache/huggingface/hub`, она скачается с **одной чистой шкалой прогресса**.
2. **Своя модель с диска** — укажите путь к папке с файлами модели:
   ```
   /model C:\models\my-qwen
   ```
3. **Свой localhost-сервер** (OpenAI-совместимый API):
   ```
   /model http://localhost:11434
   /model http://127.0.0.1:1234/v1/chat/completions
   ```

Также модель можно передать сразу при запуске:
```powershell
python -m qwencli --model Qwen/Qwen2.5-Coder-1.5B-Instruct --device auto
```

---

## ⚙️ Конфигурация (необязательно)

```powershell
copy appsettings.example.json appsettings.json
```

```json
{
  "Model": "Qwen/Qwen2.5-Coder-3B-Instruct",
  "Device": "auto",
  "CacheDir": "",
  "MaxNewTokens": 3072,
  "Temperature": 0.2,
  "Mode": "strict",
  "GitHubRepo": "",
  "GitAuthorName": "QwenCLI",
  "GitAuthorEmail": "qwencli@users.noreply.github.com"
}
```

| Переменная окружения | Описание |
|------|------|
| `QWENCLI_MODEL` | ID модели на Hugging Face, путь к папке или URL localhost |
| `QWENCLI_DEVICE` | Устройство инференса: `auto`, `cpu`, `cuda`, `mps` |
| `QWENCLI_CACHE_DIR` | Своя папка для кэша моделей Hugging Face |
| `QWENCLI_MODE` | Режим работы: `turbo`, `request`, `strict` |
| `QWENCLI_GITHUB_REPO` | Репозиторий GitHub (`owner/repo`) |
| `QWENCLI_GIT_AUTHOR_NAME` | Имя автора коммитов (по умолчанию `QwenCLI`) |
| `QWENCLI_GIT_AUTHOR_EMAIL` | Email автора коммитов (автоопределяется для `qwencli[bot]` / `QwenCLI`) |

### Подключение к GitHub и пуш от лица QwenCLI

```
/bot                   # (один раз) создать профиль QwenCLI на GitHub в 1 клик и поставить аватарку 141221163.png
/github owner/repo     # подключить или клонировать репозиторий
/push описание коммита # закоммитить и запушить от лица QwenCLI
```

*(Для пуша по HTTPS убедитесь, что настроена авторизация Git, например `gh auth login`.)*

---

## 🖥️ Превью интерфейса

### Главный экран

```
 ▐▛███▜▌   QwenCLI v1.5.0
▝▜█████▛▘  Qwen/Qwen2.5-Coder-3B-Instruct · Hugging Face Direct
  ▘▘ ▝▝    C:\Users\User

  Updated: 7 tools, HF Qwen search, turbo/request/strict modes
  /changelog for details · /help for commands

────────────────────────────────────────────────────────────────────────────
> 
────────────────────────────────────────────────────────────────────────────
 ▸▸ strict mode on (shift+tab to cycle)          Not downloaded · run /model
```

### Меню выбора команд (при вводе `/`)

```
────────────────────────────────────────────────────────────────────────────
> /
────────────────────────────────────────────────────────────────────────────
> /bot            Create QwenCLI GitHub bot profile (with Qwen avatar) in 1 click
  /changelog      View release notes
  /clear          Start a new session with empty context
  /device         Show or set inference device (auto/cpu/cuda/mps)
  /exit           Exit QwenCLI
  /github         Connect current folder to a GitHub repository
  /help           Show help and available commands
  /mode           Switch mode: turbo (auto-push) / request (ask) / strict (/push only)
  /model          Search, select, and download any Qwen model from Hugging Face
  /push           Commit all changes as QwenCLI and push to GitHub
  ↓ 3 more
```

---

## 🔬 Стек технологий

- **Язык**: Python 3.10+
- **Инференс и модели**: `torch` (`cu128` / CPU), `transformers`, `huggingface_hub`, `accelerate`
- **UI**: ANSI / Truecolor терминальный интерфейс в стиле Claude Code

---

## 📄 Лицензия

Проект распространяется под лицензией [MIT License](LICENSE).

---

<div align="center">

**Сделано с ❤️ автором nvmook**

Если проект оказался полезным, поставьте ему ⭐ Star!

</div>
