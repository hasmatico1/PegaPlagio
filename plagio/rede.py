"""Conexão com a internet: detecção de conexão e requisições simples (sem IA, sem chave obrigatória).

Cada acesso à internet é escrito no terminal, por exemplo:
    [22:10:03] HTTP 200 OK - GET api.openalex.org/works?search="..." (312 ms)
Para desligar esse registro: python main.py --sem-log
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

# Servidores usados na busca. Se nenhum responder, o programa considera que não há internet.
HOSTS_TESTE: list[tuple[str, int]] = [("api.openalex.org", 443), ("pt.wikipedia.org", 443)]
USER_AGENT = "PegaPlagio/1.0 (programa de computador; uso academico)"
LOG_HTTP = True        # escreve no terminal cada acesso à internet
_SEGREDOS = {"api_key", "key", "token"}


class ErroRede(Exception):
    """codigo: 'rede' (sem conexão), 'limite' (muitas consultas), 'chave' (chave recusada) ou 'http'."""

    def __init__(self, codigo: str):
        super().__init__(codigo)
        self.codigo = codigo


# ---------------------------------------------------------------- registro no terminal
def _escrever(linha: str) -> None:
    if not LOG_HTTP:
        return
    try:
        print(linha, flush=True)
    except (UnicodeEncodeError, OSError, ValueError):
        try:
            print(linha.encode("ascii", "replace").decode("ascii"), flush=True)
        except Exception:  # noqa: BLE001  (sem terminal, como no programa .exe: não faz nada)
            pass


def registrar_evento(texto: str) -> None:
    _escrever(f"[{datetime.now():%H:%M:%S}] {texto}")


def _destino(url: str) -> str:
    """host + caminho legível, com chaves de acesso escondidas (a chave nunca aparece no terminal)."""
    p = urlsplit(url)
    consulta = urlencode([(k, "***" if k.lower() in _SEGREDOS else v) for k, v in parse_qsl(p.query)], safe="*")
    texto = unquote(p.path + ("?" + consulta if consulta else ""))
    return p.netloc + (texto if len(texto) <= 64 else texto[:61] + "...")


def _registrar(url: str, inicio: float, status: int | None = None, motivo: str = "", erro: str = "",
               extra: str = "") -> None:
    ms = (time.perf_counter() - inicio) * 1000
    if status is not None:
        registrar_evento(f"HTTP {status} {motivo} - GET {_destino(url)} ({ms:.0f} ms{extra})")
    else:
        registrar_evento(f"SEM RESPOSTA - GET {_destino(url)} ({erro or 'falha de conexao'}, {ms:.0f} ms)")


# ---------------------------------------------------------------- acesso à internet
def tem_internet(timeout: float = 3.0) -> bool:
    for host, porta in HOSTS_TESTE:
        try:
            with socket.create_connection((host, porta), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def obter_json(url: str, timeout: float = 20.0) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            corpo = resp.read()
            _registrar(url, inicio, resp.status, resp.reason)
        return json.loads(corpo.decode("utf-8"))
    except urllib.error.HTTPError as e:
        _registrar(url, inicio, e.code, str(e.reason or ""))
        raise ErroRede("limite" if e.code in (402, 409, 429) else "chave" if e.code in (401, 403) else "http") from e
    except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as e:
        _registrar(url, inicio, erro=str(getattr(e, "reason", e)))
        raise ErroRede("rede") from e
    except ValueError as e:
        raise ErroRede("http") from e


def baixar_bytes(url: str, limite: int = 15_000_000, timeout: float = 25.0) -> bytes:
    """Baixa um PDF (só aceita http/https e PDF, até `limite` bytes)."""
    if not url.lower().startswith(("http://", "https://")):
        raise ErroRede("http")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/pdf"})
    inicio = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            tipo = (resp.headers.get("Content-Type") or "").lower()
            if "pdf" not in tipo and not url.lower().split("?")[0].endswith(".pdf"):
                _registrar(url, inicio, resp.status, resp.reason, extra=", ignorado: nao e PDF")
                raise ErroRede("http")
            partes, total = [], 0
            while True:
                bloco = resp.read(65536)
                if not bloco:
                    break
                total += len(bloco)
                if total > limite:
                    _registrar(url, inicio, resp.status, resp.reason, extra=", ignorado: arquivo grande demais")
                    raise ErroRede("http")
                partes.append(bloco)
            _registrar(url, inicio, resp.status, resp.reason, extra=f", PDF {total / 1024:.0f} KB")
            return b"".join(partes)
    except urllib.error.HTTPError as e:
        _registrar(url, inicio, e.code, str(e.reason or ""))
        raise ErroRede("limite" if e.code == 429 else "http") from e
    except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as e:
        _registrar(url, inicio, erro=str(getattr(e, "reason", e)))
        raise ErroRede("rede") from e
