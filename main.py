import os, uuid, shutil, subprocess, tempfile
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pypdf import PdfReader, PdfWriter

app = FastAPI(title="SIFUF PDF")
app.mount("/static", StaticFiles(directory="static"), name="static")
ALLOWED = {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp", ".rtf", ".txt", ".jpg", ".jpeg", ".png", ".webp"}

@app.get("/", response_class=HTMLResponse)
def home():
    return Path("static/index.html").read_text(encoding="utf-8")

@app.post("/convert")
async def convert(file: UploadFile = File(...)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED:
        raise HTTPException(400, "صيغة الملف غير مدعومة حالياً")
    work = Path(tempfile.mkdtemp(prefix="sifuf_"))
    try:
        safe_name = "input" + suffix
        source = work / safe_name
        data = await file.read()
        if len(data) > 25 * 1024 * 1024:
            raise HTTPException(413, "حجم الملف أكبر من 25 ميغابايت")
        source.write_bytes(data)
        output = work / "output.pdf"
        if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
            with Image.open(source) as im:
                if im.mode in ("RGBA", "P"):
                    im = im.convert("RGB")
                im.save(output, "PDF", resolution=150.0)
        else:
            profile = work / "lo-profile"
            cmd = ["libreoffice", f"-env:UserInstallation=file://{profile}", "--headless", "--convert-to", "pdf", "--outdir", str(work), str(source)]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            generated = work / (source.stem + ".pdf")
            if result.returncode != 0 or not generated.exists():
                raise HTTPException(422, "تعذر تحويل الملف. تأكد أن الملف سليم وغير محمي بكلمة مرور.")
            generated.rename(output)
        return FileResponse(output, media_type="application/pdf", filename=Path(file.filename or "document").stem + ".pdf", background=None)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "انتهى وقت التحويل. جرّب ملفاً أصغر.")
    finally:
        # FileResponse streams after endpoint returns; cleanup is intentionally deferred to OS temp cleanup.
        pass

@app.post("/merge")
async def merge(files: list[UploadFile] = File(...)):
    if len(files) < 2:
        raise HTTPException(400, "اختر ملفي PDF على الأقل")
    work = Path(tempfile.mkdtemp(prefix="sifuf_merge_"))
    try:
        writer = PdfWriter()
        for f in files:
            if Path(f.filename or "").suffix.lower() != ".pdf":
                raise HTTPException(400, "أداة الدمج تقبل ملفات PDF فقط")
            p = work / (str(uuid.uuid4()) + ".pdf")
            p.write_bytes(await f.read())
            reader = PdfReader(str(p))
            for page in reader.pages:
                writer.add_page(page)
        out = work / "merged.pdf"
        with open(out, "wb") as fp:
            writer.write(fp)
        return FileResponse(out, media_type="application/pdf", filename="SIFUF-merged.pdf")
    finally:
        pass
