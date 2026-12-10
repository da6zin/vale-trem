# -*- coding: utf-8 -*-
"""Verificador de passagens da Vale (EFVM) para rodar no GitHub Actions, de hora em hora.
Usa o config.json do repositorio (o app do celular edita), entra na conta da Vale com os segredos
VALE_EMAIL / VALE_SENHA, confere cada combinacao e avisa no celular (ntfy) quando aparece lugar.
NAO compra nada. Escreve o resultado em estado.json."""
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CONFIG = RAIZ / "config.json"
ESTADO = RAIZ / "estado.json"
SESSAO = Path(__file__).resolve().parent / "sessao.json"          # login guardado entre as rodadas (cache)
PASTA_LOGS = Path(__file__).resolve().parent / "logs"
URL = "https://tremdepassageiros.vale.com"
FUSO = "America/Sao_Paulo"
MESES_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
            "setembro", "outubro", "novembro", "dezembro"]
PADRAO = {"ativo": True, "origens": ["Pedro Nolasco"], "destinos": ["Colatina"], "datas": [],
          "periodo": "Diurna", "qtd": 1, "intervalo_min": 60, "hora_ini": 0, "hora_fim": 24,
          "avisar_celular": True, "repetir_aviso": False}


def _norm(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower())
                   if unicodedata.category(c) != "Mn").strip()


def clicar_radio_texto(page, texto):
    page.locator(f"xpath=//span[contains(normalize-space(.),'{texto}')]/preceding-sibling::div[1]").first.click()


def esperar_carregar(page):
    time.sleep(0.8)
    try:
        page.wait_for_function("() => !document.querySelector('#root > div > svg circle animate')",
                               timeout=15000)
    except Exception:       # noqa: BLE001
        pass
    time.sleep(0.4)


def escolher_estacao(page, rotulo, nome):
    rot = f"(//*[normalize-space(text())='{rotulo}'])[1]"
    caixa = page.locator(f"xpath={rot}/following::div[normalize-space(.)='Selecione'][1]")
    caixa.click()
    time.sleep(0.5)
    itens = caixa.locator("xpath=following-sibling::div//div[normalize-space(text())!='']")
    textos = [t.strip() for t in itens.all_inner_texts()]
    alvo = _norm(nome)
    pos = next((i for i, t in enumerate(textos) if _norm(t) == alvo), None)
    if pos is None:
        pos = next((i for i, t in enumerate(textos) if alvo in _norm(t)), None)
    if pos is None:
        raise ValueError(f"'{nome}' nao esta na lista do site")
    itens.nth(pos).click()
    time.sleep(0.4)


def selecionar_classe(page, classe):
    """Clica na classe dentro da linha 'Classe:' e confirma que o cabecalho mudou."""
    js = """(classe) => {
      const folhas = [...document.querySelectorAll('*')].filter(e => e.children.length === 0);
      const rot = folhas.find(e => /^Classe:?$/.test((e.textContent || '').trim()));
      if (!rot) return null;
      let c = rot.parentElement;
      for (let i = 0; i < 5 && c; i++) {
        const op = [...c.querySelectorAll('*')].filter(e => e.children.length === 0 &&
                    (e.textContent || '').trim() === classe);
        if (op.length) {
          const r = op[0].getBoundingClientRect();
          const irm = op[0].previousElementSibling;
          const q = irm ? irm.getBoundingClientRect() : null;
          return {x: r.x + r.width / 2, y: r.y + r.height / 2,
                  bx: q ? q.x + q.width / 2 : null, by: q ? q.y + q.height / 2 : null};
        }
        c = c.parentElement;
      }
      return null;
    }"""
    def trocou():
        fim = time.time() + 6
        while time.time() < fim:
            try:
                if f"Classe {classe}" in page.inner_text("body"):
                    return True
            except Exception:       # noqa: BLE001
                pass
            time.sleep(0.4)
        return False
    pos = page.evaluate(js, classe)
    if not pos:
        return False
    page.mouse.click(pos["x"], pos["y"])
    if trocou():
        return True
    if pos.get("bx") is not None:
        page.mouse.click(pos["bx"], pos["by"])
        return trocou()
    return False


def contar_assentos(page):
    """Conta os assentos do carro na tela por cor: livre (cinza claro), ocupado (cinza escuro),
    indisponivel (laranja). Le a cor de fundo de cada quadradinho numerado."""
    js = """() => { const out = [];
      document.querySelectorAll('*').forEach(el => {
        if (el.children.length) return;
        const t = (el.innerText || '').trim();
        if (!/^\\d{1,3}$/.test(t)) return;
        let n = el, bg = 'rgba(0, 0, 0, 0)';
        for (let i = 0; i < 4 && n; i++) {
          bg = getComputedStyle(n).backgroundColor;
          if (bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent') break;
          n = n.parentElement;
        }
        out.push([t, bg]);
      });
      return out; }"""
    cont = {"livre": 0, "ocupado": 0, "indisponivel": 0, "outro": 0}
    try:
        itens = page.evaluate(js)
    except Exception:       # noqa: BLE001
        return {}
    for _, bg in itens:
        m = re.findall(r"\d+", bg)
        if len(m) < 3:
            continue
        r, g, b = (int(x) for x in m[:3])
        if min(r, g, b) >= 200 and max(r, g, b) - min(r, g, b) <= 14:
            cont["livre"] += 1
        elif max(r, g, b) < 130 and max(r, g, b) - min(r, g, b) <= 14:
            cont["ocupado"] += 1
        elif r > 200 and g < 170 and b < 90:
            cont["indisponivel"] += 1
        else:
            cont["outro"] += 1
    return {k: v for k, v in cont.items() if v}


def foto(page, nome):
    """Guarda print + texto da tela (so aparece no artefato de erro; nao tem dados pessoais)."""
    try:
        PASTA_LOGS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(PASTA_LOGS / f"{nome}.png"))
        (PASTA_LOGS / f"{nome}.txt").write_text(page.inner_text("body")[:4000], encoding="utf-8")
    except Exception:       # noqa: BLE001
        pass


def verificar_um(page, cfg, carimbo):
    """Confere UMA combinacao (origem, destino, dia). Retorna (codigo, texto).
    codigos: LOGIN, SEM_VENDA, SEM_LUGAR, COM_LUGAR, ERRO."""
    data = dt.datetime.strptime(cfg["data"], "%d/%m/%Y").date()
    etapa = "abrir o site"
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=45000)
        try:
            page.get_by_text("Compra de Passagens").first.wait_for(state="visible", timeout=25000)
        except Exception:       # noqa: BLE001
            foto(page, carimbo + "_login")
            return "LOGIN", "O monitor não está logado no site da Vale. Clique em 'Entrar na conta'."
        try:
            page.get_by_role("button", name=re.compile("Limpar Seleções")).first.click(timeout=2000)
        except Exception:       # noqa: BLE001
            pass
        etapa = "escolher a ferrovia"
        clicar_radio_texto(page, "EFVM"); esperar_carregar(page)
        clicar_radio_texto(page, "Só Ida"); esperar_carregar(page)
        etapa = "escolher a origem"
        escolher_estacao(page, "Origem", cfg["origem"])
        etapa = "escolher o destino"
        escolher_estacao(page, "Destino", cfg["destino"])
        esperar_carregar(page)
        etapa = "abrir o calendário"
        page.locator("xpath=(//*[normalize-space(text())='Data'])[1]/following::button[1]").click()
        time.sleep(0.5)
        alvo = f"{data.day} de {MESES_PT[data.month - 1]} de {data.year}"
        dia = page.locator(f".react-datepicker__day[aria-label*='{alvo}']")
        for _ in range(14):
            if dia.count():
                break
            page.locator(".react-datepicker__navigation--next").first.click()
            time.sleep(0.3)
        if not dia.count():
            foto(page, carimbo + "_semvenda")
            return "SEM_VENDA", f"{data:%d/%m/%Y} ainda não aparece no calendário."
        bloqueado = (dia.first.get_attribute("aria-disabled") == "true"
                     or "disabled" in (dia.first.get_attribute("class") or ""))
        if bloqueado:
            foto(page, carimbo + "_semvenda")
            return "SEM_VENDA", f"{data:%d/%m/%Y} está bloqueado no calendário (venda ainda não aberta)."
        etapa = "escolher o dia"
        dia.first.click()
        esperar_carregar(page)
        etapa = "escolher o período"
        radio = page.locator(f"input[name='periodo-ida'][value='{cfg['periodo'].upper()}']")
        try:       # as opções de período aparecem depois do "carregando" do site
            radio.first.wait_for(state="attached", timeout=20000)
        except Exception:       # noqa: BLE001
            pass
        if not radio.count() or radio.first.is_disabled():
            foto(page, carimbo + "_periodo")
            return "SEM_LUGAR", f"Dia liberado, mas não apareceu o período {cfg['periodo']} (indisponível ou o site demorou)."
        radio.locator("xpath=ancestor::label[1]").click()
        esperar_carregar(page)
        etapa = "abrir os tipos de passagem"
        botao = page.get_by_role("button", name=re.compile("Tipos de Passagem")).first
        if botao.is_disabled():
            foto(page, carimbo + "_tipos")
            return "SEM_LUGAR", "Dia liberado, mas não dá para escolher passagens (sem lugar)."
        botao.click()
        esperar_carregar(page)
        mais = page.locator("button[aria-label='Aumentar Tarifa Normal']:visible").first
        if not mais.count() or mais.is_disabled():
            foto(page, carimbo + "_semlugar")
            return "SEM_LUGAR", "Dia liberado, mas sem passagem disponível (Tarifa Normal)."
        for _ in range(int(cfg["qtd"])):
            if mais.is_disabled():
                foto(page, carimbo + "_poucos")
                return "SEM_LUGAR", f"Dia liberado, mas não há {cfg['qtd']} passagem(ns) para escolher."
            mais.click()
            time.sleep(0.3)
        etapa = "confirmar as passagens"
        page.get_by_role("button", name=re.compile("Confirmar")).locator("visible=true").first.click()
        esperar_carregar(page)
        etapa = "abrir a escolha de assentos"
        esc = page.get_by_role("button", name=re.compile("Escolher assentos")).first
        if esc.is_disabled():
            foto(page, carimbo + "_semlugar")
            return "SEM_LUGAR", "Dia liberado, mas o botão 'Escolher assentos' está bloqueado."
        esc.click()
        etapa = "aceitar os termos"
        try:
            page.get_by_role("button", name=re.compile("Concordo com os termos")).click(timeout=8000)
        except Exception:       # noqa: BLE001
            pass
        etapa = "abrir o mapa de assentos"
        page.get_by_text("Econômico", exact=True).first.wait_for(state="visible", timeout=25000)
        time.sleep(1.0)
        resumo, achou = [], []
        incerto = []
        for classe in ("Econômico", "Executivo"):
            etapa = f"conferir a classe {classe}"
            if not selecionar_classe(page, classe):
                foto(page, f"{carimbo}_{classe}_naotrocou")
                resumo.append(f"{classe}: não consegui abrir esta classe")
                incerto.append(classe)
                continue
            time.sleep(1.0)
            sem_msg = page.get_by_text(f"Não há assentos disponíveis para a classe {classe}").count() > 0
            cores = contar_assentos(page)
            foto(page, f"{carimbo}_{classe}")
            livres = cores.get("livre", 0)
            if sem_msg:
                resumo.append(f"{classe}: sem assentos")
            elif livres > 0:
                resumo.append(f"{classe}: {livres} livre(s)")
                achou.append(classe)
            elif sum(cores.values()) == 0:      # sem mensagem e sem cadeiras lidas: nao avisa
                resumo.append(f"{classe}: não deu para ler as cadeiras")
                incerto.append(classe)
            else:
                resumo.append(f"{classe}: só ocupados/indisponíveis neste carro")
        detalhe = " | ".join(resumo)
        if achou:
            return "COM_LUGAR", (f"TEM PASSAGEM! {cfg['origem']} → {cfg['destino']} em {data:%d/%m/%Y} "
                                 f"({cfg['periodo']}). {detalhe}")
        if incerto:
            return "ERRO", f"Não deu para ter certeza (sem aviso no celular). {detalhe}"
        return "SEM_LUGAR", f"Dia liberado, mas sem lugar. {detalhe}"
    except Exception as e:       # noqa: BLE001
        foto(page, carimbo + "_erro")
        return "ERRO", f"Falha ao {etapa}: {(str(e).splitlines() or [''])[0][:140]}"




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


# ---------------------------------------------------------------- login
class LoginErro(Exception):
    pass


def entrar(page, email, senha):
    """Login pelo formulario da Vale (Azure B2C): e-mail + senha. Falha se pedir captcha/codigo."""
    page.goto(URL, wait_until="domcontentloaded", timeout=45000)
    time.sleep(2)
    try:
        page.get_by_role("button", name=re.compile(r"^\s*Ok\s*$")).first.click(timeout=4000)
    except Exception:       # noqa: BLE001
        pass
    page.get_by_role("button", name=re.compile(r"^\s*Entrar\s*$")).first.click(timeout=15000)
    page.wait_for_url(re.compile(r"b2clogin\.com"), timeout=30000)
    campo_email = page.locator("input[type=email], input#email, input[name='Email Address'], input[name=signInName]").first
    campo_email.wait_for(state="visible", timeout=20000)
    campo_email.fill(email)
    page.locator("input[type=password]").first.fill(senha)
    page.locator("button#next, button[type=submit], button:has-text('Entrar')").first.click()
    try:
        page.wait_for_url(re.compile(r"tremdepassageiros\.vale\.com"), timeout=40000)
    except Exception:       # noqa: BLE001
        texto = ""
        try:
            texto = page.inner_text("body")[:600].lower()
        except Exception:       # noqa: BLE001
            pass
        if any(p in texto for p in ("captcha", "robô", "robo", "código", "codigo", "verifica")):
            raise LoginErro("A Vale pediu verificação extra (captcha/código). O login automático não consegue passar.")
        if any(p in texto for p in ("incorret", "inválid", "invalid", "senha")):
            raise LoginErro("E-mail ou senha recusados pela Vale. Confira os segredos VALE_EMAIL e VALE_SENHA.")
        raise LoginErro("O login não terminou (a Vale demorou ou mudou a tela).")
    time.sleep(2)


def garantir_login(page, email, senha):
    page.goto(URL, wait_until="domcontentloaded", timeout=45000)
    try:
        page.get_by_text("Compra de Passagens").first.wait_for(state="visible", timeout=20000)
        return "sessao"
    except Exception:       # noqa: BLE001
        pass
    if not email or not senha:
        raise LoginErro("Faltam os segredos VALE_EMAIL e VALE_SENHA no GitHub.")
    entrar(page, email, senha)
    page.goto(URL, wait_until="domcontentloaded", timeout=45000)
    try:
        page.get_by_text("Compra de Passagens").first.wait_for(state="visible", timeout=25000)
    except Exception:       # noqa: BLE001
        raise LoginErro("Entrei, mas não chegou na tela 'Compra de Passagens'.")
    return "login"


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
                login.update(ok=False, erro=str(e))
                foto(page, "login_falhou")
            except Exception as e:       # noqa: BLE001
                login.update(ok=False, erro=f"Falha ao entrar: {(str(e).splitlines() or [''])[0][:140]}")
                foto(page, "login_falhou")
            if login["ok"]:
                for i, it in enumerate(fila):
                    carimbo = time.strftime("%Y%m%d_%H%M%S") + f"_{i + 1}"
                    cod, msg = verificar_um(page, {**it, "periodo": it["periodo"]}, carimbo)
                    if cod == "ERRO":          # uma segunda tentativa, o site as vezes engasga
                        cod, msg = verificar_um(page, {**it, "periodo": it["periodo"]}, carimbo + "b")
                    if cod == "LOGIN":
                        login.update(ok=False, erro="A sessão caiu no meio da rodada.")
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
