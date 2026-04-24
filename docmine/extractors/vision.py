"""
Vision-based extraction using multimodal LLMs.
Sends page images directly to vision models (GPT-4o, Claude, Gemini, Pixtral).
"""
import base64
from pathlib import Path
from typing import Any, Dict, List, Optional
import pymupdf  # PyMuPDF


class VisionExtractor:
    """Extract structured data from document images using vision models."""
    
    def __init__(self, llm_client: Any, dpi: int = 150):
        """
        Args:
            llm_client: LLM client with vision support (must have `chat()` method)
            dpi: Resolution for rendering PDF pages (150-200 recommended)
        """
        self.llm = llm_client
        self.dpi = dpi
    
    def extract(
        self,
        file_path: Path,
        prompt: str,
        pages: Optional[List[int]] = None,
        max_tokens: int = 8000
    ) -> List[Dict[str, Any]]:
        """
        Extract structured data from document using vision model.
        
        Args:
            file_path: Path to PDF file
            prompt: Extraction prompt (what to extract and return format)
            pages: List of page numbers (0-indexed), None = all pages
            max_tokens: Max tokens for LLM response
            
        Returns:
            List of extracted data (one dict per page, or combined if prompt asks for aggregation)
        """
        doc = pymupdf.open(file_path)
        num_pages = len(doc)
        
        if pages is None:
            pages = list(range(num_pages))
        
        results = []
        for page_num in pages:
            if page_num >= num_pages:
                continue
                
            # Render page as PNG
            page = doc[page_num]
            pix = page.get_pixmap(dpi=self.dpi)
            img_bytes = pix.tobytes("png")
            img_b64 = base64.b64encode(img_bytes).decode()
            
            # Send to vision model
            content = [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}", "detail": "high"}},
                {"type": "text", "text": prompt}
            ]
            
            response = self.llm.chat(
                messages=[{"role": "user", "content": content}],
                max_tokens=max_tokens,
                temperature=0.0
            )
            
            # Parse response
            result = self._parse_response(response)
            if result:
                results.append({"page": page_num + 1, "data": result})
        
        doc.close()
        return results
    
    def _parse_response(self, response: str) -> Any:
        """Parse LLM response, handling markdown code fences."""
        import json
        
        content = response.strip()
        
        # Strip markdown code fences if present
        if content.startswith("```"):
            lines = content.split("\n")
            # Remove first line (```json or ```)
            lines = lines[1:]
            # Remove last line if it's ```
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            content = "\n".join(lines)
        
        content = content.strip()
        
        # Try to parse as JSON
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            # Return raw text if not valid JSON
            return content
    
    def extract_single_page(
        self,
        file_path: Path,
        page_num: int,
        prompt: str,
        max_tokens: int = 8000
    ) -> Optional[Dict[str, Any]]:
        """Extract from a single page."""
        results = self.extract(file_path, prompt, pages=[page_num], max_tokens=max_tokens)
        return results[0]["data"] if results else None
