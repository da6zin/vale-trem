# -*- coding: utf-8 -*-
"""Automacao do site da Vale (Playwright): login e conferencia de uma viagem. Nao compra nada."""
import datetime as dt
import re
import time
import unicodedata
from pathlib import Path

URL = "https://tremdepassageiros.vale.com"
PASTA_LOGS = Path(__file__).resolve().parent / "logs"
ULTIMO_DIAG = {}
MESES_PT = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
            "setembro", "outubro", "novembro", "dezembro"]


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
            page.get_by_text("Compra de Passagens").first.wait_for(state="visible", timeout=40000)
        except Exception:       # noqa: BLE001
            foto(page, carimbo + "_login")
            global ULTIMO_DIAG
            ULTIMO_DIAG = diagnostico(page)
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
                # Sem abas de classe (ex.: trem noturno): confere o que esta na tela mesmo assim.
                foto(page, f"{carimbo}_{classe}_naotrocou")
                try:
                    texto_tela = page.inner_text("body")
                except Exception:       # noqa: BLE001
                    texto_tela = ""
                cores = contar_assentos(page)
                if cores.get("livre", 0) > 0:
                    resumo.append(f"{classe}: {cores['livre']} livre(s) (classe não identificada na tela)")
                    achou.append(classe)
                elif "Não há assentos disponíveis" in texto_tela:
                    resumo.append(f"{classe}: sem assentos")
                elif cores:
                    resumo.append(f"{classe}: só ocupados/indisponíveis na tela")
                else:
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


# ---------------------------------------------------------------- login
class LoginErro(Exception):
    def __init__(self, msg, diag=None):
        super().__init__(msg)
        self.diag = diag or {}


def diagnostico(page, segredos=()):
    """Resumo da tela atual para o estado.json: endereco (sem parametros), titulo e comeco do texto.
    Nunca inclui e-mail/senha digitados."""
    d = {}
    try:
        d["url"] = page.url.split("?")[0].split("#")[0]
        d["titulo"] = page.title()[:80]
        texto = " ".join(page.inner_text("body").split())[:500]
        for sec in segredos:
            if sec:
                texto = texto.replace(sec, "***")
        d["texto"] = texto
    except Exception:       # noqa: BLE001
        pass
    return d


CAMPO_EMAIL = "#signInName, input[type=email], input#email, input[name='E-mail'], input[name=signInName], input[autocomplete=username]"
CAMPO_SENHA = "#password, input[type=password]"
BOTAO_ENTRAR = "#next, button[type=submit]:has-text('Entrar')"


def entrar(page, email, senha):
    """Login pelo formulario da Vale (Azure B2C): e-mail + senha."""
    segredos = (email, senha)
    page.goto(URL, wait_until="domcontentloaded", timeout=45000)
    time.sleep(2)
    try:
        page.get_by_role("button", name=re.compile(r"^\s*Ok\s*$")).first.click(timeout=4000)
    except Exception:       # noqa: BLE001
        pass
    try:
        page.get_by_role("button", name=re.compile(r"^\s*Entrar\s*$")).first.click(timeout=15000)
        page.wait_for_url(re.compile(r"b2clogin\.com"), timeout=30000)
    except Exception as e:       # noqa: BLE001
        raise LoginErro("Não consegui abrir a tela de login da Vale.", diagnostico(page, segredos)) from e
    try:
        page.locator(CAMPO_EMAIL).first.wait_for(state="visible", timeout=25000)
    except Exception as e:       # noqa: BLE001
        raise LoginErro("A tela de login abriu, mas o campo de e-mail não apareceu "
                        "(a Vale pode estar bloqueando o servidor).", diagnostico(page, segredos)) from e
    page.locator(CAMPO_EMAIL).first.fill(email)
    page.locator(CAMPO_SENHA).first.fill(senha)
    page.locator(BOTAO_ENTRAR).first.click()
    try:
        page.wait_for_url(re.compile(r"tremdepassageiros\.vale\.com"), timeout=45000)
    except Exception:       # noqa: BLE001
        diag = diagnostico(page, segredos)
        texto = diag.get("texto", "").lower()
        if any(p in texto for p in ("captcha", "robô", "robo", "código", "codigo", "verificação", "verificacao")):
            raise LoginErro("A Vale pediu verificação extra (captcha/código).", diag)
        if any(p in texto for p in ("incorret", "inválid", "invalid", "não encontr", "senha")):
            raise LoginErro("E-mail ou senha recusados pela Vale. Confira os segredos VALE_EMAIL e VALE_SENHA.", diag)
        raise LoginErro("O login não terminou (a Vale demorou ou mudou a tela).", diag)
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
    try:
        page.get_by_text("Compra de Passagens").first.wait_for(state="visible", timeout=30000)
    except Exception:       # noqa: BLE001
        raise LoginErro("Entrei, mas não chegou na tela 'Compra de Passagens'.",
                        diagnostico(page, (email, senha)))
    return "login"
