"""Gera as imagens de demonstração do README (docs/*.png e docs/demo.gif).

Pré-requisitos (gratuitos):
    pip install -r requirements-dev.txt        # playwright + Pillow
    servidor rodando: uvicorn app.main:app --port 8000   (dentro de backend/)

Uso:
    python scripts/capture_demo.py [--base http://localhost:8000] [--browser msedge|chrome|chromium]

Usa o Edge/Chrome já instalado (channel) — não precisa baixar navegador.
Se preferir o Chromium do Playwright: `playwright install chromium` e --browser chromium.
"""
from __future__ import annotations

import argparse
import base64
import io
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
VIEWPORT = {"width": 1440, "height": 900}
GIF_WIDTH = 960

READY = """() => typeof state !== 'undefined' && state.routes && typeof hiResLoaded !== 'undefined'
           && hiResLoaded && typeof mapTexture !== 'undefined' && mapTexture
           && world.polygonsData().length > 0"""


def open_app(page: Page, base: str, query: str) -> None:
    page.goto(f"{base}/{query}")
    page.wait_for_function(READY, timeout=60_000)
    page.wait_for_timeout(2500)  # textura enviada à GPU + animação de entrada


def shot(page: Page, name: str) -> None:
    path = DOCS / name
    page.screenshot(path=str(path))
    print("  ", path.relative_to(ROOT))


def wait_detail(page: Page) -> None:
    page.wait_for_selector(".opt", timeout=20_000)
    page.wait_for_timeout(1700)  # voo da câmera


def screenshots(page: Page, base: str) -> None:
    print("Screenshots:")
    open_app(page, base, "?origin=GRU")
    page.evaluate("() => { stopSpin(); world.pointOfView({ lat: -2, lng: -38, altitude: 2.25 }, 0); }")
    page.wait_for_timeout(900)
    shot(page, "overview.png")

    open_app(page, base, "?origin=GRU&dest=LIS")
    wait_detail(page)
    page.click('.opt[data-i="0"]')
    page.wait_for_timeout(1800)
    shot(page, "route.png")

    open_app(page, base, "?origin=JFK&dest=NRT")
    wait_detail(page)
    page.click('.opt[data-i="1"]')
    page.wait_for_timeout(1800)
    shot(page, "route-jfk-nrt.png")


class Recorder:
    """Captura quadros via CDP screencast (bem mais fluido que screenshots em série)."""

    def __init__(self, page: Page):
        self.cdp = page.context.new_cdp_session(page)
        self.frames: list[tuple[Image.Image, float]] = []
        self.stopped = False
        self.cdp.on("Page.screencastFrame", self._on_frame)

    def _on_frame(self, ev) -> None:
        if self.stopped:
            return
        try:
            self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
        except Exception:  # sessão encerrada entre um quadro e outro
            return
        img = Image.open(io.BytesIO(base64.b64decode(ev["data"]))).convert("L")  # o app é monocromático
        h = round(img.height * GIF_WIDTH / img.width)
        self.frames.append((img.resize((GIF_WIDTH, h), Image.LANCZOS), ev["metadata"]["timestamp"]))

    def start(self) -> None:
        self.cdp.send("Page.startScreencast", {"format": "png", "everyNthFrame": 1,
                                               "maxWidth": VIEWPORT["width"], "maxHeight": VIEWPORT["height"]})

    def stop(self) -> None:
        self.stopped = True
        self.cdp.send("Page.stopScreencast")
        self.cdp.detach()


def gif(page: Page, base: str, fps: int = 15) -> None:
    print("GIF:")
    open_app(page, base, "?origin=GRU")
    rec = Recorder(page)
    rec.start()
    page.wait_for_timeout(2500)                                 # globo girando
    page.evaluate("() => selectDest('LIS')")
    page.wait_for_timeout(3000)                                 # voo até a rota + painel
    page.click('.opt[data-i="1"]')
    page.wait_for_timeout(2200)                                 # rota de uma companhia
    page.evaluate("() => { closeDetail(); setOrigin({ type: 'airport', code: 'NRT' }); }")
    page.wait_for_timeout(3000)                                 # troca de origem
    page.evaluate("() => selectDest('SYD')")
    page.wait_for_timeout(3200)
    rec.stop()

    # reamostra em fps fixo (o screencast só emite quadros quando a tela muda)
    frames = rec.frames
    t0, t_end = frames[0][1], frames[-1][1]
    images, i, t = [], 0, t0
    while t <= t_end:
        while i + 1 < len(frames) and frames[i + 1][1] <= t:
            i += 1
        images.append(frames[i][0])
        t += 1 / fps
    durations = [round(1000 / fps)] * len(images)
    durations[-1] = 1500  # segura o último quadro
    out = DOCS / "demo.gif"
    images[0].save(out, save_all=True, append_images=images[1:], duration=durations, loop=0, optimize=True)
    print(f"   {out.relative_to(ROOT)}  ({len(frames)} quadros capturados -> {len(images)} a {fps} fps, "
          f"{out.stat().st_size / 1e6:.1f} MB)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--browser", default="msedge", choices=["msedge", "chrome", "chromium"])
    args = ap.parse_args()
    DOCS.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel=None if args.browser == "chromium" else args.browser,
            headless=True,
            args=["--ignore-gpu-blocklist", "--enable-gpu-rasterization"],
        )
        page = browser.new_page(viewport=VIEWPORT, device_scale_factor=1)
        screenshots(page, args.base)
        gif(page, args.base)
        browser.close()


if __name__ == "__main__":
    main()
