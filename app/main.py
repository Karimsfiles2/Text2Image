import base64
import os
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path
from io import BytesIO

import requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)
DB = ROOT / "text2image.sqlite3"
API_URL = "https://www.grexlabs.in/api/v1/images/generations"
MODEL = os.getenv("IMAGE_MODEL", "auto")

app = FastAPI(title="Text2Image Lab", version="1.1.0")
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("""
        CREATE TABLE IF NOT EXISTS generations (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, prompt TEXT NOT NULL,
            negative_prompt TEXT, steps INTEGER NOT NULL, guidance REAL NOT NULL,
            width INTEGER NOT NULL, height INTEGER NOT NULL, seed INTEGER,
            model TEXT NOT NULL, image_path TEXT NOT NULL, elapsed_seconds REAL NOT NULL
        )
    """)
    con.commit()
    return con


class GenerateRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=1000)
    width: int = Field(default=768, ge=256, le=2048)
    height: int = Field(default=768, ge=256, le=2048)


@app.get("/")
def home():
    return FileResponse(ROOT / "app" / "static" / "index.html")


@app.get("/api/health")
def health():
    return {"status": "ok", "provider": "GrexLabs", "model": MODEL, "authentication_required": False}


@app.post("/api/generate")
def generate(req: GenerateRequest):
    payload = {
        "prompt": req.prompt,
        "n": 1,
        "size": f"{req.width}x{req.height}",
        "model": MODEL,
        "response_format": "b64_json",
    }
    start = time.perf_counter()
    try:
        response = requests.post(API_URL, json=payload, timeout=180)
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "60")
            raise HTTPException(429, f"Превышен лимит запросов публичного API. Попробуйте снова через {retry_after} сек.")
        response.raise_for_status()
        data = response.json()
        if data.get("error"):
            raise RuntimeError(str(data["error"]))

        # OpenAI-compatible response: data[0].b64_json; URL response is also supported.
        image_items = data.get("data") or []
        image_item = image_items[0] if image_items else data
        image_bytes = None
        if image_item.get("b64_json"):
            image_bytes = base64.b64decode(image_item["b64_json"])
        elif image_item.get("url"):
            image_response = requests.get(image_item["url"], timeout=120)
            image_response.raise_for_status()
            image_bytes = image_response.content
        elif data.get("proxy_url"):
            image_response = requests.get(data["proxy_url"], timeout=120)
            image_response.raise_for_status()
            image_bytes = image_response.content
        if not image_bytes:
            raise RuntimeError("API вернул успешный ответ, но в нём не найдено изображение.")

        elapsed = round(time.perf_counter() - start, 3)
        gen_id = uuid.uuid4().hex[:12]
        path = OUT / f"{gen_id}.png"
        with Image.open(BytesIO(image_bytes)) as generated_image:
            generated_image.convert("RGB").save(path, format="PNG")
        created = datetime.now().isoformat(timespec="seconds")
        con = db()
        con.execute("""INSERT INTO generations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (gen_id, created, req.prompt, "", 0, 0.0, req.width, req.height,
             None, f"GrexLabs/{MODEL}", str(path.relative_to(ROOT)), elapsed))
        con.commit()
        con.close()
        return {"id": gen_id, "image_url": f"/api/images/{gen_id}", "elapsed_seconds": elapsed,
                "model": f"GrexLabs/{MODEL}", "created_at": created}
    except HTTPException:
        raise
    except requests.Timeout:
        raise HTTPException(504, "Публичный сервис не ответил за отведённое время. Попробуйте ещё раз позже.")
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else 502
        detail = "Публичный сервис генерации временно недоступен. Попробуйте позже."
        if e.response is not None:
            try:
                detail = e.response.json().get("error") or detail
            except Exception:
                pass
        raise HTTPException(502 if status < 500 else status, f"Ошибка GrexLabs API ({status}): {str(detail)[:350]}")
    except Exception as e:
        raise HTTPException(502, f"Ошибка сервиса генерации: {str(e)[:400]}")


@app.get("/api/images/{gen_id}")
def get_image(gen_id: str):
    con = db()
    row = con.execute("SELECT image_path FROM generations WHERE id=?", (gen_id,)).fetchone()
    con.close()
    if not row:
        raise HTTPException(404, "Изображение не найдено")
    path = ROOT / row["image_path"]
    if not path.exists():
        raise HTTPException(404, "Файл изображения отсутствует")
    return FileResponse(path, media_type="image/png")


@app.get("/api/history")
def history(limit: int = 30):
    con = db()
    rows = con.execute("""SELECT id, created_at, prompt, steps, guidance, width, height,
                          seed, model, elapsed_seconds FROM generations
                          ORDER BY created_at DESC LIMIT ?""", (min(max(limit, 1), 100),)).fetchall()
    con.close()
    return [dict(r) | {"image_url": f"/api/images/{r['id']}"} for r in rows]
