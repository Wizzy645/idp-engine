import os
import io
import fitz  # PyMuPDF
import pytesseract
from PIL import Image
from typing import Dict, Any, List
from transformers import AutoProcessor, AutoModelForTokenClassification


class DocumentParser:
    def __init__(self):
        self.layoutlmv3_enabled = os.getenv("LAYOUTLMV3_ENABLED", "false").lower() == "true"
        self.processor = None
        self.model = None
        if self.layoutlmv3_enabled:
            try:
                self.processor = AutoProcessor.from_pretrained(
                    "microsoft/layoutlmv3-base", apply_ocr=True
                )
                self.model = AutoModelForTokenClassification.from_pretrained(
                    "microsoft/layoutlmv3-base"
                )
            except Exception as e:
                print(f"[LayoutLMv3] Load failed: {e}. Falling back to Tesseract spatial.")
                self.layoutlmv3_enabled = False

    def parse(self, file_path: str) -> Dict[str, Any]:
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".pdf":
            return self._parse_pdf(file_path)
        elif ext in {".png", ".jpg", ".jpeg", ".tiff", ".bmp"}:
            return self._parse_image(file_path)
        else:
            raise ValueError(f"Unsupported file type: {ext}")

    def _parse_pdf(self, file_path: str) -> Dict[str, Any]:
        doc = fitz.open(file_path)
        all_text: List[str] = []
        layout_pages: List[Dict[str, Any]] = []

        for page_num in range(len(doc)):
            page = doc.load_page(page_num)
            native_text = page.get_text()
            if native_text.strip():
                all_text.append(native_text)

            # Render page image for OCR / layout analysis
            pix = page.get_pixmap(dpi=300)
            img = Image.open(io.BytesIO(pix.tobytes("png")))

            if not native_text.strip():
                ocr_text = pytesseract.image_to_string(img)
                all_text.append(ocr_text)

            if self.layoutlmv3_enabled:
                page_layout = self._analyze_layoutlmv3(img, page_num)
            else:
                page_layout = self._analyze_tesseract(img, page_num)
            layout_pages.append(page_layout)

        doc.close()
        return {
            "text": "\n\n".join(all_text),
            "layout": layout_pages,
            "pages": len(layout_pages),
        }

    def _parse_image(self, file_path: str) -> Dict[str, Any]:
        img = Image.open(file_path)
        text = pytesseract.image_to_string(img)
        if self.layoutlmv3_enabled:
            layout = self._analyze_layoutlmv3(img, 0)
        else:
            layout = self._analyze_tesseract(img, 0)
        return {"text": text, "layout": [layout], "pages": 1}

    def _analyze_layoutlmv3(self, image: Image.Image, page_num: int) -> Dict[str, Any]:
        try:
            encoding = self.processor(image, return_tensors="pt")
            outputs = self.model(**encoding)
            predictions = outputs.logits.argmax(-1).squeeze().tolist()

            # Retrieve OCR-derived words from processor
            words = encoding.tokens if hasattr(encoding, "tokens") else []
            # Note: LayoutLMv3 processor with apply_ocr=True stores words/bboxes internally.
            # Accessing them depends on transformers version; this is a best-effort extraction.
            bboxes = encoding.bbox.squeeze().tolist() if hasattr(encoding, "bbox") else []

            elements = []
            if bboxes and len(bboxes) == len(predictions):
                for word, bbox, pred in zip(words, bboxes, predictions):
                    label = self.model.config.id2label.get(pred, "O")
                    elements.append({
                        "text": str(word),
                        "bbox": bbox if isinstance(bbox, list) else [0, 0, 0, 0],
                        "label": label,
                        "page": page_num,
                    })
            return {"page": page_num, "elements": elements, "engine": "layoutlmv3"}
        except Exception as e:
            print(f"[LayoutLMv3] Analysis error: {e}")
            return self._analyze_tesseract(image, page_num)

    def _analyze_tesseract(self, image: Image.Image, page_num: int) -> Dict[str, Any]:
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
        elements = []
        n = len(data["text"])
        for i in range(n):
            txt = data["text"][i].strip()
            if txt:
                elements.append({
                    "text": txt,
                    "bbox": [
                        data["left"][i],
                        data["top"][i],
                        data["left"][i] + data["width"][i],
                        data["top"][i] + data["height"][i],
                    ],
                    "label": "TEXT",
                    "page": page_num,
                    "block_num": data["block_num"][i],
                    "par_num": data["par_num"][i],
                    "line_num": data["line_num"][i],
                })
        return {"page": page_num, "elements": elements, "engine": "tesseract"}
