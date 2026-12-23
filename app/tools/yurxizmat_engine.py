from __future__ import annotations

import asyncio
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup
from docx import Document as DocxDocument

from app.config import get_settings

YURXIZMAT_BASE = "https://yurxizmat.uz"
YurxizmatLang = Literal["ru", "uz", "oz"]

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept-Language": "ru,uz;q=0.9,en;q=0.8",
}


def _safe_slug(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9а-яА-ЯёЁўқғҳЎҚҒҲ_-]+", "_", text).strip("_")
    return cleaned[:45] or "document"


def _normalize_lang(lang: str) -> YurxizmatLang:
    """Normalize language code to yurxizmat.uz URL prefixes.
    Note: on yurxizmat.uz, 'oz' = Uzbek Latin (O'zb), 'uz' = Uzbek Cyrillic (Ўзб), 'ru' = Russian.
    """
    l = (lang or "ru").lower().strip()
    if l in ("oz", "uz-latn", "uzbek", "latin", "o'zb"):
        return "oz"
    if l in ("uz", "uz-cyrl", "cyrillic", "кирилл", "ўзб"):
        return "uz"
    return "ru"


async def search_yurxizmat(query: str, lang: str = "ru", limit: int = 10) -> dict[str, Any]:
    """Search official Ministry of Justice documents on yurxizmat.uz."""
    norm_lang = _normalize_lang(lang)
    url = f"{YURXIZMAT_BASE}/{norm_lang}/search"

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=_HEADERS) as client:
        resp = await client.get(url, params={"s[name]": query.strip()})
        resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    results: list[dict[str, Any]] = []
    seen: set[int] = set()

    for a in soup.select(f'a[href*="/{norm_lang}/document/"]'):
        href = a.get("href", "")
        m = re.search(rf"/{norm_lang}/document/(\d+)$", href)
        if not m:
            continue
        doc_id = int(m.group(1))
        if doc_id in seen:
            continue
        title = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).strip()
        if len(title) < 4:
            continue
        seen.add(doc_id)
        results.append(
            {
                "doc_id": doc_id,
                "lang": norm_lang,
                "title": title,
                "url": f"{YURXIZMAT_BASE}/{norm_lang}/document/{doc_id}",
            }
        )
        if len(results) >= limit:
            break

    return {
        "ok": True,
        "query": query,
        "lang": norm_lang,
        "count": len(results),
        "results": results,
    }


def _parse_form_from_html(html: str, doc_id: int, lang: YurxizmatLang) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")

    # Document title (<title> is most reliable on yurxizmat.uz)
    title_el = soup.title or soup.select_one("h1") or soup.select_one("h2")
    raw_title = title_el.get_text(" ", strip=True) if title_el else f"Document {doc_id}"
    title = re.split(r"Категория документа|Hujjat tavsifi|Hujjat toifasi|Ҳужжат тавсифи|Ҳужжат тоифаси", raw_title)[0].strip()

    # Available languages on this document
    avail_langs: list[str] = [lang]
    for code in ("ru", "uz", "oz"):
        if code not in avail_langs and soup.select_one(f'a[href="/{code}/document/{doc_id}"]'):
            avail_langs.append(code)

    csrf_meta = soup.select_one('meta[name="csrf-token"]')
    csrf_token = csrf_meta.get("content", "") if csrf_meta else ""

    sections: list[dict[str, Any]] = []
    all_fields: list[dict[str, Any]] = []
    radio_questions: list[dict[str, Any]] = []

    for tab in soup.select(".document-tab"):
        tid = tab.get("id", "")
        sec_id = tid.replace("tab-", "")
        nav = soup.select_one(f"#navigation-{sec_id}")
        sec_title = nav.get_text(" ", strip=True) if nav else f"Section {sec_id}"
        # Strip trailing count badge if present
        sec_title = re.sub(r"\s+\d+(?:/\d+)?$", "", sec_title).strip()

        sec_fields: list[dict[str, Any]] = []
        for li in tab.select("li"):
            li_classes = li.get("class", [])
            parent_match = next((c for c in li_classes if c.startswith("element-parent-")), "element-parent-0")
            parent_id = parent_match.replace("element-parent-", "")
            disabled_initially = "element-disabled" in li_classes

            # Check radio questions
            radios = li.select("input[type='radio']")
            if radios:
                q_id = radios[0].get("data-question") or li.get("id", "").replace("question-", "")
                q_label_el = li.select_one("p, .question-title, label")
                q_title = q_label_el.get_text(" ", strip=True) if q_label_el else f"Question {q_id}"
                opts = []
                for rd in radios:
                    rid = rd.get("id", "").replace("customRadio", "")
                    rlbl = li.select_one(f'label[for="{rd.get("id", "")}"]')
                    opts.append(
                        {
                            "radio_id": rid,
                            "value": rd.get("value", "on"),
                            "label": rlbl.get_text(" ", strip=True) if rlbl else rid,
                            "checked_by_default": rd.has_attr("checked"),
                        }
                    )
                rq = {
                    "question_id": q_id,
                    "section": sec_title,
                    "title": q_title,
                    "parent_id": parent_id,
                    "options": opts,
                }
                radio_questions.append(rq)
                continue

            # Standard input / select / textarea
            inp = li.select_one("input[id^='label-'], select[id^='label-'], textarea[id^='label-']")
            if not inp:
                continue
            fid = inp.get("id", "").replace("label-", "")
            lbl = li.select_one("label")
            hint_el = li.select_one("small, .form-text, .help-block, p")
            req = inp.get("data-required", "1") != "0"
            kind = inp.get("data-kind") or inp.name

            options: list[dict[str, str]] = []
            if inp.name == "select":
                for opt in inp.select("option"):
                    options.append({"value": opt.get("value", ""), "label": opt.get_text(strip=True)})

            # Extract surrounding words from preview (.structure-{fid}) so the agent avoids
            # duplicating hardcoded words like "месяцев", "г.", "№", or "сумов".
            surrounding = ""
            preview_span = soup.select_one(f".structure-{fid}")
            if preview_span and preview_span.parent:
                parent_txt = re.sub(r"\s+", " ", preview_span.parent.get_text(" ", strip=True))
                span_txt = re.sub(r"\s+", " ", preview_span.get_text(" ", strip=True))
                pos = parent_txt.find(span_txt)
                if pos != -1:
                    before = parent_txt[max(0, pos - 35) : pos].strip()
                    after = parent_txt[pos + len(span_txt) : pos + len(span_txt) + 35].strip()
                    surrounding = f"...{before} [FIELD] {after}..."

            field_obj = {
                "field_id": fid,
                "section": sec_title,
                "label": lbl.get_text(" ", strip=True) if lbl else f"Field {fid}",
                "hint": hint_el.get_text(" ", strip=True) if hint_el else "",
                "surrounding_text": surrounding,
                "kind": kind,  # input | date | stir | phone | select | textarea
                "required": req,
                "parent_id": parent_id,
                "initially_disabled": disabled_initially,
                "options": options,
            }
            sec_fields.append(field_obj)
            all_fields.append(field_obj)

        sections.append({"section_id": sec_id, "title": sec_title, "fields": sec_fields})

    return {
        "ok": True,
        "doc_id": doc_id,
        "lang": lang,
        "title": title,
        "url": f"{YURXIZMAT_BASE}/{lang}/document/{doc_id}",
        "available_languages": avail_langs,
        "csrf_token": csrf_token,
        "total_fields": len(all_fields),
        "sections": sections,
        "fields": all_fields,
        "radio_questions": radio_questions,
    }


async def inspect_yurxizmat_form(doc_id: int, lang: str = "ru") -> dict[str, Any]:
    """Fetch a yurxizmat.uz document page and return its complete interactive form schema."""
    norm_lang = _normalize_lang(lang)
    url = f"{YURXIZMAT_BASE}/{norm_lang}/document/{doc_id}"
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=_HEADERS) as client:
        resp = await client.get(url)
        resp.raise_for_status()
    parsed = _parse_form_from_html(resp.text, doc_id=doc_id, lang=norm_lang)
    # Don't leak CSRF token into LLM context
    parsed.pop("csrf_token", None)
    return parsed


async def build_yurxizmat_formjs_schema(
    doc_id: int,
    lang: str = "ru",
    prefilled_values: Optional[dict[str, str]] = None,
    only_missing: bool = False,
) -> dict[str, Any]:
    """Convert any live yurxizmat.uz form into a valid @bpmn-io/form-js JSON schema
    ready for erp.celion.io's Kiruvchilar (/inbox/$id -> FormView.importSchema).

    Keys follow 'f_{field_id}' for inputs and 'q_{question_id}' for radio questions,
    which generate_yurxizmat_documents() accepts directly without extra mapping.
    """
    form = await inspect_yurxizmat_form(doc_id=doc_id, lang=lang)
    prefill = {
        str(k).replace("f_", "").replace("label-", "").strip(): str(v).strip()
        for k, v in (prefilled_values or {}).items()
        if v is not None and str(v).strip() != ""
    }

    components: list[dict[str, Any]] = [
        {
            "id": "hdr_title",
            "type": "text",
            "text": f"## {form['title']}\nSource: {form['url']} (`{form['lang']}`)",
        }
    ]

    # Map section title -> radio questions in that section
    radios_by_sec: dict[str, list[dict[str, Any]]] = {}
    for rq in form.get("radio_questions", []):
        radios_by_sec.setdefault(rq["section"], []).append(rq)

    # Map radio_id -> parent question_id for Form.js conditional visibility expressions
    radio_to_q: dict[str, str] = {}
    for rq in form.get("radio_questions", []):
        qid = str(rq["question_id"])
        for opt in rq["options"]:
            radio_to_q[str(opt["radio_id"])] = qid

    for sec in form.get("sections", []):
        sec_components: list[dict[str, Any]] = []

        # Radio questions in this section
        for rq in radios_by_sec.get(sec["title"], []):
            qid = str(rq["question_id"])
            default_rid = next(
                (str(o["radio_id"]) for o in rq["options"] if o.get("checked_by_default")),
                str(rq["options"][0]["radio_id"]) if rq["options"] else "",
            )
            comp: dict[str, Any] = {
                "id": f"comp_q_{qid}",
                "type": "radio",
                "key": f"q_{qid}",
                "label": rq["title"],
                "values": [{"label": o["label"], "value": str(o["radio_id"])} for o in rq["options"]],
                "defaultValue": default_rid,
                "validate": {"required": True},
            }
            sec_components.append(comp)

        # Input / date / select fields in this section
        for fld in sec.get("fields", []):
            fid = str(fld["field_id"])
            pre_val = prefill.get(fid, "")
            if only_missing and pre_val:
                continue

            desc_parts = [p for p in (fld.get("hint", ""), fld.get("surrounding_text", "")) if p]
            desc = " | ".join(desc_parts)
            parent_id = str(fld.get("parent_id", "0"))
            conditional = None
            if parent_id != "0" and parent_id in radio_to_q:
                parent_q = radio_to_q[parent_id]
                conditional = {"hide": f'=q_{parent_q} != "{parent_id}"'}

            if fld["kind"] == "select" and fld.get("options"):
                comp = {
                    "id": f"comp_f_{fid}",
                    "type": "select",
                    "key": f"f_{fid}",
                    "label": fld["label"],
                    "values": [{"label": o["label"], "value": o["label"]} for o in fld["options"] if o["label"]],
                    "validate": {"required": bool(fld["required"])},
                }
            elif fld["kind"] == "date":
                comp = {
                    "id": f"comp_f_{fid}",
                    "type": "datetime",
                    "subtype": "date",
                    "key": f"f_{fid}",
                    "dateLabel": fld["label"],
                    "validate": {"required": bool(fld["required"])},
                }
            else:
                comp = {
                    "id": f"comp_f_{fid}",
                    "type": "textfield",
                    "key": f"f_{fid}",
                    "label": fld["label"],
                    "validate": {"required": bool(fld["required"])},
                }

            if desc:
                comp["description"] = desc
            if pre_val:
                comp["defaultValue"] = pre_val
            if conditional:
                comp["conditional"] = conditional
            sec_components.append(comp)

        if sec_components:
            components.append(
                {
                    "id": f"hdr_sec_{sec['section_id']}",
                    "type": "text",
                    "text": f"### {sec['title']}",
                }
            )
            components.extend(sec_components)

    formjs_schema = {
        "type": "default",
        "id": f"yurxizmat_{form['lang']}_{doc_id}",
        "schemaVersion": 16,
        "exporter": {"name": "celion-finance-mcp", "version": "1.0.0"},
        "components": components,
    }

    return {
        "ok": True,
        "doc_id": doc_id,
        "lang": form["lang"],
        "title": form["title"],
        "url": form["url"],
        "prefilled_count": len(prefill),
        "formjs_schema": formjs_schema,
        "submit_note": (
            "Pass formjs_schema to erp.celion.io Inbox FormView.importSchema(schema). "
            "When the user submits the form, pass the resulting form data directly to yurxizmat_generate_document(doc_id, field_values=data, lang=lang)."
        ),
    }


async def generate_yurxizmat_documents(
    doc_id: int,
    lang: str,
    field_values: dict[str, str],
    radio_choices: Optional[dict[str, str]] = None,
    formats: tuple[str, ...] = ("docx", "pdf"),
) -> dict[str, Any]:
    """Fill a yurxizmat.uz form and download the 100% exact official DOCX and/or PDF from yurxizmat.uz."""
    norm_lang = _normalize_lang(lang)
    doc_url = f"{YURXIZMAT_BASE}/{norm_lang}/document/{doc_id}"
    radio_choices = radio_choices or {}

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True, headers=_HEADERS) as client:
        # 1. GET page to acquire session cookies + CSRF token + exact form structure
        page_resp = await client.get(doc_url)
        page_resp.raise_for_status()
        schema = _parse_form_from_html(page_resp.text, doc_id=doc_id, lang=norm_lang)
        csrf_token = schema["csrf_token"]

        # Normalize keys so BOTH raw IDs ('2') AND Form.js keys ('f_2', 'q_5') work seamlessly!
        effective_radios = dict(radio_choices)
        norm_values: dict[str, str] = {}
        for k, v in field_values.items():
            if v is None:
                continue
            ks = str(k).strip()
            vs = str(v).strip()
            if ks.startswith("q_"):
                effective_radios[ks[2:]] = vs
            else:
                clean_k = ks.removeprefix("f_").removeprefix("label-")
                norm_values[clean_k] = vs

        # Track active radio IDs (default checked or overridden by caller)
        active_radio_ids: set[str] = {"0"}
        radio_payload: list[dict[str, str]] = []
        for rq in schema["radio_questions"]:
            qid = str(rq["question_id"])
            chosen_rid = str(effective_radios.get(qid, ""))
            if not chosen_rid:
                for opt in rq["options"]:
                    if opt["checked_by_default"]:
                        chosen_rid = str(opt["radio_id"])
                        break
            if chosen_rid:
                active_radio_ids.add(chosen_rid)
            for opt in rq["options"]:
                rid = str(opt["radio_id"])
                is_selected = rid == chosen_rid
                radio_payload.append({"name": f"radio-{rid}", "value": opt["value"] if is_selected else "off"})

        # Validate visible required fields
        missing_fields: list[dict[str, Any]] = []
        form_payload: list[dict[str, str]] = []

        for fld in schema["fields"]:
            parent_id = str(fld["parent_id"])
            if parent_id != "0" and parent_id not in active_radio_ids:
                continue
            fid = str(fld["field_id"])
            val = norm_values.get(fid, "")
            # Auto-convert YYYY-MM-DD to DD.MM.YYYY for date inputs
            if fld["kind"] == "date" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", val):
                y, m, d = val.split("-")
                val = f"{d}.{m}.{y}"

            if fld["required"] and not val:
                missing_fields.append(
                    {
                        "field_id": fid,
                        "section": fld["section"],
                        "label": fld["label"],
                        "hint": fld["hint"],
                        "kind": fld["kind"],
                        "options": fld["options"],
                    }
                )
            else:
                form_payload.append({"name": fid, "value": val})

        if missing_fields:
            return {
                "ok": False,
                "status": "MISSING_REQUIRED_FIELDS",
                "doc_id": doc_id,
                "lang": norm_lang,
                "title": schema["title"],
                "url": doc_url,
                "missing_count": len(missing_fields),
                "missing_fields": missing_fields,
                "message": "Some required yurxizmat.uz fields are empty. Show these exact fields to the user to fill in.",
            }

        # Send radio buttons BEFORE child fields (matching yurxizmat.uz browser DOM order)
        full_payload = radio_payload + form_payload

        # 2. POST to yurxizmat.uz official /{lang}/download endpoint for each requested format
        out_dir = get_settings().resolved_generated_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = _safe_slug(schema["title"])

        downloaded: dict[str, str] = {}
        errors: list[str] = []
        post_headers = {
            "X-Requested-With": "XMLHttpRequest",
            "Referer": doc_url,
            "Origin": YURXIZMAT_BASE,
        }
        if csrf_token:
            post_headers["X-CSRF-Token"] = csrf_token

        for fmt in formats:
            dl_resp = await client.post(
                f"{YURXIZMAT_BASE}/{norm_lang}/download",
                data={
                    "_csrf-frontend": csrf_token,
                    "fields": json.dumps(full_payload, ensure_ascii=False),
                    "id": str(doc_id),
                    "format": fmt,
                    "language": norm_lang,
                },
                headers=post_headers,
            )
            if dl_resp.status_code != 200:
                errors.append(f"{fmt}: HTTP {dl_resp.status_code}")
                continue
            try:
                dl_json = dl_resp.json()
            except Exception:
                errors.append(f"{fmt}: invalid JSON response")
                continue

            file_rel = dl_json.get("file")
            if not file_rel:
                errors.append(f"{fmt}: no file URL returned ({dl_json})")
                continue

            file_url = urljoin(YURXIZMAT_BASE, file_rel)
            file_resp = await client.get(file_url, headers={"Referer": doc_url})
            file_resp.raise_for_status()

            out_path = out_dir / f"yurxizmat_{norm_lang}_{doc_id}_{slug}_{stamp}.{fmt}"
            out_path.write_bytes(file_resp.content)
            downloaded[f"{fmt}_path"] = str(out_path)

    # 3. Post-download safeguard: yurxizmat.uz backend occasionally leaves nested conditional
    # fields (e.g. `structure-16 structure-18` on doc #176) unreplaced with their raw label text.
    # Patch any leftover filled-field labels in-place inside the genuine yurxizmat .docx
    # (preserving 100% of yurxizmat's layout & styles) and refresh the .pdf if patched.
    if downloaded.get("docx_path"):
        replacements: list[tuple[str, str]] = []
        for fld in schema["fields"]:
            fid = str(fld["field_id"])
            val = norm_values.get(fid, "")
            lbl = (fld.get("label") or "").strip()
            if val and lbl and len(lbl) >= 6 and lbl != val:
                replacements.append((lbl, val))

        if replacements:
            docx_file = Path(downloaded["docx_path"])
            doc_obj = DocxDocument(str(docx_file))
            patched = False

            def _patch_paragraphs(paragraphs) -> None:
                nonlocal patched
                for p in paragraphs:
                    for run in p.runs:
                        for lbl, val in replacements:
                            if lbl in run.text:
                                run.text = run.text.replace(lbl, val)
                                patched = True
                    # Fallback if label spans multiple runs
                    full_t = p.text
                    for lbl, val in replacements:
                        if lbl in full_t:
                            p.text = full_t.replace(lbl, val)
                            full_t = p.text
                            patched = True

            _patch_paragraphs(doc_obj.paragraphs)
            for tbl in doc_obj.tables:
                for row in tbl.rows:
                    for cell in row.cells:
                        _patch_paragraphs(cell.paragraphs)

            if patched:
                doc_obj.save(str(docx_file))
                if "pdf" in formats and shutil.which("soffice"):
                    proc = await asyncio.create_subprocess_exec(
                        "soffice",
                        "--headless",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        str(docx_file.parent),
                        str(docx_file),
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    await proc.communicate()
                    refreshed_pdf = docx_file.with_suffix(".pdf")
                    if refreshed_pdf.exists():
                        downloaded["pdf_path"] = str(refreshed_pdf)

    if not downloaded:
        return {
            "ok": False,
            "doc_id": doc_id,
            "lang": norm_lang,
            "title": schema["title"],
            "error": "; ".join(errors) or "Download failed",
        }

    return {
        "ok": True,
        "source": "yurxizmat.uz (Official Ministry of Justice of Uzbekistan)",
        "doc_id": doc_id,
        "lang": norm_lang,
        "title": schema["title"],
        "url": doc_url,
        "docx_path": downloaded.get("docx_path"),
        "pdf_path": downloaded.get("pdf_path"),
        "warnings": errors if errors else None,
    }
