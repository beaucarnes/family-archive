# Family Archive — Shared Multi-Family Web App

A static, bilingual-capable family archive viewer (Tree, Facts, Artifacts, Timeline, Places, Stories, People) with **completely isolated per-family data** stored in Firebase Storage.

This repository contains **only the shared web interface and local sync tools — zero family data or credentials**.

## Quick Start (for a Family Maintainer or AI Agent)

### 1. Clone this repo
```bash
git clone https://github.com/beaucarnes/family-archive.git
cd family-archive
```

### 2. Add your `.env` credentials
Copy `.env.example` to `.env` and paste the 3 values you were given:
```env
FAMILY_SLUG=yourname
FAMILY_EMAIL=yourname@family.carnes.cc
FAMILY_PASSWORD=your-password
```

### 3. Pull your family’s data locally
```bash
python3 sync_family.py pull
```
This downloads your family’s `config.json`, `family.sqlite`, and `Archive/*.jpg` into `public/families/<yourname>/` (which is gitignored so your private data is never committed).

### 4. Run locally to preview & test
```bash
python3 serve_local.py
```
Open **`http://localhost:8765/<yourname>`** in your browser.

### 5. Edit your data & push live
Whenever you (or your AI agent) update `public/families/<yourname>/family.sqlite`, `config.json`, or `Archive/*.jpg`:
```bash
python3 sync_family.py push
```
Your changes go live immediately at **`https://family.carnes.cc/<yourname>`**.

> **Security:** Server-side Firebase Storage rules cryptographically enforce that your credentials can **only** write to `families/<yourname>/**`. Attempts to write to any other family return `403 Forbidden`.
