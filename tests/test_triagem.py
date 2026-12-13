"""Testa a integridade do cache sem baixar a base anual nem disparar a triagem."""
import io
import json
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import triagem


def arquivo(completo=True):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("2026_Pedidos_csv.csv", "IdPedido;Resumo")
        z.writestr("PedidosLinkArquivo.csv", "IdPedido;NomeArquivo")
        if completo:
            z.writestr("2026_Recursos_csv.csv", "IdPedido;TipoResposta")
    return b.getvalue()


def resposta(conteudo):
    r = io.BytesIO(conteudo)
    r.headers = {"Last-Modified": "Sat, 12 Dec 2026 05:30:00 GMT"}
    return r


class TestColeta(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        cache = patch.object(triagem, "CACHE", Path(pasta.name))
        cache.start()
        self.addCleanup(cache.stop)
        self.arquivo = arquivo()
        with patch("urllib.request.urlopen", return_value=resposta(self.arquivo)):
            self.destino, self.data = triagem.baixar(2026)

    def test_arquivo_html_truncado_ou_incompleto_preserva_cache(self):
        for conteudo in [b"<html>erro</html>", self.arquivo[:22], arquivo(False)]:
            with self.subTest(tamanho=len(conteudo)), patch("urllib.request.urlopen", return_value=resposta(conteudo)):
                with self.assertRaises((zipfile.BadZipFile, ValueError)):
                    triagem.baixar(2026)
                self.assertEqual(self.destino.read_bytes(), self.arquivo)
                self.assertEqual(json.loads(self.destino.with_suffix(".json").read_text())["last_modified"], self.data)

    def test_304_mantem_cache_valido(self):
        erro = urllib.error.HTTPError("https://example.org", 304, "", {}, None)
        with patch("urllib.request.urlopen", side_effect=erro):
            self.assertEqual(triagem.baixar(2026), (self.destino, self.data))

    def test_recupera_cache_corrompido_sem_condicional(self):
        self.destino.write_bytes(b"erro")
        with patch("urllib.request.urlopen", return_value=resposta(self.arquivo)) as urlopen:
            triagem.baixar(2026)
            self.assertFalse(urlopen.call_args.args[0].has_header("If-modified-since"))
        self.assertEqual(self.destino.read_bytes(), self.arquivo)

    def test_janela_inclui_anos_intermediarios_e_maior_prazo(self):
        self.assertEqual(triagem.anos_da_janela(date(2027, 1, 12), 30, 3), [2026, 2027])
        self.assertEqual(triagem.anos_da_janela(date(2027, 1, 12), 10, 400), [2025, 2026, 2027])
