"""Invoice maths for the demo shop."""


class TaxPolicy:
    def vat_rate(self, country: str) -> float:
        return {"GB": 0.2, "DE": 0.19}.get(country, 0.0)


def calculate_invoice_total(items, country="GB"):
    """Sum the item prices and add VAT for the customer's country."""
    subtotal = sum(i["price"] * i["qty"] for i in items)
    return round(subtotal * (1 + TaxPolicy().vat_rate(country)), 2)
