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
| 🤗 **Прямой Hugging Face** | Загрузка и локальный запуск официальных моделей `Qwen/*` через `transformers` + `huggingface_hub` |
| 🎨 **Дизайн Claude Code** | Маскот, шапка с моделью и путём, рамка ввода и живая строка статуса |
| 🔀 **Режимы работы** | Переключение `auto` / `ask` / `plan` по `Shift+Tab` |
| 🔧 **Выполнение команд** | Кроссплатформенный запуск команд в терминале (`run_command`) |
| 📄 **Чтение файлов** | Умное чтение кода и конфигов с автоопределением кодировки (`read_file`) |
| ✍️ **Запись и правка** | Создание и точечное редактирование файлов (`write_file`, `edit_file`) |
| 🔍 **Поиск и навигация** | Поиск по ключевым словам и просмотр директорий (`search_content`, `list_directory`) |
| 🐙 **GitHub** | Подключение репозитория (`/github owner/repo`) и пуш коммитов от лица Claude (`/push`) |

---

## 🖥️ Превью интерфейса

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

---

## 🔬 Стек технологий

- **Язык**: Python 3.10+
- **Инференс и модели**: `torch`, `transformers`, `huggingface_hub`, `accelerate` (официальные `Qwen/*`)
- **UI**: ANSI / Truecolor терминальный интерфейс в стиле Claude Code

### Особенности

- ✅ **Независим от Ollama** — работает напрямую с официальными весами Qwen с Hugging Face
- ✅ **Нативный Tool Calling** — разбор `<tool_call>` блоков прямо из ответа модели
- ✅ **Потоковый диалог** — вывод ответа токенами в реальном времени (`TextIteratorStreamer`)
- ✅ **Анимация размышления Claude Code** — пульсирующая звёздочка (`· ✢ ✳ ∗ ✻ ✽`), случайные фразы и бегущий градиент оранжевый → белый
- ✅ **Слэш-команды** — `/help`, `/model`, `/device`, `/mode`, `/github`, `/push`, `/status`, `/clear`, `/save`, `/changelog`, `/exit`

---

## 📄 Лицензия

Проект распространяется под лицензией [MIT License](LICENSE).

---

<div align="center">

**Сделано с ❤️ автором nvmook**

Если проект оказался полезным, поставьте ему ⭐ Star!

</div>
