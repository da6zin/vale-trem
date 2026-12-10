(function () {
  if (window.__valeInit) return;
  window.__valeInit = true;
  var N = '__NONCE__';
  var V = window.ValeNativo;
  var MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto',
    'setembro', 'outubro', 'novembro', 'dezembro'];

  function ch(s) { try { return JSON.parse(s); } catch (e) { return { s: 'erro', v: '' }; } }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function norm(t) { return (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim(); }
  function xp(expr, ctx) {
    var r = document.evaluate(expr, ctx || document, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
    var a = [];
    for (var i = 0; i < r.snapshotLength; i++) a.push(r.snapshotItem(i));
    return a;
  }
  function visivel(el) { return !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length)); }
  function tocar(el) {
    try { el.scrollIntoView({ block: 'center' }); } catch (e) { }
    ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(function (t) {
      var Ev = (t.indexOf('pointer') === 0 && window.PointerEvent) ? PointerEvent : MouseEvent;
      el.dispatchEvent(new Ev(t, { bubbles: true, cancelable: true, view: window }));
    });
  }
  function setValor(el, v) {
    var proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    var set = Object.getOwnPropertyDescriptor(proto, 'value').set;
    set.call(el, v);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }

  // ---------------------------------------------------------------- painel de avisos
  var painel = null, logEl = null, contBtn = null, contResolve = null;
  function garantirPainel() {
    if (painel && document.body && document.body.contains(painel)) return;
    if (!document.body) return;
    painel = document.createElement('div');
    painel.style.cssText = 'position:fixed;top:6px;left:6px;right:6px;max-height:38vh;overflow:auto;' +
      'background:rgba(11,22,32,.94);color:#fff;font:13px/1.35 sans-serif;border-radius:10px;padding:8px 10px;' +
      'z-index:2147483647;display:none;box-shadow:0 4px 18px rgba(0,0,0,.5)';
    var topo = document.createElement('div');
    topo.style.cssText = 'display:flex;justify-content:space-between;font-weight:bold;color:#F4B51E;margin-bottom:4px';
    topo.textContent = '🚆 Trem Vale';
    var x = document.createElement('span');
    x.textContent = '✕';
    x.style.cssText = 'padding:0 6px';
    x.onclick = function () { painel.style.display = 'none'; };
    topo.appendChild(x);
    logEl = document.createElement('div');
    contBtn = document.createElement('button');
    contBtn.textContent = 'Já fiz, continuar ▶';
    contBtn.style.cssText = 'display:none;margin-top:6px;padding:8px 12px;border:0;border-radius:8px;background:#F4B51E;color:#111;font-weight:bold';
    contBtn.onclick = function () { contBtn.style.display = 'none'; if (contResolve) { var r = contResolve; contResolve = null; r(); } };
    painel.appendChild(topo); painel.appendChild(logEl); painel.appendChild(contBtn);
    document.body.appendChild(painel);
  }
  function log(msg, tipo) {
    garantirPainel();
    if (!painel) return;
    painel.style.display = 'block';
    var d = document.createElement('div');
    d.textContent = msg;
    d.style.color = tipo === 'erro' ? '#ff8a80' : tipo === 'ok' ? '#69f0ae' : tipo === 'warn' ? '#ffd54f' : '#fff';
    logEl.appendChild(d);
    painel.scrollTop = painel.scrollHeight;
  }

  // ---------------------------------------------------------------- @atalhos (ex.: @numcart)
  var pendente = null;
  function expandirEm(el) {
    if (!el || typeof el.value !== 'string') return;
    var achou = el.value.match(/@[a-z0-9_]+/gi);
    if (!achou) return;
    for (var i = 0; i < achou.length; i++) {
      var r = ch(V.expandir(N, achou[i]));
      if (r.s === 'ok' && r.v) {
        setValor(el, el.value.replace(achou[i], r.v));
        return;
      }
      if (r.s === 'lock') {
        pendente = el;
        log('Confirme o PIN ou a digital para usar ' + achou[i], 'warn');
        V.desbloquear(N);
        return;
      }
    }
  }
  document.addEventListener('input', function (e) {
    if (e.isTrusted) expandirEm(e.target);
  }, true);
  window.__desbloqueado = function () {
    if (pendente) { var el = pendente; pendente = null; expandirEm(el); }
    if (window.__cartaoDesbloqueado) window.__cartaoDesbloqueado();
  };

  // ---------------------------------------------------------------- cartão: preenche sozinho na tela de pagamento
  // Só o NÚMERO (e o nome do titular, se você tiver salvo o atalho @titular). Validade e CVV são sempre com você.
  var RE_NUM = /cc-?number|card-?number|numero.{0,12}cart|n[uú]mero.{0,12}cart|cart[aã]o.{0,12}n[uú]mero/i;
  var RE_NOME = /cc-?name|card-?holder|titular|nome.{0,12}cart/i;
  var RE_VALCVV = /cc-?exp|validade|vencimento|cc-?csc|cvv|cvc|c[oó]digo.{0,12}seguran/i;
  var feitos = new WeakSet(), cartaoPendente = null, cartaoMsg = false;
  function pistas(e) {
    return [e.getAttribute('autocomplete'), e.name, e.id, e.getAttribute('placeholder'), e.getAttribute('aria-label')].join(' ');
  }
  async function preencherCartao(el) {
    var r = ch(V.expandir(N, '@numcart'));
    if (r.s === 'lock') {
      cartaoPendente = el;
      if (!cartaoMsg) { cartaoMsg = true; log('Confirme o PIN ou a digital para preencher o número do cartão.', 'warn'); }
      V.desbloquear(N);
      return;
    }
    if (r.s !== 'ok' || !r.v) { feitos.add(el); return; }
    feitos.add(el);
    cartaoPendente = null;
    setValor(el, r.v);
    var campos = Array.prototype.slice.call(document.querySelectorAll('input')).filter(visivel);
    var nome = campos.filter(function (e) { return RE_NOME.test(pistas(e)) && !e.value; })[0];
    if (nome) {
      var t = ch(V.expandir(N, '@titular'));
      if (t.s === 'ok' && t.v) setValor(nome, t.v);
    }
    var resto = campos.filter(function (e) { return RE_VALCVV.test(pistas(e)) && !e.value; })[0];
    if (resto) resto.focus();
    log('💳 Número do cartão preenchido. Digite a validade e o CVV e finalize o pagamento.', 'ok');
  }
  window.__cartaoDesbloqueado = function () {
    if (cartaoPendente) { var el = cartaoPendente; cartaoPendente = null; cartaoMsg = false; preencherCartao(el); }
  };
  setInterval(function () {
    var campos = document.querySelectorAll('input');
    for (var i = 0; i < campos.length; i++) {
      var e = campos[i];
      if (!feitos.has(e) && visivel(e) && !e.value && e.type !== 'password' && RE_NUM.test(pistas(e))) {
        if (cartaoPendente === e) return;
        preencherCartao(e);
        return;
      }
    }
  }, 1200);

  // ---------------------------------------------------------------- preencher a compra
  var rodando = false;
  async function esperarCarregar() {
    await sleep(700);
    var fim = Date.now() + 15000;
    while (Date.now() < fim && document.querySelector('#root > div > svg circle animate')) await sleep(250);
    await sleep(300);
  }
  async function radioTexto(t, i) {
    var els = xp("//span[contains(normalize-space(.),'" + t + "')]/preceding-sibling::div[1]");
    var el = els[i || 0];
    if (!el) throw new Error('não achei a opção "' + t + '"');
    tocar(el);
  }
  async function escolherEstacao(rotulo, indice, nome) {
    var rot = "(//*[normalize-space(text())='" + rotulo + "'])[" + (indice + 1) + "]";
    var caixa = xp(rot + "/following::div[normalize-space(.)='Selecione'][1]")[0];
    if (!caixa) throw new Error('não achei a caixa "' + rotulo + '"');
    tocar(caixa);
    await sleep(600);
    var itens = xp("following-sibling::div//div[normalize-space(text())!='']", caixa);
    var alvo = norm(nome), pos = -1, i;
    for (i = 0; i < itens.length; i++) if (norm(itens[i].textContent) === alvo) { pos = i; break; }
    if (pos < 0) for (i = 0; i < itens.length; i++) if (norm(itens[i].textContent).indexOf(alvo) >= 0) { pos = i; break; }
    if (pos < 0) throw new Error('"' + nome + '" não está na lista do site');
    tocar(itens[pos]);
    await sleep(400);
  }
  async function escolherData(indice, dataStr) {
    var p = dataStr.split('/'), d = parseInt(p[0], 10), m = parseInt(p[1], 10), a = parseInt(p[2], 10);
    var rot = "(//*[normalize-space(text())='Data'])[" + (indice + 1) + "]";
    var btn = xp(rot + "/following::button[1]")[0];
    if (!btn) throw new Error('não achei o botão da data');
    tocar(btn);
    await sleep(500);
    var re = new RegExp('(^|[^0-9])' + d + ' de ' + MESES[m - 1] + ' de ' + a);
    function achar() {
      var dias = document.querySelectorAll('.react-datepicker__day');
      for (var i = 0; i < dias.length; i++) {
        if (dias[i].className.indexOf('outside-month') >= 0) continue;
        if (re.test(dias[i].getAttribute('aria-label') || '')) return dias[i];
      }
      return null;
    }
    var dia = achar(), n = 0;
    while (!dia && n++ < 14) {
      var prox = document.querySelector('.react-datepicker__navigation--next');
      if (!prox) break;
      tocar(prox);
      await sleep(300);
      dia = achar();
    }
    if (!dia) throw new Error('o dia ' + dataStr + ' não aparece no calendário');
    tocar(dia);
    await sleep(500);
  }
  async function escolherPeriodo(indice, per) {
    var nome = indice === 0 ? 'periodo-ida' : 'periodo-volta';
    var radio = document.querySelector("input[name='" + nome + "'][value='" + per.toUpperCase() + "']");
    if (!radio) throw new Error('período ' + per + ' indisponível');
    var lab = radio.closest('label');
    tocar(lab || radio);
    await sleep(500);
  }
  function botoes(re) {
    return Array.prototype.slice.call(document.querySelectorAll('button')).filter(function (b) { return re.test(b.textContent || '') || re.test(b.getAttribute('aria-label') || ''); });
  }
  async function tiposPassagem(indice) {
    var b = botoes(/Tipos de Passagem/)[indice];
    if (!b) throw new Error('não achei "Tipos de Passagem"');
    tocar(b);
    await sleep(600);
    var mais = Array.prototype.slice.call(document.querySelectorAll("button[aria-label='Aumentar Tarifa Normal']")).filter(visivel)[0];
    if (!mais) throw new Error('sem passagem Tarifa Normal');
    tocar(mais);
    await sleep(400);
    var conf = botoes(/Confirmar/).filter(visivel)[0];
    if (!conf) throw new Error('não achei Confirmar');
    tocar(conf);
    await sleep(600);
  }
  async function aceitarTermos() {
    var fim = Date.now() + 6000;
    while (Date.now() < fim) {
      var b = botoes(/Concordo com os termos/).filter(visivel)[0];
      if (b) { tocar(b); await sleep(500); return; }
      await sleep(300);
    }
  }
  async function digitar(el, texto) {
    if (!el) throw new Error('campo não encontrado');
    el.focus();
    setValor(el, '');
    var s = '';
    for (var i = 0; i < texto.length; i++) {
      s += texto[i];
      setValor(el, s);
      await sleep(35);
    }
  }
  async function digitarData(el, texto) {
    await digitar(el, texto.replace(/\D/g, ''));
    if (el.value.indexOf('/') < 0) await digitar(el, texto);
  }
  function campo(placeholder, i) {
    var todos = Array.prototype.slice.call(document.querySelectorAll('input')).filter(function (e) {
      var ph = e.getAttribute('placeholder') || '';
      return typeof placeholder === 'string' ? ph === placeholder : placeholder.test(ph);
    });
    return todos[i];
  }
  async function preencherPassageiro(p, email, i) {
    await digitar(campo('Insira seu Nome Completo', i), p.nome);
    await digitarData(campo('Insira data de nascimento', i), p.nascimento);
    await digitar(campo(/Digite entre 5 e 13/, i), p.rg || p.cpf);
    await digitar(campo('Insira seu E-mail', i), email);
    await digitar(campo('Insira o CPF', i), p.cpf);
    await digitar(campo('Insira seu telefone', i), p.telefone);
  }

  async function passo(desc, fn) {
    log('• ' + desc);
    try {
      await fn();
    } catch (e) {
      log('Não consegui: ' + desc + ' (' + (e && e.message ? e.message : e) + ')', 'warn');
      log('Faça esse passo na mão e toque em "Já fiz, continuar".', 'warn');
      garantirPainel();
      contBtn.style.display = 'inline-block';
      await new Promise(function (r) { contResolve = r; });
    }
  }

  window.__valePreencher = async function () {
    if (rodando) { log('Já estou preenchendo. Espere terminar.', 'warn'); return; }
    rodando = true;
    try {
      var r = ch(V.compra(N));
      if (r.s !== 'ok') { log('Nenhuma compra configurada. Abra o Painel > Comprar e toque em "Abrir a Vale e preencher".', 'erro'); return; }
      var cfg = JSON.parse(r.v);
      if ((document.body.innerText || '').indexOf('Compra de Passagens') < 0) {
        log('Não vejo a tela "Compra de Passagens". Entre na conta, vá para o início e toque em Preencher de novo.', 'warn');
        return;
      }
      var iv = cfg.tipo === 'ida_volta', p = cfg.passageiro || {};
      log('▶ Começando: ' + (p.nome || '?') + ' · ' + (iv ? 'ida e volta' : 'só ida'));
      var limpar = botoes(/Limpar Seleções/)[0];
      if (limpar) { tocar(limpar); await sleep(500); }
      await passo('Ferrovia EFVM', async function () { await radioTexto('EFVM'); await esperarCarregar(); });
      await passo('Tipo de viagem', async function () { await radioTexto(iv ? 'Ida e Volta' : 'Só Ida'); await esperarCarregar(); });
      await passo('Origem', function () { return escolherEstacao('Origem', 0, cfg.origem); });
      await passo('Destino', function () { return escolherEstacao('Destino', 0, cfg.destino); });
      await passo('Data da ida (' + cfg.ida.data + ')', function () { return escolherData(0, cfg.ida.data); });
      await passo('Período da ida (' + cfg.ida.periodo + ')', function () { return escolherPeriodo(0, cfg.ida.periodo); });
      await passo('Tipos de passagem da ida', function () { return tiposPassagem(0); });
      if (iv) {
        await passo('Data da volta (' + cfg.volta.data + ')', function () { return escolherData(1, cfg.volta.data); });
        await passo('Período da volta (' + cfg.volta.periodo + ')', function () { return escolherPeriodo(1, cfg.volta.periodo); });
        await passo('Tipos de passagem da volta', function () { return tiposPassagem(1); });
      }
      await passo('Abrir a escolha de assentos', async function () {
        var b = botoes(/Escolher assentos/)[0];
        if (!b) throw new Error('botão não encontrado');
        tocar(b);
        await sleep(600);
      });
      await passo('Aceitar os termos (se aparecer)', aceitarTermos);
      await passo('Esperar o formulário do passageiro', async function () {
        var fim = Date.now() + 15000;
        while (Date.now() < fim && !campo('Insira seu Nome Completo', 0)) await sleep(300);
        if (!campo('Insira seu Nome Completo', 0)) throw new Error('o formulário não apareceu');
      });
      await passo('Dados do passageiro da IDA', function () { return preencherPassageiro(p, cfg.email, 0); });
      if (iv) await passo('Dados do passageiro da VOLTA', function () { return preencherPassageiro(p, cfg.email, 1); });
      log('✔ Pronto! Escolha o(s) assento(s) e siga para o pagamento. O número do cartão é preenchido sozinho (ou digite @numcart).', 'ok');
      log('Atenção: o site tem um contador "Expira em" para segurar os assentos.', 'warn');
      try { navigator.vibrate && navigator.vibrate([200, 100, 200]); } catch (e) { }
    } catch (e) {
      log('Erro: ' + (e && e.message ? e.message : e), 'erro');
    } finally {
      rodando = false;
    }
  };
})();
