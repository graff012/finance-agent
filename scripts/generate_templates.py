"""Generate 8 clean, Uzbekistan-compliant starter .docx templates with docxtpl Jinja2 tags."""
from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = ROOT / "templates"


def _new_doc(title: str, subtitle: str = "") -> Document:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Arial"
    style.font.size = Pt(10.5)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(title)
    run.bold = True
    run.font.size = Pt(13)

    if subtitle:
        p2 = doc.add_paragraph()
        p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r2 = p2.add_run(subtitle)
        r2.italic = True
        r2.font.size = Pt(10)
    return doc


def _add_header_line(doc: Document, city_left: str = "г. Ташкент", date_right: str = "{{ contract_date }}") -> None:
    tbl = doc.add_table(rows=1, cols=2)
    tbl.cell(0, 0).text = city_left
    p_right = tbl.cell(0, 1).paragraphs[0]
    p_right.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_right.text = date_right
    doc.add_paragraph("")


def _add_section(doc: Document, heading: str, paragraphs: list[str]) -> None:
    p = doc.add_paragraph()
    r = p.add_run(heading)
    r.bold = True
    for text in paragraphs:
        doc.add_paragraph(text)


def _add_requisites_table(doc: Document, left_title: str, left_body: str, right_title: str, right_body: str) -> None:
    p = doc.add_paragraph()
    r = p.add_run("РЕКВИЗИТЫ И ПОДПИСИ СТОРОН / DETAILS AND SIGNATURES")
    r.bold = True
    tbl = doc.add_table(rows=2, cols=2)
    tbl.style = "Table Grid"
    tbl.cell(0, 0).text = left_title
    tbl.cell(0, 1).text = right_title
    tbl.cell(1, 0).text = left_body
    tbl.cell(1, 1).text = right_body


def build_all_templates() -> None:
    for sub in ("client", "hr", "ops"):
        (TEMPLATES_DIR / sub).mkdir(parents=True, exist_ok=True)

    # 1. Local Software Dev Contract — 12% NDS
    doc = _new_doc("ДОГОВОР № {{ contract_number }}", "на разработку программного обеспечения (с НДС 12%)")
    _add_header_line(doc)
    doc.add_paragraph(
        "{{ company_name }}, именуемое в дальнейшем «Исполнитель», в лице {{ company_director }}, "
        "действующего на основании Устава, с одной стороны, и {{ client_name }} (ИНН: {{ client_inn }}), "
        "именуемое в дальнейшем «Заказчик», в лице {{ client_director }}, действующего на основании Устава, "
        "с другой стороны, заключили настоящий Договор в соответствии с Гражданским кодексом Республики Узбекистан:"
    )
    _add_section(
        doc,
        "1. ПРЕДМЕТ ДОГОВОРА",
        [
            "1.1. Исполнитель обязуется выполнить работы по разработке и внедрению программного обеспечения по проекту «{{ project_name }}» согласно Техническому заданию (Приложение №1), а Заказчик обязуется принять и оплатить результаты работ.",
            "1.2. Краткое описание работ: {{ scope_summary }}.",
            "1.3. Срок выполнения работ: {{ delivery_timeline }}.",
        ],
    )
    _add_section(
        doc,
        "2. СТОИМОСТЬ РАБОТ И ПОРЯДОК РАСЧЕТОВ (С НДС 12%)",
        [
            "2.1. Общая стоимость работ по настоящему Договору составляет {{ gross_formatted }} ({{ gross_in_words_ru }}), в том числе НДС 12% — {{ vat_formatted }} (сумма без НДС: {{ net_formatted }}).",
            "2.2. График оплаты: {{ milestones_text }}.",
            "2.3. Оплата производится в национальной валюте (UZS) путем безналичного перечисления на расчетный счет Исполнителя в течение 5 (пяти) банковских дней с даты выставления счета на оплату. При выражении цены в валюте расчет производится по курсу ЦБ РУз на дату оплаты.",
            "2.4. По завершении каждого этапа Исполнитель выставляет электронный счет-фактуру (ЭСФ) и Акт выполненных работ (АВР) через систему ЭДО Didox.",
        ],
    )
    _add_section(
        doc,
        "3. ПРИЕМКА РАБОТ И ИНТЕЛЛЕКТУАЛЬНЫЕ ПРАВА (IP)",
        [
            "3.1. Заказчик обязан подписать АВР/ЭСФ в Didox в течение 5 (пяти) рабочих дней либо направить мотивированный письменный отказ. При отсутствии замечаний в указанный срок работы считаются принятыми в полном объеме.",
            "3.2. Исключительные имущественные права на разработанный исходный код и документацию переходят к Заказчику с момента полной (100%) оплаты стоимости соответствующих работ по Договору.",
            "3.3. Для модулей на базе ИИ (LLM/AI-агентов) стороны признают вероятностный характер моделей; приемка осуществляется по согласованным критериям качества, а расходы на сторонние API/облако оплачиваются отдельно, если иное не указано в Спецификации.",
        ],
    )
    _add_section(
        doc,
        "4. ОТВЕТСТВЕННОСТЬ И КОНФИДЕНЦИАЛЬНОСТЬ",
        [
            "4.1. При просрочке оплаты Заказчик уплачивает пеню в размере 0,4% от просроченной суммы за каждый день просрочки, но не более 50% от суммы просроченного платежа (Закон РУз о договорно-правовой базе).",
            "4.2. Стороны обязуются сохранять конфиденциальность коммерческой и технической информации в течение 3 (трех) лет.",
            "4.3. Споры разрешаются путем переговоров, а при недостижении согласия — в Ташкентском межрайонном экономическом суде.",
        ],
    )
    _add_requisites_table(
        doc,
        "ИСПОЛНИТЕЛЬ",
        "{{ company_name }}\nАдрес: {{ company_address }}\nИНН: {{ company_inn }}\nР/с: {{ company_bank_account }}\nБанк: {{ company_bank_name }}\nМФО: {{ company_mfo }}\nДиректор: {{ company_director }}\nПодпись: _______________",
        "ЗАКАЗЧИК",
        "{{ client_name }}\nАдрес: {{ client_address }}\nИНН: {{ client_inn }}\nР/с: {{ client_bank_account }}\nБанк: {{ client_bank_name }}\nМФО: {{ client_mfo }}\nРуководитель: {{ client_director }}\nПодпись: _______________",
    )
    doc.save(TEMPLATES_DIR / "client" / "dev_nds_ru.docx")

    # 2. Local Software Dev Contract — IT Park Exempt (Non-NDS)
    doc = _new_doc("ДОГОВОР № {{ contract_number }}", "на разработку программного обеспечения (без НДС — Резидент IT Park)")
    _add_header_line(doc)
    doc.add_paragraph(
        "{{ company_name }} (Резидент Технологического парка программных продуктов и информационных технологий — IT Park РУз), "
        "именуемое в дальнейшем «Исполнитель», в лице {{ company_director }}, и {{ client_name }} (ИНН: {{ client_inn }}), "
        "именуемое в дальнейшем «Заказчик», в лице {{ client_director }}, заключили настоящий Договор:"
    )
    _add_section(
        doc,
        "1. ПРЕДМЕТ ДОГОВОРА",
        [
            "1.1. Исполнитель обязуется выполнить работы по разработке/внедрению ПО по проекту «{{ project_name }}» (ОКЭД {{ company_oked }}), а Заказчик — принять и оплатить их.",
            "1.2. Состав работ: {{ scope_summary }}. Срок: {{ delivery_timeline }}.",
        ],
    )
    _add_section(
        doc,
        "2. СТОИМОСТЬ И ОПЛАТА (БЕЗ НДС — ЛЬГОТА IT PARK)",
        [
            "2.1. Общая стоимость работ составляет {{ gross_formatted }} ({{ gross_in_words_ru }}), без НДС (Исполнитель является резидентом IT Park РУз и освобожден от уплаты НДС согласно законодательству РУз).",
            "2.2. График платежей: {{ milestones_text }}.",
            "2.3. Закрывающие документы (ЭСФ и АВР с отметкой «Без НДС — льгота IT Park») оформляются в системе Didox.",
        ],
    )
    _add_section(
        doc,
        "3. ПРИЕМКА, IP И ОТВЕТСТВЕННОСТЬ",
        [
            "3.1. Срок приемки АВР в Didox — 5 рабочих дней. Исключительные права на код переходят Заказчику после 100% оплаты.",
            "3.2. Пеня за просрочку платежа — 0,4% за каждый день просрочки, но не более 50% от суммы долга.",
        ],
    )
    _add_requisites_table(
        doc,
        "ИСПОЛНИТЕЛЬ (IT PARK RESIDENT)",
        "{{ company_name }}\nАдрес: {{ company_address }}\nИНН: {{ company_inn }}\nР/с: {{ company_bank_account }}\nБанк: {{ company_bank_name }}\nМФО: {{ company_mfo }}\nДиректор: {{ company_director }}\nПодпись: _______________",
        "ЗАКАЗЧИК",
        "{{ client_name }}\nАдрес: {{ client_address }}\nИНН: {{ client_inn }}\nР/с: {{ client_bank_account }}\nБанк: {{ client_bank_name }}\nМФО: {{ client_mfo }}\nРуководитель: {{ client_director }}\nПодпись: _______________",
    )
    doc.save(TEMPLATES_DIR / "client" / "dev_itpark_ru.docx")

    # 3. Foreign Export IT Services Contract (Bilingual EN/RU — E-Kontrakt / EIISVO ready)
    doc = _new_doc(
        "EXPORT IT SERVICES AGREEMENT / ЭКСПОРТНЫЙ КОНТРАКТ № {{ contract_number }}",
        "Bilingual Software & AI Development Export Contract (E-Kontrakt / EIISVO Compliant)",
    )
    _add_header_line(doc, "Tashkent, Uzbekistan / г. Ташкент", "{{ contract_date }}")
    doc.add_paragraph(
        "{{ company_name }}, a legal entity registered in the Republic of Uzbekistan (TIN/INN: {{ company_inn }}), "
        "represented by {{ company_director }} ('Contractor'), and {{ client_name }}, registered at {{ client_address }}, "
        "represented by {{ client_director }} ('Client'), enter into this Export IT Services Agreement:"
    )
    _add_section(
        doc,
        "1. SUBJECT & DELIVERABLES / ПРЕДМЕТ КОНТРАКТА",
        [
            "1.1. Contractor shall provide remote software/AI development services for project '{{ project_name }}': {{ scope_summary }}.",
            "1.2. Delivery timeline / Срок оказания услуг: {{ delivery_timeline }}. Services are delivered electronically outside Uzbekistan.",
        ],
    )
    _add_section(
        doc,
        "2. CONTRACT VALUE, CURRENCY & PAYMENT / ЦЕНА И ОПЛАТА",
        [
            "2.1. Total Contract Value: {{ gross_formatted }} ({{ gross_in_words_en }} / {{ gross_in_words_ru }}), VAT 0% (Export of IT Services from Uzbekistan).",
            "2.2. Payment Schedule / График платежей: {{ milestones_text }}.",
            "2.3. All payments shall be made via international bank wire (SWIFT) in {{ currency }} within 10 banking days of Invoice & Acceptance Act.",
            "2.4. Currency Control Notice (Uzbekistan): This Agreement is subject to registration in the Unified Electronic System of Foreign Trade Operations (contract.customs.uz / E-Kontrakt). Payment receipt is tracked within 180 calendar days from Acceptance Act signing.",
        ],
    )
    _add_section(
        doc,
        "3. INTELLECTUAL PROPERTY & CONFIDENTIALITY / ПРАВА ИС И КОНФИДЕНЦИАЛЬНОСТЬ",
        [
            "3.1. Exclusive intellectual property rights to custom deliverables transfer to Client upon receipt of 100% of applicable fees.",
            "3.2. Both Parties maintain strict confidentiality for 3 years. Governing law: Republic of Uzbekistan (or agreed arbitration).",
        ],
    )
    _add_requisites_table(
        doc,
        "CONTRACTOR / ИСПОЛНИТЕЛЬ (UZBEKISTAN)",
        "{{ company_name }}\nAddress: {{ company_address }}\nINN: {{ company_inn }}\nBank: {{ company_bank_name }}\nAccount / SWIFT: {{ company_bank_account }}\nDirector: {{ company_director }}\nSignature: _______________",
        "CLIENT / ЗАКАЗЧИК (FOREIGN)",
        "{{ client_name }}\nAddress: {{ client_address }}\nReg / Tax ID: {{ client_inn }}\nBank / SWIFT: {{ client_bank_name }} / {{ client_bank_account }}\nRepresentative: {{ client_director }}\nSignature: _______________",
    )
    doc.save(TEMPLATES_DIR / "client" / "export_it_en_ru.docx")

    # 4. Mutual NDA (RU)
    doc = _new_doc("СОГЛАШЕНИЕ О КОНФИДЕНЦИАЛЬНОСТИ (NDA) № {{ contract_number }}", "Взаимное соглашение о неразглашении информации")
    _add_header_line(doc)
    doc.add_paragraph(
        "{{ company_name }} (ИНН: {{ company_inn }}) в лице {{ company_director }} и {{ client_name }} (ИНН: {{ client_inn }}) "
        "в лице {{ client_director }} заключили настоящее Соглашение в рамках проекта «{{ project_name }}»:"
    )
    _add_section(
        doc,
        "1. КОНФИДЕНЦИАЛЬНАЯ ИНФОРМАЦИЯ И ОБЯЗАТЕЛЬСТВА",
        [
            "1.1. Конфиденциальной признается любая техническая, коммерческая, финансовая информация, ТЗ, исходный код, доступы, базы данных и персональные данные, переданные сторонами друг другу.",
            "1.2. Принимающая сторона обязуется не разглашать информацию третьим лицам и использовать её исключительно для оценки и реализации проекта «{{ project_name }}».",
            "1.3. Срок действия обязательств о неразглашении — 3 (три) года с момента подписания настоящего Соглашения.",
            "1.4. В случае нарушения виновная сторона возмещает документально подтвержденный реальный ущерб в соответствии с ГК РУз.",
        ],
    )
    _add_requisites_table(
        doc,
        "СТОРОНА 1",
        "{{ company_name }}\nИНН: {{ company_inn }}\nДиректор: {{ company_director }}\nПодпись: _______________",
        "СТОРОНА 2",
        "{{ client_name }}\nИНН: {{ client_inn }}\nРуководитель: {{ client_director }}\nПодпись: _______________",
    )
    doc.save(TEMPLATES_DIR / "client" / "nda_ru.docx")

    # 5. Act of Completed Works (АВР)
    doc = _new_doc("АКТ ВЫПОЛНЕННЫХ РАБОТ (АВР) № {{ contract_number }}", "к Договору по проекту «{{ project_name }}»")
    _add_header_line(doc)
    doc.add_paragraph(
        "Настоящий Акт составлен между {{ company_name }} (Исполнитель) и {{ client_name }} (ИНН: {{ client_inn }}, Заказчик) "
        "в том, что Исполнитель выполнил, а Заказчик принял следующие работы/этап:"
    )
    tbl = doc.add_table(rows=2, cols=4)
    tbl.style = "Table Grid"
    headers = ["№", "Наименование работ / этапа", "Сумма без НДС", "Итого к оплате"]
    for i, h in enumerate(headers):
        tbl.cell(0, i).text = h
    tbl.cell(1, 0).text = "1"
    tbl.cell(1, 1).text = "{{ scope_summary }} ({{ project_name }})"
    tbl.cell(1, 2).text = "{{ net_formatted }}"
    tbl.cell(1, 3).text = "{{ gross_formatted }}"
    doc.add_paragraph("")
    doc.add_paragraph(
        "Итого к оплате: {{ gross_formatted }} ({{ gross_in_words_ru }}), {{ vat_note_ru }}.\n"
        "Заказчик претензий по объему, качеству и срокам выполнения работ не имеет. Подлежит дублированию ЭСФ в Didox."
    )
    _add_requisites_table(
        doc,
        "СДАЛ (ИСПОЛНИТЕЛЬ)",
        "{{ company_name }}\n{{ company_director }}\nПодпись: _______________",
        "ПРИНЯЛ (ЗАКАЗЧИК)",
        "{{ client_name }}\n{{ client_director }}\nПодпись: _______________",
    )
    doc.save(TEMPLATES_DIR / "client" / "act_avr_ru.docx")

    # 6. Employment Contract (Labor Code 2023 Art. 104 + Remote Work + IP)
    doc = _new_doc("ТРУДОВОЙ ДОГОВОР № {{ contract_number }}", "в соответствии со ст. 104 Трудового кодекса Республики Узбекистан (2023)")
    _add_header_line(doc)
    doc.add_paragraph(
        "{{ company_name }} (ИНН: {{ company_inn }}), именуемое «Работодатель», в лице {{ company_director }}, "
        "и гражданин(ка) {{ employee_name }} (ПИНФЛ/Паспорт: {{ employee_id_number }}), именуемый(ая) «Работник», заключили настоящий Трудовой договор:"
    )
    _add_section(
        doc,
        "1. ОБЯЗАТЕЛЬНЫЕ УСЛОВИЯ (ст. 104 ТК РУз)",
        [
            "1.1. Место работы: {{ company_name }}, {{ company_address }} (формат: {{ work_format }}).",
            "1.2. Должность / трудовая функция: {{ employee_position }}.",
            "1.3. Дата начала работы: {{ start_date }}. Испытательный срок: {{ probation_period }}.",
            "1.4. Срок договора: {{ contract_term }}. Режим работы: 40-часовая 5-дневная рабочая неделя.",
            "1.5. Оплата труда: должностной оклад составляет {{ gross_formatted }} ({{ gross_in_words_ru }}) в месяц (до удержания НДФЛ). Выплата производится 2 раза в месяц.",
        ],
    )
    _add_section(
        doc,
        "2. СЛУЖЕБНЫЕ ПРОИЗВЕДЕНИЯ (IP) И КОНФИДЕНЦИАЛЬНОСТЬ",
        [
            "2.1. Исключительные имущественные права на весь исходный код, дизайн, модели ИИ и документацию, созданные Работником в рамках трудовых обязанностей, принадлежат Работодателю с момента создания.",
            "2.2. Работник обязуется соблюдать коммерческую тайну и не передавать клиентские данные третьим лицам.",
            "2.3. Обязательная регистрация: Работодатель регистрирует настоящий договор в ЕНСТ (my.mehnat.uz) в течение 5 рабочих дней.",
        ],
    )
    _add_requisites_table(
        doc,
        "РАБОТОДАТЕЛЬ",
        "{{ company_name }}\nИНН: {{ company_inn }}\nДиректор: {{ company_director }}\nПодпись: _______________",
        "РАБОТНИК",
        "{{ employee_name }}\nПаспорт/ПИНФЛ: {{ employee_id_number }}\nАдрес: {{ employee_address }}\nПодпись: _______________",
    )
    doc.save(TEMPLATES_DIR / "hr" / "employment_ru.docx")

    # 7. Termination by Mutual Agreement (Labor Code Art. 157)
    doc = _new_doc(
        "СОГЛАШЕНИЕ О ПРЕКРАЩЕНИИ ТРУДОВОГО ДОГОВОРА № {{ contract_number }}",
        "по соглашению сторон (ст. 157, 172 Трудового кодекса РУз)",
    )
    _add_header_line(doc)
    doc.add_paragraph(
        "{{ company_name }} («Работодатель») в лице {{ company_director }} и {{ employee_name }} "
        "(должность: {{ employee_position }}, ПИНФЛ/Паспорт: {{ employee_id_number }}) заключили настоящее Соглашение:"
    )
    _add_section(
        doc,
        "1. УСЛОВИЯ ПРЕКРАЩЕНИЯ",
        [
            "1.1. Стороны пришли к взаимному согласию прекратить Трудовой договор с {{ termination_date }} на основании статьи 157 Трудового кодекса РУз (по соглашению сторон).",
            "1.2. В день прекращения договора Работодатель производит окончательный расчет (заработная плата за отработанное время + компенсация за неиспользованный отпуск в сумме {{ gross_formatted }}).",
            "1.3. Работник обязуется передать корпоративную технику, исходные коды и доступы до {{ termination_date }}. Обязательства по NDA и передаче IP сохраняют силу.",
            "1.4. Контроль сроков: Работодатель регистрирует прекращение трудового договора в my.mehnat.uz в течение 3 (трех) рабочих дней.",
        ],
    )
    _add_requisites_table(
        doc,
        "РАБОТОДАТЕЛЬ",
        "{{ company_name }}\n{{ company_director }}\nПодпись: _______________",
        "РАБОТНИК",
        "{{ employee_name }}\nПодпись: _______________",
    )
    doc.save(TEMPLATES_DIR / "hr" / "firing_mutual_ru.docx")

    # 8. Office Rental Contract (with E-Ijara note)
    doc = _new_doc("ДОГОВОР АРЕНДЫ НЕЖИЛОГО ПОМЕЩЕНИЯ № {{ contract_number }}", "подлежит обязательной регистрации в E-Ijara (ijara.soliq.uz)")
    _add_header_line(doc)
    doc.add_paragraph(
        "{{ client_name }} (ИНН: {{ client_inn }}), именуемое «Арендодатель», в лице {{ client_director }}, "
        "и {{ company_name }} (ИНН: {{ company_inn }}), именуемое «Арендатор», в лице {{ company_director }}, заключили настоящий Договор:"
    )
    _add_section(
        doc,
        "1. ПРЕДМЕТ, СРОК И АРЕНДНАЯ ПЛАТА",
        [
            "1.1. Арендодатель передает, а Арендатор принимает во временное пользование офисное помещение: {{ scope_summary }} (адрес: {{ client_address }}).",
            "1.2. Срок аренды: {{ delivery_timeline }}.",
            "1.3. Ежемесячная арендная плата составляет {{ gross_formatted }} ({{ gross_in_words_ru }}), {{ vat_note_ru }}. Оплата производится ежемесячно до 5-го числа.",
            "1.4. Обязательная регистрация: Настоящий Договор регистрируется Арендодателем и подтверждается Арендатором в системе ijara.soliq.uz (E-Ijara) с использованием ЭЦП (E-IMZO) согласно ПКМ № 150.",
        ],
    )
    _add_requisites_table(
        doc,
        "АРЕНДАТОР",
        "{{ company_name }}\nИНН: {{ company_inn }}\nР/с: {{ company_bank_account }}\nМФО: {{ company_mfo }}\nДиректор: {{ company_director }}\nПодпись: _______________",
        "АРЕНДОДАТЕЛЬ",
        "{{ client_name }}\nИНН: {{ client_inn }}\nР/с: {{ client_bank_account }}\nМФО: {{ client_mfo }}\nРуководитель: {{ client_director }}\nПодпись: _______________",
    )
    doc.save(TEMPLATES_DIR / "ops" / "office_rental_ru.docx")

    manifest = {
        "version": "1.0.0",
        "note": "Replace any starter template with your Tashkent lawyer-approved .docx keeping the {{ variable }} placeholders.",
        "templates": [
            {
                "id": "dev_nds_ru",
                "path": "client/dev_nds_ru.docx",
                "category": "client",
                "lang": "ru",
                "tax_mode": "NDS_12",
                "title": "Software Development Contract (Local, 12% NDS / VAT)",
            },
            {
                "id": "dev_itpark_ru",
                "path": "client/dev_itpark_ru.docx",
                "category": "client",
                "lang": "ru",
                "tax_mode": "IT_PARK_EXEMPT",
                "title": "Software Development Contract (Local, IT Park Exempt / Non-NDS)",
            },
            {
                "id": "export_it_en_ru",
                "path": "client/export_it_en_ru.docx",
                "category": "client",
                "lang": "en_ru",
                "tax_mode": "EXPORT_0",
                "title": "Foreign Export IT Services Contract (USD/EUR, E-Kontrakt / EIISVO)",
            },
            {
                "id": "nda_ru",
                "path": "client/nda_ru.docx",
                "category": "client",
                "lang": "ru",
                "tax_mode": "NONE",
                "title": "Mutual NDA (Uzbekistan Civil Code)",
            },
            {
                "id": "act_avr_ru",
                "path": "client/act_avr_ru.docx",
                "category": "client",
                "lang": "ru",
                "tax_mode": "ANY",
                "title": "Act of Completed Works (АВР)",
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
                "title": "Termination by Mutual Agreement (Labor Code Art. 157)",
            },
            {
                "id": "office_rental_ru",
                "path": "ops/office_rental_ru.docx",
                "category": "ops",
                "lang": "ru",
                "tax_mode": "ANY",
                "title": "Office Rental Contract (with E-Ijara registration clause)",
            },
        ],
    }
    (TEMPLATES_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated {len(manifest['templates'])} templates in {TEMPLATES_DIR}")


if __name__ == "__main__":
    build_all_templates()
