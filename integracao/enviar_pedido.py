"""Exemplo de cliente: envia pedidos do sistema de impressão para o Sistema Marmitex B2B.

Só biblioteca padrão do Python 3.9+. Pode ser copiado para o sistema de impressão e adaptado.

Configuração (variáveis de ambiente, num .env que NÃO vai para o GitHub):
    MARMITEX_URL=http://localhost:8080          (ou http://IP-DO-NOTEBOOK-DO-B2B:8080)
    MARMITEX_KEY=mx_...                         (gerada em Administração → Taxas e integração)
    MARMITEX_FILA=fila-marmitex.jsonl           (opcional: onde guardar pedidos se o B2B estiver fora do ar)

Uso de teste:
    python enviar_pedido.py exemplos/ifood-entrega-propria.json
    python enviar_pedido.py --reenviar-fila
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

URL = os.environ.get("MARMITEX_URL", "http://localhost:8080").rstrip("/") + "/api/v1/integration/orders"
FILA = Path(os.environ.get("MARMITEX_FILA", "fila-marmitex.jsonl"))


class ErroDefinitivo(Exception):
    """O B2B recusou o pedido (chave errada ou dados inválidos): reenviar igual não adianta."""


def enviar(pedido: dict) -> dict:
    """Envia um pedido. Devolve a resposta do B2B, por exemplo {"result": "lancado", ...}.

    Em falha de rede ou erro 5xx, guarda o pedido na fila local e levanta ConnectionError.
    O envio é idempotente (origem + external_id): reenviar o mesmo pedido nunca duplica a venda.
    """
    chave = os.environ.get("MARMITEX_KEY")
    if not chave:
        raise ErroDefinitivo("Defina MARMITEX_KEY (chave gerada no B2B).")
    req = urllib.request.Request(
        URL, data=json.dumps(pedido).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-Integration-Key": chave},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        corpo = e.read().decode(errors="replace")
        if e.code in (401, 422):
            raise ErroDefinitivo(f"B2B recusou ({e.code}): {corpo}") from e
        _guardar(pedido)
        raise ConnectionError(f"B2B respondeu {e.code}; pedido guardado na fila") from e
    except (urllib.error.URLError, TimeoutError) as e:
        _guardar(pedido)
        raise ConnectionError(f"B2B fora do ar ({e}); pedido guardado na fila") from e


def _guardar(pedido: dict) -> None:
    with FILA.open("a", encoding="utf-8") as f:
        f.write(json.dumps(pedido, ensure_ascii=False) + "\n")


def reenviar_fila() -> None:
    """Tenta de novo os pedidos guardados. Chame de tempos em tempos (ex.: a cada 5 minutos)."""
    if not FILA.exists():
        return
    pendentes = [json.loads(linha) for linha in FILA.read_text(encoding="utf-8").splitlines() if linha.strip()]
    FILA.unlink()
    for pedido in pendentes:
        try:
            print(pedido.get("external_id"), enviar(pedido))
        except ConnectionError as e:
            print(pedido.get("external_id"), e)  # voltou para a fila dentro de enviar()
        except ErroDefinitivo as e:
            print(pedido.get("external_id"), e)  # não volta para a fila: precisa de correção


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--reenviar-fila":
        reenviar_fila()
    else:
        for caminho in sys.argv[1:]:
            print(caminho, enviar(json.loads(Path(caminho).read_text(encoding="utf-8"))))
