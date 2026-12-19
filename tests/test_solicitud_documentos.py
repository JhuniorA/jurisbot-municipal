import unittest

from docx import Document

from solicitud import preparar, word


class SolicitudDocumentosTests(unittest.TestCase):
    def setUp(self):
        self.data = {
            "tipo": "Escrito de Descargo de Multa",
            "fecha": "2026-12-18",
            "entidad": "MUNICIPALIDAD PROVINCIAL DE CHINCHA",
            "autoridad": "SEÑOR ALCALDE",
            "asunto": "Formulo descargo contra la Papeleta N.° 123",
            "ref": "Expediente 123",
            "nombre": "Nombre de prueba",
            "tipo_doc": "DNI",
            "dni": "12345678",
            "domicilio": "Calle de prueba 123",
            "provincia": "Chincha",
            "departamento": "Ica",
            "pedido": "Solicito que se evalúe el descargo.",
            "hechos": "PRIMERO.- Hechos de prueba.",
            "derecho": "PRIMERO.- Sustento jurídico de prueba.",
            "anexos": "",
            "comunes": [],
        }

    def test_builds_formal_document_sections_and_recipient(self):
        document = preparar(self.data, "v1")

        self.assertEqual(document["destino"], "SEÑOR ALCALDE DE LA MUNICIPALIDAD PROVINCIAL DE CHINCHA")
        self.assertEqual(
            [title for _, title, _ in document["secciones"]],
            [
                "I. FUNDAMENTOS DE HECHO",
                "II. FUNDAMENTOS DE DERECHO",
                "III. PETITORIO",
                "IV. DOCUMENTOS ANEXOS",
            ],
        )
        self.assertIn("provincia de Chincha, departamento de Ica", document["intro"])
        self.assertEqual(document["fecha_lugar"], "Chincha Alta, 18 de diciembre de 2026.")

    def test_accepts_new_document_types_and_legacy_requests_without_law_field(self):
        self.data["tipo"] = "Solicitud de Licencia - FUT"
        self.data.pop("derecho")

        document = preparar(self.data, "v1")

        self.assertEqual(document["titulo"], "SOLICITUD DE LICENCIA - FUT")
        self.assertEqual(document["secciones"][1][2], "[Sustento jurídico por completar]")

    def test_all_requested_document_types_are_supported(self):
        types = (
            "Escrito de Descargo de Multa",
            "Recurso de Reconsideración",
            "Solicitud de Licencia - FUT",
            "Reclamo por Cobro Indebido",
            "Solicitud de Fraccionamiento de Multa",
        )
        for document_type in types:
            with self.subTest(document_type=document_type):
                self.data["tipo"] = document_type
                self.assertEqual(preparar(self.data, "v1")["titulo"], document_type.upper())

    def test_new_document_structure_exports_to_word(self):
        document = preparar(self.data, "v1")

        exported = Document(word(document))
        paragraphs = "\n".join(paragraph.text for paragraph in exported.paragraphs)
        self.assertIn("POR TANTO:", paragraphs)
        self.assertIn("Chincha Alta, 18 de diciembre de 2026.", paragraphs)


if __name__ == "__main__":
    unittest.main()
