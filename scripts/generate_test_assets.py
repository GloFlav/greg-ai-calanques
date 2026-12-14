"""Genere un PDF et une image PNG synthetiques pour tester le pipeline sans vrai fichier binaire.

Usage :
    python scripts/generate_test_assets.py

Produit :
    test_data/sample/facture_proprete_02.pdf
    test_data/sample/degat_appartement_vieux_port.png
"""

from pathlib import Path
import sys


OUT_DIR = Path(__file__).resolve().parent.parent / "test_data" / "sample"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def generate_pdf(path: Path) -> None:
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib import colors
        from reportlab.lib.units import cm
    except ImportError:
        print("reportlab manquant. Installe via : pip install reportlab")
        sys.exit(1)

    doc = SimpleDocTemplate(str(path), pagesize=A4,
                            leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=2 * cm, bottomMargin=2 * cm)
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph("<b>FACTURE N 2026-12-0847</b>", styles["Title"]))
    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph("<b>Proprete Mediterranee SAS</b>", styles["Normal"]))
    story.append(Paragraph("12 rue des Catalans, 13007 Marseille", styles["Normal"]))
    story.append(Paragraph("SIRET 823 456 789 00024 - TVA FR92 823456789", styles["Normal"]))
    story.append(Spacer(1, 0.4 * cm))

    story.append(Paragraph("<b>Client :</b> Calanques &amp; Co", styles["Normal"]))
    story.append(Paragraph("<b>Date :</b> 09/12/2026", styles["Normal"]))
    story.append(Paragraph("<b>Echeance :</b> 09/01/2027", styles["Normal"]))
    story.append(Spacer(1, 0.5 * cm))

    data = [
        ["Date", "Logement", "Prestation", "Montant HT"],
        ["08/12/2026", "Vieux Port", "Menage check-out + linge", "48,00"],
        ["08/12/2026", "Panier 2", "Menage check-out + linge", "48,00"],
        ["09/12/2026", "Riviera 3", "Intervention urgence depannage", "85,00"],
        ["09/12/2026", "Calanques 7", "Diagnostic serrure bloquee", "35,00"],
        ["", "", "Total HT", "216,00"],
        ["", "", "TVA 20%", "43,20"],
        ["", "", "Total TTC", "259,20"],
    ]
    t = Table(data, colWidths=[2.5 * cm, 3.5 * cm, 7 * cm, 3 * cm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (3, 1), (3, -1), "RIGHT"),
        ("FONTNAME", (0, -3), (-1, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, -3), (-1, -1), colors.HexColor("#f1f5f9")),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(t)

    story.append(Spacer(1, 0.6 * cm))
    story.append(Paragraph(
        "<b>Note :</b> intervention urgence Riviera 3 (chaudiere HS, livraison piece "
        "prevue 10/12 10h). Facture adressee par voie postale.",
        styles["Normal"]
    ))

    doc.build(story)
    print(f"OK  {path.name}  ({path.stat().st_size // 1024} KB)")


def generate_image(path: Path) -> None:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("Pillow manquant. Installe via : pip install Pillow")
        sys.exit(1)

    W, H = 1024, 768
    img = Image.new("RGB", (W, H), (210, 215, 220))
    draw = ImageDraw.Draw(img)

    # Mur
    draw.rectangle([(0, 0), (W, 500)], fill=(225, 220, 210))
    # Sol
    draw.rectangle([(0, 500), (W, H)], fill=(130, 100, 80))
    # Plinthe decollee (symbolisee par un rectangle fin incline)
    draw.polygon([(100, 500), (400, 500), (420, 530), (80, 540)], fill=(80, 60, 45))
    # Tache humide sur mur (ovale)
    draw.ellipse([(500, 200), (800, 380)], fill=(100, 110, 130))
    draw.ellipse([(550, 240), (750, 350)], fill=(70, 80, 110))

    # Annotation
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 28)
    except Exception:
        font = ImageFont.load_default()
    draw.rectangle([(20, 20), (420, 90)], fill=(0, 0, 0, 180))
    draw.text((30, 30), "Vieux Port - salon", fill="white", font=font)
    draw.text((30, 55), "09/12/2026", fill="white", font=font)

    img.save(path, "PNG", optimize=True)
    print(f"OK  {path.name}  ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    generate_pdf(OUT_DIR / "facture_proprete_02.pdf")
    generate_image(OUT_DIR / "degat_appartement_vieux_port.png")
    print("\nMock dataset enrichi dans :", OUT_DIR)
