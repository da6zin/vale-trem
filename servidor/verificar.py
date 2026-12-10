# -*- coding: utf-8 -*-
"""Verificador de passagens da Vale (EFVM) para rodar no GitHub Actions, de hora em hora.
Usa o config.json do repositorio (o app do celular edita), entra na conta da Vale com os segredos
VALE_EMAIL / VALE_SENHA, confere cada combinacao e avisa no celular (ntfy) quando aparece lugar.
NAO compra nada. Escreve o resultado em estado.json."""
import datetime as dt
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import vale as vale_mod
from vale import URL, LoginErro, _norm, diagnostico, entrar, foto, garantir_login, verificar_um

RAIZ = Path(__file__).resolve().parent.parent
CONFIG = RAIZ / "config.json"
ESTADO = RAIZ / "estado.json"
SESSAO = Path(__file__).resolve().parent / "sessao.json"          # login guardado entre as rodadas (cache)
FUSO = "America/Sao_Paulo"
PADRAO = {"ativo": True, "origens": ["Pedro Nolasco"], "destinos": ["Colatina"], "datas": [],
          "periodo": "Diurna", "qtd": 1, "intervalo_min": 60, "hora_ini": 0, "hora_fim": 24,
          "avisar_celular": True, "repetir_aviso": False}


# ---------------------------------------------------------------- configuracao e estado
def agora():
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo(FUSO))


def ler_json(arq, padrao):
    try:
        v = json.loads(Path(arq).read_text(encoding="utf-8"))
        return v if isinstance(v, type(padrao)) else padrao
    except (OSError, ValueError):
        return padrao


def carregar_cfg():
    cfg = dict(PADRAO)
    cfg.update({k: v for k, v in ler_json(CONFIG, {}).items() if k in PADRAO})
    for k in ("origens", "destinos", "datas"):
        if not isinstance(cfg[k], list):
            cfg[k] = [cfg[k]] if cfg[k] else []
    try:
        cfg["qtd"] = max(1, min(6, int(cfg["qtd"])))
        cfg["intervalo_min"] = max(60, int(cfg["intervalo_min"]))
        cfg["hora_ini"] = max(0, min(24, int(cfg["hora_ini"])))
        cfg["hora_fim"] = max(0, min(24, int(cfg["hora_fim"])))
    except (TypeError, ValueError):
        cfg.update({"qtd": 1, "intervalo_min": 60, "hora_ini": 0, "hora_fim": 24})
    return cfg


def periodos(cfg):
    p = _norm(str(cfg.get("periodo", "diurna")))
    if p.startswith("amb") or p.startswith("os dois"):
        return ["Diurna", "Noturna"]
    return ["Noturna"] if p.startswith("not") else ["Diurna"]


def montar_fila(cfg):
    hoje = agora().date()
    fila = []
    for d in cfg["datas"]:
        try:
            dia = dt.datetime.strptime(d, "%d/%m/%Y").date()
        except ValueError:
            continue
        if dia < hoje:
            continue
        for o in cfg["origens"]:
            for de in cfg["destinos"]:
                if _norm(o) == _norm(de):
                    continue
                for per in periodos(cfg):
                    fila.append({"origem": o, "destino": de, "data": d, "periodo": per, "qtd": cfg["qtd"]})
    return fila[:40]


def devo_rodar(cfg, estado, evento):
    """Gasta poucos minutos do GitHub: rodadas fora do intervalo / da janela de horas terminam aqui."""
    if not cfg["ativo"]:
        return False, "monitor pausado"
    if evento == "workflow_dispatch":
        return True, "pedido manual"
    h = agora().hour
    ini, fim = cfg["hora_ini"], cfg["hora_fim"]
    dentro = (ini <= h < fim) if ini <= fim else (h >= ini or h < fim)
    if ini != fim and not dentro:
        return False, f"fora da janela {ini}h-{fim}h"
    ult = estado.get("ultima_rodada")
    if ult:
        try:
            passou = (agora() - dt.datetime.fromisoformat(ult)).total_seconds() / 60
            if passou < cfg["intervalo_min"] - 8:
                return False, f"ainda faltam {int(cfg['intervalo_min'] - passou)} min para o intervalo"
        except ValueError:
            pass
    if not montar_fila(cfg):
        return False, "nenhuma data futura na lista"
    return True, "no horario"


def ntfy(topic, titulo, texto, prioridade=5):
    if not topic:
        return
    req = urllib.request.Request(
        f"https://ntfy.sh/{topic}", data=texto.encode("utf-8"), method="POST",
        headers={"Title": titulo.encode("ascii", "ignore").decode() or "Vale",
                 "Priority": str(prioridade), "Tags": "train", "Click": URL})
    for _ in range(3):
        try:
            urllib.request.urlopen(req, timeout=15).read()
            return
        except Exception:       # noqa: BLE001
            time.sleep(2)



# ---------------------------------------------------------------- rodada
def rodar(cfg, estado):
    from playwright.sync_api import sync_playwright
    email, senha = os.environ.get("VALE_EMAIL", ""), os.environ.get("VALE_SENHA", "")
    fila = montar_fila(cfg)
    resultados, login = [], {"ok": True, "como": "", "erro": ""}
    with sync_playwright() as pw:
        nav = pw.chromium.launch(headless=True)
        kw = {"locale": "pt-BR", "timezone_id": FUSO, "viewport": {"width": 1280, "height": 900}}
        if SESSAO.exists():
            kw["storage_state"] = str(SESSAO)
        ctx = nav.new_context(**kw)
        page = ctx.new_page()
        try:
            try:
                login["como"] = garantir_login(page, email, senha)
            except LoginErro as e:
                login.update(ok=False, erro=str(e), diag=e.diag)
                foto(page, "login_falhou")
            except Exception as e:       # noqa: BLE001
                login.update(ok=False, erro=f"Falha ao entrar: {(str(e).splitlines() or [''])[0][:140]}",
                             diag=diagnostico(page, (email, senha)))
                foto(page, "login_falhou")
            if login["ok"]:
                for i, it in enumerate(fila):
                    carimbo = time.strftime("%Y%m%d_%H%M%S") + f"_{i + 1}"
                    cod, msg = verificar_um(page, {**it, "periodo": it["periodo"]}, carimbo)
                    if cod == "LOGIN":          # a Vale pediu login de novo: entra outra vez e tenta so mais uma vez
                        try:
                            entrar(page, email, senha)
                            cod, msg = verificar_um(page, {**it, "periodo": it["periodo"]}, carimbo + "r")
                        except Exception as e:       # noqa: BLE001
                            diag = getattr(e, "diag", None) or diagnostico(page, (email, senha))
                            login.update(ok=False, erro="A sessão caiu e não consegui entrar de novo.", diag=diag)
                            break
                    if cod == "ERRO":          # uma segunda tentativa, o site as vezes engasga
                        cod, msg = verificar_um(page, {**it, "periodo": it["periodo"]}, carimbo + "b")
                    if cod == "LOGIN":
                        login.update(ok=False, erro="A sessão caiu no meio da rodada.", diag=vale_mod.ULTIMO_DIAG)
                        try:
                            SESSAO.unlink()
                        except OSError:
                            pass
                        break
                    resultados.append({**it, "codigo": cod, "texto": msg, "quando": agora().isoformat(timespec="seconds")})
                    print(f"{it['origem']}→{it['destino']} {it['data']} {it['periodo']}: {cod}")
            try:
                ctx.storage_state(path=str(SESSAO))
            except Exception:       # noqa: BLE001
                pass
        finally:
            ctx.close()
            nav.close()
    return login, resultados


def main():
    evento = os.environ.get("GITHUB_EVENT_NAME", "")
    cfg = carregar_cfg()
    estado = ler_json(ESTADO, {})
    if "--checar" in sys.argv:
        ok, motivo = devo_rodar(cfg, estado, evento)
        print(f"rodar={'true' if ok else 'false'}")
        print(motivo, file=sys.stderr)
        if not ok:
            estado.update(situacao=motivo, verificado_em=agora().isoformat(timespec="seconds"))
            ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    topic = os.environ.get("NTFY_TOPIC", "")
    login, res = rodar(cfg, estado)
    antes = {(r["origem"], r["destino"], r["data"], r["periodo"]): r["codigo"] for r in estado.get("resultados", [])}
    novo = {"ultima_rodada": agora().isoformat(timespec="seconds"), "verificado_em": agora().isoformat(timespec="seconds"),
            "situacao": "rodou", "login": login, "resultados": res}
    if cfg["avisar_celular"]:
        for r in res:
            k = (r["origem"], r["destino"], r["data"], r["periodo"])
            if r["codigo"] == "COM_LUGAR" and (cfg["repetir_aviso"] or antes.get(k) != "COM_LUGAR"):
                ntfy(topic, "TEM PASSAGEM!", r["texto"])
        if not login["ok"]:
            ult = estado.get("aviso_login")
            try:
                velho = ult is None or (agora() - dt.datetime.fromisoformat(ult)).total_seconds() > 6 * 3600
            except ValueError:
                velho = True
            if velho:
                ntfy(topic, "Monitor sem login", login["erro"], 4)
                novo["aviso_login"] = agora().isoformat(timespec="seconds")
    if "aviso_login" not in novo and estado.get("aviso_login") and not login["ok"]:
        novo["aviso_login"] = estado["aviso_login"]
    ESTADO.write_text(json.dumps(novo, ensure_ascii=False, indent=1), encoding="utf-8")
    print("login:", "ok" if login["ok"] else login["erro"])


if __name__ == "__main__":
    main()
