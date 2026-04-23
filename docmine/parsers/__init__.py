"""
Parsers — domain-specific structured extraction.

DocMine ships with no domain parsers. Domain packages register their
parsers via the Registry. See examples/plugins/ for how to build one.

Example:
    from docmine.core import Registry, DocType

    def parse_invoice(doc):
        # Extract line items, totals, dates from doc.text / doc.tables
        return {"type": "invoice", "items": [...], "total": 1234.56}

    Registry.get().register_parser(DocType("invoice"), "invoice", parse_invoice)
"""
