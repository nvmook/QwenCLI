# <div align="left" style="display: flex; align-items: center; line-height: 1.2;"> <img src="./141221163.png" width="32" height="32" style="margin-right: 15px;"> <span style="font-size: 32px; font-weight: bold;">QwenCLI — локальный AI-агент в стиле Claude Code</span> </div>
<div align="center">

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![HuggingFace](https://img.shields.io/badge/Hugging%20Face-Official%20Qwen-FFD21E?style=flat-square&logo=huggingface&logoColor=black)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-blue?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)
![Version](https://img.shields.io/badge/Version-v1.5.0-orange?style=flat-square)

**Локальный запуск официальных моделей Qwen напрямую с Hugging Face — без Ollama и сторонних серверов**

</div>

---

## 📖 О проекте

**QwenCLI** — это инструмент командной строки в стиле **Claude Code**, который работает напрямую с официальными моделями **Qwen** с **Hugging Face** (`Qwen/Qwen2.5-Coder-*`, `Qwen/Qwen3-*`). Никаких Ollama, LM Studio, vLLM или облачных API — модели скачиваются и запускаются локально прямо внутри QwenCLI.

---

## ✨ Основные возможности

| Возможность | Описание |
|------|------|
| 🤗 **Прямой Hugging Face** | Выбор, загрузка и локальный запуск официальных моделей `Qwen/*` через `/model` |
| 🎨 **Дизайн Claude Code** | Маскот, шапка с моделью и путём, рамка ввода, живая строка статуса |
| ✨ **Анимация размышления** | Пульсирующая звёздочка (`· ✢ ✳ ∗ ✻ ✽`), случайные фразы и бегущий градиент оранжевый → белый |
| 📋 **Выбор команд (`/`)** | Выпадающий список слэш-команд с фильтрацией, навигацией стрелками и автодополнением `Tab` |
| 🔀 **Режимы работы** | Переключение `auto` / `ask` / `plan` по `Shift+Tab` |
| 🔧 **Выполнение команд** | Кроссплатформенный запуск команд в терминале (`run_command`) |
| 📄 **Чтение файлов** | Умное чтение кода и конфигов с автоопределением кодировки (`read_file`) |
| ✍️ **Запись и правка** | Создание и точечное редактирование файлов (`write_file`, `edit_file`) |
| 🔍 **Поиск и навигация** | Поиск по ключевым словам и просмотр директорий (`search_content`, `list_directory`) |
| 🐙 **GitHub** | Подключение репозитория (`/github owner/repo`) и пуш коммитов от лица Claude (`/push`) |

---

## 🚀 Полная инструкция по установке

### ⚡ Установка одной командой (рекомендуется)

Скрипт сам скачает репозиторий, установит CLI, **автоматически определит видеокарту NVIDIA** (через `nvidia-smi`), спросит согласие и поставит нужную сборку **PyTorch (CUDA или CPU)** + `transformers`, `huggingface_hub`, `accelerate`.

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/nvmook/QwenCLI/main/install.ps1 | iex
```

**Linux / macOS:**
```bash
curl -fsSL https://raw.githubusercontent.com/nvmook/QwenCLI/main/install.sh | bash
```

Если репозиторий уже скачан — достаточно одной команды:
```powershell
python -m qwencli --setup
```
(или прямо внутри QwenCLI согласиться при первом запуске / выполнить `/setup`).

---

### Ручная установка

### Требования

- **Python 3.10+** (проверить: `python --version`)
- **Git** (для клонирования и команд `/github`, `/push`)
- **Память (RAM или VRAM)** — можно запускать даже на обычном ноутбуке:
  - `Qwen/Qwen2.5-Coder-1.5B-Instruct` — ~2–3 ГБ (подходит почти для любого ПК)
  - `Qwen/Qwen2.5-Coder-3B-Instruct` — ~4–6 ГБ (по умолчанию)
  - `Qwen/Qwen2.5-Coder-7B-Instruct` — ~8–14 ГБ
  - `Qwen/Qwen2.5-Coder-14B-Instruct` — ~16–28 ГБ
- **NVIDIA GPU (необязательно)**: установщик автоматически выбирает **PyTorch CUDA 12.8 (`cu128`)**, поддерживающий в том числе RTX 50xx (`sm_120`). Без GPU работает на CPU.

### 1. Клонирование репозитория

```powershell
git clone https://github.com/nvmook/QwenCLI.git
cd QwenCLI
```

### 2. Создание виртуального окружения (рекомендуется)

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

```bash
# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Установка зависимостей

Для работы с официальными моделями Qwen напрямую с Hugging Face установите опциональные зависимости (`torch`, `transformers`, `huggingface_hub`, `accelerate`):

```powershell
# Стандартная установка (CPU или системный PyTorch)
pip install -e ".[hf]"
```

Если у вас видеокарта **NVIDIA (CUDA)** — сначала поставьте PyTorch с поддержкой CUDA с [pytorch.org](https://pytorch.org/get-started/locally/), затем:

```powershell
pip install -e ".[hf]"
```

*(Если хотите только посмотреть интерфейс без скачивания весов — `pip install -e .` или прямой запуск без установки тоже работают.)*

### 4. Запуск QwenCLI

```powershell
python -m qwencli
```

или (если ставили через `pip install -e .`):

```powershell
qwencli
```

### 5. Выбор и загрузка модели Qwen с Hugging Face

Внутри QwenCLI введите:

```
/model
```

Появится нумерованный список официальных моделей `Qwen/*`. Введите номер модели или любой `repo_id` (например, `Qwen/Qwen2.5-Coder-3B-Instruct`) — если модели ещё нет в кэше `~/.cache/huggingface/hub`, она скачается с **одной чистой шкалой прогресса**.

Также `/model` поддерживает свои модели:
- **С диска**: `/model C:\models\my-qwen` (папка с файлами модели)
- **С localhost**: `/model http://localhost:11434` или `/model http://127.0.0.1:1234/v1/chat/completions`

Можно сразу указать при запуске:

```powershell
python -m qwencli --model Qwen/Qwen2.5-Coder-1.5B-Instruct --device auto
```

### 6. Конфигурация (необязательно)

Скопируйте шаблон и отредактируйте под себя:

```powershell
copy appsettings.example.json appsettings.json
```

```json
{
  "Model": "Qwen/Qwen2.5-Coder-3B-Instruct",
  "Device": "auto",
  "CacheDir": "",
  "MaxNewTokens": 1024,
  "Temperature": 0.2,
  "Mode": "auto",
  "GitHubRepo": "",
  "GitAuthorName": "Claude",
  "GitAuthorEmail": "noreply@anthropic.com"
}
```

Переменные окружения (имеют приоритет над `appsettings.json`):

| Переменная | Описание |
|------|------|
| `QWENCLI_MODEL` | ID модели на Hugging Face (например `Qwen/Qwen3-4B`) |
| `QWENCLI_DEVICE` | Устройство инференса: `auto`, `cpu`, `cuda`, `mps` |
| `QWENCLI_CACHE_DIR` | Своя папка для кэша весов Hugging Face |
| `QWENCLI_MODE` | Начальный режим прав: `auto`, `ask`, `plan` |
| `QWENCLI_GITHUB_REPO` | Репозиторий GitHub (`owner/repo`) |
| `QWENCLI_GIT_AUTHOR_NAME` | Имя автора коммитов (по умолчанию `Claude`) |
| `QWENCLI_GIT_AUTHOR_EMAIL` | Email автора коммитов (по умолчанию `noreply@anthropic.com`) |

### 7. Подключение к GitHub и пуш от лица Claude

```
/github owner/repo
/push описание коммита
```

*(Для пуша по HTTPS убедитесь, что настроена авторизация Git, например `gh auth login`.)*

---

## 🖥️ Превью интерфейса

### Главный экран

```
 ▐▛███▜▌   QwenCLI v1.5.0
▝▜█████▛▘  Qwen/Qwen2.5-Coder-3B-Instruct · Hugging Face Direct
  ▘▘ ▝▝    C:\Users\User

  Updated: 6 tools, direct HF Qwen, auto/ask/plan modes
  /changelog for details · /help for commands

────────────────────────────────────────────────────────────────────────────
> 
────────────────────────────────────────────────────────────────────────────
 ▸▸ auto mode on (shift+tab to cycle)           Not downloaded · run /model
```

### Меню выбора команд (при вводе `/`)

```
────────────────────────────────────────────────────────────────────────────
> /
────────────────────────────────────────────────────────────────────────────
> /changelog      View release notes
  /clear          Start a new session with empty context
  /device         Show or set inference device (auto/cpu/cuda/mps)
  /exit           Exit QwenCLI
  /github         Connect current folder to a GitHub repository
  /help           Show help and available commands
  /mode           Switch permission mode (auto/ask/plan)
  /model          Select and download official Hugging Face Qwen models
  /push           Commit all changes as Claude and push to GitHub
  /save           Save current settings to appsettings.json
  ↓ 1 more
```

---

## 🔬 Стек технологий

- **Язык**: Python 3.10+
- **Инференс и модели**: `torch`, `transformers`, `huggingface_hub`, `accelerate` (официальные `Qwen/*`)
- **UI**: ANSI / Truecolor терминальный интерфейс в стиле Claude Code

---

## 📄 Лицензия

Проект распространяется под лицензией [MIT License](LICENSE).

---

<div align="center">

**Сделано с ❤️ автором nvmook**

Если проект оказался полезным, поставьте ему ⭐ Star!

</div>
