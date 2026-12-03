"""Publish the paired validation result into the poster as each comparison completes."""

import io
import json
import time
from pathlib import Path

import modal

app = modal.App("cmu-swebench-poster")
volume = modal.Volume.from_name("cmu-swebench-full-grpo")
image = modal.Image.debian_slim(python_version="3.12").pip_install("pypdf", "reportlab")
if modal.is_local():
    template = Path(__file__).resolve().parents[2] / "AI Agents poster - harness results.pdf"
    image = image.add_local_file(template, "/template.pdf")


def render(template, output, summary):
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.colors import HexColor
    from reportlab.pdfgen.canvas import Canvas

    writer = PdfWriter()
    base = writer.add_page(PdfReader(template).pages[0])
    overlay = io.BytesIO()
    canvas = Canvas(overlay, pagesize=(2592, 2016))

    def text(x, top, value, size=25, bold=False, color="#242424"):
        canvas.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        canvas.setFillColor(HexColor(color))
        canvas.drawString(x, 2016 - top, value)

    results = summary["results"]
    ids = summary["ids"]
    n = len(ids)
    training_batch = summary.get("training_batch")
    trained_key = "trained" if training_batch else "first_update"
    trained_label = f"After batch {training_batch}" if training_batch else "First RL update"
    text(1766, 1398, "Does the harness gain persist after RL?", 32, True)
    text(1766, 1451, f"Same {n} validation issues and seeds in each condition.", 23)
    text(1766, 1486, "Each cell counts issues resolved in one attempt.", 23)
    for x, value in [(1766, "Model"), (2054, "Starting harness"), (2298, "Joint harness")]:
        text(x, 1576, value, 24, True)
    for row, (weights, label) in enumerate([("base", "Base weights"), (trained_key, trained_label)]):
        top = 1644 + 73 * row
        text(1766, top, label)
        for x, h in [(2054, "start"), (2298, "joint")]:
            result = results.get(f"{weights}/{h}")
            if result is None:
                text(x, top, "Pending", 23, color="#686868")
                continue
            assert result["n"] == n and set(result["by_id"]) == set(ids)
            assert sum(result["by_id"].values()) == result["resolved"]
            text(x, top, f"{result['resolved']} / {n}", 30, True)
    if len(results) == 4:
        text(1766, 1822, "Joint harness gain, measured in issues resolved", 26, True, "#912B2D")
        gains = [results[f"{w}/joint"]["resolved"] - results[f"{w}/start"]["resolved"]
                 for w in ("base", trained_key)]
        gain_label = trained_label if training_batch else "After one update"
        text(1766, 1864, f"Base weights {gains[0]:+d} of {n}     |     {gain_label} {gains[1]:+d} of {n}", 24)
    text(1766, 1930, "Exploratory validation sample from the 40-task development set.", 21)
    canvas.showPage()
    canvas.save()
    overlay.seek(0)
    base.merge_page(PdfReader(overlay).pages[0])
    tmp = output.with_suffix(".tmp")
    with tmp.open("wb") as stream:
        writer.write(stream)
    tmp.replace(output)


@app.function(image=image, cpu=(0.125, 0.125), memory=(256, 256), volumes={"/runs": volume},
              timeout=120, max_containers=1, retries=1, scaledown_window=2)
def publish_later(run_name: str):
    volume.reload()
    directory = Path("/runs") / run_name
    summary = json.loads((directory / "poster-later-validation.json").read_text())
    output = directory / "poster-later-checkpoint.pdf"
    render("/template.pdf", output, summary)
    volume.commit()
    return str(output)


@app.function(image=image, cpu=(0.125, 0.125), memory=(256, 256), volumes={"/runs": volume},
              timeout=5 * 3600, max_containers=1, retries=1, scaledown_window=2)
def publish(run_name: str, finish_by: float):
    directory = Path("/runs") / run_name
    source = directory / "poster-validation.json"
    output = directory / "poster-with-rl.pdf"
    segment_end = min(time.time() + 4 * 3600, finish_by)
    previous = None
    while time.time() < segment_end:
        volume.reload()
        if source.exists():
            summary = json.loads(source.read_text())
            results = summary["results"]
            if "first_update/start" in results and results != previous:
                render("/template.pdf", output, summary)
                volume.commit()
                print(f"Published poster using {len(results)} measured conditions", flush=True)
                if len(results) == 4:
                    return str(output)
                previous = results
        time.sleep(min(180, max(0, segment_end - time.time())))
    if time.time() < finish_by:
        publish.spawn(run_name, finish_by)
