"""Generate 10 production-grade Uzbekistan legal .docx templates with docxtpl Jinja2 tags.

Typography & layout:
- Proper legal margins (2.5cm left, 1.5cm right, 2.0cm top/bottom)
- Clean borderless header line (City / Date)
- Justified 10.5pt Times New Roman / Liberation Serif legal paragraphs
- Bold section headers with keep_with_next=True (no orphaned headings)
- Clean full requisites table with Seal / M.P. lines
- Grounded in Uzbekistan legislation (Civil Code, Tax Code, Labor Code 2023, ZRU-374, ZRU-547, ZRU-793, UP-157, PKM-150, PKM-283, PKM-489)
"""
from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = ROOT / "templates"


def _set_cell_margins(cell, top=80, bottom=80, left=120, right=120) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _remove_table_borders(table) -> None:
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none"/><w:left w:val="none"/><w:bottom w:val="none"/>'
        '<w:right w:val="none"/><w:insideH w:val="none"/><w:insideV w:val="none"/>'
        "</w:tblBorders>"
    )
    tblPr.append(borders)


def _shade_cell(cell, fill_hex: str = "F2F4F7") -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _new_legal_doc(title: str, subtitle: str = "") -> Document:
    doc = Document()
    for section in doc.sections:
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(2.0)
        section.left_margin = Cm(2.5)
        section.right_margin = Cm(1.5)

    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.15

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(title)
    r.bold = True
    r.font.size = Pt(12.5)

    if subtitle:
        p2 = doc.add_paragraph()
        p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p2.paragraph_format.space_after = Pt(8)
        r2 = p2.add_run(subtitle)
        r2.italic = True
        r2.font.size = Pt(10)
    return doc


def _add_city_date_bar(doc: Document, city_left: str, date_right: str = "{{ contract_date }}") -> None:
    tbl = doc.add_table(rows=1, cols=2)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _remove_table_borders(tbl)
    c0, c1 = tbl.cell(0, 0), tbl.cell(0, 1)
    c0.paragraphs[0].text = city_left
    c0.paragraphs[0].runs[0].bold = True
    p1 = c1.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r1 = p1.add_run(date_right)
    r1.bold = True
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(4)


def _add_preamble(doc: Document, text: str) -> None:
    p = doc.add_paragraph(text)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.first_line_indent = Cm(1.0)
    p.paragraph_format.space_after = Pt(6)


def _add_section(doc: Document, heading: str, clauses: list[str]) -> None:
    hp = doc.add_paragraph()
    hp.paragraph_format.space_before = Pt(8)
    hp.paragraph_format.space_after = Pt(4)
    hp.paragraph_format.keep_with_next = True
    hr = hp.add_run(heading)
    hr.bold = True
    hr.font.size = Pt(10.5)

    for text in clauses:
        p = doc.add_paragraph(text)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.first_line_indent = Cm(0.75)
        p.paragraph_format.space_after = Pt(3.5)


def _add_requisites_table(
    doc: Document,
    section_heading: str,
    left_header: str,
    left_lines: list[str],
    right_header: str,
    right_lines: list[str],
) -> None:
    hp = doc.add_paragraph()
    hp.paragraph_format.space_before = Pt(10)
    hp.paragraph_format.space_after = Pt(6)
    hp.paragraph_format.keep_with_next = True
    hr = hp.add_run(section_heading)
    hr.bold = True
    hr.font.size = Pt(10.5)

    tbl = doc.add_table(rows=2, cols=2)
    tbl.style = "Table Grid"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

    # Prevent table rows from splitting across pages & keep header glued to body
    for row in tbl.rows:
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))

    for idx, text in enumerate((left_header, right_header)):
        cell = tbl.cell(0, idx)
        _shade_cell(cell, "ECEFF4")
        _set_cell_margins(cell, top=80, bottom=80, left=120, right=120)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        r = p.add_run(text)
        r.bold = True
        r.font.size = Pt(10)

    for idx, lines in enumerate((left_lines, right_lines)):
        cell = tbl.cell(1, idx)
        _set_cell_margins(cell, top=100, bottom=100, left=120, right=120)
        cell.paragraphs[0].text = lines[0]
        cell.paragraphs[0].runs[0].bold = True
        for line in lines[1:]:
            p = cell.add_paragraph(line)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.1


def _build_nda_ru() -> None:
    doc = _new_legal_doc(
        "СОГЛАШЕНИЕ О КОНФИДЕНЦИАЛЬНОСТИ И НЕРАЗГЛАШЕНИИ ИНФОРМАЦИИ (NDA) № {{ contract_number }}",
        "(Взаимное соглашение в соответствии с ГК РУз и Законом РУз «О коммерческой тайне» № ЗРУ-374)",
    )
    _add_city_date_bar(doc, "г. Ташкент", "{{ contract_date }}")
    _add_preamble(
        doc,
        "{{ company_name }} (ИНН: {{ company_inn }}), именуемое в дальнейшем «Сторона 1», в лице {{ company_director }}, "
        "действующего на основании Устава, с одной стороны, и {{ client_name }} (ИНН: {{ client_inn }}), именуемое в дальнейшем "
        "«Сторона 2», в лице {{ client_director }}, действующего на основании Устава, с другой стороны, совместно именуемые "
        "«Стороны», а по отдельности — «Сторона», в целях оценки, обсуждения и реализации проекта «{{ project_name }}» "
        "заключили настоящее Соглашение о нижеследующем:",
    )
    _add_section(
        doc,
        "1. ТЕРМИНЫ И ОПРЕДЕЛЕНИЯ",
        [
            "1.1. «Раскрывающая сторона» — Сторона, передающая Конфиденциальную информацию другой Стороне в устной, письменной, электронной или иной форме.",
            "1.2. «Принимающая сторона» — Сторона, получающая Конфиденциальную информацию от Раскрывающей стороны.",
            "1.3. «Конфиденциальная информация» — любые не являющиеся общедоступными сведения (включая коммерческую тайну согласно Закону РУз «О коммерческой тайне» № ЗРУ-374 и персональные данные согласно Закону РУз «О персональных данных» № ЗРУ-547), передаваемые в связи с проектом «{{ project_name }}», включая, но не ограничиваясь: технические задания (ТЗ), архитектуру ПО, исходный код, алгоритмы, промпты, модели и наборы данных ИИ, ключи API, учетные данные, базы данных, финансовые модели, ставки, сметы, условия договоров, списки клиентов и бизнес-процессы.",
            "1.4. «Представители» — работники, должностные лица, аффилированные лица, привлеченные субподрядчики, юристы и аудиторы Принимающей стороны, которым доступ к Конфиденциальной информации необходим строго для выполнения задач по Проекту (принцип «need-to-know»).",
        ],
    )
    _add_section(
        doc,
        "2. ПРЕДМЕТ СОГЛАШЕНИЯ И ОБЯЗАТЕЛЬСТВА ПРИНИМАЮЩЕЙ СТОРОНЫ",
        [
            "2.1. Принимающая сторона обязуется использовать Конфиденциальную информацию исключительно для оценки целесообразности сотрудничества, проведения этапа Discovery/ТЗ и реализации проекта «{{ project_name }}» (далее — «Разрешенная цель»).",
            "2.2. Принимающая сторона обязуется обеспечивать режим сохранности Конфиденциальной информации с не меньшей степенью осмотрительности, чем при защите собственной аналогичной информации, но в любом случае не ниже разумно достаточного уровня информационной безопасности (шифрование каналов, ограничение прав доступа, двухфакторная аутентификация).",
            "2.3. Принимающая сторона обязуется не разглашать, не копировать (кроме объема, необходимого для Разрешенной цели) и не передавать Конфиденциальную информацию третьим лицам без предварительного письменного согласия Раскрывающей стороны.",
            "2.4. Передача Конфиденциальной информации Представителям допускается только при условии, что такие Представители связаны письменными обязательствами о неразглашении не менее строгими, чем условия настоящего Соглашения. Принимающая сторона несет полную ответственность за любые нарушения, допущенные её Представителями.",
            "2.5. Использование ИИ и облачных сервисов (AI Safeguard): Принимающая сторона обязуется не загружать Конфиденциальную информацию Раскрывающей стороны в публичные сервисы искусственного интеллекта, условия которых допускают обучение (training) общедоступных моделей на данных пользователей. Использование корпоративных API/LLM-шлюзов с политикой нулевого обучения (zero-data-training) допускается в рамках Разрешенной цели.",
        ],
    )
    _add_section(
        doc,
        "3. ИСКЛЮЧЕНИЯ ИЗ РЕЖИМА КОНФИДЕНЦИАЛЬНОСТИ",
        [
            "3.1. Обязательства по настоящему Соглашению не распространяются на информацию, в отношении которой Принимающая сторона документально докажет, что она: (а) являлась общедоступной до момента её раскрытия или стала таковой без нарушения настоящего Соглашения; (б) правомерно находилась в распоряжении Принимающей стороны до её получения от Раскрывающей стороны без обязательства о конфиденциальности; (в) получена правомерно от третьего лица, не связанного обязательством о неразглашении; (г) независимо разработана Принимающей стороной без использования Конфиденциальной информации Раскрывающей стороны.",
            "3.2. Раскрытие Конфиденциальной информации по законному требованию суда или уполномоченного государственного органа Республики Узбекистан не является нарушением Соглашения при условии, что Принимающая сторона: (а) незамедлительно (в течение 24 часов, если не запрещено законом) письменно уведомит Раскрывающую сторону о таком требовании; и (б) раскроет только минимально необходимый объем информации.",
        ],
    )
    _add_section(
        doc,
        "4. ОТСУТСТВИЕ ПЕРЕДАЧИ ПРАВ ИС И ОТСУТСТВИЕ ОБЯЗАТЕЛЬСТВ ПО ЗАКЛЮЧЕНИЮ ДОГОВОРА",
        [
            "4.1. Вся Конфиденциальная информация остается исключительной собственностью Раскрывающей стороны. Ничто в настоящем Соглашении не предоставляет Принимающей стороне каких-либо лицензий или имущественных прав на товарные знаки, патенты, авторские права, исходный код или ноу-хау.",
            "4.2. Подписание настоящего Соглашения и обмен информацией не обязывают ни одну из Сторон заключать основной договор на разработку или оказание услуг и не ограничивают право Сторон вести независимую коммерческую деятельность без использования Конфиденциальной информации другой Стороны.",
        ],
    )
    _add_section(
        doc,
        "5. ВОЗВРАТ И УНИЧТОЖЕНИЕ КОНФИДЕНЦИАЛЬНОЙ ИНФОРМАЦИИ",
        [
            "5.1. По письменному требованию Раскрывающей стороны либо в течение 10 (десяти) рабочих дней после прекращения переговоров или завершения проекта «{{ project_name }}» Принимающая сторона обязуется вернуть либо безвозвратно уничтожить все материальные и электронные копии Конфиденциальной информации (включая репозитории, дампы БД, токены доступа и рабочие файлы) и направить письменное подтверждение уничтожения.",
            "5.2. Указанное обязательство не распространяется на архивные резервные копии, автоматически создаваемые системами безопасности, и документы, подлежащие хранению по требованиям налогового и бухгалтерского законодательства РУз, при условии сохранения режима конфиденциальности в отношении таких копий.",
        ],
    )
    _add_section(
        doc,
        "6. ОТВЕТСТВЕННОСТЬ СТОРОН",
        [
            "6.1. В случае нарушения Принимающей стороной (или её Представителями) обязательств по настоящему Соглашению Принимающая сторона обязана незамедлительно уведомить Раскрывающую сторону об инциденте, принять все меры для пресечения дальнейшего распространения информации и возместить Раскрывающей стороне документально подтвержденный реальный ущерб в соответствии со статьями 14 и 324 Гражданского кодекса РУз.",
            "6.2. Помимо возмещения ущерба, за каждый документально подтвержденный факт умышленного или грубо небрежного разглашения Конфиденциальной информации виновная Сторона по письменному требованию потерпевшей Стороны уплачивает договорной штраф в размере, эквивалентном 100 (ста) БРВ (базовых расчетных величин), действующих в Республике Узбекистан на дату требования, если иной размер не согласован в основном договоре.",
        ],
    )
    _add_section(
        doc,
        "7. СРОК ДЕЙСТВИЯ, ПРИМЕНИМОЕ ПРАВО И ПОРЯДОК ПОДПИСАНИЯ",
        [
            "7.1. Настоящее Соглашение вступает в силу с даты его подписания обеими Сторонами и действует в течение 3 (трех) лет. Обязательства по сохранению конфиденциальности информации, переданной в период действия Соглашения, сохраняют силу в течение 3 (трех) лет после прекращения его действия.",
            "7.2. Настоящее Соглашение регулируется и толкуется в соответствии с законодательством Республики Узбекистан. Споры, не урегулированные путем переговоров в течение 15 (пятнадцати) календарных дней с даты направления письменной претензии, подлежат рассмотрению в Ташкентском межрайонном экономическом суде.",
            "7.3. Стороны признают полную юридическую силу настоящего Соглашения, подписанного с использованием электронной цифровой подписи (ЭЦП / E-IMZO) через систему электронного документооборота (Didox / Faktura.uz) в соответствии с Законом РУз «Об электронной цифровой подписи» № ЗРУ-793, наравне с документом на бумажном носителе.",
            "7.4. Все изменения и дополнения к настоящему Соглашению действительны при условии их оформления в письменной или электронной форме (с ЭЦП) и подписания уполномоченными представителями обеих Сторон.",
        ],
    )
    _add_requisites_table(
        doc,
        "8. АДРЕСА, РЕКВИЗИТЫ И ПОДПИСИ СТОРОН",
        "СТОРОНА 1",
        [
            "{{ company_name }}",
            "Адрес: {{ company_address }}",
            "ИНН: {{ company_inn }} | ОКЭД: {{ company_oked }}",
            "Р/с: {{ company_bank_account }}",
            "Банк: {{ company_bank_name }}",
            "МФО: {{ company_mfo }}",
            "Должность / ФИО: {{ company_director }}",
            "",
            "Подпись: _______________________",
            "М.П. (или ЭЦП E-IMZO в Didox)",
        ],
        "СТОРОНА 2",
        [
            "{{ client_name }}",
            "Адрес: {{ client_address }}",
            "ИНН: {{ client_inn }}",
            "Р/с: {{ client_bank_account }}",
            "Банк: {{ client_bank_name }}",
            "МФО: {{ client_mfo }}",
            "Должность / ФИО: {{ client_director }}",
            "",
            "Подпись: _______________________",
            "М.П. (или ЭЦП E-IMZO в Didox)",
        ],
    )
    doc.save(TEMPLATES_DIR / "client" / "nda_ru.docx")


def _build_nda_en() -> None:
    doc = _new_legal_doc(
        "MUTUAL NON-DISCLOSURE AGREEMENT (NDA) No. {{ contract_number }}",
        "(Governed by the Civil Code of the Republic of Uzbekistan & Law on Commercial Secret No. ZRU-374)",
    )
    _add_city_date_bar(doc, "Tashkent, Republic of Uzbekistan", "{{ contract_date }}")
    _add_preamble(
        doc,
        "This Mutual Non-Disclosure Agreement (the 'Agreement') is entered into by and between {{ company_name }} "
        "(TIN/INN: {{ company_inn }}), represented by {{ company_director }} ('Party 1'), and {{ client_name }} "
        "(TIN/Reg. No.: {{ client_inn }}), represented by {{ client_director }} ('Party 2'), collectively referred to as "
        "the 'Parties' and individually as a 'Party', in connection with evaluating, scoping, and executing the project "
        "'{{ project_name }}' (the 'Purpose').",
    )
    _add_section(
        doc,
        "1. DEFINITIONS",
        [
            "1.1. 'Disclosing Party' means the Party disclosing Confidential Information to the other Party in written, oral, electronic, visual, or any other form.",
            "1.2. 'Receiving Party' means the Party receiving Confidential Information from the Disclosing Party.",
            "1.3. 'Confidential Information' means any non-public technical, commercial, financial, or operational information (including trade secrets under Law of the Republic of Uzbekistan 'On Commercial Secret' No. ZRU-374 and personal data under Law 'On Personal Data' No. ZRU-547) disclosed in connection with '{{ project_name }}', including without limitation: Technical Specifications (SOW/TZ), software architecture, source code, AI prompts, models and datasets, API keys, credentials, database dumps, pricing, rate cards, client lists, and business workflows.",
            "1.4. 'Representatives' means employees, officers, affiliates, subcontractors, legal counsel, and auditors of the Receiving Party who have a strict need to know Confidential Information solely for the Purpose.",
        ],
    )
    _add_section(
        doc,
        "2. CONFIDENTIALITY OBLIGATIONS & AI DATA SAFEGUARD",
        [
            "2.1. The Receiving Party shall use Confidential Information strictly for the Purpose and for no other commercial or competitive purpose.",
            "2.2. The Receiving Party shall protect Confidential Information using at least the same degree of care it uses to protect its own confidential information, and in no event less than reasonable industry-standard technical and organizational safeguards (encrypted transfer, access controls, MFA).",
            "2.3. The Receiving Party shall not disclose, publish, copy (except as strictly required for the Purpose), or transfer Confidential Information to any third party without the Disclosing Party's prior written consent.",
            "2.4. Disclosure to Representatives is permitted solely if such Representatives are bound by written confidentiality obligations no less protective than this Agreement. The Receiving Party remains fully liable for any breach by its Representatives.",
            "2.5. AI & Cloud Processing Safeguard: The Receiving Party shall NOT submit Confidential Information to public AI/LLM tools whose terms permit training foundational models on user inputs. Enterprise/API AI tools operating under contractual zero-data-training policies may be used strictly within the scope of the Purpose.",
        ],
    )
    _add_section(
        doc,
        "3. EXCLUSIONS & COMPELLED DISCLOSURE",
        [
            "3.1. Confidential Information excludes information that the Receiving Party can prove by written records: (a) was publicly available prior to disclosure or becomes public without breach of this Agreement; (b) was lawfully in the Receiving Party's possession prior to disclosure without confidentiality restrictions; (c) was lawfully received from a third party without breach of any confidentiality obligation; or (d) was independently developed without use of or reference to the Disclosing Party's Confidential Information.",
            "3.2. Disclosure required by a valid court order or competent governmental authority shall not constitute a breach, provided the Receiving Party gives prompt written notice (within 24 hours, unless legally prohibited) and discloses only the minimum portion legally required.",
        ],
    )
    _add_section(
        doc,
        "4. NO LICENSE, NO IP TRANSFER & NO OBLIGATION TO CONTRACT",
        [
            "4.1. All Confidential Information remains the sole property of the Disclosing Party. Nothing in this Agreement grants any license, ownership, or intellectual property right in any code, patent, copyright, trademark, or trade secret.",
            "4.2. Neither Party is obligated by this Agreement to enter into any subsequent services or development contract.",
        ],
    )
    _add_section(
        doc,
        "5. RETURN OR DESTRUCTION OF CONFIDENTIAL INFORMATION",
        [
            "5.1. Upon written request of the Disclosing Party or within ten (10) business days after termination of discussions or completion of '{{ project_name }}', the Receiving Party shall return or permanently destroy all tangible and electronic copies of Confidential Information (including code repositories, credentials, and datasets) and confirm destruction in writing.",
            "5.2. Automated security backups and records legally required for tax/accounting retention remain subject to the confidentiality obligations of this Agreement until purged.",
        ],
    )
    _add_section(
        doc,
        "6. LIABILITY & REMEDIES",
        [
            "6.1. In the event of any unauthorized disclosure or breach, the Receiving Party shall immediately notify the Disclosing Party, take all reasonable steps to mitigate further disclosure, and compensate the Disclosing Party for documented actual damages under the Civil Code of the Republic of Uzbekistan.",
            "6.2. In addition to actual damages, for each proven intentional or grossly negligent breach, the breaching Party shall pay a contractual penalty equal to 100 (one hundred) Base Calculation Units (BRV) under the laws of Uzbekistan, unless superseded by a separate Master Services Agreement.",
        ],
    )
    _add_section(
        doc,
        "7. TERM, GOVERNING LAW & ELECTRONIC EXECUTION",
        [
            "7.1. This Agreement takes effect on the signing date and remains in force for three (3) years. Confidentiality obligations with respect to disclosed information survive for three (3) years following expiration or termination.",
            "7.2. This Agreement is governed by the laws of the Republic of Uzbekistan. Any dispute not settled amicably within fifteen (15) calendar days of written notice shall be referred to the Tashkent Interdistrict Economic Court.",
            "7.3. Execution via Electronic Digital Signature (E-IMZO / Didox) under Law of Uzbekistan No. ZRU-793, or via mutually recognized electronic signature platforms / signed PDF exchange, carries full legal force equal to handwritten signatures.",
        ],
    )
    _add_requisites_table(
        doc,
        "8. LEGAL DETAILS AND SIGNATURES",
        "PARTY 1",
        [
            "{{ company_name }}",
            "Address: {{ company_address }}",
            "TIN / INN: {{ company_inn }} | OKED: {{ company_oked }}",
            "Bank: {{ company_bank_name }}",
            "Account: {{ company_bank_account }}",
            "MFO / SWIFT: {{ company_mfo }}",
            "Authorized Signatory: {{ company_director }}",
            "",
            "Signature: _______________________",
            "Seal / E-IMZO",
        ],
        "PARTY 2",
        [
            "{{ client_name }}",
            "Address: {{ client_address }}",
            "TIN / Reg. ID: {{ client_inn }}",
            "Bank: {{ client_bank_name }}",
            "Account: {{ client_bank_account }}",
            "MFO / SWIFT: {{ client_mfo }}",
            "Authorized Signatory: {{ client_director }}",
            "",
            "Signature: _______________________",
            "Seal / E-IMZO",
        ],
    )
    doc.save(TEMPLATES_DIR / "client" / "nda_en.docx")


def _build_nda_uz() -> None:
    doc = _new_legal_doc(
        "MAXFIYLIK VA AXBOROTNI OSHKOR ETMASLIK TO‘G‘RISIDA KELISHUV (NDA) № {{ contract_number }}",
        "(O‘zbekiston Respublikasi Fuqarolik kodeksi va «Tijorat siri to‘g‘risida»gi O‘RQ-374-son Qonunga muvofiq)",
    )
    _add_city_date_bar(doc, "Toshkent shahri", "{{ contract_date }}")
    _add_preamble(
        doc,
        "{{ company_name }} (STIR: {{ company_inn }}), bundan buyon «1-Tomon» deb ataluvchi, Nizom asosida faoliyat yurituvchi "
        "{{ company_director }} nomidan bir tomondan, va {{ client_name }} (STIR: {{ client_inn }}), bundan buyon «2-Tomon» deb ataluvchi, "
        "{{ client_director }} nomidan ikkinchi tomondan, birgalikda «Tomonlar» deb ataluvchilar, «{{ project_name }}» loyihasini "
        "baholash va amalga oshirish maqsadida mazkur Kelishuvni tuzdilar:",
    )
    _add_section(
        doc,
        "1. ASOSIY TUSHUNCHALAR",
        [
            "1.1. «Oshkor qiluvchi tomon» — ikkinchi Tomonga Maxfiy axborotni yozma, og‘zaki yoki elektron shaklda taqdim etuvchi Tomon.",
            "1.2. «Qabul qiluvchi tomon» — Oshkor qiluvchi tomondan Maxfiy axborotni qabul qiluvchi Tomon.",
            "1.3. «Maxfiy axborot» — «Tijorat siri to‘g‘risida»gi O‘RQ-374-son va «Shaxsga doir ma’lumotlar to‘g‘risida»gi O‘RQ-547-son Qonunlar doirasidagi, umumiy foydalanishda bo‘lmagan har qanday ma’lumotlar: texnik topshiriqlar (TT), dasturiy arxitektura, manba kodi (source code), AI modellari va ma’lumotlar bazalari, API kalitlari, narxlar, smetalar va biznes jarayonlari.",
        ],
    )
    _add_section(
        doc,
        "2. TOMONLARNING MAJBURIYATLARI VA SUN’IY INTELLEKT XAVFSIZLIGI",
        [
            "2.1. Qabul qiluvchi tomon Maxfiy axborotdan faqat «{{ project_name }}» loyihasini muhokama qilish va amalga oshirish maqsadida foydalanish majburiyatini oladi.",
            "2.2. Qabul qiluvchi tomon Maxfiy axborotni uchinchi shaxslarga Oshkor qiluvchi tomonning yozma roziligisiz oshkor etmaslik, tarqatmaslik va yetarli axborot xavfsizligi choralarini ko‘rish majburiyatini oladi.",
            "2.3. Maxfiy axborotga kirish faqat loyihada bevosita ishtirok etuvchi hamda tegishli maxfiylik majburiyatini olgan xodimlar va subpudratchilarga beriladi.",
            "2.4. Sun’iy intellekt (AI) cheklovi: Qabul qiluvchi tomon Maxfiy axborotni foydalanuvchi ma’lumotlari asosida umumiy modellarni o‘qitadigan ochiq AI xizmatlariga yuklamaslik majburiyatini oladi.",
        ],
    )
    _add_section(
        doc,
        "3. ISTISNOLAR, QAYTARISH VA JAVOBGARLIK",
        [
            "3.1. Ushbu Kelishuv oshkor etilishidan oldin ommaviy bo‘lgan, uchinchi shaxsdan qonuniy olingan yoki mustaqil ishlab chiqilgan ma’lumotlarga nisbatan tatbiq etilmaydi. Sud yoki vakolatli davlat organi talabiga ko‘ra ma’lumot berishdan oldin ikkinchi Tomon 24 soat ichida yozma xabardor qilinadi.",
            "3.2. Loyiha yakunlangach yoki talab qilinganidan so‘ng 10 (o‘n) ish kuni ichida Qabul qiluvchi tomon barcha elektron va qog‘oz nusxalarni qaytaradi yoki yo‘q qiladi.",
            "3.3. Kelishuv shartlari buzilgan taqdirda aybdor Tomon hujjatlar bilan tasdiqlangan haqiqiy zararni qoplaydi hamda qasddan yoki qo‘pol ehtiyotsizlik bilan oshkor qilingan har bir holat uchun 100 (bir yuz) BHM miqdorida jarima to‘laydi.",
        ],
    )
    _add_section(
        doc,
        "4. AMAL QILISH MUDDATI, NIZOLAR VA ELEKTRON IMZO (E-IMZO)",
        [
            "4.1. Kelishuv imzolangan kundan boshlab 3 (uch) yil muddatga amal qiladi. Maxfiylik majburiyatlari Kelishuv tugaganidan keyin yana 3 (uch) yil davomida o‘z kuchini saqlab qoladi.",
            "4.2. Nizolar muzokaralar yo‘li bilan, kelishuvga erishilmaganda esa Toshkent tumanlararo iqtisodiy sudida hal etiladi.",
            "4.3. Didox / Faktura.uz tizimi orqali elektron raqamli imzo (E-IMZO, O‘RQ-793-son Qonun) bilan imzolangan ushbu Kelishuv qog‘oz shakldagi hujjat bilan teng yuridik kuchga ega.",
        ],
    )
    _add_requisites_table(
        doc,
        "5. TOMONLARNING REKVIZITLARI VA IMZOLARI",
        "1-TOMON",
        [
            "{{ company_name }}",
            "Manzil: {{ company_address }}",
            "STIR: {{ company_inn }} | IFUT: {{ company_oked }}",
            "H/r: {{ company_bank_account }}",
            "Bank: {{ company_bank_name }} | MFO: {{ company_mfo }}",
            "Rahbar: {{ company_director }}",
            "",
            "Imzo: _______________________  M.O‘. / E-IMZO",
        ],
        "2-TOMON",
        [
            "{{ client_name }}",
            "Manzil: {{ client_address }}",
            "STIR: {{ client_inn }}",
            "H/r: {{ client_bank_account }}",
            "Bank: {{ client_bank_name }} | MFO: {{ client_mfo }}",
            "Rahbar: {{ client_director }}",
            "",
            "Imzo: _______________________  M.O‘. / E-IMZO",
        ],
    )
    doc.save(TEMPLATES_DIR / "client" / "nda_uz.docx")


def _build_dev_contract_ru(is_nds: bool) -> None:
    if is_nds:
        fname = "dev_nds_ru.docx"
        subtitle = "на разработку и внедрение программного обеспечения (с НДС 12%)"
        preamble_extra = ""
        price_clause = (
            "3.1. Общая стоимость работ по настоящему Договору составляет {{ gross_formatted }} "
            "({{ gross_in_words_ru }}), в том числе НДС 12% — {{ vat_formatted }} (стоимость без НДС — {{ net_formatted }})."
        )
        esf_clause = (
            "3.4. По каждому завершенному этапу Исполнитель выставляет Заказчику электронный счет-фактуру (ЭСФ) с выделением НДС 12% "
            "и Акт выполненных работ (АВР) через систему ЭДО Didox в соответствии с ПКМ РУз № 489."
        )
        right_label = "ИСПОЛНИТЕЛЬ"
    else:
        fname = "dev_itpark_ru.docx"
        subtitle = "на разработку программного обеспечения (без НДС — Резидент IT Park РУз)"
        preamble_extra = " (Резидент Технологического парка программных продуктов и информационных технологий — IT Park РУз, ОКЭД {{ company_oked }})"
        price_clause = (
            "3.1. Общая стоимость работ по настоящему Договору составляет {{ gross_formatted }} "
            "({{ gross_in_words_ru }}), без НДС (Исполнитель является резидентом IT Park РУз и освобожден от уплаты НДС "
            "на основании Указов Президента РУз № УП-5099 и № УП-157)."
        )
        esf_clause = (
            "3.4. По каждому завершенному этапу Исполнитель выставляет ЭСФ (с отметкой «Без НДС — льгота IT Park») "
            "и Акт выполненных работ (АВР) в системе ЭДО Didox согласно ПКМ РУз № 489."
        )
        right_label = "ИСПОЛНИТЕЛЬ (IT PARK RESIDENT)"

    doc = _new_legal_doc("ДОГОВОР № {{ contract_number }}", subtitle)
    _add_city_date_bar(doc, "г. Ташкент", "{{ contract_date }}")
    _add_preamble(
        doc,
        "{{ company_name }}" + preamble_extra + " (ИНН: {{ company_inn }}), именуемое в дальнейшем «Исполнитель», в лице "
        "{{ company_director }}, действующего на основании Устава, с одной стороны, и {{ client_name }} (ИНН: {{ client_inn }}), "
        "именуемое в дальнейшем «Заказчик», в лице {{ client_director }}, действующего на основании Устава, с другой стороны, "
        "заключили настоящий Договор в соответствии со статьями 631–685 и 703–708 Гражданского кодекса Республики Узбекистан:",
    )
    _add_section(
        doc,
        "1. ПРЕДМЕТ ДОГОВОРА И СРОКИ",
        [
            "1.1. Исполнитель обязуется по заданию Заказчика выполнить работы по проектированию, разработке и внедрению программного обеспечения по проекту «{{ project_name }}» (далее — «ПО»), а Заказчик обязуется принять результаты работ и оплатить их.",
            "1.2. Детальный перечень модулей, функциональных требований и критериев приемки определяется Техническим заданием (Приложение №1). Краткий объем работ: {{ scope_summary }}.",
            "1.3. Общий срок выполнения работ: {{ delivery_timeline }}. Течение сроков приостанавливается на период задержки Заказчиком предоплаты, предоставления доступов, исходных данных или согласования макетов.",
        ],
    )
    _add_section(
        doc,
        "2. ПРАВА И ОБЯЗАННОСТИ СТОРОН",
        [
            "2.1. Исполнитель обязан: выполнить работы качественно в соответствии с ТЗ; регулярно информировать Заказчика о ходе разработки; своевременно уведомлять Заказчика об обстоятельствах, влияющих на сроки или бюджет; передать исходный код и документацию после приемки и полной оплаты.",
            "2.2. Исполнитель вправе привлекать квалифицированных субподрядчиков, оставаясь полностью ответственным перед Заказчиком за результат и соблюдение конфиденциальности.",
            "2.3. Заказчик обязан: назначить ответственного представителя (Product Owner); предоставить все необходимые доступы, тестовые среды и реквизиты в течение 3 рабочих дней по запросу; своевременно принимать этапы и оплачивать работы.",
            "2.4. Изменение объема работ (Change Request): любые доработки, выходящие за рамки согласованного ТЗ, оцениваются отдельно и оформляются Дополнительным соглашением с корректировкой сроков и стоимости.",
        ],
    )
    _add_section(
        doc,
        "3. СТОИМОСТЬ РАБОТ И ПОРЯДОК РАСЧЕТОВ",
        [
            price_clause,
            "3.2. График оплаты: {{ milestones_text }}.",
            "3.3. Оплата производится в национальной валюте РУз (UZS) безналичным перечислением на расчетный счет Исполнителя в течение 5 (пяти) банковских дней с даты выставления счета. При указании цены в иностранной валюте оплата в UZS осуществляется по официальному курсу ЦБ РУз (cbu.uz) на дату оплаты.",
            esf_clause,
        ],
    )
    _add_section(
        doc,
        "4. ПОРЯДОК СДАЧИ-ПРИЕМКИ РАБОТ (АВР)",
        [
            "4.1. По завершении этапа Исполнитель направляет Заказчику результат на тестовый сервер/репозиторий и выставляет АВР/ЭСФ в Didox.",
            "4.2. Заказчик обязан в течение 5 (пяти) рабочих дней подписать АВР/ЭСФ либо направить письменный мотивированный перечень несоответствий конкретным пунктам ТЗ. При отсутствии письменных замечаний в указанный срок работы считаются принятыми Заказчиком в полном объеме (автоприемка), а АВР подлежит обязательной оплате.",
            "4.3. Выявленные обоснованные дефекты устраняются Исполнителем в согласованный разумный срок за свой счет, после чего проводится повторная приемка.",
        ],
    )
    _add_section(
        doc,
        "5. ГАРАНТИЙНЫЕ ОБЯЗАТЕЛЬСТВА И ОСОБЕННОСТИ AI / ОБЛАЧНЫХ МОДУЛЕЙ",
        [
            "5.1. Гарантийный срок на устранение критических ошибок разработанного кода составляет 30 (тридцать) календарных дней с даты подписания финального АВР, при условии отсутствия несанкционированного вмешательства третьих лиц в код или инфраструктуру.",
            "5.2. Модули ИИ (LLM / AI-агенты): Стороны признают вероятностный характер моделей искусственного интеллекта. Критерием приемки AI-модулей является соответствие согласованным тестовым сценариям, а не абсолютное отсутствие вероятностных ошибок. Расходы на сторонние LLM API (OpenAI, Anthropic и др.), облачные серверы и лицензии (включая Odoo Enterprise) оплачиваются Заказчиком напрямую или возмещаются отдельно по фактическому потреблению.",
        ],
    )
    _add_section(
        doc,
        "6. ИНТЕЛЛЕКТУАЛЬНАЯ СОБСТВЕННОСТЬ (IP)",
        [
            "6.1. В соответствии с Законом РУз «О правовой охране программ для ЭВМ и баз данных» исключительные имущественные права на уникальный исходный код и документацию, созданные специально для Заказчика по настоящему Договору, переходят к Заказчику в полном объеме с момента 100% (полной) оплаты соответствующего этапа/Договора.",
            "6.2. Права на ранее существовавшие библиотеки Исполнителя (Background IP) и компоненты с открытым исходным кодом (Open Source) остаются у их правообладателей; Заказчику предоставляется бессрочная неисключительная лицензия на их использование в составе ПО.",
        ],
    )
    _add_section(
        doc,
        "7. КОНФИДЕНЦИАЛЬНОСТЬ И НЕПЕРЕМАНИВАНИЕ",
        [
            "7.1. Стороны обязуются сохранять конфиденциальность коммерческой и технической информации в соответствии с Законом РУз № ЗРУ-374 в течение 3 (трех) лет.",
            "7.2. В период действия Договора и в течение 12 (двенадцати) месяцев после его завершения Заказчик обязуется не нанимать напрямую и не переманивать работников и привлеченных специалистов Исполнителя, участвовавших в Проекте, без письменного согласия Исполнителя.",
        ],
    )
    _add_section(
        doc,
        "8. ОТВЕТСТВЕННОСТЬ, ФОРС-МАЖОР И РАЗРЕШЕНИЕ СПОРОВ",
        [
            "8.1. За просрочку оплаты Заказчик уплачивает пеню 0,4% от просроченной суммы за каждый день просрочки, но не более 50% от суммы просроченного платежа (Закон РУз «О договорно-правовой базе деятельности хозяйствующих субъектов»). За нарушение сроков выполнения работ по вине Исполнителя — пеня 0,4% от стоимости просроченного этапа за каждый день просрочки (не более 20%).",
            "8.2. Совокупная имущественная ответственность Исполнителя по настоящему Договору ограничивается суммой фактически полученного вознаграждения за последний оплаченный этап; упущенная выгода возмещению не подлежит.",
            "8.3. Стороны освобождаются от ответственности при наступлении обстоятельств непреодолимой силы (форс-мажор), включая сбои сторонних облачных/LLM-провайдеров.",
            "8.4. Претензионный порядок обязателен (срок ответа — 15 календарных дней). Неурегулированные споры рассматриваются в Ташкентском межрайонном экономическом суде. Подписание через Didox с использованием ЭЦП (E-IMZO, № ЗРУ-793) имеет полную юридическую силу.",
        ],
    )
    _add_requisites_table(
        doc,
        "9. АДРЕСА, РЕКВИЗИТЫ И ПОДПИСИ СТОРОН",
        right_label,
        [
            "{{ company_name }}",
            "Адрес: {{ company_address }}",
            "ИНН: {{ company_inn }} | ОКЭД: {{ company_oked }}",
            "Р/с: {{ company_bank_account }}",
            "Банк: {{ company_bank_name }}",
            "МФО: {{ company_mfo }}",
            "Директор: {{ company_director }}",
            "",
            "Подпись: _______________________",
            "М.П. / ЭЦП E-IMZO",
        ],
        "ЗАКАЗЧИК",
        [
            "{{ client_name }}",
            "Адрес: {{ client_address }}",
            "ИНН: {{ client_inn }}",
            "Р/с: {{ client_bank_account }}",
            "Банк: {{ client_bank_name }}",
            "МФО: {{ client_mfo }}",
            "Руководитель: {{ client_director }}",
            "",
            "Подпись: _______________________",
            "М.П. / ЭЦП E-IMZO",
        ],
    )
    doc.save(TEMPLATES_DIR / "client" / fname)


def _build_export_contract() -> None:
    doc = _new_legal_doc(
        "EXPORT IT SERVICES AGREEMENT / ЭКСПОРТНЫЙ КОНТРАКТ НА IT-УСЛУГИ № {{ contract_number }}",
        "Bilingual Cross-Border Software & AI Development Contract (E-Kontrakt / EIISVO Compliant — Uzbekistan)",
    )
    _add_city_date_bar(doc, "Tashkent, Uzbekistan / г. Ташкент", "{{ contract_date }}")
    _add_preamble(
        doc,
        "{{ company_name }}, a legal entity duly incorporated in the Republic of Uzbekistan (TIN/INN: {{ company_inn }}), "
        "represented by {{ company_director }} ('Contractor' / «Исполнитель»), and {{ client_name }}, incorporated at "
        "{{ client_address }} (Tax/Reg. ID: {{ client_inn }}), represented by {{ client_director }} ('Client' / «Заказчик»), "
        "have entered into this Export IT Services Agreement as follows:",
    )
    _add_section(
        doc,
        "1. SUBJECT & SCOPE / ПРЕДМЕТ КОНТРАКТА",
        [
            "1.1. Contractor agrees to perform remote software engineering, ERP/Odoo, and/or AI automation services for project '{{ project_name }}' ({{ scope_summary }}), and Client agrees to accept and pay for such Services.",
            "1.2. Place of delivery: Services are performed in the Republic of Uzbekistan and delivered electronically outside Uzbekistan via Git repositories, cloud environments, and electronic acts. Timeline / Срок: {{ delivery_timeline }}.",
        ],
    )
    _add_section(
        doc,
        "2. CONTRACT VALUE, CURRENCY & SWIFT PAYMENT / ЦЕНА, ВАЛЮТА И ОПЛАТА",
        [
            "2.1. Total Contract Value / Общая стоимость контракта: {{ gross_formatted }} ({{ gross_in_words_en }} / {{ gross_in_words_ru }}). Export of IT services from Uzbekistan is subject to VAT 0% (НДС 0%).",
            "2.2. Payment Schedule / График платежей: {{ milestones_text }}.",
            "2.3. All payments shall be made in {{ currency }} via international SWIFT wire transfer to Contractor's foreign currency bank account within 10 (ten) banking days from Invoice and Acceptance Certificate. Bank charges outside Uzbekistan are borne by Client; charges inside Uzbekistan by Contractor.",
            "2.4. Uzbekistan Currency Control (E-Kontrakt / EIISVO — PKM No. 283): This Agreement, its Amendments, Invoices, and Acceptance Certificates are registered in the Unified Electronic System of Foreign Trade Operations (contract.customs.uz). Client acknowledges that full export proceeds must be credited within 180 calendar days from the date of each signed Acceptance Certificate.",
        ],
    )
    _add_section(
        doc,
        "3. ACCEPTANCE, AI CLAUSE & INTELLECTUAL PROPERTY / ПРИЕМКА, ИИ И ПРАВА ИС",
        [
            "3.1. Client shall review delivered milestones and sign the Acceptance Certificate (Act) within 5 (five) business days or provide specific written defects. Absence of written objections within 5 business days constitutes deemed acceptance.",
            "3.2. AI/LLM Clause: Third-party AI API token consumption and cloud hosting fees are billed separately or paid directly by Client. Probabilistic AI outputs are evaluated against mutually agreed acceptance benchmarks.",
            "3.3. Intellectual Property / Исключительные права: Exclusive copyright and IP rights to custom source code created under this Agreement transfer to Client upon Contractor's receipt of 100% of applicable fees in cleared funds.",
        ],
    )
    _add_section(
        doc,
        "4. CONFIDENTIALITY, LIABILITY & GOVERNING LAW / КОНФИДЕНЦИАЛЬНОСТЬ И ПРАВО",
        [
            "4.1. Both Parties shall maintain strict confidentiality for 3 (three) years and prohibit using confidential client data to train public AI models.",
            "4.2. Aggregate liability of Contractor shall not exceed the fees actually received during the preceding three (3) months. Late payment penalty: 0.1% per day (capped at 10%).",
            "4.3. Governing Law & Disputes: Laws of the Republic of Uzbekistan. Disputes not resolved within 15 days shall be submitted to the Tashkent Interdistrict Economic Court (or TIAC arbitration if mutually elected). In case of discrepancy between English and Russian texts, the English version prevails for international interpretation and Russian for Uzbek banking/customs compliance.",
        ],
    )
    _add_requisites_table(
        doc,
        "5. BANK DETAILS & SIGNATURES / РЕКВИЗИТЫ И ПОДПИСИ",
        "CONTRACTOR / ИСПОЛНИТЕЛЬ (UZBEKISTAN)",
        [
            "{{ company_name }}",
            "Address: {{ company_address }}",
            "TIN / INN: {{ company_inn }} | OKED: {{ company_oked }}",
            "Bank: {{ company_bank_name }}",
            "Account ({{ currency }}): {{ company_bank_account }}",
            "MFO / SWIFT: {{ company_mfo }}",
            "Director: {{ company_director }}",
            "",
            "Signature: _______________________",
        ],
        "CLIENT / ЗАКАЗЧИК (FOREIGN)",
        [
            "{{ client_name }}",
            "Address: {{ client_address }}",
            "Reg. / Tax ID: {{ client_inn }}",
            "Bank: {{ client_bank_name }}",
            "Account / IBAN / SWIFT: {{ client_bank_account }}",
            "MFO / BIC: {{ client_mfo }}",
            "Signatory: {{ client_director }}",
            "",
            "Signature: _______________________",
        ],
    )
    doc.save(TEMPLATES_DIR / "client" / "export_it_en_ru.docx")


def _build_act_avr() -> None:
    doc = _new_legal_doc("АКТ СДАЧИ-ПРИЕМКИ ВЫПОЛНЕННЫХ РАБОТ (АВР) № {{ contract_number }}", "по проекту «{{ project_name }}»")
    _add_city_date_bar(doc, "г. Ташкент", "{{ contract_date }}")
    _add_preamble(
        doc,
        "Мы, нижеподписавшиеся, {{ company_name }} (ИНН: {{ company_inn }}), именуемое «Исполнитель», в лице "
        "{{ company_director }}, и {{ client_name }} (ИНН: {{ client_inn }}), именуемое «Заказчик», в лице "
        "{{ client_director }}, составили настоящий Акт о том, что Исполнитель надлежащим образом выполнил, "
        "а Заказчик принял следующие работы/услуги:",
    )
    tbl = doc.add_table(rows=2, cols=5)
    tbl.style = "Table Grid"
    headers = ["№", "Наименование работ / этапа", "Сумма без НДС", "НДС", "Итого к оплате"]
    for i, h in enumerate(headers):
        c = tbl.cell(0, i)
        _shade_cell(c, "ECEFF4")
        _set_cell_margins(c)
        r = c.paragraphs[0].add_run(h)
        r.bold = True
    row_vals = ["1", "{{ scope_summary }} ({{ project_name }})", "{{ net_formatted }}", "{{ vat_formatted }}", "{{ gross_formatted }}"]
    for i, v in enumerate(row_vals):
        c = tbl.cell(1, i)
        _set_cell_margins(c)
        c.paragraphs[0].text = v

    doc.add_paragraph("")
    _add_section(
        doc,
        "ИТОГИ ПРИЕМКИ",
        [
            "1. Всего выполнено и принято работ на сумму: {{ gross_formatted }} ({{ gross_in_words_ru }}), {{ vat_note_ru }}.",
            "2. Работы выполнены в полном объеме, в установленные сроки и с надлежащим качеством. Заказчик претензий к Исполнителю не имеет.",
            "3. Настоящий Акт является основанием для выставления/подтверждения электронного счета-фактуры (ЭСФ) в системе Didox и проведения окончательного расчета.",
        ],
    )
    _add_requisites_table(
        doc,
        "ПОДПИСИ СТОРОН",
        "СДАЛ (ИСПОЛНИТЕЛЬ)",
        ["{{ company_name }}", "ИНН: {{ company_inn }}", "Директор: {{ company_director }}", "", "Подпись: ___________________  М.П. / E-IMZO"],
        "ПРИНЯЛ (ЗАКАЗЧИК)",
        ["{{ client_name }}", "ИНН: {{ client_inn }}", "Руководитель: {{ client_director }}", "", "Подпись: ___________________  М.П. / E-IMZO"],
    )
    doc.save(TEMPLATES_DIR / "client" / "act_avr_ru.docx")


def _build_employment_ru() -> None:
    doc = _new_legal_doc(
        "ТРУДОВОЙ ДОГОВОР № {{ contract_number }}",
        "(Трудовой кодекс РУз от 28.10.2022, ст. 22, 24, 104, 111, 129, 217, 253, 256, 452–463; ПКМ № 758 от 14.11.2024)",
    )
    _add_city_date_bar(doc, "г. Ташкент", "{{ contract_date }}")
    _add_preamble(
        doc,
        "{{ company_name }} (ИНН: {{ company_inn }}), именуемое в дальнейшем «Работодатель», в лице руководителя "
        "({{ company_director }}), действующего на основании Устава, с одной стороны, и гражданин(ка) {{ employee_name }} "
        "(Паспорт/ID и ПИНФЛ: {{ employee_id_number }}), именуемый(ая) в дальнейшем «Работник», с другой стороны, "
        "заключили настоящий Трудовой договор в соответствии с Трудовым кодексом Республики Узбекистан:",
    )
    _add_section(
        doc,
        "1. ОБЯЗАТЕЛЬНЫЕ УСЛОВИЯ ТРУДОВОГО ДОГОВОРА (ст. 104 ТК РУз)",
        [
            "1.1. Место работы: {{ company_name }}, {{ company_address }}. Формат работы: {{ work_format }} (при дистанционной или комбинированной работе применяются положения ст. 452–463 ТК РУз).",
            "1.2. Трудовая функция (должность): {{ employee_position }}. Работа по настоящему договору является для Работника основным местом работы.",
            "1.3. Характеристика условий труда (ст. 104 ТК РУз): нормальные (оптимальные/допустимые) офисные условия труда, без вредных и опасных производственных факторов.",
            "1.4. Дата начала работы: {{ start_date }}. Испытательный срок (ст. 129 ТК РУз): {{ probation_period }}.",
            "1.5. Срок действия договора (ст. 110–111 ТК РУз): {{ contract_term }} (срочный трудовой договор не может превышать 3 лет).",
        ],
    )
    _add_section(
        doc,
        "2. РЕЖИМ РАБОЧЕГО ВРЕМЕНИ И ВРЕМЕНИ ОТДЫХА",
        [
            "2.1. Работнику устанавливается 40-часовая 5-дневная рабочая неделя (понедельник–пятница, 8 часов в день; перерыв для отдыха и питания — 1 час, не включаемый в рабочее время; выходные дни — суббота и воскресенье).",
            "2.2. Ежегодный основной оплачиваемый трудовой отпуск предоставляется продолжительностью 21 (двадцать один) календарный день (ст. 217 ТК РУз). Очередность предоставления отпусков определяется графиком отпусков.",
        ],
    )
    _add_section(
        doc,
        "3. ОПЛАТА ТРУДА И НАЛОГООБЛОЖЕНИЕ (ст. 253, 256 ТК РУз)",
        [
            "3.1. За выполнение трудовых обязанностей Работнику устанавливается ежемесячный должностной оклад в национальной валюте Республики Узбекистан (UZS) в размере {{ gross_formatted }} ({{ gross_in_words_ru }}) до удержания НДФЛ (gross).",
            "3.2. Выплата заработной платы производится исключительно в национальной валюте (UZS) не реже двух раз в месяц (ст. 253 ТК РУз): аванс — 20-го числа текущего месяца, окончательный расчет — 5-го числа месяца, следующего за расчетным, путем перечисления на банковскую карту Работника.",
            "3.3. Удержание и перечисление НДФЛ (7,5% при действии налоговой льготы резидента IT Park РУз либо 12% в общем режиме, включая 0,1% на ИНПС) осуществляется Работодателем как налоговым агентом.",
            "3.4. Стимулирующие выплаты (премии, бонусы, надбавки) могут устанавливаться приказом руководителя в соответствии с локальными актами Работодателя.",
        ],
    )
    _add_section(
        doc,
        "4. ПРАВА И ОБЯЗАННОСТИ РАБОТНИКА (ст. 22 ТК РУз)",
        [
            "4.1. Работник обязан: добросовестно исполнять должностные обязанности и законные распоряжения руководства; соблюдать Правила внутреннего трудового распорядка, трудовую дисциплину, требования охраны труда, пожарной и информационной безопасности; бережно относиться к имуществу и корпоративной технике Работодателя.",
            "4.2. Работник имеет право на своевременную и полную выплату заработной платы, безопасные условия труда, ежегодный оплачиваемый отпуск, обязательное социальное страхование и защиту своих трудовых прав в соответствии с ТК РУз.",
        ],
    )
    _add_section(
        doc,
        "5. ПРАВА И ОБЯЗАННОСТИ РАБОТОДАТЕЛЯ И ОХРАНА ТРУДА (ст. 24 ТК РУз)",
        [
            "5.1. Работодатель обязан: организовать труд Работника, обеспечить оборудованным рабочим местом и безопасными условиями труда (проведение вводного и периодического инструктажа по охране труда); ознакомить Работника с локальными актами и должностной инструкцией; своевременно выплачивать заработную плату и перечислять налоги.",
            "5.2. Работодатель имеет право требовать надлежащего исполнения трудовых обязанностей, поощрять Работника и применять меры дисциплинарной ответственности в порядке, установленном ТК РУз.",
        ],
    )
    _add_section(
        doc,
        "6. СЛУЖЕБНЫЕ ПРОИЗВЕДЕНИЯ (IP), КОНФИДЕНЦИАЛЬНОСТЬ И МАТОТВЕТСТВЕННОСТЬ",
        [
            "6.1. Исключительные права (IP): все программы для ЭВМ, исходный код, дизайн, базы данных, промпты, модели ИИ и документация, созданные Работником при исполнении трудовых обязанностей, являются служебными произведениями. Исключительные имущественные права на них принадлежат Работодателю в полном объеме с момента создания (авторское вознаграждение включено в должностной оклад).",
            "6.2. Конфиденциальность: Работник обязуется не разглашать коммерческую тайну Работодателя и его клиентов (Закон РУз № ЗРУ-374) и персональные данные (№ ЗРУ-547) в течение срока действия договора и 3 (трех) лет после его прекращения, а также не загружать конфиденциальные данные в публичные AI-сервисы.",
            "6.3. Материальная ответственность: передача корпоративного ноутбука и оборудования оформляется актом приема-передачи; стороны несут материальную ответственность в пределах, установленных главой 19 ТК РУз.",
        ],
    )
    _add_section(
        doc,
        "7. ИЗМЕНЕНИЕ, ПРЕКРАЩЕНИЕ И РЕГИСТРАЦИЯ В MY.MEHNAT.UZ",
        [
            "7.1. Изменение условий настоящего договора допускается по письменному соглашению Сторон. Прекращение договора осуществляется по основаниям и в порядке, предусмотренным Трудовым кодексом РУз (включая ст. 157 — соглашение сторон, ст. 160 — инициатива работника, ст. 161 — инициатива работодателя).",
            "7.2. Настоящий договор составлен в двух экземплярах, имеющих равную юридическую силу (по одному для каждой Стороны). Работодатель регистрирует договор в Единой национальной системе труда (my.mehnat.uz) в течение 5 (пяти) рабочих дней с даты подписания.",
        ],
    )
    _add_requisites_table(
        doc,
        "8. РЕКВИЗИТЫ И ПОДПИСИ СТОРОН",
        "РАБОТОДАТЕЛЬ",
        [
            "{{ company_name }}",
            "Адрес: {{ company_address }}",
            "ИНН: {{ company_inn }} | ОКЭД: {{ company_oked }}",
            "Р/с: {{ company_bank_account }}",
            "Банк: {{ company_bank_name }} | МФО: {{ company_mfo }}",
            "Руководитель: {{ company_director }}",
            "",
            "Подпись: _______________________  М.П.",
        ],
        "РАБОТНИК",
        [
            "{{ employee_name }}",
            "Паспорт/ID и ПИНФЛ: {{ employee_id_number }}",
            "Адрес проживания: {{ employee_address }}",
            "Должность: {{ employee_position }}",
            "",
            "Подпись: _______________________",
            "Экземпляр договора получил(а): __________",
        ],
    )
    doc.save(TEMPLATES_DIR / "hr" / "employment_ru.docx")


def _build_firing_mutual_ru() -> None:
    doc = _new_legal_doc(
        "СОГЛАШЕНИЕ О ПРЕКРАЩЕНИИ ТРУДОВОГО ДОГОВОРА ПО СОГЛАШЕНИЮ СТОРОН № {{ contract_number }}",
        "(в соответствии со ст. 157, 171, 172 Трудового кодекса Республики Узбекистан)",
    )
    _add_city_date_bar(doc, "г. Ташкент", "{{ contract_date }}")
    _add_preamble(
        doc,
        "{{ company_name }} (ИНН: {{ company_inn }}), именуемое «Работодатель», в лице {{ company_director }}, "
        "и {{ employee_name }} (должность: {{ employee_position }}, Паспорт/ПИНФЛ: {{ employee_id_number }}), "
        "именуемый(ая) «Работник», пришли к взаимному согласию и заключили настоящее Соглашение:",
    )
    _add_section(
        doc,
        "1. УСЛОВИЯ ПРЕКРАЩЕНИЯ И ОКОНЧАТЕЛЬНЫЙ РАСЧЕТ",
        [
            "1.1. Трудовой договор между Работодателем и Работником прекращается по соглашению сторон на основании статьи 157 Трудового кодекса РУз. Последним рабочим днем и датой прекращения трудового договора является {{ termination_date }}.",
            "1.2. В день прекращения трудового договора (ст. 172 ТК РУз) Работодатель производит полный окончательный расчет, включающий заработную плату за фактически отработанное время и денежную компенсацию за все неиспользованные дни ежегодного отпуска в общей сумме {{ gross_formatted }} ({{ gross_in_words_ru }}), за вычетом установленных налогов.",
            "1.3. Не позднее {{ termination_date }} Работник обязуется передать по акту всю корпоративную технику, исходный код, рабочие файлы и учетные записи (Git, облако, почта, Telegram/Slack-доступы).",
            "1.4. Обязательства Работника о неразглашении конфиденциальной информации (NDA) и подтверждение принадлежности Работодателю всех исключительных прав (IP) на созданные служебные произведения сохраняют полную силу после увольнения.",
            "1.5. После проведения окончательного расчета Стороны подтверждают отсутствие взаимных финансовых, трудовых и иных претензий.",
            "1.6. Обязательная регистрация: Работодатель регистрирует прекращение трудового договора в ЕНСТ (my.mehnat.uz) в течение 3 (трех) рабочих дней и выдает Работнику копию приказа в день увольнения.",
        ],
    )
    _add_requisites_table(
        doc,
        "2. ПОДПИСИ СТОРОН",
        "РАБОТОДАТЕЛЬ",
        ["{{ company_name }}", "ИНН: {{ company_inn }}", "Директор: {{ company_director }}", "", "Подпись: ___________________  М.П."],
        "РАБОТНИК",
        ["{{ employee_name }}", "ПИНФЛ/Паспорт: {{ employee_id_number }}", "", "Подпись: ___________________", "Копию приказа и расчет получил(а): ________"],
    )
    doc.save(TEMPLATES_DIR / "hr" / "firing_mutual_ru.docx")


def _build_office_rental_ru() -> None:
    doc = _new_legal_doc(
        "ДОГОВОР АРЕНДЫ НЕЖИЛОГО ПОМЕЩЕНИЯ № {{ contract_number }}",
        "(ГК РУз ст. 535–579; обязательная регистрация в E-Ijara — ijara.soliq.uz по ПКМ № 150)",
    )
    _add_city_date_bar(doc, "г. Ташкент", "{{ contract_date }}")
    _add_preamble(
        doc,
        "{{ client_name }} (ИНН: {{ client_inn }}), именуемое в дальнейшем «Арендодатель», в лице {{ client_director }}, "
        "и {{ company_name }} (ИНН: {{ company_inn }}), именуемое в дальнейшем «Арендатор», в лице {{ company_director }}, "
        "заключили настоящий Договор аренды нежилого (офисного) помещения:",
    )
    _add_section(
        doc,
        "1. ПРЕДМЕТ ДОГОВОРА И СРОК АРЕНДЫ",
        [
            "1.1. Арендодатель передает, а Арендатор принимает во временное возмездное пользование нежилое офисное помещение: {{ scope_summary }}, расположенное по адресу: {{ client_address }}.",
            "1.2. Передача помещения оформляется Актом приема-передачи. Срок действия аренды: {{ delivery_timeline }}.",
            "1.3. Обязательная налоговая регистрация: Арендодатель регистрирует настоящий Договор в электронной системе налоговых органов E-Ijara (ijara.soliq.uz), а Арендатор подтверждает его своей ЭЦП (E-IMZO) в соответствии с ПКМ РУз № 150.",
        ],
    )
    _add_section(
        doc,
        "2. АРЕНДНАЯ ПЛАТА, КОММУНАЛЬНЫЕ УСЛУГИ И ЭСФ",
        [
            "2.1. Ежемесячная арендная плата составляет {{ gross_formatted }} ({{ gross_in_words_ru }}), {{ vat_note_ru }}.",
            "2.2. Оплата производится безналичным перечислением ежемесячно не позднее 5-го числа текущего месяца. Ежемесячно Арендодатель выставляет ЭСФ в системе Didox.",
            "2.3. Коммунальные и эксплуатационные расходы (электроэнергия, интернет, охрана) оплачиваются согласно отдельным счетам или включены в арендную плату в соответствии с соглашением Сторон.",
        ],
    )
    _add_section(
        doc,
        "3. ПРАВА, ОТВЕТСТВЕННОСТЬ И РАСТОРЖЕНИЕ",
        [
            "3.1. Арендатор использует помещение исключительно под офис IT-компании, поддерживает его в исправном состоянии и не производит перепланировку без письменного согласия Арендодателя.",
            "3.2. Любая из Сторон вправе досрочно расторгнуть Договор с письменным уведомлением другой Стороны не менее чем за 30 (тридцать) календарных дней, с обязательным отражением расторжения в системе ijara.soliq.uz.",
            "3.3. Споры разрешаются в Ташкентском межрайонном экономическом суде. Подписание через Didox/E-Ijara с ЭЦП (E-IMZO) имеет полную юридическую силу.",
        ],
    )
    _add_requisites_table(
        doc,
        "4. РЕКВИЗИТЫ И ПОДПИСИ СТОРОН",
        "АРЕНДАТОР",
        [
            "{{ company_name }}",
            "Адрес: {{ company_address }}",
            "ИНН: {{ company_inn }}",
            "Р/с: {{ company_bank_account }}",
            "Банк: {{ company_bank_name }} | МФО: {{ company_mfo }}",
            "Директор: {{ company_director }}",
            "",
            "Подпись: _______________________  М.П. / E-IMZO",
        ],
        "АРЕНДОДАТЕЛЬ",
        [
            "{{ client_name }}",
            "Адрес: {{ client_address }}",
            "ИНН: {{ client_inn }}",
            "Р/с: {{ client_bank_account }}",
            "Банк: {{ client_bank_name }} | МФО: {{ client_mfo }}",
            "Руководитель: {{ client_director }}",
            "",
            "Подпись: _______________________  М.П. / E-IMZO",
        ],
    )
    doc.save(TEMPLATES_DIR / "ops" / "office_rental_ru.docx")


def build_all_templates() -> None:
    for sub in ("client", "hr", "ops"):
        (TEMPLATES_DIR / sub).mkdir(parents=True, exist_ok=True)

    _build_nda_ru()
    _build_nda_en()
    _build_nda_uz()
    _build_dev_contract_ru(is_nds=True)
    _build_dev_contract_ru(is_nds=False)
    _build_export_contract()
    _build_act_avr()
    _build_employment_ru()
    _build_firing_mutual_ru()
    _build_office_rental_ru()

    manifest = {
        "version": "2.0.0",
        "note": "Production-grade Uzbekistan legal templates (Civil Code, Tax Code, Labor Code 2023, ZRU-374, ZRU-547, ZRU-793, IT Park UP-157/PP-388). Still recommended: one-time review by your Tashkent IT lawyer.",
        "templates": [
            {
                "id": "nda_ru",
                "path": "client/nda_ru.docx",
                "category": "client",
                "lang": "ru",
                "tax_mode": "NONE",
                "title": "Mutual NDA — Full Legal Version (Russian, ZRU-374 & ZRU-547)",
            },
            {
                "id": "nda_en",
                "path": "client/nda_en.docx",
                "category": "client",
                "lang": "en",
                "tax_mode": "NONE",
                "title": "Mutual NDA — Full Legal Version (English, Uzbekistan Law)",
            },
            {
                "id": "nda_uz",
                "path": "client/nda_uz.docx",
                "category": "client",
                "lang": "uz",
                "tax_mode": "NONE",
                "title": "O'zaro Maxfiylik Kelishuvi (NDA — Uzbek Latin, O'RQ-374)",
            },
            {
                "id": "dev_nds_ru",
                "path": "client/dev_nds_ru.docx",
                "category": "client",
                "lang": "ru",
                "tax_mode": "NDS_12",
                "title": "Software & AI Development Contract (Local, 12% NDS / VAT)",
            },
            {
                "id": "dev_itpark_ru",
                "path": "client/dev_itpark_ru.docx",
                "category": "client",
                "lang": "ru",
                "tax_mode": "IT_PARK_EXEMPT",
                "title": "Software & AI Development Contract (Local, IT Park Exempt / Non-NDS)",
            },
            {
                "id": "export_it_en_ru",
                "path": "client/export_it_en_ru.docx",
                "category": "client",
                "lang": "en_ru",
                "tax_mode": "EXPORT_0",
                "title": "Foreign Export IT Services Contract (Bilingual EN/RU, E-Kontrakt / EIISVO)",
            },
            {
                "id": "act_avr_ru",
                "path": "client/act_avr_ru.docx",
                "category": "client",
                "lang": "ru",
                "tax_mode": "ANY",
                "title": "Act of Completed Works (АВР — Full Formal Version)",
            },
            {
                "id": "employment_ru",
                "path": "hr/employment_ru.docx",
                "category": "hr",
                "lang": "ru",
                "tax_mode": "NONE",
                "title": "Employment Contract (Labor Code 2023 Art. 104 + Remote + IP)",
            },
            {
                "id": "firing_mutual_ru",
                "path": "hr/firing_mutual_ru.docx",
                "category": "hr",
                "lang": "ru",
                "tax_mode": "NONE",
                "title": "Termination by Mutual Agreement (Labor Code Art. 157 & 172)",
            },
            {
                "id": "office_rental_ru",
                "path": "ops/office_rental_ru.docx",
                "category": "ops",
                "lang": "ru",
                "tax_mode": "ANY",
                "title": "Commercial Office Lease Agreement (E-Ijara / PKM No. 150)",
            },
        ],
    }
    (TEMPLATES_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated {len(manifest['templates'])} upgraded production templates in {TEMPLATES_DIR}")


if __name__ == "__main__":
    build_all_templates()
