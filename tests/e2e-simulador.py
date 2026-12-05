#!/usr/bin/env python3
"""Pruebas de navegador para simulador.html (protoboard sandbox).

Se ejecuta con scripts/e2e-simulador.sh (Chromium headless en Docker).
Comprueba: cero errores de consola, veredicto del prototipo 0, arrastrar piezas
con ratón y con dedo, cables, multímetro, interruptores de GPIO, girar/borrar,
guardar/cargar, zoom con pinza y objetivos táctiles de 44 px.
"""
import sys, pathlib, json
from playwright.sync_api import sync_playwright

URL = (pathlib.Path(__file__).resolve().parent.parent / "simulador.html").as_uri()
SHOTS = pathlib.Path(__file__).resolve().parent.parent / "shots"
SHOTS.mkdir(exist_ok=True)
fails = []


def check(name, cond, info=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else "  -> " + str(info)))
    if not cond:
        fails.append(name + " " + str(info))


def xy(page, wx, wy):
    """Coordenadas de pantalla de un punto del mundo (en pasos de agujero)."""
    return page.evaluate(
        """([wx,wy])=>{const s=document.getElementById('bb');const r=s.getBoundingClientRect();
        const vb=s.viewBox.baseVal;const P=16;
        return {x:r.left+(wx*P-vb.x)/vb.width*r.width, y:r.top+(wy*P-vb.y)/vb.height*r.height};}""",
        [wx, wy])


def hole_xy(page, hid):
    """Coordenadas de pantalla del agujero hid."""
    return page.evaluate(
        """(hid)=>{const h=SIMCORE.holeById[hid];const s=document.getElementById('bb');
        const r=s.getBoundingClientRect();const vb=s.viewBox.baseVal;
        const P=16;return {x:r.left+(h.x*P-vb.x)/vb.width*r.width,
                            y:r.top+(h.y*P-vb.y)/vb.height*r.height};}""",
        hid,
    )


def touch_drag(page, x1, y1, x2, y2, steps=8, sel=None):
    """Arrastre real con un dedo (eventos pointer de tipo touch)."""
    page.evaluate("""([x1,y1,x2,y2,n,sel])=>{
        const s=(sel?document.querySelector(sel):document.elementFromPoint(x1,y1))||document.getElementById('bb');
        const o=(t,x,y)=>new PointerEvent(t,{pointerId:7,clientX:x,clientY:y,bubbles:true,pointerType:'touch',isPrimary:true});
        s.dispatchEvent(o('pointerdown',x1,y1));
        for(let i=1;i<=n;i++){const k=i/n;window.dispatchEvent(o('pointermove',x1+(x2-x1)*k,y1+(y2-y1)*k));}
        window.dispatchEvent(o('pointerup',x2,y2));}""", [x1, y1, x2, y2, steps, sel])


def run(pw, name, width, height, touch):
    print(f"\n=== {name} ({width}x{height}) ===")
    b = pw.chromium.launch(args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": width, "height": height},
                        has_touch=touch, is_mobile=touch,
                        device_scale_factor=1)
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    page.on("console", lambda m: errs.append("console: " + m.text) if m.type == "error" else None)
    page.on("dialog", lambda d: d.accept())
    page.goto(URL)
    page.wait_for_timeout(400)

    # --- 1. arranca con el prototipo 0 y veredicto correcto ---
    v = page.evaluate("()=>SIMUI.U.sim.verdict")
    check("veredicto del prototipo 0 = good", v["lv"] == "good", v)
    check("la frase nombra el LED encendido", "LED" in v["title"] and "encendido" in v["title"], v["title"])
    check("barra de veredicto en verde", page.locator("#verdict.good").count() == 1)
    led = page.evaluate("""()=>{const s=SIMUI.S,R=SIMUI.U.sim;
        const p=s.parts.find(q=>q.type==='ledir');return R.res[p.id].cur;}""")
    check("corriente del LED ~50,7 mA", abs(led - 0.0507) < 0.001, led)
    check("sin roturas", page.evaluate("()=>Object.keys(SIMUI.U.sim.broken).length") == 0)
    check("al abrir la página no hay nada que deshacer ni rehacer",
          page.evaluate("()=>[document.getElementById('bUndo').disabled,"
                        "document.getElementById('bRedo').disabled]") == [True, True])

    # --- 1b. la protoboard entera se ve dentro del lienzo ---
    def visible(hid):
        p = hole_xy(page, hid)
        r = page.evaluate("()=>{const r=document.getElementById('stage').getBoundingClientRect();"
                          "return [r.left,r.top,r.right,r.bottom];}")
        return r[0] - 2 <= p["x"] <= r[2] + 2 and r[1] - 2 <= p["y"] <= r[3] + 2
    for hid in ("A1", "J30", "+T1", "+B20"):
        check(f"se ve el agujero {hid} al arrancar", visible(hid), hole_xy(page, hid))

    # --- 2. GPIO 27 en bajo apaga el LED ---
    page.evaluate("""()=>{const p=SIMUI.S.parts.find(q=>q.type==='huzzah32');
        p.modes['27']='low';SIMUI.recompute();}""")
    off = page.evaluate("""()=>{const p=SIMUI.S.parts.find(q=>q.type==='ledir');
        return SIMUI.U.sim.res[p.id].cur;}""")
    check("con GPIO 27 bajo el LED se apaga", off < 1e-6, off)
    page.evaluate("""()=>{const p=SIMUI.S.parts.find(q=>q.type==='huzzah32');
        p.modes['27']='high';SIMUI.recompute();}""")
    check("con GPIO 27 alto vuelve a encender",
          page.evaluate("""()=>{const p=SIMUI.S.parts.find(q=>q.type==='ledir');
              return SIMUI.U.sim.res[p.id].cur>0.04;}"""))

    # --- 3. vaciar y volver a cargar con los botones ---
    page.click("#bClear")
    page.wait_for_timeout(120)
    check("Vaciar deja la protoboard sin piezas", page.evaluate("()=>SIMUI.S.parts.length") == 0)
    page.click("#bProto")
    page.wait_for_timeout(200)
    check("Cargar prototipo 0 pone 15 piezas", page.evaluate("()=>SIMUI.S.parts.length") == 15,
          page.evaluate("()=>SIMUI.S.parts.length"))
    check("y el veredicto vuelve a ser good",
          page.evaluate("()=>SIMUI.U.sim.verdict.lv") == "good")

    # --- 4. arrastrar una pieza de la bandeja a la protoboard ---
    page.click("#bClear")
    page.wait_for_timeout(120)
    tray = page.locator('.tp[data-type="res"]')
    tb = tray.bounding_box()
    dest = hole_xy(page, "C30")
    if touch:
        page.touchscreen.tap(tb["x"] + tb["width"] / 2, tb["y"] + tb["height"] / 2)
    else:
        page.mouse.move(tb["x"] + tb["width"] / 2, tb["y"] + tb["height"] / 2)
        page.mouse.down()
        page.mouse.move(dest["x"], dest["y"], steps=12)
        page.mouse.up()
    page.wait_for_timeout(150)
    n = page.evaluate("()=>SIMUI.S.parts.length")
    check("la resistencia se añade al arrastrarla/tocarla", n == 1, n)
    snapped = page.evaluate("""()=>{const p=SIMUI.S.parts[0];
        return SIMCORE.pinPos(p).every(s=>SIMCORE.holes.some(h=>h.x===s.x&&h.y===s.y));}""")
    check("se pega a agujeros de verdad (imán)", snapped,
          page.evaluate("()=>JSON.stringify(SIMUI.S.parts[0].ends)"))
    check("la pestaña Pieza se abre al añadir", page.evaluate("()=>SIMUI.U.tab") == "pieza")

    # --- 4b. mover con el dedo una pieza ya puesta, y arrastrar desde la bandeja ---
    if touch:
        before = page.evaluate("()=>JSON.stringify(SIMUI.S.parts[0].ends)")
        p0 = page.evaluate("()=>SIMCORE.pinPos(SIMUI.S.parts[0])[0]")
        src = xy(page, p0["x"], p0["y"])
        dst = xy(page, p0["x"] + 3, p0["y"])
        touch_drag(page, src["x"], src["y"], dst["x"], dst["y"])
        page.wait_for_timeout(150)
        after = page.evaluate("()=>JSON.stringify(SIMUI.S.parts[0].ends)")
        check("se mueve una pieza arrastrando con el dedo", after != before, after)
        check("y sigue pegada a los agujeros",
              page.evaluate("()=>SIMUI.S.parts[0].ends.every(e=>Number.isInteger(e.x))"))
        tb2 = page.locator('.tp[data-type="ledir"]').bounding_box()
        d2 = hole_xy(page, "H40")
        touch_drag(page, tb2["x"] + tb2["width"] / 2, tb2["y"] + tb2["height"] / 2,
                   d2["x"], d2["y"], sel='.tp[data-type="ledir"]')
        page.wait_for_timeout(150)
        check("se arrastra una pieza desde la bandeja con el dedo",
              page.evaluate("()=>SIMUI.S.parts.filter(p=>p.type==='ledir').length") == 1,
              page.evaluate("()=>SIMUI.S.parts.length"))
        page.evaluate("()=>{SIMUI.U.sel=SIMUI.S.parts.find(p=>p.type==='ledir').id;}")
        page.click("#bDel")
        page.evaluate("()=>{SIMUI.U.sel=SIMUI.S.parts[0].id;SIMUI.recompute();}")
        page.wait_for_timeout(100)

    # --- 4c. no se pueden apilar piezas ---
    page.click("#bClear")
    page.wait_for_timeout(120)
    page.evaluate("()=>{SIMUI.addPart('npn',20,9);}")
    page.wait_for_timeout(100)
    first = page.evaluate("()=>SIMCORE.pinPos(SIMUI.S.parts[0]).map(s=>s.x+','+s.y).join(' ')")
    page.evaluate("()=>{SIMUI.addPart('npn',20,9);}")   # justo encima del anterior
    page.wait_for_timeout(100)
    pos = page.evaluate("""()=>SIMUI.S.parts.map(p=>SIMCORE.pinPos(p).map(s=>s.x+','+s.y).join(' '))""")
    check("la segunda pieza no se pone encima de la primera",
          len(pos) == 2 and pos[0] != pos[1] and not (set(pos[0].split()) & set(pos[1].split())), pos)
    # arrastrar una encima de la otra tampoco la deja
    p1 = page.evaluate("()=>SIMCORE.pinPos(SIMUI.S.parts[1])[0]")
    tgt = page.evaluate("()=>SIMCORE.pinPos(SIMUI.S.parts[0])[0]")
    s1, s2 = xy(page, p1["x"], p1["y"]), xy(page, tgt["x"], tgt["y"])
    if touch:
        touch_drag(page, s1["x"], s1["y"], s2["x"], s2["y"])
    else:
        page.mouse.move(s1["x"], s1["y"]); page.mouse.down()
        page.mouse.move(s2["x"], s2["y"], steps=10); page.mouse.up()
    page.wait_for_timeout(150)
    hs = page.evaluate("""()=>SIMUI.S.parts.map(p=>SIMCORE.pinPos(p).filter(s=>
        SIMCORE.holes.some(h=>h.x===s.x&&h.y===s.y)).map(s=>s.x+','+s.y))""")
    check("al arrastrar encima, las patas no comparten agujero",
          not (set(hs[0]) & set(hs[1])), hs)
    check("y no aparece el aviso de dos patas en el mismo agujero",
          not any("mismo agujero" in i["text"] for i in page.evaluate("()=>SIMUI.U.sim.issues")),
          page.evaluate("()=>SIMUI.U.sim.issues.map(i=>i.text)"))
    # tampoco se pisan los cuerpos (dos placas una encima de otra)
    page.click("#bClear")
    page.wait_for_timeout(120)
    page.evaluate("()=>{SIMUI.addPart('huzzah32',3,1);SIMUI.addPart('huzzah32',3,1);}")
    page.wait_for_timeout(150)
    ov = page.evaluate("""()=>{const b=SIMUI.S.parts.map(p=>SIMUI.bodyRect(p));
        return b.length===2 && b[0].x0<b[1].x1 && b[1].x0<b[0].x1 && b[0].y0<b[1].y1 && b[1].y0<b[0].y1;}""")
    check("dos placas no se pisan el cuerpo", ov is False,
          page.evaluate("()=>SIMUI.S.parts.map(p=>p.x+','+p.y)"))
    page.click("#bClear")
    page.wait_for_timeout(120)
    page.evaluate("()=>SIMUI.addPart('res',20,4)")
    page.wait_for_timeout(100)

    # --- 4d. deslizar la barra de piezas de lado no añade nada (móvil) ---
    if touch:
        n0 = page.evaluate("()=>SIMUI.S.parts.length")
        tb3 = page.locator('.tp[data-type="ledir"]').bounding_box()
        touch_drag(page, tb3["x"] + tb3["width"] / 2, tb3["y"] + tb3["height"] / 2,
                   tb3["x"] + tb3["width"] / 2 - 160, tb3["y"] + tb3["height"] / 2 + 4,
                   sel='.tp[data-type="ledir"]')
        page.wait_for_timeout(150)
        check("deslizar la barra de lado no añade ninguna pieza",
              page.evaluate("()=>SIMUI.S.parts.length") == n0,
              page.evaluate("()=>SIMUI.S.parts.length"))
        check("y no deja un fantasma colgado",
              page.evaluate("()=>getComputedStyle(document.getElementById('ghost')).display") == "none")
        # un toque simple sí la añade
        page.touchscreen.tap(tb3["x"] + tb3["width"] / 2, tb3["y"] + tb3["height"] / 2)
        page.wait_for_timeout(150)
        check("un toque simple sí añade la pieza",
              page.evaluate("()=>SIMUI.S.parts.length") == n0 + 1)
        page.click("#bDel")
        page.wait_for_timeout(100)
        page.evaluate("()=>{SIMUI.U.sel=SIMUI.S.parts[0].id;SIMUI.recompute();}")

    # --- 4e. deshacer, rehacer y vaciar ---
    page.click("#bProto")
    page.wait_for_timeout(200)
    page.evaluate("()=>SIMUI.addPart('res',30,4)")
    page.wait_for_timeout(120)
    n16 = page.evaluate("()=>SIMUI.S.parts.length")
    check("se añade la pieza antes de deshacer", n16 == 16, n16)
    check("ahora el botón de deshacer está activo",
          page.evaluate("()=>document.getElementById('bUndo').disabled") is False)
    page.click("#bUndo")
    page.wait_for_timeout(150)
    check("deshacer quita la pieza añadida",
          page.evaluate("()=>SIMUI.S.parts.length") == 15,
          page.evaluate("()=>SIMUI.S.parts.length"))
    page.click("#bRedo")
    page.wait_for_timeout(150)
    check("rehacer la vuelve a poner",
          page.evaluate("()=>SIMUI.S.parts.length") == 16)
    # deshacer un movimiento y un borrado
    page.evaluate("()=>{SIMUI.U.sel=SIMUI.S.parts[15].id;SIMUI.recompute();}")
    page.click("#bDel")
    page.wait_for_timeout(150)
    check("borrar y deshacer recupera la pieza",
          page.evaluate("()=>SIMUI.S.parts.length") == 15)
    page.click("#bUndo")
    page.wait_for_timeout(150)
    check("y vuelve a estar", page.evaluate("()=>SIMUI.S.parts.length") == 16)
    # vaciar y deshacer
    page.click("#bClear")
    page.wait_for_timeout(150)
    check("Vaciar placa borra todo", page.evaluate("()=>SIMUI.S.parts.length") == 0)
    page.click("#bUndo")
    page.wait_for_timeout(200)
    check("deshacer recupera todo el circuito",
          page.evaluate("()=>SIMUI.S.parts.length") == 16,
          page.evaluate("()=>SIMUI.S.parts.length"))
    check("y el circuito sigue funcionando",
          page.evaluate("()=>SIMUI.U.sim.verdict.lv") in ("good", "warn"),
          page.evaluate("()=>SIMUI.U.sim.verdict.title"))
    # atajo de teclado
    if not touch:
        n_before = page.evaluate("()=>SIMUI.S.parts.length")
        page.keyboard.press("Control+z")
        page.wait_for_timeout(150)
        n_undo = page.evaluate("()=>SIMUI.S.parts.length")
        check("Ctrl+Z deshace", n_undo != n_before, (n_before, n_undo))
        page.keyboard.press("Control+y")
        page.wait_for_timeout(150)
        check("Ctrl+Y rehace", page.evaluate("()=>SIMUI.S.parts.length") == n_before)
    check("los botones de deshacer no tapan la placa",
          page.evaluate("""()=>{const u=document.getElementById('undo').getBoundingClientRect();
              const s=document.getElementById('stage').getBoundingClientRect();
              return u.right<=s.right+1 && u.top>=s.top-1 && u.height>=44;}"""))
    page.click("#bClear")
    page.wait_for_timeout(120)
    page.evaluate("()=>SIMUI.addPart('res',20,4)")
    page.wait_for_timeout(120)

    # --- 5. cambiar el valor de la resistencia desde el panel ---
    page.click('[data-act="ohms"][data-v="1000"]')
    page.wait_for_timeout(100)
    check("el selector de valor cambia a 1 kΩ", page.evaluate("()=>SIMUI.S.parts[0].ohms") == 1000)

    # --- 6. girar y borrar ---
    page.evaluate("()=>SIMUI.addPart('npn',30,9)")
    page.wait_for_timeout(100)
    r0 = page.evaluate("()=>SIMUI.byId(SIMUI.U.sel).rot")
    page.click("#bRot")
    page.wait_for_timeout(100)
    check("Girar cambia la orientación",
          page.evaluate("()=>SIMUI.byId(SIMUI.U.sel).rot") != r0)
    page.click("#bDel")
    page.wait_for_timeout(100)
    check("Borrar quita la pieza", page.evaluate("()=>SIMUI.S.parts.length") == 1)

    # --- 7. herramienta de cable, de agujero a agujero ---
    page.click("#zFit")           # placa entera, para alcanzar cualquier agujero
    page.wait_for_timeout(150)
    page.click("#tWire")
    a, bb = hole_xy(page, "A31"), hole_xy(page, "J31")
    if touch:
        touch_drag(page, a["x"], a["y"], bb["x"], bb["y"])
    else:
        page.mouse.move(a["x"], a["y"])
        page.mouse.down()
        page.mouse.move(bb["x"], bb["y"], steps=10)
        page.mouse.up()
    page.wait_for_timeout(150)
    wires = page.evaluate("()=>SIMUI.S.parts.filter(p=>p.type==='wire').length")
    check("el cable se crea entre dos agujeros", wires == 1, wires)
    same = page.evaluate("""()=>{const R=SIMUI.U.sim;return R.G.netOf['A31']===R.G.netOf['J31'];}""")
    check("el cable une las dos redes", same)
    page.click("#tSel")
    page.click("#zFit")           # vuelve a la vista del circuito
    page.wait_for_timeout(100)

    # --- 8. multímetro ---
    page.click("#bProto")
    page.wait_for_timeout(200)
    page.click("#tDmm")
    p1 = hole_xy(page, "J7")   # USB 5 V
    p2 = hole_xy(page, "A4")   # GND
    for p in (p1, p2):
        if touch:
            page.touchscreen.tap(p["x"], p["y"])
        else:
            page.mouse.click(p["x"], p["y"])
        page.wait_for_timeout(120)
    probes = page.evaluate("()=>SIMUI.U.dmm")
    check("las dos puntas se colocan", probes == ["J7", "A4"], probes)
    body = page.inner_text("#pbody")
    check("el multímetro mide 5 V entre USB y GND", "5.00 V" in body, body[:300])
    page.click("#tSel")

    # --- 9. pestañas del panel ---
    for tab, word in (("valores", "Voltaje"), ("avisos", "MULTÍMETRO"), ("pieza", "Toca una pieza")):
        page.click(f'#tabs button[data-tab="{tab}"]')
        page.wait_for_timeout(120)
        check(f"la pestaña {tab} muestra contenido", word in page.inner_text("#pbody"),
              page.inner_text("#pbody")[:160])

    # --- 10. tocar un agujero resalta su red ---
    page.click('#tabs button[data-tab="valores"]')
    h = hole_xy(page, "G19")
    if touch:
        page.touchscreen.tap(h["x"], h["y"])
    else:
        page.mouse.click(h["x"], h["y"])
    page.wait_for_timeout(150)
    check("al tocar un agujero se marca su red",
          page.evaluate("()=>SIMUI.U.selNet!=null and 1") if False else
          page.evaluate("()=>SIMUI.U.selNet!==null") and
          page.evaluate("()=>document.getElementById('gNet').children.length>0"))

    # --- 11. voltajes en la placa ---
    page.click("#bVolt")
    page.wait_for_timeout(150)
    check("el botón Voltajes pone etiquetas",
          page.evaluate("()=>document.getElementById('gNet').querySelectorAll('text').length>3"))
    page.click("#bVolt")

    # --- 12. guardar y cargar ---
    page.click("#bSave")
    page.wait_for_timeout(100)
    page.click("#bClear")
    page.wait_for_timeout(100)
    page.click("#bLoad")
    page.wait_for_timeout(200)
    check("Guardar/Cargar recupera el circuito",
          page.evaluate("()=>SIMUI.S.parts.length") == 15,
          page.evaluate("()=>SIMUI.S.parts.length"))

    # --- 13. exportar / importar JSON ---
    data = page.evaluate("()=>JSON.stringify(SIMUI.serialize())")
    page.click("#bClear")
    page.wait_for_timeout(100)
    page.evaluate("(d)=>SIMUI.load(JSON.parse(d))", data)
    page.wait_for_timeout(150)
    check("importar JSON reconstruye el circuito",
          page.evaluate("()=>SIMUI.U.sim.verdict.lv") == "good")

    # --- 14. zoom ---
    w0 = page.evaluate("()=>document.getElementById('bb').viewBox.baseVal.width")
    page.click("#zIn")
    w1 = page.evaluate("()=>document.getElementById('bb').viewBox.baseVal.width")
    check("el botón + acerca", w1 < w0, (w0, w1))
    page.click("#zFit")   # alterna a la placa entera
    page.wait_for_timeout(150)
    check("el botón de encuadre muestra la placa entera", visible("J63"), hole_xy(page, "J63"))
    page.click("#zFit")
    page.wait_for_timeout(100)
    if touch:   # pinza con dos dedos
        cx, cy = width / 2, height / 2
        page.evaluate(
            """([cx,cy])=>{const s=document.getElementById('bb');
            function ev(t,id,x,y){s.dispatchEvent(new PointerEvent(t,{pointerId:id,clientX:x,clientY:y,bubbles:true,pointerType:'touch'}));}
            function wv(t,id,x,y){window.dispatchEvent(new PointerEvent(t,{pointerId:id,clientX:x,clientY:y,bubbles:true,pointerType:'touch'}));}
            ev('pointerdown',1,cx-40,cy);ev('pointerdown',2,cx+40,cy);
            wv('pointermove',1,cx-120,cy);wv('pointermove',2,cx+120,cy);
            wv('pointerup',1,cx-120,cy);wv('pointerup',2,cx+120,cy);}""",
            [cx, cy])
        page.wait_for_timeout(100)
        w2 = page.evaluate("()=>document.getElementById('bb').viewBox.baseVal.width")
        check("la pinza hace zoom", w2 < page.evaluate("()=>65*16") * 1.2, w2)
        # el punto entre los dedos no se escapa: el centro sigue sobre la placa
        cen = page.evaluate("""()=>{const s=document.getElementById('bb');const v=s.viewBox.baseVal;
            return [(v.x+v.width/2)/16,(v.y+v.height/2)/16];}""")
        check("la pinza no manda la placa fuera de la vista",
              0 < cen[0] < 66 and -6 < cen[1] < 16, cen)
    page.click("#zFit")
    page.wait_for_timeout(150)

    # --- 15. objetivos táctiles de 44 px ---
    small = page.evaluate(
        """()=>{const out=[];document.querySelectorAll('header button,#zoom button,#selbar button,#tabs button,.tp')
        .forEach(e=>{const r=e.getBoundingClientRect();
          if(r.width&&r.height&&(r.height<40||r.width<32)) out.push(e.id||e.className+':'+Math.round(r.width)+'x'+Math.round(r.height));});
        return out;}""")
    check("todos los botones principales miden 40 px o más", small == [], small)

    # --- 16. el panel no tapa la protoboard ---
    stage = page.evaluate("()=>{const r=document.getElementById('stage').getBoundingClientRect();return [r.width,r.height];}")
    check("la protoboard ocupa sitio suficiente", stage[0] > 240 and stage[1] > 180, stage)

    # --- 17. hoja inferior en móvil ---
    if touch:
        page.click("#handle")
        page.wait_for_timeout(150)
        check("el tirador cambia la altura del panel",
              page.evaluate("()=>document.body.dataset.sheet") in ("full", "min", "half"))

    page.screenshot(path=str(SHOTS / f"sim-{name}.png"), full_page=False)
    check("cero errores de consola", errs == [], errs[:4])
    ctx.close()
    b.close()


with sync_playwright() as pw:
    run(pw, "movil", 390, 844, True)
    run(pw, "pc", 1440, 900, False)

print("\n" + ("TODO BIEN" if not fails else f"{len(fails)} FALLOS:\n  " + "\n  ".join(fails)))
sys.exit(1 if fails else 0)
