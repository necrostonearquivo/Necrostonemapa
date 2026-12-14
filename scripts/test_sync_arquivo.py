"""Verifica o contrato público sem contactar o Notion."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sync_arquivo as sync


def notion_text(value, kind="rich_text"):
    return {"type": kind, kind: [{"plain_text": value}]}


class PublicSyncTest(unittest.TestCase):
    def test_pipeline_discards_future_internal_fields(self):
        p = {
            "Nome": notion_text("Pessoa de teste", "title"),
            "Biografia": notion_text("Texto público"),
            "Localização ": notion_text("Rua 1"),
            "Visita 360": {"type": "url", "url": "https://example.test/visita"},
            "Informação extra": notion_text("CONTEUDO_INTERNO"),
            "Revisão Braamcamp": {"type": "checkbox", "checkbox": True},
            "Notas acrescentadas amanhã": notion_text("CONTEUDO_INTERNO"),
            "Contacto": {"type": "email", "email": "interno@example.test"},
            "Telefone": {"type": "phone_number", "phone_number": "000000000"},
            "Rota temática": {"type": "multi_select", "multi_select": [{"name": "Escritores"}]},
            "Fotografia": {"type": "url", "url": "https://example.test/publica.jpg"},
            "Retrato de revisão": {"type": "url", "url": "https://example.test/interna.jpg"},
        }
        page = {"id": "123", "properties": p}
        with tempfile.TemporaryDirectory() as t, patch.object(sync, "token", "apenas-teste"), \
                patch.object(sync, "database", "fonte-teste"), \
                patch.object(sync, "query", return_value={"results": [page, dict(page, in_trash=True), dict(page, archived=True)]}), \
                patch.object(sync, "store_photos", side_effect=lambda _, props: list(sync.photo_items(props))), \
                patch.object(sync, "Path", side_effect=lambda name: Path(t) / name):
            sync.main()
            out = json.loads((Path(t) / "arquivo-prototipo/dados-publicos.json").read_text())
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["nome"], "Pessoa de teste")
        self.assertEqual(out[0]["detalhes"], {"Biografia": "Texto público", "Localização": "Rua 1", "Visita 360": "https://example.test/visita"})
        self.assertEqual(out[0]["rotas"], ["Escritores"])
        self.assertEqual(out[0]["fotos"], ["https://example.test/publica.jpg"])
        self.assertNotIn("intern", json.dumps(out).lower())

    def test_orphan_photos_are_removed_only_on_plausible_export(self):
        with tempfile.TemporaryDirectory() as t:
            fotos = Path(t) / "fotos"; fotos.mkdir()
            (fotos / "usada.jpg").write_bytes(b"x")
            (fotos / "orfa.jpg").write_bytes(b"x")
            rows = [{"fotos": ["fotos/usada.jpg"]}] * 1000
            with patch.object(sync, "images_dir", fotos):
                self.assertEqual(sync.remove_orphan_photos(rows[:1]), 0)
                self.assertTrue((fotos / "orfa.jpg").exists())
                self.assertEqual(sync.remove_orphan_photos(rows), 1)
            self.assertTrue((fotos / "usada.jpg").exists())
            self.assertFalse((fotos / "orfa.jpg").exists())

    def test_jpeg_metadata_is_stripped_keeping_orientation(self):
        import struct
        tiff = b"II*\x00\x08\x00\x00\x00" + struct.pack("<H", 1) \
            + struct.pack("<HHIHH", 0x0112, 3, 1, 6, 0) + struct.pack("<I", 0)
        payload = b"Exif\x00\x00" + tiff + b"GPS-DADOS-INTERNOS"
        app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
        jpeg = b"\xff\xd8" + app1 + b"\xff\xda\x00\x08scan"
        out = sync.strip_metadata(jpeg, ".jpg")
        self.assertNotIn(b"GPS-DADOS-INTERNOS", out)
        self.assertIn(b"Exif\x00\x00", out)  # só orientação
        self.assertTrue(out.endswith(b"\xff\xda\x00\x08scan"))

    def test_private_image_alias_is_not_used(self):
        self.assertEqual(list(sync.photo_items({"Fotografia interna": {"type": "url", "url": "https://example.test/teste.jpg"}})), [])

if __name__ == "__main__":
    unittest.main()
