"""Browser adapter. Only document text and page provenance cross into Python."""
import json
from backend.analysis import _analyze_fields, _clean_fields
from backend.extraction import extract_pages, _ocr_clean


def evaluate_document(payload):
    data = json.loads(payload)
    if "pages" in data:
        info = data["pages"]
        pages = []
        for page in info:
            text = page.pop("text")
            if "ocr" in page["mode"]:
                text = _ocr_clean(text)
            pages.append((page["page"], text))
        raw = extract_pages(pages, info)
    else:
        raw = data["fields"]
        info = raw.get("_pages", [])

    fields, failed = _clean_fields(raw)
    result = _analyze_fields(
        fields, data["is_digital_loan"],
        data.get("upfront_separate", 0), data.get("monthly_extra", 0),
        failed_pages=failed, allow_partial=data.get("acknowledge_partial", False),
    )
    result["pages"] = info
    if failed:
        result["ocr_warning"] = f"Pages failed processing: {failed}. Review the missing pages manually."
    return json.dumps(result, allow_nan=False)
