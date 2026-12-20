# <div align="left" style="display: flex; align-items: center; line-height: 1.2;"> <img src="./141221163.png" width="32" height="32" style="margin-right: 15px;"> <span style="font-size: 32px; font-weight: bold;">QwenCLI — локальный AI-агент в стиле Claude Code</span> </div>
<div align="center">

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-blue?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)
![Version](https://img.shields.io/badge/Version-v1.5.0-orange?style=flat-square)

**Локальный запуск Qwen в стиле Claude Code | Умный помощник прямо в командной строке**

</div>

---

## 📖 О проекте

**QwenCLI** — это инструмент командной строки с локальным запуском моделей Qwen в стиле **Claude Code**. Через диалог на естественном языке он помогает писать и редактировать код, выполнять системные команды, работать с файлами и искать по проекту — полностью локально, без привязки к облачным сервисам и без внешних зависимостей.

---

## ✨ Основные возможности

| Возможность | Описание |
|------|------|
| 🎨 **Дизайн Claude Code** | Маскот, шапка с моделью и путём, рамка ввода и живая строка статуса |
| 🔀 **Режимы работы** | Переключение `auto` / `ask` / `plan` по `Shift+Tab` |
| 🔧 **Выполнение команд** | Кроссплатформенный запуск команд в терминале (`run_command`) |
| 📄 **Чтение файлов** | Умное чтение кода и конфигов с автоопределением кодировки (`read_file`) |
| ✍️ **Запись и правка** | Создание и точечное редактирование файлов (`write_file`, `edit_file`) |
| 🔍 **Поиск и навигация** | Поиск по ключевым словам и просмотр директорий (`search_content`, `list_directory`) |

---

## 🖥️ Превью интерфейса

```
 ▐▛███▜▌   QwenCLI v1.5.0
▝▜█████▛▘  qwen2.5-coder:latest · Local Qwen
  ▘▘ ▝▝    C:\Users\User

  Updated: 6 tools, local streaming, auto/ask/plan modes
  /changelog for details · /help for commands

────────────────────────────────────────────────────────────────────────────
> 
────────────────────────────────────────────────────────────────────────────
 ▸▸ auto mode on (shift+tab to cycle)                    Offline · run /model
```

---

## 🔬 Стек технологий

- **Язык**: Python 3.10+ (только стандартная библиотека, без `pip`-зависимостей)
- **AI-модель**: локальный Qwen (Ollama, LM Studio, vLLM, llama.cpp и др. OpenAI-совместимые серверы)
- **UI**: ANSI / Truecolor терминальный интерфейс в стиле Claude Code

### Особенности

- ✅ **Локальный запуск** — приватная работа без отправки данных в облако
- ✅ **Без зависимостей** — запускается через `python -m qwencli` или `python qwencli.py`
- ✅ **Потоковый диалог** — вывод ответа токенами в реальном времени
- ✅ **Вызов инструментов (Tool Calling)** — 6 встроенных инструментов
- ✅ **Слэш-команды** — `/help`, `/model`, `/endpoint`, `/mode`, `/github`, `/push`, `/status`, `/clear`, `/save`, `/changelog`, `/exit`
- ✅ **GitHub** — подключение репозитория (`/github owner/repo`) и пуш коммитов от лица Claude (`/push`)

---

## 📄 Лицензия

Проект распространяется под лицензией [MIT License](LICENSE).

---

<div align="center">

**Сделано с ❤️ автором nvmook**

Если проект оказался полезным, поставьте ему ⭐ Star!

</div>
